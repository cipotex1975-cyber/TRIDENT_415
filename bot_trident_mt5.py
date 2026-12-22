"""
========================================================================================
🔱 TRIDENT 415 — MT5 Auto Execution Bot (Swing / Day Trading)
Estrategia Multi-Temporal: 4H (Zonas S/R + EMA50) -> 15M (Wick Trap) -> 5M (Limit 40%)
Gestión de Órdenes Pendientes Limit, Cancelación por Timeout (30m) y Ejecución en MT5.
Magic Number: 415002
========================================================================================
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Optional

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:
    plt = None

try:
    import numpy as np
    import pandas as pd
except ImportError:
    np = None
    pd = None

try:
    import requests
except ImportError:
    requests = None

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    def load_dotenv():
        pass

from bot_logger import BotLogger
from news_filter import EconomicCalendar, is_spread_acceptable

# MetaTrader 5 import con manejo de error amigable
try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Sesiones de Alta Liquidez: Londres y Nueva York (GMT-6)
SESSIONS_GMT6 = [
    (dtime(1, 0), dtime(5, 0)),    # Londres (01:00 AM a 05:00 AM)
    (dtime(6, 30), dtime(15, 0)),  # Nueva York (06:30 AM a 03:00 PM)
]

# Símbolos de Acciones e Índices US
STOCK_SYMBOLS = {"NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AMD", "NFLX"}


def is_stock_symbol(sym: str) -> bool:
    """Verifica si el símbolo corresponde a una acción estadounidense."""
    clean = sym.replace("#", "").replace(".pro", "").replace(".ecn", "").replace(".m", "").upper()
    return clean in STOCK_SYMBOLS


def in_session(dt: datetime, symbol: Optional[str] = None) -> bool:
    """Verifica si la hora actual está dentro de las sesiones activas (Lunes a Viernes)."""
    if dt.weekday() >= 5:  # Sábado o Domingo cerrado para Forex/Metales/Acciones
        return False
    t = dt.time()

    # Horario exclusivo para Acciones de Wall Street: 08:30 AM a 03:00 PM GMT-6
    if symbol and is_stock_symbol(symbol):
        return dtime(8, 30) <= t <= dtime(15, 0)

    # Forex y Metales/Energía/Índices: Londres y Nueva York
    for s_start, s_end in SESSIONS_GMT6:
        if s_start <= t <= s_end:
            return True
    return False

# Configuración por defecto TRIDENT 415
MAGIC_NUMBER = 415001  # Magic number exclusivo para TRIDENT 415 (4H/15M/5M)
bot_logger: BotLogger = None
PIVOT_LEN_4H = 5
ATR_MULT_ZONE = 0.8
MAX_ZONES = 6
WICK_RATIO = 1.5
VALID_WINDOW_5M = 6
RR_RATIO = 2.0
SL_BUFFER_ATR = 0.8
LIMIT_RETRACE = 0.40          # Entrada al 40% de retroceso
PENDING_TIMEOUT_MINUTES = 30  # Cancelar Buy/Sell Limit tras 30 min (6 velas 5M)
COOLDOWN_MINUTES = 120        # Cooldown por símbolo tras señal
RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))

DEFAULT_CONFIG = {
    "lookback_4h": 250,
    "zone_atr_mult": 0.8,
    "zone_tolerance": 0.15,
    "wick_ratio_15m": 1.5,
    "limit_retrace": 0.40,
    "rr_ratio": 2.0,
    "sl_buffer_atr": 0.8,
    "valid_window_5m": 6,
    "pending_timeout_minutes": 30,
    "cooldown_minutes": 120,
}


def load_trident_symbol_config(symbol: str) -> dict:
    """Carga configuración óptima desde config_trident_<SYMBOL>.json si existe, o devuelve valores por defecto."""
    sym_clean = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()

    candidates = [
        f"config_trident_{sym_clean}.json",
    ]
    if any(k in sym_clean for k in ["NDAQ", "NAS", "USTEC", "USA100", "US100"]):
        candidates.extend(["config_trident_USNDAQ100.json", "config_trident_USA100.json"])
    if any(k in sym_clean for k in ["US500", "USA500", "SPX"]):
        candidates.extend(["config_trident_USA500.json", "config_trident_US500.json"])
    if any(k in sym_clean for k in ["GER40", "DEU40", "DAX"]):
        candidates.extend(["config_trident_DEU40.json", "config_trident_GER40.json"])
    if any(k in sym_clean for k in ["GOLD", "XAU"]):
        candidates.extend(["config_trident_GOLD.json", "config_trident_XAUUSD.json"])
    if any(k in sym_clean for k in ["SILVER", "XAG"]):
        candidates.extend(["config_trident_SILVER.json", "config_trident_XAGUSD.json"])

    cfg = dict(DEFAULT_CONFIG)
    cfg["symbol"] = symbol
    cfg["is_optimized"] = False
    cfg["stats"] = None

    for config_file in candidates:
        if os.path.exists(config_file):
            try:
                with open(config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    params = data.get("parameters", data)
                    cfg["lookback_4h"] = int(params.get("lookback_4h", DEFAULT_CONFIG["lookback_4h"]))
                    cfg["zone_atr_mult"] = float(params.get("zone_atr_mult", DEFAULT_CONFIG["zone_atr_mult"]))
                    cfg["zone_tolerance"] = float(params.get("zone_tolerance", DEFAULT_CONFIG["zone_tolerance"]))
                    cfg["wick_ratio_15m"] = float(params.get("wick_ratio_15m", DEFAULT_CONFIG["wick_ratio_15m"]))
                    cfg["limit_retrace"] = float(params.get("limit_retrace", DEFAULT_CONFIG["limit_retrace"]))
                    cfg["rr_ratio"] = float(params.get("rr_ratio", DEFAULT_CONFIG["rr_ratio"]))
                    cfg["sl_buffer_atr"] = float(params.get("sl_buffer_atr", DEFAULT_CONFIG["sl_buffer_atr"]))
                    cfg["valid_window_5m"] = int(params.get("valid_window_5m", DEFAULT_CONFIG["valid_window_5m"]))
                    cfg["pending_timeout_minutes"] = int(params.get("pending_timeout_minutes", params.get("limit_activation_window", 6) * 5))
                    cfg["cooldown_minutes"] = int(params.get("cooldown_minutes", DEFAULT_CONFIG["cooldown_minutes"]))
                    cfg["stats"] = data.get("stats")
                    cfg["is_optimized"] = True
                    return cfg
            except Exception as e:
                print(f"[Config Warning] Error al leer {config_file}: {e}. Usando valores por defecto.")

    return cfg

BLACKLIST_FILE = "blacklist_trident.json"


def load_trident_blacklist(filepath: str = BLACKLIST_FILE) -> Dict[str, dict]:
    """Carga la lista negra de pares descartados desde blacklist_trident.json."""
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("blacklist", {})
    except Exception as e:
        print(f"[Blacklist Warning] Error al leer {filepath}: {e}")
        return {}


def is_symbol_blacklisted(symbol: str, blacklist: Dict[str, dict]) -> Tuple[bool, Optional[str]]:
    """Determina si un símbolo está en la lista negra y retorna (es_ignorado, motivo)."""
    if not blacklist or not symbol:
        return False, None
    clean = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
    for b_sym, info in blacklist.items():
        clean_b = b_sym.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
        if clean == clean_b or clean.startswith(clean_b) or clean_b.startswith(clean):
            motivo = info.get("motivo") or info.get("reason", "Par en lista negra permanente")
            return True, motivo
    return False, None

TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(msg: str, chart_bytes: Optional[bytes] = None):
    """Envía mensajes y capturas opcionales a Telegram."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        if chart_bytes:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            requests.post(
                url,
                data={"chat_id": TELEGRAM_CHAT_ID, "caption": msg, "parse_mode": "HTML"},
                files={"photo": ("chart.png", chart_bytes, "image/png")},
                timeout=12,
            )
        else:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            requests.post(
                url,
                json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
                timeout=8,
            )
    except Exception as e:
        print(f"[Telegram Error] {e}")



