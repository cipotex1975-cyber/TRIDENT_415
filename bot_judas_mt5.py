"""
BOT JUDAS SWING - AUTO-EJECUCIÓN MT5 (FRANKFURT & LONDRES OPENING SWEEP)
Captura la manipulación institucional de apertura europea (01:00 - 03:30 GMT-6) que barre
la liquidez del rango asiático (18:00 - 01:00 GMT-6) y ejecuta la reversión/expansión.

Características clave:
1. Magic Number exclusivo: 415003 (convive en simultáneo con Trident 415001 y Scalp-Surfer 415002)
2. Lee automáticamente las configuraciones optimizadas config_judas_<SYMBOL>.json
3. Modos de entrada dual: Re-entry al cierre o Retesteo Límite al nivel asiático
4. Modos de Target: Asia Opposite (extremo contrario) o R:R fijo prefijado
5. Salida obligatoria Pre-NY (06:00 GMT-6) para proteger capital antes de Wall Street
6. Sistema completo de logging y auditoría persistente (logs/judas_*.log y logs/judas_trades.csv)
7. Filtro de noticias macroeconómicas europeas (news_filter.py)
"""

import argparse
import html
import json
import math
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, time as dtime, timedelta, timezone

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from bot_logger import BotLogger
from news_filter import EconomicCalendar, is_spread_acceptable

try:
    import MetaTrader5 as mt5
    TIMEFRAME_M1 = mt5.TIMEFRAME_M1
    TIMEFRAME_H1 = mt5.TIMEFRAME_H1
except (ImportError, AttributeError):
    mt5 = None
    TIMEFRAME_M1 = 1
    TIMEFRAME_H1 = 16385

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Ventanas horarias clave (GMT-6)
ASIA_START = dtime(18, 0)
ASIA_END   = dtime(1, 0)
JUDAS_START = dtime(1, 0)
JUDAS_END   = dtime(3, 30)
PRE_NY_EXIT = dtime(6, 0)

MAGIC_NUMBER = 415003
bot_logger: BotLogger = None
DEFAULT_RR = 2.0
DEFAULT_TARGET_MODE = "rr"
DEFAULT_MIN_SWEEP_ATR = 0.5
DEFAULT_MAX_SWEEP_ATR = 1.2
DEFAULT_SL_ATR = 0.3
DEFAULT_ENTRY_MODE = "reentry"
DEFAULT_MAX_WAIT_RETEST = 5
DEFAULT_MAX_ASIA_MULT = 2.0
RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))

TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(msg: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        with urllib.request.urlopen(req, data=payload, context=ctx, timeout=5) as r:
            pass
    except urllib.error.HTTPError as he:
        if he.code == 400:
            try:
                plain_msg = re.sub(r'<[^>]+>', '', msg)
                payload = json.dumps({"chat_id": TELEGRAM_CHAT_ID, "text": plain_msg}).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, data=payload, context=ctx, timeout=5) as r:
                    pass
            except Exception as e2:
                print(f"[Telegram Error Retry] {e2}")
        else:
            print(f"[Telegram Error] {he}")
    except Exception as e:
        print(f"[Telegram Error] {e}")


def load_judas_symbol_config(symbol: str) -> dict:
    """Carga configuración óptima desde config_judas_<SYMBOL>.json si existe."""
    sym_clean = symbol.replace("/", "").replace(".", "").upper()
    config_file = f"config_judas_{sym_clean}.json"

    default_conf = {
        "rr_ratio": DEFAULT_RR,
        "target_mode": DEFAULT_TARGET_MODE,
        "min_sweep_atr": DEFAULT_MIN_SWEEP_ATR,
        "max_sweep_atr": DEFAULT_MAX_SWEEP_ATR,
        "sl_atr_mult": DEFAULT_SL_ATR,
        "entry_mode": DEFAULT_ENTRY_MODE,
        "max_wait_retest": DEFAULT_MAX_WAIT_RETEST,
        "max_asia_range_mult": DEFAULT_MAX_ASIA_MULT
    }

    if os.path.exists(config_file):
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                params = data.get("parameters", {})
                print(f"[Config] ✓ Cargada configuración optimizada para {symbol} desde '{config_file}'")
                return {
                    "rr_ratio": float(params.get("rr_ratio", DEFAULT_RR)),
                    "target_mode": str(params.get("target_mode", DEFAULT_TARGET_MODE)),
                    "min_sweep_atr": float(params.get("min_sweep_atr", DEFAULT_MIN_SWEEP_ATR)),
                    "max_sweep_atr": float(params.get("max_sweep_atr", DEFAULT_MAX_SWEEP_ATR)),
                    "sl_atr_mult": float(params.get("sl_atr_mult", DEFAULT_SL_ATR)),
                    "entry_mode": str(params.get("entry_mode", DEFAULT_ENTRY_MODE)),
                    "max_wait_retest": int(params.get("max_wait_retest", DEFAULT_MAX_WAIT_RETEST)),
                    "max_asia_range_mult": float(params.get("max_asia_range_mult", DEFAULT_MAX_ASIA_MULT))
                }
        except Exception as e:
            print(f"[Config Warning] Error al leer {config_file}: {e}. Usando valores por defecto.")

    return default_conf


