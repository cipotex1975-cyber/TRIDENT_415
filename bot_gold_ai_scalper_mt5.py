"""
====================================================================================================
🏛️ BOT INSTITUCIONAL EN VIVO: GOLD AI SCALPER (XAUUSD) - EJECUCIÓN MT5
====================================================================================================
Estrategia y Flujo de Operación:
  1. Carga los clasificadores entrenados (LightGBM) desde models/ y configuración desde config_gold_ai_scalper.json.
  2. Extrae velas en tiempo real desde MetaTrader 5 (M5 nativo).
  3. Calcula 23 features microestructurales (ATR normalizado, momentum multi-horizonte, EMAs institucionales,
     RSI + pendientes, Order Flow Imbalance y codificación cíclica de sesión).
  4. Filtra por condiciones institucionales:
     - Sesión Londres / Nueva York (07:00 a 19:00 UTC / 01:00 a 13:00 GMT-6).
     - Filtro de Evento: RVOL >= 1.05 y Volatility Ratio.
     - Filtro de Noticias de Alto Impacto (news_filter.py) y Spread Máximo.
  5. Inferencia con IA: Dispara BUY/SELL al superar el umbral de convicción Tau (τ).
  6. Gestión de Riesgo Institucional:
     - Lotes calculados automáticamente según balance de cuenta y RISK_PCT (default 1%).
     - SL dinámico = 1.0x ATR | TP dinámico = 1.6x ATR.
     - Monitoreo continuo de Time-Stop (exhalación temporal a las N velas).
  7. Auditoría y Notificaciones:
     - Logging dual estructurado en logs/gold_ai_scalper_YYYY-MM-DD.log y consola (bot_logger.py).
     - Auditoría de trades en logs/gold_ai_scalper_trades.csv.
     - Notificaciones en tiempo real vía Telegram (Señal, Entrada, Cierre con PnL).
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

# Integración del Filtro de Noticias y Spread
try:
    from news_filter import EconomicCalendar, is_spread_acceptable
    HAS_NEWS_FILTER = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_NEWS_FILTER = False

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
MAGIC_NUMBER = 415003  # Magic Number exclusivo para GOLD-AI-SCALPER (M5)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Horarios Institucionales Londres y Nueva York (GMT-6)
# Londres: 01:30 a 04:30 GMT-6 (07:30 a 10:30 UTC)
# Nueva York: 06:30 a 13:00 GMT-6 (12:30 a 19:00 UTC)
SESSIONS_GMT6 = [
    (dtime(1, 0), dtime(4, 30)),   # Londres
    (dtime(6, 30), dtime(13, 0)),  # Nueva York
]

# Configuración Telegram
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Parámetros de Riesgo por Defecto
DEFAULT_RISK_PCT = float(os.getenv("RISK_PCT", "0.01"))
DEFAULT_MAX_SPREAD_POINTS = int(os.getenv("MAX_SPREAD_POINTS", "35"))  # 35 puntos = $0.35 spread en Oro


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
    """Notifica la apertura de una operación institucional disparada por la IA."""
    icon = "🟢 [BUY]" if action.upper() == "BUY" else "🔴 [SELL]"
    mode_badge = "🧪 <b>[SIMULACIÓN / PAPER]</b>\n" if is_paper else "⚡ <b>[ORDEN REAL MT5]</b>\n"
    
    msg = (
        f"{mode_badge}"
        f"🏛️ <b>GOLD AI SCALPER — SEÑAL EJECUTADA</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Símbolo:</b> <code>{symbol}</code>\n"
        f"<b>Dirección:</b> <b>{icon}</b>\n"
        f"<b>Ticket:</b> <code>#{ticket}</code>\n"
        f"<b>Precio Entrada:</b> <code>{entry_price:.2f}</code>\n"
        f"<b>Stop Loss:</b> <code>{sl:.2f}</code> (-{abs(entry_price - sl):.2f})\n"
        f"<b>Take Profit:</b> <code>{tp:.2f}</code> (+{abs(tp - entry_price):.2f})\n"
        f"<b>Ratio R:R:</b> <code>1:{rr_ratio:.2f}</code>\n"
        f"<b>Volumen:</b> <code>{lots:.2f} Lotes</code> (~${risk_usd:.2f} riesgo)\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🧠 <b>Convicción IA (τ):</b> <code>{tau:.1%}</code>\n"
        f"📊 <b>ATR(14) 5M:</b> <code>${atr:.2f}</code>\n"
        f"🛡️ <b>Spread Entrada:</b> <code>{spread:.1f} pts (${spread*0.01:.2f})</code>\n"
        f"⏰ <b>Hora:</b> <code>{datetime.now(EL_SALVADOR_TZ).strftime('%H:%M:%S GMT-6')}</code>"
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
        f"📊 <b>GOLD AI SCALPER — POSICIÓN CERRADA</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Símbolo:</b> <code>{symbol}</code> (#{ticket})\n"
        f"<b>Resultado:</b> {result_icon}\n"
        f"<b>PnL Neto ($):</b> <code>{sign}${pnl_usd:.2f}</code>\n"
        f"<b>Retorno (R):</b> <code>{r_sign}{pnl_r:.2f} R</code>\n"
        f"<b>Entrada:</b> <code>{entry_price:.2f}</code> | <b>Salida:</b> <code>{close_price:.2f}</code>\n"
        f"<b>Motivo:</b> <code>{reason}</code>\n"
        f"<b>Duración:</b> <code>{duration_mins:.1f} min</code>\n"
        f"⏰ <b>Hora:</b> <code>{datetime.now(EL_SALVADOR_TZ).strftime('%H:%M:%S GMT-6')}</code>"
    )
    send_telegram(msg)


# ==================================================================================================
# CLASE PRINCIPAL DEL BOT EN VIVO
# ==================================================================================================
class GoldAiScalperBot:
    """Bot de Trading Institucional con Machine Learning para Oro (XAUUSD) en MetaTrader 5."""

    def __init__(
        self,
        symbol: str = "GOLD",
        config_path: str = "config_gold_ai_scalper.json",
        risk_pct: float = DEFAULT_RISK_PCT,
        max_spread: int = DEFAULT_MAX_SPREAD_POINTS,
        dry_run: bool = False,
        news_filter: bool = True,
    ):
        self.symbol = symbol.upper()
        self.config_path = config_path
        self.risk_pct = risk_pct
        self.max_spread = max_spread
        self.dry_run = dry_run
        self.news_filter_enabled = news_filter
        
        # Inicializar Sistema de Logging y Auditoría
        self.bot_name = "gold_ai_scalper"
        if HAS_BOT_LOGGER:
            self.logger = BotLogger(bot_name=self.bot_name)
        else:
            self.logger = None

        # Calendario Económico
        self.calendar = EconomicCalendar() if (HAS_NEWS_FILTER and self.news_filter_enabled) else None

        # Modelos y Configuración
        self.config: Dict[str, Any] = {}
        self.buy_model = None
        self.sell_model = None
        self.timeframe_str = "5min"
        self.tau_buy = 0.42
        self.tau_sell = 0.42
        self.tp_atr_mult = 1.6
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
        """Escribe un mensaje en consola y en el log diario."""
        now_str = datetime.now(EL_SALVADOR_TZ).strftime("%Y-%m-%d %H:%M:%S")
        formatted = f"[{now_str}] [{level}] {msg}"
        print(formatted)

    def audit_event(self, event_type: str, **kwargs):
        """Registra un evento estructurado en el archivo CSV de auditoría."""
        if self.logger:
            self.logger.trade_event(
                symbol=self.mt5_symbol,
                event_type=event_type,
                magic=MAGIC_NUMBER,
                **kwargs
            )

    # ----------------------------------------------------------------------------------------------
    # 1. CARGA DE CONFIGURACIÓN Y MODELOS ML
    # ----------------------------------------------------------------------------------------------
    def load_configuration(self):
        """Carga parámetros cuantitativos desde config_gold_ai_scalper.json."""
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self.config = json.load(f)
                
                models_cfg = self.config.get("models", {})
                self.tau_buy = float(models_cfg.get("tau_buy_threshold", 0.42))
                self.tau_sell = float(models_cfg.get("tau_sell_threshold", 0.42))
                self.feature_cols = models_cfg.get("features", [])
                
                risk_cfg = self.config.get("risk_parameters", {})
                self.tp_atr_mult = float(risk_cfg.get("tp_atr_mult", 1.6))
                self.sl_atr_mult = float(risk_cfg.get("sl_atr_mult", 1.0))
                self.max_hold_bars = int(risk_cfg.get("max_holding_bars_m1", 20))
                self.timeframe_str = self.config.get("timeframe", "5min")
                
                self.log(f"✓ Configuración cargada desde '{self.config_path}' (Timeframe: {self.timeframe_str} | Tau BUY: {self.tau_buy:.3f} | Tau SELL: {self.tau_sell:.3f} | TP: {self.tp_atr_mult}x | SL: {self.sl_atr_mult}x)")
            except Exception as e:
                self.log(f"⚠️ Error leyendo '{self.config_path}': {e}. Usando parámetros por defecto.", level="WARNING")
        else:
            self.log(f"⚠️ No se encontró '{self.config_path}'. Usando defaults óptimos 5M.", level="WARNING")

    def load_ai_models(self):
        """Carga los clasificadores entrenados desde disco."""
        if not HAS_JOBLIB:
            self.log("✕ [Error] 'joblib' no está instalado. Ejecuta: pip install joblib scikit-learn lightgbm", level="ERROR")
            return

        buy_path = self.config.get("models", {}).get("buy_model_path", os.path.join("models", "gold_ai_buy_model.joblib"))
        sell_path = self.config.get("models", {}).get("sell_model_path", os.path.join("models", "gold_ai_sell_model.joblib"))

        if not os.path.exists(buy_path) or not os.path.exists(sell_path):
            self.log(f"✕ [Error] No se encontraron los modelos en '{buy_path}' o '{sell_path}'.", level="ERROR")
            self.log("   Ejecuta primero: python train_gold_ai_scalper.py --csv data\\GOLD_1min_6y.csv --timeframe 5min")
            return

        try:
            self.buy_model = joblib.load(buy_path)
            self.sell_model = joblib.load(sell_path)
            self.log(f"✓ Modelos de Inteligencia Artificial cargados exitosamente:\n   • BUY : {buy_path}\n   • SELL: {sell_path}")
        except Exception as e:
            self.log(f"✕ Error cargando modelos de IA: {e}", level="ERROR")

    # ----------------------------------------------------------------------------------------------
    # 2. CONEXIÓN Y DETECCIÓN EN METATRADER 5
    # ----------------------------------------------------------------------------------------------
    def init_mt5(self) -> bool:
        """Inicializa MetaTrader 5 y detecta el símbolo exacto del broker (ej. GOLD, XAUUSD, XAUUSD.a)."""
        if not HAS_MT5:
            if not self.dry_run:
                self.log("✕ [Error] La librería MetaTrader5 no está instalada. Ejecuta: pip install MetaTrader5", level="ERROR")
                return False
            else:
                self.log("🧪 Modo Simulación: Continuando sin conexión física a MT5.", level="INFO")
                return True

        if not mt5.initialize():
            self.log(f"✕ Error inicializando MetaTrader 5: {mt5.last_error()}", level="ERROR")
            return False

        account = mt5.account_info()
        if account:
            self.log(f"✓ Conectado a MT5 | Cuenta #{account.login} | Servidor: {account.server} | Balance: ${account.balance:,.2f} {account.currency}")
        else:
            self.log("⚠️ Conectado a MT5 pero no se pudo obtener información de cuenta.", level="WARNING")

        # Detección inteligente del símbolo de Oro
        candidates = [self.symbol, "GOLD", "XAUUSD", "GOLD.a", "XAUUSD.a", "GOLDm", "XAUUSDm", "GOLD.raw", "XAUUSD.raw"]
        found_symbol = None

        for cand in candidates:
            s_info = mt5.symbol_info(cand)
            if s_info is not None:
                found_symbol = cand
                if not s_info.visible:
                    mt5.symbol_select(cand, True)
                self.mt5_symbol = cand
                self.symbol_digits = s_info.digits
                self.symbol_point = s_info.point or (10 ** -s_info.digits)
                break

        if not found_symbol:
            self.log(f"✕ No se encontró el símbolo de Oro en MT5 entre los candidatos: {candidates}", level="ERROR")
            return False

        self.log(f"✓ Símbolo activo configurado: '{self.mt5_symbol}' (Dígitos: {self.symbol_digits}, Point: {self.symbol_point})")
        return True

    # ----------------------------------------------------------------------------------------------
    # 3. EXTRACCIÓN DE VELAS Y FEATURE ENGINEERING EN TIEMPO REAL
    # ----------------------------------------------------------------------------------------------
    def fetch_live_data(self, bars_count: int = 250) -> Optional[pd.DataFrame]:
        """Descarga las últimas N velas M5 directamente de MT5."""
        if not HAS_MT5 or mt5 is None:
            return None

        # Temporalidad MT5: M5
        rates = mt5.copy_rates_from_pos(self.mt5_symbol, mt5.TIMEFRAME_M5, 0, bars_count)
        if rates is None or len(rates) < 100:
            self.log(f"⚠️ No se pudieron obtener suficientes velas de {self.mt5_symbol}.", level="WARNING")
            return None

        df = pd.DataFrame(rates)
        df["datetime"] = pd.to_datetime(df["time"], unit="s")
        df = df.rename(columns={"tick_volume": "volume"})
        df = df[["datetime", "open", "high", "low", "close", "volume"]]
        return df

    def compute_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calcula las 23 variables predictivas del modelo de Machine Learning."""
        if HAS_TRAIN_FEATURES:
            return calculate_features(df)
        
        # Fallback de Feature Engineering
        df = df.copy()
        high = df["high"]
        low = df["low"]
        close = df["close"]
        open_ = df["open"]
        vol = df["volume"]

        prev_close = close.shift(1)
        tr = np.maximum(high - low, np.maximum((high - prev_close).abs(), (low - prev_close).abs()))
        df["atr_14"] = tr.rolling(14).mean()
        df["atr_50"] = tr.rolling(50).mean()

        candle_range = (high - low).replace(0, 1e-6)
        body = (close - open_).abs()
        df["feat_body_ratio"] = body / candle_range
        df["feat_upper_wick"] = (high - np.maximum(open_, close)) / candle_range
        df["feat_lower_wick"] = (np.minimum(open_, close) - low) / candle_range

        df["feat_atr_norm"] = df["atr_14"] / close
        df["feat_volatility_ratio"] = df["atr_14"] / df["atr_50"].replace(0, 1e-6)

        for w in [1, 2, 3, 5, 8, 13]:
            df[f"feat_ret_{w}"] = np.log(close / close.shift(w)).fillna(0)

        for ema_p in [9, 21, 50, 200]:
            ema_val = close.ewm(span=ema_p, adjust=False).mean()
            df[f"feat_dist_ema_{ema_p}"] = (close - ema_val) / df["atr_14"].replace(0, 1e-6)

        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean().replace(0, 1e-6)
        rs = gain / loss
        df["feat_rsi_14"] = 100 - (100 / (1 + rs))
        df["feat_rsi_slope_3"] = df["feat_rsi_14"] - df["feat_rsi_14"].shift(3)

        vol_ma = vol.rolling(20).mean().replace(0, 1e-6)
        df["feat_rvol"] = vol / vol_ma

        buying_pressure = (close - low) / candle_range
        selling_pressure = (high - close) / candle_range
        df["feat_orderflow_imbalance"] = (buying_pressure - selling_pressure) * df["feat_rvol"]

        hours = df["datetime"].dt.hour + df["datetime"].dt.minute / 60.0
        df["feat_sin_hour"] = np.sin(2 * np.pi * hours / 24.0)
        df["feat_cos_hour"] = np.cos(2 * np.pi * hours / 24.0)

        return df

    # ----------------------------------------------------------------------------------------------
    # 4. FILTROS INSTITUCIONALES (SESIÓN, NOTICIAS, SPREAD)
    # ----------------------------------------------------------------------------------------------
    def is_in_trading_session(self, dt: datetime) -> bool:
        """Verifica si la hora actual corresponde a la ventana de Londres o Nueva York."""
        current_time = dt.time()
        for start_t, end_t in SESSIONS_GMT6:
            if start_t <= current_time <= end_t:
                return True
        return False

    def is_spread_valid(self) -> Tuple[bool, float]:
        """Comprueba que el spread del broker no exceda el umbral de seguridad."""
        if not HAS_MT5 or mt5 is None or self.dry_run:
            return True, 15.0

        tick = mt5.symbol_info_tick(self.mt5_symbol)
        if not tick:
            return False, 999.0

        spread_pts = round((tick.ask - tick.bid) / self.symbol_point, 1)
        if spread_pts > self.max_spread:
            self.log(f"🛡️ [Filtro Spread] Spread de {self.mt5_symbol} muy alto ({spread_pts:.1f} pts > máx {self.max_spread} pts). Entrada bloqueada.", level="WARNING")
            self.audit_event("ORDER_BLOCKED", spread=int(spread_pts), reason=f"Spread excesivo: {spread_pts} pts > {self.max_spread}")
            return False, spread_pts

        return True, spread_pts

    def is_news_blocked(self, dt_utc: datetime) -> bool:
        """Verifica el calendario económico para evitar volatilidad errática en noticias de alto impacto."""
        if not self.calendar or not self.news_filter_enabled:
            return False

        blocked, reason = self.calendar.is_news_blocked(self.mt5_symbol, dt_utc)
        if blocked:
            self.log(f"📰 [Filtro Noticias] Entrada bloqueada por evento macroeconómico: {reason}", level="WARNING")
            self.audit_event("ORDER_BLOCKED", reason=f"Noticia Alto Impacto: {reason}")
            return True
        return False

    # ----------------------------------------------------------------------------------------------
    # 5. GESTIÓN DE RIESGO Y CÁLCULO DE LOTAJE
    # ----------------------------------------------------------------------------------------------
    def calculate_lot_size(self, risk_usd: float, sl_distance: float) -> float:
        """Calcula el volumen exacto en lotes para arriesgar exactamente risk_usd con el SL dado."""
        if not HAS_MT5 or mt5 is None or self.dry_run:
            # En Oro (1 lote = 100 oz), 1.00 USD de movimiento en 1 lote = $100
            lot = risk_usd / (sl_distance * 100.0)
            return max(0.01, min(10.0, round(lot, 2)))

        sym_info = mt5.symbol_info(self.mt5_symbol)
        if not sym_info:
            return 0.01

        contract_size = sym_info.trade_contract_size or 100.0
        tick_value = sym_info.trade_tick_value or 1.0
        tick_size = sym_info.trade_tick_size or 0.01

        # Pérdida en USD por 1 lote = (sl_distance / tick_size) * tick_value
        loss_per_lot = (sl_distance / tick_size) * tick_value
        if loss_per_lot <= 0:
            return sym_info.volume_min or 0.01

        raw_lot = risk_usd / loss_per_lot
        step = sym_info.volume_step or 0.01
        min_lot = sym_info.volume_min or 0.01
        max_lot = sym_info.volume_max or 50.0

        lot = round(raw_lot / step) * step
        
        # Límite de seguridad: máximo 0.50 lotes por cada $1,000 de balance
        acc = mt5.account_info()
        if acc and acc.balance > 0:
            safe_cap = max(min_lot, round((acc.balance / 1000.0) * 0.50, 2))
            lot = min(lot, safe_cap)

        lot = max(min_lot, min(max_lot, lot))
        return round(lot, 2)

    # ----------------------------------------------------------------------------------------------
    # 6. EJECUCIÓN DE ÓRDENES EN METATRADER 5
    # ----------------------------------------------------------------------------------------------
    def execute_signal(
        self,
        action: str,
        tau: float,
        atr: float,
        last_close: float,
        spread_pts: float,
    ) -> Optional[int]:
        """Ejecuta una orden de compra o venta en MT5 y notifica a Telegram."""
        if not HAS_MT5 or mt5 is None:
            if self.dry_run:
                # Simular ejecución
                ticket = int(time.time())
                sl_dist = atr * self.sl_atr_mult
                tp_dist = atr * self.tp_atr_mult
                sl = last_close - sl_dist if action == "BUY" else last_close + sl_dist
                tp = last_close + tp_dist if action == "BUY" else last_close - tp_dist
                lots = 0.10
                risk_usd = 100.0
                rr = self.tp_atr_mult / self.sl_atr_mult

                self.active_position = {
                    "ticket": ticket,
                    "action": action,
                    "entry_price": last_close,
                    "sl": sl,
                    "tp": tp,
                    "lots": lots,
                    "risk_usd": risk_usd,
                    "rr_ratio": rr,
                    "open_time": datetime.now(timezone.utc),
                    "bars_held": 0,
                    "tau": tau,
                }

                self.log(f"🧪 [SIMULACIÓN] {action} ejecutado | Entrada: {last_close:.2f} | SL: {sl:.2f} | TP: {tp:.2f} | Lotes: {lots}")
                self.audit_event("ORDER_FILLED", ticket=ticket, order_type=action, price=last_close, sl=sl, tp=tp, lots=lots, risk_dist=sl_dist, rr_ratio=rr, details=f"Tau={tau:.3f} ATR={atr:.2f}")
                notify_trade_opened(self.mt5_symbol, action, ticket, last_close, sl, tp, lots, risk_usd, rr, tau, atr, spread_pts, is_paper=True)
                return ticket
            return None

        # Obtener tick actual
        tick = mt5.symbol_info_tick(self.mt5_symbol)
        if not tick:
            self.log("✕ No se pudo obtener el tick actual de MT5 para enviar orden.", level="ERROR")
            return None

        current_price = tick.ask if action == "BUY" else tick.bid
        order_type_mt5 = mt5.ORDER_TYPE_BUY if action == "BUY" else mt5.ORDER_TYPE_SELL

        sl_dist = atr * self.sl_atr_mult
        tp_dist = atr * self.tp_atr_mult

        if action == "BUY":
            sl = round(current_price - sl_dist, self.symbol_digits)
            tp = round(current_price + tp_dist, self.symbol_digits)
        else:
            sl = round(current_price + sl_dist, self.symbol_digits)
            tp = round(current_price - tp_dist, self.symbol_digits)

        # Cálculo de riesgo en USD
        account = mt5.account_info()
        balance = account.balance if account else 1000.0
        risk_usd = balance * self.risk_pct
        lots = self.calculate_lot_size(risk_usd, sl_dist)
        rr = self.tp_atr_mult / self.sl_atr_mult

        if self.dry_run:
            ticket = int(time.time())
            self.active_position = {
                "ticket": ticket,
                "action": action,
                "entry_price": current_price,
                "sl": sl,
                "tp": tp,
                "lots": lots,
                "risk_usd": risk_usd,
                "rr_ratio": rr,
                "open_time": datetime.now(timezone.utc),
                "bars_held": 0,
                "tau": tau,
            }
            self.log(f"🧪 [PAPER TRADING] {action} #{ticket} a {current_price:.2f} | SL: {sl:.2f} | TP: {tp:.2f} | Lotes: {lots}")
            self.audit_event("ORDER_FILLED", ticket=ticket, order_type=action, price=current_price, sl=sl, tp=tp, lots=lots, risk_dist=sl_dist, rr_ratio=rr, details=f"Tau={tau:.3f}")
            notify_trade_opened(self.mt5_symbol, action, ticket, current_price, sl, tp, lots, risk_usd, rr, tau, atr, spread_pts, is_paper=True)
            return ticket

        # Enviar orden real a MT5
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.mt5_symbol,
            "volume": lots,
            "type": order_type_mt5,
            "price": current_price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": MAGIC_NUMBER,
            "comment": f"GOLD-AI Tau={tau:.2f}",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        res = mt5.order_send(request)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            err_code = res.retcode if res else "None"
            err_comment = res.comment if res else mt5.last_error()
            self.log(f"✕ Fallo en order_send MT5: retcode={err_code}, comment={err_comment}", level="ERROR")
            self.audit_event("ORDER_BLOCKED", order_type=action, price=current_price, reason=f"Fallo MT5 {err_code}: {err_comment}")
            return None

        ticket = res.order
        self.active_position = {
            "ticket": ticket,
            "action": action,
            "entry_price": res.price or current_price,
            "sl": sl,
            "tp": tp,
            "lots": lots,
            "risk_usd": risk_usd,
            "rr_ratio": rr,
            "open_time": datetime.now(timezone.utc),
            "bars_held": 0,
            "tau": tau,
        }

        self.log(f"⚡ [ORDEN EJECUTADA] {action} #{ticket} a {res.price:.2f} | SL: {sl:.2f} | TP: {tp:.2f} | Lotes: {lots:.2f} | Tau: {tau:.1%}")
        self.audit_event("ORDER_FILLED", ticket=ticket, order_type=action, price=res.price or current_price, sl=sl, tp=tp, lots=lots, risk_dist=sl_dist, rr_ratio=rr, spread=int(spread_pts), details=f"Tau={tau:.3f} ATR={atr:.2f}")
        notify_trade_opened(self.mt5_symbol, action, ticket, res.price or current_price, sl, tp, lots, risk_usd, rr, tau, atr, spread_pts, is_paper=False)
        return ticket

    # ----------------------------------------------------------------------------------------------
    # 7. MONITOREO DE POSICIONES ABIERTAS Y TIME-STOP
    # ----------------------------------------------------------------------------------------------
    def monitor_active_position(self, current_close: float):
        """Revisa si la posición abierta se ha cerrado por TP/SL o si debe cerrarse por límite de tiempo."""
        if not self.active_position:
            return

        ticket = self.active_position["ticket"]
        action = self.active_position["action"]
        entry_p = self.active_position["entry_price"]
        sl_p = self.active_position["sl"]
        tp_p = self.active_position["tp"]
        risk_usd = self.active_position["risk_usd"]
        lots = self.active_position["lots"]
        open_time = self.active_position["open_time"]

        duration_mins = (datetime.now(timezone.utc) - open_time).total_seconds() / 60.0

        # Verificar en MT5 si la posición sigue viva
        if HAS_MT5 and mt5 is not None and not self.dry_run:
            positions = mt5.positions_get(ticket=ticket)
            if positions is None or len(positions) == 0:
                # La posición se cerró en el broker (TP o SL alcanzado)
                # Consultar historial de deals para obtener PnL exacto
                from_time = open_time - timedelta(minutes=5)
                to_time = datetime.now(timezone.utc) + timedelta(minutes=5)
                history = mt5.history_deals_get(from_time, to_time, position=ticket)

                pnl_usd = 0.0
                close_price = current_close
                if history and len(history) > 0:
                    for deal in history:
                        pnl_usd += (deal.profit + deal.swap + deal.commission)
                        if deal.entry == mt5.DEAL_ENTRY_OUT:
                            close_price = deal.price

                pnl_r = pnl_usd / risk_usd if risk_usd > 0 else 0.0
                reason = "TAKE_PROFIT" if pnl_usd > 0 else "STOP_LOSS"

                self.log(f"🏁 Posición #{ticket} cerrada por el broker | PnL: ${pnl_usd:.2f} ({pnl_r:+.2f} R) | Motivo: {reason}")
                self.audit_event("TRADE_CLOSED", ticket=ticket, order_type=action, price=close_price, pnl=pnl_usd, reason=reason, details=f"R={pnl_r:.2f}")
                notify_trade_closed(self.mt5_symbol, action, ticket, entry_p, close_price, pnl_usd, pnl_r, reason, duration_mins, is_paper=False)
                self.active_position = None
                return

        # Simulación / Dry-run o Verificación de Time-Stop
        self.active_position["bars_held"] += 1
        bars_held = self.active_position["bars_held"]

        # Chequeo en Simulación
        if self.dry_run:
            if (action == "BUY" and current_close >= tp_p) or (action == "SELL" and current_close <= tp_p):
                pnl_usd = risk_usd * self.tp_atr_mult
                pnl_r = self.tp_atr_mult / self.sl_atr_mult
                self.audit_event("TRADE_CLOSED", ticket=ticket, order_type=action, price=tp_p, pnl=pnl_usd, reason="TAKE_PROFIT_SIM", details=f"R={pnl_r:.2f}")
                notify_trade_closed(self.mt5_symbol, action, ticket, entry_p, tp_p, pnl_usd, pnl_r, "TAKE_PROFIT", duration_mins, is_paper=True)
                self.active_position = None
                return

            if (action == "BUY" and current_close <= sl_p) or (action == "SELL" and current_close >= sl_p):
                pnl_usd = -risk_usd
                pnl_r = -1.0
                self.audit_event("TRADE_CLOSED", ticket=ticket, order_type=action, price=sl_p, pnl=pnl_usd, reason="STOP_LOSS_SIM", details=f"R={pnl_r:.2f}")
                notify_trade_closed(self.mt5_symbol, action, ticket, entry_p, sl_p, pnl_usd, pnl_r, "STOP_LOSS", duration_mins, is_paper=True)
                self.active_position = None
                return

        # Regla de Time-Stop (Exhalación Temporal tras max_hold_bars)
        if bars_held >= self.max_hold_bars:
            self.log(f"⏳ Posición #{ticket} alcanzó el límite temporal de {self.max_hold_bars} velas ({bars_held * 5} min). Evaluando cierre.")
            if HAS_MT5 and mt5 is not None and not self.dry_run:
                # Cerrar posición a mercado
                tick = mt5.symbol_info_tick(self.mt5_symbol)
                close_type = mt5.ORDER_TYPE_SELL if action == "BUY" else mt5.ORDER_TYPE_BUY
                close_price = tick.bid if action == "BUY" else tick.ask

                req = {
                    "action": mt5.TRADE_ACTION_DEAL,
                    "symbol": self.mt5_symbol,
                    "volume": lots,
                    "type": close_type,
                    "position": ticket,
                    "price": close_price,
                    "deviation": 20,
                    "magic": MAGIC_NUMBER,
                    "comment": "GOLD-AI TimeStop",
                }
                mt5.order_send(req)

            diff = (current_close - entry_p) if action == "BUY" else (entry_p - current_close)
            pnl_r = diff / abs(entry_p - sl_p) if abs(entry_p - sl_p) > 0 else 0.0
            pnl_usd = pnl_r * risk_usd

            self.audit_event("TRADE_CLOSED", ticket=ticket, order_type=action, price=current_close, pnl=pnl_usd, reason="TIME_EXPIRED", details=f"R={pnl_r:.2f}")
            notify_trade_closed(self.mt5_symbol, action, ticket, entry_p, current_close, pnl_usd, pnl_r, "TIME_EXPIRED", duration_mins, is_paper=self.dry_run)
            self.active_position = None

    # ----------------------------------------------------------------------------------------------
    # 8. CICLO PRINCIPAL DE INFERENCIA Y EVALUACIÓN
    # ----------------------------------------------------------------------------------------------
    def evaluate_market(self):
        """Evalúa las condiciones del mercado al cierre de cada vela M5 e infiere con la IA."""
        now_utc = datetime.now(timezone.utc)
        now_local = datetime.now(EL_SALVADOR_TZ)

        # 1. Filtro de Sesión
        if not self.is_in_trading_session(now_local):
            return

        # 2. Descargar datos M5
        df = self.fetch_live_data(bars_count=220)
        if df is None or len(df) < 60:
            return

        # Identificar la última vela cerrada (iloc[-2]) para no tener repintado
        last_closed_bar = df.iloc[-2]
        bar_time = last_closed_bar["datetime"]

        # Evitar evaluar dos veces la misma vela
        if self.last_evaluated_bar_time == bar_time:
            # Si hay posición activa, monitorear con el precio actual
            current_close = df.iloc[-1]["close"]
            self.monitor_active_position(current_close)
            return

        self.last_evaluated_bar_time = bar_time

        # 3. Calcular Indicadores y Features
        df_feat = self.compute_features(df)
        closed_feat = df_feat.iloc[-2]

        atr = float(closed_feat.get("atr_14", 5.0))
        rvol = float(closed_feat.get("feat_rvol", 1.0))
        vol_ratio = float(closed_feat.get("feat_volatility_ratio", 1.0))
        body_ratio = float(closed_feat.get("feat_body_ratio", 0.5))
        last_close = float(closed_feat["close"])

        # Monitorear posición activa
        self.monitor_active_position(last_close)

        # Si ya hay una posición abierta del bot, no abrir otra
        if self.active_position is not None:
            return

        # 4. Filtros de Evento Institucional
        if (rvol < 1.05 and vol_ratio < 0.85) or body_ratio < 0.35:
            return

        # 5. Inferencia con LightGBM
        if self.buy_model is None or self.sell_model is None:
            return

        if not self.feature_cols:
            self.feature_cols = [c for c in df_feat.columns if c.startswith("feat_")]

        X_row = closed_feat[self.feature_cols].values.reshape(1, -1)

        try:
            prob_buy = float(self.buy_model.predict_proba(X_row)[0, 1])
            prob_sell = float(self.sell_model.predict_proba(X_row)[0, 1])
        except Exception as e:
            self.log(f"✕ Error en inferencia de Machine Learning: {e}", level="ERROR")
            return

        # 6. Evaluación de Disparo de Señal
        signal = None
        tau_val = 0.0

        if prob_buy >= self.tau_buy and prob_buy > prob_sell:
            signal = "BUY"
            tau_val = prob_buy
        elif prob_sell >= self.tau_sell and prob_sell > prob_buy:
            signal = "SELL"
            tau_val = prob_sell

        if signal:
            self.log(f"🧠 [SEÑAL IA DETECTADA] {signal} en {self.mt5_symbol} | Convicción: {tau_val:.1%} (Tau: {self.tau_buy:.2f}/{self.tau_sell:.2f}) | RVOL: {rvol:.2f} | ATR: ${atr:.2f}")

            # Filtro de Noticias
            if self.is_news_blocked(now_utc):
                return

            # Filtro de Spread
            spread_valid, spread_pts = self.is_spread_valid()
            if not spread_valid:
                return

            # Ejecución
            self.execute_signal(
                action=signal,
                tau=tau_val,
                atr=atr,
                last_close=last_close,
                spread_pts=spread_pts,
            )

    # ----------------------------------------------------------------------------------------------
    # 9. BUCLE PRINCIPAL DE SERVICIO
    # ----------------------------------------------------------------------------------------------
    def run(self, poll_interval_sec: int = 10, run_once: bool = False):
        """Ejecuta el bot en bucle continuo de monitoreo."""
        self.log("=" * 80)
        self.log(f"🏛️ INICIANDO SERVICIO: GOLD AI SCALPER (XAUUSD M5)")
        self.log(f"   Símbolo: {self.mt5_symbol} | Magic: {MAGIC_NUMBER} | Riesgo: {self.risk_pct*100:.1f}%")
        self.log(f"   Umbral BUY: τ >= {self.tau_buy:.3f} | Umbral SELL: τ >= {self.tau_sell:.3f}")
        self.log(f"   Ratio: TP {self.tp_atr_mult}x ATR / SL {self.sl_atr_mult}x ATR | Max Hold: {self.max_hold_bars} velas")
        self.log(f"   Modo: {'🧪 SIMULACIÓN / DRY-RUN' if self.dry_run else '⚡ REAL METATRADER 5'}")
        self.log("=" * 80)

        # Enviar notificación de inicio a Telegram
        start_msg = (
            f"🚀 <b>GOLD AI SCALPER — BOT INICIADO</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Símbolo:</b> <code>{self.mt5_symbol}</code> (5 Minutos)\n"
            f"<b>Modo:</b> {'🧪 SIMULACIÓN' if self.dry_run else '⚡ REAL MT5'}\n"
            f"<b>Riesgo por Trade:</b> <code>{self.risk_pct*100:.1f}%</code>\n"
            f"<b>Umbral Convicción (τ):</b> <code>BUY >= {self.tau_buy:.1%} | SELL >= {self.tau_sell:.1%}</code>\n"
            f"<b>Take Profit / Stop Loss:</b> <code>+{self.tp_atr_mult}x ATR / -{self.sl_atr_mult}x ATR</code>\n"
            f"<b>Max Holding:</b> <code>{self.max_hold_bars} velas M5 ({self.max_hold_bars*5} min)</code>\n"
            f"⏰ <b>Hora:</b> <code>{datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S GMT-6')}</code>"
        )
        send_telegram(start_msg)

        try:
            while True:
                self.evaluate_market()
                if run_once:
                    break
                time.sleep(poll_interval_sec)
        except KeyboardInterrupt:
            self.log("🛑 Bot detenido manualmente por el operador.")
        finally:
            if HAS_MT5 and mt5 is not None:
                mt5.shutdown()
                self.log("✓ Desconectado de MetaTrader 5.")


