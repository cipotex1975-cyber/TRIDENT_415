import argparse
import io
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import yfinance as yf
from dotenv import load_dotenv

load_dotenv()

TWELVEDATA_API_KEY = os.getenv("TWELVEDATA_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "").strip()

SYMBOLS = ["XAU/USD", "USD/CAD", "USD/JPY"]
YF_SYMBOLS = {
    "USD/CHF": "USDCHF=X",
    "AUD/USD": "AUDUSD=X",
}

ACCOUNT_BALANCE = float(os.getenv("ACCOUNT_BALANCE", "1000.0"))
RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))

# Parámetros de estrategia
PIVOT_LEN_4H = 5
ATR_MULT_ZONE = 0.5
MAX_ZONES = 6
WICK_RATIO = 2.5
VALID_WINDOW_5M = 6
RR_RATIO = 2.0
SL_BUFFER_ATR = 0.8
LIMIT_RETRACE = 0.40  # Retroceso para Buy/Sell Limit (ej. 0.40 = 40%)
COOLDOWN_MINUTES = 120

# Zona horaria El Salvador (GMT-6, sin horario de verano)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

_req_timestamps: list[float] = []


def format_trade_alert(action: str, symbol: str, entry: float, sl: float, tp: float) -> str:
    """Calcula pips/distancia, lotaje sugerido para el riesgo configurado y genera el texto."""
    risk_usd = ACCOUNT_BALANCE * RISK_PCT
    sl_dist = abs(entry - sl)
    tp_dist = abs(tp - entry)

    if "XAU" in symbol or "XAG" in symbol:
        contract_size = 100.0
        pip_label_sl = f"${sl_dist:.2f}"
        pip_label_tp = f"${tp_dist:.2f}"
        pip_value_lot = sl_dist * contract_size
        lot = risk_usd / pip_value_lot if pip_value_lot > 0 else 0.01
        lot = max(round(lot, 2), 0.01)
        actual_risk = lot * sl_dist * contract_size
        actual_reward = lot * tp_dist * contract_size
        price_fmt = f"{entry:.2f}"
        sl_fmt = f"{sl:.2f}"
        tp_fmt = f"{tp:.2f}"
    elif "JPY" in symbol:
        pips_sl = sl_dist / 0.01
        pips_tp = tp_dist / 0.01
        pip_label_sl = f"{pips_sl:.1f} pips"
        pip_label_tp = f"{pips_tp:.1f} pips"
        pip_val_usd = (1000.0 / entry) if entry > 0 else 6.67
        lot = risk_usd / (pips_sl * pip_val_usd) if pips_sl > 0 else 0.01
        lot = max(round(lot, 2), 0.01)
        actual_risk = pips_sl * pip_val_usd * lot
        actual_reward = pips_tp * pip_val_usd * lot
        price_fmt = f"{entry:.3f}"
        sl_fmt = f"{sl:.3f}"
        tp_fmt = f"{tp:.3f}"
    else:
        pips_sl = sl_dist / 0.0001
        pips_tp = tp_dist / 0.0001
        pip_label_sl = f"{pips_sl:.1f} pips"
        pip_label_tp = f"{pips_tp:.1f} pips"
        pip_val_usd = 10.0 if symbol.endswith("/USD") else ((10.0 / entry) if entry > 0 else 10.0)
        lot = risk_usd / (pips_sl * pip_val_usd) if pips_sl > 0 else 0.01
        lot = max(round(lot, 2), 0.01)
        actual_risk = pips_sl * pip_val_usd * lot
        actual_reward = pips_tp * pip_val_usd * lot
        price_fmt = f"{entry:.5f}"
        sl_fmt = f"{sl:.5f}"
        tp_fmt = f"{tp:.5f}"

    icon = "🟢" if "BUY" in action else "🔴"
    return (
        f"🔱 TRIDENT 415 | {icon} {action} 5M | {symbol}\n\n"
        f"🎯 Entrada ({int(LIMIT_RETRACE * 100)}%): {price_fmt}\n"
        f"🛑 Stop Loss: {sl_fmt} ({pip_label_sl})\n"
        f"🏆 Take Profit: {tp_fmt} (+{pip_label_tp} | RR 1:{RR_RATIO:.1f})\n\n"
        f"💼 Lote sugerido ({RISK_PCT * 100:.0f}% en ${ACCOUNT_BALANCE:,.0f}): {lot:.2f} lotes\n"
        f"💵 Riesgo: -${actual_risk:.2f} | Beneficio: +${actual_reward:.2f}"
    )


