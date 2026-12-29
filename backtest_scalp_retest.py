"""
BACKTEST SCALP-SURFER SMC - VERSIÓN B: RETESTEO POST-CHOCH (PULLBACK / LIMIT ENTRY)
Variante que no compra en el pico del CHoCH, sino que espera un retroceso (pullback al 50% Fibo / descuento)
antes de ejecutar la orden. Reduce drásticamente la distancia al SL y acerca el Take Profit.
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
from news_filter import is_first_friday


def run_retest_backtest(
    df_or_merged: pd.DataFrame,
    symbol: str,
    initial_capital: float = 1000.0,
    risk_pct: float = 0.01,
    rr: float = 1.5,
    lookback_swing: int = 30,
    max_choch_wait: int = 8,
    pullback_pct: float = 0.50,
    max_pullback_wait: int = 8,
    sl_atr_mult: float = 0.3,
    cooldown_bars: int = 20,
    use_session_filter: bool = True,
    use_1h_filter: bool = True,
    use_news_filter: bool = True,
    market: str = "forex"
):
    if "close_15m" in df_or_merged.columns and "close_1h" in df_or_merged.columns:
        merged = df_or_merged
    else:
        merged = prepare_scalp_data(df_or_merged)

    trades = []
    capital = initial_capital
    active_trade = None
    pending_limit_order = None
    last_trade_time = None

    LOOKBACK_SWING = lookback_swing
    MAX_CHOCH_WAIT = max_choch_wait
    pending_sweep = None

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

        # 2. Gestionar orden límite pendiente de Pullback / Retesteo
        if active_trade is None and pending_limit_order is not None:
            bars_since_order = i - pending_limit_order["placed_idx"]
            if bars_since_order > max_pullback_wait:
                pending_limit_order = None  # Caducó la espera del retesteo
            else:
                if pending_limit_order["type"] == "BUY":
                    # Si el precio perfora el SL antes de retestear, cancelar
                    if row["low"] <= pending_limit_order["sl"]:
                        pending_limit_order = None
                    # Si el precio despegó directo a TP sin retestear, cancelar
                    elif row["high"] >= pending_limit_order["tp"]:
                        pending_limit_order = None
                    # Si el precio retrocede y toca la orden límite
                    elif row["low"] <= pending_limit_order["entry"]:
                        entry_price = pending_limit_order["entry"]
                        sl = pending_limit_order["sl"]
                        tp = pending_limit_order["tp"]
                        risk_dist = pending_limit_order["risk_dist"]
                        risk_cash = capital * risk_pct

                        # Verificar si en la misma vela de entrada perfora el SL
                        if row["low"] <= sl:
                            pnl_r = -1.0
                            pnl_cash = -risk_cash
                            capital += pnl_cash
                            trades.append({
                                "type": "BUY",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash,
                                "exit_time": dt,
                                "exit_price": sl,
                                "result": "LOSS",
                                "pnl_r": pnl_r,
                                "capital": capital
                            })
                            last_trade_time = i
                            pending_limit_order = None
                            continue
                        elif row["high"] >= tp:
                            pnl_r = rr
                            pnl_cash = risk_cash * rr
                            capital += pnl_cash
                            trades.append({
                                "type": "BUY",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash,
                                "exit_time": dt,
                                "exit_price": tp,
                                "result": "WIN",
                                "pnl_r": pnl_r,
                                "capital": capital
                            })
                            last_trade_time = i
                            pending_limit_order = None
                            continue
                        else:
                            active_trade = {
                                "type": "BUY",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash
                            }
                            pending_limit_order = None
                            continue

                elif pending_limit_order["type"] == "SELL":
                    if row["high"] >= pending_limit_order["sl"]:
                        pending_limit_order = None
                    elif row["low"] <= pending_limit_order["tp"]:
                        pending_limit_order = None
                    elif row["high"] >= pending_limit_order["entry"]:
                        entry_price = pending_limit_order["entry"]
                        sl = pending_limit_order["sl"]
                        tp = pending_limit_order["tp"]
                        risk_dist = pending_limit_order["risk_dist"]
                        risk_cash = capital * risk_pct

                        if row["high"] >= sl:
                            pnl_r = -1.0
                            pnl_cash = -risk_cash
                            capital += pnl_cash
                            trades.append({
                                "type": "SELL",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash,
                                "exit_time": dt,
                                "exit_price": sl,
                                "result": "LOSS",
                                "pnl_r": pnl_r,
                                "capital": capital
                            })
                            last_trade_time = i
                            pending_limit_order = None
                            continue
                        elif row["low"] <= tp:
                            pnl_r = rr
                            pnl_cash = risk_cash * rr
                            capital += pnl_cash
                            trades.append({
                                "type": "SELL",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash,
                                "exit_time": dt,
                                "exit_price": tp,
                                "result": "WIN",
                                "pnl_r": pnl_r,
                                "capital": capital
                            })
                            last_trade_time = i
                            pending_limit_order = None
                            continue
                        else:
                            active_trade = {
                                "type": "SELL",
                                "symbol": symbol,
                                "entry_time": dt,
                                "entry": entry_price,
                                "sl": sl,
                                "tp": tp,
                                "risk_dist": risk_dist,
                                "risk_cash": risk_cash
                            }
                            pending_limit_order = None
                            continue

        # 3. Si no hay trade activo ni orden pendiente, buscar Sweep + CHoCH
        if active_trade is None and pending_limit_order is None:
            if last_trade_time and (i - last_trade_time < cooldown_bars):
                continue

            if use_session_filter and not in_scalp_session(dt, market=market):
                pending_sweep = None
                continue

            # Filtro Histórico de Noticias de Alto Impacto (NFP + CPI + FOMC)
            if use_news_filter:
                # dt en los datos históricos viene en hora local o UTC
                t_trade = dt.time()
                # 1. NFP primer viernes del mes: 07:00 a 08:30 (o equivalente de apertura NY)
                if is_first_friday(dt) and (dtime(7, 0) <= t_trade <= dtime(8, 30) or dtime(13, 0) <= t_trade <= dtime(14, 30)):
                    pending_sweep = None
                    continue
                # 2. Ventana de datos USA de las 07:20 a 07:50 (o 13:20 a 13:50 UTC)
                if (dtime(7, 20) <= t_trade <= dtime(7, 50)) or (dtime(13, 20) <= t_trade <= dtime(13, 50)):
                    pending_sweep = None
                    continue

            c15 = row["close_15m"]
            ema50_15 = row["ema50_15m"]
            ema200_15 = row["ema200_15m"]

            is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
            is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

            if use_1h_filter:
                c1h = row["close_1h"]
                ema20_1h = row["ema20_1h"]
                ema50_1h = row["ema50_1h"]
                if is_bull_macro and (c1h < ema20_1h and c1h < ema50_1h):
                    is_bull_macro = False
                if is_bear_macro and (c1h > ema20_1h and c1h > ema50_1h):
                    is_bear_macro = False

            if not is_bull_macro and not is_bear_macro:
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

            # PASO 1: Identificar Barrida (Sweep)
            if is_bull_macro and (l < recent_low):
                micro_high = prev_window["high"].iloc[-5:].max()
                pending_sweep = {
                    "type": "BULL",
                    "sweep_idx": i,
                    "sweep_low": l,
                    "target_high": micro_high
                }
            elif is_bear_macro and (h > recent_high):
                micro_low = prev_window["low"].iloc[-5:].min()
                pending_sweep = {
                    "type": "BEAR",
                    "sweep_idx": i,
                    "sweep_high": h,
                    "target_low": micro_low
                }

            # PASO 2: Confirmar CHoCH y COLOCAR ORDEN LÍMITE DE PULLBACK
            if pending_sweep:
                bars_since = i - pending_sweep["sweep_idx"]
                if bars_since > MAX_CHOCH_WAIT:
                    pending_sweep = None
                elif bars_since >= 1:
                    if pending_sweep["type"] == "BULL":
                        pending_sweep["sweep_low"] = min(pending_sweep["sweep_low"], l)
                        if c > pending_sweep["target_high"]:
                            impulse_low = pending_sweep["sweep_low"]
                            impulse_high = c
                            # Precio límite con descuento (pullback_pct, e.g. 0.50 = 50% de retroceso)
                            entry_target = impulse_low + (pullback_pct * (impulse_high - impulse_low))
                            sl = impulse_low - (sl_atr_mult * atr)
                            risk_dist = entry_target - sl

                            if risk_dist > (0.25 * atr):
                                tp = entry_target + (risk_dist * rr)
                                pending_limit_order = {
                                    "type": "BUY",
                                    "placed_idx": i,
                                    "entry": entry_target,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_dist": risk_dist
                                }
                            pending_sweep = None

                    elif pending_sweep["type"] == "BEAR":
                        pending_sweep["sweep_high"] = max(pending_sweep["sweep_high"], h)
                        if c < pending_sweep["target_low"]:
                            impulse_high = pending_sweep["sweep_high"]
                            impulse_low = c
                            entry_target = impulse_high - (pullback_pct * (impulse_high - impulse_low))
                            sl = impulse_high + (sl_atr_mult * atr)
                            risk_dist = sl - entry_target

                            if risk_dist > (0.25 * atr):
                                tp = entry_target - (risk_dist * rr)
                                pending_limit_order = {
                                    "type": "SELL",
                                    "placed_idx": i,
                                    "entry": entry_target,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_dist": risk_dist
                                }
                            pending_sweep = None

    df_trades = pd.DataFrame(trades)
    return df_trades, capital


def print_report(df_trades: pd.DataFrame, initial_capital: float, final_capital: float, symbol: str, risk_pct: float, rr: float):
    if df_trades.empty:
        print(f"\n[{symbol}] No se generaron operaciones con la variante de Retesteo Post-CHoCH.")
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
    ax.plot(dates, equity, color="#26c6da", linewidth=1.6, label="Capital Retesteo Post-CHoCH (USD)")
    ax.axhline(initial_capital, color="#787b86", linestyle="--", linewidth=1.0, label="Capital Inicial")
    ax.set_title(
        f"SCALP-SURFER SMC (OPCIÓN B: RETESTEO POST-CHOCH) ({symbol})\n"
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
    chart_path = f"results/equity_curve_scalp_retest_{sym_clean}.png"
    fig.savefig(chart_path, facecolor=fig.get_facecolor())
    plt.close(fig)

    trades_path = f"results/trades_scalp_retest_{sym_clean}.csv"
    df_trades.to_csv(trades_path, index=False)

    # Sharpe y Sortino Ratio
    rets = df_trades["pnl_r"].values
    if total > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total))
        sharpe = round(float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round(float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    report_lines = [
        "=" * 50,
        f"   REPORTE SCALP-SURFER - OP B: RETESTEO POST-CHOCH ({symbol})",
        "=" * 50,
        f"Total Operaciones : {total}",
        f"Ganadas           : {wins} | Perdidas: {losses}",
        f"Win Rate          : {win_rate:.1f}%",
        f"Profit Factor     : {profit_factor:.2f}",
        f"Resultado Neto (R): {net_r:+.1f}R",
        f"Max Drawdown      : {max_dd_pct:.2f}%",
        f"Sharpe Ratio (An.): {sharpe:.2f}",
        f"Sortino Ratio(An.): {sortino:.2f}",
        f"Capital Inicial   : ${initial_capital:,.2f}",
        f"Capital Final     : ${final_capital:,.2f} ({ret_pct:+.2f}%)",
        "=" * 50,
        f"Archivos guardados en results/: {os.path.basename(chart_path)}, {os.path.basename(trades_path)}",
        "=" * 50,
    ]
    report_text = "\n".join(report_lines)
    print("\n" + report_text + "\n")

    report_file_path = f"results/reporte_scalp_retest_{sym_clean}.txt"
    with open(report_file_path, "w", encoding="utf-8") as f:
        f.write(report_text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backtest Scalp-Surfer SMC - Opción B: Retesteo Post-CHoCH (Pullback)")
    parser.add_argument("--csv", type=str, help="Ruta al archivo CSV de 1M (datetime, open, high, low, close)")
    parser.add_argument("--symbol", type=str, default="XAU/USD")
    parser.add_argument("--capital", type=float, default=1000.0)
    parser.add_argument("--risk", type=float, default=0.01)
    parser.add_argument("--rr", type=float, default=1.5)
    parser.add_argument("--lookback-swing", type=int, default=30, help="Ventana de barrida (minutos/velas)")
    parser.add_argument("--max-choch-wait", type=int, default=8, help="Máximo de velas para confirmar CHoCH")
    parser.add_argument("--pullback-pct", type=float, default=0.50, help="Porcentaje de retroceso del impulso (ej. 0.50 para 50 por ciento)")
    parser.add_argument("--max-pullback-wait", type=int, default=8, help="Máximo de velas para esperar que toque la orden límite")
    parser.add_argument("--sl-atr-mult", type=float, default=0.3, help="Multiplicador ATR de holgura para SL")
    parser.add_argument("--cooldown-bars", type=int, default=20, help="Velas de enfriamiento tras cerrar trade")
    parser.add_argument("--market", type=str, default="forex", choices=["forex", "metals", "us_indices", "eu_indices"], help="Mercado: forex/metals (Londres+NY), us_indices (Wall St), eu_indices (Europa)")
    parser.add_argument("--no-session-filter", action="store_true")
    parser.add_argument("--no-1h-filter", action="store_true")
    args = parser.parse_args()

    if args.csv and os.path.exists(args.csv):
        df_1m = pd.read_csv(args.csv)
        df_1m["datetime"] = pd.to_datetime(df_1m["datetime"])
        df_trades, final_cap = run_retest_backtest(
            df_1m,
            symbol=args.symbol,
            initial_capital=args.capital,
            risk_pct=args.risk,
            rr=args.rr,
            lookback_swing=args.lookback_swing,
            max_choch_wait=args.max_choch_wait,
            pullback_pct=args.pullback_pct,
            max_pullback_wait=args.max_pullback_wait,
            sl_atr_mult=args.sl_atr_mult,
            cooldown_bars=args.cooldown_bars,
            use_session_filter=not args.no_session_filter,
            use_1h_filter=not args.no_1h_filter,
            market=args.market
        )
        print_report(df_trades, args.capital, final_cap, args.symbol, args.risk, args.rr)
    else:
        print("Script preparado. Ejecuta con --csv <ruta_al_archivo_1m.csv>")
