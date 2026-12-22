"""
========================================================================================
🔱 TRIDENT 415 — Escáner Semanal Multi-Activo & Generador de Watchlist
Analiza 4H Zonas S/R, EMA50 y Proximidad de Rebote en:
- Forex Majors & Cruces
- Metales & Energía (GOLD, SILVER, USOIL)
- Índices y Acciones Líderes (USNDAQ100, USA500, NVDA, AAPL, MSFT, etc.)
Genera reportes con gráficos en Telegram y exporta a 'watchlist_trident.json'.
Soporta ejecución manual o modo continuo (--daemon) para VPS.
========================================================================================
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches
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

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona Horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Telegram Configuration
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Archivos de salida
WATCHLIST_FILE = "watchlist_trident.json"
SCANNER_STATE_FILE = "scanner_trident_state.json"
BLACKLIST_FILE = "blacklist_trident.json"

# Universos predefinidos de activos
UNIVERSE_CONFIG = {
    "FOREX": [
        "EURUSD", "GBPUSD", "USDJPY", "AUDUSD",
        "NZDUSD", "USDCAD", "USDCHF", "EURJPY", "GBPJPY"
    ],
    "METALS_ENERGY": [
        "GOLD", "SILVER", "USOIL"
    ],
    "INDICES": [
        "USNDAQ100", "USA500", "DEU40"
    ],
    "STOCKS": [
        "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA"
    ]
}

# Mapeo de alias comunes entre brokers
SYMBOL_ALIASES = {
    "GOLD": ["XAUUSD", "GOLD", "GOLD.pro", "XAUUSD.pro", "GOLD.ecn"],
    "SILVER": ["XAGUSD", "SILVER", "SILVER.pro", "XAGUSD.pro"],
    "USOIL": ["USOIL", "WTI", "USOIL.pro", "CRUDESOIL", "CL"],
    "USNDAQ100": ["USNDAQ100", "USA100", "NAS100", "USTEC", "NQ"],
    "USA500": ["USA500", "US500", "SPX500", "ES"],
    "DEU40": ["DEU40", "GER40", "GER30", "DAX40", "DAX30"],
    "AAPL": ["AAPL", "Apple", "AppleInc", "AAPL.O", "AAPL.US", "AAPL_US", "#Apple", "#AAPL"],
    "NVDA": ["NVDA", "Nvidia", "NVIDIA", "NVDA.O", "NVDA.US", "NVDA_US", "#Nvidia", "#NVDA"],
    "MSFT": ["MSFT", "Microsoft", "MSFT.O", "MSFT.US", "MSFT_US", "#Microsoft", "#MSFT"],
    "AMZN": ["AMZN", "Amazon", "AMZN.O", "AMZN.US", "AMZN_US", "#Amazon", "#AMZN"],
    "GOOGL": ["GOOGL", "GOOG", "Google", "Alphabet", "GOOGL.O", "GOOGL.US", "#Google", "#Alphabet", "#GOOGL", "#GOOG"],
    "META": ["META", "Facebook", "FB", "MetaPlatforms", "META.O", "META.US", "#Facebook", "#Meta", "#META"],
    "TSLA": ["TSLA", "Tesla", "TSLA.O", "TSLA.US", "TSLA_US", "#Tesla", "#TSLA"],
}

# Palabras clave para resolver acciones por la descripción oficial en MT5
COMPANY_KEYWORDS = {
    "AAPL": ["APPLE"],
    "NVDA": ["NVIDIA"],
    "MSFT": ["MICROSOFT"],
    "AMZN": ["AMAZON"],
    "GOOGL": ["GOOGLE", "ALPHABET"],
    "META": ["META PLATFORMS", "FACEBOOK"],
    "TSLA": ["TESLA"],
}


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
        if clean == clean_b or clean.startswith(clean_b):
            motivo = info.get("motivo") or info.get("reason", "Par en lista negra permanente")
            return True, motivo
    return False, None


def send_telegram_msg(msg: str) -> bool:
    """Envía mensaje de texto HTML a Telegram."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or requests is None:
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        resp = requests.post(
            url,
            json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "HTML"},
            timeout=10
        )
        return resp.status_code == 200
    except Exception as e:
        print(f"[Telegram Error] {e}")
        return False


