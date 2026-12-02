import argparse
import os
from datetime import datetime, time as dtime, timezone
import pandas as pd
import numpy as np

# Constantes de sesión Londres y Nueva York (GMT-6)
# Londres: 01:30 - 04:30 | Nueva York: 06:30 - 11:30
SESSIONS_GMT6 = [
    (dtime(1, 30), dtime(4, 30)),
    (dtime(6, 30), dtime(11, 30)),
]


def in_scalp_session(dt: datetime) -> bool:
    t = dt.time()
    for s_start, s_end in SESSIONS_GMT6:
        if s_start <= t <= s_end:
            return True
    return False


def calculate_indicators(df_1m: pd.DataFrame, df_15m: pd.DataFrame):
    """Calcula EMAs para 15M (Macro Trend) y EMAs + RSI + ATR para 1M (Gatillo)."""
    # 15M Indicators
    df_15m = df_15m.copy()
    df_15m["ema50_15m"] = df_15m["close"].ewm(span=50, adjust=False).mean()
    df_15m["ema200_15m"] = df_15m["close"].ewm(span=200, adjust=False).mean()

    # 1M Indicators
    df_1m = df_1m.copy()
    df_1m["ema21_1m"] = df_1m["close"].ewm(span=21, adjust=False).mean()
    df_1m["ema50_1m"] = df_1m["close"].ewm(span=50, adjust=False).mean()

    # ATR(14) en 1M
    high_low = df_1m["high"] - df_1m["low"]
    high_close = (df_1m["high"] - df_1m["close"].shift(1)).abs()
    low_close = (df_1m["low"] - df_1m["close"].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df_1m["atr_1m"] = tr.rolling(14).mean()

    # RSI(14) en 1M
    delta = df_1m["close"].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-9)
    df_1m["rsi_1m"] = 100 - (100 / (1 + rs))

    return df_1m, df_15m


def resample_15m_from_1m(df_1m: pd.DataFrame) -> pd.DataFrame:
    """Genera velas de 15M a partir de datos de 1M si no existen."""
    df = df_1m.set_index("datetime")
    df_15m = df.resample("15min").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last"
    }).dropna().reset_index()
    return df_15m


def run_scalp_backtest(df_1m: pd.DataFrame, symbol: str, initial_capital=1000.0, risk_pct=0.01, rr=1.5, use_session_filter=True):
    df_15m = resample_15m_from_1m(df_1m)
    df_1m, df_15m = calculate_indicators(df_1m, df_15m)

    # Fusionar el sesgo de 15M en el dataframe de 1M (as-of merge backward)
    df_15m_trend = df_15m[["datetime", "close", "ema50_15m", "ema200_15m"]].rename(columns={"close": "close_15m"})
    merged = pd.merge_asof(
        df_1m.sort_values("datetime"),
        df_15m_trend.sort_values("datetime"),
        on="datetime",
        direction="backward"
    )

    trades = []
    capital = initial_capital
    active_trade = None
    last_trade_time = None
    cooldown_bars = 20  # 20 minutos de cooldown tras cerrar un trade

    for i in range(50, len(merged)):
        row = merged.iloc[i]
        dt = row["datetime"]

        # 1. Gestionar trade activo si existe
        if active_trade:
            # Comprobar si vela actual toca TP o SL
            if active_trade["type"] == "BUY":
                if row["high"] >= active_trade["tp"]:
                    pnl_r = rr
                    pnl_cash = active_trade["risk_cash"] * rr
                    capital += pnl_cash
                    active_trade.update({"exit_time": dt, "exit_price": active_trade["tp"], "result": "WIN", "pnl_r": pnl_r, "capital": capital})
                    trades.append(active_trade)
                    active_trade = None
                    last_trade_time = i
                    continue
                elif row["low"] <= active_trade["sl"]:
                    pnl_r = -1.0
                    pnl_cash = -active_trade["risk_cash"]
                    capital += pnl_cash
                    active_trade.update({"exit_time": dt, "exit_price": active_trade["sl"], "result": "LOSS", "pnl_r": pnl_r, "capital": capital})
                    trades.append(active_trade)
                    active_trade = None
                    last_trade_time = i
                    continue
            elif active_trade["type"] == "SELL":
                if row["low"] <= active_trade["tp"]:
                    pnl_r = rr
                    pnl_cash = active_trade["risk_cash"] * rr
                    capital += pnl_cash
                    active_trade.update({"exit_time": dt, "exit_price": active_trade["tp"], "result": "WIN", "pnl_r": pnl_r, "capital": capital})
                    trades.append(active_trade)
                    active_trade = None
                    last_trade_time = i
                    continue
                elif row["high"] >= active_trade["sl"]:
                    pnl_r = -1.0
                    pnl_cash = -active_trade["risk_cash"]
                    capital += pnl_cash
                    active_trade.update({"exit_time": dt, "exit_price": active_trade["sl"], "result": "LOSS", "pnl_r": pnl_r, "capital": capital})
                    trades.append(active_trade)
                    active_trade = None
                    last_trade_time = i
                    continue

        # 2. Si no hay trade activo, buscar señal de entrada
        if active_trade is None:
            if last_trade_time and (i - last_trade_time < cooldown_bars):
                continue

            if use_session_filter and not in_scalp_session(dt):
                continue

            # Tendencia Macro 15M (El Semáforo Inquebrantable)
            c15 = row["close_15m"]
            ema50_15 = row["ema50_15m"]
            ema200_15 = row["ema200_15m"]

            is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
            is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

            # Datos 1M
            c = row["close"]
            o = row["open"]
            h = row["high"]
            l = row["low"]
            ema21_1m = row["ema21_1m"]
            ema50_1m = row["ema50_1m"]
            rsi = row["rsi_1m"]
            atr = row["atr_1m"]

            if np.isnan(atr) or atr <= 0:
                continue

            body = abs(c - o)
            lower_wick = min(o, c) - l
            upper_wick = h - max(o, c)

            prev_row = merged.iloc[i - 1]

            # SEÑAL COMPRA
            if is_bull_macro and (ema21_1m > ema50_1m):
                # Retroceso en zona de valor (cerca o entre EMA 21 y EMA 50)
                in_value_zone = (l <= ema21_1m) and (c >= ema50_1m * 0.999)
                rsi_ok = 38 <= rsi <= 55
                rejection = (lower_wick >= 1.5 * body) and (c > o)
                engulfing = (c > o) and (c > prev_row["high"]) and (prev_row["close"] < prev_row["open"])

                if in_value_zone and rsi_ok and (rejection or engulfing):
                    entry = c
                    recent_lows = merged["low"].iloc[i-5:i+1].min()
                    sl = recent_lows - (0.5 * atr)
                    risk_dist = entry - sl
                    if risk_dist > (0.5 * atr):  # Evitar SL microscópico por spread
                        tp = entry + (risk_dist * rr)
                        risk_cash = capital * risk_pct
                        active_trade = {
                            "type": "BUY",
                            "symbol": symbol,
                            "entry_time": dt,
                            "entry": entry,
                            "sl": sl,
                            "tp": tp,
                            "risk_dist": risk_dist,
                            "risk_cash": risk_cash,
                        }
                        continue

            # SEÑAL VENTA
            elif is_bear_macro and (ema21_1m < ema50_1m):
                in_value_zone = (h >= ema21_1m) and (c <= ema50_1m * 1.001)
                rsi_ok = 45 <= rsi <= 62
                rejection = (upper_wick >= 1.5 * body) and (c < o)
                engulfing = (c < o) and (c < prev_row["low"]) and (prev_row["close"] > prev_row["open"])

                if in_value_zone and rsi_ok and (rejection or engulfing):
                    entry = c
                    recent_highs = merged["high"].iloc[i-5:i+1].max()
                    sl = recent_highs + (0.5 * atr)
                    risk_dist = sl - entry
                    if risk_dist > (0.5 * atr):
                        tp = entry - (risk_dist * rr)
                        risk_cash = capital * risk_pct
                        active_trade = {
                            "type": "SELL",
                            "symbol": symbol,
                            "entry_time": dt,
                            "entry": entry,
                            "sl": sl,
                            "tp": tp,
                            "risk_dist": risk_dist,
                            "risk_cash": risk_cash,
                        }
                        continue

    df_trades = pd.DataFrame(trades)
    return df_trades, capital


