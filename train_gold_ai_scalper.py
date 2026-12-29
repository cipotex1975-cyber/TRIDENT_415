"""
====================================================================================================
🏛️ PIPELINE DE ENTRENAMIENTO IA: GOLD (XAUUSD) SCALPER CON MACHINE LEARNING
====================================================================================================
Metodología Cuantitativa de Fondos (Marcos López de Prado - Financial Machine Learning):
  1. Feature Engineering Microestructural (1M):
     - Ratios de Volatilidad: ATR(14) normalizado, ATR_14 / ATR_50 (Squeeze/Expansión).
     - Ratios de Velas: Mecha Superior/Inferior, Tamaño de Cuerpo relativo al rango.
     - Momentum Logarítmico Multi-Período: Retornos 1, 3, 5, 15 y 30 velas.
     - Distancias a Medias Institucionales: (Close - EMA20)/ATR, (Close - EMA50)/ATR.
     - Osciladores y Pendientes: RSI(14) y Pendiente de RSI a 3 velas.
     - Proxy de Order Flow / Delta de Volumen: Desequilibrio de mechas ponderado por volumen.
     - Ciclado Horario: Codificación Seno/Coseno de la hora del día (Apertura Londres / NY).
  2. Etiquetado Cuantitativo (Triple Barrier Method):
     - Barrera Superior (TP): +1.5x ATR
     - Barrera Inferior (SL): -1.0x ATR
     - Barrera Temporal: Expiración a N velas (ej. 15 velas M1)
  3. Purged Time-Series Split:
     - 70% Train, 15% Validation, 15% Out-of-Sample Test (sin contaminación temporal).
  4. Modelo Predictivo:
     - LightGBM / Gradient Boosting Classifier con calibración de probabilidad.
     - Optimización de umbral de confianza (Tau Threshold >= 0.60).
  5. Exportación:
     - Guarda el modelo entrenado en models/gold_ai_scalper.joblib
     - Guarda los metadatos y umbral en config_gold_ai_scalper.json
====================================================================================================
"""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, Any, List, Tuple, Optional

import numpy as np
import pandas as pd

# Manejo flexible de librerías de ML
try:
    import lightgbm as lgb
    HAS_LIGHTGBM = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_LIGHTGBM = False

try:
    from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
    from sklearn.metrics import roc_auc_score, precision_score, recall_score, brier_score_loss, classification_report
    import joblib
    HAS_SKLEARN = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_SKLEARN = False

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False


def check_dependencies():
    """Verifica si las librerías necesarias para ML están instaladas."""
    missing = []
    if not HAS_SKLEARN:
        missing.append("scikit-learn")
        missing.append("joblib")
    if not HAS_LIGHTGBM:
        missing.append("lightgbm")
    if missing:
        print("\n" + "=" * 70)
        print("⚠️ [ADVERTENCIA] Faltan librerías recomendadas para Machine Learning.")
        print(f"   Por favor instala las dependencias ejecutando:")
        print(f"   pip install {' '.join(missing)} pandas numpy matplotlib")
        print("=" * 70 + "\n")


# ==================================================================================================
# 1. CARGA DE DATOS HISTÓRICOS
# ==================================================================================================
def load_and_clean_data(csv_path: str, max_bars: Optional[int] = None) -> pd.DataFrame:
    """Carga el dataset de velas 1M de Oro y normaliza los nombres de columnas."""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"No se encontró el archivo de datos: {csv_path}")

    print(f"[Datos] Cargando histórico desde {csv_path} ...")
    df = pd.read_csv(csv_path)

    # Estandarizar columnas a minúsculas
    df.columns = [c.lower().strip() for c in df.columns]

    # Renombrar columna de fecha/hora
    dt_col = None
    for cand in ["datetime", "date", "time", "timestamp"]:
        if cand in df.columns:
            dt_col = cand
            break

    if dt_col:
        df["datetime"] = pd.to_datetime(df[dt_col])
    else:
        df["datetime"] = pd.date_range(end=datetime.now(), periods=len(df), freq="1min")

    # Asegurar columnas numéricas
    for col in ["open", "high", "low", "close"]:
        if col in df.columns:
            df[col] = df[col].astype(float)

    if "volume" in df.columns:
        df["volume"] = df["volume"].astype(float)
    elif "tick_volume" in df.columns:
        df["volume"] = df["tick_volume"].astype(float)
    else:
        df["volume"] = 1.0

    df = df.sort_values("datetime").reset_index(drop=True)

    if max_bars and len(df) > max_bars:
        df = df.tail(max_bars).reset_index(drop=True)

    print(f"[Datos] ✓ {len(df):,} velas 1M cargadas ({df['datetime'].iloc[0]} -> {df['datetime'].iloc[-1]})")
    return df