def send_telegram_photo(caption: str, photo_bytes: bytes) -> bool:
    """Envía foto con texto HTML a Telegram."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID or requests is None or not photo_bytes:
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
        resp = requests.post(
            url,
            data={"chat_id": TELEGRAM_CHAT_ID, "caption": caption, "parse_mode": "HTML"},
            files={"photo": ("scanner_4h.png", photo_bytes, "image/png")},
            timeout=15
        )
        return resp.status_code == 200
    except Exception as e:
        print(f"[Telegram Photo Error] {e}")
        return False


def find_broker_symbol(symbol: str, raw_symbols: list) -> Optional[str]:
    """Resuelve el nombre exacto del símbolo en el broker MT5 analizando ticker, alias y descripción oficial."""
    if not raw_symbols:
        return None

    # Mapeo de objetos SymbolInfo o strings
    sym_dict = {}
    for s in raw_symbols:
        if hasattr(s, "name"):
            sym_dict[s.name] = (s.name, getattr(s, "description", "") or "")
        else:
            sym_dict[str(s)] = (str(s), "")

    names = list(sym_dict.keys())

    # 1. Coincidencia exacta de nombre
    if symbol in sym_dict:
        return symbol

    # 2. Prefijo '#' (muy común en FxPro para acciones e índices)
    if f"#{symbol}" in sym_dict:
        return f"#{symbol}"

    # 3. Revisar lista de alias predeterminados
    aliases = SYMBOL_ALIASES.get(symbol.upper(), [])
    for al in aliases:
        if al in sym_dict:
            return al
        if f"#{al}" in sym_dict:
            return f"#{al}"

    # 4. Búsqueda insensible a mayúsculas/minúsculas y caracteres especiales en nombres
    clean_target = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
    for name in names:
        clean_name = name.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
        if clean_name == clean_target:
            return name

    # 5. Búsqueda de contención de alias en nombres
    for al in aliases:
        clean_al = al.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
        for name in names:
            clean_name = name.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
            if clean_name == clean_al or clean_name.startswith(clean_al):
                return name

    # 6. Búsqueda por palabras clave en la descripción del símbolo (ej: "Apple Inc", "Tesla Inc")
    desc_keywords = COMPANY_KEYWORDS.get(symbol.upper(), [])
    if desc_keywords:
        for name, (_, desc) in sym_dict.items():
            desc_upper = desc.upper()
            for kw in desc_keywords:
                if kw in desc_upper:
                    return name

    return None


def get_4h_dataframe(broker_symbol: str, n_bars: int = 350) -> Optional[pd.DataFrame]:
    """Descarga velas 4H (~3 meses) directamente desde MT5."""
    if mt5 is None:
        return None
    # Asegurar que esté visible en la lista de cotizaciones
    mt5.symbol_select(broker_symbol, True)
    rates = mt5.copy_rates_from_pos(broker_symbol, mt5.TIMEFRAME_H4, 0, n_bars)
    if rates is None or len(rates) < 60:
        return None
    df = pd.DataFrame(rates)
    df["datetime"] = pd.to_datetime(df["time"], unit="s")
    return df[["datetime", "open", "high", "low", "close", "tick_volume"]]


def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calcula Average True Range (ATR)."""
    high_low = df["high"] - df["low"]
    high_close = (df["high"] - df["close"].shift()).abs()
    low_close = (df["low"] - df["close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def detect_4h_zones(
    df4h: pd.DataFrame,
    pivot_len: int = 5,
    zone_atr_mult: float = 0.8,
    zone_tolerance: float = 0.15,
    max_zones: int = 6
) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]], int, pd.Series]:
    """
    Identifica zonas vivas de Soporte y Resistencia 4H y tendencia EMA50.
    Retorna: (res_zones, sup_zones, trend_4h, ema50)
    """
    atr = calc_atr(df4h, 14)
    ema50 = df4h["close"].ewm(span=50, adjust=False).mean()
    res_zones: List[Tuple[float, float]] = []
    sup_zones: List[Tuple[float, float]] = []

    n = pivot_len
    for i in range(n, len(df4h)):
        c4_close = df4h["close"].iloc[i]
        cur_atr = atr.iloc[i] if (not np.isnan(atr.iloc[i]) and atr.iloc[i] > 0) else 0.0010
        tol = zone_tolerance * cur_atr

        # Invalidar zonas penetradas con margen de tolerancia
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
    return res_zones[-max_zones:], sup_zones[-max_zones:], trend_4h, ema50


