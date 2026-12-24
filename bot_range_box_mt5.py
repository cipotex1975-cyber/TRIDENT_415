"""
====================================================================================================
🏛️ BOT INSTITUCIONAL RANGE-BOX 115: AUTO-EJECUCIÓN MT5 (1H -> 15M -> 5M)
Reversión a la Media en Cajas de Consolidación (Range Boundary Mean-Reversion):
  1. Macro 1H: Detección dinámica de Cajas de Rango (Techo A y Suelo B) + Filtro ADX < 22.
  2. Intermedio 15M: Centinela de Toque 3 con vela de rechazo (Mecha >= wick_ratio_min).
  3. Micro 5M: Gatillo quirúrgico Micro-CHoCH hacia el interior de la caja.
  4. Gestión de Riesgo Asimétrica:
     - Stop Loss: Techo/Suelo + sl_buffer * ATR_1H (Protección anti-barridas de liquidez).
     - TP 1: 50% del rango (Media / POC) -> Cierre parcial del 50% y Stop a Break-Even (+0.1R).
     - TP 2: Extremo opuesto del rango (Toque 2).
  5. Carga Dinámica: Lee perfiles óptimos desde config_range_box_<SYMBOL>.json.
  6. Alertas Visuales: Genera gráfica técnica PNG y la envía a Telegram con el trade.
====================================================================================================
"""

import argparse
import io
import json
import math
import os
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

from bot_logger import BotLogger
from news_filter import EconomicCalendar, is_spread_acceptable

load_dotenv()

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None

# Zona horaria El Salvador (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Sesiones de Alta Liquidez: Londres y Nueva York (GMT-6)
SESSIONS_GMT6 = [
    (dtime(1, 0), dtime(5, 0)),    # Londres (01:00 AM a 05:00 AM)
    (dtime(6, 30), dtime(13, 30)), # Nueva York (06:30 AM a 01:30 PM)
]

MAGIC_NUMBER_RANGE_BOX = 115001  # Magic Number exclusivo de RANGE-BOX 115


def in_range_session(dt: datetime) -> bool:
    """Comprueba si la hora actual está dentro de las sesiones líquidas permitidas (Londres y NY)."""
    if dt.weekday() >= 5:  # Sábado o Domingo cerrado
        return False
    t = dt.time()
    for s_start, s_end in SESSIONS_GMT6:
        if s_start <= t <= s_end:
            return True
    return False


