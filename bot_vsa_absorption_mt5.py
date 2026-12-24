"""
====================================================================================================
🏛️ BOT INSTITUCIONAL VSA-ABSORPTION 151: AUTO-EJECUCIÓN MT5 (1H -> 5M -> 1M)
Metodología Cuantitativa Wyckoff (Effort vs. Result):
  1. Macro 1H: Soportes y Resistencias Fractales Dinámicos + Filtro de Tendencia EMA 50
  2. Intermedio 5M: Filtro de Absorción VSA (RVol >= Umbral, Mecha de Rechazo >= Ratio)
  3. Micro 1M: Gatillo Quirúrgico Micro-CHoCH + Ejecución Adaptativa:
     - MARKET: En activos de escape rápido (ej. USNDAQ100 / USA100)
     - LIMIT: Con retroceso al 50% de la mecha de absorción en activos con retesteo (ej. GOLD, EURUSD)
  4. Gestión de Riesgo: Stop Loss detrás de la mecha institucional + TP optimizado (ej. R:R 1:1.3)
  5. Carga Dinámica: Lee perfiles óptimos desde config_vsa_<SYMBOL>.json
  6. Alertas Visuales: Genera y envía gráfica técnica PNG a Telegram en cada trade.
====================================================================================================
"""

import argparse
import html
import io
import json
import math
import os
import re
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

from bot_logger import BotLogger
from news_filter import EconomicCalendar, is_spread_acceptable

load_dotenv()

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Horarios de alta liquidez según tipo de activo (GMT-6):
SESSIONS_GMT6 = {
    "us_indices": [(dtime(7, 30), dtime(14, 30))],                               # Wall Street Cash (09:30 - 16:30 ET)
    "metals":     [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 30))],  # Londres + Nueva York
    "forex":      [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 0))],   # Londres + Nueva York
}

MAGIC_NUMBER_VSA = 151001  # Magic Number exclusivo de la estrategia VSA-Absorption 151
bot_logger: Optional[BotLogger] = None

# Variables de entorno Telegram
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