def find_broker_symbol(symbol: str) -> str:
    """Mapea símbolos genéricos al ticker exacto del broker en MT5."""
    if mt5 is None:
        return symbol

    sym_info = mt5.symbol_info(symbol)
    if sym_info is not None:
        return symbol

    # Variaciones con sufijos comunes (.pro, .m, .r, #, etc.)
    clean = symbol.replace("/", "").replace(".", "").upper()
    all_symbols = mt5.symbols_get()
    if all_symbols:
        for s in all_symbols:
            s_name = s.name.upper()
            if clean in s_name or s_name in clean:
                return s.name

    return symbol


def calculate_lot_size(symbol: str, risk_cash: float, risk_dist: float) -> float:
    """Calcula el tamaño de lote exacto según las especificaciones del símbolo en MT5."""
    sym_info = mt5.symbol_info(symbol)
    if sym_info is None or risk_dist <= 0:
        return 0.01

    point = sym_info.point
    contract_size = sym_info.trade_contract_size
    sl_points = risk_dist / point

    # Estimación de valor por punto
    tick_val = sym_info.trade_tick_value or 1.0
    tick_sz = sym_info.trade_tick_size or point
    point_value = tick_val * (point / tick_sz)

    loss_per_lot = sl_points * point_value
    if loss_per_lot <= 0:
        return sym_info.volume_min

    raw_lots = risk_cash / loss_per_lot
    step = sym_info.volume_step or 0.01
    lots = math.floor(raw_lots / step) * step

    # Límite de seguridad por tamaño de cuenta (Max Lot Cap)
    # No permitir más de 0.50 lotes por cada 1,000 USD de balance para prevenir desastres por anomalías
    acc = mt5.account_info()
    if acc and acc.balance > 0:
        safe_max_lot = max(sym_info.volume_min, round((acc.balance / 1000.0) * 0.50, 2))
        lots = min(lots, safe_max_lot)

    lots = max(sym_info.volume_min, min(lots, sym_info.volume_max))
    return round(lots, 2)


def get_candles(symbol: str, timeframe, n_bars: int = 500):
    """Obtiene velas históricas de MT5 en una lista de tuplas."""
    if mt5 is None:
        return []
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n_bars)
    if rates is None or len(rates) == 0:
        return []

    candles = []
    for r in rates:
        dt = datetime.fromtimestamp(r["time"], tz=timezone.utc).astimezone(EL_SALVADOR_TZ).replace(tzinfo=None)
        candles.append((dt, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["tick_volume"])))
    return candles


def calculate_atr_wilder(candles: list, period: int = 14) -> float:
    """Calcula ATR de Wilder sobre las últimas velas."""
    if len(candles) < period + 1:
        return 0.0

    trs = []
    for i in range(1, len(candles)):
        c_prev = candles[i - 1][4]
        h = candles[i][2]
        l = candles[i][3]
        tr = max(h - l, abs(h - c_prev), abs(l - c_prev))
        trs.append(tr)

    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    return atr


def calculate_ema(closes: list, period: int) -> float:
    """Calcula la media móvil exponencial (EMA) para una serie de precios."""
    if len(closes) < period:
        return 0.0
    k = 2.0 / (period + 1.0)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = price * k + ema * (1.0 - k)
    return ema


