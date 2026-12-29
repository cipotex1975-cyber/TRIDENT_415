"""
========================================================================================
🔱 OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO: TRIDENT 415 (4H -> 15M -> 5M)
Calibración paramétrica sistemática por activo:
  - Macro 4H: Lookback swing histórico (180, 250, 350 velas) y ancho de zona ATR (0.6, 0.8, 1.0)
  - 15M: Ratio de mecha de rechazo (Wick Ratio 1.3, 1.5, 1.8, 2.0, 2.2)
  - 5M: Nivel de pullback Fibo (38%, 40%, 50%) y Ratio R:R (1.5, 1.8, 2.0, 2.5)

Exporta configuraciones validadas a config_trident_<SYMBOL>.json para auto-carga en MT5.
========================================================================================
"""

import argparse
import datetime
import itertools
import json
import multiprocessing
import os
import sys
from typing import Dict, Any, List, Tuple

from backtest import ensure_resampled_csvs, load_candles, run_trident_simulation

# Variables globales para trabajadores multiprocessing
_g_symbol = None
_g_b4h = None
_g_b15m = None
_g_b5m = None
_g_test_months = None
_g_capital = 1000.0
_g_risk = 0.01


def _worker_init(symbol, b4h, b15m, b5m, test_months, capital, risk):
    global _g_symbol, _g_b4h, _g_b15m, _g_b5m, _g_test_months, _g_capital, _g_risk
    _g_symbol = symbol
    _g_b4h = b4h
    _g_b15m = b15m
    _g_b5m = b5m
    _g_test_months = test_months
    _g_capital = capital
    _g_risk = risk


def _eval_combination(params: Tuple) -> Dict[str, Any]:
    lb, za, zt, wr, retrace, rr, sl_buf = params

    stats, _ = run_trident_simulation(
        symbol=_g_symbol,
        bars_4h=_g_b4h,
        bars_15m=_g_b15m,
        bars_5m=_g_b5m,
        lookback_4h=lb,
        zone_atr_mult=za,
        zone_tolerance=zt,
        wick_ratio_15m=wr,
        limit_retrace=retrace,
        rr_ratio=rr,
        sl_buffer_atr=sl_buf,
        test_months=_g_test_months,
        capital=_g_capital,
        risk_pct=_g_risk,
    )

    trades = stats.get("trades", 0)
    pf = stats.get("profit_factor", 0.0)
    net_r = stats.get("net_r", -999.0)
    wr_pct = stats.get("win_rate", 0.0)
    max_dd = stats.get("max_drawdown_pct", 99.0)

    # Función objetivo cuantitativa (score)
    # Premia Profit Factor alto, consistencia de R y bajo drawdown
    dd_factor = max(1.0, max_dd)
    score = (pf * 3.0) + (net_r / dd_factor * 1.5) + (wr_pct / 100.0 * 2.0)
    if trades < 8:  # Penalización por muestra insuficiente
        score *= (trades / 8.0)

    res = {
        "lookback_4h": lb,
        "zone_atr_mult": za,
        "zone_tolerance": zt,
        "wick_ratio_15m": wr,
        "limit_retrace": retrace,
        "rr_ratio": rr,
        "sl_buffer_atr": sl_buf,
        "trades": trades,
        "win_rate": wr_pct,
        "profit_factor": pf,
        "net_r": net_r,
        "return_pct": stats.get("return_pct", 0.0),
        "max_drawdown_pct": max_dd,
        "sharpe_ratio": stats.get("sharpe_ratio", 0.0),
        "sortino_ratio": stats.get("sortino_ratio", 0.0),
        "trades_per_month": stats.get("trades_per_month", 0.0),
        "score": round(score, 3),
    }
    return res


