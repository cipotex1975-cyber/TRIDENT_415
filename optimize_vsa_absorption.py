"""
========================================================================================
🏛️ OPTIMIZADOR CUANTITATIVO MULTI-PROCESO: VSA-ABSORPTION 151 (1H -> 5M -> 1M)
Calibración sistemática y objetiva por activo:
  - Macro 1H: Lookback fractales S/R (5, 8, 12) y Filtro Tendencia EMA 50 (True/False)
  - 5M: Umbral RVol (1.3, 1.5, 1.8), Mecha Mínima (0.35, 0.40, 0.50), Tolerancia ATR (0.4, 0.6, 0.8)
  - 1M: Modo de entrada (Limit 50%% vs Market Breakout) y Ratio R:R (1.3, 1.5, 1.8, 2.0, 2.5)

Exporta la configuración matemáticamente óptima a:
  config_vsa_<SYMBOL>.json (para consumo directo de bots y pruebas reproducibles)
========================================================================================
"""

import argparse
import datetime
import itertools
import json
import multiprocessing
import os
import sys
import time
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from backtest_vsa_absorption import (
    load_historical_1m,
    prepare_vsa_dataset,
    run_vsa_backtest,
    calculate_trading_metrics
)

# Variables globales para inicialización de workers multiprocessing
_g_df_1m = None
_g_df_5m = None
_g_df_1h = None
_g_symbol = None
_g_market = None
_g_data_tz = None
_g_capital = 1000.0
_g_risk = 0.01
_g_min_trades = 8


def _worker_init(df_1m, df_5m, df_1h, symbol, market, data_tz, capital, risk, min_trades):
    global _g_df_1m, _g_df_5m, _g_df_1h, _g_symbol, _g_market, _g_data_tz, _g_capital, _g_risk, _g_min_trades
    _g_df_1m = df_1m
    _g_df_5m = df_5m
    _g_df_1h = df_1h
    _g_symbol = symbol
    _g_market = market
    _g_data_tz = data_tz
    _g_capital = capital
    _g_risk = risk
    _g_min_trades = min_trades


def _eval_combination(params: Tuple) -> Dict[str, Any]:
    mode, rr, rvol, wick, lb_sr, zone_tol, macro = params

    _, _, metrics = run_vsa_backtest(
        df_1m=_g_df_1m,
        df_5m=_g_df_5m,
        df_1h=_g_df_1h,
        symbol=_g_symbol,
        initial_capital=_g_capital,
        risk_pct=_g_risk,
        rr_ratio=rr,
        rvol_threshold=rvol,
        wick_ratio_min=wick,
        lookback_sr_1h=lb_sr,
        zone_tol_atr=zone_tol,
        entry_mode=mode,
        use_macro_trend=macro,
        market=_g_market,
        data_tz=_g_data_tz,
        verbose=False
    )

    trades = metrics.get("total_trades", 0)
    pf = metrics.get("profit_factor", 0.0)
    net_r = metrics.get("net_r", -99.0)
    wr_pct = metrics.get("win_rate", 0.0)
    max_dd = metrics.get("max_drawdown_pct", 99.0)
    ret_pct = metrics.get("return_pct", 0.0)

    # Función objetivo cuantitativa (score)
    # Premia consistencia en R, Profit Factor robusto (> 1.2), bajo Max Drawdown y tasa de acierto
    dd_factor = max(1.0, max_dd)
    score = (pf * 3.0) + (net_r / dd_factor * 2.0) + (wr_pct / 100.0 * 2.0)

    # Penalización si no alcanza el mínimo de trades estadísticos
    if trades < _g_min_trades:
        score *= (trades / float(_g_min_trades))

    # Penalización si el neto es negativo o el PF es inferior a 1.0
    if net_r <= 0 or pf < 1.0:
        score = min(score, 0.0) - abs(net_r)

    return {
        "entry_mode": mode,
        "rr_ratio": rr,
        "rvol_threshold": rvol,
        "wick_ratio_min": wick,
        "lookback_sr_1h": lb_sr,
        "zone_tol_atr": zone_tol,
        "use_macro_trend": macro,
        "trades": trades,
        "win_rate": wr_pct,
        "profit_factor": pf,
        "net_r": net_r,
        "return_pct": ret_pct,
        "max_drawdown_pct": max_dd,
        "sharpe_ratio": metrics.get("sharpe_ratio", 0.0),
        "sortino_ratio": metrics.get("sortino_ratio", 0.0),
        "avg_duration": metrics.get("avg_duration", 0.0),
        "score": round(score, 3)
    }