def analyze_asset_opportunity(
    symbol: str,
    broker_symbol: str,
    category: str,
    df4h: pd.DataFrame
) -> Optional[dict]:
    """Evalúa la configuración técnica de 4H y calcula el Opportunity Score (0 a 100)."""
    if df4h is None or len(df4h) < 60:
        return None

    res_zones, sup_zones, trend_4h, ema50 = detect_4h_zones(df4h)
    atr_series = calc_atr(df4h, 14)
    cur_atr = float(atr_series.iloc[-1])
    if np.isnan(cur_atr) or cur_atr <= 0:
        cur_atr = float(df4h["close"].iloc[-1] * 0.005)

    last_close = float(df4h["close"].iloc[-1])
    cur_ema50 = float(ema50.iloc[-1])
    prev_ema50 = float(ema50.iloc[-10]) if len(ema50) >= 10 else cur_ema50
    ema_slope = cur_ema50 - prev_ema50

    # 1. Determinar zonas objetivo según tendencia institucional
    # Si BULL (+1): buscamos retroceso a Soporte
    # Si BEAR (-1): buscamos retroceso a Resistencia
    target_zone = None
    target_type = "SOPORTE" if trend_4h == 1 else "RESISTENCIA"
    candidate_zones = sup_zones if trend_4h == 1 else res_zones

    # Si la lista de la dirección principal está vacía, considerar la zona más cercana
    if not candidate_zones:
        candidate_zones = res_zones if trend_4h == 1 else sup_zones
        target_type = "RESISTENCIA" if trend_4h == 1 else "SOPORTE"

    if not candidate_zones:
        return None  # Sin zonas históricas vivas

    # Calcular distancia a cada zona candidata
    best_zone = None
    min_dist_pts = float("inf")
    inside_zone = False

    for bot, top in candidate_zones:
        if bot <= last_close <= top:
            best_zone = (bot, top)
            min_dist_pts = 0.0
            inside_zone = True
            break
        elif last_close > top:
            dist = last_close - top
            if dist < min_dist_pts:
                min_dist_pts = dist
                best_zone = (bot, top)
        else:  # last_close < bot
            dist = bot - last_close
            if dist < min_dist_pts:
                min_dist_pts = dist
                best_zone = (bot, top)

    target_zone = best_zone
    dist_atr = min_dist_pts / cur_atr if cur_atr > 0 else 999.0

    # 2. Información de Spread del Broker
    sym_info = mt5.symbol_info(broker_symbol) if mt5 else None
    spread_pts = sym_info.spread if sym_info else 10
    point = sym_info.point if sym_info else 0.0001
    digits = sym_info.digits if sym_info else 5
    spread_price = spread_pts * point
    spread_atr_ratio = spread_price / cur_atr if cur_atr > 0 else 0.05

    # 3. Cálculo de Puntaje (Score 0-100)
    # Factor A: Proximidad a Zona (0 - 55 pts)
    score_proximity = 0.0
    if inside_zone or dist_atr <= 0.05:
        score_proximity = 55.0
        state_label = "🔥 EN ZONA"
    elif dist_atr <= 0.5:
        score_proximity = 45.0 + (1.0 - (dist_atr / 0.5)) * 9.0  # 45 a 54 pts
        state_label = "🟡 ZONA CALIENTE"
    elif dist_atr <= 1.2:
        score_proximity = 30.0 + (1.0 - ((dist_atr - 0.5) / 0.7)) * 14.0  # 30 a 44 pts
        state_label = "🟢 APROXIMACIÓN"
    elif dist_atr <= 2.0:
        score_proximity = 15.0 + (1.0 - ((dist_atr - 1.2) / 0.8)) * 14.0  # 15 a 29 pts
        state_label = "⚪ LEJOS"
    else:
        score_proximity = max(5.0, 15.0 - (dist_atr - 2.0) * 2.0)
        state_label = "⚪ MUY LEJOS"

    # Factor B: Calidad de Tendencia 4H & EMA50 (0 - 25 pts)
    score_trend = 0.0
    # Alineación con EMA50
    if (trend_4h == 1 and last_close > cur_ema50) or (trend_4h == -1 and last_close < cur_ema50):
        score_trend += 18.0
    # Pendiente favorable de la EMA
    if (trend_4h == 1 and ema_slope > 0) or (trend_4h == -1 and ema_slope < 0):
        score_trend += 7.0
    else:
        score_trend += 2.0

    # Penalización si el precio está sobre-extendido (>3 ATR de la EMA50)
    dist_ema_atr = abs(last_close - cur_ema50) / cur_atr if cur_atr > 0 else 0
    if dist_ema_atr > 3.0:
        score_trend = max(0.0, score_trend - 10.0)

    # Factor C: Eficiencia de Spread vs ATR (0 - 20 pts)
    score_spread = 0.0
    if spread_atr_ratio < 0.03:
        score_spread = 20.0
    elif spread_atr_ratio < 0.07:
        score_spread = 13.0
    elif spread_atr_ratio < 0.12:
        score_spread = 6.0
    else:
        score_spread = 0.0

    total_score = int(round(score_proximity + score_trend + score_spread))
    total_score = max(0, min(100, total_score))

    return {
        "symbol": symbol,
        "broker_symbol": broker_symbol,
        "category": category,
        "score": total_score,
        "state_label": state_label,
        "trend_4h": "BULL (+1)" if trend_4h == 1 else "BEAR (-1)",
        "trend_val": trend_4h,
        "last_close": last_close,
        "cur_atr": cur_atr,
        "dist_pts": min_dist_pts,
        "dist_atr": dist_atr,
        "target_type": target_type,
        "target_zone": target_zone,
        "res_zones": res_zones,
        "sup_zones": sup_zones,
        "cur_ema50": cur_ema50,
        "spread_pts": spread_pts,
        "digits": digits,
        "df4h": df4h,
    }


