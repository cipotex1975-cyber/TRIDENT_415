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

load_dotenv()

# MetaTrader 5 import con manejo de error amigable
try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Horarios de alta liquidez: Londres y Nueva York (GMT-6)
SESSIONS_GMT6 = [
    (dtime(1, 30), dtime(4, 30)),   # Londres
    (dtime(6, 30), dtime(11, 30)),  # Nueva York
]

# Configuración por defecto
MAGIC_NUMBER = 415001
LOOKBACK_SWING = 30  # Ventana ampliada de 30 velas (30 min) para sweeps institucionales
MAX_CHOCH_WAIT = 8   # Máximo de velas a esperar para confirmación CHoCH
RR_RATIO = 1.5
RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))
COOLDOWN_MINUTES = 15

TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def load_symbol_config(symbol: str) -> dict:
    """Carga configuración optimizada desde config_scalp_<SYMBOL>.json si existe, o devuelve valores por defecto."""
    sym_clean = symbol.replace("/", "").replace(".", "").upper()
    config_file = f"config_scalp_{sym_clean}.json"
    defaults = {
        "rr_ratio": RR_RATIO,
        "lookback_swing": LOOKBACK_SWING,
        "max_choch_wait": MAX_CHOCH_WAIT,
        "sl_atr_mult": 0.3,
        "cooldown_minutes": COOLDOWN_MINUTES,
    }
    if os.path.exists(config_file):
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                params = data.get("parameters", {})
                loaded = {
                    "rr_ratio": float(params.get("rr_ratio", defaults["rr_ratio"])),
                    "lookback_swing": int(params.get("lookback_swing", defaults["lookback_swing"])),
                    "max_choch_wait": int(params.get("max_choch_wait", defaults["max_choch_wait"])),
                    "sl_atr_mult": float(params.get("sl_atr_mult", defaults["sl_atr_mult"])),
                    "cooldown_minutes": int(params.get("cooldown_minutes", defaults["cooldown_minutes"])),
                }
                print(f"[Config] ✓ {symbol}: Cargada configuración optimizada desde {config_file} (R:R 1:{loaded['rr_ratio']} | Lookback: {loaded['lookback_swing']}m | CHoCH: {loaded['max_choch_wait']} | SL Buf: {loaded['sl_atr_mult']})")
                return loaded
        except Exception as e:
            print(f"[Config] Error leyendo {config_file}: {e}. Usando valores por defecto.")
    return defaults


def send_telegram(msg: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}
        requests.post(url, json=payload, timeout=5)
    except Exception as e:
        print(f"[Telegram Error] {e}")


def in_session(dt: datetime) -> bool:
    t = dt.time()
    for s_start, s_end in SESSIONS_GMT6:
        if s_start <= t <= s_end:
            return True
    return False


def get_rates_df(symbol: str, timeframe, n_bars: int = 250) -> pd.DataFrame:
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n_bars)
    if rates is None or len(rates) == 0:
        return pd.DataFrame()
    df = pd.DataFrame(rates)
    df["datetime"] = pd.to_datetime(df["time"], unit="s")
    return df[["datetime", "open", "high", "low", "close", "tick_volume"]]


def calculate_lot_size(symbol: str, risk_cash: float, risk_dist: float) -> float:
    """Calcula el tamaño de lote exacto para MT5 según el tipo de instrumento."""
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

    # Respetar límites del broker
    step = sym_info.volume_step if sym_info.volume_step > 0 else 0.01
    min_lot = sym_info.volume_min if sym_info.volume_min > 0 else 0.01
    max_lot = sym_info.volume_max if sym_info.volume_max > 0 else 100.0

    lot = round(lot / step) * step
    lot = max(min_lot, min(max_lot, lot))
    return round(lot, 2)