def get_macro_trend_h1(candles_h1: list) -> tuple:
    """
    Determina la tendencia macro en H1 usando EMA 20 y EMA 50.
    Retorna: (macro_trend, ema20, ema50, description)
    macro_trend: 'BULL', 'BEAR' o 'NEUTRAL'
    """
    if len(candles_h1) < 55:
        return ("NEUTRAL", 0.0, 0.0, "H1 datos insuficientes")

    closes = [c[4] for c in candles_h1]
    ema20 = calculate_ema(closes, 20)
    ema50 = calculate_ema(closes, 50)
    last_close = closes[-2] if len(closes) >= 2 else closes[-1]

    if last_close > ema20 and ema20 > ema50:
        return ("BULL", ema20, ema50, f"H1 Alcista (Close {last_close:.5f} > EMA20 {ema20:.5f} > EMA50 {ema50:.5f})")
    elif last_close < ema20 and ema20 < ema50:
        return ("BEAR", ema20, ema50, f"H1 Bajista (Close {last_close:.5f} < EMA20 {ema20:.5f} < EMA50 {ema50:.5f})")
    else:
        return ("NEUTRAL", ema20, ema50, f"H1 Rango/Neutro (EMA20 {ema20:.5f}, EMA50 {ema50:.5f})")


def analyze_judas_for_symbol(symbol: str, state: dict, dry_run: bool = False, enable_macro_filter: bool = True):
    """Analiza la estructura de mercado y ejecuta la estrategia Judas Swing."""
    if symbol not in state:
        state[symbol] = {
            "config": load_judas_symbol_config(symbol),
            "cycle_date": None,
            "cycle_traded": False,
            "asia_high": None,
            "asia_low": None,
            "asia_range": None,
            "swept_high": False,
            "sweep_high_price": -math.inf,
            "swept_low": False,
            "sweep_low_price": math.inf,
            "pending_limit_ticket": None
        }

    sym_state = state[symbol]
    conf = sym_state["config"]
    now_dt = datetime.now(EL_SALVADOR_TZ).replace(tzinfo=None)
    now_time = now_dt.time()
    today_cycle = (now_dt + timedelta(hours=7)).date()

    # Detección de nuevo ciclo operativo
    if sym_state["cycle_date"] != today_cycle:
        sym_state["cycle_date"] = today_cycle
        sym_state["cycle_traded"] = False
        sym_state["asia_high"] = None
        sym_state["asia_low"] = None
        sym_state["asia_range"] = None
        sym_state["swept_high"] = False
        sym_state["sweep_high_price"] = -math.inf
        sym_state["swept_low"] = False
        sym_state["sweep_low_price"] = math.inf
        sym_state["pending_limit_ticket"] = None

    # 1. Comprobar si ya existe posición abierta o pendiente para este símbolo con nuestro Magic Number
    positions = mt5.positions_get(symbol=symbol) if not dry_run else []
    my_positions = [p for p in positions if p.magic == MAGIC_NUMBER] if positions else []

    orders = mt5.orders_get(symbol=symbol) if not dry_run else []
    my_pending = [o for o in orders if o.magic == MAGIC_NUMBER] if orders else []

    # Gestión de salida obligatoria Pre-NY (06:00 GMT-6) y cancelación de órdenes pendientes
    if now_time >= PRE_NY_EXIT:
        if my_pending:
            for ord in my_pending:
                print(f"[{symbol}] [PRE-NY EXIT] Cancelando orden límite pendiente #{ord.ticket}...")
                mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": ord.ticket})
                if bot_logger:
                    bot_logger.trade_event(
                        symbol=symbol,
                        magic=MAGIC_NUMBER,
                        event_type="ORDER_CANCELLED",
                        ticket=ord.ticket,
                        reason="PRE_NY_TIMEOUT"
                    )
        if my_positions:
            for pos in my_positions:
                print(f"[{symbol}] [PRE-NY EXIT] Hora {now_time.strftime('%H:%M')} >= 06:00 GMT-6. Cerrando posición #{pos.ticket}...")
                close_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
                tick = mt5.symbol_info_tick(symbol)
                close_price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask

                req = {
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": symbol,
                    "volume": pos.volume,
                    "type": close_type,
                    "position": pos.ticket,
                    "price": close_price,
                    "deviation": 20,
                    "magic": MAGIC_NUMBER,
                    "comment": "Judas Pre-NY Close",
                    "type_time": mt5.ORDER_TIME_GTC,
                    "type_filling": mt5.ORDER_FILLING_IOC,
                }
                res = mt5.order_send(req)
                if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                    print(f"[{symbol}] ✓ Posición #{pos.ticket} cerrada exitosamente.")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            magic=MAGIC_NUMBER,
                            event_type="CLOSE",
                            ticket=pos.ticket,
                            order_type="CLOSE",
                            price=close_price,
                            lots=pos.volume,
                            pnl=pos.profit,
                            reason="PRE_NY_CLOSE"
                        )
        return

    # Timeout de órdenes pendientes si superan max_wait_retest minutos
    if my_pending:
        now_ts = datetime.now().timestamp()
        timeout_sec = conf.get("max_wait_retest", 5) * 60
        for ord in my_pending:
            if (now_ts - ord.time_setup) >= timeout_sec:
                print(f"[{symbol}] ⏱️ Cancelando orden límite #{ord.ticket} por timeout de retesteo (> {conf.get('max_wait_retest', 5)} min)...")
                mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": ord.ticket})
                if bot_logger:
                    bot_logger.trade_event(
                        symbol=symbol,
                        magic=MAGIC_NUMBER,
                        event_type="ORDER_CANCELLED",
                        ticket=ord.ticket,
                        reason="RETEST_TIMEOUT"
                    )

    # Si ya hay posición abierta, orden pendiente activa o ya se operó hoy, no buscar nuevas entradas
    if my_positions or my_pending or sym_state["cycle_traded"]:
        return

    # 2. Rastrear velas M1 para definir el Rango Asiático (18:00 a 01:00 GMT-6)
    m1_candles = get_candles(symbol, TIMEFRAME_M1, n_bars=600)
    if len(m1_candles) < 60:
        return

    # Extraer velas que correspondan al rango asiático del ciclo actual
    asia_candles = [c for c in m1_candles if (c[0] + timedelta(hours=7)).date() == today_cycle and ((c[0].time() >= ASIA_START) or (c[0].time() < ASIA_END))]
    if len(asia_candles) >= 30 and sym_state["asia_high"] is None:
        sym_state["asia_high"] = max(c[2] for c in asia_candles)
        sym_state["asia_low"] = min(c[3] for c in asia_candles)
        sym_state["asia_range"] = sym_state["asia_high"] - sym_state["asia_low"]
        print(f"[{symbol}] [Rango Asiático Consolidado] High: {sym_state['asia_high']:.5f} | Low: {sym_state['asia_low']:.5f} | Rango: {sym_state['asia_range']:.5f}")

    # Si aún no tenemos Rango Asiático confirmado, esperar
    if sym_state["asia_high"] is None:
        return

    # Comprobar filtro de compresión de Asia y calcular tendencia macro H1
    h1_candles = get_candles(symbol, TIMEFRAME_H1, n_bars=100)
    atr_1h = calculate_atr_wilder(h1_candles, 14)
    atr_1m = calculate_atr_wilder(m1_candles, 14)

    if atr_1h <= 0 or atr_1m <= 0:
        return

    if sym_state["asia_range"] > conf["max_asia_range_mult"] * atr_1h:
        # Rango anormalmente amplio
        return

    macro_trend, ema20_h1, ema50_h1, macro_desc = get_macro_trend_h1(h1_candles)

    # 3. Ventana de Manipulación Judas (01:00 a 03:30 GMT-6)
    if not (JUDAS_START <= now_time <= JUDAS_END):
        return

    last_closed = m1_candles[-2]
    curr_forming = m1_candles[-1]

    # Rastrear barridas
    if curr_forming[2] > sym_state["asia_high"]:
        sym_state["swept_high"] = True
        if curr_forming[2] > sym_state["sweep_high_price"]:
            sym_state["sweep_high_price"] = curr_forming[2]

    if curr_forming[3] < sym_state["asia_low"]:
        sym_state["swept_low"] = True
        if curr_forming[3] < sym_state["sweep_low_price"]:
            sym_state["sweep_low_price"] = curr_forming[3]

    min_sweep_dist = conf["min_sweep_atr"] * atr_1m
    max_sweep_dist = conf["max_sweep_atr"] * atr_1h

    # Calcular distancia mínima de Stop Loss segura para evitar micro-stops de ruido / spread
    sym_info = mt5.symbol_info(symbol) if not dry_run else None
    point = sym_info.point if sym_info else 0.00001
    spread_points = sym_info.spread if sym_info else 15
    stops_level = sym_info.trade_stops_level if sym_info else 0
    # Mínimo absoluto en pips/puntos: al menos 5 pips (50 puntos) o 2x spread + stops_level
    min_sl_points = max(50, stops_level + spread_points * 2)
    min_sl_dist = max(atr_1m * 1.5, min_sl_points * point)

    # -------------------------------------------------------------
    # SEÑAL 1: TRAMPA BAJISTA -> SEÑAL DE COMPRA (BULLISH JUDAS)
    # Barrida bajo Asia Low + Vela cerrada de regreso arriba de Asia Low
    # -------------------------------------------------------------
    if sym_state["swept_low"] and last_closed[4] > sym_state["asia_low"] and last_closed[1] <= sym_state["asia_low"]:
        depth = sym_state["asia_low"] - sym_state["sweep_low_price"]
        if min_sweep_dist <= depth <= max_sweep_dist:
            raw_sl_price = sym_state["sweep_low_price"] - (conf["sl_atr_mult"] * atr_1m)
            entry_price = last_closed[4] if conf["entry_mode"] == "reentry" else sym_state["asia_low"]
            risk_dist = entry_price - raw_sl_price

            # Piso de seguridad para evitar SL de 1 pip y lotaje astronómico
            if risk_dist < min_sl_dist:
                risk_dist = min_sl_dist
                sl_price = entry_price - min_sl_dist
            else:
                sl_price = raw_sl_price

            if risk_dist > 0:
                # Filtro Macro H1: Si la macro es bajista fuerte, no comprar contra tendencia
                if enable_macro_filter and macro_trend == "BEAR":
                    print(f"[{symbol}] 🛡️ [FILTRO MACRO 1H] Orden de COMPRA bloqueada: Macro H1 es BAJISTA ({macro_desc})")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            magic=MAGIC_NUMBER,
                            event_type="ORDER_BLOCKED_MACRO",
                            order_type="BUY",
                            price=entry_price,
                            macro_trend=macro_trend,
                            details=f"BUY bloqueada por Macro H1 bajista: {macro_desc} | SweepLow: {sym_state['sweep_low_price']:.5f} (depth: {depth:.5f})"
                        )
                    sym_state["swept_low"] = False
                    return

                if conf["target_mode"] == "asia_opposite":
                    tp_price = sym_state["asia_high"]
                    # Si el rango asiático es tan comprimido que el R:R es < 1.0, usar R:R prefijado
                    if (tp_price - entry_price) < risk_dist:
                        tp_price = entry_price + (conf["rr_ratio"] * risk_dist)
                else:
                    tp_price = entry_price + (conf["rr_ratio"] * risk_dist)

                eff_rr = round((tp_price - entry_price) / risk_dist, 2) if risk_dist > 0 else 0.0
                audit_details = (
                    f"Judas BUY | Asia:[{sym_state['asia_low']:.5f}-{sym_state['asia_high']:.5f}] "
                    f"(rng:{sym_state['asia_range']:.5f}) | SweepLow:{sym_state['sweep_low_price']:.5f} "
                    f"(depth:{depth:.5f}) | Macro:{macro_desc} | Mode:{conf['entry_mode']}"
                )

                execute_trade(
                    symbol=symbol,
                    order_type="BUY",
                    entry_price=entry_price,
                    sl_price=sl_price,
                    tp_price=tp_price,
                    risk_dist=risk_dist,
                    sym_state=sym_state,
                    conf=conf,
                    dry_run=dry_run,
                    macro_trend=macro_trend,
                    macro_desc=macro_desc,
                    audit_details=audit_details,
                    eff_rr=eff_rr
                )
                sym_state["swept_low"] = False
                return

    # -------------------------------------------------------------
    # SEÑAL 2: TRAMPA ALCISTA -> SEÑAL DE VENTA (BEARISH JUDAS)
    # Barrida sobre Asia High + Vela cerrada de regreso abajo de Asia High
    # -------------------------------------------------------------
    if sym_state["swept_high"] and last_closed[4] < sym_state["asia_high"] and last_closed[1] >= sym_state["asia_high"]:
        depth = sym_state["sweep_high_price"] - sym_state["asia_high"]
        if min_sweep_dist <= depth <= max_sweep_dist:
            raw_sl_price = sym_state["sweep_high_price"] + (conf["sl_atr_mult"] * atr_1m)
            entry_price = last_closed[4] if conf["entry_mode"] == "reentry" else sym_state["asia_high"]
            risk_dist = raw_sl_price - entry_price

            # Piso de seguridad para evitar SL de 1 pip y lotaje astronómico
            if risk_dist < min_sl_dist:
                risk_dist = min_sl_dist
                sl_price = entry_price + min_sl_dist
            else:
                sl_price = raw_sl_price

            if risk_dist > 0:
                # Filtro Macro H1: Si la macro es alcista fuerte, no vender contra tendencia
                if enable_macro_filter and macro_trend == "BULL":
                    print(f"[{symbol}] 🛡️ [FILTRO MACRO 1H] Orden de VENTA bloqueada: Macro H1 es ALCISTA ({macro_desc})")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            magic=MAGIC_NUMBER,
                            event_type="ORDER_BLOCKED_MACRO",
                            order_type="SELL",
                            price=entry_price,
                            macro_trend=macro_trend,
                            details=f"SELL bloqueada por Macro H1 alcista: {macro_desc} | SweepHigh: {sym_state['sweep_high_price']:.5f} (depth: {depth:.5f})"
                        )
                    sym_state["swept_high"] = False
                    return

                if conf["target_mode"] == "asia_opposite":
                    tp_price = sym_state["asia_low"]
                    # Si el rango asiático es tan comprimido que el R:R es < 1.0, usar R:R prefijado
                    if (entry_price - tp_price) < risk_dist:
                        tp_price = entry_price - (conf["rr_ratio"] * risk_dist)
                else:
                    tp_price = entry_price - (conf["rr_ratio"] * risk_dist)

                eff_rr = round((entry_price - tp_price) / risk_dist, 2) if risk_dist > 0 else 0.0
                audit_details = (
                    f"Judas SELL | Asia:[{sym_state['asia_low']:.5f}-{sym_state['asia_high']:.5f}] "
                    f"(rng:{sym_state['asia_range']:.5f}) | SweepHigh:{sym_state['sweep_high_price']:.5f} "
                    f"(depth:{depth:.5f}) | Macro:{macro_desc} | Mode:{conf['entry_mode']}"
                )

                execute_trade(
                    symbol=symbol,
                    order_type="SELL",
                    entry_price=entry_price,
                    sl_price=sl_price,
                    tp_price=tp_price,
                    risk_dist=risk_dist,
                    sym_state=sym_state,
                    conf=conf,
                    dry_run=dry_run,
                    macro_trend=macro_trend,
                    macro_desc=macro_desc,
                    audit_details=audit_details,
                    eff_rr=eff_rr
                )
                sym_state["swept_high"] = False
                return