def print_report(df_trades: pd.DataFrame, initial_capital: float, final_capital: float):
    if df_trades.empty:
        print("No se generaron operaciones en el periodo analizado.")
        return

    total = len(df_trades)
    wins = len(df_trades[df_trades["result"] == "WIN"])
    losses = len(df_trades[df_trades["result"] == "LOSS"])
    win_rate = (wins / total) * 100 if total > 0 else 0

    net_r = df_trades["pnl_r"].sum()
    gross_win = df_trades[df_trades["pnl_r"] > 0]["pnl_r"].sum()
    gross_loss = abs(df_trades[df_trades["pnl_r"] < 0]["pnl_r"].sum())
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else 999.0

    ret_pct = ((final_capital - initial_capital) / initial_capital) * 100

    print("\n" + "="*50)
    print("      REPORTE BACKTEST SCALP-SURFER (15M -> 1M)")
    print("="*50)
    print(f"Total Operaciones : {total}")
    print(f"Ganadas           : {wins} | Perdidas: {losses}")
    print(f"Win Rate          : {win_rate:.1f}%")
    print(f"Profit Factor     : {profit_factor:.2f}")
    print(f"Resultado Neto (R): {net_r:+.1f}R")
    print(f"Capital Inicial   : ${initial_capital:,.2f}")
    print(f"Capital Final     : ${final_capital:,.2f} ({ret_pct:+.2f}%)")
    print("="*50 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtest Scalp-Surfer 15M -> 1M")
    parser.add_argument("--csv", type=str, help="Ruta al archivo CSV de 1M (datetime, open, high, low, close)")
    parser.add_argument("--symbol", type=str, default="XAU/USD")
    parser.add_argument("--capital", type=float, default=1000.0)
    parser.add_argument("--risk", type=float, default=0.01)
    parser.add_argument("--rr", type=float, default=1.5)
    parser.add_argument("--no-session-filter", action="store_true")
    args = parser.parse_args()

    if args.csv and os.path.exists(args.csv):
        df_1m = pd.read_csv(args.csv)
        df_1m["datetime"] = pd.to_datetime(df_1m["datetime"])
        df_trades, final_cap = run_scalp_backtest(
            df_1m,
            symbol=args.symbol,
            initial_capital=args.capital,
            risk_pct=args.risk,
            rr=args.rr,
            use_session_filter=not args.no_session_filter
        )
        print_report(df_trades, args.capital, final_cap)
    else:
        print("Script preparado. Ejecuta con --csv <ruta_al_archivo_1m.csv>")