def _rate_limit_guard() -> None:
    """Evita superar el límite gratuito de TwelveData (8 peticiones/minuto)."""
    now = time.time()
    _req_timestamps[:] = [t for t in _req_timestamps if now - t < 62]
    if len(_req_timestamps) >= 7:
        wait = 62 - (now - _req_timestamps[0])
        if wait > 0:
            print(f"[Rate Limit] Esperando {wait:.0f}s para no exceder 8 req/min...")
            time.sleep(wait)
        now = time.time()
        _req_timestamps[:] = [t for t in _req_timestamps if now - t < 62]
    _req_timestamps.append(time.time())


def in_session(now_sv: datetime) -> bool:
    if now_sv.weekday() >= 5:  # Sábado (5) y Domingo (6): mercado cerrado
        return False
    return 6 <= now_sv.hour < 16


def generate_chart(
    df: pd.DataFrame,
    symbol: str,
    title: str,
    res_zones: list[tuple[float, float]],
    sup_zones: list[tuple[float, float]],
    entry: Optional[float] = None,
    sl: Optional[float] = None,
    tp: Optional[float] = None,
) -> bytes:
    """Genera un gráfico de velas legible en PNG (en memoria) para enviar por Telegram."""
    sub = df.tail(35).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(10, 5.5), dpi=140)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")

    # Velas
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

    # Zonas 4H visibles
    for bot, top in res_zones:
        if top >= y_lo and bot <= y_hi:
            ax.axhspan(bot, top, color="#ef5350", alpha=0.18, zorder=1)
    for bot, top in sup_zones:
        if top >= y_lo and bot <= y_hi:
            ax.axhspan(bot, top, color="#26a69a", alpha=0.18, zorder=1)

    # Niveles de Entrada, SL y TP
    if entry is not None:
        ax.axhline(entry, color="#2962ff", linestyle="--", linewidth=1.3, label=f"Entrada: {entry:.5f}")
    if sl is not None:
        ax.axhline(sl, color="#ef5350", linestyle="--", linewidth=1.3, label=f"SL: {sl:.5f}")
    if tp is not None:
        ax.axhline(tp, color="#26a69a", linestyle="--", linewidth=1.3, label=f"TP: {tp:.5f}")

    if entry is not None or sl is not None or tp is not None:
        ax.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white", fontsize=9)

    ax.set_title(f"{symbol} — {title}", color="white", fontsize=12, fontweight="bold", pad=10)
    ax.tick_params(colors="#b2b5be", labelsize=8)
    ax.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
    step = max(1, len(sub) // 6)
    xticks = list(range(0, len(sub), step))
    ax.set_xticks(xticks)
    ax.set_xticklabels([sub["datetime"].iloc[i].strftime("%m-%d %H:%M") for i in xticks], rotation=15)
    for spine in ax.spines.values():
        spine.set_color("#363a45")

    buf = io.BytesIO()
    plt.tight_layout()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def send_alert(message: str, chart_bytes: Optional[bytes] = None) -> None:
    print(f"\n[ALERTA] {message}\n")
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            if chart_bytes:
                url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
                requests.post(
                    url,
                    data={"chat_id": TELEGRAM_CHAT_ID, "caption": message},
                    files={"photo": ("chart.png", chart_bytes, "image/png")},
                    timeout=15,
                )
            else:
                url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
                requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": message}, timeout=10)
        except Exception as exc:
            print(f"[ERROR Telegram] {exc}")

    if DISCORD_WEBHOOK_URL:
        try:
            requests.post(DISCORD_WEBHOOK_URL, json={"content": message}, timeout=10)
        except Exception as exc:
            print(f"[ERROR Discord] {exc}")


def fetch_ohlc(symbol: str, interval: str, outputsize: int = 120) -> Optional[pd.DataFrame]:
    _rate_limit_guard()
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": interval,
        "outputsize": outputsize,
        "apikey": TWELVEDATA_API_KEY,
        "order": "ASC",
    }
    resp = requests.get(url, params=params, timeout=15)
    data = resp.json()
    if "values" not in data:
        print(f"[ERROR TwelveData {symbol} {interval}] {data.get('message', data)}")
        return None

    df = pd.DataFrame(data["values"])
    for col in ["open", "high", "low", "close"]:
        df[col] = df[col].astype(float)
    df["datetime"] = pd.to_datetime(df["datetime"])
    return df.reset_index(drop=True)