def get_rates_df(symbol: str, timeframe, n_bars: int = 150) -> pd.DataFrame:
    """Extrae velas directamente desde el terminal MT5 local."""
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, n_bars)
    if rates is None or len(rates) == 0:
        return pd.DataFrame()
    df = pd.DataFrame(rates)
    df["datetime"] = pd.to_datetime(df["time"], unit="s")
    return df[["datetime", "open", "high", "low", "close", "tick_volume"]]


def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high_low = df["high"] - df["low"]
    high_close = (df["high"] - df["close"].shift()).abs()
    low_close = (df["low"] - df["close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def detect_4h_zones(
    df4h: pd.DataFrame,
    zone_atr_mult: float = 0.8,
    zone_tolerance: float = 0.15,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]], int]:
    """Identifica zonas vivas de Soporte y Resistencia 4H e invalida las penetradas con margen de tolerancia."""
    atr = calc_atr(df4h, 14)
    ema50 = df4h["close"].ewm(span=50, adjust=False).mean()
    res_zones: list[tuple[float, float]] = []
    sup_zones: list[tuple[float, float]] = []

    n = PIVOT_LEN_4H
    for i in range(n, len(df4h)):
        c4_close = df4h["close"].iloc[i]
        cur_atr = atr.iloc[i] if (not np.isnan(atr.iloc[i]) and atr.iloc[i] > 0) else 0.0010
        tol = zone_tolerance * cur_atr

        # Invalidar zonas penetradas con tolerancia
        res_zones = [(b, t) for (b, t) in res_zones if c4_close <= (t + tol)]
        sup_zones = [(b, t) for (b, t) in sup_zones if c4_close >= (b - tol)]

        piv_i = i - n
        if piv_i >= n:
            piv_atr = atr.iloc[piv_i]
            if not np.isnan(piv_atr) and piv_atr > 0:
                half_w = piv_atr * zone_atr_mult * 0.5
                if df4h["high"].iloc[piv_i] == df4h["high"].iloc[piv_i - n : piv_i + n + 1].max():
                    res_zones.append((df4h["high"].iloc[piv_i] - half_w, df4h["high"].iloc[piv_i] + half_w))
                if df4h["low"].iloc[piv_i] == df4h["low"].iloc[piv_i - n : piv_i + n + 1].min():
                    sup_zones.append((df4h["low"].iloc[piv_i] - half_w, df4h["low"].iloc[piv_i] + half_w))

    trend_4h = 1 if df4h["close"].iloc[-1] > ema50.iloc[-1] else -1
    return res_zones[-MAX_ZONES:], sup_zones[-MAX_ZONES:], trend_4h


def price_in_zones(low: float, high: float, zones: list[tuple[float, float]]) -> bool:
    return any(high >= bot and low <= top for bot, top in zones)


def generate_chart(
    df: pd.DataFrame,
    symbol: str,
    title: str,
    res_zones: list[tuple[float, float]],
    sup_zones: list[tuple[float, float]],
    entry: Optional[float] = None,
    sl: Optional[float] = None,
    tp: Optional[float] = None,
) -> Optional[bytes]:
    """Genera gráfico en memoria con estilo trading dark theme."""
    if plt is None or df is None or df.empty:
        return None
    try:
        sub = df.tail(35).reset_index(drop=True)
        fig, ax = plt.subplots(figsize=(10, 5), dpi=130)
        fig.patch.set_facecolor("#131722")
        ax.set_facecolor("#131722")

        for idx, row in sub.iterrows():
            color = "#26a69a" if row["close"] >= row["open"] else "#ef5350"
            ax.plot([idx, idx], [row["low"], row["high"]], color=color, linewidth=1.1, zorder=2)
            body_bot = min(row["open"], row["close"])
            body_h = max(abs(row["close"] - row["open"]), (sub["high"].max() - sub["low"].min()) * 0.002)
            ax.bar(idx, body_h, bottom=body_bot, width=0.6, color=color, edgecolor=color, zorder=3)

        y_min = sub["low"].min()
        y_max = sub["high"].max()
        pad = (y_max - y_min) * 0.12
        y_lo, y_hi = y_min - pad, y_max + pad

        for bot, top in res_zones:
            if top >= y_lo and bot <= y_hi:
                ax.axhspan(bot, top, color="#ef5350", alpha=0.18, zorder=1)
        for bot, top in sup_zones:
            if top >= y_lo and bot <= y_hi:
                ax.axhspan(bot, top, color="#26a69a", alpha=0.18, zorder=1)

        if entry is not None:
            ax.axhline(entry, color="#2962ff", linestyle="--", linewidth=1.3, label=f"Entrada: {entry:.5f}")
        if sl is not None:
            ax.axhline(sl, color="#ef5350", linestyle="--", linewidth=1.3, label=f"SL: {sl:.5f}")
        if tp is not None:
            ax.axhline(tp, color="#26a69a", linestyle="--", linewidth=1.3, label=f"TP: {tp:.5f}")

        if entry is not None or sl is not None or tp is not None:
            ax.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white", fontsize=9)

        ax.set_title(f"🔱 TRIDENT 415 — {symbol} ({title})", color="white", fontsize=11, fontweight="bold", pad=8)
        ax.tick_params(colors="#b2b5be", labelsize=8)
        ax.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
        step = max(1, len(sub) // 6)
        xticks = list(range(0, len(sub), step))
        ax.set_xticks(xticks)
        ax.set_xticklabels([sub["datetime"].iloc[i].strftime("%H:%M") for i in xticks], rotation=0)

        for spine in ax.spines.values():
            spine.set_color("#363a45")

        buf = io.BytesIO()
        plt.tight_layout()
        fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception as e:
        print(f"[Chart Error] {e}")
        return None


def calculate_lot_size(symbol: str, risk_cash: float, risk_dist: float) -> float:
    """Calcula el tamaño de lote exacto respetando ticks, valores y broker limits."""
    sym_info = mt5.symbol_info(symbol)
    if sym_info is None:
        return 0.01

    point = sym_info.point
    tick_value = sym_info.trade_tick_value
    tick_size = sym_info.trade_tick_size

    if tick_size == 0 or point == 0 or tick_value == 0 or risk_dist <= 0:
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
    lot = max(min_lot, min(max_lot, lot))
    return round(lot, 2)


def cancel_expired_pending_orders(configs: Optional[dict] = None):
    """Cancela órdenes pendientes Limit que superen el tiempo límite sin ser activadas."""
    orders = mt5.orders_get()
    if not orders:
        return

    now_ts = datetime.now().timestamp()

    for ord in orders:
        if ord.magic == MAGIC_NUMBER:
            timeout_m = PENDING_TIMEOUT_MINUTES
            if configs and ord.symbol in configs:
                timeout_m = configs[ord.symbol].get("pending_timeout_minutes", PENDING_TIMEOUT_MINUTES)
            timeout_sec = timeout_m * 60

            order_time = ord.time_setup
            if (now_ts - order_time) >= timeout_sec:
                request = {
                    "action": mt5.TRADE_ACTION_REMOVE,
                    "order": ord.ticket,
                    "magic": MAGIC_NUMBER,
                }
                res = mt5.order_send(request)
                if res.retcode == mt5.TRADE_RETCODE_DONE:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] ⏱️ Orden pendiente #{ord.ticket} ({ord.symbol}) cancelada por timeout (> {timeout_m}m).")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=ord.symbol,
                            event_type="ORDER_CANCELLED",
                            ticket=ord.ticket,
                            reason=f"Timeout > {timeout_m}m",
                            magic=MAGIC_NUMBER,
                        )
                    send_telegram(
                        f"⏱️ <b>TRIDENT 415 — Orden Pendiente Cancelada</b>\n"
                        f"Símbolo: {ord.symbol} | Ticket: #{ord.ticket}\n"
                        f"Motivo: No se activó el retroceso en {timeout_m} min."
                    )


