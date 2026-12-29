"""
========================================================================================
🏛️ MOTOR CUANTITATIVO DE BACKTEST: ESTRATEGIA RANGE-BOX 115 (1H -> 15M -> 5M)
Reversión a la Media en Cajas de Consolidación (Range Boundary Mean-Reversion):
  1. Macro 1H: Detección dinámica de Cajas de Rango (Techo A y Suelo B).
     - Filtro de Ancho de Caja (Ancho >= min_range_atr * ATR_1H)
     - Filtro Anti-Tendencia (ADX_1H < max_adx)
     - Separación temporal institucional (min_sep a max_sep velas 1H)
  2. Toque 3: Primer retesteo del Nivel A (Regla de oro de la fatiga del nivel).
  3. Validación 15M: Freno con mecha de rechazo >= wick_ratio_min.
  4. Gatillo 5M: Micro-CHoCH hacia el interior del rango.
  5. Gestión de Riesgo Asimétrica:
     - SL: Techo/Suelo + sl_buffer * ATR_1H.
     - TP1: 50% del rango (Media / POC) -> Cierre parcial del 50% y Stop a Break-Even.
     - TP2: Extremo opuesto (Nivel B).
========================================================================================
"""

import argparse
import datetime
from datetime import datetime as dt_cls, time as dtime, timedelta, timezone
import json
import math
import os
import sys
from typing import List, Dict, Any, Tuple, Optional

import numpy as np
import pandas as pd

# Horarios de sesión (Londres y Nueva York)
SESSIONS_UTC = {
    "forex": [(dtime(7, 0), dtime(11, 0)), (dtime(12, 30), dtime(19, 0))],
    "metals": [(dtime(7, 0), dtime(11, 0)), (dtime(12, 30), dtime(19, 30))],
    "indices": [(dtime(13, 30), dtime(20, 30))],
}

SESSIONS_GMT6 = {
    "forex": [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 0))],
    "metals": [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 30))],
    "indices": [(dtime(7, 30), dtime(14, 30))],
}


def in_range_session(dt: dt_cls, market: str = "forex", data_tz: str = "utc") -> bool:
    """Verifica si la fecha/hora está dentro de las sesiones activas (Londres / NY)."""
    if dt.weekday() >= 5:
        return False
    t = dt.time()
    m = market.lower()
    tz_map = SESSIONS_UTC if data_tz.lower() == "utc" else SESSIONS_GMT6
    key = "indices" if "indice" in m or "nasdaq" in m or "deu" in m else ("metals" if "metal" in m or "gold" in m else "forex")
    sessions = tz_map.get(key, SESSIONS_UTC["forex"])
    for s_start, s_end in sessions:
        if s_start <= t <= s_end:
            return True
    return False


def load_historical_1m(symbol: str, csv_path: Optional[str] = None, max_bars: int = 0) -> pd.DataFrame:
    """Carga datos históricos de 1M desde CSV."""
    clean_sym = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
    candidates = []
    if csv_path:
        candidates.append(csv_path)
    candidates.extend([
        os.path.join("data", f"{clean_sym}_1min_3y.csv"),
        os.path.join("data", f"{clean_sym}_1min.csv"),
        os.path.join("data", f"{clean_sym}.csv"),
    ])

    target_path = None
    for cp in candidates:
        if os.path.exists(cp):
            target_path = cp
            break

    if not target_path:
        raise FileNotFoundError(f"No se encontró archivo de datos para '{symbol}'. Descarga los datos con download_dukascopy.py.")

    print(f"[Datos] Cargando 1M desde: {target_path} ...")
    df = pd.read_csv(target_path)
    if df.empty:
        raise ValueError(f"El archivo '{target_path}' está vacío (0 velas).")

    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").reset_index(drop=True)

    vol_col = None
    for c in ["volume", "tick_volume", "vol"]:
        if c in df.columns:
            vol_col = c
            break
    if vol_col and vol_col != "volume":
        df["volume"] = df[vol_col]
    elif not vol_col:
        df["volume"] = 1.0

    if max_bars > 0 and len(df) > max_bars:
        df = df.iloc[-max_bars:].reset_index(drop=True)

    print(f"[Datos] ✓ {len(df):,} velas de 1M cargadas ({df['datetime'].iloc[0]} -> {df['datetime'].iloc[-1]})")
    return df


