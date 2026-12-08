"""
backtest_scalp_fast.py — Motor de Simulación Cuantitativa Ultra-Rápido y Puro (Sin dependencias externas)
Ejecuta la estrategia Scalp-Surfer Retesteo Post-CHoCH en M1 con filtros de sesión, 15M y 1H.
"""

import csv
import datetime
from datetime import time as dtime, timedelta
import math
import os
import sys
from typing import List, Tuple, Dict, Any

# Sesiones Forex (GMT-6)
SESSIONS_FOREX_GMT6 = [
    (dtime(1, 30), dtime(4, 30)),   # Londres
    (dtime(6, 30), dtime(11, 30)),  # Nueva York
]

def in_forex_session(dt: datetime.datetime) -> bool:
    t = dt.time()
    for s_start, s_end in SESSIONS_FOREX_GMT6:
        if s_start <= t <= s_end:
            return True
    return False

def is_first_friday(dt: datetime.datetime) -> bool:
    return dt.weekday() == 4 and 1 <= dt.day <= 7

def load_candles_csv(csv_path: str):
    """Carga velas M1 ordenadas cronológicamente."""
    candles = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if not row or len(row) < 5:
                continue
            try:
                dt = datetime.datetime.fromisoformat(row[0])
                o = float(row[1])
                h = float(row[2])
                l = float(row[3])
                c = float(row[4])
                candles.append((dt, o, h, l, c))
            except Exception:
                continue
    candles.sort(key=lambda x: x[0])
    return candles