# ==================================================================================================
# ENTRYPOINT CLI
# ==================================================================================================
def main():
    parser = argparse.ArgumentParser(description="Bot Institucional MT5: GOLD AI SCALPER")
    parser.add_argument("--symbol", type=str, default="GOLD", help="Símbolo de Oro en MT5 (default: GOLD)")
    parser.add_argument("--config", type=str, default="config_gold_ai_scalper.json", help="Ruta al archivo de configuración JSON")
    parser.add_argument("--risk", type=float, default=DEFAULT_RISK_PCT, help="Fracción de riesgo por operación (default: 0.01 = 1%)")
    parser.add_argument("--max-spread", type=int, default=DEFAULT_MAX_SPREAD_POINTS, help="Spread máximo permitido en puntos (default: 35 = $0.35)")
    parser.add_argument("--dry-run", action="store_true", help="Ejecutar en modo simulación sin enviar órdenes reales a MT5")
    parser.add_argument("--once", action="store_true", help="Ejecutar una sola iteración y salir")
    parser.add_argument("--interval", type=int, default=10, help="Intervalo de sondeo en segundos (default: 10s)")
    parser.add_argument("--no-news-filter", action="store_true", help="Desactivar el filtro de noticias de alto impacto")
    args = parser.parse_args()

    bot = GoldAiScalperBot(
        symbol=args.symbol,
        config_path=args.config,
        risk_pct=args.risk,
        max_spread=args.max_spread,
        dry_run=args.dry_run,
        news_filter=not args.no_news_filter,
    )

    if not bot.init_mt5():
        print("[Error] No se pudo inicializar la conexión con MetaTrader 5.")
        sys.exit(1)

    bot.run(poll_interval_sec=args.interval, run_once=args.once)


if __name__ == "__main__":
    main()
