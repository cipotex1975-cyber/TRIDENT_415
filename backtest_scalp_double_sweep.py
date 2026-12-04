"""
BACKTEST SCALP-SURFER SMC - VERSIÓN A: DOBLE BARRIDA / RETESTEO PRE-CHOCH
Variante que exige una segunda barrida o retesteo de liquidez antes de validar el CHoCH.
Diseñado para filtrar falsas rupturas de continuación y confirmar agotamiento de oferta/demanda.
"""

import argparse
import os
from datetime import datetime, time as dtime
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np

from backtest_scalp import (
    in_scalp_session,
    resample_tf_from_1m,
    find_pivots,
    calculate_indicators,
    prepare_scalp_data
)


def run_double_sweep_backtest(
    df_or_merged: pd.DataFrame,
    symbol: str,
    initial_capital: float = 1000.0,
    risk_pct: float = 0.01,
    rr: float = 1.5,
    lookback_swing: int = 30,
    min_retest_wait: int = 2,
    max_retest_wait: int = 15,
    retest_tol_atr: float = 0.25,
    max_choch_wait: int = 8,
    sl_atr_mult: float = 0.3,
    cooldown_bars: int = 20,
    use_session_filter: bool = True,
    use_1h_filter: bool = True
):
    if "close_15m" in df_or_merged.columns and "close_1h" in df_or_merged.columns:
        merged = df_or_merged
    else:
        merged = prepare_scalp_data(df_or_merged)

    trades = []
    capital = initial_capital
    active_trade = None
    last_trade_time = None

    LOOKBACK_SWING = lookback_swing
    pending_setup = None

    for i in range(100, len(merged)):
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

        # 2. Si no hay trade activo, buscar Doble Barrida + CHoCH
        if active_trade is None:
            if last_trade_time and (i - last_trade_time < cooldown_bars):
                continue

            if use_session_filter and not in_scalp_session(dt):
                pending_setup = None
                continue

            # Tendencia Macro 15M
            c15 = row["close_15m"]
            ema50_15 = row["ema50_15m"]
            ema200_15 = row["ema200_15m"]

            is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
            is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

            # Filtro Avanzado de 1H (Protección)
            if use_1h_filter:
                c1h = row["close_1h"]
                ema20_1h = row["ema20_1h"]
                ema50_1h = row["ema50_1h"]
                if is_bull_macro and (c1h < ema20_1h and c1h < ema50_1h):
                    is_bull_macro = False
                if is_bear_macro and (c1h > ema20_1h and c1h > ema50_1h):
                    is_bear_macro = False

            if not is_bull_macro and not is_bear_macro:
                pending_setup = None
                continue

            c = row["close"]
            h = row["high"]
            l = row["low"]
            atr = row["atr_1m"]

            if np.isnan(atr) or atr <= 0:
                continue

            prev_window = merged.iloc[i - LOOKBACK_SWING: i]
            recent_low = prev_window["low"].min()
            recent_high = prev_window["high"].max()

            # --- ETAPA 1: DETECTAR PRIMERA BARRIDA ---
            if pending_setup is None:
                if is_bull_macro and (l < recent_low):
                    pending_setup = {
                        "type": "BULL",
                        "stage": "WAIT_RETEST",
                        "sweep1_idx": i,
                        "sweep1_low": l,
                        "peak_between": h
                    }
                elif is_bear_macro and (h > recent_high):
                    pending_setup = {
                        "type": "BEAR",
                        "stage": "WAIT_RETEST",
                        "sweep1_idx": i,
                        "sweep1_high": h,
                        "trough_between": l
                    }

            # --- ETAPA 2: ESPERAR RETESTEO / SEGUNDA BARRIDA ---
            elif pending_setup["stage"] == "WAIT_RETEST":
                bars_since_s1 = i - pending_setup["sweep1_idx"]
                if bars_since_s1 > max_retest_wait:
                    pending_setup = None  # Caducó la espera del retesteo
                elif bars_since_s1 >= min_retest_wait:
                    if pending_setup["type"] == "BULL":
                        pending_setup["peak_between"] = max(pending_setup["peak_between"], h)
                        # Retesteo: precio vuelve a la zona del mínimo previo (o barre de nuevo)
                        retest_threshold = pending_setup["sweep1_low"] + (retest_tol_atr * atr)
                        if l <= retest_threshold:
                            # Confirmada la segunda barrida / retesteo
                            micro_high = prev_window["high"].iloc[-5:].max()
                            target_choch = max(pending_setup["peak_between"], micro_high)
                            pending_setup["stage"] = "WAIT_CHOCH"
                            pending_setup["sweep2_idx"] = i
                            pending_setup["sweep2_low"] = l
                            pending_setup["lowest_low"] = min(pending_setup["sweep1_low"], l)
                            pending_setup["target_high"] = target_choch

                    elif pending_setup["type"] == "BEAR":
                        pending_setup["trough_between"] = min(pending_setup["trough_between"], l)
                        # Retesteo: precio vuelve a la zona del máximo previo
                        retest_threshold = pending_setup["sweep1_high"] - (retest_tol_atr * atr)
                        if h >= retest_threshold:
                            micro_low = prev_window["low"].iloc[-5:].min()
                            target_choch = min(pending_setup["trough_between"], micro_low)
                            pending_setup["stage"] = "WAIT_CHOCH"
                            pending_setup["sweep2_idx"] = i
                            pending_setup["sweep2_high"] = h
                            pending_setup["highest_high"] = max(pending_setup["sweep1_high"], h)
                            pending_setup["target_low"] = target_choch

            # --- ETAPA 3: ESPERAR CONFIRMACIÓN DE CHoCH TRAS LA DOBLE BARRIDA ---
            elif pending_setup["stage"] == "WAIT_CHOCH":
                bars_since_s2 = i - pending_setup["sweep2_idx"]
                if bars_since_s2 > max_choch_wait:
                    pending_setup = None  # Caducó la confirmación de quiebre
                elif bars_since_s2 >= 1:
                    if pending_setup["type"] == "BULL":
                        pending_setup["lowest_low"] = min(pending_setup["lowest_low"], l)
                        if c > pending_setup["target_high"]:
                            entry = c
                            sl = pending_setup["lowest_low"] - (sl_atr_mult * atr)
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
                                pending_setup = None
                                continue

                    elif pending_setup["type"] == "BEAR":
                        pending_setup["highest_high"] = max(pending_setup["highest_high"], h)
                        if c < pending_setup["target_low"]:
                            entry = c
                            sl = pending_setup["highest_high"] + (sl_atr_mult * atr)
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
                                pending_setup = None
                                continue

    df_trades = pd.DataFrame(trades)
    return df_trades, capital


