import argparse
import os
from datetime import datetime, time as dtime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np

# Sesiones de alta liquidez Londres y Nueva York (GMT-6)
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
    """Calcula EMAs para 15M (Macro Trend) y ATR para 1M."""
    df_15m = df_15m.copy()
    df_15m["ema50_15m"] = df_15m["close"].ewm(span=50, adjust=False).mean()
    df_15m["ema200_15m"] = df_15m["close"].ewm(span=200, adjust=False).mean()

    df_1m = df_1m.copy()
    high_low = df_1m["high"] - df_1m["low"]
    high_close = (df_1m["high"] - df_1m["close"].shift(1)).abs()
    low_close = (df_1m["low"] - df_1m["close"].shift(1)).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df_1m["atr_1m"] = tr.rolling(14).mean()

    return df_1m, df_15m


def resample_15m_from_1m(df_1m: pd.DataFrame) -> pd.DataFrame:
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
    cooldown_bars = 15

    # Parámetros SMC
    LOOKBACK_SWING = 15  # Ventana de 15 velas para identificar liquidez previa
    MAX_CHOCH_WAIT = 6   # Esperar hasta 6 velas tras el sweep para confirmar CHoCH

    pending_sweep = None  # Almacena estado de barrida reciente: {"type": "BULL", "sweep_idx": i, "sweep_price": low, "micro_high": high}

    for i in range(50, len(merged)):
        row = merged.iloc[i]
        dt = row["datetime"]

        # 1. Gestionar trade activo
        if active_trade:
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

        # 2. Si no hay trade activo, buscar Sweep + CHoCH
        if active_trade is None:
            if last_trade_time and (i - last_trade_time < cooldown_bars):
                continue

            if use_session_filter and not in_scalp_session(dt):
                pending_sweep = None
                continue

            # Tendencia Macro 15M
            c15 = row["close_15m"]
            ema50_15 = row["ema50_15m"]
            ema200_15 = row["ema200_15m"]

            is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
            is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

            c = row["close"]
            h = row["high"]
            l = row["low"]
            atr = row["atr_1m"]

            if np.isnan(atr) or atr <= 0:
                continue

            # Detectar Liquidity Sweep reciente
            # Swing low / high de las últimas N velas excluyendo la actual
            prev_window = merged.iloc[i - LOOKBACK_SWING: i]
            recent_low = prev_window["low"].min()
            recent_high = prev_window["high"].max()

            # PASO 1: Identificar BARRIDA (Sweep)
            if is_bull_macro and (l < recent_low):
                # Barrió el mínimo pero la vela actual o anterior rechazó
                micro_high = prev_window["high"].iloc[-3:].max()
                pending_sweep = {
                    "type": "BULL",
                    "sweep_idx": i,
                    "sweep_low": l,
                    "target_high": micro_high
                }

            elif is_bear_macro and (h > recent_high):
                # Barrió el máximo pero rechazó
                micro_low = prev_window["low"].iloc[-3:].min()
                pending_sweep = {
                    "type": "BEAR",
                    "sweep_idx": i,
                    "sweep_high": h,
                    "target_low": micro_low
                }

            # PASO 2: Confirmar CHoCH (Quiebre de Estructura)
            if pending_sweep:
                bars_since = i - pending_sweep["sweep_idx"]
                if bars_since > MAX_CHOCH_WAIT:
                    pending_sweep = None  # Caducó la oportunidad
                elif bars_since >= 1:
                    # Actualizar mínimo/máximo extremo si la barrida continuó
                    if pending_sweep["type"] == "BULL":
                        pending_sweep["sweep_low"] = min(pending_sweep["sweep_low"], l)
                        # ¿Rompió con fuerza el micro-máximo (CHoCH)?
                        if c > pending_sweep["target_high"]:
                            entry = c
                            sl = pending_sweep["sweep_low"] - (0.3 * atr)
                            risk_dist = entry - sl
                            if risk_dist > (0.4 * atr):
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
                                pending_sweep = None
                                continue

                    elif pending_sweep["type"] == "BEAR":
                        pending_sweep["sweep_high"] = max(pending_sweep["sweep_high"], h)
                        # ¿Rompió con fuerza el micro-mínimo (CHoCH)?
                        if c < pending_sweep["target_low"]:
                            entry = c
                            sl = pending_sweep["sweep_high"] + (0.3 * atr)
                            risk_dist = sl - entry
                            if risk_dist > (0.4 * atr):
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
                                pending_sweep = None
                                continue

    df_trades = pd.DataFrame(trades)
    return df_trades, capital