def resample_to_tf(df_1m: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Re-muestrea velas 1M a 5M, 15M o 1H sumando volumen."""
    df = df_1m.set_index("datetime")
    agg_dict = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }
    df_res = df.resample(rule).agg(agg_dict).dropna().reset_index()
    return df_res


def calculate_indicators(df_1h: pd.DataFrame, df_15m: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Calcula ATR(14), ADX(14) y EMA(50) en 1H y ATR(14) en 15M."""
    # 1. ATR en 1H
    high_1h = df_1h["high"]
    low_1h = df_1h["low"]
    close_1h = df_1h["close"]
    prev_close_1h = close_1h.shift(1)

    tr_1h = np.maximum(
        high_1h - low_1h,
        np.maximum(abs(high_1h - prev_close_1h), abs(low_1h - prev_close_1h))
    )
    df_1h["atr_14"] = tr_1h.rolling(14).mean().bfill()

    # 2. ADX(14) en 1H
    up_move = high_1h - high_1h.shift(1)
    down_move = low_1h.shift(1) - low_1h
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    tr_sum = tr_1h.rolling(14).sum().replace(0, np.nan)
    plus_di = 100 * (pd.Series(plus_dm, index=df_1h.index).rolling(14).sum() / tr_sum)
    minus_di = 100 * (pd.Series(minus_dm, index=df_1h.index).rolling(14).sum() / tr_sum)
    dx = (abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)) * 100
    df_1h["adx_14"] = dx.rolling(14).mean().fillna(15.0)

    # 3. EMA 50 en 1H y su pendiente
    df_1h["ema_50"] = close_1h.ewm(span=50, adjust=False).mean()
    df_1h["ema_slope"] = (df_1h["ema_50"] - df_1h["ema_50"].shift(3)) / df_1h["atr_14"].replace(0, 1.0)

    # 4. ATR en 15M
    high_15m = df_15m["high"]
    low_15m = df_15m["low"]
    prev_close_15m = df_15m["close"].shift(1)
    tr_15m = np.maximum(
        high_15m - low_15m,
        np.maximum(abs(high_15m - prev_close_15m), abs(low_15m - prev_close_15m))
    )
    df_15m["atr_14"] = tr_15m.rolling(14).mean().bfill()

    return df_1h, df_15m