def run_scalp_retest_simulation(
    candles,
    symbol="AUDUSD",
    initial_capital=1000.0,
    risk_pct=0.01,
    rr=1.5,
    lookback_swing=30,
    max_choch_wait=8,
    pullback_pct=0.50,
    max_pullback_wait=8,
    sl_atr_mult=0.3,
    cooldown_bars=15,
    use_session_filter=True,
    use_1h_filter=True,
    use_news_filter=True,
    commission_per_lot=0.00002
):
    n = len(candles)
    if n < 500:
        return {"total_trades": 0, "profit_factor": 0.0, "return_pct": 0.0, "max_dd_pct": 0.0, "win_rate": 0.0}

    # 1. Precomputar ATR M1 (Wilder 14)
    tr_list = [0.0] * n
    for i in range(1, n):
        h = candles[i][2]
        l = candles[i][3]
        prev_c = candles[i-1][4]
        tr_list[i] = max(h - l, abs(h - prev_c), abs(l - prev_c))

    atr_1m = [0.0] * n
    period = 14
    if n > period:
        atr_1m[period] = sum(tr_list[1:period+1]) / period
        for i in range(period + 1, n):
            atr_1m[i] = (atr_1m[i-1] * 13 + tr_list[i]) / 14

    # 2. Resamplear a 15M y calcular EMA50 y EMA200
    # Agrupamos por bloques de 15 min
    m15_dict = {}
    for dt, o, h, l, c in candles:
        bucket = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
        if bucket not in m15_dict:
            m15_dict[bucket] = [o, h, l, c]
        else:
            m15_dict[bucket][1] = max(m15_dict[bucket][1], h)
            m15_dict[bucket][2] = min(m15_dict[bucket][2], l)
            m15_dict[bucket][3] = c

    sorted_15m = sorted(m15_dict.items(), key=lambda x: x[0])
    c15_list = [v[3] for _, v in sorted_15m]
    k50_15 = 2.0 / 51.0
    k200_15 = 2.0 / 201.0
    ema50_15_vals = [c15_list[0]] * len(c15_list)
    ema200_15_vals = [c15_list[0]] * len(c15_list)

    for i in range(1, len(c15_list)):
        ema50_15_vals[i] = (c15_list[i] * k50_15) + (ema50_15_vals[i-1] * (1.0 - k50_15))
        ema200_15_vals[i] = (c15_list[i] * k200_15) + (ema200_15_vals[i-1] * (1.0 - k200_15))

    m15_map = {}
    for idx, (bucket, v) in enumerate(sorted_15m):
        m15_map[bucket] = (v[3], ema50_15_vals[idx], ema200_15_vals[idx])

    # 3. Resamplear a 1H y calcular EMA20 y EMA50
    h1_dict = {}
    for dt, o, h, l, c in candles:
        bucket = dt.replace(minute=0, second=0, microsecond=0)
        if bucket not in h1_dict:
            h1_dict[bucket] = [o, h, l, c]
        else:
            h1_dict[bucket][1] = max(h1_dict[bucket][1], h)
            h1_dict[bucket][2] = min(h1_dict[bucket][2], l)
            h1_dict[bucket][3] = c

    sorted_1h = sorted(h1_dict.items(), key=lambda x: x[0])
    c1h_list = [v[3] for _, v in sorted_1h]
    k20_1h = 2.0 / 21.0
    k50_1h = 2.0 / 51.0
    ema20_1h_vals = [c1h_list[0]] * len(c1h_list)
    ema50_1h_vals = [c1h_list[0]] * len(c1h_list)

    for i in range(1, len(c1h_list)):
        ema20_1h_vals[i] = (c1h_list[i] * k20_1h) + (ema20_1h_vals[i-1] * (1.0 - k20_1h))
        ema50_1h_vals[i] = (c1h_list[i] * k50_1h) + (ema50_1h_vals[i-1] * (1.0 - k50_1h))

    h1_map = {}
    for idx, (bucket, v) in enumerate(sorted_1h):
        h1_map[bucket] = (v[3], ema20_1h_vals[idx], ema50_1h_vals[idx])

    # 4. Simulación Barra a Barra M1
    capital = initial_capital
    peak = capital
    max_dd = 0.0
    trades = []
    active_trade = None
    pending_limit_order = None
    last_trade_bar = -9999
    pending_sweep = None

    for i in range(100, n):
        dt, o, h, l, c = candles[i]

        # Gestionar Trade Activo
        if active_trade is not None:
            if active_trade["type"] == "BUY":
                if h >= active_trade["tp"]:
                    pnl_cash = active_trade["risk_cash"] * rr
                    capital += pnl_cash
                    trades.append({"result": "WIN", "pnl": pnl_cash, "type": "BUY"})
                    active_trade = None
                    last_trade_bar = i
                    if capital > peak: peak = capital
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue
                elif l <= active_trade["sl"]:
                    pnl_cash = -active_trade["risk_cash"]
                    capital += pnl_cash
                    trades.append({"result": "LOSS", "pnl": pnl_cash, "type": "BUY"})
                    active_trade = None
                    last_trade_bar = i
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue
            elif active_trade["type"] == "SELL":
                if l <= active_trade["tp"]:
                    pnl_cash = active_trade["risk_cash"] * rr
                    capital += pnl_cash
                    trades.append({"result": "WIN", "pnl": pnl_cash, "type": "SELL"})
                    active_trade = None
                    last_trade_bar = i
                    if capital > peak: peak = capital
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue
                elif h >= active_trade["sl"]:
                    pnl_cash = -active_trade["risk_cash"]
                    capital += pnl_cash
                    trades.append({"result": "LOSS", "pnl": pnl_cash, "type": "SELL"})
                    active_trade = None
                    last_trade_bar = i
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue

        # Gestionar Orden Límite Pendiente de Pullback
        if active_trade is None and pending_limit_order is not None:
            bars_wait = i - pending_limit_order["placed_bar"]
            if bars_wait > max_pullback_wait:
                pending_limit_order = None
            else:
                if pending_limit_order["type"] == "BUY":
                    if l <= pending_limit_order["sl"] or h >= pending_limit_order["tp"]:
                        pending_limit_order = None
                    elif l <= pending_limit_order["entry"]:
                        entry_price = pending_limit_order["entry"]
                        sl = pending_limit_order["sl"]
                        tp = pending_limit_order["tp"]
                        risk_cash = capital * risk_pct

                        if l <= sl:
                            capital -= risk_cash
                            trades.append({"result": "LOSS", "pnl": -risk_cash, "type": "BUY"})
                            last_trade_bar = i
                            pending_limit_order = None
                            dd = (peak - capital) / peak * 100.0
                            if dd > max_dd: max_dd = dd
                            continue
                        elif h >= tp:
                            capital += risk_cash * rr
                            trades.append({"result": "WIN", "pnl": risk_cash * rr, "type": "BUY"})
                            last_trade_bar = i
                            pending_limit_order = None
                            if capital > peak: peak = capital
                            continue
                        else:
                            active_trade = {"type": "BUY", "entry": entry_price, "sl": sl, "tp": tp, "risk_cash": risk_cash}
                            pending_limit_order = None
                            continue
                elif pending_limit_order["type"] == "SELL":
                    if h >= pending_limit_order["sl"] or l <= pending_limit_order["tp"]:
                        pending_limit_order = None
                    elif h >= pending_limit_order["entry"]:
                        entry_price = pending_limit_order["entry"]
                        sl = pending_limit_order["sl"]
                        tp = pending_limit_order["tp"]
                        risk_cash = capital * risk_pct

                        if h >= sl:
                            capital -= risk_cash
                            trades.append({"result": "LOSS", "pnl": -risk_cash, "type": "SELL"})
                            last_trade_bar = i
                            pending_limit_order = None
                            dd = (peak - capital) / peak * 100.0
                            if dd > max_dd: max_dd = dd
                            continue
                        elif l <= tp:
                            capital += risk_cash * rr
                            trades.append({"result": "WIN", "pnl": risk_cash * rr, "type": "SELL"})
                            last_trade_bar = i
                            pending_limit_order = None
                            if capital > peak: peak = capital
                            continue
                        else:
                            active_trade = {"type": "SELL", "entry": entry_price, "sl": sl, "tp": tp, "risk_cash": risk_cash}
                            pending_limit_order = None
                            continue

        # Si no hay trade ni orden límite, buscar Setup
        if active_trade is None and pending_limit_order is None:
            if (i - last_trade_bar) < cooldown_bars:
                continue

            if use_session_filter and not in_forex_session(dt):
                pending_sweep = None
                continue

            if use_news_filter:
                t_trade = dt.time()
                if is_first_friday(dt) and (dtime(7, 0) <= t_trade <= dtime(8, 30) or dtime(13, 0) <= t_trade <= dtime(14, 30)):
                    pending_sweep = None
                    continue
                if (dtime(7, 20) <= t_trade <= dtime(7, 50)) or (dtime(13, 20) <= t_trade <= dtime(13, 50)):
                    pending_sweep = None
                    continue

            # Obtener datos de la vela 15M cerrada anterior (iloc[-2])
            curr_15_bucket = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
            prev_15_bucket = curr_15_bucket - timedelta(minutes=15)
            if prev_15_bucket not in m15_map:
                continue
            c15, ema50_15, ema200_15 = m15_map[prev_15_bucket]

            is_bull_macro = (c15 > ema200_15) and (ema50_15 > ema200_15)
            is_bear_macro = (c15 < ema200_15) and (ema50_15 < ema200_15)

            if use_1h_filter:
                curr_1h_bucket = dt.replace(minute=0, second=0, microsecond=0)
                prev_1h_bucket = curr_1h_bucket - timedelta(hours=1)
                if prev_1h_bucket in h1_map:
                    c1h, ema20_1h, ema50_1h = h1_map[prev_1h_bucket]
                    if is_bull_macro and (c1h < ema20_1h and c1h < ema50_1h):
                        is_bull_macro = False
                    if is_bear_macro and (c1h > ema20_1h and c1h > ema50_1h):
                        is_bear_macro = False

            if not is_bull_macro and not is_bear_macro:
                continue

            atr = atr_1m[i]
            if atr <= 0.0:
                continue

            # Lookback de swing en M1
            window = candles[i - lookback_swing : i]
            recent_low = min(w[3] for w in window)
            recent_high = max(w[2] for w in window)

            if is_bull_macro and (l < recent_low):
                micro_high = max(w[2] for w in window[-5:])
                pending_sweep = {
                    "type": "BULL",
                    "sweep_bar": i,
                    "sweep_low": l,
                    "target_high": micro_high
                }
            elif is_bear_macro and (h > recent_high):
                micro_low = min(w[3] for w in window[-5:])
                pending_sweep = {
                    "type": "BEAR",
                    "sweep_bar": i,
                    "sweep_high": h,
                    "target_low": micro_low
                }

            if pending_sweep:
                bars_since = i - pending_sweep["sweep_bar"]
                if bars_since > max_choch_wait:
                    pending_sweep = None
                elif bars_since >= 1:
                    if pending_sweep["type"] == "BULL":
                        pending_sweep["sweep_low"] = min(pending_sweep["sweep_low"], l)
                        if c > pending_sweep["target_high"]:
                            impulse_low = pending_sweep["sweep_low"]
                            impulse_high = c
                            entry_target = impulse_low + (pullback_pct * (impulse_high - impulse_low))
                            sl = impulse_low - (sl_atr_mult * atr)
                            risk_dist = entry_target - sl

                            if risk_dist > (0.25 * atr):
                                tp = entry_target + (rr * risk_dist)
                                pending_limit_order = {
                                    "type": "BUY",
                                    "entry": entry_target,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_dist": risk_dist,
                                    "placed_bar": i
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
                                tp = entry_target - (rr * risk_dist)
                                pending_limit_order = {
                                    "type": "SELL",
                                    "entry": entry_target,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_dist": risk_dist,
                                    "placed_bar": i
                                }
                                pending_sweep = None

    total_trades = len(trades)
    if total_trades == 0:
        return {"total_trades": 0, "profit_factor": 0.0, "return_pct": 0.0, "max_dd_pct": 0.0, "win_rate": 0.0}

    wins = [t for t in trades if t["result"] == "WIN"]
    gross_profit = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in trades if t["result"] == "LOSS"))

    pf = (gross_profit / gross_loss) if gross_loss > 0 else 99.0
    ret_pct = ((capital - initial_capital) / initial_capital) * 100.0
    win_rate = (len(wins) / total_trades) * 100.0

    return {
        "symbol": symbol,
        "total_trades": total_trades,
        "win_rate": win_rate,
        "profit_factor": pf,
        "return_pct": ret_pct,
        "max_dd_pct": max_dd,
        "final_capital": capital,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss
    }

