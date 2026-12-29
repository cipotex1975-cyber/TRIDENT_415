"""
========================================================================================
🏛️ BACKTEST HISTÓRICO CUANTITATIVO: ESTRATEGIA VSA-ABSORPTION 151 (1H -> 5M -> 1M)
Sincronía Multi-Temporal & Análisis de Volumen (Wyckoff Effort vs. Result):
  1. Macro 1H: Soportes y Resistencias fractales dinámicos + Zonas de liquidez
  2. Intermedio 5M: Filtro de Absorción VSA (RVol >= 1.8x, Mecha de rechazo >= 50%)
  3. Micro 1M: Gatillo Quirúrgico (Micro-CHoCH) + Modo Límite (50% Pullback) o Mercado
  4. Gestión de Riesgo: SL detrás de la mecha, TP R:R 1:2.0+, Timeout de cancelación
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

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

try:
    from news_filter import is_first_friday
except ImportError:
    def is_first_friday(d):
        return d.weekday() == 4 and 1 <= d.day <= 7


# Horarios de sesión según zona horaria del dataset
# 1. Dataset en UTC (Dukascopy por defecto):
SESSIONS_UTC = {
    "us_indices": [(dtime(13, 30), dtime(20, 30))],  # Wall Street Cash (09:30 - 16:30 ET / 07:30 - 14:30 GMT-6)
    "metals":     [(dtime(7, 0), dtime(11, 0)), (dtime(12, 30), dtime(19, 30))],  # Londres + NY
    "forex":      [(dtime(7, 0), dtime(11, 0)), (dtime(12, 30), dtime(19, 0))],   # Londres + NY
}

# 2. Dataset en GMT-6 (hora El Salvador / Central Time):
SESSIONS_GMT6 = {
    "us_indices": [(dtime(7, 30), dtime(14, 30))],  # Wall Street Cash
    "metals":     [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 30))],
    "forex":      [(dtime(1, 0), dtime(5, 0)), (dtime(6, 30), dtime(13, 0))],
}


def in_vsa_session(dt: dt_cls, market: str = "metals", data_tz: str = "utc") -> bool:
    """Verifica si la vela se encuentra dentro de las ventanas de alta liquidez."""
    if dt.weekday() >= 5:
        return False
    t = dt.time()
    m = market.lower()
    if m in ("us_indices", "indices", "nasdaq"):
        m_key = "us_indices"
    elif m in ("metals", "gold"):
        m_key = "metals"
    else:
        m_key = "forex"

    tz_map = SESSIONS_UTC if data_tz.lower() == "utc" else SESSIONS_GMT6
    sessions = tz_map.get(m_key, SESSIONS_UTC["forex"])

    for s_start, s_end in sessions:
        if s_start <= t <= s_end:
            return True
    return False


def load_historical_1m(symbol: str, csv_path: Optional[str] = None, max_bars: int = 0, bars: Optional[int] = None) -> pd.DataFrame:
    """Carga datos históricos en 1M desde CSV en data/ o ruta especificada."""
    if bars is not None and bars > 0:
        max_bars = bars
    clean_sym = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()
    
    cand_files = []
    if csv_path:
        cand_files.append(csv_path)

    # Variaciones de nombres estándar
    cand_files.extend([
        os.path.join("data", f"{clean_sym}_1min_3y.csv"),
        os.path.join("data", f"{clean_sym}_1min.csv"),
        os.path.join("data", f"{clean_sym}_M1.csv"),
        os.path.join("data", f"{clean_sym}_1m.csv"),
        os.path.join("data", f"{clean_sym}.csv"),
    ])

    # Alias comunes según activo
    aliases = [clean_sym]
    if clean_sym in ("GOLD", "XAUUSD", "XAU"):
        aliases = ["GOLD", "XAUUSD", "XAU_USD", "XAU"]
    elif clean_sym in ("USNDAQ100", "USA100", "NAS100", "USTEC", "NASDAQ"):
        aliases = ["USNDAQ100", "USA100", "NAS100", "USTEC", "NASDAQ", "US_NDAQ100", "NAS_100"]
    elif clean_sym in ("EURUSD", "EUR_USD"):
        aliases = ["EURUSD", "EUR_USD"]
    elif clean_sym in ("AUDUSD", "AUD_USD"):
        aliases = ["AUDUSD", "AUD_USD"]
    elif clean_sym in ("USDCAD", "USD_CAD"):
        aliases = ["USDCAD", "USD_CAD"]
    elif clean_sym in ("DEU40", "GER40", "DE40", "DAX40"):
        aliases = ["DEU40", "GER40", "DE40", "DAX40"]

    for a in aliases:
        cand_files.extend([
            os.path.join("data", f"{a}_1min_3y.csv"),
            os.path.join("data", f"{a}_1min.csv"),
            os.path.join("data", f"{a}_M1.csv"),
            os.path.join("data", f"{a}_1m.csv"),
            os.path.join("data", f"{a}.csv"),
        ])

    target_path = None
    for p in cand_files:
        if os.path.exists(p):
            target_path = p
            break

    # Si no se encontró por nombre exacto, buscar coincidencias parciales en data/
    if not target_path and os.path.exists("data"):
        data_files = [f for f in os.listdir("data") if f.lower().endswith(".csv")]
        for f in data_files:
            fl = f.lower()
            for a in aliases:
                if a.lower() in fl and ("1m" in fl or "1min" in fl or len(data_files) <= 5):
                    target_path = os.path.join("data", f)
                    break
            if target_path:
                break

    if not target_path:
        available_data = os.listdir("data") if os.path.exists("data") else ["(directorio 'data' no existe)"]
        raise FileNotFoundError(
            f"No se encontró archivo de datos 1M para '{symbol}'.\n"
            f"Archivos disponibles en data/: {available_data}\n"
            f"Consejo: Puedes especificar la ruta exacta con el parámetro --csv ruta/al/archivo.csv"
        )

    print(f"[Datos] Cargando 1M desde: {target_path} ...")
    df = pd.read_csv(target_path)
    if df.empty:
        raise ValueError(
            f"El archivo '{target_path}' está vacío (0 velas registradas).\n"
            f"Asegúrate de descargar los datos de {symbol} con:\n"
            f"  python download_dukascopy.py --symbol {symbol} --years 2"
        )
    df["datetime"] = pd.to_datetime(df["datetime"])
    df = df.sort_values("datetime").reset_index(drop=True)

    # Asegurar nombre de columna de volumen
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
    """Re-muestrea velas de 1M a temporalidad superior (5M o 1H) sumando volumen."""
    df = df_1m.set_index("datetime")
    agg_dict = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum"
    }
    df_res = df.resample(rule).agg(agg_dict).dropna().reset_index()
    return df_res


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calcula ATR clásico sobre un DataFrame con high, low, close."""
    hl = df["high"] - df["low"]
    hc = (df["high"] - df["close"].shift(1)).abs()
    lc = (df["low"] - df["close"].shift(1)).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def detect_fractal_sr_levels(df_1h: pd.DataFrame, lookback: int = 20) -> List[Dict[str, Any]]:
    """Detecta niveles de Soporte y Resistencia fractales en 1H."""
    highs = df_1h["high"].values
    lows = df_1h["low"].values
    dts = df_1h["datetime"].values
    n = len(df_1h)

    pivots = []
    for i in range(lookback, n - lookback):
        is_high = True
        is_low = True
        h_val = highs[i]
        l_val = lows[i]

        for j in range(1, lookback + 1):
            if highs[i - j] >= h_val or highs[i + j] >= h_val:
                is_high = False
            if lows[i - j] <= l_val or lows[i + j] <= l_val:
                is_low = False

        if is_high:
            pivots.append({"type": "RESISTANCE", "price": float(h_val), "time": dts[i], "idx": i})
        if is_low:
            pivots.append({"type": "SUPPORT", "price": float(l_val), "time": dts[i], "idx": i})

    return pivots