def fetch_ohlc_yfinance(yf_ticker: str, interval: str) -> Optional[pd.DataFrame]:
    """Obtiene velas desde yfinance (0 créditos de TwelveData)."""
    try:
        if interval == "4h":
            raw = yf.download(yf_ticker, period="60d", interval="1h", progress=False, auto_adjust=False)
        elif interval == "15min":
            raw = yf.download(yf_ticker, period="5d", interval="15m", progress=False, auto_adjust=False)
        else:
            raw = yf.download(yf_ticker, period="5d", interval="5m", progress=False, auto_adjust=False)

        if raw is None or raw.empty:
            print(f"[ERROR yfinance {yf_ticker} {interval}] Sin datos")
            return None

        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = raw.columns.get_level_values(0)

        df = raw[["Open", "High", "Low", "Close"]].rename(
            columns={"Open": "open", "High": "high", "Low": "low", "Close": "close"}
        ).copy()

        if interval == "4h":
            df = df.resample("4h").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()

        df = df.reset_index()
        dt_col = df.columns[0]
        df["datetime"] = pd.to_datetime(df[dt_col]).dt.tz_localize(None)
        return df[["datetime", "open", "high", "low", "close"]].reset_index(drop=True)
    except Exception as exc:
        print(f"[ERROR yfinance {yf_ticker} {interval}] {exc}")
        return None