def generate_4h_zone_chart(item: dict) -> Optional[bytes]:
    """Genera una imagen técnica de alta resolución (4H) destacando las zonas S/R identificadas."""
    if plt is None or "df4h" not in item:
        return None

    try:
        df4h = item["df4h"]
        # Mostrar las últimas 45 velas 4H (~7-8 días de acción del precio)
        sub = df4h.tail(45).reset_index(drop=True)
        if len(sub) < 15:
            return None

        symbol = item["symbol"]
        digits = item["digits"]
        res_zones = item["res_zones"]
        sup_zones = item["sup_zones"]
        target_zone = item["target_zone"]
        target_type = item["target_type"]
        last_close = item["last_close"]
        score = item["score"]
        state_label = item["state_label"]
        trend_str = item["trend_4h"]

        fig, ax = plt.subplots(figsize=(11, 5.5), dpi=130)
        fig.patch.set_facecolor("#131722")
        ax.set_facecolor("#131722")

        # Dibujar Velas Japonesas
        for idx, row in sub.iterrows():
            is_green = row["close"] >= row["open"]
            color = "#26a69a" if is_green else "#ef5350"
            ax.plot([idx, idx], [row["low"], row["high"]], color=color, linewidth=1.2, zorder=3)
            body_bot = min(row["open"], row["close"])
            body_h = max(abs(row["close"] - row["open"]), (sub["high"].max() - sub["low"].min()) * 0.003)
            ax.bar(idx, body_h, bottom=body_bot, width=0.6, color=color, edgecolor=color, zorder=4)

        # Dibujar EMA 50
        ema50_sub = sub["close"].ewm(span=50, adjust=False).mean()
        ax.plot(sub.index, ema50_sub, color="#2962ff", linewidth=1.6, label="EMA 50 (4H)", zorder=5)

        y_min = sub["low"].min()
        y_max = sub["high"].max()
        pad = (y_max - y_min) * 0.12
        y_lo, y_hi = y_min - pad, y_max + pad

        # Dibujar Zonas de Resistencia (Rojo traslúcido)
        for bot, top in res_zones:
            if top >= y_lo and bot <= y_hi:
                is_target = (target_zone is not None and abs(bot - target_zone[0]) < 1e-4)
                alpha = 0.35 if is_target else 0.18
                edgecolor = "#ff1744" if is_target else "none"
                linewidth = 1.5 if is_target else 0.0
                ax.axhspan(bot, top, facecolor="#ef5350", alpha=alpha, edgecolor=edgecolor, linewidth=linewidth, zorder=1)
                ax.text(len(sub) - 1, (bot + top) / 2, f" Res 4H [{top:.{digits}f}]", color="#ef5350", fontsize=8, va="center", ha="right", zorder=6)

        # Dibujar Zonas de Soporte (Verde traslúcido)
        for bot, top in sup_zones:
            if top >= y_lo and bot <= y_hi:
                is_target = (target_zone is not None and abs(bot - target_zone[0]) < 1e-4)
                alpha = 0.35 if is_target else 0.18
                edgecolor = "#00e676" if is_target else "none"
                linewidth = 1.5 if is_target else 0.0
                ax.axhspan(bot, top, facecolor="#26a69a", alpha=alpha, edgecolor=edgecolor, linewidth=linewidth, zorder=1)
                ax.text(len(sub) - 1, (bot + top) / 2, f" Sup 4H [{bot:.{digits}f}]", color="#26a69a", fontsize=8, va="center", ha="right", zorder=6)

        # Línea de Precio Actual
        ax.axhline(last_close, color="#ffeb3b", linestyle="--", linewidth=1.2, zorder=6)
        ax.text(0, last_close, f" Precio: {last_close:.{digits}f} ", color="#131722", bbox=dict(boxstyle="square,pad=0.2", facecolor="#ffeb3b", edgecolor="none"), fontsize=8, fontweight="bold", va="center", zorder=7)

        # Etiqueta de la Zona Objetivo
        if target_zone:
            t_bot, t_top = target_zone
            t_mid = (t_bot + t_top) / 2
            t_color = "#26a69a" if target_type == "SOPORTE" else "#ef5350"
            ax.annotate(
                f">> Zona Objetivo TRIDENT ({target_type})\n[{t_bot:.{digits}f} - {t_top:.{digits}f}]",
                xy=(len(sub) - 10, t_mid),
                xytext=(len(sub) - 22, t_mid + (y_hi - y_lo) * 0.10),
                arrowprops=dict(facecolor=t_color, shrink=0.08, width=1.5, headwidth=6),
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#1e222d", edgecolor=t_color, linewidth=1.2),
                color="#ffffff",
                fontsize=8,
                fontweight="bold",
                zorder=8
            )

        # Tarjeta informativa superior izquierda
        info_text = (
            f"🔱 TRIDENT 415 — SCANNER SEMANAL\n"
            f"Activo: {symbol} | Cat: {item['category']}\n"
            f"Score: {score}/100 | {state_label}\n"
            f"Tendencia 4H: {trend_str} | Distancia: {item['dist_atr']:.2f} ATR"
        )
        ax.text(
            0.02, 0.95, info_text,
            transform=ax.transAxes,
            bbox=dict(boxstyle="round,pad=0.5", facecolor="#1e222d", edgecolor="#2962ff", linewidth=1.4),
            color="#ffffff",
            fontsize=8.5,
            family="monospace",
            va="top",
            zorder=9
        )

        ax.set_ylim(y_lo, y_hi)
        ax.set_xlim(-1, len(sub) + 2)
        ax.grid(True, linestyle=":", alpha=0.2, color="#787b86")
        ax.tick_params(colors="#787b86", labelsize=8)
        for spine in ax.spines.values():
            spine.set_color("#2a2e39")

        plt.title(f"Análisis 4H: {symbol} — Zonas S/R y Oportunidad Semanal", color="#d1d4dc", fontsize=11, pad=10, fontweight="bold")
        plt.tight_layout()

        buf = io.BytesIO()
        plt.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception as e:
        print(f"[Chart Error] {item.get('symbol', 'UNKNOWN')}: {e}")
        return None


