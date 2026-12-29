"""
BACKTEST CUANTITATIVO: ESTRATEGIA INSTITUCIONAL JUDAS SWING
Captura la manipulación de apertura europea (Frankfurt 01:00 AM y Londres 02:00 AM GMT-6)
que barre la liquidez acumulada en el rango asiático (18:00 - 01:00 GMT-6) y opera la reversión real.

Motor cuantitativo ultra-optimizado: soporta ejecución nativa directa (sin dependencias externas)
y compatibilidad total con Pandas/Matplotlib para reportes visuales.
"""

import argparse
import csv
import datetime
from datetime import time as dtime, timedelta
import json
import math
import os
import sys
from typing import List, Dict, Any, Tuple, Optional

# Ventanas horarias clave (GMT-6 El Salvador / Central Time)
ASIA_START = dtime(18, 0)
ASIA_END   = dtime(1, 0)
JUDAS_START = dtime(1, 0)
JUDAS_END   = dtime(3, 30)
PRE_NY_EXIT = dtime(6, 0)


def is_first_friday(dt: datetime.datetime) -> bool:
    """Detecta el primer viernes de mes (publicación de NFP - Non Farm Payrolls)."""
    return dt.weekday() == 4 and 1 <= dt.day <= 7


def load_candles_csv(csv_path: str) -> List[Tuple[datetime.datetime, float, float, float, float, float]]:
    """Carga y parsea velas M1 desde CSV ultra-rápido."""
    candles = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if not row:
                continue
            # datetime, open, high, low, close, volume
            try:
                dt = datetime.datetime.fromisoformat(row[0])
                o = float(row[1])
                h = float(row[2])
                l = float(row[3])
                c = float(row[4])
                v = float(row[5]) if len(row) > 5 else 0.0
                candles.append((dt, o, h, l, c, v))
            except Exception:
                continue
    return candles