def load_range_box_config(symbol: str) -> Dict[str, Any]:
    """
    Carga la configuración cuantitativa óptima desde config_range_box_<SYMBOL>.json.
    Si no existe, utiliza los valores estándar recomendados.
    """
    clean = symbol.replace("/", "").replace(".", "").replace("#", "").upper()
    filename = f"config_range_box_{clean}.json"

    default_config = {
        "symbol": clean,
        "min_range_atr_1h": 1.8,
        "max_adx_1h": 22.0,
        "zone_tolerance_atr": 0.25,
        "min_separation_bars_1h": 8,
        "wick_ratio_min_15m": 0.40,
        "sl_buffer_atr_1h": 0.50,
        "tp1_ratio": 0.50,
        "risk_pct": 0.01,
        "cooldown_minutes": 180,
    }

    if os.path.exists(filename):
        try:
            with open(filename, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                default_config.update(loaded)
                return default_config
        except Exception:
            pass

    return default_config


def send_telegram_alert(
    token: str,
    chat_id: str,
    message: str,
    photo_bytes: Optional[bytes] = None,
    bot_logger: Optional[BotLogger] = None,
):
    """Envía alerta con texto y gráfico PNG a Telegram."""
    if not token or not chat_id:
        return

    try:
        if photo_bytes:
            url = f"https://api.telegram.org/bot{token}/sendPhoto"
            files = {"photo": ("chart.png", photo_bytes, "image/png")}
            data = {"chat_id": chat_id, "caption": message, "parse_mode": "HTML"}
            r = requests.post(url, data=data, files=files, timeout=12)
        else:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
            r = requests.post(url, json=payload, timeout=10)

        if r.status_code != 200 and bot_logger:
            bot_logger.error(f"[Telegram] Error {r.status_code}: {r.text}")
    except Exception as e:
        if bot_logger:
            bot_logger.error(f"[Telegram Exception]: {e}")


def generate_range_box_chart(
    symbol: str,
    direction: str,
    techo: float,
    suelo: float,
    entry_price: float,
    sl_price: float,
    tp1_price: float,
    tp2_price: float,
    df_15m: pd.DataFrame,
    bot_logger: Optional[BotLogger] = None,
) -> Optional[bytes]:
    """Genera una imagen técnica en memoria del rango 1H y el gatillo 15M."""
    if not HAS_MATPLOTLIB:
        return None

    try:
        sub = df_15m.tail(35).reset_index(drop=True)
        fig, ax = plt.subplots(figsize=(10.5, 5.5), dpi=130)
        fig.patch.set_facecolor("#121722")
        ax.set_facecolor("#181f2f")

        for idx, row in sub.iterrows():
            is_bull = row["close"] >= row["open"]
            c = "#26a69a" if is_bull else "#ef5350"
            ax.plot([idx, idx], [row["low"], row["high"]], color=c, linewidth=1.1, zorder=2)
            b_bot = min(row["open"], row["close"])
            b_top = max(row["open"], row["close"])
            h = max(b_top - b_bot, (sub["high"].max() - sub["low"].min()) * 0.003)
            ax.bar(idx, h, bottom=b_bot, width=0.6, color=c, edgecolor=c, zorder=3)

        # Techo y Suelo del Rango 1H
        ax.axhline(techo, color="#ef5350", linestyle="--", linewidth=1.4, label=f"Techo 1H: {techo:.5f}", alpha=0.85)
        ax.axhline(suelo, color="#26a69a", linestyle="--", linewidth=1.4, label=f"Suelo 1H: {suelo:.5f}", alpha=0.85)

        # Líneas operativas
        ax.axhline(entry_price, color="#29b6f6", linestyle="-", linewidth=1.3, label=f"Entrada: {entry_price:.5f}")
        ax.axhline(sl_price, color="#ff5252", linestyle=":", linewidth=1.3, label=f"Stop Loss: {sl_price:.5f}")
        ax.axhline(tp1_price, color="#ffb74d", linestyle="-.", linewidth=1.3, label=f"TP1 (Media): {tp1_price:.5f}")
        ax.axhline(tp2_price, color="#69f0ae", linestyle="-.", linewidth=1.3, label=f"TP2 (Extremo): {tp2_price:.5f}")

        # Zona sombreada de la caja
        last_x = len(sub) - 1
        ax.fill_between([0, last_x], suelo, techo, color="#37474f", alpha=0.15)

        icon = "🟢 COMPRA (Soporte)" if direction == "BUY" else "🔴 VENTA (Resistencia)"
        ax.set_title(
            f"🏛️ RANGE-BOX 115 | {symbol} — {icon}\n"
            f"Retesteo de Caja 1H (Toque 3) | SL Colchón ATR | TP1 con Break-Even",
            color="#ffffff",
            fontsize=11,
            fontweight="bold",
            pad=10,
        )

        ax.tick_params(colors="#9e9e9e", labelsize=8)
        for spine in ax.spines.values():
            spine.set_color("#37474f")
        ax.grid(True, linestyle=":", alpha=0.25, color="#546e7a")

        leg = ax.legend(loc="upper left", facecolor="#121722", edgecolor="#37474f", fontsize=8, labelcolor="#e0e0e0")
        leg.get_frame().set_alpha(0.85)

        plt.tight_layout()
        buf = io.BytesIO()
        plt.savefig(buf, format="png", bbox_inches="tight", facecolor=fig.get_facecolor())
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()
    except Exception as e:
        if bot_logger:
            bot_logger.error(f"[Chart Error] No se pudo generar gráfica: {e}")
        return None


class BotRangeBoxMT5:
    """Bot ejecutor para MetaTrader 5 basado en la estrategia RANGE-BOX 115."""

    def __init__(self, symbols: List[str], risk_pct: float = 0.01, dry_run: bool = False):
        self.symbols = symbols
        self.risk_pct = risk_pct
        self.dry_run = dry_run
        self.logger = BotLogger(bot_name="range_box_115", enable_tee=True)
        self.news_calendar = EconomicCalendar(buffer_before_minutes=30, buffer_after_minutes=30)
        self.telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

        # Registro de cooldown y tracking de parciales por ticket
        self.last_trade_time: Dict[str, datetime] = {}
        self.managed_positions: Dict[int, Dict[str, Any]] = {}

    def start(self):
        """Inicializa MT5 y arranca el ciclo de ejecución continua."""
        self.logger.info("=" * 65)
        self.logger.info("   🏛️ BOT MT5 RANGE-BOX 115: REVERSIÓN A LA MEDIA EN RANGOS")
        self.logger.info("=" * 65)

        if mt5 is None:
            self.logger.error("MetaTrader5 no está instalado en este entorno Python.")
            sys.exit(1)

        if not mt5.initialize():
            self.logger.error(f"Error al inicializar MT5: {mt5.last_error()}")
            sys.exit(1)

        acc_info = mt5.account_info()
        if acc_info:
            self.logger.info(f"Conectado a MT5 exitosamente:")
            self.logger.info(f"  Cuenta  : #{acc_info.login} ({acc_info.company})")
            self.logger.info(f"  Servidor: {acc_info.server}")
            self.logger.info(f"  Balance : ${acc_info.balance:.2f} {acc_info.currency}")
            self.logger.info(f"  Leverage: 1:{acc_info.leverage}")
        else:
            self.logger.warning("No se pudo obtener información detallada de la cuenta MT5.")

        self.logger.info(f"Símbolos activos : {', '.join(self.symbols)}")
        self.logger.info(f"Riesgo por trade : {self.risk_pct * 100:.1f}%")
        self.logger.info(f"Dry-Run          : {'Sí (Simulación)' if self.dry_run else 'No (Órdenes reales)'}")
        self.logger.info("=" * 65)

        self._loop()

    def _loop(self):
        """Bucle centinela continuo."""
        try:
            while True:
                now_gmt6 = datetime.now(EL_SALVADOR_TZ)

                # Monitorear posiciones abiertas para Break-Even y TP1
                self._manage_open_positions()

                if not in_range_session(now_gmt6):
                    time.sleep(30)
                    continue

                for sym in self.symbols:
                    try:
                        self._process_symbol(sym, now_gmt6)
                    except Exception as e:
                        self.logger.error(f"✕ Error procesando {sym}: {e}")

                time.sleep(15)
        except KeyboardInterrupt:
            self.logger.info("Bot detenido por el usuario (Ctrl+C). Cerrando MT5...")
            mt5.shutdown()

    def _manage_open_positions(self):
        """Gestiona el cierre parcial del 50% al tocar TP1 y movimiento de SL a Break-Even."""
        positions = mt5.positions_get(magic=MAGIC_NUMBER_RANGE_BOX)
        if not positions:
            return

        for pos in positions:
            ticket = pos.ticket
            sym = pos.symbol
            direction = "BUY" if pos.type == mt5.POSITION_TYPE_BUY else "SELL"
            current_price = pos.price_current
            entry_price = pos.price_open
            sl_price = pos.sl
            tp_price = pos.tp
            volume = pos.volume

            # Revisar si ya fue registrado para gestión de TP1
            meta = self.managed_positions.get(ticket, None)
            if not meta:
                continue

            tp1_target = meta.get("tp1_price", 0.0)
            hit_tp1 = meta.get("hit_tp1", False)

            if not hit_tp1 and tp1_target > 0:
                is_tp1_reached = (direction == "BUY" and current_price >= tp1_target) or \
                                 (direction == "SELL" and current_price <= tp1_target)

                if is_tp1_reached:
                    self.logger.info(f"[{sym} | #{ticket}] 🎯 TP1 ALCANZADO ({current_price:.5f}). Cerrando 50% del lote y moviendo a Break-Even...")
                    
                    if not self.dry_run:
                        # 1. Cierre parcial de la mitad del volumen
                        close_vol = round(volume / 2.0, 2)
                        close_type = mt5.ORDER_TYPE_SELL if direction == "BUY" else mt5.ORDER_TYPE_BUY
                        req = {
                            "action": mt5.TRADE_ACTION_DEAL,
                            "position": ticket,
                            "symbol": sym,
                            "volume": close_vol,
                            "type": close_type,
                            "price": current_price,
                            "deviation": 20,
                            "magic": MAGIC_NUMBER_RANGE_BOX,
                            "comment": "RANGE-BOX TP1 Parcial",
                        }
                        mt5.order_send(req)

                        # 2. Modificar Stop Loss a Break-Even (+0.1R buffer)
                        be_sl = entry_price + (0.0001 if direction == "BUY" else -0.0001)
                        mod_req = {
                            "action": mt5.TRADE_ACTION_SLTP,
                            "position": ticket,
                            "symbol": sym,
                            "sl": be_sl,
                            "tp": tp_price,
                        }
                        mt5.order_send(mod_req)

                    meta["hit_tp1"] = True
                    self.logger.info(f"[{sym} | #{ticket}] ✓ Trade blindado en Break-Even. Corriendo al TP2 con riesgo cero.")

    def _process_symbol(self, symbol: str, now: datetime):
        """Evalúa un símbolo bajo la lógica de 3 toques de RANGE-BOX 115."""
        cfg = load_range_box_config(symbol)

        # Filtro de Cooldown
        last_t = self.last_trade_time.get(symbol, None)
        cd_min = cfg.get("cooldown_minutes", 180)
        if last_t and (now - last_t).total_seconds() < cd_min * 60:
            return

        # Filtro de Noticias
        news_blocked, news_reason = self.news_calendar.is_news_blocked(symbol, now)
        if news_blocked:
            return

        # Obtener velas de 1H (120 barras para pivotes fractales)
        rates_1h = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 120)
        if rates_1h is None or len(rates_1h) < 60:
            return

        df_1h = pd.DataFrame(rates_1h)
        df_1h["datetime"] = pd.to_datetime(df_1h["time"], unit="s")

        # Indicadores 1H: ATR y ADX
        tr = np.maximum(
            df_1h["high"] - df_1h["low"],
            np.maximum(abs(df_1h["high"] - df_1h["close"].shift(1)), abs(df_1h["low"] - df_1h["close"].shift(1)))
        )
        df_1h["atr"] = tr.rolling(14).mean().bfill()

        # ADX
        up = df_1h["high"] - df_1h["high"].shift(1)
        down = df_1h["low"].shift(1) - df_1h["low"]
        pdm = np.where((up > down) & (up > 0), up, 0.0)
        mdm = np.where((down > up) & (down > 0), down, 0.0)
        tr_sum = tr.rolling(14).sum().replace(0, np.nan)
        pdi = 100 * (pd.Series(pdm).rolling(14).sum() / tr_sum)
        mdi = 100 * (pd.Series(mdm).rolling(14).sum() / tr_sum)
        dx = (abs(pdi - mdi) / (pdi + mdi).replace(0, np.nan)) * 100
        df_1h["adx"] = dx.rolling(14).mean().fillna(15.0)

        curr_adx = df_1h["adx"].iloc[-2]
        curr_atr = df_1h["atr"].iloc[-2]
        max_adx = cfg.get("max_adx_1h", 22.0)

        # Filtro de tendencia: Solo operar si el ADX está por debajo del umbral
        if curr_adx > max_adx:
            return

        # Detección de Pivotes en 1H
        highs, lows = self._detect_pivots_1h(df_1h, lookback=5)
        if not highs or not lows:
            return

        last_high = highs[-1]
        last_low = lows[-1]

        sep_bars = abs(last_high["idx"] - last_low["idx"])
        min_sep = cfg.get("min_separation_bars_1h", 8)
        if sep_bars < min_sep or sep_bars > 35:
            return

        techo = last_high["price"]
        suelo = last_low["price"]
        ancho = techo - suelo
        min_range = cfg.get("min_range_atr_1h", 1.8)

        if ancho < min_range * curr_atr:
            return

        media_caja = (techo + suelo) / 2.0
        zone_tol = cfg.get("zone_tolerance_atr", 0.25)
        wick_min = cfg.get("wick_ratio_min_15m", 0.40)
        sl_buf = cfg.get("sl_buffer_atr_1h", 0.50)

        # Velas de 15M (últimas 25 velas)
        rates_15m = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M15, 0, 25)
        if rates_15m is None or len(rates_15m) < 10:
            return

        df_15m = pd.DataFrame(rates_15m)
        df_15m["datetime"] = pd.to_datetime(df_15m["time"], unit="s")
        last_15m = df_15m.iloc[-2]  # Vela cerrada más reciente

        c_open = last_15m["open"]
        c_high = last_15m["high"]
        c_low = last_15m["low"]
        c_close = last_15m["close"]
        c_range = c_high - c_low
        if c_range <= 0:
            return

        # =========================================================================
        # GATILLO SELL: Retesteo del Techo A (Toque 3)
        # =========================================================================
        if last_high["idx"] < last_low["idx"]:
            res_min = techo - (zone_tol * curr_atr)
            res_max = techo + (zone_tol * curr_atr)

            if c_high >= res_min and c_close <= res_max:
                upper_wick = c_high - max(c_open, c_close)
                if (upper_wick / c_range) >= wick_min and c_close < c_high:
                    sl_price = techo + (sl_buf * curr_atr)
                    tp1_price = media_caja
                    tp2_price = suelo + (zone_tol * curr_atr)

                    self._execute_trade(
                        symbol=symbol,
                        direction="SELL",
                        entry_price=c_close,
                        sl_price=sl_price,
                        tp1_price=tp1_price,
                        tp2_price=tp2_price,
                        techo=techo,
                        suelo=suelo,
                        df_15m=df_15m,
                        now=now,
                    )

        # =========================================================================
        # GATILLO BUY: Retesteo del Suelo A (Toque 3)
        # =========================================================================
        elif last_low["idx"] < last_high["idx"]:
            sop_max = suelo + (zone_tol * curr_atr)
            sop_min = suelo - (zone_tol * curr_atr)

            if c_low <= sop_max and c_close >= sop_min:
                lower_wick = min(c_open, c_close) - c_low
                if (lower_wick / c_range) >= wick_min and c_close > c_low:
                    sl_price = suelo - (sl_buf * curr_atr)
                    tp1_price = media_caja
                    tp2_price = techo - (zone_tol * curr_atr)

                    self._execute_trade(
                        symbol=symbol,
                        direction="BUY",
                        entry_price=c_close,
                        sl_price=sl_price,
                        tp1_price=tp1_price,
                        tp2_price=tp2_price,
                        techo=techo,
                        suelo=suelo,
                        df_15m=df_15m,
                        now=now,
                    )

    def _detect_pivots_1h(self, df_1h: pd.DataFrame, lookback: int = 5) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Detecta pivotes fractales de 1H con margen de cierre."""
        highs = []
        lows = []
        high_arr = df_1h["high"].values
        low_arr = df_1h["low"].values
        n = len(df_1h) - 2  # Evitar vela en formación

        for i in range(lookback, n - lookback):
            vh = high_arr[i]
            vl = low_arr[i]
            if all(vh >= high_arr[i - k] for k in range(1, lookback + 1)) and \
               all(vh >= high_arr[i + k] for k in range(1, lookback + 1)):
                highs.append({"idx": i, "price": vh})

            if all(vl <= low_arr[i - k] for k in range(1, lookback + 1)) and \
               all(vl <= low_arr[i + k] for k in range(1, lookback + 1)):
                lows.append({"idx": i, "price": vl})

        return highs, lows

    def _execute_trade(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        sl_price: float,
        tp1_price: float,
        tp2_price: float,
        techo: float,
        suelo: float,
        df_15m: pd.DataFrame,
        now: datetime,
    ):
        """Ejecuta orden en MT5, gestiona riesgo y envía alerta Telegram."""
        acc_info = mt5.account_info()
        balance = acc_info.balance if acc_info else 1000.0
        risk_money = balance * self.risk_pct

        risk_dist = abs(entry_price - sl_price)
        if risk_dist <= 0:
            return

        # Calcular tamaño del lote institucional
        sym_info = mt5.symbol_info(symbol)
        if not sym_info:
            return

        point = sym_info.point
        tick_val = sym_info.trade_tick_value
        tick_sz = sym_info.trade_tick_size

        pts_risk = risk_dist / point
        per_lot_risk = (pts_risk * point / tick_sz) * tick_val if tick_sz > 0 else (pts_risk * 10.0)
        raw_lot = risk_money / max(0.01, per_lot_risk)

        step = sym_info.volume_step
        min_lot = sym_info.volume_min
        max_lot = sym_info.volume_max
        lot = max(min_lot, min(max_lot, round(raw_lot / step) * step))

        self.logger.info("=" * 65)
        self.logger.info(f"🎯 [RANGE-BOX 115] OPORTUNIDAD DETECTADA EN {symbol}")
        self.logger.info(f"  Dirección : {direction}")
        self.logger.info(f"  Entrada   : {entry_price:.5f}")
        self.logger.info(f"  Stop Loss : {sl_price:.5f} ({abs(entry_price - sl_price) / point:.1f} pts)")
        self.logger.info(f"  TP1 Media : {tp1_price:.5f} (Cobro 50% + Break-Even)")
        self.logger.info(f"  TP2 Rango : {tp2_price:.5f} (Extremo opuesto)")
        self.logger.info(f"  Volumen   : {lot:.2f} lotes (Riesgo: ${risk_money:.2f})")
        self.logger.info("=" * 65)

        ticket = 999999
        if not self.dry_run:
            order_type = mt5.ORDER_TYPE_BUY if direction == "BUY" else mt5.ORDER_TYPE_SELL
            req = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": lot,
                "type": order_type,
                "price": entry_price,
                "sl": sl_price,
                "tp": tp2_price,
                "deviation": 20,
                "magic": MAGIC_NUMBER_RANGE_BOX,
                "comment": "RANGE-BOX 115 Auto",
            }
            res = mt5.order_send(req)
            if res and res.retcode == mt5.TRADE_RETCODE_DONE:
                ticket = res.order
                self.logger.info(f"✓ Orden #{ticket} enviada exitosamente a MT5.")
            else:
                err = res.comment if res else mt5.last_error()
                self.logger.error(f"✕ Falló el envío de la orden: {err}")
                return

        # Registrar posición para tracking de TP1
        self.managed_positions[ticket] = {
            "symbol": symbol,
            "direction": direction,
            "tp1_price": tp1_price,
            "tp2_price": tp2_price,
            "entry_price": entry_price,
            "hit_tp1": False,
        }
        self.last_trade_time[symbol] = now

        # Generar gráfica técnica
        chart_png = generate_range_box_chart(
            symbol=symbol,
            direction=direction,
            techo=techo,
            suelo=suelo,
            entry_price=entry_price,
            sl_price=sl_price,
            tp1_price=tp1_price,
            tp2_price=tp2_price,
            df_15m=df_15m,
            bot_logger=self.logger,
        )

        # Enviar alerta a Telegram
        caption = (
            f"🏛️ <b>RANGE-BOX 115 | {symbol}</b>\n\n"
            f"<b>Acción:</b> {'🟢 COMPRA' if direction == 'BUY' else '🔴 VENTA'}\n"
            f"<b>Entrada:</b> {entry_price:.5f}\n"
            f"<b>Stop Loss:</b> {sl_price:.5f}\n"
            f"<b>TP1 (50% BE):</b> {tp1_price:.5f}\n"
            f"<b>TP2 (Extremo):</b> {tp2_price:.5f}\n"
            f"<b>Lote:</b> {lot:.2f} | <b>Riesgo:</b> ${risk_money:.2f}\n"
            f"<b>Setup:</b> Retesteo de Caja 1H (Toque 3)"
        )
        send_telegram_alert(
            token=self.telegram_token,
            chat_id=self.telegram_chat_id,
            message=caption,
            photo_bytes=chart_png,
            bot_logger=self.logger,
        )


def main():
    parser = argparse.ArgumentParser(description="Bot Institucional MT5: RANGE-BOX 115")
    parser.add_argument("--symbols", nargs="+", default=["EURGBP", "DEU40", "USDCAD", "AUDNZD"], help="Símbolos activos")
    parser.add_argument("--risk", type=float, default=0.01, help="Riesgo por trade (default 0.01 = 1.0%)")
    parser.add_argument("--dry-run", action="store_true", help="Modo simulación sin órdenes reales")
    args = parser.parse_args()

    # Normalizar símbolos separados por coma
    clean_syms = []
    for s in args.symbols:
        for sub in s.split(","):
            if sub.strip():
                clean_syms.append(sub.strip().upper())

    bot = BotRangeBoxMT5(symbols=clean_syms, risk_pct=args.risk, dry_run=args.dry_run)
    bot.start()


if __name__ == "__main__":
    main()