def get_symbol_currency_exposure(symbol: str, order_direction: str) -> List[Tuple[str, str]]:
    """
    Desglosa el símbolo en sus monedas o activos subyacentes y su dirección (LONG o SHORT).
    Ejemplos:
      USDCAD BUY  -> [('USD', 'LONG'), ('CAD', 'SHORT')]
      USDCAD SELL -> [('USD', 'SHORT'), ('CAD', 'LONG')]
      NZDUSD SELL -> [('NZD', 'SHORT'), ('USD', 'LONG')]
      USDJPY BUY  -> [('USD', 'LONG'), ('JPY', 'SHORT')]
      GOLD BUY    -> [('GOLD', 'LONG'), ('USD', 'SHORT')]
      USNDAQ100 BUY -> [('INDEX_US', 'LONG'), ('USD', 'SHORT')]
      DEU40 BUY   -> [('INDEX_EU', 'LONG'), ('EUR', 'SHORT')]
    """
    clean = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").replace("+", "").upper()

    # Metales
    if clean in ("GOLD", "XAUUSD"):
        base, quote = "GOLD", "USD"
    elif clean in ("SILVER", "XAGUSD"):
        base, quote = "SILVER", "USD"
    # Índices USA
    elif any(k in clean for k in ("NDAQ", "NAS", "USA100", "US100", "USA500", "US500", "US30", "DJ30", "DOW", "SPX")):
        base, quote = "INDEX_US", "USD"
    # Índices Europa
    elif any(k in clean for k in ("DEU40", "GER40", "DAX")):
        base, quote = "INDEX_EU", "EUR"
    # Acciones US
    elif clean in STOCK_SYMBOLS:
        base, quote = clean, "USD"
    # Forex estándar (6 letras)
    elif len(clean) >= 6 and clean[:3].isalpha() and clean[3:6].isalpha():
        base, quote = clean[:3], clean[3:6]
    else:
        base, quote = clean, ""

    order_dir = order_direction.upper()
    exposures = []
    if order_dir == "BUY":
        exposures.append((base, "LONG"))
        if quote:
            exposures.append((quote, "SHORT"))
    else:  # SELL
        exposures.append((base, "SHORT"))
        if quote:
            exposures.append((quote, "LONG"))

    return exposures