def run_judas_simulation(
    candles: List[Tuple[datetime.datetime, float, float, float, float, float]],
    symbol: str,
    initial_capital: float = 1000.0,
    risk_pct: float = 0.01,
    rr: float = 2.0,
    target_mode: str = "rr",         # 'rr' o 'asia_opposite'
    min_sweep_atr: float = 0.5,      # Multiplicador ATR_1M para considerar barrida mínima válida
    max_sweep_atr: float = 1.2,      # Multiplicador ATR_1H máximo (evita entrar en rupturas tendenciales reales)
    sl_atr_mult: float = 0.3,        # Colchón sobre el extremo de la mecha de barrida
    entry_mode: str = "reentry",     # 'reentry' (al cierre de vela de reingreso) o 'retest' (límite al nivel asiático)
    max_wait_retest: int = 5,        # Velas de tolerancia para el retesteo
    max_asia_mult: float = 2.0,      # Si Asia Range > max_asia_mult * ATR_1H, se descarta el día
    close_at_pre_ny: bool = True,    # Salida obligatoria a las 06:00 GMT-6
    use_news_filter: bool = True
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Simulación secuencial del Judas Swing sobre la lista cronológica de velas M1.
    """
    trades = []
    capital = initial_capital
    active_trade = None
    pending_limit = None

    # Variables para cálculo de ATR_1M en streaming (Wilder's 14)
    atr_1m = 0.0
    prev_close_1m = None

    # Variables para cálculo de ATR_1H en streaming
    current_h1_dt = None
    current_h1_open = 0.0
    current_h1_high = -math.inf
    current_h1_low = math.inf
    current_h1_close = 0.0
    prev_h1_close = None
    atr_1h = 0.0
    completed_h1_bars = 0

    # Rango Asiático del ciclo
    current_cycle_date = None
    cycle_traded = False
    asia_high = -math.inf
    asia_low = math.inf
    asia_bars = 0
    asia_confirmed_high = None
    asia_confirmed_low = None
    asia_confirmed_range = None

    # Rastreador de barridas durante la ventana de Judas (01:00 a 03:30)
    swept_high = False
    sweep_high_price = -math.inf
    swept_low = False
    sweep_low_price = math.inf

    for dt, o, h, l, c, v in candles:
        t = dt.time()

        # 1. Actualizar ATR_1M (Wilder 14)
        if prev_close_1m is not None:
            tr_1m = max(h - l, abs(h - prev_close_1m), abs(l - prev_close_1m))
            if atr_1m == 0.0:
                atr_1m = tr_1m
            else:
                atr_1m = (atr_1m * 13.0 + tr_1m) / 14.0
        prev_close_1m = c

        # 2. Actualizar barra 1H y ATR_1H
        hour_start_dt = dt.replace(minute=0, second=0, microsecond=0)
        if current_h1_dt is None:
            current_h1_dt = hour_start_dt
            current_h1_open = o
            current_h1_high = h
            current_h1_low = l
            current_h1_close = c
        elif hour_start_dt != current_h1_dt:
            # Cerró la barra de 1H anterior -> actualizar ATR_1H
            if prev_h1_close is not None:
                tr_1h = max(current_h1_high - current_h1_low,
                            abs(current_h1_high - prev_h1_close),
                            abs(current_h1_low - prev_h1_close))
                if atr_1h == 0.0:
                    atr_1h = tr_1h
                else:
                    atr_1h = (atr_1h * 13.0 + tr_1h) / 14.0
                completed_h1_bars += 1
            prev_h1_close = current_h1_close

            # Iniciar nueva barra 1H
            current_h1_dt = hour_start_dt
            current_h1_open = o
            current_h1_high = h
            current_h1_low = l
            current_h1_close = c
        else:
            if h > current_h1_high: current_h1_high = h
            if l < current_h1_low: current_h1_low = l
            current_h1_close = c

        # 3. Identificar ciclo diario (17:00 a 17:00 GMT-6)
        cycle_dt = (dt + timedelta(hours=7)).date()
        if cycle_dt != current_cycle_date:
            current_cycle_date = cycle_dt
            cycle_traded = False
            asia_high = -math.inf
            asia_low = math.inf
            asia_bars = 0
            asia_confirmed_high = None
            asia_confirmed_low = None
            asia_confirmed_range = None
            swept_high = False
            sweep_high_price = -math.inf
            swept_low = False
            sweep_low_price = math.inf
            pending_limit = None

        # 4. Rastrear velas del Rango Asiático (18:00 a 01:00 GMT-6)
        in_asia = (t >= ASIA_START) or (t < ASIA_END)
        if in_asia:
            if h > asia_high: asia_high = h
            if l < asia_low: asia_low = l
            asia_bars += 1

        # Al llegar a las 01:00, consolidar el Rango Asiático
        if t >= ASIA_END and asia_confirmed_high is None and asia_bars >= 30:
            asia_confirmed_high = asia_high
            asia_confirmed_low = asia_low
            asia_confirmed_range = asia_high - asia_low

        # -----------------------------------------------------------------
        # GESTIÓN DE POSICIÓN ACTIVA
        # -----------------------------------------------------------------
        if active_trade is not None:
            p_type = active_trade["type"]
            entry_p = active_trade["entry_price"]
            sl_p = active_trade["sl"]
            tp_p = active_trade["tp"]
            risk_dist = active_trade["risk_dist"]
            risk_usd = active_trade["risk_usd"]

            exit_reason = None
            exit_price = None

            if p_type == "BUY":
                if l <= sl_p:
                    exit_reason = "STOP_LOSS"
                    exit_price = sl_p
                elif h >= tp_p:
                    exit_reason = "TAKE_PROFIT"
                    exit_price = tp_p
                elif close_at_pre_ny and t >= PRE_NY_EXIT:
                    exit_reason = "PRE_NY_CLOSE"
                    exit_price = c

            elif p_type == "SELL":
                if h >= sl_p:
                    exit_reason = "STOP_LOSS"
                    exit_price = sl_p
                elif l <= tp_p:
                    exit_reason = "TAKE_PROFIT"
                    exit_price = tp_p
                elif close_at_pre_ny and t >= PRE_NY_EXIT:
                    exit_reason = "PRE_NY_CLOSE"
                    exit_price = c

            if exit_reason is not None:
                if p_type == "BUY":
                    pnl_r = (exit_price - entry_p) / risk_dist
                else:
                    pnl_r = (entry_p - exit_price) / risk_dist

                pnl_usd = pnl_r * risk_usd
                capital += pnl_usd

                trades.append({
                    "entry_time": active_trade["entry_time"].isoformat(),
                    "exit_time": dt.isoformat(),
                    "symbol": symbol,
                    "type": p_type,
                    "entry_price": entry_p,
                    "sl": sl_p,
                    "tp": tp_p,
                    "exit_price": exit_price,
                    "risk_usd": risk_usd,
                    "pnl_usd": pnl_usd,
                    "pnl_r": pnl_r,
                    "capital": capital,
                    "exit_reason": exit_reason,
                    "asia_range": active_trade["asia_range"],
                    "sweep_depth": active_trade["sweep_depth"]
                })
                active_trade = None
                continue

        # -----------------------------------------------------------------
        # GESTIÓN DE ORDEN LÍMITE (MODO RETEST)
        # -----------------------------------------------------------------
        if pending_limit is not None:
            pending_limit["wait"] += 1
            p_type = pending_limit["type"]
            limit_p = pending_limit["limit_price"]

            filled = False
            if p_type == "BUY" and l <= limit_p:
                filled = True
            elif p_type == "SELL" and h >= limit_p:
                filled = True

            if filled:
                active_trade = {
                    "entry_time": dt,
                    "type": p_type,
                    "entry_price": limit_p,
                    "sl": pending_limit["sl"],
                    "tp": pending_limit["tp"],
                    "risk_dist": pending_limit["risk_dist"],
                    "risk_usd": pending_limit["risk_usd"],
                    "asia_range": pending_limit["asia_range"],
                    "sweep_depth": pending_limit["sweep_depth"]
                }
                pending_limit = None
                cycle_traded = True
                continue
            elif pending_limit["wait"] >= max_wait_retest or t >= PRE_NY_EXIT:
                pending_limit = None

        # -----------------------------------------------------------------
        # DETECCIÓN DE JUDAS SWING (01:00 A 03:30 GMT-6)
        # -----------------------------------------------------------------
        if cycle_traded or active_trade is not None or pending_limit is not None:
            continue

        if not (JUDAS_START <= t <= JUDAS_END):
            continue

        if asia_confirmed_high is None or atr_1h <= 0 or atr_1m <= 0 or completed_h1_bars < 5:
            continue

        # Filtro de compresión: descartar si Asia ya fue demasiado tendencial
        if asia_confirmed_range > max_asia_mult * atr_1h:
            continue

        # Filtro de noticias (primer viernes NFP)
        if use_news_filter and is_first_friday(dt):
            continue

        # 1. Rastrear nueva barrida de Asia High
        if h > asia_confirmed_high:
            swept_high = True
            if h > sweep_high_price:
                sweep_high_price = h

        # 2. Rastrear nueva barrida de Asia Low
        if l < asia_confirmed_low:
            swept_low = True
            if l < sweep_low_price:
                sweep_low_price = l

        min_sweep_dist = min_sweep_atr * atr_1m
        max_sweep_dist = max_sweep_atr * atr_1h

        # -----------------------------------------------------------------
        # TRAMPA BAJISTA -> SEÑAL BUY (BULLISH JUDAS)
        # Barrida de Asia Low + Vela cierra de regreso adentro (c > asia_low)
        # -----------------------------------------------------------------
        if swept_low and c > asia_confirmed_low and o <= asia_confirmed_low:
            depth = asia_confirmed_low - sweep_low_price
            if min_sweep_dist <= depth <= max_sweep_dist:
                sl_price = sweep_low_price - (sl_atr_mult * atr_1m)

                if entry_mode == "reentry":
                    entry_price = c
                    risk_dist = entry_price - sl_price
                    if risk_dist > 0:
                        tp_price = asia_confirmed_high if target_mode == "asia_opposite" else entry_price + (rr * risk_dist)
                        risk_usd = capital * risk_pct
                        active_trade = {
                            "entry_time": dt,
                            "type": "BUY",
                            "entry_price": entry_price,
                            "sl": sl_price,
                            "tp": tp_price,
                            "risk_dist": risk_dist,
                            "risk_usd": risk_usd,
                            "asia_range": asia_confirmed_range,
                            "sweep_depth": depth
                        }
                        cycle_traded = True
                        swept_low = False
                        continue

                elif entry_mode == "retest":
                    entry_price = asia_confirmed_low
                    risk_dist = entry_price - sl_price
                    if risk_dist > 0:
                        tp_price = asia_confirmed_high if target_mode == "asia_opposite" else entry_price + (rr * risk_dist)
                        risk_usd = capital * risk_pct
                        pending_limit = {
                            "type": "BUY",
                            "limit_price": entry_price,
                            "sl": sl_price,
                            "tp": tp_price,
                            "risk_dist": risk_dist,
                            "risk_usd": risk_usd,
                            "wait": 0,
                            "asia_range": asia_confirmed_range,
                            "sweep_depth": depth
                        }
                        swept_low = False
                        continue

        # -----------------------------------------------------------------
        # TRAMPA ALCISTA -> SEÑAL SELL (BEARISH JUDAS)
        # Barrida de Asia High + Vela cierra de regreso adentro (c < asia_high)
        # -----------------------------------------------------------------
        if swept_high and c < asia_confirmed_high and o >= asia_confirmed_high:
            depth = sweep_high_price - asia_confirmed_high
            if min_sweep_dist <= depth <= max_sweep_dist:
                sl_price = sweep_high_price + (sl_atr_mult * atr_1m)

                if entry_mode == "reentry":
                    entry_price = c
                    risk_dist = sl_price - entry_price
                    if risk_dist > 0:
                        tp_price = asia_confirmed_low if target_mode == "asia_opposite" else entry_price - (rr * risk_dist)
                        risk_usd = capital * risk_pct
                        active_trade = {
                            "entry_time": dt,
                            "type": "SELL",
                            "entry_price": entry_price,
                            "sl": sl_price,
                            "tp": tp_price,
                            "risk_dist": risk_dist,
                            "risk_usd": risk_usd,
                            "asia_range": asia_confirmed_range,
                            "sweep_depth": depth
                        }
                        cycle_traded = True
                        swept_high = False
                        continue

                elif entry_mode == "retest":
                    entry_price = asia_confirmed_high
                    risk_dist = sl_price - entry_price
                    if risk_dist > 0:
                        tp_price = asia_confirmed_low if target_mode == "asia_opposite" else entry_price - (rr * risk_dist)
                        risk_usd = capital * risk_pct
                        pending_limit = {
                            "type": "SELL",
                            "limit_price": entry_price,
                            "sl": sl_price,
                            "tp": tp_price,
                            "risk_dist": risk_dist,
                            "risk_usd": risk_usd,
                            "wait": 0,
                            "asia_range": asia_confirmed_range,
                            "sweep_depth": depth
                        }
                        swept_high = False
                        continue

    return trades, capital


def print_judas_summary(trades: List[Dict[str, Any]], initial_capital: float, final_capital: float, symbol: str):
    """Calcula e imprime el reporte institucional completo."""
    os.makedirs("results", exist_ok=True)
    sym_clean = symbol.replace("/", "").replace(".", "").upper()

    total = len(trades)
    if total == 0:
        print(f"\n[Aviso] 0 operaciones ejecutadas para {symbol}.")
        return

    wins = sum(1 for t in trades if t["pnl_r"] > 0)
    losses = sum(1 for t in trades if t["pnl_r"] < 0)
    win_rate = (wins / total) * 100.0

    gross_profit = sum(t["pnl_usd"] for t in trades if t["pnl_usd"] > 0)
    gross_loss = abs(sum(t["pnl_usd"] for t in trades if t["pnl_usd"] < 0))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)
    net_r = sum(t["pnl_r"] for t in trades)
    ret_pct = ((final_capital - initial_capital) / initial_capital) * 100.0

    peak = initial_capital
    max_dd = 0.0
    for t in trades:
        cap = t["capital"]
        if cap > peak: peak = cap
        dd = (peak - cap) / peak * 100.0
        if dd > max_dd: max_dd = dd

    # Cálculo de Sharpe y Sortino Ratio
    pnl_r_list = [t["pnl_r"] for t in trades]
    if total > 1:
        mean_r = sum(pnl_r_list) / total
        variance = sum((r - mean_r) ** 2 for r in pnl_r_list) / (total - 1)
        std_r = math.sqrt(variance)
        downside_sum_sq = sum(min(r, 0.0) ** 2 for r in pnl_r_list)
        downside_std = math.sqrt(downside_sum_sq / total)
        ann_factor = math.sqrt(min(252, total))
        sharpe = (mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0
        sortino = (mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0)
    else:
        sharpe = 0.0
        sortino = 0.0

    # Guardar bitácora CSV
    trades_path = f"results/trades_judas_{sym_clean}.csv"
    with open(trades_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(trades[0].keys()))
        writer.writeheader()
        writer.writerows(trades)

    report_lines = [
        "=" * 60,
        f"   REPORTE INSTITUCIONAL JUDAS SWING ({symbol})",
        "=" * 60,
        f"Total Operaciones : {total}",
        f"Ganadas           : {wins} | Perdidas: {losses}",
        f"Win Rate          : {win_rate:.1f}%",
        f"Profit Factor     : {profit_factor:.2f}",
        f"Resultado Neto (R): {net_r:+.1f}R",
        f"Max Drawdown      : {max_dd:.2f}%",
        f"Sharpe Ratio (An.): {sharpe:.2f}",
        f"Sortino Ratio(An.): {sortino:.2f}",
        f"Capital Inicial   : ${initial_capital:,.2f}",
        f"Capital Final     : ${final_capital:,.2f} ({ret_pct:+.2f}%)",
        "=" * 60,
        f"Bitácora guardada : {trades_path}",
        "=" * 60,
    ]
    report_text = "\n".join(report_lines)
    print("\n" + report_text + "\n")

    report_path = f"results/reporte_judas_{sym_clean}.txt"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_text)


def main():
    parser = argparse.ArgumentParser(description="Backtest Judas Swing (London / Frankfurt Opening Sweep)")
    parser.add_argument("--csv", type=str, required=True, help="Ruta al archivo CSV de 1M")
    parser.add_argument("--symbol", type=str, default="DEU40")
    parser.add_argument("--capital", type=float, default=1000.0)
    parser.add_argument("--risk", type=float, default=0.01)
    parser.add_argument("--rr", type=float, default=2.0)
    parser.add_argument("--target-mode", type=str, default="rr", choices=["rr", "asia_opposite"])
    parser.add_argument("--min-sweep-atr", type=float, default=0.5)
    parser.add_argument("--max-sweep-atr", type=float, default=1.2)
    parser.add_argument("--sl-atr-mult", type=float, default=0.3)
    parser.add_argument("--entry-mode", type=str, default="reentry", choices=["reentry", "retest"])
    parser.add_argument("--max-wait-retest", type=int, default=5)
    parser.add_argument("--max-asia-mult", type=float, default=2.0)
    parser.add_argument("--no-news-filter", action="store_true")
    parser.add_argument("--no-pre-ny-close", action="store_true")
    args = parser.parse_args()

    print(f"Cargando historial M1 desde {args.csv}...")
    candles = load_candles_csv(args.csv)
    print(f"✓ Cargadas {len(candles):,} velas M1.")

    print(f"Simulando Judas Swing para {args.symbol}...")
    trades, final_cap = run_judas_simulation(
        candles,
        symbol=args.symbol,
        initial_capital=args.capital,
        risk_pct=args.risk,
        rr=args.rr,
        target_mode=args.target_mode,
        min_sweep_atr=args.min_sweep_atr,
        max_sweep_atr=args.max_sweep_atr,
        sl_atr_mult=args.sl_atr_mult,
        entry_mode=args.entry_mode,
        max_wait_retest=args.max_wait_retest,
        max_asia_mult=args.max_asia_mult,
        close_at_pre_ny=not args.no_pre_ny_close,
        use_news_filter=not args.no_news_filter
    )

    print_judas_summary(trades, args.capital, final_cap, args.symbol)


if __name__ == "__main__":
    main()