def send_telegram(msg: str, chart_bytes: Optional[bytes] = None):
    """Envía notificación a Telegram con texto y gráfico PNG opcional adjunto, con fallback a texto plano si falla HTML."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        if chart_bytes:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            r = requests.post(
                url,
                data={"chat_id": TELEGRAM_CHAT_ID, "caption": msg, "parse_mode": "HTML"},
                files={"photo": ("vsa_chart.png", chart_bytes, "image/png")},
                timeout=12,
            )
            if r.status_code != 200:
                if bot_logger:
                    bot_logger.warning(f"[Telegram] Falló envío HTML ({r.status_code}: {r.text}). Reintentando en texto plano...")
                clean_msg = html.unescape(re.sub(r"<[^>]+>", "", msg))
                r2 = requests.post(
                    url,
                    data={"chat_id": TELEGRAM_CHAT_ID, "caption": clean_msg},
                    files={"photo": ("vsa_chart.png", chart_bytes, "image/png")},
                    timeout=12,
                )
                if r2.status_code != 200 and bot_logger:
                    bot_logger.error(f"[Telegram Error Retry] {r2.status_code}: {r2.text}")
        else:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"}
            r = requests.post(url, json=payload, timeout=8)
            if r.status_code != 200:
                if bot_logger:
                    bot_logger.warning(f"[Telegram] Falló envío HTML ({r.status_code}: {r.text}). Reintentando en texto plano...")
                clean_msg = html.unescape(re.sub(r"<[^>]+>", "", msg))
                r2 = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": clean_msg}, timeout=8)
                if r2.status_code != 200 and bot_logger:
                    bot_logger.error(f"[Telegram Error Retry] {r2.status_code}: {r2.text}")
    except Exception as e:
        if bot_logger:
            bot_logger.error(f"[Telegram Exception] {e}")
        else:
            print(f"[Telegram Exception] {e}")


def generate_vsa_chart(
    df_1m: pd.DataFrame,
    symbol: str,
    direction: str,
    entry_price: float,
    sl_price: float,
    tp_price: float,
    sr_level: float,
    sr_type: str,
    rvol_5m: float,
    entry_mode: str,
) -> Optional[bytes]:
    """
    Genera un gráfico técnico profesional en tema oscuro (PNG en memoria)
    resaltando el nivel S/R 1H, el gatillo Micro-CHoCH 1M y los niveles de Entry, SL y TP.
    """
    if not HAS_MATPLOTLIB or df_1m is None or len(df_1m) < 15:
        return None

    try:
        sub = df_1m.tail(40).reset_index(drop=True)
        fig, (ax_main, ax_vol) = plt.subplots(
            2, 1, figsize=(11, 6.2), dpi=140, gridspec_kw={"height_ratios": [3.5, 1.2]}
        )
        fig.patch.set_facecolor("#121722")
        ax_main.set_facecolor("#181f2f")
        ax_vol.set_facecolor("#181f2f")

        # Dibujar Velas en 1M
        for idx, row in sub.iterrows():
            is_bull = row["close"] >= row["open"]
            c = "#26a69a" if is_bull else "#ef5350"
            ax_main.plot([idx, idx], [row["low"], row["high"]], color=c, linewidth=1.1, zorder=2)
            b_bot = min(row["open"], row["close"])
            b_top = max(row["open"], row["close"])
            h = max(b_top - b_bot, (sub["high"].max() - sub["low"].min()) * 0.003)
            ax_main.bar(idx, h, bottom=b_bot, width=0.6, color=c, edgecolor=c, zorder=3)

            # Barra de volumen
            vol_val = row.get("volume", 1.0)
            ax_vol.bar(idx, vol_val, width=0.6, color=c, alpha=0.7)

        # Zona S/R 1H
        sr_color = "#26a69a" if sr_type == "SUPPORT" else "#ef5350"
        ax_main.axhline(
            sr_level,
            color=sr_color,
            linestyle="--",
            linewidth=1.3,
            label=f"Nivel 1H {sr_type}: {sr_level:.5f}",
            alpha=0.85,
        )

        # Líneas de Trade: Entry, SL, TP
        entry_color = "#29b6f6"
        ax_main.axhline(entry_price, color=entry_color, linestyle="-", linewidth=1.4, label=f"Entry ({entry_mode.upper()}): {entry_price:.5f}")
        ax_main.axhline(sl_price, color="#ff5252", linestyle=":", linewidth=1.4, label=f"Stop Loss: {sl_price:.5f}")
        ax_main.axhline(tp_price, color="#69f0ae", linestyle="-.", linewidth=1.4, label=f"Take Profit: {tp_price:.5f}")

        # Zona sombreada de riesgo/beneficio
        last_x = len(sub) - 1
        ax_main.fill_between([0, last_x], min(entry_price, sl_price), max(entry_price, sl_price), color="#ff5252", alpha=0.12)
        ax_main.fill_between([0, last_x], min(entry_price, tp_price), max(entry_price, tp_price), color="#69f0ae", alpha=0.12)

        # Estilo y anotaciones
        icon = "🟢 COMPRA" if direction == "BUY" else "🔴 VENTA"
        ax_main.set_title(
            f"🏛️ VSA-ABSORPTION 151 | {symbol} — {icon} ({entry_mode.upper()})\n"
            f"RVol 5M: {rvol_5m:.2f}x | {sr_type} 1H: {sr_level:.5f} | Trigger: Micro-CHoCH 1M",
            color="#e0e0e0",
            fontsize=11,
            fontweight="bold",
            pad=10,
        )

        ax_main.tick_params(colors="#9e9e9e", labelsize=8)
        ax_vol.tick_params(colors="#9e9e9e", labelsize=8)
        ax_main.grid(True, linestyle=":", alpha=0.25, color="#546e7a")
        ax_vol.grid(True, linestyle=":", alpha=0.25, color="#546e7a")
        ax_vol.set_ylabel("Volumen", color="#9e9e9e", fontsize=8)

        leg = ax_main.legend(loc="upper left", facecolor="#121722", edgecolor="#37474f", fontsize=8, labelcolor="#e0e0e0")
        leg.get_frame().set_alpha(0.85)

        plt.tight_layout()
        buf = io.BytesIO()
        plt.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception as e:
        if bot_logger:
            bot_logger.error(f"[Chart Error] No se pudo generar gráfica: {e}")
        return None


def get_market_category(symbol: str) -> str:
    """Clasifica el activo para determinar su ventana de sesión y características de spread."""
    s = symbol.upper().replace("/", "").replace(".", "").replace("#", "")
    if any(k in s for k in ["USA100", "USTEC", "NAS100", "US100", "NASDAQ", "NDAQ", "USA500", "US500", "SPX500", "USA30", "US30", "DJI", "DEU40", "GER40"]):
        return "us_indices"
    elif any(k in s for k in ["GOLD", "XAU", "SILVER", "XAG"]):
        return "metals"
    return "forex"


def in_vsa_session(dt: datetime, symbol: str) -> bool:
    """Comprueba si la hora actual está dentro de las sesiones líquidas permitidas."""
    if dt.weekday() >= 5:  # Sábado o Domingo cerrado
        return False
    t = dt.time()
    cat = get_market_category(symbol)
    sessions = SESSIONS_GMT6.get(cat, SESSIONS_GMT6["forex"])
    for s_start, s_end in sessions:
        if s_start <= t <= s_end:
            return True
    return False


def load_vsa_config(symbol: str) -> Dict[str, Any]:
    """
    Carga la configuración cuantitativa óptima desde config_vsa_<SYMBOL>.json.
    Si no existe, utiliza los valores estándar demostrados por la estrategia.
    """
    clean = symbol.replace("/", "").replace(".", "").replace("#", "").upper()
    aliases = [clean]
    if clean in ("GOLD", "XAUUSD", "XAU"):
        aliases.extend(["GOLD", "XAUUSD", "XAU"])
    elif clean in ("USNDAQ100", "USA100", "NAS100", "USTEC", "NASDAQ"):
        aliases.extend(["USNDAQ100", "USA100", "NAS100", "USTEC", "NASDAQ"])
    elif clean in ("EURUSD", "EUR_USD"):
        aliases.extend(["EURUSD", "EUR_USD"])

    for a in aliases:
        cand = f"config_vsa_{a}.json"
        if os.path.exists(cand):
            try:
                with open(cand, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    params = data.get("parameters", {})
                    perf = data.get("performance", {})
                    bot_logger.info(
                        f"[Config] ✓ {symbol}: Cargada configuración optimizada desde {cand} -> "
                        f"Modo: {params.get('entry_mode', 'limit').upper()} | R:R 1:{params.get('rr_ratio', 1.3)} | "
                        f"RVol: {params.get('rvol_threshold', 1.5)} | Wick: {params.get('wick_ratio_min', 0.40)} | "
                        f"LB 1H: {params.get('lookback_sr_1h', 5)} (WR: {perf.get('win_rate', 0)}% | PF: {perf.get('profit_factor', 0)})"
                    )
                    return params
            except Exception as e:
                bot_logger.warning(f"[Config] Error leyendo {cand}: {e}")

    # Valores por defecto de alta fiabilidad si no hay archivo
    cat = get_market_category(symbol)
    default_mode = "market" if cat == "us_indices" else "limit"
    bot_logger.info(f"[Config] {symbol}: Usando configuración base por defecto (Modo: {default_mode.upper()})")
    return {
        "entry_mode": default_mode,
        "rr_ratio": 1.3,
        "rvol_threshold": 1.5 if cat == "metals" else 1.3,
        "wick_ratio_min": 0.40 if cat == "metals" else 0.50,
        "lookback_sr_1h": 5,
        "zone_tol_atr": 0.4 if cat == "metals" else 0.6,
        "use_macro_trend": True,
        "max_pending_wait_m1": 8,
        "choch_lookback_1m": 15,
        "cooldown_bars_1m": 20
    }


def get_min_sl_distance(symbol: str, point: float) -> float:
    """
    Retorna la distancia mínima de Stop Loss institucional para evitar que el spread
    o el micro-ruido toquen prematuramente la posición:
      - Forex: Mínimo 3.5 pips (35 points en 5 dígitos, ej: 0.00035 o 0.035 en JPY)
      - Metales (GOLD): Mínimo $1.50 (15 pips)
      - Índices (USNDAQ100, DEU40): Mínimo 8.0 puntos
    """
    cat = get_market_category(symbol)
    if cat == "forex":
        return max(35.0 * point, 0.00035 if point < 0.001 else 0.035)
    elif cat == "metals":
        return max(1.50, 150.0 * point)
    elif cat == "us_indices":
        return max(8.0, 80.0 * point)
    return max(35.0 * point, 0.00035)


def fetch_rates_dataframe(symbol: str, timeframe, count: int) -> Optional[pd.DataFrame]:
    """Obtiene velas históricas de MT5 y las devuelve en DataFrame de pandas."""
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, count)
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["datetime"] = pd.to_datetime(df["time"], unit="s")
    
    # Manejar volumen
    if "tick_volume" in df.columns:
        df["volume"] = df["tick_volume"].astype(float)
    elif "real_volume" in df.columns:
        df["volume"] = df["real_volume"].astype(float)
    else:
        df["volume"] = 1.0

    return df[["datetime", "open", "high", "low", "close", "volume"]]


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calcula el Average True Range (ATR)."""
    h = df["high"]
    l = df["low"]
    c_prev = df["close"].shift(1)
    tr = pd.concat([h - l, (h - c_prev).abs(), (l - c_prev).abs()], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def detect_fractal_sr_levels(df_1h: pd.DataFrame, lookback: int = 5) -> List[Dict[str, Any]]:
    """Detecta soportes y resistencias fractales en 1H."""
    pivots = []
    n = len(df_1h)
    if n < lookback * 2 + 1:
        return pivots

    for i in range(lookback, n - 1):  # Usar velas cerradas
        h = df_1h["high"].iloc[i]
        l = df_1h["low"].iloc[i]

        is_swing_h = all(h >= df_1h["high"].iloc[i - k] for k in range(1, lookback + 1)) and \
                     all(h >= df_1h["high"].iloc[i + k] for k in range(1, min(lookback + 1, n - i)))

        is_swing_l = all(l <= df_1h["low"].iloc[i - k] for k in range(1, lookback + 1)) and \
                     all(l <= df_1h["low"].iloc[i + k] for k in range(1, min(lookback + 1, n - i)))

        t = df_1h["datetime"].iloc[i]
        if is_swing_h:
            pivots.append({"type": "RESISTANCE", "price": float(h), "time": t})
        if is_swing_l:
            pivots.append({"type": "SUPPORT", "price": float(l), "time": t})

    return pivots


class VSAAbsorptionBot:
    """
    Controlador institucional de la estrategia VSA-Absorption 151 para MT5 con alertas gráficas.
    """

    def __init__(self, symbols: List[str], risk_pct: float = 0.01, dry_run: bool = False, allow_holidays: bool = False):
        self.symbols = symbols
        self.risk_pct = risk_pct
        self.dry_run = dry_run
        self.allow_holidays = allow_holidays
        self.configs: Dict[str, Dict[str, Any]] = {}
        self.active_absorptions: Dict[str, Optional[Dict[str, Any]]] = {s: None for s in symbols}
        self.last_candle_times_1m: Dict[str, Optional[datetime]] = {s: None for s in symbols}
        self.last_candle_times_5m: Dict[str, Optional[datetime]] = {s: None for s in symbols}
        self.calendar = EconomicCalendar()
        self.calendar.fetch_calendar()

        # Inicializar configuraciones por activo
        for s in self.symbols:
            self.configs[s] = load_vsa_config(s)

    def calculate_lot_size(self, symbol: str, entry_price: float, sl_price: float) -> float:
        """Calcula el volumen exacto en lotes en función del riesgo porcentual."""
        info = mt5.symbol_info(symbol)
        if not info:
            return 0.01

        acc_info = mt5.account_info()
        balance = acc_info.balance if acc_info else 1000.0
        risk_money = balance * self.risk_pct

        sl_distance = abs(entry_price - sl_price)
        if sl_distance <= 0:
            return info.volume_min

        point = info.point
        trade_contract_size = info.trade_contract_size
        loss_per_lot = (sl_distance / point) * info.trade_tick_value if info.trade_tick_value > 0 else (sl_distance * trade_contract_size)

        if loss_per_lot <= 0:
            return info.volume_min

        lots = risk_money / loss_per_lot
        step = info.volume_step
        lots = math.floor(lots / step) * step
        lots = max(info.volume_min, min(info.volume_max, lots))
        return round(lots, 2)

    def monitor_pending_orders(self, symbol: str):
        """Monitorea órdenes límite pendientes para cancelar si expiran o si tocaron TP directo."""
        orders = mt5.orders_get(symbol=symbol)
        if not orders:
            return

        tick = mt5.symbol_info_tick(symbol)
        if not tick:
            return

        cfg = self.configs[symbol]
        max_wait_min = cfg.get("max_pending_wait_m1", 8)

        for ord_obj in orders:
            if ord_obj.magic != MAGIC_NUMBER_VSA:
                continue

            order_time = datetime.fromtimestamp(ord_obj.time_setup, tz=timezone.utc)
            now_utc = datetime.now(timezone.utc)
            elapsed_minutes = (now_utc - order_time).total_seconds() / 60.0

            # 1. Cancelar si expira el tiempo límite
            if elapsed_minutes >= max_wait_min:
                bot_logger.info(
                    f"✕ Orden límite #{ord_obj.ticket} en {symbol} cancelada: Expiró tiempo ({elapsed_minutes:.1f}m >= {max_wait_min}m)."
                )
                self._cancel_order(ord_obj.ticket)
                continue

            # 2. Cancelar si el precio alcanzó el TP directo sin dar pullback
            if ord_obj.type == mt5.ORDER_TYPE_BUY_LIMIT:
                if tick.bid >= ord_obj.tp:
                    bot_logger.info(
                        f"✕ Orden límite #{ord_obj.ticket} en {symbol} cancelada: Precio alcanzó TP directo ({tick.bid} >= {ord_obj.tp})."
                    )
                    self._cancel_order(ord_obj.ticket)
            elif ord_obj.type == mt5.ORDER_TYPE_SELL_LIMIT:
                if tick.ask <= ord_obj.tp:
                    bot_logger.info(
                        f"✕ Orden límite #{ord_obj.ticket} en {symbol} cancelada: Precio alcanzó TP directo ({tick.ask} <= {ord_obj.tp})."
                    )
                    self._cancel_order(ord_obj.ticket)

    def _cancel_order(self, ticket: int):
        """Cancela una orden pendiente en MT5."""
        if self.dry_run:
            bot_logger.info(f"[Dry-Run] Cancelación simulada orden #{ticket}")
            return
        req = {
            "action": mt5.TRADE_ACTION_REMOVE,
            "order": ticket,
        }
        res = mt5.order_send(req)
        if res.retcode != mt5.TRADE_RETCODE_DONE:
            bot_logger.error(f"Error cancelando orden #{ticket}: retcode={res.retcode} | {res.comment}")

    def execute_market_order(
        self,
        symbol: str,
        order_type_str: str,
        entry_price: float,
        sl_price: float,
        tp_price: float,
        reason: str,
        chart_bytes: Optional[bytes] = None,
    ):
        """Ejecuta una orden a mercado inmediata (modo MARKET)."""
        lots = self.calculate_lot_size(symbol, entry_price, sl_price)
        action_type = mt5.ORDER_TYPE_BUY if order_type_str == "BUY" else mt5.ORDER_TYPE_SELL

        bot_logger.info(
            f"⚡ EJECUTANDO {order_type_str} A MERCADO [{symbol}] {lots}L @ {entry_price:.5f} | "
            f"SL: {sl_price:.5f} | TP: {tp_price:.5f} | Razón: {reason}"
        )

        safe_reason = html.escape(reason)
        telegram_msg = (
            f"🏛️ <b>VSA-ABSORPTION 151 — ORDEN A MERCADO</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{'🟢' if order_type_str == 'BUY' else '🔴'} <b>Tipo:</b> {order_type_str} MARKET en <b>{symbol}</b>\n"
            f"📦 <b>Volumen:</b> {lots} Lotes (Riesgo: {self.risk_pct * 100:.1f}%)\n"
            f"📍 <b>Precio Ejecución:</b> {entry_price:.5f}\n"
            f"🛑 <b>Stop Loss:</b> {sl_price:.5f}\n"
            f"🏆 <b>Take Profit:</b> {tp_price:.5f} (R:R 1:{self.configs[symbol].get('rr_ratio', 1.3)})\n"
            f"📋 <b>Detalle:</b> {safe_reason}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Wyckoff Effort vs. Result | 1H S/R → 5M Absorción → 1M Micro-CHoCH</i>"
        )

        if self.dry_run:
            bot_logger.info(f"[Dry-Run] Orden {order_type_str} simulada con éxito.")
            send_telegram(f"[SIMULACIÓN DRY-RUN]\n{telegram_msg}", chart_bytes)
            return

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lots,
            "type": action_type,
            "price": entry_price,
            "sl": sl_price,
            "tp": tp_price,
            "deviation": 20,
            "magic": MAGIC_NUMBER_VSA,
            "comment": f"VSA 151 MKT {order_type_str}",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            bot_logger.info(f"✓ ORDEN A MERCADO EJECUTADA #{result.order} en {symbol} ({lots}L)")
            send_telegram(telegram_msg, chart_bytes)
        else:
            bot_logger.error(f"✕ Fallo orden a mercado en {symbol}: retcode={result.retcode if result else 'None'} | {result.comment if result else ''}")

    def place_limit_order(
        self,
        symbol: str,
        order_type_str: str,
        entry_price: float,
        sl_price: float,
        tp_price: float,
        reason: str,
        chart_bytes: Optional[bytes] = None,
    ):
        """Coloca una orden pendiente BUY_LIMIT o SELL_LIMIT (modo LIMIT)."""
        lots = self.calculate_lot_size(symbol, entry_price, sl_price)
        action_type = mt5.ORDER_TYPE_BUY_LIMIT if order_type_str == "BUY" else mt5.ORDER_TYPE_SELL_LIMIT

        bot_logger.info(
            f"⏳ COLOCANDO {order_type_str}_LIMIT [{symbol}] {lots}L @ {entry_price:.5f} | "
            f"SL: {sl_price:.5f} | TP: {tp_price:.5f} | Razón: {reason}"
        )

        safe_reason = html.escape(reason)
        telegram_msg = (
            f"⏳ <b>VSA-ABSORPTION 151 — ORDEN LÍMITE</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"{'🟢' if order_type_str == 'BUY' else '🔴'} <b>Tipo:</b> {order_type_str} LIMIT en <b>{symbol}</b>\n"
            f"📦 <b>Volumen:</b> {lots} Lotes (Riesgo: {self.risk_pct * 100:.1f}%)\n"
            f"📍 <b>Precio Límite (50% Mecha):</b> {entry_price:.5f}\n"
            f"🛑 <b>Stop Loss:</b> {sl_price:.5f}\n"
            f"🏆 <b>Take Profit:</b> {tp_price:.5f} (R:R 1:{self.configs[symbol].get('rr_ratio', 1.3)})\n"
            f"⏱️ <b>Vigencia:</b> {self.configs[symbol].get('max_pending_wait_m1', 8)} velas M1 (auto-cancela si expira o toca TP)\n"
            f"📋 <b>Detalle:</b> {safe_reason}\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Wyckoff Effort vs. Result | 1H S/R → 5M Absorción → 1M Retest</i>"
        )

        if self.dry_run:
            bot_logger.info(f"[Dry-Run] Orden Límite {order_type_str} simulada con éxito.")
            send_telegram(f"[SIMULACIÓN DRY-RUN]\n{telegram_msg}", chart_bytes)
            return

        request = {
            "action": mt5.TRADE_ACTION_PENDING,
            "symbol": symbol,
            "volume": lots,
            "type": action_type,
            "price": entry_price,
            "sl": sl_price,
            "tp": tp_price,
            "deviation": 10,
            "magic": MAGIC_NUMBER_VSA,
            "comment": f"VSA 151 LIM {order_type_str}",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_RETURN,
        }
        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            bot_logger.info(f"✓ ORDEN LÍMITE REGISTRADA #{result.order} en {symbol} ({lots}L)")
            send_telegram(telegram_msg, chart_bytes)
        else:
            bot_logger.error(f"✕ Fallo orden límite en {symbol}: retcode={result.retcode if result else 'None'} | {result.comment if result else ''}")

    def evaluate_symbol(self, symbol: str):
        """Evalúa un símbolo a través del filtro de tres fases 1H -> 5M -> 1M."""
        now_dt = datetime.now(EL_SALVADOR_TZ)

        # 1. Filtro de Sesión
        if not in_vsa_session(now_dt, symbol):
            self.active_absorptions[symbol] = None
            return

        # 2. Filtro de Noticias de Alto Impacto y Festivos de Fin de Año
        active_news, desc_news = self.calendar.is_news_blackout(symbol, allow_holidays=self.allow_holidays)
        if active_news:
            self.active_absorptions[symbol] = None
            return

        # 3. Filtro de Spread Dinámico
        sym_info = mt5.symbol_info(symbol) if mt5 else None
        curr_s = sym_info.spread if sym_info else 0
        spread_ok, curr_spread, max_spread = is_spread_acceptable(symbol, curr_s)
        if not spread_ok:
            return

        # 4. Verificar si ya tenemos posiciones u órdenes activas en este activo
        positions = mt5.positions_get(symbol=symbol)
        if positions:
            for p in positions:
                if p.magic == MAGIC_NUMBER_VSA:
                    self.active_absorptions[symbol] = None
                    return

        orders = mt5.orders_get(symbol=symbol)
        if orders:
            for o in orders:
                if o.magic == MAGIC_NUMBER_VSA:
                    return  # Ya hay una orden pendiente activa esperando llenarse

        cfg = self.configs[symbol]

        # 5. Obtener velas 1H para S/R fractales y Tendencia Macro (EMA 50)
        df_1h = fetch_rates_dataframe(symbol, mt5.TIMEFRAME_H1, count=100)
        if df_1h is None or len(df_1h) < 30:
            return

        df_1h["atr"] = calculate_atr(df_1h, period=14)
        df_1h["ema50"] = df_1h["close"].ewm(span=50, adjust=False).mean()
        sr_pivots = detect_fractal_sr_levels(df_1h, lookback=cfg.get("lookback_sr_1h", 5))

        # 6. Obtener velas 5M para filtro Wyckoff VSA (RVol + Mechas)
        df_5m = fetch_rates_dataframe(symbol, mt5.TIMEFRAME_M5, count=50)
        if df_5m is None or len(df_5m) < 25:
            return

        # Indicadores en 5M (usando velas cerradas iloc[-2])
        df_5m["vol_sma20"] = df_5m["volume"].rolling(20).mean()
        df_5m["rvol"] = df_5m["volume"] / df_5m["vol_sma20"]
        df_5m["range"] = df_5m["high"] - df_5m["low"]
        df_5m["upper_wick"] = df_5m["high"] - df_5m[["open", "close"]].max(axis=1)
        df_5m["lower_wick"] = df_5m[["open", "close"]].min(axis=1) - df_5m["low"]
        df_5m["upper_wick_ratio"] = df_5m["upper_wick"] / df_5m["range"].replace(0, np.nan)
        df_5m["lower_wick_ratio"] = df_5m["lower_wick"] / df_5m["range"].replace(0, np.nan)

        candle_5m_closed = df_5m.iloc[-2]
        c5_time = candle_5m_closed["datetime"]

        # Revisar absorción en 5M cada vez que cierre una vela 5M
        if self.last_candle_times_5m[symbol] != c5_time:
            self.last_candle_times_5m[symbol] = c5_time

            c5 = candle_5m_closed["close"]
            h5 = candle_5m_closed["high"]
            l5 = candle_5m_closed["low"]
            rng5 = candle_5m_closed["range"]
            rvol5 = candle_5m_closed["rvol"]
            l_wick_r = candle_5m_closed["lower_wick_ratio"]
            u_wick_r = candle_5m_closed["upper_wick_ratio"]

            atr_1h = df_1h["atr"].iloc[-2] if not np.isnan(df_1h["atr"].iloc[-2]) else (rng5 * 3)
            ema50_1h = df_1h["ema50"].iloc[-2]
            zone_tol = cfg.get("zone_tol_atr", 0.5) * atr_1h

            macro_buy_ok = True
            macro_sell_ok = True
            if cfg.get("use_macro_trend", True) and not np.isnan(ema50_1h):
                macro_buy_ok = c5 >= ema50_1h
                macro_sell_ok = c5 <= ema50_1h

            # Evaluar absorción frente a niveles S/R de 1H
            rvol_thresh = cfg.get("rvol_threshold", 1.5)
            wick_min = cfg.get("wick_ratio_min", 0.40)

            if rng5 > 0 and rvol5 >= rvol_thresh:
                # Absorción compradora en Soporte
                supps = [p for p in sr_pivots if p["type"] == "SUPPORT" and abs(l5 - p["price"]) <= zone_tol]
                if supps and l_wick_r >= wick_min and ((c5 - l5) / rng5 >= 0.60) and macro_buy_ok:
                    nearest_s = min(supps, key=lambda x: abs(l5 - x["price"]))
                    self.active_absorptions[symbol] = {
                        "type": "BUY",
                        "detected_time": now_dt,
                        "sr_level": nearest_s["price"],
                        "sr_type": "SUPPORT",
                        "extreme_wick": l5,
                        "candle_high": h5,
                        "rvol_5m": rvol5,
                    }
                    bot_logger.info(
                        f"🛡️ [{symbol}] ABSORCIÓN COMPRADORA 5M DETECTADA | Soporte: {nearest_s['price']:.5f} | "
                        f"RVol: {rvol5:.2f}x | Mecha: {l_wick_r*100:.1f}% | Esperando Micro-CHoCH 1M..."
                    )

                # Absorción vendedora en Resistencia
                resists = [p for p in sr_pivots if p["type"] == "RESISTANCE" and abs(h5 - p["price"]) <= zone_tol]
                if resists and u_wick_r >= wick_min and ((h5 - c5) / rng5 >= 0.60) and macro_sell_ok:
                    nearest_r = min(resists, key=lambda x: abs(h5 - x["price"]))
                    self.active_absorptions[symbol] = {
                        "type": "SELL",
                        "detected_time": now_dt,
                        "sr_level": nearest_r["price"],
                        "sr_type": "RESISTANCE",
                        "extreme_wick": h5,
                        "candle_low": l5,
                        "rvol_5m": rvol5,
                    }
                    bot_logger.info(
                        f"🛡️ [{symbol}] ABSORCIÓN VENDEDORA 5M DETECTADA | Resistencia: {nearest_r['price']:.5f} | "
                        f"RVol: {rvol5:.2f}x | Mecha: {u_wick_r*100:.1f}% | Esperando Micro-CHoCH 1M..."
                    )

        # 7. Evaluar Micro-Gatillo en 1M si hay absorción activa
        active_abs = self.active_absorptions[symbol]
        if active_abs is not None:
            # Si pasaron más de 15 minutos desde la absorción, invalidar
            if (now_dt - active_abs["detected_time"]).total_seconds() > 900:
                self.active_absorptions[symbol] = None
                return

            df_1m = fetch_rates_dataframe(symbol, mt5.TIMEFRAME_M1, count=45)
            if df_1m is None or len(df_1m) < 20:
                return

            df_1m["atr"] = calculate_atr(df_1m, period=14)
            candle_1m_closed = df_1m.iloc[-2]
            c1_time = candle_1m_closed["datetime"]

            if self.last_candle_times_1m[symbol] == c1_time:
                return
            self.last_candle_times_1m[symbol] = c1_time

            c1 = candle_1m_closed["close"]
            o1 = candle_1m_closed["open"]
            atr_1m = df_1m["atr"].iloc[-2]
            if np.isnan(atr_1m) or atr_1m <= 0:
                atr_1m = (df_1m["high"].iloc[-2] - df_1m["low"].iloc[-2]) * 1.5

            lookback_choch = cfg.get("choch_lookback_1m", 15)
            rr_ratio = cfg.get("rr_ratio", 1.3)
            entry_mode = cfg.get("entry_mode", "limit").lower()

            point_val = sym_info.point if sym_info else 0.00001
            pip_div = point_val * 10 if point_val < 0.1 else 1.0
            min_sl_dist = get_min_sl_distance(symbol, point_val)
            spread_price = curr_s * point_val

            if active_abs["type"] == "BUY":
                # Micro-CHoCH alcista: cerrar por encima del swing high en 1M
                recent_swing_h = df_1m["high"].iloc[-lookback_choch-2 : -2].max()
                if c1 > recent_swing_h and c1 > o1:
                    raw_sl = active_abs["extreme_wick"] - (0.25 * atr_1m)

                    if entry_mode == "market":
                        entry_p = c1
                    else:  # LIMIT
                        entry_p = active_abs["extreme_wick"] + (c1 - active_abs["extreme_wick"]) * 0.50

                    sl_price = raw_sl
                    sl_dist = entry_p - sl_price

                    # 1. Aplicar buffer de Stop Loss mínimo seguro
                    if sl_dist < min_sl_dist:
                        old_pips = sl_dist / pip_div
                        new_pips = min_sl_dist / pip_div
                        sl_dist = min_sl_dist
                        sl_price = entry_p - min_sl_dist
                        bot_logger.info(
                            f"🛡️ [{symbol}] Stop Loss BUY ajustado al mínimo de seguridad: "
                            f"{old_pips:.1f} -> {new_pips:.1f} pips (protección anti-spread)"
                        )

                    # 2. Filtro Institucional: El spread no debe superar el 25% de la distancia del SL
                    if sl_dist > 0:
                        spread_ratio = spread_price / sl_dist
                        if spread_ratio > 0.25:
                            bot_logger.warning(
                                f"🛡️ [{symbol}] BUY DESCARTADA por spread excesivo: Spread ({spread_price / pip_div:.1f} pips) "
                                f"representa el {spread_ratio * 100:.1f}% del SL ({sl_dist / pip_div:.1f} pips). "
                                f"Límite máximo institucional: 25.0%."
                            )
                            self.active_absorptions[symbol] = None
                            return

                        tp_price = entry_p + (sl_dist * rr_ratio)
                        reason = (
                            f"Absorción 5M RVol {active_abs['rvol_5m']:.1f}x en Soporte {active_abs['sr_level']:.5f} + "
                            f"Micro-CHoCH 1M ({c1:.5f} > {recent_swing_h:.5f})"
                        )
                        chart_png = generate_vsa_chart(
                            df_1m, symbol, "BUY", entry_p, sl_price, tp_price,
                            active_abs["sr_level"], active_abs["sr_type"], active_abs["rvol_5m"], entry_mode
                        )
                        if entry_mode == "market":
                            self.execute_market_order(symbol, "BUY", entry_p, sl_price, tp_price, reason, chart_png)
                        else:  # LIMIT
                            self.place_limit_order(symbol, "BUY", entry_p, sl_price, tp_price, reason, chart_png)
                        self.active_absorptions[symbol] = None

            elif active_abs["type"] == "SELL":
                # Micro-CHoCH bajista: cerrar por debajo del swing low en 1M
                recent_swing_l = df_1m["low"].iloc[-lookback_choch-2 : -2].min()
                if c1 < recent_swing_l and c1 < o1:
                    raw_sl = active_abs["extreme_wick"] + (0.25 * atr_1m)

                    if entry_mode == "market":
                        entry_p = c1
                    else:  # LIMIT
                        entry_p = active_abs["extreme_wick"] - (active_abs["extreme_wick"] - c1) * 0.50

                    sl_price = raw_sl
                    sl_dist = sl_price - entry_p

                    # 1. Aplicar buffer de Stop Loss mínimo seguro
                    if sl_dist < min_sl_dist:
                        old_pips = sl_dist / pip_div
                        new_pips = min_sl_dist / pip_div
                        sl_dist = min_sl_dist
                        sl_price = entry_p + min_sl_dist
                        bot_logger.info(
                            f"🛡️ [{symbol}] Stop Loss SELL ajustado al mínimo de seguridad: "
                            f"{old_pips:.1f} -> {new_pips:.1f} pips (protección anti-spread)"
                        )

                    # 2. Filtro Institucional: El spread no debe superar el 25% de la distancia del SL
                    if sl_dist > 0:
                        spread_ratio = spread_price / sl_dist
                        if spread_ratio > 0.25:
                            bot_logger.warning(
                                f"🛡️ [{symbol}] SELL DESCARTADA por spread excesivo: Spread ({spread_price / pip_div:.1f} pips) "
                                f"representa el {spread_ratio * 100:.1f}% del SL ({sl_dist / pip_div:.1f} pips). "
                                f"Límite máximo institucional: 25.0%."
                            )
                            self.active_absorptions[symbol] = None
                            return

                        tp_price = entry_p - (sl_dist * rr_ratio)
                        reason = (
                            f"Absorción 5M RVol {active_abs['rvol_5m']:.1f}x en Resistencia {active_abs['sr_level']:.5f} + "
                            f"Micro-CHoCH 1M ({c1:.5f} < {recent_swing_l:.5f})"
                        )
                        chart_png = generate_vsa_chart(
                            df_1m, symbol, "SELL", entry_p, sl_price, tp_price,
                            active_abs["sr_level"], active_abs["sr_type"], active_abs["rvol_5m"], entry_mode
                        )
                        if entry_mode == "market":
                            self.execute_market_order(symbol, "SELL", entry_p, sl_price, tp_price, reason, chart_png)
                        else:  # LIMIT
                            self.place_limit_order(symbol, "SELL", entry_p, sl_price, tp_price, reason, chart_png)
                        self.active_absorptions[symbol] = None


def main():
    parser = argparse.ArgumentParser(description="Bot MT5 Estrategia VSA-Absorption 151")
    parser.add_argument("--symbols", nargs="+", default=["USNDAQ100", "GOLD", "EURUSD"], help="Símbolos separados por coma o por espacio")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo fraccional por trade (default: 0.01 = 1%)")
    parser.add_argument("--dry-run", action="store_true", help="Modo simulación sin órdenes reales")
    parser.add_argument("--allow-holidays", action="store_true", help="Permite operar durante festivos de fin de año (23 Dic - 02 Ene)")
    args = parser.parse_args()

    # Procesar símbolos tanto si vienen separados por espacio (--symbols A B C) como por coma (--symbols A,B,C)
    raw_symbols = args.symbols if isinstance(args.symbols, list) else [args.symbols]
    symbols_list = []
    for item in raw_symbols:
        for s in item.split(","):
            s_clean = s.strip()
            if s_clean and s_clean not in symbols_list:
                symbols_list.append(s_clean)

    global bot_logger
    bot_logger = BotLogger("vsa_absorption_151")

    bot_logger.info("=================================================================")
    bot_logger.info("   🏛️ BOT MT5 VSA-ABSORPTION 151: WYCKOFF MULTI-TEMPORAL")
    bot_logger.info("=================================================================")

    if mt5 is None:
        bot_logger.critical("MetaTrader5 no está instalado en este entorno.")
        sys.exit(1)

    if not mt5.initialize():
        bot_logger.critical(f"Fallo al conectar con MT5: {mt5.last_error()}")
        sys.exit(1)

    acc = mt5.account_info()
    if acc:
        bot_logger.info(
            f"Conectado a MT5 exitosamente:\n"
            f"  Cuenta  : #{acc.login} ({acc.company})\n"
            f"  Servidor: {acc.server}\n"
            f"  Balance : ${acc.balance:,.2f} {acc.currency}\n"
            f"  Leverage: 1:{acc.leverage}"
        )

    bot_logger.info(f"Símbolos activos : {', '.join(symbols_list)}")
    bot_logger.info(f"Riesgo por trade : {args.risk * 100:.1f}%")
    bot_logger.info(f"Dry-Run          : {'Sí (Simulación)' if args.dry_run else 'No (Órdenes reales)'}")
    bot_logger.info(f"Alertas Gráficas : {'Activas (Matplotlib)' if HAS_MATPLOTLIB else 'Desactivadas (Matplotlib ausente)'}")
    has_tg = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
    bot_logger.info(f"Alertas Telegram : {'Activas (Chat: ' + TELEGRAM_CHAT_ID[:4] + '***)' if has_tg else 'DESACTIVADAS (Faltan variables TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID)'}")
    bot_logger.info("=================================================================")

    if has_tg:
        send_telegram(
            f"🚀 <b>BOT VSA-ABSORPTION 151 INICIADO</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Símbolos: <b>{', '.join(symbols_list)}</b>\n"
            f"Modo: <b>{'Simulación (Dry-Run)' if args.dry_run else 'Real MT5'}</b>\n"
            f"Riesgo: <b>{args.risk * 100:.1f}%</b> por operación\n"
            f"Horario: Londres (01:00-05:00) y NY (06:30-13:00) GMT-6"
        )

    bot = VSAAbsorptionBot(symbols=symbols_list, risk_pct=args.risk, dry_run=args.dry_run, allow_holidays=args.allow_holidays)

    try:
        while True:
            for s in symbols_list:
                try:
                    bot.monitor_pending_orders(s)
                    bot.evaluate_symbol(s)
                except Exception as e:
                    bot_logger.error(f"Error procesando {s}: {e}")
            time.sleep(1)
    except KeyboardInterrupt:
        bot_logger.info("Detención solicitada por el usuario. Cerrando conexión...")
    finally:
        mt5.shutdown()
        bot_logger.info("Bot finalizado correctamente.")


if __name__ == "__main__":
    main()