if __name__ == "__main__":
    csv_file = "data/AUDUSD_1min_3y.csv"
    if not os.path.exists(csv_file):
        print(f"Error: No existe {csv_file}")
        sys.exit(1)

    print(f"Cargando {csv_file}...")
    candles = load_candles_csv(csv_file)
    print(f"Velas cargadas: {len(candles):,}")

    print("\nEjecutando Grid Search para AUDUSD (Scalp-Surfer Retesteo)...")
    results = []

    for rr in [1.5, 2.0, 2.5]:
        for pb in [0.382, 0.50, 0.618]:
            for sl_atr in [0.2, 0.3, 0.5]:
                for lookback in [20, 30]:
                    res = run_scalp_retest_simulation(
                        candles,
                        symbol="AUDUSD",
                        rr=rr,
                        pullback_pct=pb,
                        sl_atr_mult=sl_atr,
                        lookback_swing=lookback,
                        max_choch_wait=8,
                        max_pullback_wait=8
                    )
                    res["rr"] = rr
                    res["pullback"] = pb
                    res["sl_atr"] = sl_atr
                    res["lookback"] = lookback
                    results.append(res)
                    print(f"R:R={rr} | PB={pb} | SL_ATR={sl_atr} | Lookback={lookback} -> Trades={res['total_trades']}, WR={res['win_rate']:.1f}%, PF={res['profit_factor']:.2f}, Ret={res['return_pct']:.2f}%, DD={res['max_dd_pct']:.2f}%")

    results.sort(key=lambda x: x["profit_factor"], reverse=True)
    best = results[0]
    print("\n" + "="*60)
    print("MEJOR CONFIGURACIÓN AUDUSD (SCALP-SURFER RETESTEO):")
    print(f"R:R: {best['rr']} | Pullback: {best['pullback']} | SL ATR: {best['sl_atr']} | Lookback: {best['lookback']}")
    print(f"Total Trades : {best['total_trades']}")
    print(f"Win Rate     : {best['win_rate']:.2f}%")
    print(f"Profit Factor: {best['profit_factor']:.2f}")
    print(f"Retorno Neto : +{best['return_pct']:.2f}%")
    print(f"Max Drawdown : {best['max_dd_pct']:.2f}%")
    print("="*60)
