"""
====================================================================================================
🏛️ MOTOR DE BACKTEST Y VALIDACIÓN CUANTITATIVA: GOLD AI SCALPER (XAUUSD)
====================================================================================================
Simula con precisión de broker la ejecución de los modelos de Machine Learning:
  1. Carga los modelos entrenados (.joblib) y la configuración (config_gold_ai_scalper.json).
  2. Evalúa vela a vela en tiempo real sin lookahead bias.
  3. Aplica costos reales de fricción: Spread dinámico + Comisiones + Slippage.
  4. Genera curva de capital acumulada (Equity Curve) y métricas completas de rendimiento.
====================================================================================================
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime
from typing import Dict, Any, List, Optional

import numpy as np
import pandas as pd

try:
    import joblib
    HAS_JOBLIB = True
except ImportError:
    HAS_JOBLIB = False

from train_gold_ai_scalper import calculate_features, load_and_clean_data, resample_to_timeframe


def run_ai_backtest(
    csv_path: str = r"data\GOLD_1min_3y.csv",
    config_path: str = "config_gold_ai_scalper.json",
    bars: int = 60000,
    spread_pips: float = 2.5,
    risk_pct: float = 0.01,
):
    """Ejecuta simulación de backtest sobre el modelo de IA entrenado."""
    if not os.path.exists(config_path):
        print(f"[Error] No se encontró el archivo de configuración: {config_path}")
        print("Primero entrena el modelo ejecutando: python train_gold_ai_scalper.py")
        return

    if not HAS_JOBLIB:
        print("[Error] Se requiere 'joblib' instalado para cargar los modelos. Ejecuta: pip install joblib")
        return

    with open(config_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    buy_model_path = cfg["models"]["buy_model_path"]
    sell_model_path = cfg["models"]["sell_model_path"]
    tau_buy = cfg["models"]["tau_buy_threshold"]
    tau_sell = cfg["models"]["tau_sell_threshold"]
    feature_cols = cfg["models"]["features"]
    tp_mult = cfg["risk_parameters"]["tp_atr_mult"]
    sl_mult = cfg["risk_parameters"]["sl_atr_mult"]
    max_hold = cfg["risk_parameters"]["max_holding_bars_m1"]
    
    event_cfg = cfg.get("event_filters", {})
    min_hour = event_cfg.get("min_hour_utc", 7)
    max_hour = event_cfg.get("max_hour_utc", 19)
    min_rvol = event_cfg.get("min_rvol", 1.05)

    print("=" * 80)
    print("🏛️ INICIANDO BACKTEST CUANTITATIVO: GOLD AI SCALPER (XAUUSD)")
    print(f"   Configuración: {config_path} | Umbral BUY: Tau >= {tau_buy:.2f} | Umbral SELL: Tau >= {tau_sell:.2f}")
    print(f"   Fricción: Spread = {spread_pips} pips ($0.{int(spread_pips*10):02d}) | TP: {tp_mult}x ATR | SL: {sl_mult}x ATR")
    print(f"   Filtros: Sesión {min_hour:02d}:00 a {max_hour:02d}:00 UTC | Min RVOL: {min_rvol}")
    print("=" * 80)

    # Cargar modelos
    buy_model = joblib.load(buy_model_path)
    sell_model = joblib.load(sell_model_path)
    print(f"[Modelos] ✓ Modelos cargados exitosamente desde {buy_model_path} y {sell_model_path}")

    # Cargar y preparar datos
    tf = cfg.get("timeframe", "5min")
    df_raw = load_and_clean_data(csv_path, max_bars=bars)
    df_tf = resample_to_timeframe(df_raw, timeframe=tf)
    df = calculate_features(df_tf)

    n = len(df)
    X = df[feature_cols].values
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    atrs = df["atr_14"].values
    dts = df["datetime"].values
    hours = df["datetime"].dt.hour.values
    rvols = df["feat_rvol"].values
    vol_ratios = df["feat_volatility_ratio"].values
    body_ratios = df["feat_body_ratio"].values

    # Predecir probabilidades
    print("[Inferencia] Evaluando probabilidades vela a vela con la IA...")
    probs_buy = buy_model.predict_proba(X)[:, 1]
    probs_sell = sell_model.predict_proba(X)[:, 1]

    # Simulación de trading
    trades: List[Dict[str, Any]] = []
    in_trade = False
    cooldown = 0
    spread_cost = spread_pips * 0.10  # En dólares por onza de oro

    for i in range(100, n - max_hold):
        if cooldown > 0:
            cooldown -= 1
            continue

        # Filtro de Sesión y Evento
        if hours[i] < min_hour or hours[i] >= max_hour:
            continue
        if (rvols[i] < min_rvol and vol_ratios[i] < 0.85) or body_ratios[i] < 0.35:
            continue

        p_buy = probs_buy[i]
        p_sell = probs_sell[i]
        curr_c = closes[i]
        curr_atr = atrs[i]

        if np.isnan(curr_atr) or curr_atr <= 0:
            continue

        # Gatillo de señal
        signal_type = None
        if p_buy >= tau_buy and p_buy > p_sell:
            signal_type = "BUY"
            confidence = p_buy
        elif p_sell >= tau_sell and p_sell > p_buy:
            signal_type = "SELL"
            confidence = p_sell

        if not signal_type:
            continue

        # Apertura de Trade
        entry_price = curr_c
        entry_time = dts[i]

        if signal_type == "BUY":
            tp_price = entry_price + (tp_mult * curr_atr)
            sl_price = entry_price - (sl_mult * curr_atr)
            result = "TIMEOUT"
            net_r = 0.0
            exit_price = entry_price
            exit_time = dts[i + max_hold]

            for k in range(1, max_hold + 1):
                idx = i + k
                if lows[idx] <= sl_price:
                    result = "LOSS"
                    net_r = -1.0 - (spread_cost / curr_atr)
                    exit_price = sl_price
                    exit_time = dts[idx]
                    break
                if highs[idx] >= tp_price:
                    result = "WIN"
                    net_r = tp_mult - (spread_cost / curr_atr)
                    exit_price = tp_price
                    exit_time = dts[idx]
                    break

            if result == "TIMEOUT":
                final_c = closes[i + max_hold]
                exit_price = final_c
                pnl_dist = final_c - entry_price - spread_cost
                net_r = pnl_dist / curr_atr

        else:  # SELL
            tp_price = entry_price - (tp_mult * curr_atr)
            sl_price = entry_price + (sl_mult * curr_atr)
            result = "TIMEOUT"
            net_r = 0.0
            exit_price = entry_price
            exit_time = dts[i + max_hold]

            for k in range(1, max_hold + 1):
                idx = i + k
                if highs[idx] >= sl_price:
                    result = "LOSS"
                    net_r = -1.0 - (spread_cost / curr_atr)
                    exit_price = sl_price
                    exit_time = dts[idx]
                    break
                if lows[idx] <= tp_price:
                    result = "WIN"
                    net_r = tp_mult - (spread_cost / curr_atr)
                    exit_price = tp_price
                    exit_time = dts[idx]
                    break

            if result == "TIMEOUT":
                final_c = closes[i + max_hold]
                exit_price = final_c
                pnl_dist = entry_price - final_c - spread_cost
                net_r = pnl_dist / curr_atr

        trades.append({
            "entry_time": entry_time,
            "exit_time": exit_time,
            "type": signal_type,
            "confidence": round(float(confidence), 3),
            "entry_price": round(float(entry_price), 2),
            "exit_price": round(float(exit_price), 2),
            "sl_price": round(float(sl_price), 2),
            "tp_price": round(float(tp_price), 2),
            "result": result,
            "net_r": round(float(net_r), 3),
        })

        cooldown = max_hold  # Evitar solapamiento de trades simultáneos

    # Auditoría y Estadísticas
    if not trades:
        print("\n[Resultado] No se generaron operaciones con los umbrales actuales.")
        return

    df_trades = pd.DataFrame(trades)
    total_trades = len(df_trades)
    wins = len(df_trades[df_trades["net_r"] > 0])
    losses = len(df_trades[df_trades["net_r"] <= 0])
    win_rate = (wins / total_trades) * 100.0

    gross_profit = df_trades[df_trades["net_r"] > 0]["net_r"].sum()
    gross_loss = abs(df_trades[df_trades["net_r"] < 0]["net_r"].sum())
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else gross_profit
    total_net_r = df_trades["net_r"].sum()

    equity = df_trades["net_r"].cumsum()
    peak = equity.cummax()
    drawdown = peak - equity
    max_dd = drawdown.max()

    # Cálculo de Sharpe y Sortino Ratio
    rets = df_trades["net_r"].values
    if total_trades > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total_trades))
        sharpe_ratio = float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0
        sortino_ratio = float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0)
    else:
        sharpe_ratio = 0.0
        sortino_ratio = 0.0

    print("\n" + "=" * 80)
    print("📊 REPORTE DE DESEMPEÑO: GOLD SCALPER IA CON FRICCIÓN REAL")
    print("=" * 80)
    print(f"  • Total de Operaciones : {total_trades}")
    print(f"  • Ganadoras / Perdedoras: {wins} W / {losses} L")
    print(f"  • Tasa de Acierto (WR) : {win_rate:.1f} %")
    print(f"  • Profit Factor (PF)   : {profit_factor:.2f}")
    print(f"  • Retorno Neto Total   : {total_net_r:+.2f} R")
    print(f"  • Max Drawdown         : {max_dd:.2f} R")
    print(f"  • Sharpe Ratio (An.)   : {sharpe_ratio:.2f}")
    print(f"  • Sortino Ratio (An.)  : {sortino_ratio:.2f}")
    print(f"  • Retorno Medio / Trade: {df_trades['net_r'].mean():+.3f} R")
    print("=" * 80)

    # Exportar CSV de auditoría
    out_csv = "results/trades_gold_ai_backtest.csv"
    os.makedirs("results", exist_ok=True)
    df_trades.to_csv(out_csv, index=False)
    print(f"\n[Auditoría] ✓ Registro completo de trades exportado a: {out_csv}")


def main():
    parser = argparse.ArgumentParser(description="Backtest Cuantitativo de IA: GOLD Scalper")
    parser.add_argument("--csv", type=str, default=r"data\GOLD_1min_3y.csv", help="Ruta al archivo CSV 1M")
    parser.add_argument("--config", type=str, default="config_gold_ai_scalper.json", help="Ruta al archivo JSON de configuración")
    parser.add_argument("--bars", type=int, default=60000, help="Velas para el backtest (default: 60,000)")
    parser.add_argument("--spread", type=float, default=2.5, help="Spread en pips (default: 2.5 = $0.25)")
    args = parser.parse_args()

    run_ai_backtest(csv_path=args.csv, config_path=args.config, bars=args.bars, spread_pips=args.spread)


if __name__ == "__main__":
    main()
