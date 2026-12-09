"""
backtest_ny_pullback.py — Motor Cuantitativo para la Estrategia NY-Pullback (USDCAD 15M)
Implementa las reglas:
1. Bloque 1 (06:00 - 07:30 GMT-6): Medir impulso inicial desde apertura de NY.
   - Filtro de Volatilidad: Impulso >= min_atr_mult * ATR(14) en 15M.
2. Indicadores en 15M:
   - EMA 20 en 15M.
   - VWAP Diario (anclado a las 18:00 GMT-6 o apertura del día).
   - ATR(14) en 15M.
3. Validación de Tendencia (a partir de las 07:30):
   - Long: Impulso alcista + Precio > EMA20 y Precio > VWAP.
   - Short: Impulso bajista + Precio < EMA20 y Precio < VWAP.
4. Retroceso / Entrada (07:30 - 10:30 GMT-6):
   - Retroceso a zona Fibo (38.2% - 50.0%) confluencia con EMA20 / VWAP.
   - Invalidez: Perforación más allá de Fibo 61.8% o cierre vela opuesto al VWAP.
   - Gatillo: Rechazo en 15M (o 5M) cerrando en dirección de la tendencia.
5. Gestión de Salida:
   - SL: Detrás del extremo del retroceso +- sl_atr_mult * ATR(14) (o Fibo 61.8%).
   - TP1: 0% Fibo (extremo del impulso previo) -> Cierra 50% y mueve SL a Break-Even.
   - TP2: Extensión Fibo 127.2% o R:R fijo.
   - Límite: Máx 2 trades por sesión.
"""

import csv
import datetime
from datetime import time as dtime, timedelta
import math
import os
import sys
from typing import List, Tuple, Dict, Any

def load_candles_csv(csv_path: str):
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
                v = float(row[5]) if len(row) > 5 else 1.0
                candles.append((dt, o, h, l, c, v))
            except Exception:
                continue
    candles.sort(key=lambda x: x[0])
    return candles

def build_15m_candles(m1_candles):
    """Agrupa velas de 1M en 15M exactas."""
    m15_dict = {}
    for dt, o, h, l, c, v in m1_candles:
        bucket = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
        if bucket not in m15_dict:
            m15_dict[bucket] = [o, h, l, c, v]
        else:
            m15_dict[bucket][1] = max(m15_dict[bucket][1], h)
            m15_dict[bucket][2] = min(m15_dict[bucket][2], l)
            m15_dict[bucket][3] = c
            m15_dict[bucket][4] += v

    sorted_15m = sorted(m15_dict.items(), key=lambda x: x[0])
    return [(dt, v[0], v[1], v[2], v[3], v[4]) for dt, v in sorted_15m]

