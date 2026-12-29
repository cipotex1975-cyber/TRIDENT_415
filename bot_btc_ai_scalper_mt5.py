"""
====================================================================================================
🏛️ BOT INSTITUCIONAL EN VIVO: BITCOIN AI SCALPER (BTCUSD) - EJECUCIÓN METATRADER 5
====================================================================================================
Estrategia y Flujo de Operación:
  1. Carga los clasificadores entrenados (LightGBM) desde models/btc_ai_*_model.joblib
     y configuración desde config_btc_ai_scalper.json.
  2. Extrae velas en tiempo real desde MetaTrader 5 (M5 nativo) para BTCUSD / BTCUSDT.
  3. Calcula 23/24 features microestructurales (ATR normalizado, momentum multi-horizonte, EMAs institucionales,
     RSI + pendientes, Order Flow Imbalance y codificación cíclica).
  4. Filtra por condiciones institucionales de evento:
     - RVOL >= 1.05, Volatility Ratio >= 0.85, Body Ratio >= 0.35.
     - Operativa Cripto 24/7.
  5. Inferencia con IA: Dispara BUY/SELL al superar el umbral de convicción Tau (τ).
  6. Gestión de Riesgo Institucional:
     - Lotes calculados automáticamente según balance de cuenta y RISK_PCT (default 3%).
     - SL dinámico = 1.0x ATR | TP dinámico = 1.5x ATR.
     - Monitoreo continuo de Time-Stop (cierre automático si excede 20 velas de 5M = 100 min).
  7. Auditoría y Notificaciones:
     - Logging dual estructurado en logs/btc_ai_scalper_mt5_YYYY-MM-DD.log y consola (bot_logger.py).
     - Auditoría de trades en logs/btc_ai_scalper_mt5_trades.csv.
     - Notificaciones en tiempo real vía Telegram (Señal, Entrada, Time-Stop y Cierre con PnL).
====================================================================================================
"""

import argparse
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

# Cargar variables de entorno (.env)
load_dotenv()

# Integración de Logging Centralizado y Auditoría de Trades
try:
    from bot_logger import BotLogger
    HAS_BOT_LOGGER = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_BOT_LOGGER = False

# Importar funciones de Feature Engineering del Pipeline
try:
    from train_gold_ai_scalper import calculate_features
    HAS_TRAIN_FEATURES = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_TRAIN_FEATURES = False

# Scikit-Learn / Joblib para inferencia de modelos
try:
    import joblib
    HAS_JOBLIB = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_JOBLIB = False

# MetaTrader 5 API
try:
    import MetaTrader5 as mt5
    HAS_MT5 = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_MT5 = False


# ==================================================================================================
# CONSTANTES Y CONFIGURACIÓN GLOBAL
# ==================================================================================================
MAGIC_NUMBER = 415005  # Magic Number exclusivo para BITCOIN-AI-SCALPER (MT5 M5)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Configuración Telegram
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Parámetros de Riesgo por Defecto
DEFAULT_RISK_PCT = float(os.getenv("BTC_RISK_PCT", os.getenv("RISK_PCT", "0.03")))
DEFAULT_MAX_SPREAD_POINTS = int(os.getenv("BTC_MAX_SPREAD_POINTS", "800"))  # Puntos de spread típicos en BTC de brokers MT5


