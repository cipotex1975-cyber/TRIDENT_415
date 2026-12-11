"""
BOT SCALP-SURFER SMC - AUTO-EJECUCIÓN MT5 CON RETESTEO POST-CHOCH (PULLBACK / ÓRDENES LÍMITE)
Ejecuta la estrategia validada cuantitativamente:
1. Filtro Macro 1H iloc[-2] (Anti-Desplome / Anti-Rally)
2. Semáforo Intermedio 15M iloc[-2] (EMA 50 vs EMA 200)
3. Barrida de Liquidez (30 velas) + Quiebre CHoCH en 1M
4. Coloca orden pendiente BUY_LIMIT o SELL_LIMIT al precio de retroceso con descuento (ej. 38% Oro/JPY, 50% EUR)
5. Monitorea y cancela la orden si expira tras N minutos o si el precio invalida la estructura
6. Lee automáticamente los archivos config_scalp_retest_<SYMBOL>.json para aplicar parámetros óptimos
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

from bot_logger import BotLogger
from news_filter import EconomicCalendar, is_spread_acceptable

load_dotenv()

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Horarios de alta liquidez (GMT-6):
# Forex & Metales estándar: Londres y Nueva York
SESSIONS_GMT6 = [
    (dtime(1, 30), dtime(4, 30)),   # Londres
    (dtime(6, 30), dtime(11, 30)),  # Nueva York
]
# Sesión Americana / Nueva York para Forex compartido con Judas (AUDUSD, EURUSD)
NY_FOREX_SESSION_GMT6 = (dtime(6, 30), dtime(11, 30))

# Índices de EE.UU. (Wall Street Cash Session)
WALL_STREET_SESSION_GMT6 = (dtime(7, 30), dtime(13, 30))  # 09:30 AM a 03:30 PM ET

# Configuración base por defecto
MAGIC_NUMBER = 415002  # Magic number exclusivo para SCALP-SURFER Retesteo (M1)
bot_logger: BotLogger = None
DEFAULT_LOOKBACK = 30
DEFAULT_MAX_WAIT = 8
DEFAULT_RR = 1.5
DEFAULT_PULLBACK = 0.50
DEFAULT_SL_ATR = 0.3
DEFAULT_COOLDOWN = 15
RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))

TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(msg: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}
        requests.post(url, json=payload, timeout=5)
    except Exception as e:
        print(f"[Telegram Error] {e}")


def is_us_index(symbol: str) -> bool:
    """Detecta si el símbolo corresponde a un índice bursátil de EE.UU."""
    sym = symbol.replace("/", "").replace(".", "").upper()
    return any(k in sym for k in ["USA100", "USTEC", "NAS100", "US100", "NAS", "NQ", "USA500", "US500", "SPX500", "USA30", "US30", "DJI", "NDAQ", "USNDAQ", "NASDAQ"])


def in_session(dt: datetime, symbol: str = None) -> bool:
    t = dt.time()
    if symbol and is_us_index(symbol):
        # Sesión de Wall Street (07:30 a 13:30 GMT-6)
        s_start, s_end = WALL_STREET_SESSION_GMT6
        return s_start <= t <= s_end

    # Si es AUDUSD o EURUSD, operar exclusivamente en NY para evitar solapar con Judas (01:00-03:30)
    if symbol:
        sym_clean = symbol.replace("/", "").replace(".", "").upper()
        if any(pair in sym_clean for pair in ["AUDUSD", "EURUSD"]):
            s_start, s_end = NY_FOREX_SESSION_GMT6
            return s_start <= t <= s_end

    # Sesiones Londres y Nueva York para el resto de Forex y Metales
    for s_start, s_end in SESSIONS_GMT6:
        if s_start <= t <= s_end:
            return True
    return False


def load_retest_symbol_config(symbol: str) -> dict:
    """Carga configuración óptima desde config_scalp_retest_<SYMBOL>.json si existe."""
    sym_clean = symbol.replace("/", "").replace(".", "").upper()
    
    # Manejar sinónimos comunes (ej. GOLD/XAUUSD, USA100/USTEC/NAS100)
    candidates = [
        f"config_scalp_retest_{sym_clean}.json",
        f"config_scalp_retest_{'XAUUSD' if 'GOLD' in sym_clean else sym_clean}.json",
        f"config_scalp_retest_{'GOLD' if 'XAUUSD' in sym_clean else sym_clean}.json"
    ]
    if is_us_index(sym_clean):
        candidates.extend([
            "config_scalp_retest_USA100.json",
            "config_scalp_retest_USTEC.json",
            "config_scalp_retest_NAS100.json"
        ])

    defaults = {
        "rr_ratio": DEFAULT_RR,
        "pullback_pct": DEFAULT_PULLBACK,
        "lookback_swing": DEFAULT_LOOKBACK,
        "max_pullback_wait": DEFAULT_MAX_WAIT,
        "max_choch_wait": 8,
        "sl_atr_mult": DEFAULT_SL_ATR,
        "cooldown_minutes": DEFAULT_COOLDOWN,
    }

    for cfg_file in candidates:
        if os.path.exists(cfg_file):
            try:
                with open(cfg_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    p = data.get("parameters", {})
                    perf = data.get("performance", {})
                    loaded = {
                        "rr_ratio": float(p.get("rr_ratio", defaults["rr_ratio"])),
                        "pullback_pct": float(p.get("pullback_pct", defaults["pullback_pct"])),
                        "lookback_swing": int(p.get("lookback_swing", defaults["lookback_swing"])),
                        "max_pullback_wait": int(p.get("max_pullback_wait", defaults["max_pullback_wait"])),
                        "max_choch_wait": int(p.get("max_choch_wait", defaults["max_choch_wait"])),
                        "sl_atr_mult": float(p.get("sl_atr_mult", defaults["sl_atr_mult"])),
                        "cooldown_minutes": int(p.get("cooldown_bars", defaults["cooldown_minutes"])),
                    }
                    wr = perf.get("win_rate", 0)
                    pf = perf.get("profit_factor", 0)
                    print(f"[Config] ✓ {symbol}: Cargada configuración optimizada desde {cfg_file} -> "
                          f"R:R 1:{loaded['rr_ratio']} | Pullback: {int(loaded['pullback_pct']*100)}% | "
                          f"SL Buf: {loaded['sl_atr_mult']} ATR | Espera: {loaded['max_pullback_wait']}v | "
                          f"CHoCH: {loaded['max_choch_wait']}v (WR: {wr}% | PF: {pf})")
                    return loaded
            except Exception as e:
                print(f"[Config Error] Leyendo {cfg_file}: {e}")

    # Fallback predeterminado según el par
    if "XAU" in sym_clean or "GOLD" in sym_clean:
        defaults.update({"rr_ratio": 2.0, "pullback_pct": 0.38, "max_choch_wait": 10})
    elif "JPY" in sym_clean:
        defaults.update({"rr_ratio": 1.8, "pullback_pct": 0.38, "max_choch_wait": 8})
    elif "EUR" in sym_clean:
        defaults.update({"rr_ratio": 1.3, "pullback_pct": 0.50, "max_choch_wait": 8})
    elif is_us_index(sym_clean):
        defaults.update({"rr_ratio": 2.0, "pullback_pct": 0.618, "max_choch_wait": 10, "max_pullback_wait": 8, "sl_atr_mult": 0.3})

    print(f"[Config] {symbol}: Usando configuración por defecto calibrada -> R:R 1:{defaults['rr_ratio']} | Pullback: {int(defaults['pullback_pct']*100)}%")
    return defaults


def get_rates_df(symbol: str, timeframe, n_bars: int = 250) -> pd.DataFrame:
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n_bars)
    if rates is None or len(rates) == 0:
        return pd.DataFrame()
    df = pd.DataFrame(rates)
    df["datetime"] = pd.to_datetime(df["time"], unit="s")
    return df[["datetime", "open", "high", "low", "close", "tick_volume"]]


def calculate_lot_size(symbol: str, risk_cash: float, risk_dist: float) -> float:
    """Calcula el tamaño de lote exacto según las especificaciones del símbolo en MT5."""
    sym_info = mt5.symbol_info(symbol)
    if sym_info is None:
        return 0.01

    point = sym_info.point
    tick_value = sym_info.trade_tick_value
    tick_size = sym_info.trade_tick_size

    if tick_size == 0 or point == 0 or tick_value == 0:
        return 0.01

    ticks_at_risk = risk_dist / tick_size
    money_per_lot = ticks_at_risk * tick_value

    if money_per_lot <= 0:
        return 0.01

    lot = risk_cash / money_per_lot
    step = sym_info.volume_step if sym_info.volume_step > 0 else 0.01
    min_lot = sym_info.volume_min if sym_info.volume_min > 0 else 0.01
    max_lot = sym_info.volume_max if sym_info.volume_max > 0 else 100.0

    lot = round(lot / step) * step

    # Límite de seguridad por tamaño de cuenta (Max Lot Cap)
    # No permitir más de 0.50 lotes por cada 1,000 USD de balance para prevenir desastres por anomalías
    acc = mt5.account_info() if mt5 else None
    if acc and acc.balance > 0:
        safe_max_lot = max(min_lot, round((acc.balance / 1000.0) * 0.50, 2))
        lot = min(lot, safe_max_lot)

    lot = max(min_lot, min(max_lot, lot))
    return round(lot, 2)


def place_pending_limit_order(
    symbol: str,
    order_type: str,
    entry_price: float,
    sl: float,
    tp: float,
    risk_dist: float,
    rr_ratio: float,
    pullback_pct: float,
    dry_run: bool = False,
    macro_trend: str = "",
    audit_details: str = ""
):
    """Envía la orden límite pendiente (BUY_LIMIT o SELL_LIMIT) a MT5 con SL y TP prefijados."""
    sym_info = mt5.symbol_info(symbol)
    if not sym_info:
        print(f"Error: no se encontró info para {symbol}")
        return None

    if not sym_info.visible:
        mt5.symbol_select(symbol, True)

    digits = sym_info.digits
    point = sym_info.point or (10 ** -digits)
    spread_points = sym_info.spread if sym_info.spread else 15
    stops_level = sym_info.trade_stops_level if sym_info.trade_stops_level else 0

    # Piso de seguridad absoluto para Stop Loss: al menos 5 pips (50 puntos) o 2x spread + stops_level
    min_sl_points = max(50, stops_level + spread_points * 2)
    min_sl_dist = min_sl_points * point

    if risk_dist < min_sl_dist:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [SL FLOOR] {symbol}: SL detectado muy ajustado ({risk_dist:.5f} < mín {min_sl_dist:.5f}). Ampliando SL a distancia segura.")
        risk_dist = min_sl_dist
        if order_type == "BUY":
            sl = entry_price - min_sl_dist
            tp = entry_price + (min_sl_dist * rr_ratio)
        else:
            sl = entry_price + min_sl_dist
            tp = entry_price - (min_sl_dist * rr_ratio)

    account_info = mt5.account_info()
    balance = account_info.balance if account_info else 1000.0
    risk_cash = balance * RISK_PCT
    lot = calculate_lot_size(symbol, risk_cash, risk_dist)

    entry_price = round(entry_price, digits)
    sl = round(sl, digits)
    tp = round(tp, digits)

    tick = mt5.symbol_info_tick(symbol)
    if not tick:
        return None

    current_ask = round(tick.ask, digits)
    current_bid = round(tick.bid, digits)

    # Determinar si se envía como orden límite pendiente o a mercado si el precio ya está en descuento
    if order_type == "BUY":
        if entry_price >= current_ask:
            # El mercado ya está en o por debajo de nuestro precio límite; ejecutar a mercado
            action = mt5.TRADE_ACTION_DEAL
            mt5_type = mt5.ORDER_TYPE_BUY
            price_to_send = current_ask
            mode_desc = "EJECUCIÓN INMEDIATA (Mercado ya en descuento)"
        else:
            action = mt5.TRADE_ACTION_PENDING
            mt5_type = mt5.ORDER_TYPE_BUY_LIMIT
            price_to_send = entry_price
            mode_desc = f"BUY_LIMIT Pendiente (Retesteo {int(pullback_pct*100)}%)"
    else:  # SELL
        if entry_price <= current_bid:
            action = mt5.TRADE_ACTION_DEAL
            mt5_type = mt5.ORDER_TYPE_SELL
            price_to_send = current_bid
            mode_desc = "EJECUCIÓN INMEDIATA (Mercado ya en descuento)"
        else:
            action = mt5.TRADE_ACTION_PENDING
            mt5_type = mt5.ORDER_TYPE_SELL_LIMIT
            price_to_send = entry_price
            mode_desc = f"SELL_LIMIT Pendiente (Retesteo {int(pullback_pct*100)}%)"

    if dry_run:
        print(f"\n[DRY-RUN] Simulación de orden: {mode_desc} en {symbol} | Lote: {lot} | Precio: {price_to_send} | SL: {sl} | TP: {tp} | Macro: {macro_trend}")
        if audit_details:
            print(f"[DRY-RUN]   Auditoría: {audit_details}")
        if bot_logger:
            bot_logger.trade_event(
                symbol=symbol,
                event_type="ORDER_PENDING_DRY",
                ticket=999999,
                order_type=order_type,
                price=price_to_send,
                sl=sl,
                tp=tp,
                lots=lot,
                risk_dist=risk_dist,
                reason=f"DRY-RUN Retesteo {int(pullback_pct*100)}%",
                magic=MAGIC_NUMBER,
                rr_ratio=rr_ratio,
                macro_trend=macro_trend,
                details=audit_details
            )
        return {"ticket": 999999, "type": order_type, "entry": price_to_send, "sl": sl, "tp": tp, "lot": lot, "placed_time": datetime.now(), "is_dry": True}

    request = {
        "action": action,
        "symbol": symbol,
        "volume": lot,
        "type": mt5_type,
        "price": price_to_send,
        "sl": sl,
        "tp": tp,
        "deviation": 20,
        "magic": MAGIC_NUMBER,
        "comment": f"RETEST_{int(pullback_pct*100)}P_415",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    result = mt5.order_send(request)
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        request["type_filling"] = mt5.ORDER_FILLING_RETURN
        result = mt5.order_send(request)

    if result.retcode == mt5.TRADE_RETCODE_DONE:
        ticket = result.order
        now_str = datetime.now().strftime("%H:%M:%S")
        print(f"[{now_str}] ✓ ORDEN REGISTRADA: {mode_desc} {symbol} #{ticket} {lot}L @ {price_to_send} | SL: {sl} | TP: {tp} | Macro: {macro_trend}")
        if audit_details:
            print(f"[{now_str}]   Auditoría: {audit_details}")

        if bot_logger:
            bot_logger.trade_event(
                symbol=symbol,
                event_type="ORDER_PENDING" if action == mt5.TRADE_ACTION_PENDING else "ORDER_FILLED",
                ticket=ticket,
                order_type=order_type,
                price=price_to_send,
                sl=sl,
                tp=tp,
                lots=lot,
                risk_dist=risk_dist,
                reason=f"Retesteo Fibo {int(pullback_pct*100)}%",
                magic=MAGIC_NUMBER,
                rr_ratio=rr_ratio,
                macro_trend=macro_trend,
                details=audit_details
            )

        msg = (
            f"🎯 <b>SCALP-SURFER SMC — Orden Límite Retesteo</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"📌 <b>Tipo:</b> {mode_desc}\n"
            f"💎 <b>Símbolo:</b> {symbol}\n"
            f"📦 <b>Lote:</b> {lot:.2f} | 💵 <b>Riesgo:</b> ${risk_cash:.2f}\n"
            f"📍 <b>Precio Límite:</b> {price_to_send}\n"
            f"🛑 <b>Stop Loss:</b> {sl}\n"
            f"🎯 <b>Take Profit:</b> {tp} (R:R 1:{rr_ratio})\n"
            f"🧭 <b>Macro:</b> {macro_trend}\n"
            f"📋 <b>Detalle:</b> <code>{audit_details}</code>\n"
            f"🆔 <b>Ticket MT5:</b> #{ticket}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Entrada con descuento para máxima rentabilidad y mínimo drawdown.</i>"
        )
        send_telegram(msg)
        return {
            "ticket": ticket,
            "type": order_type,
            "entry": price_to_send,
            "sl": sl,
            "tp": tp,
            "lot": lot,
            "placed_time": datetime.now(),
            "is_dry": False,
            "is_pending": (action == mt5.TRADE_ACTION_PENDING)
        }
    else:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Error al enviar orden {symbol}: retcode={result.retcode}, comment={result.comment}")
        return None


def cancel_pending_order(ticket: int, symbol: str, reason: str, dry_run: bool = False):
    """Cancela una orden pendiente que expiró o cuya estructura se invalidó."""
    if dry_run:
        print(f"[DRY-RUN] Cancelación simulada de orden #{ticket} en {symbol} ({reason})")
        if bot_logger:
            bot_logger.trade_event(symbol=symbol, event_type="ORDER_CANCELLED_DRY", ticket=ticket, reason=reason, magic=MAGIC_NUMBER)
        return True

    request = {
        "action": mt5.TRADE_ACTION_REMOVE,
        "order": ticket,
    }
    res = mt5.order_send(request)
    if res and res.retcode == mt5.TRADE_RETCODE_DONE:
        now_str = datetime.now().strftime("%H:%M:%S")
        print(f"[{now_str}] ✕ Orden límite #{ticket} en {symbol} cancelada ({reason}).")
        msg = f"⏳ <b>Orden Límite #{ticket} Cancelada ({symbol})</b>\nMotivo: <i>{reason}</i>"
        send_telegram(msg)
        if bot_logger:
            bot_logger.trade_event(symbol=symbol, event_type="ORDER_CANCELLED", ticket=ticket, reason=reason, magic=MAGIC_NUMBER)
        return True
    return False


def monitor_pending_order(symbol: str, sym_state: dict, dry_run: bool = False):
    """Monitorea la orden pendiente colocada para detectar llenado, expiración o invalidación."""
    pending_info = sym_state.get("active_limit_order")
    if not pending_info:
        return

    ticket = pending_info["ticket"]
    cfg = sym_state["config"]
    max_wait_minutes = cfg["max_pullback_wait"]

    # 1. Verificar tiempo de expiración
    elapsed_min = (datetime.now() - pending_info["placed_time"]).total_seconds() / 60.0
    if elapsed_min > max_wait_minutes:
        cancel_pending_order(ticket, symbol, f"Expiró tiempo de espera ({elapsed_min:.1f}m > {max_wait_minutes}m)", dry_run)
        sym_state["active_limit_order"] = None
        return

    if dry_run:
        return

    # 2. Consultar estado en MT5
    pending_orders = mt5.orders_get(ticket=ticket)
    if pending_orders:
        # La orden sigue pendiente en el libro del broker
        tick = mt5.symbol_info_tick(symbol)
        if tick:
            # Comprobar si el precio perforó el SL antes de retestear
            if pending_info["type"] == "BUY" and tick.bid <= pending_info["sl"]:
                cancel_pending_order(ticket, symbol, "Precio perforó Stop Loss antes de entrar", dry_run)
                sym_state["active_limit_order"] = None
            elif pending_info["type"] == "SELL" and tick.ask >= pending_info["sl"]:
                cancel_pending_order(ticket, symbol, "Precio perforó Stop Loss antes de entrar", dry_run)
                sym_state["active_limit_order"] = None
            # Comprobar si el precio despegó directo al TP sin dar retroceso
            elif pending_info["type"] == "BUY" and tick.bid >= pending_info["tp"]:
                cancel_pending_order(ticket, symbol, "Precio alcanzó TP directo sin dar pullback", dry_run)
                sym_state["active_limit_order"] = None
            elif pending_info["type"] == "SELL" and tick.ask <= pending_info["tp"]:
                cancel_pending_order(ticket, symbol, "Precio alcanzó TP directo sin dar pullback", dry_run)
                sym_state["active_limit_order"] = None
    else:
        # La orden ya no está pendiente; verificar si se convirtió en posición activa (llena)
        positions = mt5.positions_get(symbol=symbol)
        filled = False
        if positions:
            for p in positions:
                if p.magic == MAGIC_NUMBER:
                    filled = True
                    break
        if filled:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚡ ¡ORDEN RETESTEO #{ticket} LLENADA! Posición activa en {symbol}.")
            send_telegram(f"⚡ <b>Orden #{ticket} Ejecutada en MT5</b>\nPosición activa en <b>{symbol}</b>.")
            if bot_logger:
                bot_logger.trade_event(symbol=symbol, event_type="ORDER_FILLED", ticket=ticket, reason="Orden límite ejecutada a mercado", magic=MAGIC_NUMBER)
            sym_state["last_trade_time"] = datetime.now()
        sym_state["active_limit_order"] = None


def analyze_symbol(symbol: str, state: dict, dry_run: bool = False):
    """Analiza tendencia 15M/1H y gatilla órdenes de retesteo en 1M."""
    if symbol not in state:
        cfg = load_retest_symbol_config(symbol)
        state[symbol] = {
            "config": cfg,
            "pending_sweep": None,
            "active_limit_order": None,
            "last_trade_time": None,
            "last_processed_1m": None,
        }

    sym_state = state[symbol]
    cfg = sym_state["config"]

    # Monitorear orden pendiente si existe
    if sym_state.get("active_limit_order"):
        monitor_pending_order(symbol, sym_state, dry_run)
        return

    # Verificar si ya hay posición abierta
    if not dry_run and mt5:
        positions = mt5.positions_get(symbol=symbol)
        if positions:
            for pos in positions:
                if pos.magic == MAGIC_NUMBER:
                    return

    # Comprobar cooldown tras trade
    if sym_state["last_trade_time"]:
        if (datetime.now() - sym_state["last_trade_time"]).total_seconds() < (cfg["cooldown_minutes"] * 60):
            return

    # 0. Filtro de Noticias de Alto Impacto (NFP, CPI, FOMC, etc.)
    if economic_cal:
        is_news_blocked, news_reason = economic_cal.is_news_blackout(symbol, datetime.now(timezone.utc))
        if is_news_blocked:
            # Si había orden pendiente antes de la noticia, cancelarla preventivamente
            if sym_state.get("active_limit_order"):
                order_ticket = sym_state["active_limit_order"]["ticket"]
                cancel_req = {
                    "action": mt5.TRADE_ACTION_REMOVE,
                    "order": order_ticket,
                    "comment": "Cancelada por protección de noticias de Alto Impacto",
                }
                res = mt5.order_send(cancel_req)
                if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ Orden #{order_ticket} en {symbol} cancelada preventivamente ante noticia: {news_reason}")
                    send_telegram(f"⚠️ <b>Orden límite en {symbol} cancelada</b> preventivamente ante evento macro:\n<i>{news_reason}</i>")
                sym_state["active_limit_order"] = None

            if sym_state.get("pending_sweep"):
                sym_state["pending_sweep"] = None

            now_ts = time.time()
            if now_ts - sym_state.get("last_news_warn_time", 0) > 900:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] ⏸️ {symbol}: Operativa en pausa por Noticias de Alto Impacto -> {news_reason}")
                sym_state["last_news_warn_time"] = now_ts
            return

    # 0.1 Filtro de Spread Dinámico MT5
    if mt5:
        sym_info = mt5.symbol_info(symbol)
        if sym_info is not None and sym_info.visible:
            current_spread = sym_info.spread
            spread_ok, curr_s, max_s = is_spread_acceptable(symbol, current_spread)
            if not spread_ok:
                now_ts = time.time()
                if now_ts - sym_state.get("last_spread_warn_time", 0) > 300:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ {symbol}: Spread excesivo ({curr_s} pts > máx {max_s} pts). Entrada bloqueada.")
                sym_state["last_spread_warn_time"] = now_ts
                return

    # 1. Semáforo Intermedio 15M (Vela cerrada confirmada iloc[-2])
    df_15m = get_rates_df(symbol, mt5.TIMEFRAME_M15, 250) if mt5 else pd.DataFrame()
    if df_15m.empty or len(df_15m) < 200:
        return

    df_15m["ema50"] = df_15m["close"].ewm(span=50, adjust=False).mean()
    df_15m["ema200"] = df_15m["close"].ewm(span=200, adjust=False).mean()

    c15 = df_15m["close"].iloc[-2]
    ema50_15 = df_15m["ema50"].iloc[-2]
    ema200_15 = df_15m["ema200"].iloc[-2]

    is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
    is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

    # 1.1 Filtro Macro 1H (Vela cerrada confirmada iloc[-2])
    df_1h = get_rates_df(symbol, mt5.TIMEFRAME_H1, 100)
    if not df_1h.empty and len(df_1h) >= 50:
        df_1h["ema20"] = df_1h["close"].ewm(span=20, adjust=False).mean()
        df_1h["ema50"] = df_1h["close"].ewm(span=50, adjust=False).mean()

        c1h = df_1h["close"].iloc[-2]
        ema20_1h = df_1h["ema20"].iloc[-2]
        ema50_1h = df_1h["ema50"].iloc[-2]

        if is_bull_macro and (c1h < ema20_1h and c1h < ema50_1h):
            is_bull_macro = False
        if is_bear_macro and (c1h > ema20_1h and c1h > ema50_1h):
            is_bear_macro = False

    if not is_bull_macro and not is_bear_macro:
        return

    macro_info = f"15M:(Close {c15:.4f} | EMA50 {ema50_15:.4f} / EMA200 {ema200_15:.4f})"
    if not df_1h.empty and len(df_1h) >= 50:
        macro_info += f" | 1H:(Close {c1h:.4f} | EMA20 {ema20_1h:.4f} / EMA50 {ema50_1h:.4f})"

    # 2. Velas 1M para Gatillo Sweep + CHoCH
    lookback = cfg["lookback_swing"]
    df_1m = get_rates_df(symbol, mt5.TIMEFRAME_M1, 100)
    if df_1m.empty or len(df_1m) < (lookback + 15):
        return

    last_candle = df_1m.iloc[-2]
    candle_time = last_candle["datetime"]

    if sym_state["last_processed_1m"] == candle_time:
        return
    sym_state["last_processed_1m"] = candle_time

    # ATR(14) en 1M
    high_low = df_1m["high"] - df_1m["low"]
    high_close = (df_1m["high"] - df_1m["close"].shift(1)).abs()
    low_close = (df_1m["low"] - df_1m["close"].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(14).mean().iloc[-2]

    if np.isnan(atr) or atr <= 0:
        return

    c = last_candle["close"]
    h = last_candle["high"]
    l = last_candle["low"]

    prev_window = df_1m.iloc[-2 - lookback : -2]
    recent_low = prev_window["low"].min()
    recent_high = prev_window["high"].max()

    pending = sym_state["pending_sweep"]

    # PASO 1: Detectar Barrida (Sweep)
    if is_bull_macro and (l < recent_low):
        micro_high = prev_window["high"].iloc[-5:].max()
        sym_state["pending_sweep"] = {
            "type": "BULL",
            "time": candle_time,
            "bars_count": 0,
            "sweep_low": l,
            "target_high": micro_high,
            "recent_low": recent_low,
            "macro_info": macro_info,
        }
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Barrida bajista detectada ({l:.2f} < {recent_low:.2f}). Esperando CHoCH > {micro_high:.2f}...")
        return

    elif is_bear_macro and (h > recent_high):
        micro_low = prev_window["low"].iloc[-5:].min()
        sym_state["pending_sweep"] = {
            "type": "BEAR",
            "time": candle_time,
            "bars_count": 0,
            "sweep_high": h,
            "target_low": micro_low,
            "recent_high": recent_high,
            "macro_info": macro_info,
        }
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Barrida alcista detectada ({h:.2f} > {recent_high:.2f}). Esperando CHoCH < {micro_low:.2f}...")
        return

    # PASO 2: Confirmar CHoCH y CALCULAR ORDEN LÍMITE DE RETESTEO
    if pending:
        pending["bars_count"] += 1
        if pending["bars_count"] > cfg.get("max_choch_wait", 8):
            sym_state["pending_sweep"] = None
            return

        pullback_pct = cfg["pullback_pct"]
        sl_atr_mult = cfg["sl_atr_mult"]
        rr_ratio = cfg["rr_ratio"]

        if pending["type"] == "BULL":
            pending["sweep_low"] = min(pending["sweep_low"], l)
            if c > pending["target_high"]:
                # ¡CHoCH confirmado! Calcular precio con descuento
                impulse_low = pending["sweep_low"]
                impulse_high = c
                entry_target = impulse_low + (pullback_pct * (impulse_high - impulse_low))
                sl = impulse_low - (sl_atr_mult * atr)
                risk_dist = entry_target - sl

                # Piso de seguridad SL Floor
                sym_info = mt5.symbol_info(symbol) if mt5 else None
                point = sym_info.point if sym_info else 0.00001
                spread_pts = sym_info.spread if sym_info else 15
                stops_lvl = sym_info.trade_stops_level if sym_info else 0
                min_sl_pts = max(50, stops_lvl + spread_pts * 2)
                min_sl_dist = max(0.50 * atr, min_sl_pts * point)

                if risk_dist < min_sl_dist:
                    sl = entry_target - min_sl_dist
                    risk_dist = min_sl_dist

                if risk_dist > (0.25 * atr):
                    tp = entry_target + (risk_dist * rr_ratio)
                    audit_details = (
                        f"Surfer BUY | SweepLow:{pending['sweep_low']:.5f} < {pending.get('recent_low', 0.0):.5f} | "
                        f"CHoCH:{pending['target_high']:.5f} (break:{c:.5f}) | Pullback:{int(pullback_pct*100)}% | "
                        f"ATR1M:{atr:.5f} | {pending.get('macro_info', '')}"
                    )
                    order_info = place_pending_limit_order(
                        symbol, "BUY", entry_target, sl, tp, risk_dist, rr_ratio, pullback_pct, dry_run,
                        macro_trend="BULL", audit_details=audit_details
                    )
                    if order_info:
                        sym_state["active_limit_order"] = order_info
                sym_state["pending_sweep"] = None

        elif pending["type"] == "BEAR":
            pending["sweep_high"] = max(pending["sweep_high"], h)
            if c < pending["target_low"]:
                impulse_high = pending["sweep_high"]
                impulse_low = c
                entry_target = impulse_high - (pullback_pct * (impulse_high - impulse_low))
                sl = impulse_high + (sl_atr_mult * atr)
                risk_dist = sl - entry_target

                # Piso de seguridad SL Floor
                sym_info = mt5.symbol_info(symbol) if mt5 else None
                point = sym_info.point if sym_info else 0.00001
                spread_pts = sym_info.spread if sym_info else 15
                stops_lvl = sym_info.trade_stops_level if sym_info else 0
                min_sl_pts = max(50, stops_lvl + spread_pts * 2)
                min_sl_dist = max(0.50 * atr, min_sl_pts * point)

                if risk_dist < min_sl_dist:
                    sl = entry_target + min_sl_dist
                    risk_dist = min_sl_dist

                if risk_dist > (0.25 * atr):
                    tp = entry_target - (risk_dist * rr_ratio)
                    audit_details = (
                        f"Surfer SELL | SweepHigh:{pending['sweep_high']:.5f} > {pending.get('recent_high', 0.0):.5f} | "
                        f"CHoCH:{pending['target_low']:.5f} (break:{c:.5f}) | Pullback:{int(pullback_pct*100)}% | "
                        f"ATR1M:{atr:.5f} | {pending.get('macro_info', '')}"
                    )
                    order_info = place_pending_limit_order(
                        symbol, "SELL", entry_target, sl, tp, risk_dist, rr_ratio, pullback_pct, dry_run,
                        macro_trend="BEAR", audit_details=audit_details
                    )
                    if order_info:
                        sym_state["active_limit_order"] = order_info
                sym_state["pending_sweep"] = None


def main():
    global RISK_PCT
    parser = argparse.ArgumentParser(description="Bot Scalp-Surfer SMC Auto-Execution con Retesteo Post-CHoCH (MT5)")
    parser.add_argument("--symbols", nargs="+", default=["XAUUSD", "EURUSD", "USDJPY", "USA100"], help="Lista de símbolos a operar en MT5")
    parser.add_argument("--risk", type=float, default=RISK_PCT, help="Riesgo porcentual por trade (ej. 0.01 para 1 por ciento)")
    parser.add_argument("--force", action="store_true", help="Ignorar filtro de sesiones de horario Londres/NY")
    parser.add_argument("--dry-run", action="store_true", help="Modo simulación sin enviar órdenes reales a MT5")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar filtro automático de noticias de alto impacto")
    parser.add_argument("--no-file-log", action="store_true", help="Desactivar guardado automático de archivo log en disco")
    args = parser.parse_args()

    global bot_logger
    bot_logger = BotLogger(bot_name="scalp_retest", enable_tee=(not args.no_file_log))

    RISK_PCT = args.risk

    global economic_cal
    economic_cal = None
    if not args.no_news_filter:
        economic_cal = EconomicCalendar()
        economic_cal.fetch_calendar()

    print("=" * 65)
    print("   SCALP-SURFER SMC — BOT MT5 RETESTEO POST-CHOCH (LÍMITE)")
    print("=" * 65)

    if mt5 is None:
        print("Error: La librería MetaTrader5 no está instalada.")
        print("Ejecuta: pip install MetaTrader5")
        sys.exit(1)

    if not mt5.initialize():
        print(f"Error al conectar con MetaTrader 5: {mt5.last_error()}")
        sys.exit(1)

    acc = mt5.account_info()
    if acc:
        print(f"Conectado a MT5 exitosamente:")
        print(f"  Cuenta  : #{acc.login} ({acc.company})")
        print(f"  Servidor: {acc.server}")
        print(f"  Balance : ${acc.balance:,.2f} {acc.currency}")
        print(f"  Apalancamiento: 1:{acc.leverage}")
    else:
        print("Conectado a MT5.")

    print(f"Símbolos activos : {', '.join(args.symbols)}")
    print(f"Riesgo por trade : {RISK_PCT * 100:.1f}%")
    print(f"Modo de orden    : Límite con Descuento (Pullback Fibo)")
    print(f"Filtro Noticias  : {'Desactivado (--no-news-filter)' if args.no_news_filter else 'Activo (NFP, CPI, FOMC, Tasas + Spread Dinámico)'}")
    print(f"Dry-Run          : {'Sí (Simulación)' if args.dry_run else 'No (Órdenes reales)'}")
    print(f"Filtro Sesiones  : {'Desactivado (--force)' if args.force else 'Activo (Londres / NY)'}")
    print("=" * 65 + "\n")

    acc_login = acc.login if acc else 'Demo'
    acc_bal = acc.balance if acc else 1000.0
    startup_msg = (
        "🤖 <b>Bot MT5 SCALP-SURFER Retesteo Iniciado</b>\n"
        f"Cuenta: #{acc_login} | Balance: ${acc_bal:,.2f}\n"
        f"Símbolos: {', '.join(args.symbols)}\n"
        f"Modo: <b>Órdenes Límite de Retesteo (Pullback)</b>\n"
        f"Filtros: 1H iloc[-2] | 15M iloc[-2] | Riesgo: {RISK_PCT*100:.1f}%"
    )
    send_telegram(startup_msg)

    state = {}
    try:
        while True:
            now_sv = datetime.now(EL_SALVADOR_TZ)
            for sym in args.symbols:
                if args.force or in_session(now_sv, sym):
                    analyze_symbol(sym, state, args.dry_run)

            time.sleep(2)  # Escaneo cada 2 segundos
    except KeyboardInterrupt:
        print("\nDeteniendo bot...")
    finally:
        mt5.shutdown()
        print("Conexión con MetaTrader 5 cerrada.")


if __name__ == "__main__":
    main()