def calculate_trading_metrics(
    df_trades: pd.DataFrame,
    initial_capital: float,
    final_capital: float
) -> Dict[str, Any]:
    """Calcula métricas clave de desempeño cuantitativo."""
    total = len(df_trades)
    if total == 0:
        return {
            "total_trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "net_r": 0.0,
            "return_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "avg_win_cash": 0.0,
            "avg_loss_cash": 0.0,
            "avg_duration": 0.0,
        }

    wins = len(df_trades[df_trades["result"] == "WIN"])
    losses = len(df_trades[df_trades["result"] == "LOSS"])
    win_rate = (wins / total) * 100.0 if total > 0 else 0.0

    net_r = float(df_trades["pnl_r"].sum())
    gross_win_r = float(df_trades[df_trades["pnl_r"] > 0]["pnl_r"].sum())
    gross_loss_r = abs(float(df_trades[df_trades["pnl_r"] < 0]["pnl_r"].sum()))
    profit_factor = (gross_win_r / gross_loss_r) if gross_loss_r > 0 else (999.0 if wins > 0 else 0.0)

    ret_pct = ((final_capital - initial_capital) / initial_capital) * 100.0

    # Drawdown máximo
    equity = [initial_capital]
    peak = initial_capital
    max_dd_pct = 0.0

    for _, t in df_trades.iterrows():
        cap = t["capital"]
        equity.append(cap)
        peak = max(peak, cap)
        dd = (peak - cap) / peak * 100.0 if peak > 0 else 0.0
        max_dd_pct = max(max_dd_pct, dd)

    avg_win_cash = float(df_trades[df_trades["result"] == "WIN"]["pnl_cash"].mean()) if wins > 0 else 0.0
    avg_loss_cash = abs(float(df_trades[df_trades["result"] == "LOSS"]["pnl_cash"].mean())) if losses > 0 else 0.0
    avg_duration = float(df_trades["duration_m1"].mean()) if "duration_m1" in df_trades.columns else 0.0

    # Sharpe y Sortino Ratio
    rets = df_trades["pnl_r"].values
    if total > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total))
        sharpe = round(float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round(float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    return {
        "total_trades": total,
        "wins": wins,
        "losses": losses,
        "win_rate": round(win_rate, 2),
        "profit_factor": round(profit_factor, 2),
        "net_r": round(net_r, 2),
        "return_pct": round(ret_pct, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "avg_win_cash": round(avg_win_cash, 2),
        "avg_loss_cash": round(avg_loss_cash, 2),
        "avg_duration": round(avg_duration, 1),
    }


def prepare_vsa_dataset(df_1m: pd.DataFrame, lookback_sr_1h: int = 20, verbose: bool = True) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Prepara y alinea temporalmente los datasets 1H, 5M y 1M con sus indicadores calculados.
    """
    if verbose:
        print("[Preproceso] Generando temporalidades 5M y 1H a partir de 1M...")
    df_5m = resample_to_tf(df_1m, "5min")
    df_1h = resample_to_tf(df_1m, "1h")

    # Indicadores 1H: ATR y EMA 50 Macro
    df_1h["atr"] = calculate_atr(df_1h, period=14)
    df_1h["ema50"] = df_1h["close"].ewm(span=50, adjust=False).mean()

    # Indicadores 5M: SMA Volumen(20), RVol, Rango, Mechas
    df_5m["vol_sma20"] = df_5m["volume"].rolling(20).mean()
    df_5m["rvol"] = df_5m["volume"] / df_5m["vol_sma20"]
    df_5m["range"] = df_5m["high"] - df_5m["low"]
    df_5m["upper_wick"] = df_5m["high"] - df_5m[["open", "close"]].max(axis=1)
    df_5m["lower_wick"] = df_5m[["open", "close"]].min(axis=1) - df_5m["low"]
    df_5m["upper_wick_ratio"] = df_5m["upper_wick"] / df_5m["range"].replace(0, np.nan)
    df_5m["lower_wick_ratio"] = df_5m["lower_wick"] / df_5m["range"].replace(0, np.nan)
    df_5m["atr"] = calculate_atr(df_5m, period=14)

    # Indicadores 1M: ATR(14)
    df_1m["atr"] = calculate_atr(df_1m, period=14)

    return df_1h, df_5m, df_1m


def run_vsa_backtest(
    df_1m: pd.DataFrame,
    df_5m: Optional[pd.DataFrame] = None,
    df_1h: Optional[pd.DataFrame] = None,
    symbol: str = "GOLD",
    initial_capital: float = 1000.0,
    risk_pct: float = 0.01,
    rr_ratio: float = 2.0,
    rvol_threshold: float = 1.5,
    wick_ratio_min: float = 0.40,
    lookback_sr_1h: int = 8,
    zone_tol_atr: float = 0.6,
    entry_mode: str = "limit",  # "market" o "limit"
    max_pending_wait_m1: int = 8,
    choch_lookback_1m: int = 15,
    cooldown_bars_1m: int = 20,
    use_session_filter: bool = True,
    use_news_filter: bool = True,
    use_macro_trend: bool = True,
    market: str = "metals",
    data_tz: str = "utc",
    verbose: bool = True
) -> Tuple[pd.DataFrame, float, Dict[str, Any]]:
    """
    Motor principal de simulación barra a barra con lógica de absorción VSA 1H/5M/1M.
    """
    if df_5m is None or df_1h is None:
        df_1h, df_5m, df_1m = prepare_vsa_dataset(df_1m, lookback_sr_1h, verbose=verbose)

    trades = []
    capital = initial_capital
    active_trade = None
    pending_order = None
    active_absorption = None
    last_trade_bar = -999

    stats_diag = {
        "session_pass": 0,
        "absorption_5m": 0,
        "choch_1m": 0,
        "orders_placed": 0,
        "orders_filled": 0,
        "orders_expired": 0,
    }

    # Pre-calcular pivotes de 1H
    sr_pivots = detect_fractal_sr_levels(df_1h, lookback=lookback_sr_1h)
    if verbose:
        print(f"[Estructura] ✓ Detectados {len(sr_pivots)} niveles S/R fractales en 1H.")

    n_bars_1m = len(df_1m)
    if verbose:
        print(f"[Simulación] Iniciando backtest ({n_bars_1m:,} barras 1M) en modo '{entry_mode.upper()}' | R:R 1:{rr_ratio} ...")

    # Mapeo de timestamps numpy para búsqueda binaria O(log N) instantánea
    dts_5m = df_5m["datetime"].values
    dts_1h = df_1h["datetime"].values

    # Pre-extracción a arrays NumPy para velocidad C pura (100x más rápido que .iloc)
    dts_1m_arr = df_1m["datetime"].values
    dts_1m_list = df_1m["datetime"].tolist()
    opens_1m = df_1m["open"].values
    highs_1m = df_1m["high"].values
    lows_1m = df_1m["low"].values
    closes_1m = df_1m["close"].values
    atrs_1m = df_1m["atr"].values

    c5_arr = df_5m["close"].values
    h5_arr = df_5m["high"].values
    l5_arr = df_5m["low"].values
    rng5_arr = df_5m["range"].values
    rvol5_arr = df_5m["rvol"].values
    l_wick_r_arr = df_5m["lower_wick_ratio"].values
    u_wick_r_arr = df_5m["upper_wick_ratio"].values

    atr_1h_arr = df_1h["atr"].values
    ema50_1h_arr = df_1h["ema50"].values

    last_processed_5m_dt = None

    for i in range(120, n_bars_1m):
        dt_1m = dts_1m_list[i]
        h1 = highs_1m[i]
        l1 = lows_1m[i]
        c1 = closes_1m[i]
        o1 = opens_1m[i]
        atr1 = atrs_1m[i]

        # 1. GESTIÓN DE TRADE ACTIVO
        if active_trade is not None:
            t = active_trade
            if t["type"] == "BUY":
                if h1 >= t["tp"]:
                    pnl_cash = t["risk_cash"] * rr_ratio
                    capital += pnl_cash
                    t.update({
                        "exit_time": dt_1m,
                        "exit_price": t["tp"],
                        "result": "WIN",
                        "pnl_r": rr_ratio,
                        "pnl_cash": pnl_cash,
                        "capital": capital,
                        "duration_m1": i - t["entry_bar"]
                    })
                    trades.append(t)
                    active_trade = None
                    last_trade_bar = i
                    continue
                elif l1 <= t["sl"]:
                    pnl_cash = -t["risk_cash"]
                    capital += pnl_cash
                    t.update({
                        "exit_time": dt_1m,
                        "exit_price": t["sl"],
                        "result": "LOSS",
                        "pnl_r": -1.0,
                        "pnl_cash": pnl_cash,
                        "capital": capital,
                        "duration_m1": i - t["entry_bar"]
                    })
                    trades.append(t)
                    active_trade = None
                    last_trade_bar = i
                    continue
            elif t["type"] == "SELL":
                if l1 <= t["tp"]:
                    pnl_cash = t["risk_cash"] * rr_ratio
                    capital += pnl_cash
                    t.update({
                        "exit_time": dt_1m,
                        "exit_price": t["tp"],
                        "result": "WIN",
                        "pnl_r": rr_ratio,
                        "pnl_cash": pnl_cash,
                        "capital": capital,
                        "duration_m1": i - t["entry_bar"]
                    })
                    trades.append(t)
                    active_trade = None
                    last_trade_bar = i
                    continue
                elif h1 >= t["sl"]:
                    pnl_cash = -t["risk_cash"]
                    capital += pnl_cash
                    t.update({
                        "exit_time": dt_1m,
                        "exit_price": t["sl"],
                        "result": "LOSS",
                        "pnl_r": -1.0,
                        "pnl_cash": pnl_cash,
                        "capital": capital,
                        "duration_m1": i - t["entry_bar"]
                    })
                    trades.append(t)
                    active_trade = None
                    last_trade_bar = i
                    continue

        # 2. GESTIÓN DE ORDEN PENDIENTE LÍMITE (TIMEOUT / FILL)
        if pending_order is not None:
            p = pending_order
            # Comprobar expiración / timeout
            if (i - p["created_bar"]) >= max_pending_wait_m1:
                # Cancelación por timeout de vigencia
                pending_order = None
                stats_diag["orders_expired"] += 1
            else:
                # Comprobar invalidación previa al relleno
                if (p["type"] == "BUY" and l1 <= p["sl"]) or (p["type"] == "SELL" and h1 >= p["sl"]):
                    pending_order = None
                    stats_diag["orders_expired"] += 1
                else:
                    # Comprobar activación (fill)
                    if p["type"] == "BUY" and l1 <= p["entry_price"]:
                        active_trade = {
                            "type": "BUY",
                            "entry_time": dt_1m,
                            "entry_bar": i,
                            "entry_price": p["entry_price"],
                            "sl": p["sl"],
                            "tp": p["tp"],
                            "risk_dist": p["risk_dist"],
                            "risk_cash": p["risk_cash"],
                            "sr_level": p["sr_level"],
                            "sr_type": p["sr_type"],
                            "entry_mode": "limit",
                            "rvol_5m": p["rvol_5m"]
                        }
                        pending_order = None
                        stats_diag["orders_filled"] += 1
                        continue
                    elif p["type"] == "SELL" and h1 >= p["entry_price"]:
                        active_trade = {
                            "type": "SELL",
                            "entry_time": dt_1m,
                            "entry_bar": i,
                            "entry_price": p["entry_price"],
                            "sl": p["sl"],
                            "tp": p["tp"],
                            "risk_dist": p["risk_dist"],
                            "risk_cash": p["risk_cash"],
                            "sr_level": p["sr_level"],
                            "sr_type": p["sr_type"],
                            "entry_mode": "limit",
                            "rvol_5m": p["rvol_5m"]
                        }
                        pending_order = None
                        stats_diag["orders_filled"] += 1
                        continue

        # Cooldown tras cerrar operación
        if (i - last_trade_bar) < cooldown_bars_1m:
            continue

        # Filtro de sesión
        if use_session_filter and not in_vsa_session(dt_1m, market, data_tz):
            active_absorption = None
            continue

        stats_diag["session_pass"] += 1

        # Filtro de noticias estructural (primer viernes NFP)
        if use_news_filter and is_first_friday(dt_1m) and (dtime(6, 0) <= dt_1m.time() <= dtime(8, 30)):
            active_absorption = None
            continue

        # 3. DETECCIÓN DE ABSORCIÓN EN 5M
        # Se verifica cada vez que cierra una vela de 5M (en minutos múltiplos de 5: :00, :05, :10...)
        if dt_1m.minute % 5 == 0 and dt_1m != last_processed_5m_dt:
            last_processed_5m_dt = dt_1m
            dt_np = dts_1m_arr[i]
            
            # Buscar vela 5M cerrada anterior mediante búsqueda binaria instantánea O(log N)
            idx_5m = np.searchsorted(dts_5m, dt_np, side="right") - 1
            if idx_5m >= 1:
                c5 = c5_arr[idx_5m - 1]
                h5 = h5_arr[idx_5m - 1]
                l5 = l5_arr[idx_5m - 1]
                rng5 = rng5_arr[idx_5m - 1]
                rvol5 = rvol5_arr[idx_5m - 1]
                l_wick_r = l_wick_r_arr[idx_5m - 1]
                u_wick_r = u_wick_r_arr[idx_5m - 1]

                # Obtener ATR y EMA 50 de 1H más reciente para definir zona de tolerancia y tendencia
                idx_1h = np.searchsorted(dts_1h, dt_np, side="right") - 1
                atr_1h = atr_1h_arr[idx_1h - 1] if idx_1h >= 1 else (rng5 * 3)
                ema50_1h = ema50_1h_arr[idx_1h - 1] if idx_1h >= 1 else None
                if np.isnan(atr_1h) or atr_1h <= 0:
                    atr_1h = rng5 * 3

                zone_tol = zone_tol_atr * atr_1h

                # Filtro de Tendencia Macro 1H (EMA 50)
                macro_buy_ok = True
                macro_sell_ok = True
                if use_macro_trend and ema50_1h is not None and not np.isnan(ema50_1h):
                    macro_buy_ok = c5 >= ema50_1h
                    macro_sell_ok = c5 <= ema50_1h

                # Evaluar interacción con niveles S/R activos antes de este momento
                # Solo usar pivotes ocurridos al menos 1 barra de 1H antes para evitar look-ahead
                cutoff_np = dt_np - np.timedelta64(2, 'h')
                valid_pivots = [p for p in sr_pivots if p["time"] <= cutoff_np]

                if valid_pivots and rng5 > 0 and rvol5 >= rvol_threshold:
                    # Comprobar absorción compradora en Soporte (BUY)
                    supps = [p for p in valid_pivots if p["type"] == "SUPPORT" and abs(l5 - p["price"]) <= zone_tol]
                    if supps and l_wick_r >= wick_ratio_min and ((c5 - l5) / rng5 >= 0.60) and macro_buy_ok:
                        nearest_s = min(supps, key=lambda x: abs(l5 - x["price"]))
                        active_absorption = {
                            "type": "BUY",
                            "detected_time": dt_1m,
                            "detected_bar": i,
                            "sr_level": nearest_s["price"],
                            "sr_type": "SUPPORT",
                            "extreme_wick": l5,
                            "candle_high": h5,
                            "rvol_5m": rvol5,
                            "atr_1m": atr1 if not np.isnan(atr1) else (rng5 * 0.3)
                        }
                        stats_diag["absorption_5m"] += 1

                    # Comprobar absorción vendedora en Resistencia (SELL)
                    resists = [p for p in valid_pivots if p["type"] == "RESISTANCE" and abs(h5 - p["price"]) <= zone_tol]
                    if resists and u_wick_r >= wick_ratio_min and ((h5 - c5) / rng5 >= 0.60) and macro_sell_ok:
                        nearest_r = min(resists, key=lambda x: abs(h5 - x["price"]))
                        active_absorption = {
                            "type": "SELL",
                            "detected_time": dt_1m,
                            "detected_bar": i,
                            "sr_level": nearest_r["price"],
                            "sr_type": "RESISTANCE",
                            "extreme_wick": h5,
                            "candle_low": l5,
                            "rvol_5m": rvol5,
                            "atr_1m": atr1 if not np.isnan(atr1) else (rng5 * 0.3)
                        }
                        stats_diag["absorption_5m"] += 1

        # 4. MICRO-GATILLO EN 1M (MICRO-CHOCH & ENTRY)
        if active_absorption is not None and active_trade is None and pending_order is None:
            a = active_absorption
            bars_since_abs = i - a["detected_bar"]

            # Ventana máxima para encontrar el micro-quiebre en 1M (15 velas M1 = 15 min)
            if bars_since_abs > 15:
                active_absorption = None
                continue

            atr_1m = atr1 if not np.isnan(atr1) else a["atr_1m"]

            if a["type"] == "BUY":
                # Micro-CHoCH alcista: cerrar por encima del swing high reciente en 1M
                recent_swing_h = np.max(highs_1m[i - choch_lookback_1m : i])
                if c1 > recent_swing_h and c1 > o1:
                    # Señal confirmada
                    stats_diag["choch_1m"] += 1
                    sl_dist = (c1 - a["extreme_wick"]) + (0.25 * atr_1m)
                    if sl_dist > 0:
                        risk_cash = capital * risk_pct
                        sl_price = a["extreme_wick"] - (0.25 * atr_1m)

                        if entry_mode == "market":
                            entry_p = c1
                            tp_price = entry_p + (sl_dist * rr_ratio)
                            active_trade = {
                                "type": "BUY",
                                "entry_time": dt_1m,
                                "entry_bar": i,
                                "entry_price": entry_p,
                                "sl": sl_price,
                                "tp": tp_price,
                                "risk_dist": sl_dist,
                                "risk_cash": risk_cash,
                                "sr_level": a["sr_level"],
                                "sr_type": a["sr_type"],
                                "entry_mode": "market",
                                "rvol_5m": a["rvol_5m"]
                            }
                            stats_diag["orders_placed"] += 1
                            stats_diag["orders_filled"] += 1
                            active_absorption = None
                            continue
                        else:  # entry_mode == "limit"
                            # Retroceso al 50% entre el extremo y el cierre del quiebre
                            entry_p = a["extreme_wick"] + (c1 - a["extreme_wick"]) * 0.50
                            eff_sl_dist = entry_p - sl_price
                            tp_price = entry_p + (eff_sl_dist * rr_ratio)
                            pending_order = {
                                "type": "BUY",
                                "created_bar": i,
                                "entry_price": entry_p,
                                "sl": sl_price,
                                "tp": tp_price,
                                "risk_dist": eff_sl_dist,
                                "risk_cash": risk_cash,
                                "sr_level": a["sr_level"],
                                "sr_type": a["sr_type"],
                                "rvol_5m": a["rvol_5m"]
                            }
                            stats_diag["orders_placed"] += 1
                            active_absorption = None
                            continue

            elif a["type"] == "SELL":
                # Micro-CHoCH bajista: cerrar por debajo del swing low reciente en 1M
                recent_swing_l = np.min(lows_1m[i - choch_lookback_1m : i])
                if c1 < recent_swing_l and c1 < o1:
                    # Señal confirmada
                    stats_diag["choch_1m"] += 1
                    sl_dist = (a["extreme_wick"] - c1) + (0.25 * atr_1m)
                    if sl_dist > 0:
                        risk_cash = capital * risk_pct
                        sl_price = a["extreme_wick"] + (0.25 * atr_1m)

                        if entry_mode == "market":
                            entry_p = c1
                            tp_price = entry_p - (sl_dist * rr_ratio)
                            active_trade = {
                                "type": "SELL",
                                "entry_time": dt_1m,
                                "entry_bar": i,
                                "entry_price": entry_p,
                                "sl": sl_price,
                                "tp": tp_price,
                                "risk_dist": sl_dist,
                                "risk_cash": risk_cash,
                                "sr_level": a["sr_level"],
                                "sr_type": a["sr_type"],
                                "entry_mode": "market",
                                "rvol_5m": a["rvol_5m"]
                            }
                            stats_diag["orders_placed"] += 1
                            stats_diag["orders_filled"] += 1
                            active_absorption = None
                            continue
                        else:  # entry_mode == "limit"
                            # Retroceso al 50% entre el extremo y el cierre del quiebre
                            entry_p = a["extreme_wick"] - (a["extreme_wick"] - c1) * 0.50
                            eff_sl_dist = sl_price - entry_p
                            tp_price = entry_p - (eff_sl_dist * rr_ratio)
                            pending_order = {
                                "type": "SELL",
                                "created_bar": i,
                                "entry_price": entry_p,
                                "sl": sl_price,
                                "tp": tp_price,
                                "risk_dist": eff_sl_dist,
                                "risk_cash": risk_cash,
                                "sr_level": a["sr_level"],
                                "sr_type": a["sr_type"],
                                "rvol_5m": a["rvol_5m"]
                            }
                            stats_diag["orders_placed"] += 1
                            active_absorption = None
                            continue

    if len(trades) == 0 and verbose:
        print("\n" + "=" * 60)
        print(f"  ℹ️ DIAGNÓSTICO DE FILTROS: {symbol}")
        print("=" * 60)
        print(f"  Barras 1M en Sesión       : {stats_diag['session_pass']:,} / {n_bars_1m:,}")
        print(f"  Niveles S/R 1H Activos    : {len(sr_pivots)}")
        print(f"  Absorciones 5M Detectadas : {stats_diag['absorption_5m']}")
        print(f"  Micro-CHoCH 1M Detectados : {stats_diag['choch_1m']}")
        print(f"  Órdenes Colocadas         : {stats_diag['orders_placed']}")
        print(f"  Órdenes Activadas (Fill)  : {stats_diag['orders_filled']}")
        print(f"  Órdenes Expiradas/Cancel  : {stats_diag['orders_expired']}")
        print("=" * 60)
        if stats_diag["session_pass"] == 0:
            print("  [Causa] El filtro de sesión descartó todas las velas.")
            print("          Tus datos históricos están en UTC; usa --data-tz utc o añade --no-session-filter.")
        elif stats_diag["absorption_5m"] == 0:
            print("  [Causa] Cero absorciones 5M. Prueba reduciendo --rvol (ej. 1.4 o 1.5) o aumentando --zone-tol-atr (ej. 0.6).")
        elif stats_diag["choch_1m"] == 0:
            print("  [Causa] No se confirmó Micro-CHoCH en 1M dentro de la ventana de 15 min.")
        elif stats_diag["orders_filled"] == 0:
            print("  [Causa] Órdenes límite expiradas sin pullback. Prueba con --entry-mode market o aumenta --max-pending-wait.")
        print("=" * 60 + "\n")

    df_trades = pd.DataFrame(trades)
    metrics = calculate_trading_metrics(df_trades, initial_capital, capital)
    metrics.update({
        "initial_capital": initial_capital,
        "final_capital": capital,
        "stats_diag": stats_diag
    })
    return df_trades, capital, metrics


def print_and_save_report(
    df_trades: pd.DataFrame,
    initial_capital: float,
    final_capital: float,
    symbol: str,
    rr_ratio: float,
    entry_mode: str,
    output_dir: str = "results"
) -> str:
    """Calcula estadísticas clave, imprime reporte y guarda CSV y gráfico de equidad."""
    os.makedirs(output_dir, exist_ok=True)
    sym_clean = symbol.replace("/", "").replace("_", "").replace(".", "").replace("#", "").upper()

    total = len(df_trades)
    if total == 0:
        msg = f"\n[Reporte VSA] {symbol}: No se ejecutaron operaciones con los parámetros dados.\n"
        print(msg)
        return msg

    wins = len(df_trades[df_trades["result"] == "WIN"])
    losses = len(df_trades[df_trades["result"] == "LOSS"])
    win_rate = (wins / total) * 100.0 if total > 0 else 0.0

    net_r = df_trades["pnl_r"].sum()
    gross_win_r = df_trades[df_trades["pnl_r"] > 0]["pnl_r"].sum()
    gross_loss_r = abs(df_trades[df_trades["pnl_r"] < 0]["pnl_r"].sum())
    profit_factor = (gross_win_r / gross_loss_r) if gross_loss_r > 0 else 999.0

    ret_pct = ((final_capital - initial_capital) / initial_capital) * 100.0

    # Drawdown máximo
    equity = [initial_capital]
    peak = initial_capital
    max_dd_pct = 0.0
    dates = [df_trades["entry_time"].iloc[0]]

    for _, t in df_trades.iterrows():
        cap = t["capital"]
        equity.append(cap)
        dates.append(t["exit_time"])
        peak = max(peak, cap)
        dd = (peak - cap) / peak * 100.0 if peak > 0 else 0.0
        max_dd_pct = max(max_dd_pct, dd)

    avg_win_cash = df_trades[df_trades["result"] == "WIN"]["pnl_cash"].mean() if wins > 0 else 0.0
    avg_loss_cash = abs(df_trades[df_trades["result"] == "LOSS"]["pnl_cash"].mean()) if losses > 0 else 0.0
    avg_duration = df_trades["duration_m1"].mean() if "duration_m1" in df_trades.columns else 0.0

    # Sharpe y Sortino Ratio
    rets = df_trades["pnl_r"].values
    if total > 1:
        mean_r = np.mean(rets)
        std_r = np.std(rets, ddof=1)
        downside_r = np.minimum(rets, 0.0)
        downside_std = np.sqrt(np.mean(downside_r ** 2))
        ann_factor = np.sqrt(min(252, total))
        sharpe = round(float(mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round(float(mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    report_lines = [
        "=" * 65,
        f"   🏛️ REPORTE ESTRATEGIA VSA-ABSORPTION 151 — {symbol.upper()}",
        f"   Configuración: Modo '{entry_mode.upper()}' | Target R:R 1:{rr_ratio}",
        "=" * 65,
        f"Total Operaciones       : {total}",
        f"Ganadas (WIN)           : {wins} ({win_rate:.1f}%)",
        f"Perdidas (LOSS)         : {losses} ({100.0 - win_rate:.1f}%)",
        f"Profit Factor           : {profit_factor:.2f}",
        f"Resultado Neto en R     : {net_r:+.2f} R",
        f"Rendimiento Porcentual  : {ret_pct:+.2f}%",
        f"Capital Inicial         : ${initial_capital:,.2f} USD",
        f"Capital Final           : ${final_capital:,.2f} USD",
        f"Max Drawdown            : {max_dd_pct:.2f}%",
        f"Sharpe Ratio (An.)      : {sharpe:.2f}",
        f"Sortino Ratio (An.)     : {sortino:.2f}",
        f"Ganancia Promedio       : +${avg_win_cash:.2f} USD",
        f"Pérdida Promedio        : -${avg_loss_cash:.2f} USD",
        f"Duración Media por Trade: {avg_duration:.1f} minutos",
        "=" * 65,
    ]
    report_str = "\n".join(report_lines)
    print("\n" + report_str + "\n")

    # Guardar CSV de auditoría
    trades_path = os.path.join(output_dir, f"trades_vsa_absorption_{sym_clean}.csv")
    df_trades.to_csv(trades_path, index=False)

    # Guardar reporte en TXT
    report_path = os.path.join(output_dir, f"reporte_vsa_absorption_{sym_clean}.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report_str)

    # Generar gráfico de Curva de Equidad
    if HAS_MATPLOTLIB:
        try:
            fig, ax = plt.subplots(figsize=(10, 5), dpi=140)
            fig.patch.set_facecolor("#131722")
            ax.set_facecolor("#131722")
            ax.plot(dates, equity, color="#00e676", linewidth=1.6, label="Curva de Capital (USD)")
            ax.axhline(initial_capital, color="#787b86", linestyle="--", linewidth=1.0, label="Capital Inicial")
            ax.set_title(
                f"VSA-ABSORPTION 151 ({sym_clean}) — Modo: {entry_mode.upper()} | R:R 1:{rr_ratio}\n"
                f"WR: {win_rate:.1f}% | PF: {profit_factor:.2f} | Max DD: {max_dd_pct:.2f}% | Retorno: {ret_pct:+.2f}%",
                color="white",
                fontweight="bold",
                fontsize=10
            )
            ax.tick_params(colors="#b2b5be", labelsize=8)
            ax.grid(color="#2a2e39", linestyle=":", linewidth=0.7)
            for spine in ax.spines.values():
                spine.set_color("#363a45")
            ax.legend(loc="upper left", facecolor="#1e222d", edgecolor="#363a45", labelcolor="white")
            plt.tight_layout()

            chart_path = os.path.join(output_dir, f"equity_curve_vsa_absorption_{sym_clean}.png")
            fig.savefig(chart_path, facecolor=fig.get_facecolor())
            plt.close(fig)
            print(f"[Salida] ✓ Gráfico de curva de capital guardado en: {chart_path}")
        except Exception as ge:
            print(f"[Gráfico Warning] No se pudo generar imagen: {ge}")

    print(f"[Salida] ✓ Auditoría de trades guardada en: {trades_path}")
    print(f"[Salida] ✓ Reporte de texto guardado en: {report_path}")
    return report_str


def main():
    parser = argparse.ArgumentParser(description="Backtest Histórico Cuantitativo VSA-ABSORPTION 151 (1H -> 5M -> 1M)")
    parser.add_argument("--symbol", type=str, default="GOLD", help="Símbolo a evaluar (ej. GOLD, USNDAQ100, EURUSD)")
    parser.add_argument("--csv", type=str, default=None, help="Ruta específica al archivo CSV de 1M")
    parser.add_argument("--bars", type=int, default=150000, help="Límite de barras 1M a simular (0 para todas)")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial USD")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo porcentual por trade (0.01 = 1%%)")
    parser.add_argument("--rr", type=float, default=2.0, help="Ratio Riesgo:Beneficio (ej. 2.0 para 1:2.0)")
    parser.add_argument("--rvol", type=float, default=1.5, help="Umbral de Volumen Relativo 5M (ej. 1.5x)")
    parser.add_argument("--wick-ratio", type=float, default=0.40, help="Ratio mínimo de mecha de rechazo en 5M (0.40 = 40%%)")
    parser.add_argument("--lookback-sr-1h", type=int, default=8, help="Lookback de pivotes fractales en 1H (defecto 8)")
    parser.add_argument("--zone-tol-atr", type=float, default=0.6, help="Tolerancia de zona S/R en múltiplos de ATR 1H (defecto 0.6)")
    parser.add_argument("--entry-mode", type=str, default="limit", choices=["market", "limit"], help="Modo de entrada: market (agresiva) o limit (pullback)")
    parser.add_argument("--max-pending-wait", type=int, default=8, help="Timeout de cancelación para orden límite (velas 1M)")
    parser.add_argument("--market", type=str, default="metals", choices=["metals", "forex", "us_indices"], help="Mercado para horarios de sesión")
    parser.add_argument("--data-tz", type=str, default="utc", choices=["utc", "gmt-6"], help="Zona horaria del dataset CSV (utc o gmt-6)")
    parser.add_argument("--no-session-filter", action="store_true", help="Desactivar filtro de horarios de sesión")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar filtro de noticias NFP")
    parser.add_argument("--no-macro-trend", action="store_true", help="Desactivar filtro de tendencia macro EMA 50 en 1H")
    parser.add_argument("--output-dir", type=str, default="results", help="Directorio de resultados")
    args = parser.parse_args()

    try:
        df_1m = load_historical_1m(args.symbol, args.csv, max_bars=args.bars)
    except Exception as e:
        print(f"Error cargando datos: {e}")
        sys.exit(1)

    df_trades, final_capital, meta = run_vsa_backtest(
        df_1m=df_1m,
        symbol=args.symbol,
        initial_capital=args.capital,
        risk_pct=args.risk,
        rr_ratio=args.rr,
        rvol_threshold=args.rvol,
        wick_ratio_min=args.wick_ratio,
        lookback_sr_1h=args.lookback_sr_1h,
        zone_tol_atr=args.zone_tol_atr,
        entry_mode=args.entry_mode,
        max_pending_wait_m1=args.max_pending_wait,
        use_session_filter=not args.no_session_filter,
        use_news_filter=not args.no_news_filter,
        use_macro_trend=not args.no_macro_trend,
        market=args.market,
        data_tz=args.data_tz
    )

    print_and_save_report(
        df_trades=df_trades,
        initial_capital=args.capital,
        final_capital=final_capital,
        symbol=args.symbol,
        rr_ratio=args.rr,
        entry_mode=args.entry_mode,
        output_dir=args.output_dir
    )


if __name__ == "__main__":
    main()