def optimize_symbol(
    symbol: str,
    months: int = 12,
    quick: bool = False,
    workers: int = 4,
    min_trades: int = 8,
) -> Dict[str, Any]:
    print(f"\n=================================================================")
    print(f"🎯 OPTIMIZANDO TRIDENT 415: {symbol} ({months} Meses)")
    print(f"=================================================================")

    p_4h, p_15m, p_5m = ensure_resampled_csvs(symbol)
    if not p_4h:
        print(f"Error: no se encontraron datos para {symbol}")
        return {}

    b4h = load_candles(p_4h)
    b15m = load_candles(p_15m)
    b5m = load_candles(p_5m)

    if quick:
        print("Modo rápido activado (cuadrícula de alta probabilidad)...")
        grid_lookback = [250]
        grid_zone_atr = [0.6, 0.8, 1.0]
        grid_zone_tol = [0.15]
        grid_wick_ratio = [1.3, 1.5, 1.8, 2.0]
        grid_retrace = [0.40]
        grid_rr = [1.8, 2.0]
        grid_sl_buf = [0.8]
    else:
        print("Modo exhaustivo activado...")
        grid_lookback = [180, 250, 350]
        grid_zone_atr = [0.6, 0.8, 1.0]
        grid_zone_tol = [0.1, 0.2]
        grid_wick_ratio = [1.3, 1.5, 1.8, 2.0, 2.2]
        grid_retrace = [0.38, 0.40, 0.50]
        grid_rr = [1.8, 2.0, 2.5]
        grid_sl_buf = [0.6, 0.8]

    combinations = list(itertools.product(
        grid_lookback,
        grid_zone_atr,
        grid_zone_tol,
        grid_wick_ratio,
        grid_retrace,
        grid_rr,
        grid_sl_buf,
    ))

    total_combs = len(combinations)
    print(f"Total combinaciones a evaluar: {total_combs} usando {workers} procesos.")

    pool = multiprocessing.Pool(
        processes=workers,
        initializer=_worker_init,
        initargs=(symbol, b4h, b15m, b5m, months, 1000.0, 0.01),
    )

    try:
        results = pool.map(_eval_combination, combinations)
    finally:
        pool.close()
        pool.join()

    # Filtrar y ordenar por score
    valid_results = [r for r in results if r["trades"] >= min_trades]
    if not valid_results:
        valid_results = results  # Si ninguno alcanzó el mínimo, tomar todos

    valid_results.sort(key=lambda x: (x["score"], x["profit_factor"], x["net_r"]), reverse=True)

    # Imprimir Tabla de Líderes
    print("\n🏆 TOP 5 MEJORES CONFIGURACIONES:")
    print("-" * 95)
    header = f"{'Rank':<4} | {'LB':<4} | {'ZAtr':<4} | {'Wick':<4} | {'Retr':<4} | {'R:R':<4} | {'Trades':<6} | {'WR%':<6} | {'PF':<5} | {'Net R':<6} | {'MaxDD%':<6}"
    print(header)
    print("-" * 95)
    for rank, r in enumerate(valid_results[:5], 1):
        line = (
            f"#{rank:<3} | "
            f"{r['lookback_4h']:<4} | "
            f"{r['zone_atr_mult']:<4.1f} | "
            f"{r['wick_ratio_15m']:<4.1f} | "
            f"{int(r['limit_retrace']*100)}%  | "
            f"1:{r['rr_ratio']:<2.1f} | "
            f"{r['trades']:<6} | "
            f"{r['win_rate']:<5.1f}% | "
            f"{r['profit_factor']:<5.2f} | "
            f"{r['net_r']:<+6.1f} | "
            f"{r['max_drawdown_pct']:<5.1f}%"
        )
        print(line)
    print("-" * 95)

    best = valid_results[0]
    out_config = {
        "symbol": symbol,
        "lookback_4h": best["lookback_4h"],
        "zone_atr_mult": best["zone_atr_mult"],
        "zone_tolerance": best["zone_tolerance"],
        "wick_ratio_15m": best["wick_ratio_15m"],
        "limit_retrace": best["limit_retrace"],
        "rr_ratio": best["rr_ratio"],
        "sl_buffer_atr": best["sl_buffer_atr"],
        "valid_window_5m": 6,
        "limit_activation_window": 6,
        "cooldown_minutes": 120,
        "stats": {
            "win_rate": best["win_rate"],
            "profit_factor": best["profit_factor"],
            "net_r": best["net_r"],
            "trades": best["trades"],
            "max_drawdown_pct": best["max_drawdown_pct"],
            "trades_per_month": best["trades_per_month"],
            "months_evaluated": months,
        },
        "optimized_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    clean_name = symbol.replace('/', '').replace('_', '').upper()
    out_file = f"config_trident_{clean_name}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(out_config, f, indent=2)

    # Guardar alias si aplica
    alias_dict = {
        "GOLD": "config_trident_XAUUSD.json",
        "XAUUSD": "config_trident_GOLD.json",
        "USNDAQ100": "config_trident_USA100.json",
        "USA100": "config_trident_USNDAQ100.json",
    }
    if clean_name in alias_dict:
        with open(alias_dict[clean_name], "w", encoding="utf-8") as f:
            json.dump(out_config, f, indent=2)

    print(f"\n✓ Configuración óptima guardada con éxito en: {out_file}")
    return out_config


def main():
    parser = argparse.ArgumentParser(description="Optimizador Cuantitativo Trident 415")
    parser.add_argument("--symbols", nargs="+", default=["AUDUSD", "EURUSD", "DEU40"], help="Símbolos a optimizar")
    parser.add_argument("--months", type=int, default=12, help="Meses históricos (default 12)")
    parser.add_argument("--quick", action="store_true", help="Modo rápido de calibración")
    parser.add_argument("--workers", type=int, default=4, help="Procesos paralelos (default 4)")
    parser.add_argument("--min-trades", type=int, default=8, help="Mínimo de trades para validar muestra")
    args = parser.parse_args()

    print("=================================================================")
    print("🔱 INICIANDO OPTIMIZACIÓN MULTI-NÚCLEO TRIDENT 415")
    print(f"Activos: {', '.join(args.symbols)} | Período: {args.months} Meses")
    print("=================================================================")

    for sym in args.symbols:
        optimize_symbol(
            symbol=sym,
            months=args.months,
            quick=args.quick,
            workers=args.workers,
            min_trades=args.min_trades,
        )

    print("\n✓ Proceso de optimización global completado.")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