def check_currency_correlation_conflict(symbol: str, order_direction: str, max_exposure: int = 1) -> Tuple[bool, str]:
    """
    Verifica si abrir una orden en 'symbol' con 'order_direction' violaría el límite máximo
    de exposición simultánea en alguna divisa clave.
    Inspecciona tanto posiciones vivas como órdenes pendientes activas con MAGIC_NUMBER.
    Retorna (hay_conflicto: bool, mensaje_detalle: str).
    """
    if mt5 is None or max_exposure <= 0:
        return False, ""

    proposed_exposures = get_symbol_currency_exposure(symbol, order_direction)
    TRACKED_CURRENCIES = {"USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "GOLD", "SILVER"}

    # Recopilar exposiciones activas
    active_exposure_counts: Dict[Tuple[str, str], List[str]] = {}

    # 1. Posiciones vivas
    positions = mt5.positions_get()
    if positions:
        for pos in positions:
            if pos.magic == MAGIC_NUMBER:
                pos_dir = "BUY" if pos.type == mt5.ORDER_TYPE_BUY else "SELL"
                exps = get_symbol_currency_exposure(pos.symbol, pos_dir)
                for curr, d in exps:
                    if curr in TRACKED_CURRENCIES:
                        key = (curr, d)
                        if key not in active_exposure_counts:
                            active_exposure_counts[key] = []
                        active_exposure_counts[key].append(f"Pos #{pos.ticket} ({pos.symbol})")

    # 2. Órdenes pendientes
    orders = mt5.orders_get()
    if orders:
        for ord in orders:
            if ord.magic == MAGIC_NUMBER:
                ord_dir = "BUY" if ord.type in (mt5.ORDER_TYPE_BUY, mt5.ORDER_TYPE_BUY_LIMIT, mt5.ORDER_TYPE_BUY_STOP) else "SELL"
                exps = get_symbol_currency_exposure(ord.symbol, ord_dir)
                for curr, d in exps:
                    if curr in TRACKED_CURRENCIES:
                        key = (curr, d)
                        if key not in active_exposure_counts:
                            active_exposure_counts[key] = []
                        active_exposure_counts[key].append(f"Orden #{ord.ticket} ({ord.symbol})")

    # Validar contra exposiciones propuestas
    for curr, d in proposed_exposures:
        if curr in TRACKED_CURRENCIES:
            current_active = active_exposure_counts.get((curr, d), [])
            if len(current_active) >= max_exposure:
                detail = f"Límite de exposición ({max_exposure}) alcanzado para {curr} [{d}]. Activas: {', '.join(current_active)}"
                return True, detail

    return False, ""


def protect_open_positions_pre_news(economic_cal: Optional[EconomicCalendar]):
    """
    Verifica posiciones vivas de TRIDENT 415. Si el símbolo está en ventana de noticias
    de alto impacto y la posición está en ganancia (al menos cubriendo spread), mueve el SL a Break-Even.
    """
    if not economic_cal or mt5 is None:
        return

    positions = mt5.positions_get()
    if not positions:
        return

    now_utc = datetime.now(timezone.utc)

    for pos in positions:
        if pos.magic != MAGIC_NUMBER:
            continue

        sym = pos.symbol
        is_blackout, news_reason = economic_cal.is_news_blackout(sym, now_utc)
        if not is_blackout:
            continue

        sym_info = mt5.symbol_info(sym)
        if not sym_info:
            continue

        digits = sym_info.digits
        point = sym_info.point
        spread_pts = sym_info.spread
        buffer_pts = max(spread_pts, 2) * point

        entry_price = pos.price_open
        current_sl = pos.sl
        current_price = pos.price_current
        pos_type = pos.type

        if pos_type == mt5.ORDER_TYPE_BUY:
            # Si ya tiene SL en o por encima de Break-Even, ya está blindada
            if current_sl >= entry_price:
                continue

            gain_dist = current_price - entry_price
            if gain_dist > buffer_pts:
                new_sl = round(entry_price + buffer_pts, digits)
                if new_sl < current_price:
                    request = {
                        "action": mt5.TRADE_ACTION_SLTP,
                        "position": pos.ticket,
                        "symbol": sym,
                        "sl": new_sl,
                        "tp": pos.tp,
                        "magic": MAGIC_NUMBER,
                    }
                    res = mt5.order_send(request)
                    if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                        msg = (
                            f"🛡️ <b>TRIDENT 415 — Pre-News Break-Even Activado</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Posición #{pos.ticket} en <b>{sym}</b> (BUY)\n"
                            f"📍 Entrada: {entry_price:.{digits}f} | Precio actual: {current_price:.{digits}f}\n"
                            f"🔒 Nuevo SL: {new_sl:.{digits}f} (BE + spread)\n"
                            f"📰 Evento: <i>{news_reason}</i>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"<i>Posición blindada contra volatilidad de noticias.</i>"
                        )
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [Pre-News BE] #{pos.ticket} ({sym}) protegido a Break-Even ({new_sl}) ante noticia: {news_reason}")
                        if bot_logger:
                            bot_logger.trade_event(
                                symbol=sym,
                                event_type="PRE_NEWS_BREAKEVEN",
                                ticket=pos.ticket,
                                price=current_price,
                                sl=new_sl,
                                tp=pos.tp,
                                reason=f"Pre-News BE ({news_reason})",
                                magic=MAGIC_NUMBER,
                            )
                        send_telegram(msg)

        elif pos_type == mt5.ORDER_TYPE_SELL:
            # Si ya tiene SL en o por debajo de Break-Even, ya está blindada
            if current_sl > 0 and current_sl <= entry_price:
                continue

            gain_dist = entry_price - current_price
            if gain_dist > buffer_pts:
                new_sl = round(entry_price - buffer_pts, digits)
                if new_sl > current_price:
                    request = {
                        "action": mt5.TRADE_ACTION_SLTP,
                        "position": pos.ticket,
                        "symbol": sym,
                        "sl": new_sl,
                        "tp": pos.tp,
                        "magic": MAGIC_NUMBER,
                    }
                    res = mt5.order_send(request)
                    if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                        msg = (
                            f"🛡️ <b>TRIDENT 415 — Pre-News Break-Even Activado</b>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"Posición #{pos.ticket} en <b>{sym}</b> (SELL)\n"
                            f"📍 Entrada: {entry_price:.{digits}f} | Precio actual: {current_price:.{digits}f}\n"
                            f"🔒 Nuevo SL: {new_sl:.{digits}f} (BE + spread)\n"
                            f"📰 Evento: <i>{news_reason}</i>\n"
                            f"━━━━━━━━━━━━━━━━━━━━━\n"
                            f"<i>Posición blindada contra volatilidad de noticias.</i>"
                        )
                        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [Pre-News BE] #{pos.ticket} ({sym}) protegido a Break-Even ({new_sl}) ante noticia: {news_reason}")
                        if bot_logger:
                            bot_logger.trade_event(
                                symbol=sym,
                                event_type="PRE_NEWS_BREAKEVEN",
                                ticket=pos.ticket,
                                price=current_price,
                                sl=new_sl,
                                tp=pos.tp,
                                reason=f"Pre-News BE ({news_reason})",
                                magic=MAGIC_NUMBER,
                            )
                        send_telegram(msg)


def execute_trident_order(
    symbol: str,
    order_direction: str,
    limit_price: float,
    sl: float,
    tp: float,
    rr_ratio: float = 2.0,
    limit_retrace: float = 0.40,
    chart_bytes: Optional[bytes] = None,
    macro_trend: str = "",
    audit_details: str = "",
    max_currency_exposure: int = 1,
):
    """Coloca orden pendiente Limit en MT5 o entra a mercado si el precio ya está en zona."""
    # Verificación final de seguridad de correlación
    has_conflict, conflict_msg = check_currency_correlation_conflict(symbol, order_direction, max_exposure=max_currency_exposure)
    if has_conflict:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [Filtro Correlación] Orden {order_direction} en {symbol} bloqueada antes del envío: {conflict_msg}")
        return False

    sym_info = mt5.symbol_info(symbol)
    if not sym_info:
        print(f"Error: no se encontró info para {symbol}")
        return False

    if not sym_info.visible:
        mt5.symbol_select(symbol, True)

    account_info = mt5.account_info()
    balance = account_info.balance if account_info else 1000.0
    risk_cash = balance * RISK_PCT

    digits = sym_info.digits
    limit_price = round(limit_price, digits)
    sl = round(sl, digits)
    tp = round(tp, digits)
    risk_dist = abs(limit_price - sl)

    lot = calculate_lot_size(symbol, risk_cash, risk_dist)
    tick = mt5.symbol_info_tick(symbol)
    if not tick:
        return False

    if order_direction == "BUY":
        current_price = tick.ask
        # Si el precio actual ya cayó a o por debajo de la entrada límite, ejecutar a mercado
        if current_price <= limit_price:
            order_type = mt5.ORDER_TYPE_BUY
            action_type = mt5.TRADE_ACTION_DEAL
            exec_price = round(current_price, digits)
            desc_order = "BUY (A Mercado)"
        else:
            order_type = mt5.ORDER_TYPE_BUY_LIMIT
            action_type = mt5.TRADE_ACTION_PENDING
            exec_price = limit_price
            desc_order = f"BUY LIMIT (Retroceso {int(limit_retrace * 100)}%)"
    else:
        current_price = tick.bid
        # Si el precio actual ya subió a o por encima de la entrada límite, ejecutar a mercado
        if current_price >= limit_price:
            order_type = mt5.ORDER_TYPE_SELL
            action_type = mt5.TRADE_ACTION_DEAL
            exec_price = round(current_price, digits)
            desc_order = "SELL (A Mercado)"
        else:
            order_type = mt5.ORDER_TYPE_SELL_LIMIT
            action_type = mt5.TRADE_ACTION_PENDING
            exec_price = limit_price
            desc_order = f"SELL LIMIT (Retroceso {int(limit_retrace * 100)}%)"

    request = {
        "action": action_type,
        "symbol": symbol,
        "volume": lot,
        "type": order_type,
        "price": exec_price,
        "sl": sl,
        "tp": tp,
        "deviation": 25,
        "magic": MAGIC_NUMBER,
        "comment": "TRIDENT_415_MT5",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC if action_type == mt5.TRADE_ACTION_DEAL else mt5.ORDER_FILLING_RETURN,
    }

    result = mt5.order_send(request)
    if result.retcode != mt5.TRADE_RETCODE_DONE and action_type == mt5.TRADE_ACTION_DEAL:
        request["type_filling"] = mt5.ORDER_FILLING_RETURN
        result = mt5.order_send(request)

    if result.retcode == mt5.TRADE_RETCODE_DONE:
        icon = "🟢" if order_direction == "BUY" else "🔴"
        msg = (
            f"🔱 <b>TRIDENT 415 — Orden Enviada a MT5</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{icon} <b>Tipo:</b> {desc_order} en {symbol}\n"
            f"📦 <b>Lote:</b> {lot:.2f} | 💵 <b>Riesgo:</b> ${risk_cash:.2f} ({RISK_PCT*100:.1f}%)\n"
            f"📍 <b>Precio Orden:</b> {exec_price}\n"
            f"🛑 <b>Stop Loss:</b> {sl}\n"
            f"🏆 <b>Take Profit:</b> {tp} (R:R 1:{rr_ratio:.1f})\n"
            f"🧭 <b>Macro 4H:</b> {macro_trend}\n"
            f"📋 <b>Detalle:</b> <code>{audit_details}</code>\n"
            f"🆔 <b>Ticket MT5:</b> #{result.order}\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Sincronía 4H S/R -> 15M Wick Trap -> 5M Break.</i>"
        )
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: {desc_order} {lot}L @ {exec_price} enviado con éxito! Ticket #{result.order} | Macro: {macro_trend}")
        if audit_details:
            print(f"[{datetime.now().strftime('%H:%M:%S')}]   Auditoría: {audit_details}")

        if bot_logger:
            bot_logger.trade_event(
                symbol=symbol,
                event_type="ORDER_PENDING" if action_type == mt5.TRADE_ACTION_PENDING else "ORDER_FILLED",
                ticket=result.order,
                order_type=order_direction,
                price=exec_price,
                sl=sl,
                tp=tp,
                lots=lot,
                risk_dist=risk_dist,
                reason=desc_order,
                magic=MAGIC_NUMBER,
                rr_ratio=rr_ratio,
                macro_trend=macro_trend,
                details=audit_details,
            )
        send_telegram(msg, chart_bytes)
        return True
    else:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Error al enviar orden {symbol}: retcode={result.retcode}, comment={result.comment}")
        return False


def analyze_symbol(symbol: str, state: dict, cfg: Optional[dict] = None, max_currency_exposure: int = 1, allow_unoptimized: bool = False):
    """Motor de análisis de 3 marcos temporales (4H -> 15M -> 5M) para MT5 usando configuración por símbolo."""
    # Filtro de Seguridad Permanente: Blacklist
    blacklist = load_trident_blacklist()
    is_bl, bl_reason = is_symbol_blacklisted(symbol, blacklist)
    if is_bl:
        return

    if cfg is None:
        cfg = DEFAULT_CONFIG

    if symbol not in state:
        state[symbol] = {
            "last_15m_time": None,
            "last_5m_time": None,
            "bear_rej_level": None,
            "bull_rej_level": None,
            "bars_bear": 999,
            "bars_bull": 999,
            "last_4h_fetch": 0.0,
            "res_zones": [],
            "sup_zones": [],
            "trend_4h": 0,
            "last_trade_time": None,
        }

    sym_state = state[symbol]

    # Verificar si ya existe posición o límite abierta con Magic 415001
    positions = mt5.positions_get(symbol=symbol)
    if positions:
        for pos in positions:
            if pos.magic == MAGIC_NUMBER:
                return

    orders = mt5.orders_get(symbol=symbol)
    if orders:
        for ord in orders:
            if ord.magic == MAGIC_NUMBER:
                return

    # Cooldown tras operación previa (configurado por símbolo)
    cooldown_m = cfg.get("cooldown_minutes", COOLDOWN_MINUTES)
    if sym_state["last_trade_time"]:
        if (datetime.now() - sym_state["last_trade_time"]).total_seconds() < (cooldown_m * 60):
            return

    # 0. Filtro de Noticias de Alto Impacto (NFP, CPI, FOMC, etc.)
    if economic_cal:
        is_news_blocked, news_reason = economic_cal.is_news_blackout(symbol, datetime.now(timezone.utc))
        if is_news_blocked:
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

    # 1. Macro 4H: Zonas S/R y Tendencia EMA 50 (refrescar cada 30 min)
    lookback_4h = cfg.get("lookback_4h", 250)
    zone_atr_mult = cfg.get("zone_atr_mult", 0.8)
    zone_tolerance = cfg.get("zone_tolerance", 0.15)

    if time.time() - sym_state["last_4h_fetch"] >= 1800 or not sym_state["res_zones"]:
        df4h = get_rates_df(symbol, mt5.TIMEFRAME_H4, max(lookback_4h + 30, 150))
        if not df4h.empty and len(df4h) >= 60:
            sym_state["res_zones"], sym_state["sup_zones"], sym_state["trend_4h"] = detect_4h_zones(
                df4h, zone_atr_mult=zone_atr_mult, zone_tolerance=zone_tolerance
            )
            sym_state["last_4h_fetch"] = time.time()

    res_zones = sym_state["res_zones"]
    sup_zones = sym_state["sup_zones"]
    trend_4h = sym_state["trend_4h"]

    if not res_zones and not sup_zones:
        return

    # 2. Intermedio 15M: Trampa de Mechas (Wick Trap)
    wick_ratio = cfg.get("wick_ratio_15m", WICK_RATIO)
    df15m = get_rates_df(symbol, mt5.TIMEFRAME_M15, 60)
    if df15m.empty or len(df15m) < 20:
        return

    c15 = df15m.iloc[-2]
    body15 = max(abs(c15["close"] - c15["open"]), 1e-6)
    upper_wick = c15["high"] - max(c15["open"], c15["close"])
    lower_wick = min(c15["open"], c15["close"]) - c15["low"]

    bear_rej = (
        trend_4h == -1
        and price_in_zones(c15["low"], c15["high"], res_zones)
        and upper_wick >= body15 * wick_ratio
        and c15["close"] < c15["open"]
    )
    bull_rej = (
        trend_4h == 1
        and price_in_zones(c15["low"], c15["high"], sup_zones)
        and lower_wick >= body15 * wick_ratio
        and c15["close"] > c15["open"]
    )

    if sym_state["last_15m_time"] != c15["datetime"]:
        sym_state["last_15m_time"] = c15["datetime"]
        if bear_rej:
            sym_state["bear_rej_level"] = c15["high"]
            sym_state["bars_bear"] = 0
            chart = generate_chart(df15m, symbol, f"Rechazo Bajista 15M (Mecha {wick_ratio}x)", res_zones, sup_zones)
            send_telegram(f"🟠 <b>RECHAZO BAJISTA 15M</b> | {symbol} | Precio: {c15['close']} (Mecha {wick_ratio}x)", chart)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Rechazo Bajista 15M detectado en {c15['high']:.4f} (Mecha {wick_ratio}x)")

        if bull_rej:
            sym_state["bull_rej_level"] = c15["low"]
            sym_state["bars_bull"] = 0
            chart = generate_chart(df15m, symbol, f"Rechazo Alcista 15M (Mecha {wick_ratio}x)", res_zones, sup_zones)
            send_telegram(f"🔵 <b>RECHAZO ALCISTA 15M</b> | {symbol} | Precio: {c15['close']} (Mecha {wick_ratio}x)", chart)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] {symbol}: Rechazo Alcista 15M detectado en {c15['low']:.4f} (Mecha {wick_ratio}x)")

    # 3. Micro 5M: Quiebre de Estructura e Ingreso Limit
    df5m = get_rates_df(symbol, mt5.TIMEFRAME_M5, 60)
    if df5m.empty or len(df5m) < 25:
        return

    atr5 = calc_atr(df5m, 14).iloc[-2]
    c5 = df5m.iloc[-2]
    prev5 = df5m.iloc[-3]

    valid_window_5m = cfg.get("valid_window_5m", VALID_WINDOW_5M)
    limit_retrace = cfg.get("limit_retrace", LIMIT_RETRACE)
    sl_buffer_atr = cfg.get("sl_buffer_atr", SL_BUFFER_ATR)
    rr_ratio = cfg.get("rr_ratio", RR_RATIO)

    if sym_state["last_5m_time"] != c5["datetime"]:
        sym_state["last_5m_time"] = c5["datetime"]

        # Confirmación SHORT
        if sym_state["bars_bear"] < valid_window_5m and sym_state["bear_rej_level"] is not None:
            sym_state["bars_bear"] += 1
            if c5["close"] < c5["open"] and c5["close"] < prev5["low"]:
                limit_entry = c5["low"] + (c5["high"] - c5["low"]) * limit_retrace
                sl = sym_state["bear_rej_level"] + (atr5 * sl_buffer_atr if not np.isnan(atr5) else 0)
                risk = max(sl - limit_entry, 1e-5)
                tp = limit_entry - risk * rr_ratio
                sym_state["bars_bear"] = 999

                chart = generate_chart(df5m, symbol, f"Sell Limit 5M (R:R 1:{rr_ratio:.1f})", res_zones, sup_zones, entry=limit_entry, sl=sl, tp=tp)
                audit_details = (
                    f"Trident SELL | 4H Trend:{trend_4h} | Rej15M:{sym_state['bear_rej_level']:.5f} | "
                    f"Break5M:{c5['close']:.5f} < {prev5['low']:.5f} | Retrace:{int(limit_retrace*100)}% | ATR5M:{atr5:.5f}"
                )

                # Filtro de Seguridad: Solo operar activos con perfil optimizado
                is_opt = cfg.get("is_optimized", False)
                if not is_opt and not allow_unoptimized:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ [ORDEN BLOQUEADA - PAR NO OPTIMIZADO] Señal SELL en {symbol}, pero NO se envió orden a MT5 porque falta config_trident_{symbol}.json.")
                    print(f"[{datetime.now().strftime('%H:%M:%S')}]    👉 Para calibrar este par ejecuta: python optimize_trident.py --symbols {symbol} --months 12")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            event_type="UNOPTIMIZED_BLOCKED",
                            order_type="SELL",
                            reason=f"Falta config_trident_{symbol}.json",
                            magic=MAGIC_NUMBER,
                            details=audit_details,
                        )
                    msg = (
                        f"⚠️ <b>TRIDENT 415 — Señal SELL en Par NO Optimizado</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Símbolo: <b>{symbol}</b> (SELL)\n"
                        f"📍 Entrada teórica: {limit_entry} | SL: {sl} | TP: {tp}\n"
                        f"🛑 <b>Estado:</b> Orden BLOQUEADA en MT5 (Sin perfil de optimización)\n"
                        f"💡 <b>Acción sugerida:</b> Si deseas operar este par, optimízalo con:\n"
                        f"<code>python optimize_trident.py --symbols {symbol} --months 12</code>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"<i>Tu cuenta está protegida contra parámetros genéricos.</i>"
                    )
                    send_telegram(msg, chart)
                    return

                # Filtro de Correlación Máxima de Divisas
                has_conflict, conflict_msg = check_currency_correlation_conflict(symbol, "SELL", max_exposure=max_currency_exposure)
                if has_conflict:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [Filtro Correlación] Señal SELL en {symbol} descartada -> {conflict_msg}")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            event_type="CORRELATION_BLOCKED",
                            reason=conflict_msg,
                            magic=MAGIC_NUMBER,
                        )
                    return

                if execute_trident_order(
                    symbol, "SELL", limit_entry, sl, tp, rr_ratio=rr_ratio, limit_retrace=limit_retrace,
                    chart_bytes=chart, macro_trend="BEAR (4H -1)", audit_details=audit_details,
                    max_currency_exposure=max_currency_exposure,
                ):
                    sym_state["last_trade_time"] = datetime.now()

        # Confirmación LONG
        if sym_state["bars_bull"] < valid_window_5m and sym_state["bull_rej_level"] is not None:
            sym_state["bars_bull"] += 1
            if c5["close"] > c5["open"] and c5["close"] > prev5["high"]:
                limit_entry = c5["high"] - (c5["high"] - c5["low"]) * limit_retrace
                sl = sym_state["bull_rej_level"] - (atr5 * sl_buffer_atr if not np.isnan(atr5) else 0)
                risk = max(limit_entry - sl, 1e-5)
                tp = limit_entry + risk * rr_ratio
                sym_state["bars_bull"] = 999

                chart = generate_chart(df5m, symbol, f"Buy Limit 5M (R:R 1:{rr_ratio:.1f})", res_zones, sup_zones, entry=limit_entry, sl=sl, tp=tp)
                audit_details = (
                    f"Trident BUY | 4H Trend:{trend_4h} | Rej15M:{sym_state['bull_rej_level']:.5f} | "
                    f"Break5M:{c5['close']:.5f} > {prev5['high']:.5f} | Retrace:{int(limit_retrace*100)}% | ATR5M:{atr5:.5f}"
                )

                # Filtro de Seguridad: Solo operar activos con perfil optimizado
                is_opt = cfg.get("is_optimized", False)
                if not is_opt and not allow_unoptimized:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ [ORDEN BLOQUEADA - PAR NO OPTIMIZADO] Señal BUY en {symbol}, pero NO se envió orden a MT5 porque falta config_trident_{symbol}.json.")
                    print(f"[{datetime.now().strftime('%H:%M:%S')}]    👉 Para calibrar este par ejecuta: python optimize_trident.py --symbols {symbol} --months 12")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            event_type="UNOPTIMIZED_BLOCKED",
                            order_type="BUY",
                            reason=f"Falta config_trident_{symbol}.json",
                            magic=MAGIC_NUMBER,
                            details=audit_details,
                        )
                    msg = (
                        f"⚠️ <b>TRIDENT 415 — Señal BUY en Par NO Optimizado</b>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"Símbolo: <b>{symbol}</b> (BUY)\n"
                        f"📍 Entrada teórica: {limit_entry} | SL: {sl} | TP: {tp}\n"
                        f"🛑 <b>Estado:</b> Orden BLOQUEADA en MT5 (Sin perfil de optimización)\n"
                        f"💡 <b>Acción sugerida:</b> Si deseas operar este par, optimízalo con:\n"
                        f"<code>python optimize_trident.py --symbols {symbol} --months 12</code>\n"
                        f"━━━━━━━━━━━━━━━━━━━━━\n"
                        f"<i>Tu cuenta está protegida contra parámetros genéricos.</i>"
                    )
                    send_telegram(msg, chart)
                    return

                # Filtro de Correlación Máxima de Divisas
                has_conflict, conflict_msg = check_currency_correlation_conflict(symbol, "BUY", max_exposure=max_currency_exposure)
                if has_conflict:
                    print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛡️ [Filtro Correlación] Señal BUY en {symbol} descartada -> {conflict_msg}")
                    if bot_logger:
                        bot_logger.trade_event(
                            symbol=symbol,
                            event_type="CORRELATION_BLOCKED",
                            reason=conflict_msg,
                            magic=MAGIC_NUMBER,
                        )
                    return

                if execute_trident_order(
                    symbol, "BUY", limit_entry, sl, tp, rr_ratio=rr_ratio, limit_retrace=limit_retrace,
                    chart_bytes=chart, macro_trend="BULL (4H +1)", audit_details=audit_details,
                    max_currency_exposure=max_currency_exposure,
                ):
                    sym_state["last_trade_time"] = datetime.now()


