"""
========================================================================================
🔱 OPTIMIZADOR CUANTITATIVO MULTI-NÚCLEO: RANGE-BOX 115 (1H -> 15M -> 5M)
Calibración paramétrica sistemática de Cajas de Consolidación:
  - Macro 1H: Ancho mínimo de caja ATR (1.5, 1.8, 2.2) y Filtro ADX (20, 22, 25)
  - Intermedio 15M: Tolerancia de Zona ATR (0.20, 0.25, 0.30) y Mecha de rechazo (0.35, 0.40, 0.50)
  - Gestión: Colchón de Stop Loss ATR (0.40, 0.50, 0.60)

Exporta la mejor configuración validada a config_range_box_<SYMBOL>.json.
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

import pandas as pd

from backtest_range_box import (
    load_historical_1m,
    resample_to_tf,
    calculate_indicators,
    run_range_box_simulation,
)

# Variables globales para los procesos hijos de multiprocessing
_g_symbol = None
_g_df_1h = None
_g_df_15m = None
_g_df_5m = None
_g_market = "forex"
_g_data_tz = "utc"


def _worker_init(symbol, df_1h, df_15m, df_5m, market, data_tz):
    global _g_symbol, _g_df_1h, _g_df_15m, _g_df_5m, _g_market, _g_data_tz
    _g_symbol = symbol
    _g_df_1h = df_1h
    _g_df_15m = df_15m
    _g_df_5m = df_5m
    _g_market = market
    _g_data_tz = data_tz


def _eval_combination(params: Tuple) -> Dict[str, Any]:
    min_range, max_adx, zone_tol, wick_ratio, sl_buf = params

    stats, _ = run_range_box_simulation(
        symbol=_g_symbol,
        df_1h=_g_df_1h,
        df_15m=_g_df_15m,
        df_5m=_g_df_5m,
        min_range_atr=min_range,
        max_adx=max_adx,
        zone_tol_atr=zone_tol,
        wick_ratio_min=wick_ratio,
        sl_buffer_atr=sl_buf,
        market=_g_market,
        data_tz=_g_data_tz,
    )

    trades = stats.get("trades", 0)
    pf = stats.get("profit_factor", 0.0)
    net_r = stats.get("net_r", -999.0)
    wr_pct = stats.get("win_rate", 0.0)
    max_dd = stats.get("max_drawdown_pct", 99.0)

    # Función objetivo (Score):
    # Premia consistencia de R, alto Profit Factor y bajo Drawdown
    dd_factor = max(1.0, max_dd)
    score = (pf * 3.0) + (net_r / dd_factor * 2.0) + (wr_pct / 100.0 * 2.0)
    if trades < 8:
        score *= (trades / 8.0)

    return {
        "min_range_atr_1h": min_range,
        "max_adx_1h": max_adx,
        "zone_tolerance_atr": zone_tol,
        "wick_ratio_min_15m": wick_ratio,
        "sl_buffer_atr_1h": sl_buf,
        "trades": trades,
        "win_rate": wr_pct,
        "profit_factor": pf,
        "net_r": net_r,
        "max_drawdown_pct": max_dd,
        "sharpe_ratio": stats.get("sharpe_ratio", 0.0),
        "sortino_ratio": stats.get("sortino_ratio", 0.0),
        "trades_per_month": stats.get("trades_per_month", 0.0),
        "score": round(score, 2),
    }


def optimize_symbol(
    symbol: str,
    bars: int = 240000,
    csv_path: str = None,
    market: str = "forex",
    data_tz: str = "utc",
    workers: int = 4,
    min_trades: int = 8,
) -> Dict[str, Any]:
    print("\n" + "=" * 70)
    print(f"🏛️ INICIANDO OPTIMIZACIÓN RANGE-BOX 115: {symbol}")
    print(f"   Muestra: {bars:,} barras 1M | Mercado: {market} | TZ: {data_tz}")
    print(f"   Procesos paralelos: {workers}")
    print("=" * 70)

    df_1m = load_historical_1m(symbol=symbol, csv_path=csv_path, max_bars=bars)

    print("\n[Preproceso] Generando temporalidades 5M, 15M y 1H con indicadores...")
    df_5m = resample_to_tf(df_1m, "5min")
    df_15m = resample_to_tf(df_1m, "15min")
    df_1h = resample_to_tf(df_1m, "1h")

    df_1h, df_15m = calculate_indicators(df_1h, df_15m)
    print(f"[Preproceso] ✓ Datasets listos: 1M={len(df_1m):,} | 5M={len(df_5m):,} | 15M={len(df_15m):,} | 1H={len(df_1h):,}")

    # Cuadrícula paramétrica
    grid_min_range = [1.5, 1.8, 2.2]
    grid_max_adx = [20.0, 22.0, 25.0]
    grid_zone_tol = [0.20, 0.25, 0.30]
    grid_wick_ratio = [0.35, 0.40, 0.50]
    grid_sl_buf = [0.40, 0.50, 0.60]

    combinations = list(itertools.product(
        grid_min_range,
        grid_max_adx,
        grid_zone_tol,
        grid_wick_ratio,
        grid_sl_buf,
    ))

    total_combs = len(combinations)
    print(f"\n[Optimizador] Evaluando {total_combs} combinaciones paramétricas con {workers} núcleos...")

    start_time = datetime.datetime.now()
    pool = multiprocessing.Pool(
        processes=workers,
        initializer=_worker_init,
        initargs=(symbol, df_1h, df_15m, df_5m, market, data_tz),
    )

    try:
        results = pool.map(_eval_combination, combinations)
    finally:
        pool.close()
        pool.join()

    elapsed = (datetime.datetime.now() - start_time).total_seconds()
    print(f"[Optimizador] ✓ Evaluación completada en {elapsed:.1f} segundos ({total_combs / max(1.0, elapsed):.1f} tests/seg).")

    # Guardar auditoría en CSV
    os.makedirs("results", exist_ok=True)
    df_res = pd.DataFrame(results)
    res_csv = os.path.join("results", f"optimization_range_box_{symbol}.csv")
    df_res.to_csv(res_csv, index=False)
    print(f"[Auditoría] ✓ Tabla completa de optimización guardada en: {res_csv}")

    valid = [r for r in results if r["trades"] >= min_trades]
    if not valid:
        valid = results

    valid.sort(key=lambda x: (x["score"], x["profit_factor"], x["net_r"]), reverse=True)

    # Imprimir Tabla de Líderes
    print("\n" + "=" * 110)
    print(f"🏆 TOP MEJORES CONFIGURACIONES RANGE-BOX 115 — {symbol}")
    print("=" * 110)
    header = f"{'Rank':<4} | {'RangeATR':<8} | {'MaxADX':<6} | {'ZTol':<5} | {'Wick':<5} | {'SLBuf':<5} | {'Trades':<6} | {'WR%':<6} | {'PF':<5} | {'Net R':<6} | {'MaxDD%':<6} | {'Score':<6}"
    print(header)
    print("-" * 110)

    for rank, r in enumerate(valid[:10], 1):
        line = (
            f"#{rank:<3} | "
            f"{r['min_range_atr_1h']:<8.1f} | "
            f"{r['max_adx_1h']:<6.1f} | "
            f"{r['zone_tolerance_atr']:<5.2f} | "
            f"{r['wick_ratio_min_15m']:<5.2f} | "
            f"{r['sl_buffer_atr_1h']:<5.2f} | "
            f"{r['trades']:<6} | "
            f"{r['win_rate']:<5.1f}% | "
            f"{r['profit_factor']:<5.2f} | "
            f"{r['net_r']:<+6.2f} | "
            f"{r['max_drawdown_pct']:<5.1f}% | "
            f"{r['score']:<6.2f}"
        )
        print(line)
    print("=" * 110)

    best = valid[0]
    clean_sym = symbol.replace("/", "").replace("_", "").replace(".", "").upper()
    out_config = {
        "symbol": clean_sym,
        "min_range_atr_1h": best["min_range_atr_1h"],
        "max_adx_1h": best["max_adx_1h"],
        "zone_tolerance_atr": best["zone_tolerance_atr"],
        "min_separation_bars_1h": 8,
        "wick_ratio_min_15m": best["wick_ratio_min_15m"],
        "sl_buffer_atr_1h": best["sl_buffer_atr_1h"],
        "tp1_ratio": 0.50,
        "tp2_full": True,
        "risk_pct": 0.01,
        "cooldown_minutes": 180,
        "stats": {
            "win_rate": best["win_rate"],
            "profit_factor": best["profit_factor"],
            "net_r": best["net_r"],
            "trades": best["trades"],
            "max_drawdown_pct": best["max_drawdown_pct"],
            "sharpe_ratio": best.get("sharpe_ratio", 0.0),
            "sortino_ratio": best.get("sortino_ratio", 0.0),
            "trades_per_month": best["trades_per_month"],
        },
        "optimized_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    out_file = f"config_range_box_{clean_sym}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(out_config, f, indent=2)

    print(f"\n✓ Configuración óptima guardada con éxito en: {out_file}")
    return out_config


def main():
    parser = argparse.ArgumentParser(description="Optimizador Cuantitativo Multi-Núcleo RANGE-BOX 115")
    parser.add_argument("--symbol", type=str, default="EURGBP", help="Símbolo a optimizar (ej. EURGBP, AUDNZD, USDCAD)")
    parser.add_argument("--bars", type=int, default=240000, help="Barras 1M históricas (default 240,000)")
    parser.add_argument("--csv", type=str, default=None, help="Ruta CSV personalizada")
    parser.add_argument("--market", type=str, default="forex", help="Mercado (forex, metals, indices)")
    parser.add_argument("--data-tz", type=str, default="utc", help="Zona horaria del dataset (utc o gmt-6)")
    parser.add_argument("--workers", type=int, default=4, help="Número de procesos paralelos")
    parser.add_argument("--min-trades", type=int, default=8, help="Mínimo de operaciones requeridas")
    args = parser.parse_args()

    optimize_symbol(
        symbol=args.symbol,
        bars=args.bars,
        csv_path=args.csv,
        market=args.market,
        data_tz=args.data_tz,
        workers=args.workers,
        min_trades=args.min_trades,
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