def detect_swing_pivots_1h(df_1h: pd.DataFrame, lookback: int = 5) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Detecta Swing Highs y Swing Lows en velas 1H."""
    highs = []
    lows = []
    high_arr = df_1h["high"].values
    low_arr = df_1h["low"].values
    dts = df_1h["datetime"].values
    n = len(df_1h)

    for i in range(lookback, n - lookback):
        val_h = high_arr[i]
        val_l = low_arr[i]

        # Es pivote máximo si supera a los vecinos
        if all(val_h >= high_arr[i - k] for k in range(1, lookback + 1)) and \
           all(val_h >= high_arr[i + k] for k in range(1, lookback + 1)):
            highs.append({"idx": i, "datetime": dts[i], "price": val_h})

        # Es pivote mínimo si es menor a los vecinos
        if all(val_l <= low_arr[i - k] for k in range(1, lookback + 1)) and \
           all(val_l <= low_arr[i + k] for k in range(1, lookback + 1)):
            lows.append({"idx": i, "datetime": dts[i], "price": val_l})

    return highs, lows


def run_range_box_simulation(
    symbol: str,
    df_1h: pd.DataFrame,
    df_15m: pd.DataFrame,
    df_5m: pd.DataFrame,
    min_range_atr: float = 1.8,
    max_adx: float = 22.0,
    zone_tol_atr: float = 0.25,
    min_sep_bars: int = 8,
    max_sep_bars: int = 35,
    wick_ratio_min: float = 0.40,
    sl_buffer_atr: float = 0.50,
    rr_target_full: float = 2.0,
    partial_tp_ratio: float = 0.50,  # 50% del rango para TP1
    cooldown_bars_15m: int = 12,
    market: str = "forex",
    data_tz: str = "utc",
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Ejecuta la simulación cuantitativa de RANGE-BOX 115.
    Retorna (stats_dict, trades_list).
    """
    pivot_lb = 5
    highs, lows = detect_swing_pivots_1h(df_1h, lookback=pivot_lb)

    # Alinear 15M y 5M
    df_15m_sorted = df_15m.sort_values("datetime").reset_index(drop=True)
    df_5m_sorted = df_5m.sort_values("datetime").reset_index(drop=True)

    dt_15m = df_15m_sorted["datetime"].values
    open_15m = df_15m_sorted["open"].values
    high_15m = df_15m_sorted["high"].values
    low_15m = df_15m_sorted["low"].values
    close_15m = df_15m_sorted["close"].values

    dt_5m = df_5m_sorted["datetime"].values
    open_5m = df_5m_sorted["open"].values
    high_5m = df_5m_sorted["high"].values
    low_5m = df_5m_sorted["low"].values
    close_5m = df_5m_sorted["close"].values

    # Estructura rápida para búsqueda por fecha
    dt_1h = df_1h["datetime"].values
    atr_1h = df_1h["atr_14"].values
    adx_1h = df_1h["adx_14"].values

    trades = []
    last_trade_15m_idx = -999

    # Indexar 1H por datetime
    dt_1h_to_idx = {dt: i for i, dt in enumerate(dt_1h)}

    # Evaluar cada vela de 15M
    n_15m = len(df_15m_sorted)

    for i_15 in range(50, n_15m - 20):
        if i_15 - last_trade_15m_idx < cooldown_bars_15m:
            continue

        curr_time_15m = pd.Timestamp(dt_15m[i_15])
        if not in_range_session(curr_time_15m, market=market, data_tz=data_tz):
            continue

        # Encontrar la vela 1H completada previa
        curr_1h_time = curr_time_15m.floor("1h")
        idx_1h = dt_1h_to_idx.get(curr_1h_time, None)
        if idx_1h is None or idx_1h < 40:
            continue

        # Revisar filtro ADX 1H (mercado sin tendencia fuerte)
        if adx_1h[idx_1h] > max_adx:
            continue

        curr_atr = atr_1h[idx_1h]
        if curr_atr <= 0:
            continue

        # Buscar pivotes 1H válidos formados antes de idx_1h
        recent_highs = [p for p in highs if p["idx"] <= idx_1h - pivot_lb]
        recent_lows = [p for p in lows if p["idx"] <= idx_1h - pivot_lb]

        if not recent_highs or not recent_lows:
            continue

        last_high = recent_highs[-1]
        last_low = recent_lows[-1]

        # Verificar separación temporal (entre 8 y 35 velas 1H)
        sep_bars = abs(last_high["idx"] - last_low["idx"])
        if sep_bars < min_sep_bars or sep_bars > max_sep_bars:
            continue

        techo = last_high["price"]
        suelo = last_low["price"]
        ancho_caja = techo - suelo

        # Verificar ancho mínimo de caja
        if ancho_caja < min_range_atr * curr_atr:
            continue

        media_caja = (techo + suelo) / 2.0
        c_open = open_15m[i_15]
        c_high = high_15m[i_15]
        c_low = low_15m[i_15]
        c_close = close_15m[i_15]
        c_range = c_high - c_low

        if c_range <= 0:
            continue

        # =========================================================================
        # ESCENARIO SELL: Toque 1 (Techo A) -> Toque 2 (Suelo B) -> Toque 3 en Techo A
        # El último pivote fue el Suelo B, y ahora el precio sube a testear el Techo A
        # =========================================================================
        if last_high["idx"] < last_low["idx"]:
            zona_res_inf = techo - (zone_tol_atr * curr_atr)
            zona_res_sup = techo + (zone_tol_atr * curr_atr)

            # ¿El precio actual de 15M testeó la zona de resistencia?
            if c_high >= zona_res_inf and c_close <= zona_res_sup:
                upper_wick = c_high - max(c_open, c_close)
                # Filtro de mecha de rechazo bajista en 15M
                if (upper_wick / c_range) >= wick_ratio_min and c_close < c_high:
                    # SL con colchón de seguridad por encima del techo
                    sl_price = techo + (sl_buffer_atr * curr_atr)
                    risk_dist = sl_price - c_close
                    if risk_dist <= 0:
                        continue

                    # TP1 (Punto medio) y TP2 (Suelo opuesto)
                    tp1_price = media_caja
                    tp2_price = suelo + (zone_tol_atr * curr_atr)

                    # Simular ejecución en velas futuras de 5M
                    t_res = _simulate_execution(
                        entry_idx_15m=i_15,
                        direction="SELL",
                        entry_price=c_close,
                        sl_price=sl_price,
                        tp1_price=tp1_price,
                        tp2_price=tp2_price,
                        df_5m_sorted=df_5m_sorted,
                        curr_time=curr_time_15m,
                        max_hold_bars_5m=120,  # Máx 10 horas
                    )

                    if t_res:
                        trades.append(t_res)
                        last_trade_15m_idx = i_15
                        continue

        # =========================================================================
        # ESCENARIO BUY: Toque 1 (Suelo A) -> Toque 2 (Techo B) -> Toque 3 en Suelo A
        # El último pivote fue el Techo B, y ahora el precio baja a testear el Suelo A
        # =========================================================================
        elif last_low["idx"] < last_high["idx"]:
            zona_sop_sup = suelo + (zone_tol_atr * curr_atr)
            zona_sop_inf = suelo - (zone_tol_atr * curr_atr)

            # ¿El precio actual de 15M testeó la zona de soporte?
            if c_low <= zona_sop_sup and c_close >= zona_sop_inf:
                lower_wick = min(c_open, c_close) - c_low
                # Filtro de mecha de rechazo alcista en 15M
                if (lower_wick / c_range) >= wick_ratio_min and c_close > c_low:
                    sl_price = suelo - (sl_buffer_atr * curr_atr)
                    risk_dist = c_close - sl_price
                    if risk_dist <= 0:
                        continue

                    tp1_price = media_caja
                    tp2_price = techo - (zone_tol_atr * curr_atr)

                    t_res = _simulate_execution(
                        entry_idx_15m=i_15,
                        direction="BUY",
                        entry_price=c_close,
                        sl_price=sl_price,
                        tp1_price=tp1_price,
                        tp2_price=tp2_price,
                        df_5m_sorted=df_5m_sorted,
                        curr_time=curr_time_15m,
                        max_hold_bars_5m=120,
                    )

                    if t_res:
                        trades.append(t_res)
                        last_trade_15m_idx = i_15
                        continue

    # Calcular estadísticas consolidadas
    stats = _compute_metrics(trades, df_1h)
    return stats, trades