def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high_low = df["high"] - df["low"]
    high_close = (df["high"] - df["close"].shift()).abs()
    low_close = (df["low"] - df["close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def detect_4h_zones(df4h: pd.DataFrame) -> tuple[list[tuple[float, float]], list[tuple[float, float]], int]:
    atr = calc_atr(df4h, 14)
    ema50 = df4h["close"].ewm(span=50, adjust=False).mean()
    res_zones: list[tuple[float, float]] = []
    sup_zones: list[tuple[float, float]] = []

    n = PIVOT_LEN_4H
    for i in range(n, len(df4h)):
        c4_close = df4h["close"].iloc[i]
        res_zones = [(b, t) for (b, t) in res_zones if c4_close <= t]
        sup_zones = [(b, t) for (b, t) in sup_zones if c4_close >= b]

        piv_i = i - n
        if piv_i >= n:
            cur_atr = atr.iloc[piv_i]
            if not np.isnan(cur_atr):
                half_w = cur_atr * ATR_MULT_ZONE * 0.5
                if df4h["high"].iloc[piv_i] == df4h["high"].iloc[piv_i - n : piv_i + n + 1].max():
                    res_zones.append((df4h["high"].iloc[piv_i] - half_w, df4h["high"].iloc[piv_i] + half_w))
                if df4h["low"].iloc[piv_i] == df4h["low"].iloc[piv_i - n : piv_i + n + 1].min():
                    sup_zones.append((df4h["low"].iloc[piv_i] - half_w, df4h["low"].iloc[piv_i] + half_w))

    trend_4h = 1 if df4h["close"].iloc[-1] > ema50.iloc[-1] else -1
    return res_zones[-MAX_ZONES:], sup_zones[-MAX_ZONES:], trend_4h


def price_in_zones(low: float, high: float, zones: list[tuple[float, float]]) -> bool:
    return any(high >= bot and low <= top for bot, top in zones)


def analyze_symbol(symbol: str, state: dict, yf_ticker: Optional[str] = None) -> None:
    def _get(interval: str, outputsize: int = 120) -> Optional[pd.DataFrame]:
        return fetch_ohlc_yfinance(yf_ticker, interval) if yf_ticker else fetch_ohlc(symbol, interval, outputsize)

    sym_state = state.setdefault(
        symbol,
        {
            "last_15m_time": None,
            "last_5m_time": None,
            "bear_rej_level": None,
            "bull_rej_level": None,
            "bars_bear": 999,
            "bars_bull": 999,
            "last_4h_fetch": 0.0,
            "last_15m_fetch": 0.0,
            "df15m": None,
            "res_zones": [],
            "sup_zones": [],
            "trend_4h": 0,
            "last_signal_time": {"SHORT": 0.0, "LONG": 0.0},
        },
    )

    # Refrescar zonas 4H solo cada 60 minutos
    if time.time() - sym_state["last_4h_fetch"] >= 3600 or not sym_state["res_zones"]:
        df4h = _get("4h", 120)
        if df4h is not None:
            sym_state["res_zones"], sym_state["sup_zones"], sym_state["trend_4h"] = detect_4h_zones(df4h)
            sym_state["last_4h_fetch"] = time.time()

    # Refrescar velas 15M cada 15 minutos (900s) para ahorrar créditos
    if time.time() - sym_state["last_15m_fetch"] >= 900 or sym_state["df15m"] is None:
        df15m_new = _get("15min", 40)
        if df15m_new is not None:
            sym_state["df15m"] = df15m_new
            sym_state["last_15m_fetch"] = time.time()

    df15m = sym_state["df15m"]
    df5m = _get("5min", 40)
    if df15m is None or df5m is None:
        return

    res_zones, sup_zones = sym_state["res_zones"], sym_state["sup_zones"]

    # Evaluar última vela cerrada de 15M (penúltima fila si la última está en formación)
    c15 = df15m.iloc[-2]
    body15 = max(abs(c15["close"] - c15["open"]), 1e-6)
    upper_wick = c15["high"] - max(c15["open"], c15["close"])
    lower_wick = min(c15["open"], c15["close"]) - c15["low"]

    bear_rej = (
        sym_state["trend_4h"] == -1
        and price_in_zones(c15["low"], c15["high"], res_zones)
        and upper_wick >= body15 * WICK_RATIO
        and c15["close"] < c15["open"]
    )
    bull_rej = (
        sym_state["trend_4h"] == 1
        and price_in_zones(c15["low"], c15["high"], sup_zones)
        and lower_wick >= body15 * WICK_RATIO
        and c15["close"] > c15["open"]
    )

    if sym_state["last_15m_time"] != c15["datetime"]:
        sym_state["last_15m_time"] = c15["datetime"]
        if bear_rej:
            sym_state["bear_rej_level"] = c15["high"]
            sym_state["bars_bear"] = 0
            chart = generate_chart(df15m, symbol, "Rechazo Bajista 15M", res_zones, sup_zones)
            send_alert(f"🟠 RECHAZO BAJISTA 15M | {symbol} | Precio: {c15['close']}", chart)
        if bull_rej:
            sym_state["bull_rej_level"] = c15["low"]
            sym_state["bars_bull"] = 0
            chart = generate_chart(df15m, symbol, "Rechazo Alcista 15M", res_zones, sup_zones)
            send_alert(f"🔵 RECHAZO ALCISTA 15M | {symbol} | Precio: {c15['close']}", chart)

    # Evaluar confirmación en 5M (última vela cerrada según timestamp de TwelveData)
    atr5 = calc_atr(df5m, 14).iloc[-2]
    c5 = df5m.iloc[-2]
    prev5 = df5m.iloc[-3]

    if sym_state["last_5m_time"] != c5["datetime"]:
        sym_state["last_5m_time"] = c5["datetime"]

        if sym_state["bars_bear"] < VALID_WINDOW_5M and sym_state["bear_rej_level"] is not None:
            sym_state["bars_bear"] += 1
            if c5["close"] < c5["open"] and c5["close"] < prev5["low"]:
                if time.time() - sym_state["last_signal_time"]["SHORT"] >= COOLDOWN_MINUTES * 60:
                    sym_state["last_signal_time"]["SHORT"] = time.time()
                    limit_entry = c5["low"] + (c5["high"] - c5["low"]) * LIMIT_RETRACE
                    sl = sym_state["bear_rej_level"] + (atr5 * SL_BUFFER_ATR if not np.isnan(atr5) else 0)
                    risk = max(sl - limit_entry, 1e-5)
                    tp = limit_entry - risk * RR_RATIO
                    sym_state["bars_bear"] = 999
                    chart = generate_chart(df5m, symbol, "Sell Limit 5M", res_zones, sup_zones, entry=limit_entry, sl=sl, tp=tp)
                    msg = format_trade_alert("SELL LIMIT", symbol, limit_entry, sl, tp)
                    send_alert(msg, chart)

        if sym_state["bars_bull"] < VALID_WINDOW_5M and sym_state["bull_rej_level"] is not None:
            sym_state["bars_bull"] += 1
            if c5["close"] > c5["open"] and c5["close"] > prev5["high"]:
                if time.time() - sym_state["last_signal_time"]["LONG"] >= COOLDOWN_MINUTES * 60:
                    sym_state["last_signal_time"]["LONG"] = time.time()
                    limit_entry = c5["high"] - (c5["high"] - c5["low"]) * LIMIT_RETRACE
                    sl = sym_state["bull_rej_level"] - (atr5 * SL_BUFFER_ATR if not np.isnan(atr5) else 0)
                    risk = max(limit_entry - sl, 1e-5)
                    tp = limit_entry + risk * RR_RATIO
                    sym_state["bars_bull"] = 999
                    chart = generate_chart(df5m, symbol, "Buy Limit 5M", res_zones, sup_zones, entry=limit_entry, sl=sl, tp=tp)
                    msg = format_trade_alert("BUY LIMIT", symbol, limit_entry, sl, tp)
                    send_alert(msg, chart)


def _start_health_server() -> None:
    """Mini servidor HTTP para que Render (Web Service gratuito) mantenga el servicio activo."""
    port = int(os.getenv("PORT", "10000"))

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[HTTP] Health server escuchando en puerto {port}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor MTF (4H -> 15M -> 5M) con TwelveData")
    parser.add_argument("--once", action="store_true", help="Ejecutar una sola vez y salir")
    parser.add_argument("--force", action="store_true", help="Ignorar filtro de horario (8am-5pm GMT-6)")
    args = parser.parse_args()

    if not TWELVEDATA_API_KEY:
        print("Error: Configura TWELVEDATA_API_KEY en tu archivo .env")
        return

    if not args.once:
        _start_health_server()

    # Enviar notificación de inicio / reinicio
    all_names = SYMBOLS + list(YF_SYMBOLS.keys())
    startup_msg = (
        "🚀 <b>TRIDENT 415 — Monitor Iniciado con Éxito</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        f"📡 <b>Estado:</b> En línea y activo\n"
        f"📊 <b>Pares monitoreados ({len(all_names)}):</b> {', '.join(all_names)}\n"
        f"⏰ <b>Horario operativo:</b> 06:00 - 16:00 (GMT-6)\n"
        f"💰 <b>Balance Base:</b> ${ACCOUNT_BALANCE:,.2f} USD (Riesgo: {RISK_PCT*100:.1f}%)\n"
        f"🎯 <b>Estrategia:</b> 4H Zonas -> 15M Rechazo -> 5M Gatillo (RR 1:2.0)\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "<i>Te notificaré de inmediato al detectar una entrada válida.</i>"
    )
    send_alert(startup_msg)

    state: dict = {}
    while True:
        now_sv = datetime.now(EL_SALVADOR_TZ)
        if args.force or in_session(now_sv):
            all_names = SYMBOLS + list(YF_SYMBOLS.keys())
            print(f"[{now_sv.strftime('%Y-%m-%d %H:%M:%S')} GMT-6] Analizando {', '.join(all_names)}...")
            for sym in SYMBOLS:
                analyze_symbol(sym, state)
            for sym, yf_ticker in YF_SYMBOLS.items():
                analyze_symbol(sym, state, yf_ticker=yf_ticker)
        else:
            print(f"[{now_sv.strftime('%Y-%m-%d %H:%M:%S')} GMT-6] Fuera de horario (06:00-16:00). Esperando...")

        if args.once:
            break
        time.sleep(300)


if __name__ == "__main__":
    main()