def print_report(df_trades: pd.DataFrame, initial_capital: float, final_capital: float, symbol: str, risk_pct: float, rr: float):
    if df_trades.empty:
        print("No se generaron operaciones en el periodo analizado.")
        return

    os.makedirs("results", exist_ok=True)

    total = len(df_trades)
    wins = len(df_trades[df_trades["result"] == "WIN"])
    losses = len(df_trades[df_trades["result"] == "LOSS"])
    win_rate = (wins / total) * 100 if total > 0 else 0

    net_r = df_trades["pnl_r"].sum()
    gross_win = df_trades[df_trades["pnl_r"] > 0]["pnl_r"].sum()
    gross_loss = abs(df_trades[df_trades["pnl_r"] < 0]["pnl_r"].sum())
    profit_factor = (gross_win / gross_loss) if gross_loss > 0 else 999.0

    ret_pct = ((final_capital - initial_capital) / initial_capital) * 100

    # Calcular Max Drawdown y serie de equidad
    equity = [initial_capital]
    dates = [df_trades["entry_time"].iloc[0]]
    peak = initial_capital
    max_dd_pct = 0.0

    for _, t in df_trades.iterrows():
        cap = t["capital"]
        equity.append(cap)
        dates.append(t["exit_time"])
        peak = max(peak, cap)
        dd = (peak - cap) / peak * 100.0
        max_dd_pct = max(max_dd_pct, dd)

    # Gráfico de curva de capital
    fig, ax = plt.subplots(figsize=(10, 5), dpi=140)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")
    ax.plot(dates, equity, color="#2962ff", linewidth=1.6, label="Capital (USD)")
    ax.axhline(initial_capital, color="#787b86", linestyle="--", linewidth=1.0, label="Capital Inicial")
    ax.set_title(
        f"SCALP-SURFER SMC ({symbol}) - Curva de Capital\n"
        f"WR: {win_rate:.1f}% | PF: {profit_factor:.2f} | Max DD: {max_dd_pct:.2f}% | Retorno: {ret_pct:+.1f}%",
        color="white",
        fontweight="bold",
        fontsize=11
    )
    ax.tick_params(colors="#b2b5be", labelsize=8)
    ax.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
    for spine in ax.spines.values():
        spine.set_color("#363a45")
    ax.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white")
    plt.tight_layout()

    sym_clean = symbol.replace("/", "_")
    chart_path = f"results/equity_curve_scalp_{sym_clean}.png"
    fig.savefig(chart_path, facecolor=fig.get_facecolor())
    plt.close(fig)

    # Guardar trades a CSV
    trades_path = f"results/trades_scalp_{sym_clean}.csv"
    df_trades.to_csv(trades_path, index=False)

    report_lines = [
        "=" * 50,
        f"      REPORTE SCALP-SURFER SMC ({symbol})",
        "=" * 50,
        f"Total Operaciones : {total}",
        f"Ganadas           : {wins} | Perdidas: {losses}",
        f"Win Rate          : {win_rate:.1f}%",
        f"Profit Factor     : {profit_factor:.2f}",
        f"Resultado Neto (R): {net_r:+.1f}R",
        f"Max Drawdown      : {max_dd_pct:.2f}%",
        f"Capital Inicial   : ${initial_capital:,.2f}",
        f"Capital Final     : ${final_capital:,.2f} ({ret_pct:+.2f}%)",
        "=" * 50,
        f"Archivos guardados en results/: {os.path.basename(chart_path)}, {os.path.basename(trades_path)}",
        "=" * 50,
    ]
    report_text = "\n".join(report_lines)
    print("\n" + report_text + "\n")

    report_file_path = f"results/reporte_scalp_{sym_clean}.txt"
    with open(report_file_path, "w", encoding="utf-8") as f:
        f.write(report_text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtest Scalp-Surfer SMC (15M -> 1M)")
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
        print_report(df_trades, args.capital, final_cap, args.symbol, args.risk, args.rr)
    else:
        print("Script preparado. Ejecuta con --csv <ruta_al_archivo_1m.csv>")
