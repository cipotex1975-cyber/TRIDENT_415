"""
========================================================================================
🔱 BACKTEST CUANTITATIVO: ESTRATEGIA TRIDENT 415 (4H -> 15M -> 5M)
Sincronía Multi-Temporal:
  1. Macro 4H: Zonas S/R dinámicas (Pivots) + Filtro Tendencia EMA 50
  2. Intermedio 15M: Trampa de Mechas (Wick Trap en S/R institucional)
  3. Micro 5M: Quiebre de Estructura + Orden Límite con Descuento (Retest 40%)

Motor cuantitativo ultra-optimizado: Soporta ejecución nativa directa (sin dependencias
externas) y compatibilidad con Pandas/Matplotlib para reportes visuales.
========================================================================================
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

# Horarios de sesión en hora de El Salvador (GMT-6)
# Idéntico a bot_trident_mt5.py
SESSION_LONDON_START = dtime(1, 0)
SESSION_LONDON_END   = dtime(5, 0)
SESSION_NY_START     = dtime(6, 30)
SESSION_NY_END       = dtime(15, 0)

DEFAULT_SYMBOLS = ["USDCAD", "AUDUSD", "EURUSD"]


def in_session_sv(dt: datetime.datetime, ignore_hours: bool = False) -> bool:
    """Verifica si la vela se encuentra en sesión de alta liquidez (Londres o NY) GMT-6."""
    if dt.weekday() >= 5:  # Sábado o Domingo
        return False
    if ignore_hours:
        return True
    t = dt.time()
    in_london = SESSION_LONDON_START <= t <= SESSION_LONDON_END
    in_ny = SESSION_NY_START <= t <= SESSION_NY_END
    return in_london or in_ny


def ensure_resampled_csvs(symbol: str, data_dir: str = "data") -> Tuple[str, str, str]:
    """
    Verifica si existen los archivos 4h, 15min y 5min para el símbolo.
    Si no existen, los genera automáticamente a partir de data/{symbol}_1min_3y.csv.
    """
    clean_sym = symbol.replace("/", "").replace("_", "").upper()
    p_4h = os.path.join(data_dir, f"{clean_sym}_4h.csv")
    p_15m = os.path.join(data_dir, f"{clean_sym}_15min.csv")
    p_5m = os.path.join(data_dir, f"{clean_sym}_5min.csv")

    if os.path.exists(p_4h) and os.path.exists(p_15m) and os.path.exists(p_5m):
        return p_4h, p_15m, p_5m

    # Buscar origen M1 (con soporte para alias comunes)
    aliases = [clean_sym]
    if clean_sym in ("GOLD", "XAUUSD"):
        aliases.extend(["GOLD", "XAUUSD", "XAU_USD"])
    elif clean_sym in ("USNDAQ100", "USA100", "NAS100", "USTEC"):
        aliases.extend(["USNDAQ100", "USA100", "NAS100", "USTEC"])
    elif clean_sym in ("DEU40", "GER40", "DAX40"):
        aliases.extend(["DEU40", "GER40", "DAX40"])

    candidates = []
    for a in aliases:
        candidates.extend([
            os.path.join(data_dir, f"{a}_1min_3y.csv"),
            os.path.join(data_dir, f"{a}_1min.csv"),
            os.path.join(data_dir, f"{a}_M1.csv"),
        ])
    src_m1 = None
    for cand in candidates:
        if os.path.exists(cand):
            src_m1 = cand
            break

    if not src_m1:
        return "", "", ""

    print(f"[{clean_sym}] Generando timeframes 5M, 15M y 4H desde {os.path.basename(src_m1)}...")

    # Cargar M1 en memoria
    m1_candles: List[Tuple[datetime.datetime, float, float, float, float, float]] = []
    with open(src_m1, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if not row or len(row) < 5:
                continue
            try:
                # Soporte formato ISO o standard
                dt_str = row[0].replace("T", " ")
                if len(dt_str) == 19:
                    dt = datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
                else:
                    dt = datetime.datetime.fromisoformat(row[0])
                o, h, l, c = float(row[1]), float(row[2]), float(row[3]), float(row[4])
                v = float(row[5]) if len(row) > 5 else 0.0
                m1_candles.append((dt, o, h, l, c, v))
            except Exception:
                continue

    if not m1_candles:
        return "", "", ""

    # Función interna para resamplear
    def resample_bars(bucket_minutes: int) -> List[Tuple[datetime.datetime, float, float, float, float, float]]:
        res = []
        cur_b = None
        c_o, c_h, c_l, c_c, c_v = None, -math.inf, math.inf, None, 0.0

        for dt, o, h, l, c, v in m1_candles:
            if bucket_minutes == 240:  # 4H
                b_hour = (dt.hour // 4) * 4
                b_dt = dt.replace(hour=b_hour, minute=0, second=0, microsecond=0)
            else:
                b_min = (dt.minute // bucket_minutes) * bucket_minutes
                b_dt = dt.replace(minute=b_min, second=0, microsecond=0)

            if cur_b is None:
                cur_b, c_o, c_h, c_l, c_c, c_v = b_dt, o, h, l, c, v
            elif b_dt == cur_b:
                if h > c_h: c_h = h
                if l < c_l: c_l = l
                c_c = c
                c_v += v
            else:
                res.append((cur_b, c_o, c_h, c_l, c_c, c_v))
                cur_b, c_o, c_h, c_l, c_c, c_v = b_dt, o, h, l, c, v

        if cur_b is not None:
            res.append((cur_b, c_o, c_h, c_l, c_c, c_v))
        return res

    def save_csv(path: str, bars: List[Tuple[datetime.datetime, float, float, float, float, float]]):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["datetime", "open", "high", "low", "close", "volume"])
            for dt, o, h, l, c, v in bars:
                writer.writerow([dt.strftime("%Y-%m-%d %H:%M:%S"), o, h, l, c, v])

    bars_4h = resample_bars(240)
    bars_15m = resample_bars(15)
    bars_5m = resample_bars(5)

    save_csv(p_4h, bars_4h)
    save_csv(p_15m, bars_15m)
    save_csv(p_5m, bars_5m)
    print(f"[{clean_sym}] ✓ Guardadas: {len(bars_4h)} velas 4H | {len(bars_15m)} velas 15M | {len(bars_5m)} velas 5M.")
    return p_4h, p_15m, p_5m


def load_candles(csv_path: str, min_date: Optional[datetime.datetime] = None) -> List[Dict[str, Any]]:
    """Carga velas desde CSV con filtro opcional de fecha de inicio."""
    bars = []
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for row in reader:
            if not row or len(row) < 5:
                continue
            dt_str = row[0].replace("T", " ")
            if len(dt_str) == 19:
                dt = datetime.datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S")
            else:
                dt = datetime.datetime.fromisoformat(row[0])
            if min_date and dt < min_date:
                continue
            o, h, l, c = float(row[1]), float(row[2]), float(row[3]), float(row[4])
            v = float(row[5]) if len(row) > 5 else 0.0
            bars.append({"datetime": dt, "open": o, "high": h, "low": l, "close": c, "volume": v})
    return bars


def calc_atr_list(bars: List[Dict[str, Any]], period: int = 14) -> List[float]:
    """Calcula ATR idéntico al Bot (simple rolling mean de TR)."""
    n = len(bars)
    if n == 0:
        return []
    trs = [0.0] * n
    trs[0] = bars[0]["high"] - bars[0]["low"]
    for i in range(1, n):
        h = bars[i]["high"]
        l = bars[i]["low"]
        cp = bars[i - 1]["close"]
        trs[i] = max(h - l, abs(h - cp), abs(l - cp))

    atrs = [0.0] * n
    rolling_sum = 0.0
    for i in range(n):
        rolling_sum += trs[i]
        if i >= period:
            rolling_sum -= trs[i - period]
            atrs[i] = rolling_sum / period
        elif i == period - 1:
            atrs[i] = rolling_sum / period
        else:
            atrs[i] = rolling_sum / (i + 1)
    return atrs


def calc_ema_list(closes: List[float], period: int = 50) -> List[float]:
    """Calcula EMA (ajuste idéntico a pandas ewm span=50 adjust=False)."""
    n = len(closes)
    if n == 0:
        return []
    ema = [0.0] * n
    alpha = 2.0 / (period + 1.0)
    ema[0] = closes[0]
    for i in range(1, n):
        ema[i] = alpha * closes[i] + (1.0 - alpha) * ema[i - 1]
    return ema


def price_in_zones(low: float, high: float, zones: List[Tuple[float, float]]) -> bool:
    """Verifica si la mecha o cuerpo de la vela toca alguna zona."""
    for bot, top in zones:
        if high >= bot and low <= top:
            return True
    return False


def precompute_4h_snapshots(
    bars_4h: List[Dict[str, Any]],
    pivot_len: int = 5,
    lookback_bars: int = 120,
    zone_atr_mult: float = 0.5,
    zone_tolerance: float = 0.0,
    max_zones: int = 6,
) -> List[Tuple[datetime.datetime, List[Tuple[float, float]], List[Tuple[float, float]], int]]:
    """
    Precalcula zonas 4H y tendencia EMA 50 sin lookahead.
    Permite configurar:
      - lookback_bars: 120 (actual ~20d) vs 250 (~6 meses) vs 350-400 (~1 año)
      - zone_atr_mult: 0.5 (actual) vs 0.8
      - zone_tolerance: 0.0 (estricto) vs 0.15-0.20 ATR de margen antes de invalidación
    """
    n_bars = len(bars_4h)
    atrs = calc_atr_list(bars_4h, 14)
    closes = [b["close"] for b in bars_4h]
    ema50 = calc_ema_list(closes, 50)

    res_zones: List[Tuple[float, float]] = []
    sup_zones: List[Tuple[float, float]] = []
    snapshots = []

    for idx in range(n_bars):
        c4_close = bars_4h[idx]["close"]
        cur_atr = atrs[idx] if atrs[idx] > 0 else 0.0010
        tol = zone_tolerance * cur_atr

        # Invalidar zonas que fueron rotas con tolerancia
        # Resistencia rota si cierre de vela 4H supera top + tolerancia
        res_zones = [(b, t) for (b, t) in res_zones if c4_close <= (t + tol)]
        # Soporte roto si cierre de vela 4H cae debajo de bot - tolerancia
        sup_zones = [(b, t) for (b, t) in sup_zones if c4_close >= (b - tol)]

        # Evaluar formación de nuevo pivot en idx - pivot_len
        piv_i = idx - pivot_len
        min_allowed_idx = max(pivot_len, idx - lookback_bars)
        if piv_i >= min_allowed_idx:
            piv_atr = atrs[piv_i]
            if piv_atr > 0:
                half_w = piv_atr * zone_atr_mult * 0.5
                # Verificar si piv_i fue pivot high
                is_pivot_high = True
                p_high = bars_4h[piv_i]["high"]
                for k in range(piv_i - pivot_len, piv_i + pivot_len + 1):
                    if bars_4h[k]["high"] > p_high:
                        is_pivot_high = False
                        break

                # Verificar si piv_i fue pivot low
                is_pivot_low = True
                p_low = bars_4h[piv_i]["low"]
                for k in range(piv_i - pivot_len, piv_i + pivot_len + 1):
                    if bars_4h[k]["low"] < p_low:
                        is_pivot_low = False
                        break

                if is_pivot_high:
                    res_zones.append((p_high - half_w, p_high + half_w))
                    res_zones = res_zones[-max_zones:]
                if is_pivot_low:
                    sup_zones.append((p_low - half_w, p_low + half_w))
                    sup_zones = sup_zones[-max_zones:]

        trend = 1 if c4_close > ema50[idx] else -1
        snapshots.append((bars_4h[idx]["datetime"], list(res_zones), list(sup_zones), trend))

    return snapshots


def run_trident_simulation(
    symbol: str,
    bars_4h: List[Dict[str, Any]],
    bars_15m: List[Dict[str, Any]],
    bars_5m: List[Dict[str, Any]],
    # Parámetros configurables
    pivot_len_4h: int = 5,
    lookback_4h: int = 120,
    zone_atr_mult: float = 0.5,
    zone_tolerance: float = 0.0,
    max_zones: int = 6,
    wick_ratio_15m: float = 2.5,
    valid_window_5m: int = 6,
    limit_activation_window: int = 6,
    limit_retrace: float = 0.40,
    rr_ratio: float = 2.0,
    sl_buffer_atr: float = 0.8,
    cooldown_minutes: int = 120,
    ignore_hours: bool = False,
    test_months: Optional[float] = None,
    capital: float = 1000.0,
    risk_pct: float = 0.01,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Ejecuta el backtest con sincronización exacta 4H -> 15M -> 5M.
    """
    # Determinar ventana temporal relativa a los datos disponibles
    max_dt = bars_5m[-1]["datetime"]
    sim_start_dt = max_dt - timedelta(days=int(test_months * 30.5)) if test_months else bars_5m[0]["datetime"]

    zones_4h = precompute_4h_snapshots(
        bars_4h,
        pivot_len=pivot_len_4h,
        lookback_bars=lookback_4h,
        zone_atr_mult=zone_atr_mult,
        zone_tolerance=zone_tolerance,
        max_zones=max_zones,
    )

    atrs_5m = calc_atr_list(bars_5m, 14)

    z_idx = 0
    m15_idx = 0
    rej_15m_count = 0
    limits_created = 0
    trades: List[Dict[str, Any]] = []

    bear_rej_level: Optional[float] = None
    bull_rej_level: Optional[float] = None
    bars_bear = 999
    bars_bull = 999
    last_signal_time: Dict[str, Optional[datetime.datetime]] = {"SHORT": None, "LONG": None}

    len_5m = len(bars_5m)
    len_15m = len(bars_15m)
    len_z = len(zones_4h)

    i = 2
    while i < len_5m - 1:
        c5 = bars_5m[i]
        prev5 = bars_5m[i - 1]
        cur_time = c5["datetime"]

        # Avanzar snapshots 4H conocidos hasta cur_time
        while z_idx + 1 < len_z and zones_4h[z_idx + 1][0] <= cur_time:
            z_idx += 1
        _, res_zones, sup_zones, trend_4h = zones_4h[z_idx]

        # Avanzar velas 15M cerradas hasta cur_time
        while m15_idx + 1 < len_15m and bars_15m[m15_idx + 1]["datetime"] <= cur_time:
            m15_idx += 1
            c15 = bars_15m[m15_idx]
            if in_session_sv(c15["datetime"], ignore_hours):
                body15 = max(abs(c15["close"] - c15["open"]), 1e-6)
                uw = c15["high"] - max(c15["open"], c15["close"])
                lw = min(c15["open"], c15["close"]) - c15["low"]

                # Rechazo Bajista 15M (Vela bajista, mecha superior prominente en resistencia, tendencia bajista)
                if (
                    trend_4h == -1
                    and price_in_zones(c15["low"], c15["high"], res_zones)
                    and uw >= body15 * wick_ratio_15m
                    and c15["close"] < c15["open"]
                ):
                    bear_rej_level = c15["high"]
                    bars_bear = 0
                    rej_15m_count += 1

                # Rechazo Alcista 15M (Vela alcista, mecha inferior prominente en soporte, tendencia alcista)
                if (
                    trend_4h == 1
                    and price_in_zones(c15["low"], c15["high"], sup_zones)
                    and lw >= body15 * wick_ratio_15m
                    and c15["close"] > c15["open"]
                ):
                    bull_rej_level = c15["low"]
                    bars_bull = 0
                    rej_15m_count += 1

        # Solo evaluar entradas dentro del periodo de simulación
        if c5["datetime"] < sim_start_dt:
            i += 1
            continue

        # Filtro de sesión 5M
        if not in_session_sv(c5["datetime"], ignore_hours):
            i += 1
            continue

        atr5 = atrs_5m[i]
        signal = None

        # Confirmación SHORT en 5M
        if bars_bear < valid_window_5m and bear_rej_level is not None:
            bars_bear += 1
            if c5["close"] < c5["open"] and c5["close"] < prev5["low"]:
                entry = c5["low"] + (c5["high"] - c5["low"]) * limit_retrace
                sl = bear_rej_level + atr5 * sl_buffer_atr
                risk = max(sl - entry, 1e-5)
                tp = entry - risk * rr_ratio
                bars_bear = 999
                signal = ("SHORT", entry, sl, tp)

        # Confirmación LONG en 5M
        elif bars_bull < valid_window_5m and bull_rej_level is not None:
            bars_bull += 1
            if c5["close"] > c5["open"] and c5["close"] > prev5["high"]:
                entry = c5["high"] - (c5["high"] - c5["low"]) * limit_retrace
                sl = bull_rej_level - atr5 * sl_buffer_atr
                risk = max(entry - sl, 1e-5)
                tp = entry + risk * rr_ratio
                bars_bull = 999
                signal = ("LONG", entry, sl, tp)

        if signal:
            side, entry, sl, tp = signal
            prev_t = last_signal_time[side]
            if prev_t is not None and (c5["datetime"] - prev_t).total_seconds() < cooldown_minutes * 60:
                i += 1
                continue

            last_signal_time[side] = c5["datetime"]
            limits_created += 1

            # Buscar activación de orden límite dentro de la ventana (ej. 6 velas = 30 min)
            activated_at = None
            for k in range(i + 1, min(i + 1 + limit_activation_window, len_5m)):
                bar = bars_5m[k]
                if side == "LONG":
                    if bar["low"] <= sl:
                        break  # Se invalidó antes de activar
                    if bar["low"] <= entry:
                        activated_at = k
                        break
                else:
                    if bar["high"] >= sl:
                        break  # Se invalidó antes de activar
                    if bar["high"] >= entry:
                        activated_at = k
                        break

            if activated_at is not None:
                outcome = None
                exit_time = None
                for k in range(activated_at + 1, len_5m):
                    bar = bars_5m[k]
                    if side == "LONG":
                        if bar["low"] <= sl:
                            outcome = -1.0
                            exit_time = bar["datetime"]
                            break
                        if bar["high"] >= tp:
                            outcome = rr_ratio
                            exit_time = bar["datetime"]
                            break
                    else:
                        if bar["high"] >= sl:
                            outcome = -1.0
                            exit_time = bar["datetime"]
                            break
                        if bar["low"] <= tp:
                            outcome = rr_ratio
                            exit_time = bar["datetime"]
                            break

                if outcome is not None:
                    trades.append({
                        "symbol": symbol,
                        "side": side,
                        "entry_time": bars_5m[activated_at]["datetime"],
                        "exit_time": exit_time,
                        "entry": entry,
                        "sl": sl,
                        "tp": tp,
                        "r_result": outcome,
                    })
        i += 1

    # Métricas y estadísticas
    total_trades = len(trades)
    wins = sum(1 for t in trades if t["r_result"] > 0)
    losses = sum(1 for t in trades if t["r_result"] < 0)
    wr = (wins / total_trades * 100.0) if total_trades > 0 else 0.0
    net_r = sum(t["r_result"] for t in trades)
    gross_win = sum(t["r_result"] for t in trades if t["r_result"] > 0)
    gross_loss = abs(sum(t["r_result"] for t in trades if t["r_result"] < 0))
    pf = (gross_win / gross_loss) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)

    # Cálculo de Drawdown y Equity
    curr_cap = capital
    peak_cap = capital
    max_dd_pct = 0.0
    for t in trades:
        pnl = curr_cap * risk_pct * t["r_result"]
        curr_cap += pnl
        if curr_cap > peak_cap:
            peak_cap = curr_cap
        dd = (peak_cap - curr_cap) / peak_cap * 100.0
        if dd > max_dd_pct:
            max_dd_pct = dd

    start_dt = sim_start_dt
    end_dt = bars_5m[-1]["datetime"]
    total_days = max(1, (end_dt - start_dt).days)
    months = total_days / 30.416
    trades_per_month = total_trades / months if months > 0 else 0.0

    # Sharpe y Sortino Ratio
    pnl_r_list = [t["r_result"] for t in trades]
    if total_trades > 1:
        mean_r = sum(pnl_r_list) / total_trades
        variance = sum((r - mean_r) ** 2 for r in pnl_r_list) / (total_trades - 1)
        std_r = math.sqrt(variance)
        downside_sum_sq = sum(min(r, 0.0) ** 2 for r in pnl_r_list)
        downside_std = math.sqrt(downside_sum_sq / total_trades)
        ann_factor = math.sqrt(min(252, total_trades))
        sharpe = round((mean_r / std_r * ann_factor) if std_r > 1e-8 else 0.0, 2)
        sortino = round((mean_r / downside_std * ann_factor) if downside_std > 1e-8 else (99.0 if mean_r > 0 else 0.0), 2)
    else:
        sharpe = 0.0
        sortino = 0.0

    stats = {
        "symbol": symbol,
        "start_date": str(start_dt),
        "end_date": str(end_dt),
        "days": total_days,
        "months": round(months, 1),
        "bars_5m": len_5m,
        "rej_15m": rej_15m_count,
        "limits_created": limits_created,
        "trades": total_trades,
        "wins": wins,
        "losses": losses,
        "win_rate": round(wr, 1),
        "net_r": round(net_r, 2),
        "profit_factor": round(pf, 2),
        "final_capital": round(curr_cap, 2),
        "return_pct": round((curr_cap - capital) / capital * 100.0, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "trades_per_month": round(trades_per_month, 2),
    }

    return stats, trades


def print_comparison_table(title: str, results: List[Dict[str, Any]]):
    """Imprime una tabla comparativa clara en consola."""
    print("\n" + "=" * 90)
    print(f"  {title}")
    print("=" * 90)
    header = f"{'Config / Simulación':<26} | {'Trades':<6} | {'WR%':<6} | {'PF':<5} | {'Net R':<7} | {'Ret%':<7} | {'MaxDD%':<7} | {'Tr/Mes':<6}"
    print(header)
    print("-" * 90)
    for r in results:
        cfg = r["config_name"][:25]
        line = (
            f"{cfg:<26} | "
            f"{r['trades']:<6} | "
            f"{r['win_rate']:<5.1f}% | "
            f"{r['profit_factor']:<5.2f} | "
            f"{r['net_r']:<+7.1f} | "
            f"{r['return_pct']:<+6.1f}% | "
            f"{r['max_drawdown_pct']:<6.1f}% | "
            f"{r['trades_per_month']:<6.2f}"
        )
        print(line)
    print("=" * 90)


def main():
    parser = argparse.ArgumentParser(description="Backtest Trident 415 Parametrizado (4H -> 15M -> 5M)")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="Símbolos a testear (ej: USDCAD AUDUSD EURUSD)")
    parser.add_argument("--months", type=int, default=12, help="Meses de datos a evaluar (ej: 6, 12, 36)")
    parser.add_argument("--compare", action="store_true", help="Ejecutar comparativa automática (Baseline vs Recomendaciones a 6m y 1 año)")
    parser.add_argument("--lookback-4h", type=int, default=120, help="Velas 4H de historial (Baseline=120, 6m=250, 1y=350)")
    parser.add_argument("--zone-atr-mult", type=float, default=0.5, help="Multiplicador ATR de ancho de zona 4H (Baseline=0.5, Recomendado=0.8)")
    parser.add_argument("--zone-tolerance", type=float, default=0.0, help="Tolerancia ATR antes de invalidar zona (Baseline=0.0, Recomendado=0.2)")
    parser.add_argument("--wick-ratio", type=float, default=2.5, help="Ratio mecha/cuerpo en 15M (Baseline=2.5, Recomendado=1.5)")
    parser.add_argument("--limit-retrace", type=float, default=0.40, help="Retroceso Fibo para orden límite (0.40)")
    parser.add_argument("--rr", type=float, default=2.0, help="Ratio Riesgo Beneficio (2.0)")
    parser.add_argument("--capital", type=float, default=1000.0, help="Capital inicial ($)")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo por operación (0.01 = 1%%)")
    parser.add_argument("--use-configs", action="store_true", help="Cargar parámetros de config_trident_<SYMBOL>.json para cada símbolo")
    parser.add_argument("--no-session-filter", action="store_true", help="Desactivar filtro de sesión Londres/NY")
    args = parser.parse_args()

    os.makedirs("results", exist_ok=True)

    all_report_lines = []
    all_comparison_trades = []

    # Modo Comparativo Completo
    if args.compare:
        print("\n=================================================================================")
        print("🔱 COMPARATIVA CUANTITATIVA TRIDENT 415: BASELINE vs RECOMENDACIONES")
        print("=================================================================================")
        all_report_lines.append("=== COMPARATIVA CUANTITATIVA TRIDENT 415: BASELINE vs RECOMENDACIONES ===")

        configs = [
            {
                "name": "1. BASELINE ACTUAL (Prod)",
                "lookback": 120,
                "zone_atr": 0.5,
                "tolerance": 0.0,
                "wick_ratio": 2.5,
            },
            {
                "name": "2. RECOMENDADA (Memoria 6m)",
                "lookback": 250,
                "zone_atr": 0.8,
                "tolerance": 0.2,
                "wick_ratio": 1.5,
            },
            {
                "name": "3. RECOMENDADA (Memoria 1y)",
                "lookback": 350,
                "zone_atr": 0.8,
                "tolerance": 0.2,
                "wick_ratio": 1.5,
            },
        ]

        periods = [6, 12]  # Comparar ventana de 6 meses y de 1 año

        for p_months in periods:
            print(f"\n>>> EVALUANDO PERÍODO HISTÓRICO: ÚLTIMOS {p_months} MESES <<<")
            min_date = datetime.datetime.now() - timedelta(days=p_months * 31)

            for sym in args.symbols:
                p_4h, p_15m, p_5m = ensure_resampled_csvs(sym)
                if not p_4h:
                    print(f"  [Aviso] Faltan datos para {sym} en data/")
                    continue

                b4h = load_candles(p_4h)
                b15m = load_candles(p_15m)
                b5m = load_candles(p_5m)

                sym_comparison = []
                for cfg in configs:
                    stats, trades = run_trident_simulation(
                        symbol=sym,
                        bars_4h=b4h,
                        bars_15m=b15m,
                        bars_5m=b5m,
                        lookback_4h=cfg["lookback"],
                        zone_atr_mult=cfg["zone_atr"],
                        zone_tolerance=cfg["tolerance"],
                        wick_ratio_15m=cfg["wick_ratio"],
                        limit_retrace=args.limit_retrace,
                        rr_ratio=args.rr,
                        test_months=p_months,
                        capital=args.capital,
                        risk_pct=args.risk,
                        ignore_hours=args.no_session_filter,
                    )
                    stats["config_name"] = cfg["name"]
                    sym_comparison.append(stats)

                print_comparison_table(f"Símbolo: {sym} | Período: Últimos {p_months} Meses", sym_comparison)
                all_report_lines.append(f"\n--- Símbolo: {sym} | Período: Últimos {p_months} Meses ---")
                for r in sym_comparison:
                    all_report_lines.append(
                        f"{r['config_name']:<26} | Trades: {r['trades']:<3} | WR: {r['win_rate']:<5.1f}% | PF: {r['profit_factor']:<5.2f} | Net R: {r['net_r']:<+6.1f} | Tr/Mes: {r['trades_per_month']:<4.2f}"
                    )

        report_path = os.path.join("results", "reporte_trident_comparativa.txt")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write("\n".join(all_report_lines))
        print(f"\n✓ Reporte comparativo guardado en: {report_path}")
        print("\n✓ Comparativa completada con éxito.")
        return

    # Modo Ejecución Simple
    print(f"\n🔱 Ejecutando Backtest Trident 415 para {args.symbols}...")
    min_date = datetime.datetime.now() - timedelta(days=args.months * 31) if args.months else None

    all_stats = []
    all_trades = []

    for sym in args.symbols:
        p_4h, p_15m, p_5m = ensure_resampled_csvs(sym)
        if not p_4h:
            print(f"  [Aviso] Faltan datos para {sym}")
            continue

        b4h = load_candles(p_4h)
        b15m = load_candles(p_15m)
        b5m = load_candles(p_5m)

        lb = args.lookback_4h
        za = args.zone_atr_mult
        zt = args.zone_tolerance
        wr = args.wick_ratio
        retrace = args.limit_retrace
        rr = args.rr
        sl_buf = 0.8
        cfg_name = f"Custom (LB:{lb}, W:{wr})"

        if args.use_configs:
            clean = sym.replace("/", "").replace("_", "").upper()
            cfg_file = f"config_trident_{clean}.json"
            if os.path.exists(cfg_file):
                try:
                    with open(cfg_file, "r", encoding="utf-8") as f:
                        cdata = json.load(f)
                        lb = cdata.get("lookback_4h", lb)
                        za = cdata.get("zone_atr_mult", za)
                        zt = cdata.get("zone_tolerance", zt)
                        wr = cdata.get("wick_ratio_15m", wr)
                        retrace = cdata.get("limit_retrace", retrace)
                        rr = cdata.get("rr_ratio", rr)
                        sl_buf = cdata.get("sl_buffer_atr", sl_buf)
                        cfg_name = f"Optimizado (LB:{lb}, W:{wr}, RR:{rr})"
                except Exception as e:
                    print(f"  [Config Error] {cfg_file}: {e}")

        stats, trades = run_trident_simulation(
            symbol=sym,
            bars_4h=b4h,
            bars_15m=b15m,
            bars_5m=b5m,
            lookback_4h=lb,
            zone_atr_mult=za,
            zone_tolerance=zt,
            wick_ratio_15m=wr,
            limit_retrace=retrace,
            rr_ratio=rr,
            sl_buffer_atr=sl_buf,
            test_months=args.months,
            capital=args.capital,
            risk_pct=args.risk,
            ignore_hours=args.no_session_filter,
        )
        stats["config_name"] = f"{sym} ({cfg_name})"
        all_stats.append(stats)
        all_trades.extend(trades)

    print_comparison_table(f"Resultados TRIDENT 415 ({args.months} Meses)", all_stats)

    # Resumen Consolidado del Portafolio
    if len(all_trades) > 0:
        all_trades_sorted = sorted(all_trades, key=lambda x: x["entry_time"])
        total_p_trades = len(all_trades_sorted)
        p_wins = sum(1 for t in all_trades_sorted if t["r_result"] > 0)
        p_losses = sum(1 for t in all_trades_sorted if t["r_result"] < 0)
        p_wr = (p_wins / total_p_trades * 100.0) if total_p_trades > 0 else 0.0
        p_gross_win = sum(t["r_result"] for t in all_trades_sorted if t["r_result"] > 0)
        p_gross_loss = abs(sum(t["r_result"] for t in all_trades_sorted if t["r_result"] < 0))
        p_pf = (p_gross_win / p_gross_loss) if p_gross_loss > 0 else (99.0 if p_gross_win > 0 else 0.0)
        p_net_r = sum(t["r_result"] for t in all_trades_sorted)

        # Simular curva de capital global
        p_cap = args.capital
        p_peak = args.capital
        p_max_dd = 0.0
        for t in all_trades_sorted:
            pnl = p_cap * args.risk * t["r_result"]
            p_cap += pnl
            if p_cap > p_peak:
                p_peak = p_cap
            dd = (p_peak - p_cap) / p_peak * 100.0
            if dd > p_max_dd:
                p_max_dd = dd

        p_ret_pct = (p_cap - args.capital) / args.capital * 100.0
        monthly_trades = total_p_trades / (args.months if args.months else 12.0)
        avg_monthly_ret = p_ret_pct / (args.months if args.months else 12.0)

        # Sharpe y Sortino Global
        p_r_list = [t["r_result"] for t in all_trades_sorted]
        if total_p_trades > 1:
            p_mean = sum(p_r_list) / total_p_trades
            p_var = sum((r - p_mean) ** 2 for r in p_r_list) / (total_p_trades - 1)
            p_std = math.sqrt(p_var)
            p_down_sq = sum(min(r, 0.0) ** 2 for r in p_r_list)
            p_down_std = math.sqrt(p_down_sq / total_p_trades)
            p_ann = math.sqrt(min(252, total_p_trades))
            p_sharpe = (p_mean / p_std * p_ann) if p_std > 1e-8 else 0.0
            p_sortino = (p_mean / p_down_std * p_ann) if p_down_std > 1e-8 else (99.0 if p_mean > 0 else 0.0)
        else:
            p_sharpe = 0.0
            p_sortino = 0.0

        print("\n" + "=" * 90)
        print(f"📊 RESUMEN GLOBAL DEL PORTAFOLIO CONSOLIDADO ({args.months} MESES)")
        print(f"   Activos: {', '.join(args.symbols)} | Capital Inicial: ${args.capital:,.2f} | Riesgo/Trade: {args.risk*100:.1f}%")
        print("=" * 90)
        print(f"  • Total de Operaciones   : {total_p_trades} (Ganadas: {p_wins} | Perdidas: {p_losses})")
        print(f"  • Win Rate Global        : {p_wr:.1f}% (Break-even necesario con R:R 1:2.0 es 33.3%)")
        print(f"  • Profit Factor Global   : {p_pf:.2f}")
        print(f"  • Ganancia Neta en R     : {p_net_r:+.1f} R")
        print(f"  • Capital Final          : ${p_cap:,.2f} ({p_ret_pct:+.2f}%)")
        print(f"  • Máximo Drawdown Global : {p_max_dd:.2f}%")
        print(f"  • Sharpe Ratio Global    : {p_sharpe:.2f}")
        print(f"  • Sortino Ratio Global   : {p_sortino:.2f}")
        print(f"  • Frecuencia Operativa   : {monthly_trades:.1f} trades/mes (~{monthly_trades/4:.1f} trades por semana)")
        print(f"  • Retorno Mensual Prom.  : {avg_monthly_ret:+.2f}% / mes")
        print("=" * 90)


if __name__ == "__main__":
    main()