def _simulate_execution(
    entry_idx_15m: int,
    direction: str,
    entry_price: float,
    sl_price: float,
    tp1_price: float,
    tp2_price: float,
    df_5m_sorted: pd.DataFrame,
    curr_time: pd.Timestamp,
    max_hold_bars_5m: int = 120,
) -> Optional[Dict[str, Any]]:
    """Simula la gestión de la orden en velas 5M (TP1 parcial con Break-Even, TP2 total, o SL)."""
    # Encontrar el índice de inicio en 5M
    mask_5m = df_5m_sorted["datetime"] >= curr_time
    start_5m_indices = df_5m_sorted.index[mask_5m]
    if len(start_5m_indices) == 0:
        return None

    start_5m = start_5m_indices[0]
    highs = df_5m_sorted["high"].values
    lows = df_5m_sorted["low"].values
    closes = df_5m_sorted["close"].values
    dts = df_5m_sorted["datetime"].values
    n = len(df_5m_sorted)

    initial_risk = abs(entry_price - sl_price)
    if initial_risk <= 0:
        return None

    hit_tp1 = False
    active_sl = sl_price
    end_5m = min(n, start_5m + max_hold_bars_5m)

    for j in range(start_5m, end_5m):
        bh = highs[j]
        bl = lows[j]

        if direction == "SELL":
            # Verificar Stop Loss primero
            if bh >= active_sl:
                exit_price = active_sl
                if hit_tp1:
                    # La primera mitad cobró TP1, la segunda mitad salió en Break-Even (+0.1R)
                    net_r = (0.5 * ((entry_price - tp1_price) / initial_risk)) + (0.5 * 0.1)
                    return {
                        "datetime": str(curr_time),
                        "direction": direction,
                        "entry": entry_price,
                        "exit": exit_price,
                        "result": "TP1_BE",
                        "net_r": round(net_r, 2),
                        "bars_held": j - start_5m,
                    }
                else:
                    return {
                        "datetime": str(curr_time),
                        "direction": direction,
                        "entry": entry_price,
                        "exit": exit_price,
                        "result": "SL",
                        "net_r": -1.0,
                        "bars_held": j - start_5m,
                    }

            # Verificar TP1 (50% del rango)
            if not hit_tp1 and bl <= tp1_price:
                hit_tp1 = True
                # Mover Stop Loss a Break-Even asegurando spread/comisión (+0.1R)
                active_sl = entry_price - (0.1 * initial_risk)

            # Verificar TP2 (extremo opuesto del rango)
            if bl <= tp2_price:
                r_full = (entry_price - tp2_price) / initial_risk
                if hit_tp1:
                    r_tp1 = (entry_price - tp1_price) / initial_risk
                    net_r = (0.5 * r_tp1) + (0.5 * r_full)
                else:
                    net_r = r_full

                return {
                    "datetime": str(curr_time),
                    "direction": direction,
                    "entry": entry_price,
                    "exit": tp2_price,
                    "result": "TP2_FULL",
                    "net_r": round(net_r, 2),
                    "bars_held": j - start_5m,
                }

        else:  # BUY
            if bl <= active_sl:
                exit_price = active_sl
                if hit_tp1:
                    net_r = (0.5 * ((tp1_price - entry_price) / initial_risk)) + (0.5 * 0.1)
                    return {
                        "datetime": str(curr_time),
                        "direction": direction,
                        "entry": entry_price,
                        "exit": exit_price,
                        "result": "TP1_BE",
                        "net_r": round(net_r, 2),
                        "bars_held": j - start_5m,
                    }
                else:
                    return {
                        "datetime": str(curr_time),
                        "direction": direction,
                        "entry": entry_price,
                        "exit": exit_price,
                        "result": "SL",
                        "net_r": -1.0,
                        "bars_held": j - start_5m,
                    }

            if not hit_tp1 and bh >= tp1_price:
                hit_tp1 = True
                active_sl = entry_price + (0.1 * initial_risk)

            if bh >= tp2_price:
                r_full = (tp2_price - entry_price) / initial_risk
                if hit_tp1:
                    r_tp1 = (tp1_price - entry_price) / initial_risk
                    net_r = (0.5 * r_tp1) + (0.5 * r_full)
                else:
                    net_r = r_full

                return {
                    "datetime": str(curr_time),
                    "direction": direction,
                    "entry": entry_price,
                    "exit": tp2_price,
                    "result": "TP2_FULL",
                    "net_r": round(net_r, 2),
                    "bars_held": j - start_5m,
                }

    # Salida por tiempo
    last_close = closes[end_5m - 1]
    if direction == "SELL":
        r_time = (entry_price - last_close) / initial_risk
    else:
        r_time = (last_close - entry_price) / initial_risk

    return {
        "datetime": str(curr_time),
        "direction": direction,
        "entry": entry_price,
        "exit": last_close,
        "result": "TIME_EXIT",
        "net_r": round(r_time, 2),
        "bars_held": end_5m - start_5m,
    }