def run_weekly_scan(
    categories: Optional[List[str]] = None,
    symbols: Optional[List[str]] = None,
    send_telegram: bool = True,
    top_n_export: int = 6
) -> List[dict]:
    """Ejecuta el escaneo de todos los universos de activos y devuelve ranking ordenado."""
    print("\n" + "=" * 80)
    print("🔱 TRIDENT 415 — EJECUTANDO ESCÁNER SEMANAL MULTI-ACTIVO")
    print(f"Hora Local El Salvador (GMT-6): {datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)

    if mt5 is None or not mt5.initialize():
        err = mt5.last_error() if mt5 else "Librería MetaTrader5 no encontrada"
        print(f"❌ Error al conectar con MetaTrader 5: {err}")
        return []

    # Obtener todos los símbolos disponibles en el broker
    raw_symbols = mt5.symbols_get()
    raw_symbols_list = list(raw_symbols) if raw_symbols else []
    print(f"✓ Conectado a MT5. Símbolos disponibles en broker: {len(raw_symbols_list)}")

    target_cats = categories if categories else list(UNIVERSE_CONFIG.keys())
    results: List[dict] = []

    # Filtrar por símbolos específicos si se solicitó
    target_symbols_filter = None
    if symbols:
        target_symbols_filter = [s.upper().replace("/", "").replace(".", "").replace("#", "") for s in symbols]
        all_known = [s.upper() for cat_syms in UNIVERSE_CONFIG.values() for s in cat_syms]
        custom_syms = [s for s in target_symbols_filter if s not in all_known]
        if custom_syms:
            UNIVERSE_CONFIG["CUSTOM"] = custom_syms
            if "CUSTOM" not in target_cats:
                target_cats.append("CUSTOM")

    # Cargar lista negra de activos ignorados
    blacklist = load_trident_blacklist()
    if blacklist:
        print(f"🛑 Blacklist activa: {len(blacklist)} activo(s) ignorados ({', '.join(blacklist.keys())})")

    for cat in target_cats:
        symbols_list = UNIVERSE_CONFIG.get(cat, [])
        print(f"\n🔍 Escaneando categoría [{cat}] ({len(symbols_list)} activos)...")

        for sym in symbols_list:
            if target_symbols_filter and sym.upper() not in target_symbols_filter:
                continue

            is_bl, bl_reason = is_symbol_blacklisted(sym, blacklist)
            if is_bl:
                print(f"  🛑 {sym:10s} -> OMITIDO por Blacklist: {bl_reason}")
                continue

            broker_sym = find_broker_symbol(sym, raw_symbols_list)
            if not broker_sym:
                print(f"  ⚠️ {sym:10s} -> No encontrado en el broker (omitido)")
                continue

            is_bl_br, bl_reason_br = is_symbol_blacklisted(broker_sym, blacklist)
            if is_bl_br:
                print(f"  🛑 {broker_sym:10s} -> OMITIDO por Blacklist: {bl_reason_br}")
                continue

            df4h = get_4h_dataframe(broker_sym, n_bars=350)
            if df4h is None or len(df4h) < 60:
                print(f"  ⚠️ {broker_sym:10s} -> Datos 4H insuficientes (omitido)")
                continue

            item = analyze_asset_opportunity(sym, broker_sym, cat, df4h)
            if item:
                results.append(item)
                print(f"  ✓ {sym:10s} ({broker_sym:10s}) -> Score: {item['score']:3d} | {item['state_label']:16s} | Dist: {item['dist_atr']:.2f} ATR | {item['trend_4h']}")

    # Ordenar ranking de mayor a menor puntuación
    results.sort(key=lambda x: x["score"], reverse=True)

    # Imprimir Tabla Resumen en Consola
    print("\n" + "=" * 88)
    print("🏆 CLASIFICACIÓN FINAL DE OPORTUNIDADES SEMANALES TRIDENT 415")
    print("=" * 88)
    print(f"{'RANK':4s}  {'SÍMBOLO':10s}  {'CATEGORÍA':14s}  {'TENDENCIA 4H':12s}  {'ESTADO':18s}  {'DIST ATR':9s}  {'SCORE':6s}")
    print("-" * 88)
    for idx, r in enumerate(results, start=1):
        print(f" {idx:2d}   {r['symbol']:10s}  {r['category']:14s}  {r['trend_4h']:12s}  {r['state_label']:18s}  {r['dist_atr']:6.2f} ATR  {r['score']:3d}/100")
    print("=" * 88)

    # Exportar los mejores a watchlist_trident.json
    top_candidates = results[:top_n_export]
    watchlist_data = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_analyzed": len(results),
        "top_symbols": [r["symbol"] for r in top_candidates],
        "top_broker_symbols": [r["broker_symbol"] for r in top_candidates],
        "items": [
            {
                "symbol": r["symbol"],
                "broker_symbol": r["broker_symbol"],
                "category": r["category"],
                "score": r["score"],
                "state_label": r["state_label"],
                "trend_4h": r["trend_4h"],
                "dist_atr": round(r["dist_atr"], 3),
                "target_type": r["target_type"],
                "target_zone": r["target_zone"],
                "cur_atr": round(r["cur_atr"], 5),
            }
            for r in top_candidates
        ]
    }

    try:
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump(watchlist_data, f, indent=2)
        print(f"\n💾 Watchlist guardado exitosamente en: {WATCHLIST_FILE} ({len(top_candidates)} activos)")
    except Exception as e:
        print(f"❌ Error al guardar {WATCHLIST_FILE}: {e}")

    # Enviar Alertas por Telegram
    if send_telegram and results:
        now_str = datetime.now(EL_SALVADOR_TZ).strftime("%d/%m/%Y %I:%M %p")
        lines = [
            f"🔱 <b>TRIDENT 415 — REPORTE SEMANAL DE OPORTUNIDADES</b>",
            f"📅 <i>{now_str} (GMT-6) | Analizados: {len(results)} activos</i>\n",
            f"<b>🏆 TOP ACTIVOS RECOMENDADOS:</b>"
        ]

        for i, r in enumerate(results[:7], start=1):
            star = "⭐" if r["score"] >= 80 else "▪️"
            lines.append(
                f"{star} <b>#{i} {r['symbol']}</b> ({r['category']})\n"
                f"   Score: <b>{r['score']}/100</b> | {r['state_label']}\n"
                f"   4H: {r['trend_4h']} | Distancia: <b>{r['dist_atr']:.2f} ATR</b>"
            )

        lines.append(f"\n💾 <i>Watchlist actualizada en {WATCHLIST_FILE} para auto-ejecución.</i>")
        telegram_summary = "\n".join(lines)
        send_telegram_msg(telegram_summary)

        # Enviar gráficos de los activos en zona caliente (Score >= 75 o Top 3)
        hot_assets = [r for r in results if r["score"] >= 75][:4]
        if not hot_assets:
            hot_assets = results[:3]

        print(f"\n📊 Generando y enviando gráficos 4H a Telegram para {len(hot_assets)} activos destacados...")
        for r in hot_assets:
            chart_bytes = generate_4h_zone_chart(r)
            if chart_bytes:
                caption = (
                    f"🔱 <b>Análisis 4H: {r['symbol']} ({r['category']})</b>\n"
                    f"Score: <b>{r['score']}/100</b> | {r['state_label']}\n"
                    f"Tendencia: <b>{r['trend_4h']}</b>\n"
                    f"Zona Objetivo: <b>{r['target_type']}</b> [{r['target_zone'][0]:.{r['digits']}f} - {r['target_zone'][1]:.{r['digits']}f}]\n"
                    f"Distancia a Zona: <b>{r['dist_atr']:.2f} ATR</b> ({r['dist_pts']:.{r['digits']}f} pts)"
                )
                send_telegram_photo(caption, chart_bytes)
                time.sleep(1)

    # Actualizar estado de escaneo
    try:
        with open(SCANNER_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({
                "last_run_utc": datetime.now(timezone.utc).isoformat(),
                "last_run_local": datetime.now(EL_SALVADOR_TZ).isoformat(),
                "total_analyzed": len(results),
                "top_symbol": results[0]["symbol"] if results else None
            }, f, indent=2)
    except Exception:
        pass

    return results


def is_scheduled_scan_time() -> bool:
    """
    Verifica si corresponde ejecutar el escaneo semanal:
    - Es Domingo entre las 12:00 PM y las 18:00 PM (GMT-6).
    - O han transcurrido más de 6 días desde la última ejecución.
    - O no existe el archivo de estado/watchlist.
    """
    if not os.path.exists(WATCHLIST_FILE) or not os.path.exists(SCANNER_STATE_FILE):
        return True

    try:
        with open(SCANNER_STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            last_run = datetime.fromisoformat(data["last_run_utc"])
            now_utc = datetime.now(timezone.utc)
            # Si pasaron más de 6 días, ejecutar
            if (now_utc - last_run).total_seconds() > (6 * 86400):
                return True
    except Exception:
        return True

    # Comprobar ventana de domingo por la tarde
    now_sv = datetime.now(EL_SALVADOR_TZ)
    # 6 = Domingo en weekday()
    if now_sv.weekday() == 6 and 12 <= now_sv.hour <= 18:
        # Verificar si ya se corrió hoy domingo
        if (now_utc - last_run).total_seconds() > 36000:  # > 10 horas
            return True

    return False


def run_daemon_loop(check_interval_seconds: int = 1800):
    """Bucle continuo para VPS: Duerme y verifica periódicamente si le toca escanear."""
    print("================================================================================")
    print("🔱 TRIDENT 415 — SCANNER SEMANAL EN MODO DAEMON PERSISTENTE (VPS)")
    print(f"Intervalo de verificación: cada {check_interval_seconds // 60} minutos")
    print(f"Horario objetivo: Domingos 12:00 - 18:00 GMT-6 (antes de apertura semanal)")
    print("================================================================================")

    # Si es el primer arranque y no existe watchlist reciente, ejecutar un escaneo inicial
    if is_scheduled_scan_time():
        print("⚡ Escaneo inicial requerido por ausencia de datos recientes...")
        run_weekly_scan()

    try:
        while True:
            now_sv = datetime.now(EL_SALVADOR_TZ)
            time_str = now_sv.strftime("%Y-%m-%d %I:%M %p")
            print(f"[{time_str}] Verificando si corresponde escaneo semanal...")

            if is_scheduled_scan_time():
                print(f"🔔 ¡Ventana de escaneo semanal activa! Iniciando auditoría...")
                run_weekly_scan()
                print("💤 Escaneo completado. Entrando en reposo hasta el próximo domingo...")
            else:
                print(f"⏳ Fuera de ventana semanal. Próximo chequeo en {check_interval_seconds // 60} min.")

            time.sleep(check_interval_seconds)
    except KeyboardInterrupt:
        print("\nDeteniendo daemon del escáner TRIDENT...")
    finally:
        if mt5:
            mt5.shutdown()


def main():
    parser = argparse.ArgumentParser(description="TRIDENT 415 — Escáner Semanal Multi-Activo")
    parser.add_argument("--daemon", action="store_true", help="Modo continuo para VPS (auditoría automática semanal)")
    parser.add_argument("--now", action="store_true", help="Forzar escaneo inmediato ahora mismo")
    parser.add_argument("--categories", nargs="+", default=None, help="Filtrar por categorías: FOREX, METALS_ENERGY, INDICES, STOCKS")
    parser.add_argument("--symbols", nargs="+", default=None, help="Filtrar por símbolos específicos (ej. SILVER o GOLD SILVER)")
    parser.add_argument("--top", type=int, default=6, help="Número de activos a exportar a watchlist_trident.json")
    parser.add_argument("--no-telegram", action="store_true", help="Desactivar notificaciones a Telegram")
    parser.add_argument("--interval", type=int, default=1800, help="Intervalo en segundos para chequeo de daemon (def: 1800s / 30m)")
    args = parser.parse_args()

    if args.daemon:
        run_daemon_loop(check_interval_seconds=args.interval)
    else:
        run_weekly_scan(
            categories=args.categories,
            symbols=args.symbols,
            send_telegram=(not args.no_telegram),
            top_n_export=args.top
        )
        if mt5:
            mt5.shutdown()


if __name__ == "__main__":
    main()