def main():
    parser = argparse.ArgumentParser(description="Bot TRIDENT 415 MT5 Auto-Execution (4H -> 15M -> 5M)")
    parser.add_argument("--symbols", nargs="+", default=["AUDUSD", "EURUSD", "DEU40", "GOLD", "USNDAQ100"], help="Lista de símbolos MT5")
    parser.add_argument("--from-watchlist", action="store_true", help="Cargar símbolos prioritarios desde watchlist_trident.json generado por el escáner")
    parser.add_argument("--watchlist-file", type=str, default="watchlist_trident.json", help="Ruta al archivo de watchlist JSON")
    parser.add_argument("--force", action="store_true", help="Ignorar filtro de horarios Londres/NY")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar filtro automático de noticias de alto impacto")
    parser.add_argument("--no-file-log", action="store_true", help="Desactivar guardado automático de archivo log en disco")
    parser.add_argument("--max-currency-exposure", type=int, default=1, help="Máximo de órdenes/posiciones simultáneas en la misma dirección de una divisa (default 1)")
    parser.add_argument("--no-pre-news-be", action="store_true", help="Desactivar movimiento automático a Break-Even de trades abiertos ante noticias")
    parser.add_argument("--allow-unoptimized", action="store_true", help="Permitir ejecución de órdenes en pares sin archivo de optimización JSON (desactivado por defecto para protección)")
    parser.add_argument("--blacklist-file", type=str, default="blacklist_trident.json", help="Ruta al archivo JSON de lista negra de pares")
    parser.add_argument("--ignore-blacklist", action="store_true", help="Desactivar filtrado de pares en lista negra")
    args = parser.parse_args()

    global bot_logger
    bot_logger = BotLogger(bot_name="trident", enable_tee=(not args.no_file_log))

    global economic_cal
    economic_cal = None
    if not args.no_news_filter:
        economic_cal = EconomicCalendar()
        economic_cal.fetch_calendar()

    if mt5 is None:
        print("Error: La librería MetaTrader5 no está instalada.")
        print("Ejecuta: pip install MetaTrader5")
        sys.exit(1)

    print("==================================================")
    print("      TRIDENT 415 — MT5 Auto Execution Bot")
    print("==================================================")

    if not mt5.initialize():
        print(f"Error al conectar con MetaTrader 5: {mt5.last_error()}")
        sys.exit(1)

    acc = mt5.account_info()
    acc_login = acc.login if acc else "Demo"
    acc_bal = acc.balance if acc else 1000.0

    if acc:
        print("Conectado a MT5 exitosamente:")
        print(f"  Cuenta  : #{acc.login} ({acc.company})")
        print(f"  Servidor: {acc.server}")
        print(f"  Balance : ${acc.balance:,.2f} {acc.currency}")
        print(f"  Apalancamiento: 1:{acc.leverage}")
    else:
        print("Conectado a MT5 (sin datos de cuenta).")

    active_symbols = list(args.symbols)
    watchlist_info = {}
    if args.from_watchlist:
        if os.path.exists(args.watchlist_file):
            try:
                with open(args.watchlist_file, "r", encoding="utf-8") as f:
                    wl_data = json.load(f)
                    loaded_syms = wl_data.get("top_broker_symbols") or wl_data.get("top_symbols") or []
                    if loaded_syms:
                        active_symbols = loaded_syms
                        watchlist_info = {item.get("broker_symbol", item.get("symbol")): item for item in wl_data.get("items", [])}
                        print(f"✓ Cargados {len(active_symbols)} símbolos desde {args.watchlist_file}: {', '.join(active_symbols)}")
                    else:
                        print(f"⚠️ {args.watchlist_file} no contiene símbolos válidos. Usando lista por defecto.")
            except Exception as e:
                print(f"⚠️ Error al leer {args.watchlist_file}: {e}. Usando lista por defecto.")
        else:
            print(f"ℹ️ Archivo {args.watchlist_file} no existe aún. Usando lista por defecto: {', '.join(active_symbols)}")

    # Filtro de Lista Negra (Blacklist): excluir pares inviables o descartados
    blacklist = {} if args.ignore_blacklist else load_trident_blacklist(args.blacklist_file)
    if blacklist:
        filtered_symbols = []
        for sym in active_symbols:
            is_bl, bl_reason = is_symbol_blacklisted(sym, blacklist)
            if is_bl:
                print(f"[{datetime.now().strftime('%H:%M:%S')}] 🛑 [BLACKLIST] Símbolo '{sym}' DESCARTADO y omitido de ejecución.")
                print(f"                   👉 Motivo: {bl_reason}")
                if bot_logger:
                    bot_logger.trade_event(
                        symbol=sym,
                        event_type="BLACKLIST_EXCLUDED",
                        reason=bl_reason,
                        magic=MAGIC_NUMBER,
                    )
            else:
                filtered_symbols.append(sym)
        active_symbols = filtered_symbols

    if not active_symbols:
        print("❌ No hay símbolos activos para operar tras aplicar la lista negra. Saliendo.")
        sys.exit(0)

    configs = {sym: load_trident_symbol_config(sym) for sym in active_symbols}

    print(f"Símbolos activos : {', '.join(active_symbols)}")
    print(f"Riesgo por trade : {RISK_PCT * 100:.1f}%")
    print(f"Magic Number     : {MAGIC_NUMBER}")
    print(f"Filtro Noticias  : {'Desactivado (--no-news-filter)' if args.no_news_filter else 'Activo (NFP, CPI, FOMC + Spread Dinámico)'}")
    print(f"Filtro Correlac. : Activo (Máx {args.max_currency_exposure} exposición simultánea por divisa/dirección)")
    print(f"Pre-News BE      : {'Desactivado (--no-pre-news-be)' if args.no_pre_news_be else 'Activo (Protege a BE si profit > 0 ante noticias)'}")
    print(f"Modo Seguridad   : {'⚠️ PERMISIVO (--allow-unoptimized)' if args.allow_unoptimized else '🛡️ ESTRICTO (Solo ejecuta órdenes en pares con config_trident_*.json)'}")
    print("Horario activo   : Forex/Metales/Índices (01:00-05:00 / 06:30-15:00) | Acciones (08:30-15:00 GMT-6)")
    print("--------------------------------------------------")
    print("Perfiles de Configuración Activos:")
    unoptimized_syms = []
    for sym, cfg in configs.items():
        st = cfg.get("stats") or {}
        wl = watchlist_info.get(sym)
        wl_str = f" | Score Escáner: {wl['score']}/100 ({wl['state_label']})" if wl else ""
        if cfg["is_optimized"]:
            print(f"  ✓ {sym:8s} -> R:R 1:{cfg['rr_ratio']:.1f} | 4H Lookback: {cfg['lookback_4h']}v | Zona: {cfg['zone_atr_mult']} ATR | Wick: {cfg['wick_ratio_15m']}x | WR: {st.get('win_rate', 0)}% | PF: {st.get('profit_factor', 0)} | Net: +{st.get('net_r', 0)}R{wl_str}")
        else:
            unoptimized_syms.append(sym)
            print(f"  ⚠️ {sym:8s} -> [SIN CALIBRAR] Monitoreo activo | Ejecución BLOQUEADA (falta config_trident_{sym}.json){wl_str}")

    if unoptimized_syms and not args.allow_unoptimized:
        print("\n" + "!" * 75)
        print(f"🛡️ AVISO DE PROTECCIÓN: {len(unoptimized_syms)} símbolo(s) sin optimizar: {', '.join(unoptimized_syms)}")
        print("   El bot los monitoreará y te enviará alertas si hay señal, pero NO")
        print("   enviará órdenes reales a MT5 hasta que los optimices.")
        print("   Comando para calibrar: python optimize_trident.py --symbols <PAR>")
        print("!" * 75)
    print("==================================================\n")

    cfg_summary = "\n".join([
        f"• <b>{sym}</b>: R:R 1:{c['rr_ratio']:.1f} | Lookback {c['lookback_4h']}v | Wick {c['wick_ratio_15m']}x"
        for sym, c in configs.items()
    ])
    startup_msg = (
        "🔱 <b>Bot MT5 TRIDENT 415 Iniciado</b>\n"
        f"Conectado a cuenta #{acc_login} | Balance: ${acc_bal:,.2f}\n"
        f"Monitoreando: {', '.join(active_symbols)}\n"
        f"Magic: {MAGIC_NUMBER} | Riesgo: {RISK_PCT*100:.1f}%\n"
        f"<b>Perfiles activos:</b>\n{cfg_summary}"
    )
    send_telegram(startup_msg)

    state = {}
    try:
        while True:
            now_sv = datetime.now(EL_SALVADOR_TZ)

            # 1. Cancelar órdenes pendientes que hayan expirado
            cancel_expired_pending_orders(configs)

            # 2. Proteger posiciones abiertas a Break-Even ante noticias inminentes
            if not args.no_pre_news_be and economic_cal:
                protect_open_positions_pre_news(economic_cal)

            # 3. Monitorear según horario de sesión correspondiente a cada activo o con --force
            for sym in active_symbols:
                if args.force or in_session(now_sv, sym):
                    analyze_symbol(sym, state, configs[sym], max_currency_exposure=args.max_currency_exposure, allow_unoptimized=args.allow_unoptimized)

            time.sleep(15)  # Escaneo cada 15 segundos al ritmo de velas de 5 minutos
    except KeyboardInterrupt:
        print("\nDeteniendo bot TRIDENT 415...")
    finally:
        mt5.shutdown()
        print("Conexión con MT5 cerrada.")


if __name__ == "__main__":
    main()