def execute_market_order(symbol: str, order_type: str, sl: float, tp: float, risk_dist: float):
    """Envía la orden a mercado en MT5 en milisegundos."""
    sym_info = mt5.symbol_info(symbol)
    if not sym_info:
        print(f"Error: no se encontró info para {symbol}")
        return False

    if not sym_info.visible:
        mt5.symbol_select(symbol, True)

    account_info = mt5.account_info()
    balance = account_info.balance if account_info else 1000.0
    risk_cash = balance * RISK_PCT
    lot = calculate_lot_size(symbol, risk_cash, risk_dist)

    digits = sym_info.digits
    sl = round(sl, digits)
    tp = round(tp, digits)

    if order_type == "BUY":
        mt5_order = mt5.ORDER_TYPE_BUY
        price = mt5.symbol_info_tick(symbol).ask
    else:
        mt5_order = mt5.ORDER_TYPE_SELL
        price = mt5.symbol_info_tick(symbol).bid

    price = round(price, digits)

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": lot,
        "type": mt5_order,
        "price": price,
        "sl": sl,
        "tp": tp,
        "deviation": 20,
        "magic": MAGIC_NUMBER,
        "comment": "SCALP_SMC_415",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    result = mt5.order_send(request)
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        # Reintentar con filling RETURN si falla IOC
        request["type_filling"] = mt5.ORDER_FILLING_RETURN
        result = mt5.order_send(request)

    if result.retcode == mt5.TRADE_RETCODE_DONE:
        msg = (
            f"⚡ <b>SCALP-SURFER SMC — Orden Ejecutada</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"🎯 <b>Acción:</b> {order_type} en {symbol}\n"
            f"📦 <b>Lote:</b> {lot:.2f} | 💵 <b>Riesgo:</b> ${risk_cash:.2f}\n"
            f"📍 <b>Entrada:</b> {price}\n"
            f"🛑 <b>Stop Loss:</b> {sl}\n"
            f"🎯 <b>Take Profit:</b> {tp} (R:R 1:{RR_RATIO})\n"
            f"🆔 <b>Ticket MT5:</b> #{result.order}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Ejecución algorítmica automática en milisegundos.</i>"
        )
        print(f"[{datetime.now().strftime('%H:%M:%S')}] ORDEN EJECUTADA: {order_type} {symbol} {lot}L @ {price}")
        send_telegram(msg)
        return True
    else:
        print(f"Error al enviar orden: retcode={result.retcode}, comment={result.comment}")
        return False


def analyze_symbol(symbol: str, state: dict):
    """Analiza la tendencia 15M y el Sweep + CHoCH en 1M."""
    if symbol not in state:
        cfg = load_symbol_config(symbol)
        state[symbol] = {
            "config": cfg,
            "pending_sweep": None,
            "last_trade_time": None,
            "last_processed_1m": None,
        }

    sym_state = state[symbol]
    cfg = sym_state["config"]
    lookback_swing = cfg["lookback_swing"]
    max_choch_wait = cfg["max_choch_wait"]
    sl_atr_mult = cfg["sl_atr_mult"]
    rr_ratio = cfg["rr_ratio"]
    cooldown_min = cfg["cooldown_minutes"]

    # Verificar si ya hay una posición abierta con este magic number
    positions = mt5.positions_get(symbol=symbol)
    if positions:
        for pos in positions:
            if pos.magic == MAGIC_NUMBER:
                # Ya hay un trade activo en este símbolo, no abrir otro
                return

    # Comprobar cooldown
    if sym_state["last_trade_time"]:
        if (datetime.now() - sym_state["last_trade_time"]).total_seconds() < (cooldown_min * 60):
            return

    # 1. Obtener velas 15M para el Semáforo de Tendencia (Vela CERRADA confirmada iloc[-2])
    df_15m = get_rates_df(symbol, mt5.TIMEFRAME_M15, 250)
    if df_15m.empty or len(df_15m) < 200:
        return

    df_15m["ema50"] = df_15m["close"].ewm(span=50, adjust=False).mean()
    df_15m["ema200"] = df_15m["close"].ewm(span=200, adjust=False).mean()

    # Usar iloc[-2] (última vela cerrada confirmada, evitando falsas mechas en vivo)
    c15 = df_15m["close"].iloc[-2]
    ema50_15 = df_15m["ema50"].iloc[-2]
    ema200_15 = df_15m["ema200"].iloc[-2]

    is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
    is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

    # 1.1 Filtro Avanzado Macro 1H (Vela CERRADA confirmada iloc[-2])
    df_1h = get_rates_df(symbol, mt5.TIMEFRAME_H1, 100)
    if not df_1h.empty and len(df_1h) >= 50:
        df_1h["ema20"] = df_1h["close"].ewm(span=20, adjust=False).mean()
        df_1h["ema50"] = df_1h["close"].ewm(span=50, adjust=False).mean()
        
        c1h = df_1h["close"].iloc[-2]
        ema20_1h = df_1h["ema20"].iloc[-2]
        ema50_1h = df_1h["ema50"].iloc[-2]

        # Para Comprar: Prohibido si 1H cerró por debajo de EMA20 y EMA50
        if is_bull_macro and (c1h < ema20_1h and c1h < ema50_1h):
            is_bull_macro = False

        # Para Vender: Prohibido si 1H cerró por encima de EMA20 y EMA50
        if is_bear_macro and (c1h > ema20_1h and c1h > ema50_1h):
            is_bear_macro = False

    if not is_bull_macro and not is_bear_macro:
        return  # Sin alineación macro de tendencia, no operar

    # 2. Obtener velas 1M para el gatillo
    df_1m = get_rates_df(symbol, mt5.TIMEFRAME_M1, 100)
    if df_1m.empty or len(df_1m) < (lookback_swing + 15):
        return

    # Usar la última vela cerrada (penúltima fila del dataframe)
    last_candle = df_1m.iloc[-2]
    candle_time = last_candle["datetime"]

    if sym_state["last_processed_1m"] == candle_time:
        return  # Ya procesamos esta vela cerrada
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

    # Ventana previa para identificar máximos y mínimos de liquidez
    prev_window = df_1m.iloc[-2 - lookback_swing : -2]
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
        }
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Barrida de liquidez bajista detectada ({l:.2f} < {recent_low:.2f}). Esperando CHoCH > {micro_high:.2f}...")
        return

    elif is_bear_macro and (h > recent_high):
        micro_low = prev_window["low"].iloc[-5:].min()
        sym_state["pending_sweep"] = {
            "type": "BEAR",
            "time": candle_time,
            "bars_count": 0,
            "sweep_high": h,
            "target_low": micro_low,
        }
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Barrida de liquidez alcista detectada ({h:.2f} > {recent_high:.2f}). Esperando CHoCH < {micro_low:.2f}...")
        return

    # PASO 2: Confirmar CHoCH (Quiebre de Estructura)
    if pending:
        pending["bars_count"] += 1
        if pending["bars_count"] > max_choch_wait:
            sym_state["pending_sweep"] = None  # Caducó
            return

        if pending["type"] == "BULL":
            pending["sweep_low"] = min(pending["sweep_low"], l)
            if c > pending["target_high"]:
                # ¡CONFIRMADO CHoCH ALCISTA!
                entry = c
                sl = pending["sweep_low"] - (sl_atr_mult * atr)
                risk_dist = entry - sl
                if risk_dist > (0.4 * atr):
                    tp = entry + (risk_dist * rr_ratio)
                    if execute_market_order(symbol, "BUY", sl, tp, risk_dist):
                        sym_state["last_trade_time"] = datetime.now()
                    sym_state["pending_sweep"] = None

        elif pending["type"] == "BEAR":
            pending["sweep_high"] = max(pending["sweep_high"], h)
            if c < pending["target_low"]:
                # ¡CONFIRMADO CHoCH BAJISTA!
                entry = c
                sl = pending["sweep_high"] + (sl_atr_mult * atr)
                risk_dist = sl - entry
                if risk_dist > (0.4 * atr):
                    tp = entry - (risk_dist * rr_ratio)
                    if execute_market_order(symbol, "SELL", sl, tp, risk_dist):
                        sym_state["last_trade_time"] = datetime.now()
                    sym_state["pending_sweep"] = None