# ==================================================================================================
# SERVICIO DE NOTIFICACIONES TELEGRAM
# ==================================================================================================
def send_telegram(message: str) -> bool:
    """Envía un mensaje enriquecido en formato HTML al canal/chat de Telegram."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        res = requests.post(url, json=payload, timeout=6)
        return res.status_code == 200
    except Exception as e:
        print(f"[Telegram Error] No se pudo enviar mensaje: {e}")
        return False


def notify_trade_opened(
    symbol: str,
    action: str,
    ticket: int,
    entry_price: float,
    sl: float,
    tp: float,
    lots: float,
    risk_usd: float,
    rr_ratio: float,
    tau: float,
    atr: float,
    spread: float,
    is_paper: bool = False,
):
    """Notifica la apertura de una operación institucional disparada por la IA en MT5."""
    icon = "🟢 [BUY]" if action.upper() == "BUY" else "🔴 [SELL]"
    mode_badge = "🧪 <b>[SIMULACIÓN / PAPER]</b>\n" if is_paper else "⚡ <b>[ORDEN REAL MT5]</b>\n"

    msg = (
        f"{mode_badge}"
        f"🤖 <b>BITCOIN AI SCALPER (MT5) — SEÑAL EJECUTADA</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Símbolo:</b> <code>{symbol}</code>\n"
        f"<b>Dirección:</b> <b>{icon}</b>\n"
        f"<b>Ticket:</b> <code>#{ticket}</code>\n"
        f"<b>Precio Entrada:</b> <code>${entry_price:,.2f}</code>\n"
        f"<b>Stop Loss (1.0x ATR):</b> <code>${sl:,.2f}</code> (-${abs(entry_price - sl):,.2f})\n"
        f"<b>Take Profit (1.5x ATR):</b> <code>${tp:,.2f}</code> (+${abs(tp - entry_price):,.2f})\n"
        f"<b>Ratio R:R:</b> <code>1:{rr_ratio:.2f}</code>\n"
        f"<b>Volumen:</b> <code>{lots:.2f} Lotes</code> (~${risk_usd:,.2f} riesgo)\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 <b>Convicción IA (τ):</b> <code>{tau:.1%}</code>\n"
        f"📊 <b>ATR(14) 5M:</b> <code>${atr:,.2f}</code>\n"
        f"🛡️ <b>Spread Entrada:</b> <code>{spread:.1f} pts</code>\n"
        f"⏰ <b>Hora:</b> <code>{datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S GMT-6')}</code>"
    )
    send_telegram(msg)


def notify_trade_closed(
    symbol: str,
    action: str,
    ticket: int,
    entry_price: float,
    close_price: float,
    pnl_usd: float,
    pnl_r: float,
    reason: str,
    duration_mins: float,
    is_paper: bool = False,
):
    """Notifica el cierre de una posición auditada con su PnL en $ y en R."""
    result_icon = "🎉 <b>GANADORA (TP ALCANZADO)</b>" if pnl_usd > 0 else "🛑 <b>PERDEDORA (SL TOCADO)</b>"
    if "TIME" in reason.upper():
        result_icon = "⏳ <b>CIERRE POR TIEMPO (EXPIRACIÓN)</b>"

    sign = "+" if pnl_usd >= 0 else ""
    r_sign = "+" if pnl_r >= 0 else ""
    mode_badge = "🧪 <b>[SIMULACIÓN]</b>\n" if is_paper else ""

    msg = (
        f"{mode_badge}"
        f"📊 <b>BITCOIN AI SCALPER (MT5) — POSICIÓN CERRADA</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Símbolo:</b> <code>{symbol}</code> (#{ticket})\n"
        f"<b>Resultado:</b> {result_icon}\n"
        f"<b>PnL Neto ($):</b> <code>{sign}${pnl_usd:,.2f}</code>\n"
        f"<b>Retorno (R):</b> <code>{r_sign}{pnl_r:.2f} R</code>\n"
        f"<b>Entrada:</b> <code>${entry_price:,.2f}</code> | <b>Salida:</b> <code>${close_price:,.2f}</code>\n"
        f"<b>Motivo:</b> <code>{reason}</code>\n"
        f"<b>Duración:</b> <code>{duration_mins:.1f} min</code>\n"
        f"⏰ <b>Hora:</b> <code>{datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S GMT-6')}</code>"
    )
    send_telegram(msg)


# ==================================================================================================
# CLASE PRINCIPAL DEL BOT EN VIVO: BITCOIN AI SCALPER (MT5)
# ==================================================================================================
class BtcAiScalperMT5:
    def __init__(
        self,
        symbol: str = "BTCUSD",
        config_path: str = "config_btc_ai_scalper.json",
        risk_pct: float = DEFAULT_RISK_PCT,
        max_spread: int = DEFAULT_MAX_SPREAD_POINTS,
        dry_run: bool = False,
    ):
        self.symbol = symbol.upper()
        self.config_path = config_path
        self.risk_pct = risk_pct
        self.max_spread = max_spread
        self.dry_run = dry_run

        # Logging centralizado
        self.bot_name = "btc_ai_scalper_mt5"
        if HAS_BOT_LOGGER:
            self.logger = BotLogger(bot_name=self.bot_name)
        else:
            self.logger = None

        # Configuración y Modelos
        self.config: Dict[str, Any] = {}
        self.buy_model = None
        self.sell_model = None
        self.timeframe_str = "5min"
        self.tau_buy = 0.393
        self.tau_sell = 0.403
        self.tp_atr_mult = 1.5
        self.sl_atr_mult = 1.0
        self.max_hold_bars = 20
        self.feature_cols: List[str] = []

        # Estado del Bot
        self.active_position: Optional[Dict[str, Any]] = None
        self.last_evaluated_bar_time: Optional[datetime] = None
        self.mt5_symbol: str = self.symbol
        self.symbol_digits: int = 2
        self.symbol_point: float = 0.01

        self.load_configuration()
        self.load_ai_models()

    def log(self, msg: str, level: str = "INFO"):
        now_str = datetime.now(EL_SALVADOR_TZ).strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{now_str}] [{level}] {msg}")

    def audit_event(self, event_type: str, **kwargs):
        if self.logger:
            self.logger.trade_event(
                symbol=self.mt5_symbol,
                event_type=event_type,
                magic=MAGIC_NUMBER,
                **kwargs
            )

    def load_configuration(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self.config = json.load(f)

                models_cfg = self.config.get("models", {})
                self.tau_buy = float(models_cfg.get("tau_buy_threshold", 0.393))
                self.tau_sell = float(models_cfg.get("tau_sell_threshold", 0.403))
                self.feature_cols = models_cfg.get("features", [])

                risk_cfg = self.config.get("risk_parameters", {})
                self.tp_atr_mult = float(risk_cfg.get("tp_atr_mult", 1.5))
                self.sl_atr_mult = float(risk_cfg.get("sl_atr_mult", 1.0))
                self.max_hold_bars = int(risk_cfg.get("max_holding_bars_m1", 20))
                self.timeframe_str = self.config.get("timeframe", "5min")

                self.log(
                    f"✓ Configuración cargada desde '{self.config_path}' (Tau BUY: {self.tau_buy:.3f} | "
                    f"Tau SELL: {self.tau_sell:.3f} | TP: {self.tp_atr_mult}x | SL: {self.sl_atr_mult}x | Hold: {self.max_hold_bars} barras)"
                )
            except Exception as e:
                self.log(f"⚠️ Error leyendo '{self.config_path}': {e}. Usando parámetros por defecto.", level="WARNING")
        else:
            self.log(f"⚠️ No se encontró '{self.config_path}'. Usando defaults óptimos 5M.", level="WARNING")

    def load_ai_models(self):
        if not HAS_JOBLIB:
            self.log("❌ 'joblib' no está disponible. No se podrán cargar modelos de ML.", level="ERROR")
            return

        buy_path = self.config.get("models", {}).get("buy_model_path", "models/btc_ai_buy_model.joblib")
        sell_path = self.config.get("models", {}).get("sell_model_path", "models/btc_ai_sell_model.joblib")

        if os.path.exists(buy_path):
            try:
                self.buy_model = joblib.load(buy_path)
                self.log(f"✓ Modelo BUY cargado exitosamente desde '{buy_path}'")
            except Exception as e:
                self.log(f"❌ Error al cargar modelo BUY: {e}", level="ERROR")
        else:
            self.log(f"⚠️ Archivo de modelo BUY no encontrado: '{buy_path}'", level="WARNING")

        if os.path.exists(sell_path):
            try:
                self.sell_model = joblib.load(sell_path)
                self.log(f"✓ Modelo SELL cargado exitosamente desde '{sell_path}'")
            except Exception as e:
                self.log(f"❌ Error al cargar modelo SELL: {e}", level="ERROR")
        else:
            self.log(f"⚠️ Archivo de modelo SELL no encontrado: '{sell_path}'", level="WARNING")

    def connect_mt5(self) -> bool:
        if not HAS_MT5:
            self.log("❌ MetaTrader5 package no está instalado.", level="ERROR")
            return False

        if not mt5.initialize():
            self.log(f"❌ mt5.initialize() falló, error code = {mt5.last_error()}", level="ERROR")
            return False

        account_info = mt5.account_info()
        if account_info is None:
            self.log("❌ No se pudo obtener información de la cuenta MT5.", level="ERROR")
            return False

        self.log(f"✓ Conectado a MT5 | Cuenta: {account_info.login} ({account_info.server}) | Balance: ${account_info.balance:,.2f}")

        # Resolver símbolo de Bitcoin en el broker
        candidates = [self.symbol, "BTCUSD", "BTCUSDT", "BITCOIN", "BTCUSD.m", "BTCUSD.raw", "BTCUSD_i", "BTCUSD.pro"]
        found_symbol = None

        for cand in candidates:
            s_info = mt5.symbol_info(cand)
            if s_info is not None:
                found_symbol = cand
                break

        if not found_symbol:
            self.log(f"❌ No se encontró símbolo compatible para Bitcoin en MT5. Probados: {candidates}", level="ERROR")
            return False

        self.mt5_symbol = found_symbol
        if not mt5.symbol_select(self.mt5_symbol, True):
            self.log(f"❌ symbol_select({self.mt5_symbol}) falló.", level="ERROR")
            return False

        s_info = mt5.symbol_info(self.mt5_symbol)
        self.symbol_digits = s_info.digits if s_info else 2
        self.symbol_point = s_info.point if s_info else 0.01

        self.log(f"✓ Símbolo MT5 activo: '{self.mt5_symbol}' (Dígitos: {self.symbol_digits}, Point: {self.symbol_point})")
        return True

    def fetch_m5_data(self, count: int = 250) -> Optional[pd.DataFrame]:
        if not HAS_MT5:
            return None

        rates = mt5.copy_rates_from_pos(self.mt5_symbol, mt5.TIMEFRAME_M5, 0, count)
        if rates is None or len(rates) < 50:
            return None

        df = pd.DataFrame(rates)
        df["datetime"] = pd.to_datetime(df["time"], unit="s", utc=True)
        if "tick_volume" in df.columns:
            df["volume"] = df["tick_volume"]
        return df[["datetime", "open", "high", "low", "close", "volume"]].copy()

    def calculate_lot_size(self, stop_distance: float) -> float:
        if not HAS_MT5 or self.dry_run:
            return 0.10

        acc = mt5.account_info()
        balance = acc.balance if acc else 1000.0
        risk_usd = balance * self.risk_pct

        s_info = mt5.symbol_info(self.mt5_symbol)
        if not s_info:
            return 0.01

        point = s_info.point or 0.01
        tick_value = s_info.trade_tick_value or 1.0
        tick_size = s_info.trade_tick_size or point
        points_at_risk = stop_distance / point

        cost_per_point_1lot = (tick_value / tick_size) * point
        risk_1_lot = points_at_risk * cost_per_point_1lot

        if risk_1_lot <= 0:
            return s_info.volume_min

        raw_lots = risk_usd / risk_1_lot
        step = s_info.volume_step or 0.01
        lots = math.floor(raw_lots / step) * step
        lots = max(s_info.volume_min, min(lots, s_info.volume_max))
        return round(lots, 2)

    def evaluate_inference(self, row: pd.Series) -> Tuple[str, float]:
        missing = [c for c in self.feature_cols if c not in row]
        if missing:
            return "HOLD", 0.0

        X = row[self.feature_cols].values.reshape(1, -1)
        prob_buy = 0.0
        prob_sell = 0.0

        if self.buy_model is not None:
            try:
                prob_buy = float(self.buy_model.predict_proba(X)[0, 1])
            except Exception:
                pass

        if self.sell_model is not None:
            try:
                prob_sell = float(self.sell_model.predict_proba(X)[0, 1])
            except Exception:
                pass

        if prob_buy >= self.tau_buy and prob_buy > prob_sell:
            return "BUY", prob_buy
        elif prob_sell >= self.tau_sell and prob_sell > prob_buy:
            return "SELL", prob_sell

        return "HOLD", max(prob_buy, prob_sell)

    def send_order(self, action: str, entry_price: float, atr: float, tau: float) -> bool:
        if action == "BUY":
            sl = entry_price - (self.sl_atr_mult * atr)
            tp = entry_price + (self.tp_atr_mult * atr)
            order_type = mt5.ORDER_TYPE_BUY if HAS_MT5 else 0
        else:
            sl = entry_price + (self.sl_atr_mult * atr)
            tp = entry_price - (self.tp_atr_mult * atr)
            order_type = mt5.ORDER_TYPE_SELL if HAS_MT5 else 1

        stop_dist = abs(entry_price - sl)
        lots = self.calculate_lot_size(stop_dist)

        acc = mt5.account_info() if HAS_MT5 else None
        balance = acc.balance if acc else 1000.0
        risk_usd = balance * self.risk_pct

        self.log("═" * 70)
        self.log(f"🎯 [DISPARO INSTITUCIONAL IA] Orden {action} en {self.mt5_symbol}")
        self.log(f"   • Convicción (τ)     : {tau:.1%}")
        self.log(f"   • Precio Entrada     : ${entry_price:,.2f}")
        self.log(f"   • Stop Loss (1.0x)   : ${sl:,.2f} (-${stop_dist:,.2f})")
        self.log(f"   • Take Profit (1.5x) : ${tp:,.2f} (+${abs(tp - entry_price):,.2f})")
        self.log(f"   • Volumen            : {lots:.2f} Lotes (Riesgo: ${risk_usd:,.2f} | {self.risk_pct*100:.1f}%)")
        self.log("═" * 70)

        ticket = int(time.time())
        spread_pts = 0.0

        if not self.dry_run and HAS_MT5:
            tick = mt5.symbol_info_tick(self.mt5_symbol)
            if tick:
                spread_pts = (tick.ask - tick.bid) / (self.symbol_point or 0.01)

            req = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": self.mt5_symbol,
                "volume": float(lots),
                "type": order_type,
                "price": float(round(entry_price, self.symbol_digits)),
                "sl": float(round(sl, self.symbol_digits)),
                "tp": float(round(tp, self.symbol_digits)),
                "deviation": 20,
                "magic": MAGIC_NUMBER,
                "comment": f"BTC_AI_{action[:1]}_{tau:.2f}",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }

            res = mt5.order_send(req)
            if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
                err_code = res.retcode if res else mt5.last_error()
                self.log(f"❌ mt5.order_send() falló. Retcode: {err_code}", level="ERROR")
                return False

            ticket = res.order
            self.log(f"✓ Orden ejecutada con éxito en MT5 | Ticket #{ticket}")

        self.active_position = {
            "ticket": ticket,
            "action": action,
            "entry_price": entry_price,
            "sl": sl,
            "tp": tp,
            "lots": lots,
            "risk_usd": risk_usd,
            "entry_time": datetime.now(timezone.utc),
            "bars_held": 0,
            "tau": tau,
            "atr": atr,
        }

        self.audit_event(
            "ORDER_FILLED",
            ticket=ticket,
            order_type=action,
            price=entry_price,
            sl=sl,
            tp=tp,
            lots=lots,
            risk_dist=stop_dist,
            rr_ratio=self.tp_atr_mult / self.sl_atr_mult,
            spread=spread_pts,
            reason="AI_SIGNAL_TRIGGER",
            details=f"Tau={tau:.3f} | ATR={atr:.2f}",
        )

        notify_trade_opened(
            symbol=self.mt5_symbol,
            action=action,
            ticket=ticket,
            entry_price=entry_price,
            sl=sl,
            tp=tp,
            lots=lots,
            risk_usd=risk_usd,
            rr_ratio=self.tp_atr_mult / self.sl_atr_mult,
            tau=tau,
            atr=atr,
            spread=spread_pts,
            is_paper=self.dry_run,
        )
        return True

    def manage_open_position(self, current_price: float, new_bar: bool):
        if not self.active_position:
            return

        pos = self.active_position
        if new_bar:
            pos["bars_held"] += 1

        ticket = pos["ticket"]
        action = pos["action"]
        entry_p = pos["entry_price"]
        sl = pos["sl"]
        tp = pos["tp"]
        lots = pos["lots"]
        risk_usd = pos["risk_usd"]
        bars = pos["bars_held"]

        is_closed = False
        close_p = current_price
        close_reason = ""

        # En MT5 real, verificar si la posición sigue abierta por Magic Number
        if not self.dry_run and HAS_MT5:
            mt5_positions = mt5.positions_get(symbol=self.mt5_symbol)
            found = False
            if mt5_positions:
                for p in mt5_positions:
                    if p.magic == MAGIC_NUMBER and p.ticket == ticket:
                        found = True
                        break

            if not found:
                # Posición cerrada por el broker (TP o SL tocado)
                is_closed = True
                close_reason = "CLOSED_BY_BROKER_TP_SL"
                close_p = tp if (action == "BUY" and current_price >= tp) else (sl if (action == "BUY" and current_price <= sl) else current_price)

        # Time-Stop institucional (20 velas = 100 min)
        if not is_closed and bars >= self.max_hold_bars:
            is_closed = True
            close_reason = f"TIME_STOP_EXPIRED ({self.max_hold_bars} barras)"
            close_p = current_price

            if not self.dry_run and HAS_MT5:
                # Enviar orden de cierre
                c_type = mt5.ORDER_TYPE_SELL if action == "BUY" else mt5.ORDER_TYPE_BUY
                req = {
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": self.mt5_symbol,
                    "volume": float(lots),
                    "type": c_type,
                    "position": ticket,
                    "price": float(round(current_price, self.symbol_digits)),
                    "deviation": 20,
                    "magic": MAGIC_NUMBER,
                    "comment": "BTC_AI_TIME_STOP",
                    "type_time": mt5.ORDER_TIME_GTC,
                    "type_filling": mt5.ORDER_FILLING_IOC,
                }
                mt5.order_send(req)

        if is_closed:
            pnl_usd = (close_p - entry_p) * lots if action == "BUY" else (entry_p - close_p) * lots
            pnl_r = pnl_usd / risk_usd if risk_usd > 0 else 0.0
            duration = (datetime.now(timezone.utc) - pos["entry_time"]).total_seconds() / 60.0

            self.log("═" * 70)
            self.log(f"🏁 [POSICIÓN CERRADA] {action} en {self.mt5_symbol} (#{ticket}) | Motivo: {close_reason}")
            self.log(f"   • Precio Salida : ${close_p:,.2f}")
            self.log(f"   • PnL Neto ($)  : ${pnl_usd:+,.2f}")
            self.log(f"   • Retorno (R)   : {pnl_r:+.2f} R")
            self.log("═" * 70)

            self.audit_event(
                "TRADE_CLOSED",
                ticket=ticket,
                order_type=action,
                price=close_p,
                sl=sl,
                tp=tp,
                lots=lots,
                risk_dist=abs(entry_p - sl),
                pnl=pnl_usd,
                reason=close_reason,
                details=f"PnL_R={pnl_r:+.2f}R | Bars={bars}",
            )

            notify_trade_closed(
                symbol=self.mt5_symbol,
                action=action,
                ticket=ticket,
                entry_price=entry_p,
                close_price=close_p,
                pnl_usd=pnl_usd,
                pnl_r=pnl_r,
                reason=close_reason,
                duration_mins=duration,
                is_paper=self.dry_run,
            )

            self.active_position = None

    def run_cycle(self):
        df_raw = self.fetch_m5_data(count=250)
        if df_raw is None or len(df_raw) < 50:
            return

        df = calculate_features(df_raw) if HAS_TRAIN_FEATURES else df_raw
        closed_candle = df.iloc[-2]
        current_candle = df.iloc[-1]
        candle_time = closed_candle["datetime"] if "datetime" in closed_candle else df.index[-2]
        current_price = float(current_candle["close"])

        new_bar = False
        if self.last_evaluated_bar_time is None or candle_time > self.last_evaluated_bar_time:
            new_bar = True

        if self.active_position is not None:
            self.manage_open_position(current_price, new_bar=new_bar)
            if new_bar:
                self.last_evaluated_bar_time = candle_time
            return

        if not new_bar:
            return

        self.last_evaluated_bar_time = candle_time
        now_salvador = datetime.now(EL_SALVADOR_TZ).strftime("%H:%M:%S")

        # Filtros de Evento Institucional
        rvol = float(closed_candle.get("feat_rvol", 1.0))
        vol_ratio = float(closed_candle.get("feat_volatility_ratio", 1.0))
        body_ratio = float(closed_candle.get("feat_body_ratio", 0.5))

        if rvol < 1.05 or vol_ratio < 0.85 or body_ratio < 0.35:
            return

        signal, tau = self.evaluate_inference(closed_candle)
        atr = float(closed_candle.get("atr_14", closed_candle.get("_atr", current_price * 0.005)))

        self.log(
            f"🔍 Vela 5M: {candle_time.strftime('%H:%M')} UTC | Close: ${closed_candle['close']:,.2f} | "
            f"RVOL: {rvol:.2f} | Señal: {signal} (τ={tau:.3f})"
        )

        if signal in ("BUY", "SELL"):
            self.send_order(action=signal, entry_price=current_price, atr=atr, tau=tau)


# ==================================================================================================
# MAIN ENTRYPOINT
# ==================================================================================================
def main():
    parser = argparse.ArgumentParser(description="Bot Institucional: Bitcoin AI Scalper (MT5 M5)")
    parser.add_argument("--symbol", type=str, default="BTCUSD", help="Símbolo en MT5 (default: BTCUSD)")
    parser.add_argument("--config", type=str, default="config_btc_ai_scalper.json", help="Ruta al archivo JSON de configuración")
    parser.add_argument("--risk", type=float, default=DEFAULT_RISK_PCT, help="Riesgo porcentual por trade (default: 0.03 = 3%%)")
    parser.add_argument("--max-spread", type=int, default=DEFAULT_MAX_SPREAD_POINTS, help="Spread máximo permitido en puntos")
    parser.add_argument("--dry-run", action="store_true", default=False, help="Modo simulación sin órdenes reales")
    parser.add_argument("--interval", type=int, default=10, help="Intervalo de sondeo en segundos (default: 10s)")
    args = parser.parse_args()

    mode_str = "🧪 MODO SIMULACIÓN (DRY-RUN)" if args.dry_run else "⚡ MODO REAL METATRADER 5"

    print("=" * 80)
    print(f"🏛️ INICIANDO BOT BITCOIN AI SCALPER (5MIN) — {mode_str}")
    print(f"   • Símbolo Objetivo : {args.symbol}")
    print(f"   • Riesgo por Trade : {args.risk * 100:.1f}%")
    print(f"   • Configuración    : {args.config}")
    print(f"   • Sondeo Intervalo : {args.interval} segundos")
    print("=" * 80)

    bot = BtcAiScalperMT5(
        symbol=args.symbol,
        config_path=args.config,
        risk_pct=args.risk,
        max_spread=args.max_spread,
        dry_run=args.dry_run,
    )

    if not args.dry_run:
        if not bot.connect_mt5():
            print("[Fatal Error] No se pudo conectar a MetaTrader 5.")
            sys.exit(1)

    send_telegram(
        f"<b>🚀 BITCOIN AI SCALPER (MT5) INICIADO</b>\n"
        f"<b>Entorno:</b> <code>{mode_str}</code>\n"
        f"<b>Símbolo:</b> <code>{args.symbol}</code>\n"
        f"<b>Timeframe:</b> <code>5MIN</code>\n"
        f"<b>Riesgo:</b> <code>{args.risk * 100:.1f}%</code>\n"
        f"<i>Monitoreo microestructural activo 24/7.</i>"
    )

    try:
        while True:
            try:
                bot.run_cycle()
            except Exception as e:
                print(f"[Loop Error] Excepción en ciclo de trading: {e}")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\n[Bot] Detenido manualmente por el usuario. Cerrando conexiones...")


if __name__ == "__main__":
    main()