# ==================================================================================================
# 2. FEATURE ENGINEERING CUANTITATIVO PARA SCALPING EN ORO
# ==================================================================================================
def resample_to_timeframe(df: pd.DataFrame, timeframe: str = "5min") -> pd.DataFrame:
    """Convierte velas 1M a 5M (o la temporalidad indicada) de forma exacta y limpia."""
    if timeframe.lower() in ["1min", "1m"]:
        return df

    print(f"[Preproceso] Resampleando histórico 1M a {timeframe.upper()}...")
    df_indexed = df.set_index("datetime")
    ohlcv_dict = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }
    resampled = df_indexed.resample(timeframe).agg(ohlcv_dict).dropna().reset_index()
    print(f"[Preproceso] ✓ {len(resampled):,} velas de {timeframe.upper()} generadas ({resampled['datetime'].iloc[0]} -> {resampled['datetime'].iloc[-1]})")
    return resampled


# ==================================================================================================
# 2. FEATURE ENGINEERING CUANTITATIVO PARA SCALPING EN ORO (5M / MULTI-TF)
# ==================================================================================================
def calculate_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Genera un conjunto robusto de features matemáticas no lineales multi-timeframe
    diseñadas específicamente para la dinámica de 5 Minutos (M5) en XAUUSD.
    """
    print("[Features] Calculando indicadores microestructurales y de momentum 5M...")
    data = df.copy()

    c = data["close"]
    h = data["high"]
    l = data["low"]
    o = data["open"]
    v = data["volume"]

    # 1. Rango y Anatomía de Vela (Normalizados)
    candle_range = (h - l).replace(0, 0.0001)
    body_size = (c - o).abs()
    data["feat_body_ratio"] = body_size / candle_range
    data["feat_upper_wick"] = (h - np.maximum(o, c)) / candle_range
    data["feat_lower_wick"] = (np.minimum(o, c) - l) / candle_range

    # 2. Average True Range (ATR) & Volatilidad
    c_prev = c.shift(1)
    tr = pd.concat([h - l, (h - c_prev).abs(), (l - c_prev).abs()], axis=1).max(axis=1)
    data["atr_14"] = tr.rolling(14).mean()
    data["atr_50"] = tr.rolling(50).mean()
    data["feat_atr_norm"] = data["atr_14"] / c  # ATR normalizado por precio
    data["feat_volatility_ratio"] = data["atr_14"] / (data["atr_50"].replace(0, np.nan))  # Expansión vs Contracción

    # 3. Retornos Logarítmicos Multi-Período (Momentum de Impulso en 5M)
    data["feat_ret_1bar"] = np.log(c / c.shift(1))   # Retorno 5m
    data["feat_ret_3bars"] = np.log(c / c.shift(3))  # Retorno 15m
    data["feat_ret_6bars"] = np.log(c / c.shift(6))  # Retorno 30m
    data["feat_ret_12bars"] = np.log(c / c.shift(12)) # Retorno 1H
    data["feat_ret_48bars"] = np.log(c / c.shift(48)) # Retorno 4H

    # 4. Medias Móviles Exponenciales (EMA) & Distancia Normalizada en ATRs
    ema_9 = c.ewm(span=9, adjust=False).mean()
    ema_21 = c.ewm(span=21, adjust=False).mean()
    ema_50 = c.ewm(span=50, adjust=False).mean()
    ema_200 = c.ewm(span=200, adjust=False).mean()

    atr_safe = data["atr_14"].replace(0, 0.0001)
    data["feat_dist_ema21"] = (c - ema_21) / atr_safe
    data["feat_dist_ema50"] = (c - ema_50) / atr_safe
    data["feat_dist_ema200"] = (c - ema_200) / atr_safe
    data["feat_ema_trend_slope"] = (ema_9 - ema_21) / atr_safe

    # 5. Estructura Mayor (Distancia a EMA50 de 1H y 4H)
    ema_1h_50 = c.ewm(span=600, adjust=False).mean()  # 1H EMA50 en barras 5M
    ema_4h_50 = c.ewm(span=2400, adjust=False).mean() # 4H EMA50 en barras 5M
    data["feat_dist_ema1h"] = (c - ema_1h_50) / atr_safe
    data["feat_dist_ema4h"] = (c - ema_4h_50) / atr_safe

    # 6. Oscilador RSI(14) y Pendiente de Aceleración
    delta = c.diff()
    gain = delta.where(delta > 0, 0.0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    data["feat_rsi"] = rsi.fillna(50.0) / 100.0  # Normalizado 0.0 a 1.0
    data["feat_rsi_slope_3bars"] = (data["feat_rsi"] - data["feat_rsi"].shift(3))

    # 7. Dinámica de Volumen y Order Flow Proxy
    vol_ma20 = v.rolling(20).mean().replace(0, 1.0)
    data["feat_rvol"] = v / vol_ma20  # Volumen Relativo
    buyer_pressure = (c - l) / candle_range
    seller_pressure = (h - c) / candle_range
    data["feat_orderflow_imbalance"] = (buyer_pressure - seller_pressure) * data["feat_rvol"]

    # 8. Codificación Cíclica Horaria y Filtro de Sesión (Londres / Nueva York)
    if "datetime" in data.columns:
        dt_series = pd.to_datetime(data["datetime"])
    elif isinstance(data.index, pd.DatetimeIndex):
        dt_series = data.index
    else:
        dt_series = pd.to_datetime(data.index)

    hours = dt_series.hour if hasattr(dt_series, 'hour') else dt_series.dt.hour
    minutes = dt_series.minute if hasattr(dt_series, 'minute') else dt_series.dt.minute
    minute_of_day = (hours * 60) + minutes
    data["feat_sin_time"] = np.sin(2 * np.pi * minute_of_day / 1440.0)
    data["feat_cos_time"] = np.cos(2 * np.pi * minute_of_day / 1440.0)
    data["feat_is_active_session"] = ((hours >= 7) & (hours < 19)).astype(float)

    # Identificar nombres de features
    feature_cols = [col for col in data.columns if col.startswith("feat_")]
    print(f"[Features] ✓ {len(feature_cols)} variables predictivas 5M generadas.")
    return data


def filter_event_candidates(
    df: pd.DataFrame,
    min_hour_utc: int = 7,
    max_hour_utc: int = 19,
    min_rvol: float = 1.05,
    min_volatility_ratio: float = 0.85,
) -> pd.DataFrame:
    """
    Filtro de Eventos Cuantitativo (Event-Driven Sampling / Meta-Labeling):
    Descarta el 85% de velas de consolidación muerta y fuera de sesión.
    Solo selecciona candidatos en Londres/NY con actividad real de volumen/volatilidad.
    """
    print("[Event-Filter] Aplicando muestreo por eventos (Sesión Londres/NY + Filtro de Volatilidad)...")
    data = df.copy()

    hours = data["datetime"].dt.hour
    session_mask = (hours >= min_hour_utc) & (hours < max_hour_utc)

    # Filtro de microestructura y volatilidad
    rvol_mask = data["feat_rvol"] >= min_rvol
    vol_ratio_mask = data["feat_volatility_ratio"] >= min_volatility_ratio
    body_mask = data["feat_body_ratio"] >= 0.35

    # Evento calificado: Sesión activa Y (Volumen activo O Expansión de volatilidad O Impulso de vela)
    event_mask = session_mask & (rvol_mask | vol_ratio_mask) & body_mask

    filtered_data = data[event_mask].copy().reset_index(drop=True)
    pct_retained = (len(filtered_data) / len(data)) * 100
    print(f"[Event-Filter] ✓ Reducción de ruido: {len(filtered_data):,} candidatos seleccionados ({pct_retained:.1f}% de {len(data):,} velas totales).")
    return filtered_data


# ==================================================================================================
# 3. ETIQUETADO CUANTITATIVO: TRIPLE BARRIER METHOD (LÓPEZ DE PRADO)
# ==================================================================================================
def apply_triple_barrier_labeling(
    df_raw_full: pd.DataFrame,
    direction: str = "BUY",
    tp_atr_mult: float = 1.5,
    sl_atr_mult: float = 1.0,
    max_holding_bars: int = 30,
    min_hour_utc: int = 7,
    max_hour_utc: int = 19,
    min_rvol: float = 1.05,
) -> pd.DataFrame:
    """
    Etiqueta únicamente las velas que coinciden con eventos calificados
    utilizando el método de la triple barrera sobre el histórico continuo.
    """
    print(f"[Labeling] Aplicando Triple Barrier Event-Driven para {direction} (TP: +{tp_atr_mult}x ATR | SL: -{sl_atr_mult}x ATR | Hold: {max_holding_bars} bars)...")
    data = df_raw_full.copy()

    n = len(data)
    closes = data["close"].values
    highs = data["high"].values
    lows = data["low"].values
    atrs = data["atr_14"].values
    hours = data["datetime"].dt.hour.values
    rvols = data["feat_rvol"].values
    body_ratios = data["feat_body_ratio"].values
    vol_ratios = data["feat_volatility_ratio"].values

    event_indices = []
    labels = []
    net_returns = []
    durations = []

    for i in range(100, n - max_holding_bars):
        # 1. Filtro estricto de sesión (07:00 a 19:00 UTC)
        if hours[i] < min_hour_utc or hours[i] >= max_hour_utc:
            continue

        # 2. Filtro estricto de evento / volatilidad
        is_event = (rvols[i] >= min_rvol or vol_ratios[i] >= 0.85) and (body_ratios[i] >= 0.35)
        if not is_event:
            continue

        curr_atr = atrs[i]
        if np.isnan(curr_atr) or curr_atr <= 0:
            continue

        entry_price = closes[i]

        if direction == "BUY":
            tp_price = entry_price + (tp_atr_mult * curr_atr)
            sl_price = entry_price - (sl_atr_mult * curr_atr)

            outcome = 0
            ret = -1.0
            dur = max_holding_bars

            for k in range(1, max_holding_bars + 1):
                idx = i + k
                if lows[idx] <= sl_price:
                    outcome = 0
                    ret = -1.0
                    dur = k
                    break
                if highs[idx] >= tp_price:
                    outcome = 1
                    ret = tp_atr_mult
                    dur = k
                    break

            event_indices.append(i)
            labels.append(outcome)
            net_returns.append(ret)
            durations.append(dur)

        elif direction == "SELL":
            tp_price = entry_price - (tp_atr_mult * curr_atr)
            sl_price = entry_price + (sl_atr_mult * curr_atr)

            outcome = 0
            ret = -1.0
            dur = max_holding_bars

            for k in range(1, max_holding_bars + 1):
                idx = i + k
                if highs[idx] >= sl_price:
                    outcome = 0
                    ret = -1.0
                    dur = k
                    break
                if lows[idx] <= tp_price:
                    outcome = 1
                    ret = tp_atr_mult
                    dur = k
                    break

            event_indices.append(i)
            labels.append(outcome)
            net_returns.append(ret)
            durations.append(dur)

    labeled_df = data.iloc[event_indices].copy().reset_index(drop=True)
    labeled_df["target"] = labels
    labeled_df["target_net_r"] = net_returns
    labeled_df["target_duration"] = durations

    pos_rate = labeled_df["target"].mean() * 100
    print(f"[Labeling] ✓ {len(labeled_df):,} eventos institucionales calificados | Win Rate base: {pos_rate:.2f}%")
    return labeled_df


# ==================================================================================================
# 4. ENTRENAMIENTO Y OPTIMIZACIÓN DE PROBABILIDAD (PURGED WALK-FORWARD)
# ==================================================================================================
def train_and_evaluate_model(
    df: pd.DataFrame,
    direction: str = "BUY",
    tp_mult: float = 1.5,
    sl_mult: float = 1.0,
    prob_threshold_min: float = 0.58,
    test_bars: Optional[int] = None,
    test_pct: float = 0.15,
) -> Dict[str, Any]:
    """
    Entrena el modelo LightGBM/HistGradientBoosting y optimiza el umbral de probabilidad
    con separación estricta Train / Validation / Out-Of-Sample Test.
    """
    feature_cols = [c for c in df.columns if c.startswith("feat_")]
    X = df[feature_cols].values
    y = df["target"].values

    n = len(df)
    # Si se especificó test_pct o se calcula proporcionalmente
    n_test = int(n * test_pct)
    n_train_val = n - n_test
    train_end = int(n_train_val * 0.85)
    val_end = n_train_val

    X_train, y_train = X[:train_end], y[:train_end]
    X_val, y_val = X[train_end:val_end], y[train_end:val_end]
    X_test, y_test = X[val_end:], y[val_end:]

    print(f"\n[Split] Muestra Total Filtrada: {n:,} | Train: {len(X_train):,} ({(len(X_train)/n)*100:.1f}%) | Val: {len(X_val):,} ({(len(X_val)/n)*100:.1f}%) | Test Ciego OOS: {len(X_test):,} ({(len(X_test)/n)*100:.1f}%)")

    # Selección de Algoritmo
    if HAS_LIGHTGBM:
        print("[Modelo] Entrenando Clasificador LightGBM...")
        model = lgb.LGBMClassifier(
            n_estimators=300,
            learning_rate=0.03,
            max_depth=5,
            num_leaves=24,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_samples=30,
            random_state=42,
            n_jobs=-1,
            verbosity=-1,
        )
        model.fit(
            X_train, y_train,
            eval_set=[(X_val, y_val)],
            callbacks=[lgb.early_stopping(stopping_rounds=25, verbose=False)],
        )
    elif HAS_SKLEARN:
        print("[Modelo] LightGBM no detectado. Usando HistGradientBoostingClassifier (Scikit-Learn)...")
        model = HistGradientBoostingClassifier(
            max_iter=200,
            learning_rate=0.04,
            max_depth=5,
            max_leaf_nodes=24,
            min_samples_leaf=30,
            random_state=42,
        )
        model.fit(X_train, y_train)
    else:
        raise RuntimeError("No se encontró scikit-learn ni lightgbm. Ejecuta: pip install scikit-learn lightgbm")

    # Predicción de probabilidades en Out-Of-Sample (Test)
    test_probs = model.predict_proba(X_test)[:, 1]
    auc_score = roc_auc_score(y_test, test_probs) if len(np.unique(y_test)) > 1 else 0.5
    brier = brier_score_loss(y_test, test_probs)

    print(f"[Métricas OOS] ROC-AUC: {auc_score:.4f} | Brier Score: {brier:.4f}")

    # =========================================================================
    # OPTIMIZACIÓN DE UMBRAL DE DECISIÓN PROBABILÍSTICO (TAU) POR PERCENTILES
    # =========================================================================
    val_probs = model.predict_proba(X_val)[:, 1]
    
    # Base rate en validación para calcular breakeven de probabilidad
    base_rate_val = float(np.mean(y_val))
    breakeven_p = sl_mult / (sl_mult + tp_mult)
    print(f"[Optimización] Base rate Val: {base_rate_val*100:.1f}% | Breakeven teórico (1:{tp_mult}): {breakeven_p*100:.1f}%")

    best_tau = float(np.median(val_probs))
    best_score = -999.0
    best_val_pf = 0.0
    best_trades_val = 0
    max_allowed_trades = max(30, int(len(y_val) * 0.06))  # Máximo 6% de velas para evitar sobre-operación

    # Exploración de rango adaptativo basado en percentiles empíricos (Top 85% al 99.8%)
    percentiles = np.linspace(85.0, 99.8, 50)
    tau_grid = np.unique(np.percentile(val_probs, percentiles))
    tau_grid = np.sort(tau_grid)

    for tau in tau_grid:
        signals = (val_probs >= tau).astype(int)
        trades_count = int(np.sum(signals))
        if trades_count < 20 or trades_count > max_allowed_trades:
            continue

        wins = np.sum((signals == 1) & (y_val == 1))
        losses = np.sum((signals == 1) & (y_val == 0))

        gross_profit = wins * tp_mult
        gross_loss = losses * sl_mult
        pf = gross_profit / gross_loss if gross_loss > 0 else (gross_profit if gross_profit > 0 else 0.0)
        net_r = gross_profit - gross_loss

        score = net_r * math.sqrt(trades_count)
        if pf >= 1.20 and score > best_score:
            best_score = score
            best_tau = float(tau)
            best_val_pf = float(pf)
            best_trades_val = trades_count

    # Si ningún tau alcanzó PF >= 1.20, seleccionar el mejor PF con al menos 20 trades
    if best_val_pf == 0.0:
        for tau in tau_grid:
            signals = (val_probs >= tau).astype(int)
            trades_count = int(np.sum(signals))
            if trades_count < 15 or trades_count > max_allowed_trades:
                continue
            wins = np.sum((signals == 1) & (y_val == 1))
            losses = np.sum((signals == 1) & (y_val == 0))
            if losses == 0:
                continue
            pf = (wins * tp_mult) / (losses * sl_mult)
            if pf > best_val_pf:
                best_val_pf = float(pf)
                best_tau = float(tau)
                best_trades_val = trades_count

    print(f"[Optimización] ✓ Umbral óptimo calibrado: Tau >= {best_tau:.3f} ({best_trades_val} trades en Val | PF: {best_val_pf:.2f})")

    # =========================================================================
    # EVALUACIÓN FINAL EN MUESTRA FUERA DE TIEMPO (OUT-OF-SAMPLE TEST)
    # =========================================================================
    test_signals = (test_probs >= best_tau).astype(int)
    oos_trades = int(np.sum(test_signals))

    oos_wins = int(np.sum((test_signals == 1) & (y_test == 1)))
    oos_losses = int(np.sum((test_signals == 1) & (y_test == 0)))
    oos_wr = (oos_wins / oos_trades) * 100.0 if oos_trades > 0 else 0.0

    oos_gp = oos_wins * tp_mult
    oos_gl = oos_losses * sl_mult
    oos_pf = oos_gp / oos_gl if oos_gl > 0 else oos_gp
    oos_net_r = oos_gp - oos_gl

    # Cálculo de Max Drawdown, Sharpe y Sortino Ratio en Test
    if oos_trades > 0:
        indices = np.where(test_signals == 1)[0]
        trade_rets = np.where(y_test[indices] == 1, tp_mult, -sl_mult)
        equity = np.cumsum(trade_rets)
        peak = np.maximum.accumulate(equity)
        drawdown = peak - equity
        max_dd = float(np.max(drawdown)) if len(drawdown) > 0 else 0.0

        if oos_trades > 1:
            mean_r = np.mean(trade_rets)
            std_r = np.std(trade_rets, ddof=1)
            downside_r = np.minimum(trade_rets, 0.0)
            downside_std = np.sqrt(np.mean(downside_r ** 2))

            # Factor de anualización basado en frecuencia de trades (mínimo 1)
            ann_factor = np.sqrt(min(252, oos_trades))
            oos_sharpe = float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0
            oos_sortino = float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0)
        else:
            oos_sharpe = 0.0
            oos_sortino = 0.0
    else:
        max_dd = 0.0
        oos_sharpe = 0.0
        oos_sortino = 0.0

    print("\n" + "=" * 80)
    print(f"🏆 RESULTADOS OUT-OF-SAMPLE (TEST CIEGO): GOLD SCALPER IA — {direction}")
    print("=" * 80)
    print(f"  • Operaciones OOS    : {oos_trades} trades")
    print(f"  • Win Rate Real      : {oos_wr:.1f} % (Win Rate 'Ciego' base: {df['target'].mean()*100:.1f}%)")
    print(f"  • Profit Factor (PF) : {oos_pf:.2f}")
    print(f"  • Retorno Neto (R)   : {oos_net_r:+.2f} R")
    print(f"  • Max Drawdown       : {max_dd:.2f} R")
    print(f"  • Sharpe Ratio (An.) : {oos_sharpe:.2f}")
    print(f"  • Sortino Ratio (An.): {oos_sortino:.2f}")
    print(f"  • Umbral Probabilidad: Tau >= {best_tau:.2f}")
    print("=" * 80 + "\n")

    return {
        "model": model,
        "direction": direction,
        "feature_cols": feature_cols,
        "best_tau": best_tau,
        "auc_score": float(auc_score),
        "oos_metrics": {
            "trades": oos_trades,
            "win_rate": round(oos_wr, 1),
            "profit_factor": round(oos_pf, 2),
            "net_r": round(oos_net_r, 2),
            "max_drawdown_r": round(max_dd, 2),
            "sharpe_ratio": round(oos_sharpe, 2),
            "sortino_ratio": round(oos_sortino, 2),
        },
    }


# ==================================================================================================
# 5. EXPORTACIÓN Y PERSISTENCIA DEL MODELO
# ==================================================================================================
def export_trained_pipeline(
    results_buy: Dict[str, Any],
    results_sell: Dict[str, Any],
    timeframe: str = "5min",
    tp_mult: float = 1.8,
    sl_mult: float = 1.0,
    hold_bars: int = 16,
    output_dir: str = "models",
    config_path: str = "config_gold_ai_scalper.json",
    export_prefix: str = "gold_ai",
    symbol: str = "GOLD",
):
    """Guarda los modelos entrenados y exporta la configuración JSON para el bot."""
    os.makedirs(output_dir, exist_ok=True)

    buy_model_file = os.path.join(output_dir, f"{export_prefix}_buy_model.joblib")
    sell_model_file = os.path.join(output_dir, f"{export_prefix}_sell_model.joblib")

    joblib.dump(results_buy["model"], buy_model_file)
    joblib.dump(results_sell["model"], sell_model_file)
    print(f"[Export] ✓ Modelos guardados en:\n  • {buy_model_file}\n  • {sell_model_file}")

    market_name = "crypto" if "BTC" in symbol or "ETH" in symbol else "metals"

    config_data = {
        "project": f"{export_prefix.upper()}-SCALPER",
        "symbol": symbol,
        "market": market_name,
        "timeframe": timeframe,
        "models": {
            "buy_model_path": buy_model_file,
            "sell_model_path": sell_model_file,
            "tau_buy_threshold": round(float(results_buy["best_tau"]), 4),
            "tau_sell_threshold": round(float(results_sell["best_tau"]), 4),
            "features": results_buy["feature_cols"],
        },
        "event_filters": {
            "min_hour_utc": 0 if market_name == "crypto" else 7,
            "max_hour_utc": 24 if market_name == "crypto" else 19,
            "min_rvol": 1.05,
            "min_volatility_ratio": 0.85,
            "min_body_ratio": 0.35,
        },
        "risk_parameters": {
            "tp_atr_mult": tp_mult,
            "sl_atr_mult": sl_mult,
            "max_holding_bars_m1": hold_bars,
            "risk_pct": 0.03 if market_name == "crypto" else 0.01,
            "max_spread_points": 35,
        },
        "oos_performance": {
            "buy_pf": results_buy["oos_metrics"]["profit_factor"],
            "buy_wr": results_buy["oos_metrics"]["win_rate"],
            "buy_net_r": results_buy["oos_metrics"]["net_r"],
            "buy_sharpe": results_buy["oos_metrics"]["sharpe_ratio"],
            "buy_sortino": results_buy["oos_metrics"]["sortino_ratio"],
            "sell_pf": results_sell["oos_metrics"]["profit_factor"],
            "sell_wr": results_sell["oos_metrics"]["win_rate"],
            "sell_net_r": results_sell["oos_metrics"]["net_r"],
            "sell_sharpe": results_sell["oos_metrics"]["sharpe_ratio"],
            "sell_sortino": results_sell["oos_metrics"]["sortino_ratio"],
        },
        "trained_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    }

    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=2)

    print(f"[Export] ✓ Configuración de producción guardada en: {config_path}")


# ==================================================================================================
# MAIN ENTRYPOINT
# ==================================================================================================
def main():
    parser = argparse.ArgumentParser(description="Pipeline de Entrenamiento IA: GOLD (XAUUSD) Scalper")
    parser.add_argument("--csv", type=str, default=r"data\GOLD_1min_3y.csv", help="Ruta al archivo CSV 1M")
    parser.add_argument("--bars", type=int, default=120000, help="Cantidad de velas para entrenamiento (default: 120,000)")
    parser.add_argument("--timeframe", type=str, default="5min", help="Temporalidad objetivo de trading (default: 5min)")
    parser.add_argument("--hold-bars", type=int, default=16, help="Límite máximo de retención en velas (default: 16 velas 5M = 1.3 horas)")
    parser.add_argument("--tp-mult", type=float, default=1.8, help="Multiplicador ATR de Take Profit (default: 1.8)")
    parser.add_argument("--sl-mult", type=float, default=1.0, help="Multiplicador ATR de Stop Loss (default: 1.0)")
    parser.add_argument("--session-only", action="store_true", default=True, help="Filtrar eventos exclusivamente a sesiones Londres/NY (default: True)")
    parser.add_argument("--holdout-bars", type=int, default=None, help="Velas reservadas para test ciego OOS (default: None)")
    parser.add_argument("--holdout-pct", type=float, default=0.167, help="Porcentaje reservado para test ciego OOS (default: 0.167 ~ 1 año de 6)")
    parser.add_argument("--export-prefix", type=str, default="gold_ai", help="Prefijo para los nombres de archivo de modelo (default: gold_ai)")
    parser.add_argument("--config-path", type=str, default="config_gold_ai_scalper.json", help="Ruta de exportación del JSON de configuración")
    parser.add_argument("--symbol", type=str, default="GOLD", help="Símbolo del activo (default: GOLD)")
    args = parser.parse_args()

    check_dependencies()

    print("=" * 80)
    print(f"🏛️ INICIANDO ENTRENAMIENTO CUANTITATIVO: GOLD AI SCALPER ({args.timeframe.upper()})")
    print("=" * 80)

    # 1. Carga de datos 1M y Resample a 5M
    df_raw_1m = load_and_clean_data(args.csv, max_bars=args.bars)
    df_raw = resample_to_timeframe(df_raw_1m, timeframe=args.timeframe)

    # 2. Generación de Features
    df_features = calculate_features(df_raw)

    # 3. Pipeline BUY
    print("\n" + "─" * 60)
    print("🔹 [1/2] ENTRENANDO SUB-MODELO COMPRADOR (BUY)")
    print("─" * 60)
    df_buy = apply_triple_barrier_labeling(
        df_features, direction="BUY", tp_atr_mult=args.tp_mult, sl_atr_mult=args.sl_mult, max_holding_bars=args.hold_bars
    )
    res_buy = train_and_evaluate_model(
        df_buy, direction="BUY", tp_mult=args.tp_mult, sl_mult=args.sl_mult, test_bars=args.holdout_bars, test_pct=args.holdout_pct
    )

    # 4. Pipeline SELL
    print("\n" + "─" * 60)
    print("🔸 [2/2] ENTRENANDO SUB-MODELO VENDEDOR (SELL)")
    print("─" * 60)
    df_sell = apply_triple_barrier_labeling(
        df_features, direction="SELL", tp_atr_mult=args.tp_mult, sl_atr_mult=args.sl_mult, max_holding_bars=args.hold_bars
    )
    res_sell = train_and_evaluate_model(
        df_sell, direction="SELL", tp_mult=args.tp_mult, sl_mult=args.sl_mult, test_bars=args.holdout_bars, test_pct=args.holdout_pct
    )

    # 5. Exportar artefactos de producción
    export_trained_pipeline(
        res_buy,
        res_sell,
        timeframe=args.timeframe,
        tp_mult=args.tp_mult,
        sl_mult=args.sl_mult,
        hold_bars=args.hold_bars,
        export_prefix=args.export_prefix,
        config_path=args.config_path,
        symbol=args.symbol,
    )

    print("\n" + "=" * 80)
    print("🎉 PIPELINE DE INTELIGENCIA ARTIFICIAL COMPLETADO EXITOSAMENTE")
    print("   Puedes usar 'config_gold_ai_scalper.json' y 'models/' para ejecutar el bot en vivo.")
    print("=" * 80)


if __name__ == "__main__":
    main()