def main():
    parser = argparse.ArgumentParser(description="Bot Scalp-Surfer SMC Auto-Execution para MT5")
    parser.add_argument("--symbols", nargs="+", default=["XAUUSD", "EURUSD"], help="Lista de símbolos en MT5")
    parser.add_argument("--force", action="store_true", help="Ignorar filtro de sesiones de horario")
    args = parser.parse_args()

    if mt5 is None:
        print("Error: La librería MetaTrader5 no está instalada.")
        print("Ejecuta: pip install MetaTrader5")
        sys.exit(1)

    print("==================================================")
    print("   SCALP-SURFER SMC — MT5 Auto Execution Bot")
    print("==================================================")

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
        print("Conectado a MT5 (sin datos de cuenta).")

    print(f"Símbolos activos : {', '.join(args.symbols)}")
    print(f"Riesgo por trade : {RISK_PCT * 100:.1f}%")
    print(f"Ratio R:R        : 1:{RR_RATIO}")
    print("==================================================\n")

    acc_login = acc.login if acc else 'Demo'
    acc_bal = acc.balance if acc else 1000.0
    startup_msg = (
        "🤖 <b>Bot MT5 SCALP-SURFER SMC Iniciado</b>\n"
        f"Conectado a cuenta #{acc_login} | Balance: ${acc_bal:,.2f}\n"
        f"Monitoreando: {', '.join(args.symbols)} en 1M/15M/1H\n"
        f"Filtro 1H: ACTIVO | Lookback Swing: {LOOKBACK_SWING}m | R:R 1:{RR_RATIO}"
    )
    send_telegram(startup_msg)

    state = {}
    try:
        while True:
            now_sv = datetime.now(EL_SALVADOR_TZ)
            if args.force or in_session(now_sv):
                for sym in args.symbols:
                    analyze_symbol(sym, state)
            else:
                pass  # Fuera de sesión Londres / NY

            time.sleep(2)  # Escaneo rápido cada 2 segundos en 1M
    except KeyboardInterrupt:
        print("\nDeteniendo bot...")
    finally:
        mt5.shutdown()
        print("Conexión con MT5 cerrada.")


if __name__ == "__main__":
    main()