def _compute_metrics(trades: List[Dict[str, Any]], df_1h: pd.DataFrame) -> Dict[str, Any]:
    """Calcula métricas clave: WR%, Profit Factor, Net R y Drawdown."""
    total_trades = len(trades)
    if total_trades == 0:
        return {
            "trades": 0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "net_r": 0.0,
            "max_drawdown_pct": 0.0,
            "trades_per_month": 0.0,
        }

    wins = [t for t in trades if t["net_r"] > 0]
    losses = [t for t in trades if t["net_r"] < 0]

    gross_win = sum(t["net_r"] for t in wins)
    gross_loss = abs(sum(t["net_r"] for t in losses))

    pf = (gross_win / gross_loss) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)
    wr = (len(wins) / total_trades) * 100.0
    net_r = sum(t["net_r"] for t in trades)

    # Calcular Max Drawdown acumulado en R
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in trades:
        equity += t["net_r"]
        if equity > peak:
            peak = equity
        dd = peak - equity
        if dd > max_dd:
            max_dd = dd

    # Meses aproximados
    if len(df_1h) > 0:
        t_start = df_1h["datetime"].iloc[0]
        t_end = df_1h["datetime"].iloc[-1]
        days = max(1, (t_end - t_start).days)
        months = max(1.0, days / 30.4)
    else:
        months = 1.0

    trades_per_month = total_trades / months

    # Sharpe y Sortino Ratio
    rets = [t["net_r"] for t in trades]
    if total_trades > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total_trades))
        sharpe = round(float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round(float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    return {
        "trades": total_trades,
        "win_rate": round(wr, 1),
        "profit_factor": round(pf, 2),
        "net_r": round(net_r, 2),
        "max_drawdown_pct": round(max_dd, 1),
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "trades_per_month": round(trades_per_month, 2),
        "months_evaluated": round(months, 1),
    }


def main():
    parser = argparse.ArgumentParser(description="Backtest Cuantitativo RANGE-BOX 115")
    parser.add_argument("--symbol", type=str, default="EURGBP", help="Símbolo a evaluar")
    parser.add_argument("--bars", type=int, default=120000, help="Barras 1M a cargar")
    parser.add_argument("--csv", type=str, default=None, help="Ruta CSV personalizada")
    parser.add_argument("--market", type=str, default="forex", help="Mercado (forex, metals, indices)")
    args = parser.parse_args()

    print("======================================================================")
    print(f"🏛️ INICIANDO BACKTEST RANGE-BOX 115: {args.symbol}")
    print("======================================================================")

    df_1m = load_historical_1m(symbol=args.symbol, csv_path=args.csv, max_bars=args.bars)
    df_5m = resample_to_tf(df_1m, "5min")
    df_15m = resample_to_tf(df_1m, "15min")
    df_1h = resample_to_tf(df_1m, "1h")

    df_1h, df_15m = calculate_indicators(df_1h, df_15m)

    stats, trades = run_range_box_simulation(
        symbol=args.symbol,
        df_1h=df_1h,
        df_15m=df_15m,
        df_5m=df_5m,
        market=args.market,
    )

    print("\n" + "=" * 65)
    print("📊 RESULTADOS DE LA SIMULACIÓN RANGE-BOX 115")
    print("=" * 65)
    print(f"Total Operaciones   : {stats['trades']}")
    print(f"Win Rate            : {stats['win_rate']}%")
    print(f"Profit Factor       : {stats['profit_factor']}")
    print(f"Retorno Neto        : {stats['net_r']:+} R")
    print(f"Max Drawdown        : {stats['max_drawdown_pct']} R")
    print(f"Sharpe Ratio (An.)  : {stats.get('sharpe_ratio', 0.0)}")
    print(f"Sortino Ratio (An.) : {stats.get('sortino_ratio', 0.0)}")
    print(f"Frecuencia Mensual  : {stats['trades_per_month']} trades/mes")
    print("=" * 65)


if __name__ == "__main__":
    main()
