import argparse
import os
from datetime import timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEFAULT_SYMBOLS = ["XAU/USD", "USD/CHF", "USD/JPY", "AUD/USD", "USD/CAD"]

PIVOT_LEN_4H = 5
ATR_MULT_ZONE = 0.5
MAX_ZONES = 6
WICK_RATIO = 2.5
CHOCH_WINDOW_5M = 12
LIMIT_ACTIVATION_WINDOW = 6
RR_RATIO = 2.0
SL_BUFFER_ATR = 0.8
LIMIT_RETRACE = 0.40
COOLDOWN_MINUTES = 120


def in_session_sv(dt_sv: pd.Timestamp) -> bool:
    if dt_sv.weekday() >= 5:
        return False
    return 6 <= dt_sv.hour < 16


def calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    hl = df["high"] - df["low"]
    hc = (df["high"] - df["close"].shift()).abs()
    lc = (df["low"] - df["close"].shift()).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def precompute_4h_structure(df4h: pd.DataFrame) -> list[tuple[pd.Timestamp, list[tuple[float, float]], list[tuple[float, float]], int]]:
    """Precalcula zonas 4H y estructura formal (HH/HL vs LH/LL) alineada con EMA 50."""
    atr = calc_atr(df4h, 14)
    ema50 = df4h["close"].ewm(span=50, adjust=False).mean()
    res_zones: list[tuple[float, float]] = []
    sup_zones: list[tuple[float, float]] = []
    swing_highs: list[float] = []
    swing_lows: list[float] = []
    snapshots = []

    n = PIVOT_LEN_4H
    for idx in range(len(df4h)):
        c4_close = df4h["close"].iloc[idx]
        res_zones = [(b, t) for (b, t) in res_zones if c4_close <= t]
        sup_zones = [(b, t) for (b, t) in sup_zones if c4_close >= b]

        piv_i = idx - n
        if piv_i >= n:
            cur_atr = atr.iloc[piv_i]
            if not np.isnan(cur_atr):
                half_w = cur_atr * ATR_MULT_ZONE * 0.5
                if df4h["high"].iloc[piv_i] == df4h["high"].iloc[piv_i - n : piv_i + n + 1].max():
                    sh = float(df4h["high"].iloc[piv_i])
                    swing_highs.append(sh)
                    res_zones.append((sh - half_w, sh + half_w))
                    res_zones = res_zones[-MAX_ZONES:]
                if df4h["low"].iloc[piv_i] == df4h["low"].iloc[piv_i - n : piv_i + n + 1].min():
                    sl_val = float(df4h["low"].iloc[piv_i])
                    swing_lows.append(sl_val)
                    sup_zones.append((sl_val - half_w, sl_val + half_w))
                    sup_zones = sup_zones[-MAX_ZONES:]

        trend = 0
        if len(swing_highs) >= 2 and len(swing_lows) >= 2:
            hh = swing_highs[-1] > swing_highs[-2]
            hl = swing_lows[-1] > swing_lows[-2]
            lh = swing_highs[-1] < swing_highs[-2]
            ll = swing_lows[-1] < swing_lows[-2]
            if hh and hl and c4_close > ema50.iloc[idx]:
                trend = 1
            elif lh and ll and c4_close < ema50.iloc[idx]:
                trend = -1

        snapshots.append((df4h["datetime"].iloc[idx], list(res_zones), list(sup_zones), trend))
    return snapshots


def price_in_zones(low: float, high: float, zones: list[tuple[float, float]]) -> bool:
    return any(high >= bot and low <= top for bot, top in zones)


def find_recent_5m_swing(df5m: pd.DataFrame, idx: int, find_high: bool, lookback: int = 30) -> float:
    """Busca el último swing high/low de 3 velas en 5M previo al rechazo."""
    start = max(2, idx - lookback)
    for k in range(idx - 1, start, -1):
        if find_high:
            if df5m["high"].iloc[k] >= df5m["high"].iloc[k - 1] and df5m["high"].iloc[k] >= df5m["high"].iloc[k + 1]:
                return float(df5m["high"].iloc[k])
        else:
            if df5m["low"].iloc[k] <= df5m["low"].iloc[k - 1] and df5m["low"].iloc[k] <= df5m["low"].iloc[k + 1]:
                return float(df5m["low"].iloc[k])
    return float(df5m["high"].iloc[idx - 1] if find_high else df5m["low"].iloc[idx - 1])


def load_csv(symbol: str, interval: str) -> pd.DataFrame:
    path = os.path.join("data", f"{symbol.replace('/', '_')}_{interval}.csv")
    if not os.path.exists(path):
        return pd.DataFrame()
    df = pd.read_csv(path)
    df["datetime"] = pd.to_datetime(df["datetime"])
    return df.sort_values("datetime").reset_index(drop=True)


