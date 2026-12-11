"""
Motor de simulación y evaluación rápida de Pullback para Scalp-Surfer Retesteo.
Ejecución pura en Python sin dependencias externas.
"""
import csv
from datetime import datetime, time as dtime, timedelta
import math
import os
import sys

def is_first_friday(dt: datetime) -> bool:
    return dt.weekday() == 4 and dt.day <= 7

def in_scalp_session(dt: datetime, market: str = "forex") -> bool:
    t = dt.time()
    if market == "us_indices":
        # Wall Street (07:30 - 13:30 GMT-6)
        return dtime(7, 30) <= t <= dtime(13, 30)
    elif market == "eu_indices":
        # Frankfurt / London (01:00 - 05:00 GMT-6)
        return dtime(1, 0) <= t <= dtime(5, 0)
    else:
        # Forex & Metals: London (01:30 - 04:30) & NY (06:30 - 11:30) GMT-6
        return (dtime(1, 30) <= t <= dtime(4, 30)) or (dtime(6, 30) <= t <= dtime(11, 30))

def run_pullback_sweep(
    csv_path: str,
    symbol: str,
    pullbacks: list,
    rr: float = 2.0,
    lookback: int = 20,
    max_choch_wait: int = 8,
    max_pullback_wait: int = 8,
    sl_atr_mult: float = 0.2,
    cooldown_bars: int = 15,
    market: str = "forex"
):
    print(f"\n==========================================================================")
    print(f"  EVALUACIÓN DE SENSIBILIDAD DE PULLBACK: {symbol}")
    print(f"  Archivo: {csv_path} | Mercado: {market.upper()}")
    print(f"  R:R: 1:{rr} | Lookback: {lookback}v | Max CHoCH: {max_choch_wait}v | Max Wait: {max_pullback_wait}v | SL Buf: {sl_atr_mult} ATR")
    print(f"==========================================================================")
    
    bars = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        dt_idx = header.index("datetime")
        o_idx = header.index("open")
        h_idx = header.index("high")
        l_idx = header.index("low")
        c_idx = header.index("close")
        for row in reader:
            if not row or len(row) < 5:
                continue
            dt = datetime.strptime(row[dt_idx], "%Y-%m-%d %H:%M:%S")
            bars.append((dt, float(row[o_idx]), float(row[h_idx]), float(row[l_idx]), float(row[c_idx])))

    n = len(bars)
    print(f"✓ Barras 1M procesadas: {n:,}")

    # 1. 1M ATR(14)
    tr = [0.0] * n
    for i in range(n):
        dt, o, h, l, c = bars[i]
        if i == 0:
            tr[i] = h - l
        else:
            prev_c = bars[i-1][4]
            tr[i] = max(h - l, abs(h - prev_c), abs(l - prev_c))

    atr14 = [float('nan')] * n
    rolling_sum = sum(tr[:14])
    atr14[13] = rolling_sum / 14.0
    for i in range(14, n):
        rolling_sum += tr[i] - tr[i - 14]
        atr14[i] = rolling_sum / 14.0

    # 2. Resample 15M y 1H
    bars_15m = {}
    bars_1h = {}

    for dt, o, h, l, c in bars:
        minute_15 = (dt.minute // 15) * 15
        dt_15 = dt.replace(minute=minute_15, second=0, microsecond=0)
        if dt_15 not in bars_15m:
            bars_15m[dt_15] = [o, h, l, c]
        else:
            b = bars_15m[dt_15]
            if h > b[1]: b[1] = h
            if l < b[2]: b[2] = l
            b[3] = c

        dt_1h = dt.replace(minute=0, second=0, microsecond=0)
        if dt_1h not in bars_1h:
            bars_1h[dt_1h] = [o, h, l, c]
        else:
            b = bars_1h[dt_1h]
            if h > b[1]: b[1] = h
            if l < b[2]: b[2] = l
            b[3] = c

    sorted_15m_keys = sorted(bars_15m.keys())
    ema50_15m = {}
    ema200_15m = {}
    alpha50 = 2.0 / (50 + 1)
    alpha200 = 2.0 / (200 + 1)
    prev_e50 = bars_15m[sorted_15m_keys[0]][3]
    prev_e200 = bars_15m[sorted_15m_keys[0]][3]
    for k in sorted_15m_keys:
        c = bars_15m[k][3]
        prev_e50 = prev_e50 + alpha50 * (c - prev_e50)
        prev_e200 = prev_e200 + alpha200 * (c - prev_e200)
        ema50_15m[k] = prev_e50
        ema200_15m[k] = prev_e200

    sorted_1h_keys = sorted(bars_1h.keys())
    ema20_1h = {}
    ema50_1h = {}
    alpha20 = 2.0 / (20 + 1)
    alpha50_1h = 2.0 / (50 + 1)
    prev_e20_1h = bars_1h[sorted_1h_keys[0]][3]
    prev_e50_1h = bars_1h[sorted_1h_keys[0]][3]
    for k in sorted_1h_keys:
        c = bars_1h[k][3]
        prev_e20_1h = prev_e20_1h + alpha20 * (c - prev_e20_1h)
        prev_e50_1h = prev_e50_1h + alpha50_1h * (c - prev_e50_1h)
        ema20_1h[k] = prev_e20_1h
        ema50_1h[k] = prev_e50_1h

    # Pre-indexar indicadores para cada barra 1M
    trend_data = [None] * n
    for i in range(n):
        dt, o, h, l, c = bars[i]
        m15 = (dt.minute // 15) * 15
        dt_15_cur = dt.replace(minute=m15, second=0, microsecond=0)
        dt_15_prev = dt_15_cur - timedelta(minutes=15)

        dt_1h_cur = dt.replace(minute=0, second=0, microsecond=0)
        dt_1h_prev = dt_1h_cur - timedelta(hours=1)

        c15 = bars_15m.get(dt_15_prev, [0,0,0,0])[3]
        e50_15 = ema50_15m.get(dt_15_prev, 0)
        e200_15 = ema200_15m.get(dt_15_prev, 0)

        c1h = bars_1h.get(dt_1h_prev, [0,0,0,0])[3]
        e20_1h = ema20_1h.get(dt_1h_prev, 0)
        e50_1h = ema50_1h.get(dt_1h_prev, 0)

        is_bull = (c15 > e200_15) and (e50_15 > e200_15)
        is_bear = (c15 < e200_15) and (e50_15 < e200_15)

        if is_bull and (c1h < e20_1h and c1h < e50_1h):
            is_bull = False
        if is_bear and (c1h > e20_1h and c1h > e50_1h):
            is_bear = False

        trend_data[i] = (is_bull, is_bear, atr14[i])

    print(f"\n| PB en Código | Retroceso Real | Trades | Win Rate | Profit Factor | Net R  | Retorno % | Max DD % |")
    print(f"| :---:        | :---:          | :---:  | :---:    | :---:         | :---:  | :---:     | :---:    |")

    results = []
    for pb in pullbacks:
        capital = 1000.0
        risk_pct = 0.01
        trades = []
        active_trade = None
        pending_limit_order = None
        last_trade_time = None
        pending_sweep = None

        peak = capital
        max_dd = 0.0

        for i in range(100, n):
            dt, o, h, l, c = bars[i]
            is_bull, is_bear, atr = trend_data[i]

            # 1. Gestionar trade activo
            if active_trade:
                if active_trade["type"] == "BUY":
                    if h >= active_trade["tp"]:
                        capital += active_trade["risk_cash"] * rr
                        trades.append({"result": "WIN", "pnl_r": rr})
                        if capital > peak: peak = capital
                        dd = ((peak - capital) / peak) * 100.0
                        if dd > max_dd: max_dd = dd
                        active_trade = None
                        last_trade_time = i
                        continue
                    elif l <= active_trade["sl"]:
                        capital -= active_trade["risk_cash"]
                        trades.append({"result": "LOSS", "pnl_r": -1.0})
                        dd = ((peak - capital) / peak) * 100.0
                        if dd > max_dd: max_dd = dd
                        active_trade = None
                        last_trade_time = i
                        continue
                elif active_trade["type"] == "SELL":
                    if l <= active_trade["tp"]:
                        capital += active_trade["risk_cash"] * rr
                        trades.append({"result": "WIN", "pnl_r": rr})
                        if capital > peak: peak = capital
                        dd = ((peak - capital) / peak) * 100.0
                        if dd > max_dd: max_dd = dd
                        active_trade = None
                        last_trade_time = i
                        continue
                    elif h >= active_trade["sl"]:
                        capital -= active_trade["risk_cash"]
                        trades.append({"result": "LOSS", "pnl_r": -1.0})
                        dd = ((peak - capital) / peak) * 100.0
                        if dd > max_dd: max_dd = dd
                        active_trade = None
                        last_trade_time = i
                        continue

            # 2. Gestionar orden límite pendiente
            if active_trade is None and pending_limit_order is not None:
                bars_since = i - pending_limit_order["placed_idx"]
                if bars_since > max_pullback_wait:
                    pending_limit_order = None
                else:
                    if pending_limit_order["type"] == "BUY":
                        if l <= pending_limit_order["sl"]:
                            pending_limit_order = None
                        elif h >= pending_limit_order["tp"]:
                            pending_limit_order = None
                        elif l <= pending_limit_order["entry"]:
                            entry_price = pending_limit_order["entry"]
                            sl = pending_limit_order["sl"]
                            tp = pending_limit_order["tp"]
                            risk_cash = capital * risk_pct
                            if l <= sl:
                                capital -= risk_cash
                                trades.append({"result": "LOSS", "pnl_r": -1.0})
                                dd = ((peak - capital) / peak) * 100.0
                                if dd > max_dd: max_dd = dd
                                last_trade_time = i
                                pending_limit_order = None
                                continue
                            elif h >= tp:
                                capital += risk_cash * rr
                                trades.append({"result": "WIN", "pnl_r": rr})
                                if capital > peak: peak = capital
                                dd = ((peak - capital) / peak) * 100.0
                                if dd > max_dd: max_dd = dd
                                last_trade_time = i
                                pending_limit_order = None
                                continue
                            else:
                                active_trade = {
                                    "type": "BUY",
                                    "entry": entry_price,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_cash": risk_cash
                                }
                                pending_limit_order = None
                                continue
                    elif pending_limit_order["type"] == "SELL":
                        if h >= pending_limit_order["sl"]:
                            pending_limit_order = None
                        elif l <= pending_limit_order["tp"]:
                            pending_limit_order = None
                        elif h >= pending_limit_order["entry"]:
                            entry_price = pending_limit_order["entry"]
                            sl = pending_limit_order["sl"]
                            tp = pending_limit_order["tp"]
                            risk_cash = capital * risk_pct
                            if h >= sl:
                                capital -= risk_cash
                                trades.append({"result": "LOSS", "pnl_r": -1.0})
                                dd = ((peak - capital) / peak) * 100.0
                                if dd > max_dd: max_dd = dd
                                last_trade_time = i
                                pending_limit_order = None
                                continue
                            elif l <= tp:
                                capital += risk_cash * rr
                                trades.append({"result": "WIN", "pnl_r": rr})
                                if capital > peak: peak = capital
                                dd = ((peak - capital) / peak) * 100.0
                                if dd > max_dd: max_dd = dd
                                last_trade_time = i
                                pending_limit_order = None
                                continue
                            else:
                                active_trade = {
                                    "type": "SELL",
                                    "entry": entry_price,
                                    "sl": sl,
                                    "tp": tp,
                                    "risk_cash": risk_cash
                                }
                                pending_limit_order = None
                                continue

            # 3. Buscar Sweep + CHoCH
            if active_trade is None and pending_limit_order is None:
                if last_trade_time and (i - last_trade_time < cooldown_bars):
                    continue

                if not in_scalp_session(dt, market=market):
                    pending_sweep = None
                    continue

                # News filter
                t_trade = dt.time()
                if is_first_friday(dt) and (dtime(7, 0) <= t_trade <= dtime(8, 30) or dtime(13, 0) <= t_trade <= dtime(14, 30)):
                    pending_sweep = None
                    continue
                if (dtime(7, 20) <= t_trade <= dtime(7, 50)) or (dtime(13, 20) <= t_trade <= dtime(13, 50)):
                    pending_sweep = None
                    continue

                if not is_bull and not is_bear:
                    continue

                if math.isnan(atr) or atr <= 0:
                    continue

                prev_low = min(b[3] for b in bars[i - lookback : i])
                prev_high = max(b[2] for b in bars[i - lookback : i])

                if is_bull and (l < prev_low):
                    micro_high = max(b[2] for b in bars[i - 5 : i])
                    pending_sweep = {
                        "type": "BULL",
                        "sweep_idx": i,
                        "sweep_low": l,
                        "target_high": micro_high
                    }
                elif is_bear and (h > prev_high):
                    micro_low = min(b[3] for b in bars[i - 5 : i])
                    pending_sweep = {
                        "type": "BEAR",
                        "sweep_idx": i,
                        "sweep_high": h,
                        "target_low": micro_low
                    }

                if pending_sweep:
                    bars_since = i - pending_sweep["sweep_idx"]
                    if bars_since > max_choch_wait:
                        pending_sweep = None
                    elif bars_since >= 1:
                        if pending_sweep["type"] == "BULL":
                            pending_sweep["sweep_low"] = min(pending_sweep["sweep_low"], l)
                            if c > pending_sweep["target_high"]:
                                impulse_low = pending_sweep["sweep_low"]
                                impulse_high = c
                                entry_target = impulse_low + (pb * (impulse_high - impulse_low))
                                sl = impulse_low - (sl_atr_mult * atr)
                                risk_dist = entry_target - sl
                                if risk_dist > (0.25 * atr):
                                    tp = entry_target + (risk_dist * rr)
                                    pending_limit_order = {
                                        "type": "BUY",
                                        "placed_idx": i,
                                        "entry": entry_target,
                                        "sl": sl,
                                        "tp": tp
                                    }
                                pending_sweep = None
                        elif pending_sweep["type"] == "BEAR":
                            pending_sweep["sweep_high"] = max(pending_sweep["sweep_high"], h)
                            if c < pending_sweep["target_low"]:
                                impulse_high = pending_sweep["sweep_high"]
                                impulse_low = c
                                entry_target = impulse_high - (pb * (impulse_high - impulse_low))
                                sl = impulse_high + (sl_atr_mult * atr)
                                risk_dist = sl - entry_target
                                if risk_dist > (0.25 * atr):
                                    tp = entry_target - (risk_dist * rr)
                                    pending_limit_order = {
                                        "type": "SELL",
                                        "placed_idx": i,
                                        "entry": entry_target,
                                        "sl": sl,
                                        "tp": tp
                                    }
                                pending_sweep = None

        tot = len(trades)
        wins = sum(1 for t in trades if t["result"] == "WIN")
        losses = sum(1 for t in trades if t["result"] == "LOSS")
        wr = (wins / tot * 100) if tot > 0 else 0.0
        gw = sum(t["pnl_r"] for t in trades if t["pnl_r"] > 0)
        gl = abs(sum(t["pnl_r"] for t in trades if t["pnl_r"] < 0))
        pf = (gw / gl) if gl > 0 else 999.0
        net_r = sum(t["pnl_r"] for t in trades)
        ret_pct = ((capital - 1000.0) / 1000.0) * 100.0

        retrace_real = f"{(1.0 - pb)*100:.1f}%" if pb < 1.0 else "0% (Directo)"

        results.append({
            "pullback": pb,
            "retrace_real": retrace_real,
            "trades": tot,
            "win_rate": wr,
            "pf": pf,
            "net_r": net_r,
            "return_pct": ret_pct,
            "max_dd": max_dd
        })
        print(f"| {pb:6.3f}       | {retrace_real:14s} | {tot:6d} | {wr:6.2f}%  | {pf:7.2f}       | {net_r:+6.1f}R | {ret_pct:+8.2f}% | {max_dd:6.2f}%   |")

    return results

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    
    pbs = [0.20, 0.30, 0.382, 0.50, 0.618, 0.70, 0.75, 0.85, 1.00]
    
    if mode in ["all", "audusd"]:
        run_pullback_sweep("data/AUDUSD_1min_3y.csv", "AUDUSD", pbs, rr=2.0, lookback=20, max_choch_wait=8, max_pullback_wait=8, sl_atr_mult=0.2, cooldown_bars=15, market="forex")

    if mode in ["all", "gold"]:
        run_pullback_sweep("data/GOLD_1min_3y.csv", "GOLD", pbs, rr=2.0, lookback=30, max_choch_wait=8, max_pullback_wait=8, sl_atr_mult=0.3, cooldown_bars=20, market="metals")

    if mode in ["all", "nasdaq", "usndaq100"]:
        run_pullback_sweep("data/USNDAQ100_1min_3y.csv", "USNDAQ100", pbs, rr=2.0, lookback=30, max_choch_wait=10, max_pullback_wait=8, sl_atr_mult=0.3, cooldown_bars=20, market="us_indices")