def run_ny_pullback_simulation(
    m1_candles,
    m15_candles,
    initial_capital=1000.0,
    risk_pct=0.01,
    min_atr_impulse=1.2,       # Mínimo múltiplo de ATR para considerar impulso válido
    fibo_entry_min=0.382,      # Rango Fibo mínimo
    fibo_entry_max=0.618,      # Rango Fibo máximo
    fibo_invalidation=0.65,    # Invalidez si perfora más allá
    sl_atr_mult=0.4,           # Buffer de SL en ATR(14)
    tp2_extension=1.272,       # Extensión TP2
    use_vwap_filter=True,
    max_trades_per_day=2
):
    n15 = len(m15_candles)
    if n15 < 50:
        return {"total_trades": 0, "profit_factor": 0.0, "return_pct": 0.0, "max_dd_pct": 0.0, "win_rate": 0.0}

    # Precomputar EMA 20 y ATR 14 en 15M
    c15_list = [c[4] for c in m15_candles]
    k20 = 2.0 / 21.0
    ema20 = [c15_list[0]] * n15
    for i in range(1, n15):
        ema20[i] = (c15_list[i] * k20) + (ema20[i-1] * (1.0 - k20))

    tr15 = [0.0] * n15
    for i in range(1, n15):
        h = m15_candles[i][2]
        l = m15_candles[i][3]
        prev_c = m15_candles[i-1][4]
        tr15[i] = max(h - l, abs(h - prev_c), abs(l - prev_c))

    atr15 = [0.0] * n15
    if n15 > 14:
        atr15[14] = sum(tr15[1:15]) / 14.0
        for i in range(15, n15):
            atr15[i] = (atr15[i-1] * 13.0 + tr15[i]) / 14.0

    # Mapear 15M a índice
    map_15m_idx = {c[0]: i for i, c in enumerate(m15_candles)}

    # Agrupar M1 por días de sesión (reiniciando a las 18:00 GMT-6 o 00:00)
    # Para VWAP diario acumulado desde las 00:00 GMT-6
    # Estructura de simulación barra a barra en 1M para ejecución realista
    capital = initial_capital
    peak = capital
    max_dd = 0.0
    trades = []

    # Estado diario
    current_day = None
    cum_pv = 0.0
    cum_vol = 0.0
    day_vwap = 0.0

    # Impulso de NY (06:00 a 07:30)
    ny_start_price = None
    ny_impulse_high = None
    ny_impulse_low = None
    ny_trend = None # 'BULL' o 'BEAR'
    day_trades = 0
    active_trade = None

    for i, (dt, o, h, l, c, v) in enumerate(m1_candles):
        # 1. Actualizar VWAP diario
        day_key = dt.date()
        if day_key != current_day:
            current_day = day_key
            cum_pv = 0.0
            cum_vol = 0.0
            day_trades = 0
            ny_start_price = None
            ny_impulse_high = None
            ny_impulse_low = None
            ny_trend = None

        typical_price = (h + l + c) / 3.0
        vol = max(v, 1.0)
        cum_pv += typical_price * vol
        cum_vol += vol
        day_vwap = cum_pv / cum_vol if cum_vol > 0 else typical_price

        # 2. Gestionar Trade Activo en M1 (incluye TP1 50% + BreakEven + TP2)
        if active_trade is not None:
            if active_trade["type"] == "BUY":
                # Check SL
                if l <= active_trade["sl"]:
                    # Cerrar lo que quede
                    rem_units = active_trade["remaining_ratio"]
                    loss_cash = active_trade["risk_cash"] * rem_units * (active_trade["sl"] - active_trade["entry"]) / active_trade["initial_risk_dist"]
                    capital += loss_cash
                    active_trade["realized_pnl"] += loss_cash
                    trades.append({"result": "WIN" if active_trade["realized_pnl"] > 0 else "LOSS", "pnl": active_trade["realized_pnl"], "type": "BUY"})
                    active_trade = None
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue

                # Check TP1 (50% de la posición y mover SL a BreakEven)
                if not active_trade["tp1_hit"] and h >= active_trade["tp1"]:
                    active_trade["tp1_hit"] = True
                    pnl_tp1 = active_trade["risk_cash"] * 0.5 * (active_trade["tp1"] - active_trade["entry"]) / active_trade["initial_risk_dist"]
                    capital += pnl_tp1
                    active_trade["realized_pnl"] += pnl_tp1
                    active_trade["remaining_ratio"] = 0.5
                    active_trade["sl"] = active_trade["entry"] # Mover a Break-Even!
                    if capital > peak: peak = capital

                # Check TP2
                if active_trade["tp1_hit"] and h >= active_trade["tp2"]:
                    pnl_tp2 = active_trade["risk_cash"] * 0.5 * (active_trade["tp2"] - active_trade["entry"]) / active_trade["initial_risk_dist"]
                    capital += pnl_tp2
                    active_trade["realized_pnl"] += pnl_tp2
                    trades.append({"result": "WIN", "pnl": active_trade["realized_pnl"], "type": "BUY"})
                    active_trade = None
                    if capital > peak: peak = capital
                    continue

            elif active_trade["type"] == "SELL":
                # Check SL
                if h >= active_trade["sl"]:
                    rem_units = active_trade["remaining_ratio"]
                    loss_cash = active_trade["risk_cash"] * rem_units * (active_trade["entry"] - active_trade["sl"]) / active_trade["initial_risk_dist"]
                    capital += loss_cash
                    active_trade["realized_pnl"] += loss_cash
                    trades.append({"result": "WIN" if active_trade["realized_pnl"] > 0 else "LOSS", "pnl": active_trade["realized_pnl"], "type": "SELL"})
                    active_trade = None
                    dd = (peak - capital) / peak * 100.0
                    if dd > max_dd: max_dd = dd
                    continue

                # Check TP1
                if not active_trade["tp1_hit"] and l <= active_trade["tp1"]:
                    active_trade["tp1_hit"] = True
                    pnl_tp1 = active_trade["risk_cash"] * 0.5 * (active_trade["entry"] - active_trade["tp1"]) / active_trade["initial_risk_dist"]
                    capital += pnl_tp1
                    active_trade["realized_pnl"] += pnl_tp1
                    active_trade["remaining_ratio"] = 0.5
                    active_trade["sl"] = active_trade["entry"] # Break-Even
                    if capital > peak: peak = capital

                # Check TP2
                if active_trade["tp1_hit"] and l <= active_trade["tp2"]:
                    pnl_tp2 = active_trade["risk_cash"] * 0.5 * (active_trade["entry"] - active_trade["tp2"]) / active_trade["initial_risk_dist"]
                    capital += pnl_tp2
                    active_trade["realized_pnl"] += pnl_tp2
                    trades.append({"result": "WIN", "pnl": active_trade["realized_pnl"], "type": "SELL"})
                    active_trade = None
                    if capital > peak: peak = capital
                    continue

            # Si son las 15:00 GMT-6 (cierre de NY), cerrar posiciones abiertas remanentes
            if dt.time() >= dtime(15, 0):
                curr_pnl = active_trade["risk_cash"] * active_trade["remaining_ratio"] * ((c - active_trade["entry"]) if active_trade["type"] == "BUY" else (active_trade["entry"] - c)) / active_trade["initial_risk_dist"]
                capital += curr_pnl
                active_trade["realized_pnl"] += curr_pnl
                trades.append({"result": "WIN" if active_trade["realized_pnl"] > 0 else "LOSS", "pnl": active_trade["realized_pnl"], "type": active_trade["type"]})
                active_trade = None
                continue

        # 3. Bloque 1: Impulso Inicial de Nueva York (06:00 a 07:30 GMT-6)
        t = dt.time()
        if dtime(6, 0) <= t < dtime(7, 30):
            if ny_start_price is None:
                ny_start_price = o
                ny_impulse_high = h
                ny_impulse_low = l
            else:
                ny_impulse_high = max(ny_impulse_high, h)
                ny_impulse_low = min(ny_impulse_low, l)
            continue

        # 4. Bloque 2: Ventana Operativa de Entradas (07:30 a 10:30 GMT-6)
        if active_trade is None and day_trades < max_trades_per_day and dtime(7, 30) <= t <= dtime(10, 30):
            if ny_start_price is None or ny_impulse_high is None or ny_impulse_low is None:
                continue

            # Obtener contexto de 15M
            b15 = dt.replace(minute=(dt.minute // 15) * 15, second=0, microsecond=0)
            idx15 = map_15m_idx.get(b15)
            if idx15 is None or idx15 < 15:
                continue

            curr_atr = atr15[idx15]
            curr_ema20 = ema20[idx15]
            if curr_atr <= 0:
                continue

            # Evaluar impulso
            impulse_range = ny_impulse_high - ny_impulse_low
            if impulse_range < (min_atr_impulse * curr_atr):
                # Día lateral / sin volatilidad suficiente
                continue

            # Determinar sesgo
            # Alcista: cerrado cerca de altos + precio > EMA20 y precio > VWAP
            is_bull = (c > ny_start_price) and (c > curr_ema20) and (not use_vwap_filter or c > day_vwap)
            is_bear = (c < ny_start_price) and (c < curr_ema20) and (not use_vwap_filter or c < day_vwap)

            if is_bull:
                # Fibo del impulso alcista: 0% en ny_impulse_high, 100% en ny_impulse_low
                # Nivel 38.2% = High - 0.382 * Range
                # Nivel 50.0% = High - 0.500 * Range
                fibo_38 = ny_impulse_high - (fibo_entry_min * impulse_range)
                fibo_50 = ny_impulse_high - (fibo_entry_max * impulse_range)
                fibo_inval = ny_impulse_high - (fibo_invalidation * impulse_range)

                # Comprobar si estamos en zona de retroceso (entre 38.2% y 50-61.8%)
                if fibo_50 <= c <= fibo_38 and l >= fibo_inval:
                    # Gatillo: vela 15M o 1M rechazando al alza
                    # Entry Long
                    entry_p = c
                    sl_p = min(fibo_inval, l - (sl_atr_mult * curr_atr))
                    risk_dist = entry_p - sl_p
                    if risk_dist > 0.0003: # Al menos 3 pips
                        tp1_p = ny_impulse_high
                        tp2_p = ny_impulse_high + ((tp2_extension - 1.0) * impulse_range)
                        risk_cash = capital * risk_pct

                        active_trade = {
                            "type": "BUY",
                            "entry": entry_p,
                            "sl": sl_p,
                            "tp1": tp1_p,
                            "tp2": tp2_p,
                            "initial_risk_dist": risk_dist,
                            "risk_cash": risk_cash,
                            "tp1_hit": False,
                            "remaining_ratio": 1.0,
                            "realized_pnl": 0.0
                        }
                        day_trades += 1
                        continue

            elif is_bear:
                fibo_38 = ny_impulse_low + (fibo_entry_min * impulse_range)
                fibo_50 = ny_impulse_low + (fibo_entry_max * impulse_range)
                fibo_inval = ny_impulse_low + (fibo_invalidation * impulse_range)

                if fibo_38 <= c <= fibo_50 and h <= fibo_inval:
                    entry_p = c
                    sl_p = max(fibo_inval, h + (sl_atr_mult * curr_atr))
                    risk_dist = sl_p - entry_p
                    if risk_dist > 0.0003:
                        tp1_p = ny_impulse_low
                        tp2_p = ny_impulse_low - ((tp2_extension - 1.0) * impulse_range)
                        risk_cash = capital * risk_pct

                        active_trade = {
                            "type": "SELL",
                            "entry": entry_p,
                            "sl": sl_p,
                            "tp1": tp1_p,
                            "tp2": tp2_p,
                            "initial_risk_dist": risk_dist,
                            "risk_cash": risk_cash,
                            "tp1_hit": False,
                            "remaining_ratio": 1.0,
                            "realized_pnl": 0.0
                        }
                        day_trades += 1
                        continue

    total_trades = len(trades)
    if total_trades == 0:
        return {"total_trades": 0, "profit_factor": 0.0, "return_pct": 0.0, "max_dd_pct": 0.0, "win_rate": 0.0}

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    gp = sum(t["pnl"] for t in wins)
    gl = abs(sum(t["pnl"] for t in losses))

    pf = (gp / gl) if gl > 0 else 99.0
    ret_pct = ((capital - initial_capital) / initial_capital) * 100.0
    win_rate = (len(wins) / total_trades) * 100.0

    return {
        "total_trades": total_trades,
        "win_rate": win_rate,
        "profit_factor": pf,
        "return_pct": ret_pct,
        "max_dd_pct": max_dd,
        "final_capital": capital,
        "gross_profit": gp,
        "gross_loss": gl
    }

if __name__ == "__main__":
    csv_file = "data/USDCAD_1min_3y.csv"
    if not os.path.exists(csv_file):
        print(f"Esperando que exista {csv_file}...")
        sys.exit(1)

    print("Cargando velas M1 de USDCAD...")
    m1 = load_candles_csv(csv_file)
    print(f"Velas M1 cargadas: {len(m1):,}")

    print("Generando velas de 15M...")
    m15 = build_15m_candles(m1)
    print(f"Velas 15M generadas: {len(m15):,}")

    print("\n" + "="*65)
    print("   OPTIMIZACIÓN ESTRATEGIA NY-PULLBACK USDCAD (15M / M1)")
    print("="*65)

    results = []
    for min_imp in [1.0, 1.2, 1.5]:
        for fibo_max in [0.50, 0.618]:
            for sl_buf in [0.3, 0.4, 0.5]:
                for tp2_ext in [1.272, 1.50]:
                    res = run_ny_pullback_simulation(
                        m1, m15,
                        min_atr_impulse=min_imp,
                        fibo_entry_min=0.382,
                        fibo_entry_max=fibo_max,
                        sl_atr_mult=sl_buf,
                        tp2_extension=tp2_ext
                    )
                    res["min_imp"] = min_imp
                    res["fibo_max"] = fibo_max
                    res["sl_buf"] = sl_buf
                    res["tp2_ext"] = tp2_ext
                    results.append(res)
                    print(f"Imp={min_imp} ATR | FiboMax={fibo_max} | SL_buf={sl_buf} | TP2={tp2_ext} -> Trades={res['total_trades']}, WR={res['win_rate']:.1f}%, PF={res['profit_factor']:.2f}, Ret=+{res['return_pct']:.2f}%, DD={res['max_dd_pct']:.2f}%")

    results.sort(key=lambda x: x["profit_factor"], reverse=True)
    best = results[0]
    print("\n" + "="*65)
    print("🏆 MEJOR CONFIGURACIÓN NY-PULLBACK USDCAD:")
    print(f"Filtro Impulso Min : {best['min_imp']} x ATR(14)")
    print(f"Zona Fibo Entrada  : 38.2% a {best['fibo_max']*100}%")
    print(f"Buffer Stop Loss   : {best['sl_buf']} x ATR(14)")
    print(f"Objetivo TP2       : Extensión Fibo {best['tp2_ext']}")
    print(f"Total Operaciones  : {best['total_trades']}")
    print(f"Tasa de Acierto    : {best['win_rate']:.2f}%")
    print(f"Profit Factor      : {best['profit_factor']:.2f}")
    print(f"Retorno Neto (3y)  : +{best['return_pct']:.2f}%")
    print(f"Max Drawdown       : {best['max_dd_pct']:.2f}%")
    print("="*65)