def execute_trade(
    symbol: str,
    order_type: str,
    entry_price: float,
    sl_price: float,
    tp_price: float,
    risk_dist: float,
    sym_state: dict,
    conf: dict,
    dry_run: bool = False,
    macro_trend: str = "",
    macro_desc: str = "",
    audit_details: str = "",
    eff_rr: float = 0.0
):
    """Ejecuta orden a mercado o coloca orden límite."""
    acc_info = mt5.account_info() if not dry_run else None
    balance = acc_info.balance if acc_info else 1000.0
    risk_cash = balance * RISK_PCT
    lots = calculate_lot_size(symbol, risk_cash, risk_dist) if not dry_run else 0.10

    sym_info = mt5.symbol_info(symbol) if not dry_run else None
    digits = sym_info.digits if sym_info else 5

    entry_price = round(entry_price, digits)
    sl_price = round(sl_price, digits)
    tp_price = round(tp_price, digits)

    print("=" * 65)
    print(f"🎯 [JUDAS SWING TRIGGERED] {symbol} — {order_type}")
    print(f"  Modo Entrada  : {conf['entry_mode'].upper()}")
    print(f"  Target Mode   : {conf['target_mode'].upper()}")
    print(f"  Precio Entrada: {entry_price}")
    print(f"  Stop Loss     : {sl_price} (Dist: {risk_dist:.5f})")
    print(f"  Take Profit   : {tp_price} (R:R 1:{eff_rr})")
    print(f"  Lote Sugerido : {lots} lots (Riesgo ${risk_cash:.2f} USD)")
    if macro_trend:
        print(f"  Macro H1      : {macro_trend} ({macro_desc})")
    if audit_details:
        print(f"  Auditoría     : {audit_details}")
    print("=" * 65)

    if dry_run:
        print("[DRY RUN] Orden simulada exitosamente.")
        sym_state["cycle_traded"] = True
        safe_details = html.escape(audit_details) if audit_details else ""
        send_telegram(
            f"🏛️ <b>[DRY-RUN] JUDAS SWING DETECTADO: {symbol}</b>\n"
            f"Tipo: <b>{order_type}</b> ({conf['entry_mode'].upper()})\n"
            f"Precio: {entry_price}\n"
            f"SL: {sl_price} | TP: {tp_price} (R:R 1:{eff_rr})\n"
            f"Lotes sugeridos: {lots} (Riesgo: {RISK_PCT*100:.1f}%)\n"
            f"Macro H1: <b>{macro_trend}</b>\n"
            f"Detalle: <code>{safe_details}</code>\n"
            f"Modo: Simulación (Dry-Run)"
        )
        return

    if conf["entry_mode"] == "reentry":
        # Orden a mercado
        m_type = mt5.ORDER_TYPE_BUY if order_type == "BUY" else mt5.ORDER_TYPE_SELL
        tick = mt5.symbol_info_tick(symbol)
        curr_price = tick.ask if order_type == "BUY" else tick.bid

        req = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lots,
            "type": m_type,
            "price": curr_price,
            "sl": sl_price,
            "tp": tp_price,
            "deviation": 20,
            "magic": MAGIC_NUMBER,
            "comment": f"Judas {conf['target_mode'][:4]}",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
    else:
        # Orden límite
        l_type = mt5.ORDER_TYPE_BUY_LIMIT if order_type == "BUY" else mt5.ORDER_TYPE_SELL_LIMIT
        req = {
            "action": mt5.TRADE_ACTION_PENDING,
            "symbol": symbol,
            "volume": lots,
            "type": l_type,
            "price": entry_price,
            "sl": sl_price,
            "tp": tp_price,
            "deviation": 20,
            "magic": MAGIC_NUMBER,
            "comment": f"Judas Limit",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

    res = mt5.order_send(req)
    if res and res.retcode == mt5.TRADE_RETCODE_DONE:
        print(f"✓ Orden #{res.order} ejecutada con éxito en MT5!")
        sym_state["cycle_traded"] = True
        if conf["entry_mode"] != "reentry":
            sym_state["pending_limit_ticket"] = res.order

        if bot_logger:
            try:
                bot_logger.trade_event(
                    symbol=symbol,
                    magic=MAGIC_NUMBER,
                    event_type="ORDER_PENDING" if conf["entry_mode"] != "reentry" else "ENTRY",
                    ticket=res.order,
                    order_type=order_type,
                    price=entry_price,
                    sl=sl_price,
                    tp=tp_price,
                    lots=lots,
                    risk_dist=risk_dist,
                    spread=sym_info.spread if sym_info else 0.0,
                    reason="JUDAS_SWEEP",
                    rr_ratio=eff_rr,
                    macro_trend=macro_trend,
                    details=audit_details
                )
            except Exception as le:
                print(f"[Logger Warning] {le}")

        safe_details = html.escape(audit_details) if audit_details else ""
        send_telegram(
            f"🏛️ <b>JUDAS SWING TRIGGERED: {symbol}</b>\n"
            f"Tipo: <b>{order_type}</b> ({conf['entry_mode'].upper()})\n"
            f"Precio: {entry_price}\n"
            f"SL: {sl_price} | TP: {tp_price} (R:R 1:{eff_rr})\n"
            f"Lotes: {lots} (Riesgo: {RISK_PCT*100:.1f}%)\n"
            f"Macro H1: <b>{macro_trend}</b>\n"
            f"Detalle: <code>{safe_details}</code>\n"
            f"Magic: {MAGIC_NUMBER}"
        )
    else:
        err = res.comment if res else "Unknown"
        print(f"❌ Error al enviar orden MT5: {err}")


def main():
    global RISK_PCT, bot_logger
    parser = argparse.ArgumentParser(description="Bot Judas Swing MT5 (Frankfurt & London Opening Sweep)")
    parser.add_argument("--symbols", nargs="+", default=["EURUSD", "AUDUSD", "USDCAD"], help="Símbolos a operar")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (ej. 0.01)")
    parser.add_argument("--dry-run", action="store_true", help="Modo simulación sin órdenes reales")
    parser.add_argument("--no-macro-filter", action="store_true", help="Desactivar filtro direccional de tendencia macro 1H")
    parser.add_argument("--no-file-log", action="store_true", help="Desactivar guardado de archivo log diario")
    args = parser.parse_args()

    RISK_PCT = args.risk

    # Sistema de Logging
    bot_logger = BotLogger("judas", enable_tee=not args.no_file_log)

    print("=" * 60)
    print("      JUDAS SWING — MT5 INSTITUTIONAL EXECUTION BOT")
    print("=" * 60)

    if not args.dry_run:
        if mt5 is None:
            print("Error: MetaTrader5 no está instalado en este entorno.")
            sys.exit(1)
        if not mt5.initialize():
            print(f"Error al inicializar MT5: {mt5.last_error()}")
            sys.exit(1)

        acc = mt5.account_info()
        print(f"Conectado a MT5 exitosamente:")
        print(f"  Cuenta  : #{acc.login} ({acc.company})")
        print(f"  Servidor: {acc.server}")
        print(f"  Balance : ${acc.balance:,.2f} {acc.currency}")
        print(f"  Apalancamiento: 1:{acc.leverage}")

    # Normalizar símbolos al broker
    active_symbols = []
    for s in args.symbols:
        bs = find_broker_symbol(s)
        if not args.dry_run:
            mt5.symbol_select(bs, True)
        active_symbols.append(bs)

    print(f"Símbolos activos : {', '.join(active_symbols)}")
    print(f"Riesgo por trade : {RISK_PCT * 100:.1f}%")
    print(f"Magic Number     : {MAGIC_NUMBER}")
    print(f"Filtro Macro 1H  : {'Desactivado (--no-macro-filter)' if args.no_macro_filter else 'Activo (EMA 20/50 H1)'}")
    print(f"Ventana Judas    : 01:00 AM a 03:30 AM GMT-6 (Frankfurt & Londres)")
    print(f"Cierre Pre-NY    : 06:00 AM GMT-6")
    print("=" * 60)
    print("[Loop] Bot en ejecución continua. Presiona Ctrl+C para detener...\n")

    # Notificación de inicio en Telegram
    acc_login = acc.login if (not args.dry_run and acc) else 'Dry-Run / Simulado'
    acc_bal = acc.balance if (not args.dry_run and acc) else 1000.0
    acc_curr = acc.currency if (not args.dry_run and acc) else 'USD'
    startup_msg = (
        "🏛️ <b>Bot MT5 JUDAS SWING Iniciado</b>\n"
        f"Cuenta: #{acc_login} | Balance: ${acc_bal:,.2f} {acc_curr}\n"
        f"Símbolos: {', '.join(active_symbols)}\n"
        f"Horario: <b>01:00 AM – 03:30 AM GMT-6</b> (Frankfurt/Londres)\n"
        f"Filtro Macro 1H: <b>{'Desactivado' if args.no_macro_filter else 'Activo (EMA 20/50 H1)'}</b>\n"
        f"Cierre Pre-NY: <b>06:00 AM GMT-6</b>\n"
        f"Riesgo: {RISK_PCT * 100:.1f}% por trade | Magic: {MAGIC_NUMBER}\n"
        f"Modo: {'<b>SIMULACIÓN (Dry-Run)</b>' if args.dry_run else '<b>REAL MT5</b>'}"
    )
    send_telegram(startup_msg)

    state = {}
    try:
        while True:
            for symbol in active_symbols:
                try:
                    analyze_judas_for_symbol(symbol, state, dry_run=args.dry_run, enable_macro_filter=not args.no_macro_filter)
                except Exception as e:
                    print(f"[{symbol}] Error en ciclo de análisis: {e}")
            time.sleep(10)
    except KeyboardInterrupt:
        print("\n[Bot] Detenido por el usuario.")
    finally:
        if not args.dry_run and mt5:
            mt5.shutdown()


if __name__ == "__main__":
    main()