def optimize_symbol(
    symbol: str = "GOLD",
    bars: int = 120000,
    csv_path: Optional[str] = None,
    market: str = "metals",
    data_tz: str = "utc",
    quick: bool = False,
    workers: int = 4,
    min_trades: int = 8,
    capital: float = 1000.0,
    risk: float = 0.01,
    output_dir: str = "results"
) -> Dict[str, Any]:
    print("\n" + "=" * 70)
    print(f"🏛️ INICIANDO OPTIMIZACIÓN VSA-ABSORPTION 151: {symbol.upper()}")
    print(f"   Muestra: {bars:,} barras 1M | Mercado: {market} | TZ: {data_tz.upper()}")
    print(f"   Modo: {'RÁPIDO (Quick Grid)' if quick else 'EXHAUSTIVO (Full Grid)'} | Procesos: {workers}")
    print("=" * 70)

    # 1. Cargar datos M1
    df_1m = load_historical_1m(symbol=symbol, csv_path=csv_path, max_bars=bars)
    if df_1m is None or len(df_1m) == 0:
        print(f"[Error] No se pudieron cargar datos para {symbol}.")
        return {}

    # 2. Precomputar datasets Multi-TF una sola vez para máxima eficiencia
    print("\n[Preproceso] Generando temporalidades 5M y 1H con indicadores multi-TF...")
    df_1h, df_5m, df_1m = prepare_vsa_dataset(df_1m, lookback_sr_1h=8, verbose=False)
    print(f"[Preproceso] ✓ Datasets generados: 1M={len(df_1m):,} | 5M={len(df_5m):,} | 1H={len(df_1h):,}")

    # 3. Definir rejilla paramétrica
    if quick:
        grid_mode = ["limit", "market"]
        grid_rr = [1.5, 1.8, 2.0, 2.5]
        grid_rvol = [1.4, 1.6]
        grid_wick = [0.35, 0.45]
        grid_lb_sr = [6, 10]
        grid_zone_tol = [0.5, 0.7]
        grid_macro = [True]
    else:
        grid_mode = ["limit", "market"]
        grid_rr = [1.3, 1.5, 1.8, 2.0, 2.5]
        grid_rvol = [1.3, 1.5, 1.8]
        grid_wick = [0.35, 0.40, 0.50]
        grid_lb_sr = [5, 8, 12]
        grid_zone_tol = [0.4, 0.6, 0.8]
        grid_macro = [True, False]

    combinations = list(itertools.product(
        grid_mode,
        grid_rr,
        grid_rvol,
        grid_wick,
        grid_lb_sr,
        grid_zone_tol,
        grid_macro
    ))

    total_combs = len(combinations)
    print(f"\n[Optimizador] Evaluando {total_combs} combinaciones paramétricas con {workers} núcleos...")
    start_t = time.time()

    # 4. Ejecución en paralelo
    pool = multiprocessing.Pool(
        processes=workers,
        initializer=_worker_init,
        initargs=(df_1m, df_5m, df_1h, symbol, market, data_tz, capital, risk, min_trades)
    )

    try:
        results = pool.map(_eval_combination, combinations)
    finally:
        pool.close()
        pool.join()

    elapsed = time.time() - start_t
    print(f"[Optimizador] ✓ Evaluación completada en {elapsed:.1f} segundos ({total_combs/elapsed:.1f} tests/seg).")

    # 5. Filtrar y ordenar resultados
    df_results = pd.DataFrame(results)
    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
    csv_out = os.path.join(output_dir, f"optimization_vsa_{sym_clean}.csv")
    df_results = df_results.sort_values(by=["score", "profit_factor", "net_r"], ascending=False)
    df_results.to_csv(csv_out, index=False)
    print(f"[Auditoría] ✓ Tabla completa de optimización guardada en: {csv_out}")

    # Separar resultados con significancia estadística
    valid_results = df_results[df_results["trades"] >= min_trades]
    if len(valid_results) == 0:
        print(f"\n[Aviso] Ninguna configuración alcanzó el umbral de {min_trades} trades. Mostrando mejores por score:")
        top_candidates = df_results.head(10)
    else:
        top_candidates = valid_results.head(10)

    # 6. Tabla de Líderes
    print("\n" + "=" * 110)
    print(f"🏆 TOP MEJORES CONFIGURACIONES VSA-ABSORPTION 151 — {sym_clean}")
    print("=" * 110)
    hdr = f"{'Rank':<4} | {'Modo':<6} | {'R:R':<4} | {'RVol':<4} | {'Wick':<4} | {'LB1H':<4} | {'ZTol':<4} | {'Macro':<5} | {'Trades':<6} | {'WR%':<6} | {'PF':<5} | {'Net R':<6} | {'MaxDD%':<6} | {'Score':<6}"
    print(hdr)
    print("-" * 110)
    for rank, (_, r) in enumerate(top_candidates.iterrows(), 1):
        line = (
            f"#{rank:<3} | "
            f"{r['entry_mode'].upper():<6} | "
            f"1:{r['rr_ratio']:<2.1f} | "
            f"{r['rvol_threshold']:<4.1f} | "
            f"{r['wick_ratio_min']:<4.2f} | "
            f"{int(r['lookback_sr_1h']):<4} | "
            f"{r['zone_tol_atr']:<4.1f} | "
            f"{'SI' if r['use_macro_trend'] else 'NO':<5} | "
            f"{int(r['trades']):<6} | "
            f"{r['win_rate']:<5.1f}% | "
            f"{r['profit_factor']:<5.2f} | "
            f"{r['net_r']:<+6.2f} | "
            f"{r['max_drawdown_pct']:<5.1f}% | "
            f"{r['score']:<6.2f}"
        )
        print(line)
    print("=" * 110)

    best = top_candidates.iloc[0].to_dict()

    # 7. Generar archivo JSON de configuración óptima
    out_config = {
        "strategy": "VSA-ABSORPTION-151",
        "symbol": sym_clean,
        "market": market,
        "data_tz": data_tz,
        "parameters": {
            "entry_mode": best["entry_mode"],
            "rr_ratio": float(best["rr_ratio"]),
            "rvol_threshold": float(best["rvol_threshold"]),
            "wick_ratio_min": float(best["wick_ratio_min"]),
            "lookback_sr_1h": int(best["lookback_sr_1h"]),
            "zone_tol_atr": float(best["zone_tol_atr"]),
            "use_macro_trend": bool(best["use_macro_trend"]),
            "max_pending_wait_m1": 8,
            "choch_lookback_1m": 15,
            "cooldown_bars_1m": 20,
            "risk_pct": risk
        },
        "performance": {
            "total_trades": int(best["trades"]),
            "win_rate": float(best["win_rate"]),
            "profit_factor": float(best["profit_factor"]),
            "net_r": float(best["net_r"]),
            "return_pct": float(best["return_pct"]),
            "max_drawdown_pct": float(best["max_drawdown_pct"]),
            "sharpe_ratio": float(best.get("sharpe_ratio", 0.0)),
            "sortino_ratio": float(best.get("sortino_ratio", 0.0)),
            "avg_duration_min": float(best["avg_duration"]),
            "score": float(best["score"]),
            "bars_evaluated": bars
        },
        "optimized_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    config_filename = f"config_vsa_{sym_clean}.json"
    with open(config_filename, "w", encoding="utf-8") as f:
        json.dump(out_config, f, indent=2)

    # Guardar alias si aplica para compatibilidad
    alias_map = {
        "GOLD": "config_vsa_XAUUSD.json",
        "XAUUSD": "config_vsa_GOLD.json",
        "USNDAQ100": "config_vsa_USA100.json",
        "USA100": "config_vsa_USNDAQ100.json",
    }
    if sym_clean in alias_map:
        with open(alias_map[sym_clean], "w", encoding="utf-8") as f:
            json.dump(out_config, f, indent=2)

    print(f"\n✓ Configuración óptima guardada con éxito en: {config_filename}")
    if sym_clean in alias_map:
        print(f"✓ Alias generado: {alias_map[sym_clean]}")

    return out_config


def main():
    parser = argparse.ArgumentParser(description="🏛️ Optimizador Cuantitativo Multi-Proceso: VSA-ABSORPTION 151")
    parser.add_argument("--symbol", type=str, default="GOLD", help="Símbolo a optimizar (ej. GOLD, USNDAQ100, EURUSD)")
    parser.add_argument("--csv", type=str, default=None, help="Ruta opcional directa al archivo CSV")
    parser.add_argument("--bars", type=int, default=120000, help="Número de barras de 1M (default: 120,000)")
    parser.add_argument("--market", type=str, default="metals", choices=["metals", "us_indices", "eu_indices", "forex", "crypto"], help="Tipo de mercado")
    parser.add_argument("--data-tz", type=str, default="utc", choices=["utc", "gmt-6"], help="Zona horaria del dataset CSV (default: utc)")
    parser.add_argument("--quick", action="store_true", help="Modo rápido (cuadrícula optimizada de alta probabilidad)")
    parser.add_argument("--workers", type=int, default=4, help="Número de núcleos / procesos paralelos (default: 4)")
    parser.add_argument("--min-trades", type=int, default=8, help="Mínimo de trades para validar la significancia estadística")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial en USD")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (0.01 = 1%%)")
    parser.add_argument("--output-dir", type=str, default="results", help="Directorio de resultados")
    args = parser.parse_args()

    optimize_symbol(
        symbol=args.symbol,
        bars=args.bars,
        csv_path=args.csv,
        market=args.market,
        data_tz=args.data_tz,
        quick=args.quick,
        workers=args.workers,
        min_trades=args.min_trades,
        capital=args.capital,
        risk=args.risk,
        output_dir=args.output_dir
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