def simulate_symbol(symbol: str) -> tuple[dict, list[dict]]:
    df4h = load_csv(symbol, "4h")
    df15m = load_csv(symbol, "15min")
    df5m = load_csv(symbol, "5min")
    if df4h.empty or df15m.empty or df5m.empty:
        return {}, []

    for df in (df4h, df15m, df5m):
        df["dt_sv"] = df["datetime"] - timedelta(hours=6)

    zones_4h = precompute_4h_structure(df4h)
    df5m["atr"] = calc_atr(df5m, 14)

    z_idx = 0
    m15_idx = 0
    rej_15m_count = 0
    limits_created = 0
    trades: list[dict] = []

    bear_rej_level = None
    bull_rej_level = None
    choch_short_level = None
    choch_long_level = None
    bars_bear = 999
    bars_bull = 999
    last_signal_time = {"SHORT": None, "LONG": None}

    i = 2
    while i < len(df5m) - 1:
        c5 = df5m.iloc[i]
        cur_time = c5["datetime"]

        while z_idx + 1 < len(zones_4h) and zones_4h[z_idx + 1][0] <= cur_time:
            z_idx += 1
        _, res_zones, sup_zones, trend_4h = zones_4h[z_idx]

        while m15_idx + 1 < len(df15m) and df15m["datetime"].iloc[m15_idx + 1] <= cur_time:
            m15_idx += 1
            c15 = df15m.iloc[m15_idx]
            if in_session_sv(c15["dt_sv"]):
                body15 = max(abs(c15["close"] - c15["open"]), 1e-6)
                uw = c15["high"] - max(c15["open"], c15["close"])
                lw = min(c15["open"], c15["close"]) - c15["low"]
                if trend_4h == -1 and price_in_zones(c15["low"], c15["high"], res_zones) and uw >= body15 * WICK_RATIO and c15["close"] < c15["open"]:
                    bear_rej_level = c15["high"]
                    choch_short_level = find_recent_5m_swing(df5m, i, find_high=False)
                    bars_bear = 0
                    rej_15m_count += 1
                if trend_4h == 1 and price_in_zones(c15["low"], c15["high"], sup_zones) and lw >= body15 * WICK_RATIO and c15["close"] > c15["open"]:
                    bull_rej_level = c15["low"]
                    choch_long_level = find_recent_5m_swing(df5m, i, find_high=True)
                    bars_bull = 0
                    rej_15m_count += 1

        if not in_session_sv(c5["dt_sv"]):
            i += 1
            continue

        atr5 = c5["atr"] if not np.isnan(c5["atr"]) else 0.0
        signal = None

        if bars_bear < CHOCH_WINDOW_5M and bear_rej_level is not None and choch_short_level is not None:
            bars_bear += 1
            if c5["close"] < c5["open"] and c5["close"] < choch_short_level:
                entry = c5["low"] + (c5["high"] - c5["low"]) * LIMIT_RETRACE
                sl = bear_rej_level + atr5 * SL_BUFFER_ATR
                risk = max(sl - entry, 1e-5)
                tp = entry - risk * RR_RATIO
                bars_bear = 999
                signal = ("SHORT", entry, sl, tp)

        elif bars_bull < CHOCH_WINDOW_5M and bull_rej_level is not None and choch_long_level is not None:
            bars_bull += 1
            if c5["close"] > c5["open"] and c5["close"] > choch_long_level:
                entry = c5["high"] - (c5["high"] - c5["low"]) * LIMIT_RETRACE
                sl = bull_rej_level - atr5 * SL_BUFFER_ATR
                risk = max(entry - sl, 1e-5)
                tp = entry + risk * RR_RATIO
                bars_bull = 999
                signal = ("LONG", entry, sl, tp)

        if signal:
            side, entry, sl, tp = signal
            prev_t = last_signal_time[side]
            if prev_t is not None and (c5["dt_sv"] - prev_t).total_seconds() < COOLDOWN_MINUTES * 60:
                i += 1
                continue
            last_signal_time[side] = c5["dt_sv"]
            limits_created += 1

            activated_at = None
            for k in range(i + 1, min(i + 1 + LIMIT_ACTIVATION_WINDOW, len(df5m))):
                bar = df5m.iloc[k]
                if side == "LONG":
                    if bar["low"] <= sl:
                        break
                    if bar["low"] <= entry <= bar["high"] or bar["low"] <= entry:
                        activated_at = k
                        break
                else:
                    if bar["high"] >= sl:
                        break
                    if bar["low"] <= entry <= bar["high"] or bar["high"] >= entry:
                        activated_at = k
                        break

            if activated_at is not None:
                outcome = None
                exit_time = None
                for k in range(activated_at + 1, len(df5m)):
                    bar = df5m.iloc[k]
                    if side == "LONG":
                        if bar["low"] <= sl:
                            outcome = -1.0
                            exit_time = bar["dt_sv"]
                            break
                        if bar["high"] >= tp:
                            outcome = RR_RATIO
                            exit_time = bar["dt_sv"]
                            break
                    else:
                        if bar["high"] >= sl:
                            outcome = -1.0
                            exit_time = bar["dt_sv"]
                            break
                        if bar["low"] <= tp:
                            outcome = RR_RATIO
                            exit_time = bar["dt_sv"]
                            break

                if outcome is not None:
                    trades.append({
                        "symbol": symbol,
                        "side": side,
                        "entry_time": df5m["dt_sv"].iloc[activated_at],
                        "exit_time": exit_time,
                        "entry": entry,
                        "sl": sl,
                        "tp": tp,
                        "r_result": outcome,
                    })
        i += 1

    info = {
        "symbol": symbol,
        "start_date": str(df5m["dt_sv"].iloc[0]),
        "end_date": str(df5m["dt_sv"].iloc[-1]),
        "bars_5m": len(df5m),
        "rej_15m": rej_15m_count,
        "limits_created": limits_created,
        "trades_activated": len(trades),
    }
    return info, trades


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest SMC (HH/HL 4H + CHoCH 5M)")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="Pares a simular")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial ($)")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo por operación (ej. 0.01 = 1%%)")
    args = parser.parse_args()

    os.makedirs("results_smc", exist_ok=True)
    all_trades: list[dict] = []
    infos: list[dict] = []

    for sym in args.symbols:
        print(f"Simulando SMC {sym}...")
        info, trades = simulate_symbol(sym)
        if not info:
            print(f"  [Aviso] Faltan datos CSV para {sym} en data/")
            continue
        infos.append(info)
        all_trades.extend(trades)

    if not all_trades:
        print("No se generaron operaciones.")
        return

    trades_df = pd.DataFrame(all_trades).sort_values("exit_time").reset_index(drop=True)

    capital = args.capital
    equity = [capital]
    dates = [trades_df["entry_time"].iloc[0]]
    peak = capital
    max_dd_pct = 0.0

    for _, t in trades_df.iterrows():
        pnl = capital * args.risk * t["r_result"]
        capital += pnl
        equity.append(capital)
        dates.append(t["exit_time"])
        peak = max(peak, capital)
        dd = (peak - capital) / peak * 100.0
        max_dd_pct = max(max_dd_pct, dd)

    fig, ax = plt.subplots(figsize=(10, 5), dpi=140)
    fig.patch.set_facecolor("#131722")
    ax.set_facecolor("#131722")
    ax.plot(dates, equity, color="#2962ff", linewidth=1.8)
    ax.axhline(args.capital, color="#787b86", linestyle="--", linewidth=1.0)
    ax.set_title(f"Curva de Capital SMC (Inicial: ${args.capital:,.0f} | Riesgo: {args.risk*100:.1f}%)", color="white", fontweight="bold")
    ax.tick_params(colors="#b2b5be", labelsize=8)
    ax.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
    for spine in ax.spines.values():
        spine.set_color("#363a45")
    plt.tight_layout()
    fig.savefig("results_smc/equity_curve_smc.png", facecolor=fig.get_facecolor())
    plt.close(fig)

    lines = [
        "=== REPORTE DE BACKTEST SMC (HH/HL 4H -> 15M -> CHoCH 5M) ===",
        f"Capital Inicial: ${args.capital:,.2f} | Riesgo/Op: {args.risk*100:.1f}% | LIMIT_RETRACE: {LIMIT_RETRACE*100:.0f}% | RR: 1:{RR_RATIO}",
        "",
        "--- RESULTADOS POR PAR ---",
    ]
    for info in infos:
        sym = info["symbol"]
        sub = trades_df[trades_df["symbol"] == sym]
        wins = (sub["r_result"] > 0).sum()
        wr = (wins / len(sub) * 100) if len(sub) else 0.0
        net_r = sub["r_result"].sum()
        lines.append(
            f"{sym} | Datos: {info['start_date']} a {info['end_date']} ({info['bars_5m']} velas 5M)\n"
            f"  Rechazos 15M: {info['rej_15m']} | Límites creadas: {info['limits_created']} | Activadas: {len(sub)} | Win Rate: {wr:.1f}% | Neto: {net_r:+.1f}R"
        )

    total_wins = (trades_df["r_result"] > 0).sum()
    total_losses = (trades_df["r_result"] < 0).sum()
    gross_win = trades_df.loc[trades_df["r_result"] > 0, "r_result"].sum()
    gross_loss = abs(trades_df.loc[trades_df["r_result"] < 0, "r_result"].sum())
    pf = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
    ret_pct = (capital - args.capital) / args.capital * 100.0

    lines.extend([
        "",
        "--- RESUMEN GLOBAL ---",
        f"Total Operaciones: {len(trades_df)} (Ganadas: {total_wins}, Perdidas: {total_losses})",
        f"Win Rate Global: {total_wins / len(trades_df) * 100:.1f}%",
        f"Profit Factor: {pf:.2f}",
        f"Capital Final: ${capital:,.2f} ({ret_pct:+.2f}%)",
        f"Max Drawdown: {max_dd_pct:.2f}%",
    ])

    report_text = "\n".join(lines)
    print("\n" + report_text)
    with open("results_smc/reporte_smc.txt", "w", encoding="utf-8") as f:
        f.write(report_text)
    trades_df.to_csv("results_smc/trades_smc.csv", index=False)
    print("\nArchivos guardados en results_smc/: reporte_smc.txt, trades_smc.csv, equity_curve_smc.png")


if __name__ == "__main__":
    main()