def print_report(df_trades: pd.DataFrame, initial_capital: float, final_capital: float, symbol: str, risk_pct: float, rr: float):
    if df_trades.empty:
        print(f"\n[{symbol}] No se generaron operaciones con la variante de Doble Barrida.")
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

    fig, ax = plt.subplots(figsize=(10, 5), dpi=140)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")
    ax.plot(dates, equity, color="#00e676", linewidth=1.6, label="Capital Doble Barrida (USD)")
    ax.axhline(initial_capital, color="#787b86", linestyle="--", linewidth=1.0, label="Capital Inicial")
    ax.set_title(
        f"SCALP-SURFER SMC (OPCIÓN A: DOBLE BARRIDA) ({symbol})\n"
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
    chart_path = f"results/equity_curve_scalp_double_sweep_{sym_clean}.png"
    fig.savefig(chart_path, facecolor=fig.get_facecolor())
    plt.close(fig)

    trades_path = f"results/trades_scalp_double_sweep_{sym_clean}.csv"
    df_trades.to_csv(trades_path, index=False)

    report_lines = [
        "=" * 50,
        f"   REPORTE SCALP-SURFER - OP A: DOBLE BARRIDA ({symbol})",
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

    report_file_path = f"results/reporte_scalp_double_sweep_{sym_clean}.txt"
    with open(report_file_path, "w", encoding="utf-8") as f:
        f.write(report_text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtest Scalp-Surfer SMC - Opción A: Doble Barrida Pre-CHoCH")
    parser.add_argument("--csv", type=str, help="Ruta al archivo CSV de 1M (datetime, open, high, low, close)")
    parser.add_argument("--symbol", type=str, default="XAU/USD")
    parser.add_argument("--capital", type=float, default=1000.0)
    parser.add_argument("--risk", type=float, default=0.01)
    parser.add_argument("--rr", type=float, default=1.5)
    parser.add_argument("--lookback-swing", type=int, default=30, help="Ventana de barrida (minutos/velas)")
    parser.add_argument("--min-retest-wait", type=int, default=2, help="Mínimo de velas entre Barrida 1 y Barrida 2")
    parser.add_argument("--max-retest-wait", type=int, default=15, help="Máximo de velas para que ocurra el retesteo")
    parser.add_argument("--retest-tol-atr", type=float, default=0.25, help="Tolerancia ATR respecto al extremo previo")
    parser.add_argument("--max-choch-wait", type=int, default=8, help="Máximo de velas para confirmar CHoCH tras Sweep 2")
    parser.add_argument("--sl-atr-mult", type=float, default=0.3, help="Multiplicador ATR de holgura para SL")
    parser.add_argument("--cooldown-bars", type=int, default=20, help="Velas de enfriamiento tras cerrar trade")
    parser.add_argument("--no-session-filter", action="store_true")
    parser.add_argument("--no-1h-filter", action="store_true")
    args = parser.parse_args()

    if args.csv and os.path.exists(args.csv):
        df_1m = pd.read_csv(args.csv)
        df_1m["datetime"] = pd.to_datetime(df_1m["datetime"])
        df_trades, final_cap = run_double_sweep_backtest(
            df_1m,
            symbol=args.symbol,
            initial_capital=args.capital,
            risk_pct=args.risk,
            rr=args.rr,
            lookback_swing=args.lookback_swing,
            min_retest_wait=args.min_retest_wait,
            max_retest_wait=args.max_retest_wait,
            retest_tol_atr=args.retest_tol_atr,
            max_choch_wait=args.max_choch_wait,
            sl_atr_mult=args.sl_atr_mult,
            cooldown_bars=args.cooldown_bars,
            use_session_filter=not args.no_session_filter,
            use_1h_filter=not args.no_1h_filter
        )
        print_report(df_trades, args.capital, final_cap, args.symbol, args.risk, args.rr)
    else:
        print("Script preparado. Ejecuta con --csv <ruta_al_archivo_1m.csv>")
