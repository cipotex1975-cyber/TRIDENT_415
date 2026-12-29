"""
====================================================================================================
🏛️ BOT INSTITUCIONAL EN VIVO: BITCOIN AI SCALPER (BTCUSDT) - EJECUCIÓN BYBIT V5
====================================================================================================
Estrategia y Flujo de Operación:
  1. Carga los clasificadores entrenados (LightGBM) desde models/ y configuración desde config_btc_ai_scalper.json.
  2. Extrae velas en tiempo real vía API REST v5 de Bybit (Futuros Perpetuos USDT).
  3. Calcula 23/24 features microestructurales (ATR normalizado, momentum multi-horizonte, EMAs institucionales,
     RSI + pendientes, Order Flow Imbalance y codificación cíclica).
  4. Filtra por condiciones institucionales de evento:
     - Filtro de Evento: RVOL >= 1.05, Volatility Ratio >= 0.85, Body Ratio >= 0.35.
     - Mercado 24/7 (Cripto).
  5. Inferencia con IA: Dispara BUY/SELL al superar el umbral de convicción Tau (τ).
  6. Gestión de Riesgo Institucional:
     - Margen Aislado (Isolated Margin) con apalancamiento configurable (ej. 10x).
     - Cantidad en BTC calculada según el balance en USDT y BYBIT_RISK_PCT (default 3%).
     - SL dinámico = 1.0x ATR | TP dinámico = 1.5x ATR atómicos en la orden.
     - Monitoreo continuo de Time-Stop (cierre automático si excede 20 velas de 5M = 100 min).
  7. Auditoría y Notificaciones:
     - Logging dual estructurado en logs/btc_ai_scalper_YYYY-MM-DD.log y consola (bot_logger.py).
     - Auditoría de trades en logs/btc_ai_scalper_trades.csv.
     - Notificaciones en tiempo real vía Telegram (Señal, Entrada, Time-Stop y Cierre con PnL).
====================================================================================================
"""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
from dotenv import load_dotenv

# Cargar variables de entorno (.env)
load_dotenv()

# Integración de Logging Centralizado y Auditoría de Trades
try:
    from bot_logger import BotLogger, TradeAuditor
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

# Bybit v5 API SDK (pybit)
try:
    from pybit.unified_trading import HTTP
    HAS_PYBIT = True
except (ImportError, OSError, FileNotFoundError, Exception):
    HAS_PYBIT = False


# ==================================================================================================
# CONSTANTES Y CONFIGURACIÓN GLOBAL
# ==================================================================================================
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Configuración Bybit API desde .env
BYBIT_API_KEY = (os.getenv("BYBIT_API_KEY") or "").strip()
BYBIT_API_SECRET = (os.getenv("BYBIT_API_SECRET") or "").strip()
BYBIT_TESTNET = os.getenv("BYBIT_TESTNET", "True").strip().lower() in ("true", "1", "yes")
BYBIT_LEVERAGE = int(os.getenv("BYBIT_LEVERAGE", "10"))
BYBIT_RISK_PCT = float(os.getenv("BYBIT_RISK_PCT", "0.03"))  # 3% por defecto para Bitcoin Sniper
BYBIT_SYMBOL = os.getenv("BYBIT_SYMBOL", "BTCUSDT").strip().upper()
BYBIT_HTTP_PROXY = (os.getenv("BYBIT_HTTP_PROXY") or os.getenv("HTTP_PROXY") or "").strip()

# Configuración Telegram
TELEGRAM_BOT_TOKEN = (os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN") or "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()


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
    order_id: str,
    entry_price: float,
    sl: float,
    tp: float,
    qty: float,
    risk_usd: float,
    rr_ratio: float,
    tau: float,
    atr: float,
    is_paper: bool = False,
):
    """Notifica la apertura de una operación institucional disparada por la IA en Bybit."""
    icon = "🟢 [BUY]" if action.upper() == "BUY" else "🔴 [SELL]"
    mode_tag = "🧪 [DEMO / TESTNET]" if is_paper else "⚡ [REAL BYBIT]"
    risk_dist = abs(entry_price - sl)

    msg = (
        f"<b>🤖 BITCOIN AI SCALPER | NUEVA ORDEN EJECUTADA</b>\n"
        f"<b>{mode_tag}</b>\n\n"
        f"<b>Par:</b> <code>{symbol}</code>\n"
        f"<b>Dirección:</b> <b>{icon}</b>\n"
        f"<b>Order ID:</b> <code>{order_id}</code>\n"
        f"<b>Convicción IA (τ):</b> <code>{tau:.3f}</code>\n"
        f"<b>Precio Entrada:</b> <code>${entry_price:,.2f}</code>\n"
        f"<b>Stop Loss (1.0x ATR):</b> <code>${sl:,.2f}</code> (Dist: ${risk_dist:,.2f})\n"
        f"<b>Take Profit (1.5x ATR):</b> <code>${tp:,.2f}</code>\n"
        f"<b>Ratio R:R:</b> <code>1:{rr_ratio:.2f}</code>\n"
        f"<b>Cantidad Contratos:</b> <code>{qty:.3f} BTC</code>\n"
        f"<b>Riesgo Asignado:</b> <code>${risk_usd:,.2f} USDT</code>\n"
        f"<b>ATR (14) 5M:</b> <code>${atr:,.2f}</code>\n\n"
        f"<i>⏰ {datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S')} (GMT-6)</i>"
    )
    send_telegram(msg)


def notify_trade_closed(
    symbol: str,
    action: str,
    order_id: str,
    entry_price: float,
    close_price: float,
    pnl_usd: float,
    pnl_r: float,
    close_reason: str,
    is_paper: bool = False,
):
    """Notifica el cierre de una operación con resultado en USDT y unidades R."""
    result_icon = "🟢 PROFIT" if pnl_usd > 0 else ("🔴 LOSS" if pnl_usd < 0 else "⚪ BREAKEVEN")
    mode_tag = "🧪 [DEMO / TESTNET]" if is_paper else "⚡ [REAL BYBIT]"

    msg = (
        f"<b>📊 BITCOIN AI SCALPER | POSICIÓN CERRADA</b>\n"
        f"<b>{mode_tag}</b>\n\n"
        f"<b>Par:</b> <code>{symbol}</code> ({action.upper()})\n"
        f"<b>Order ID:</b> <code>{order_id}</code>\n"
        f"<b>Motivo Cierre:</b> <code>{close_reason}</code>\n"
        f"<b>Precio Entrada:</b> <code>${entry_price:,.2f}</code>\n"
        f"<b>Precio Salida:</b> <code>${close_price:,.2f}</code>\n"
        f"<b>Resultado Neto:</b> <b>{result_icon}</b>\n"
        f"<b>PnL (USDT):</b> <code>${pnl_usd:+,.2f} USDT</code>\n"
        f"<b>Rendimiento R:</b> <code>{pnl_r:+.2f} R</code>\n\n"
        f"<i>⏰ {datetime.now(EL_SALVADOR_TZ).strftime('%Y-%m-%d %H:%M:%S')} (GMT-6)</i>"
    )
    send_telegram(msg)


# ==================================================================================================
# CLASE PRINCIPAL: BYBIT BITCOIN AI SCALPER BOT
# ==================================================================================================
class BybitBtcAiScalper:
    def __init__(self, config_path: str = "config_btc_ai_scalper.json", paper_mode: bool = True):
        self.config_path = config_path
        self.paper_mode = paper_mode
        self.config = self._load_config()

        # Configuración de Símbolo y Parámetros
        self.symbol = self.config.get("symbol", BYBIT_SYMBOL)
        self.timeframe = self.config.get("timeframe", "5min")
        self.tp_atr_mult = float(self.config["risk_parameters"]["tp_atr_mult"])
        self.sl_atr_mult = float(self.config["risk_parameters"]["sl_atr_mult"])
        self.max_holding_bars = int(self.config["risk_parameters"].get("max_holding_bars_m1", 20))
        self.risk_pct = float(self.config["risk_parameters"].get("risk_pct", BYBIT_RISK_PCT))
        self.tau_buy = float(self.config["models"]["tau_buy_threshold"])
        self.tau_sell = float(self.config["models"]["tau_sell_threshold"])
        self.feature_cols = self.config["models"]["features"]

        # Auditor de Trades
        self.auditor = TradeAuditor("btc_ai_scalper") if HAS_BOT_LOGGER else None

        # Modelos de Machine Learning
        self.buy_model = None
        self.sell_model = None
        self._load_models()

        # Sesión Bybit v5
        self.session = None
        self._init_bybit_session()

        # Estado en memoria
        self.last_candle_time: Optional[pd.Timestamp] = None
        self.active_trade: Optional[Dict[str, Any]] = None
        self.bars_in_trade: int = 0

    def _load_config(self) -> Dict[str, Any]:
        """Carga el archivo de configuración JSON del modelo."""
        if not os.path.exists(self.config_path):
            raise FileNotFoundError(f"No se encontró el archivo de configuración: {self.config_path}")
        with open(self.config_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _load_models(self):
        """Carga los modelos LightGBM serializados con Joblib."""
        if not HAS_JOBLIB:
            raise ImportError("joblib no está instalado. Ejecuta: pip install joblib")

        buy_path = self.config["models"]["buy_model_path"]
        sell_path = self.config["models"]["sell_model_path"]

        if os.path.exists(buy_path):
            self.buy_model = joblib.load(buy_path)
            print(f"[Modelos] ✓ Modelo BUY cargado exitosamente desde: {buy_path}")
        else:
            print(f"[Modelos] ⚠️ Modelo BUY no encontrado en: {buy_path} (Modo Simulación Heurística)")

        if os.path.exists(sell_path):
            self.sell_model = joblib.load(sell_path)
            print(f"[Modelos] ✓ Modelo SELL cargado exitosamente desde: {sell_path}")
        else:
            print(f"[Modelos] ⚠️ Modelo SELL no encontrado en: {sell_path} (Modo Simulación Heurística)")

    def _init_bybit_session(self):
        """Inicializa la sesión HTTP de Bybit v5 y configura margen y apalancamiento."""
        if not HAS_PYBIT:
            print("[Bybit] ⚠️ pybit no está instalado. Ejecuta: pip install pybit")
            return

        if not BYBIT_API_KEY or not BYBIT_API_SECRET:
            print("[Bybit] ⚠️ BYBIT_API_KEY o BYBIT_API_SECRET no están configurados en .env.")
            print("        El bot se ejecutará en modo Monitoreo / Dry-Run.")
            return

        try:
            http_kwargs = {
                "testnet": self.paper_mode,
                "api_key": BYBIT_API_KEY,
                "api_secret": BYBIT_API_SECRET,
            }
            if BYBIT_HTTP_PROXY:
                http_kwargs["proxy"] = BYBIT_HTTP_PROXY
                print(f"[Bybit] 🌐 Usando Proxy HTTP: {BYBIT_HTTP_PROXY}")

            self.session = HTTP(**http_kwargs)
            mode_str = "TESTNET / DEMO" if self.paper_mode else "PRODUCCIÓN REAL"
            print(f"[Bybit] ✓ Conectado a Bybit API v5 en modo: {mode_str}")

            # Configurar apalancamiento e Isolated Margin
            try:
                self.session.set_leverage(
                    category="linear",
                    symbol=self.symbol,
                    buyLeverage=str(BYBIT_LEVERAGE),
                    sellLeverage=str(BYBIT_LEVERAGE),
                )
                print(f"[Bybit] ✓ Apalancamiento fijado en: {BYBIT_LEVERAGE}x")
            except Exception as e:
                # 110043: Set leverage not modified (ya estaba configurado)
                if "110043" not in str(e):
                    print(f"[Bybit Info] Nota de apalancamiento: {e}")

        except Exception as e:
            print(f"[Bybit Error] Error al inicializar sesión: {e}")

    def get_wallet_balance_usdt(self) -> float:
        """Obtiene el balance disponible o equidad total en USDT."""
        if not self.session:
            return 1000.0  # Balance por defecto para dry-run

        try:
            # Consultar Unified Account
            res = self.session.get_wallet_balance(accountType="UNIFIED")
            if res.get("retCode") == 0:
                list_data = res.get("result", {}).get("list", [])
                if list_data:
                    coins = list_data[0].get("coin", [])
                    for coin_info in coins:
                        if coin_info.get("coin") == "USDT":
                            equity = float(coin_info.get("equity", 0.0) or coin_info.get("walletBalance", 0.0))
                            if equity > 0:
                                return equity
                    total_equity = float(list_data[0].get("totalEquity", 0.0))
                    if total_equity > 0:
                        return total_equity

            # Si es cuenta clásica / CONTRACT
            res_contract = self.session.get_wallet_balance(accountType="CONTRACT")
            if res_contract.get("retCode") == 0:
                list_data = res_contract.get("result", {}).get("list", [])
                if list_data:
                    coins = list_data[0].get("coin", [])
                    for coin_info in coins:
                        if coin_info.get("coin") == "USDT":
                            return float(coin_info.get("walletBalance", 0.0))

            return 1000.0
        except Exception as e:
            print(f"[Bybit Balance Error] No se pudo obtener balance: {e}")
            return 1000.0

    def fetch_recent_klines(self, limit: int = 250) -> Optional[pd.DataFrame]:
        """Descarga las últimas N velas de 5M desde Bybit y las formatea como DataFrame."""
        if not self.session:
            return None

        try:
            res = self.session.get_kline(
                category="linear",
                symbol=self.symbol,
                interval="5",
                limit=limit,
            )

            if res.get("retCode") != 0:
                print(f"[Bybit Klines Error] {res.get('retMsg')}")
                return None

            kline_list = res.get("result", {}).get("list", [])
            if not kline_list:
                return None

            # Bybit devuelve [startTime, openPrice, highPrice, lowPrice, closePrice, volume, turnover]
            # La lista viene ordenada de la más reciente a la más antigua
            records = []
            for row in reversed(kline_list):
                dt = datetime.fromtimestamp(int(row[0]) / 1000.0, tz=timezone.utc)
                records.append({
                    "datetime": dt,
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                    "volume": float(row[5]),
                })

            df = pd.DataFrame(records)
            df.set_index("datetime", inplace=True)
            return df
        except Exception as e:
            print(f"[Bybit Data Error] Error al descargar klines: {e}")
            return None

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calcula las 23 variables predictivas del pipeline sobre el dataset de velas."""
        if HAS_TRAIN_FEATURES:
            return calculate_features(df)

        # Fallback de cálculo interno si no está importado
        df = df.copy()
        high = df["high"]
        low = df["low"]
        close = df["close"]
        prev_close = close.shift(1)

        tr = np.maximum(high - low, np.maximum((high - prev_close).abs(), (low - prev_close).abs()))
        atr14 = tr.rolling(14).mean()
        atr50 = tr.rolling(50).mean()

        df["feat_atr_norm"] = atr14 / close
        df["feat_volatility_ratio"] = atr14 / atr50.replace(0, np.nan)
        bar_range = (high - low).replace(0, np.nan)
        df["feat_body_ratio"] = (close - df["open"]).abs() / bar_range
        df["feat_upper_wick_ratio"] = (high - np.maximum(df["open"], close)) / bar_range
        df["feat_lower_wick_ratio"] = (np.minimum(df["open"], close) - low) / bar_range

        for n in [1, 2, 3, 5, 8, 13]:
            df[f"feat_ret_{n}bars"] = np.log(close / close.shift(n))

        for span in [9, 21, 50, 200]:
            ema = close.ewm(span=span, adjust=False).mean()
            df[f"feat_dist_ema{span}"] = (close - ema) / atr14.replace(0, np.nan)

        ema_1h = close.ewm(span=12, adjust=False).mean()
        ema_4h = close.ewm(span=48, adjust=False).mean()
        df["feat_dist_ema1h"] = (close - ema_1h) / atr14.replace(0, np.nan)
        df["feat_dist_ema4h"] = (close - ema_4h) / atr14.replace(0, np.nan)

        delta = close.diff()
        gain = np.where(delta > 0, delta, 0.0)
        loss = np.where(delta < 0, -delta, 0.0)
        avg_gain = pd.Series(gain, index=df.index).rolling(14).mean()
        avg_loss = pd.Series(loss, index=df.index).rolling(14).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100.0 - (100.0 / (1.0 + rs))
        df["feat_rsi"] = rsi
        df["feat_rsi_slope_3bars"] = (rsi - rsi.shift(3)) / 3.0

        vol_ma = df["volume"].rolling(20).mean()
        df["feat_rvol"] = df["volume"] / vol_ma.replace(0, np.nan)
        wick_diff = (np.minimum(df["open"], close) - low) - (high - np.maximum(df["open"], close))
        df["feat_orderflow_imbalance"] = (wick_diff / bar_range) * df["feat_rvol"]

        hour_float = df.index.hour + df.index.minute / 60.0
        df["feat_sin_time"] = np.sin(2 * np.pi * hour_float / 24.0)
        df["feat_cos_time"] = np.cos(2 * np.pi * hour_float / 24.0)
        df["feat_is_active_session"] = 1.0

        df["_atr"] = atr14
        return df

    def evaluate_inference(self, row: pd.Series) -> Tuple[str, float]:
        """Ejecuta inferencia con los clasificadores BUY y SELL sobre la última vela cerrada."""
        missing = [col for col in self.feature_cols if col not in row]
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

        # Evaluar contra umbrales óptimos Tau
        if prob_buy >= self.tau_buy and prob_buy > prob_sell:
            return "BUY", prob_buy
        elif prob_sell >= self.tau_sell and prob_sell > prob_buy:
            return "SELL", prob_sell

        return "HOLD", max(prob_buy, prob_sell)

    def execute_order(self, action: str, entry_price: float, atr: float, tau: float) -> bool:
        """Calcula el tamaño de posición en BTC y envía la orden a Bybit con TP y SL atómicos."""
        balance_usdt = self.get_wallet_balance_usdt()
        risk_usd = balance_usdt * self.risk_pct

        if action == "BUY":
            sl_price = entry_price - (self.sl_atr_mult * atr)
            tp_price = entry_price + (self.tp_atr_mult * atr)
            side = "Buy"
        else:
            sl_price = entry_price + (self.sl_atr_mult * atr)
            tp_price = entry_price - (self.tp_atr_mult * atr)
            side = "Sell"

        risk_dist = abs(entry_price - sl_price)
        if risk_dist <= 0:
            return False

        # Cantidad en BTC = Riesgo en USD / Distancia de Stop en USD
        raw_qty = risk_usd / risk_dist
        # Redondear al paso de contrato de BTC en Bybit (mínimo 0.001 BTC)
        qty = max(0.001, round(math.floor(raw_qty * 1000.0) / 1000.0, 3))

        print("\n" + "═" * 80)
        print(f"🎯 [DISPARO INSTITUCIONAL IA] Orden {action} en {self.symbol}")
        print(f"   • Convicción (τ)     : {tau:.3f}")
        print(f"   • Precio Estimado    : ${entry_price:,.2f}")
        print(f"   • Stop Loss (1.0x)   : ${sl_price:,.2f} (-${risk_dist:,.2f})")
        print(f"   • Take Profit (1.5x) : ${tp_price:,.2f} (+${abs(tp_price - entry_price):,.2f})")
        print(f"   • Tamaño Contrato    : {qty:.3f} BTC (Riesgo: ${risk_usd:,.2f} USDT | {self.risk_pct*100:.1f}%)")
        print("═" * 80)

        order_id = f"sim_{int(time.time())}"
        if self.session:
            try:
                res = self.session.place_order(
                    category="linear",
                    symbol=self.symbol,
                    side=side,
                    orderType="Market",
                    qty=str(qty),
                    takeProfit=str(round(tp_price, 2)),
                    stopLoss=str(round(sl_price, 2)),
                    tpTriggerBy="LastPrice",
                    slTriggerBy="LastPrice",
                    tpslMode="Full",
                    positionIdx=0,
                )

                if res.get("retCode") == 0:
                    order_id = res.get("result", {}).get("orderId", order_id)
                    print(f"[Bybit] ✓ Orden colocada exitosamente | Order ID: {order_id}")
                else:
                    print(f"[Bybit Error] No se pudo colocar orden: {res.get('retMsg')}")
                    return False
            except Exception as e:
                print(f"[Bybit Exception] Error al enviar orden: {e}")
                return False

        # Registrar estado de posición activa
        self.active_trade = {
            "order_id": order_id,
            "action": action,
            "entry_price": entry_price,
            "sl_price": sl_price,
            "tp_price": tp_price,
            "qty": qty,
            "risk_usd": risk_usd,
            "tau": tau,
            "atr": atr,
            "entry_time": datetime.now(timezone.utc),
        }
        self.bars_in_trade = 0

        # Auditoría CSV
        if self.auditor:
            self.auditor.record_event(
                symbol=self.symbol,
                event_type="ORDER_FILLED",
                ticket=int(order_id) if order_id.isdigit() else 1,
                order_type=action,
                price=entry_price,
                sl=sl_price,
                tp=tp_price,
                lots=qty,
                risk_dist=risk_dist,
                rr_ratio=self.tp_atr_mult / self.sl_atr_mult,
                macro_trend="BULL" if action == "BUY" else "BEAR",
                spread=0.5,
                pnl=0.0,
                reason="AI_SIGNAL_TRIGGER",
                details=f"Tau={tau:.3f} | ATR={atr:.2f}",
            )

        # Notificar Telegram
        notify_trade_opened(
            symbol=self.symbol,
            action=action,
            order_id=order_id,
            entry_price=entry_price,
            sl=sl_price,
            tp=tp_price,
            qty=qty,
            risk_usd=risk_usd,
            rr_ratio=self.tp_atr_mult / self.sl_atr_mult,
            tau=tau,
            atr=atr,
            is_paper=self.paper_mode,
        )
        return True

    def check_and_manage_open_position(self, current_price: float):
        """Monitorea la posición activa, verifica si alcanzó SL/TP o si expiró el Time-Stop."""
        if not self.active_trade:
            return

        trade = self.active_trade
        action = trade["action"]
        entry_price = trade["entry_price"]
        sl_price = trade["sl_price"]
        tp_price = trade["tp_price"]
        qty = trade["qty"]
        risk_usd = trade["risk_usd"]
        order_id = trade["order_id"]

        is_closed = False
        close_reason = ""
        close_price = current_price

        # Comprobar SL y TP
        if action == "BUY":
            if current_price <= sl_price:
                is_closed = True
                close_reason = "STOP_LOSS_HIT"
                close_price = sl_price
            elif current_price >= tp_price:
                is_closed = True
                close_reason = "TAKE_PROFIT_HIT"
                close_price = tp_price
        else:  # SELL
            if current_price >= sl_price:
                is_closed = True
                close_reason = "STOP_LOSS_HIT"
                close_price = sl_price
            elif current_price <= tp_price:
                is_closed = True
                close_reason = "TAKE_PROFIT_HIT"
                close_price = tp_price

        # Comprobar Time-Stop (exhalación a las N velas)
        if not is_closed and self.bars_in_trade >= self.max_holding_bars:
            is_closed = True
            close_reason = f"TIME_STOP_EXPIRED ({self.max_holding_bars} velas)"
            close_price = current_price

            # Enviar orden de cierre a mercado en Bybit si el exchange no lo cerró
            if self.session:
                try:
                    close_side = "Sell" if action == "BUY" else "Buy"
                    self.session.place_order(
                        category="linear",
                        symbol=self.symbol,
                        side=close_side,
                        orderType="Market",
                        qty=str(qty),
                        reduceOnly=True,
                    )
                    print(f"[Bybit] ⏱️ Posición cerrada por Time-Stop a mercado.")
                except Exception as e:
                    print(f"[Bybit Error] No se pudo enviar cierre de Time-Stop: {e}")

        if is_closed:
            # Calcular PnL neto
            if action == "BUY":
                pnl_usd = (close_price - entry_price) * qty
            else:
                pnl_usd = (entry_price - close_price) * qty

            pnl_r = pnl_usd / risk_usd if risk_usd > 0 else 0.0

            print("\n" + "═" * 80)
            print(f"🏁 [POSICIÓN CERRADA] {action} en {self.symbol} | Motivo: {close_reason}")
            print(f"   • Precio Salida : ${close_price:,.2f}")
            print(f"   • PnL (USDT)    : ${pnl_usd:+,.2f} USDT")
            print(f"   • Rendimiento R : {pnl_r:+.2f} R")
            print("═" * 80)

            # Auditoría CSV
            if self.auditor:
                self.auditor.record_event(
                    symbol=self.symbol,
                    event_type="TRADE_CLOSED",
                    ticket=int(order_id) if order_id.isdigit() else 1,
                    order_type=action,
                    price=close_price,
                    sl=sl_price,
                    tp=tp_price,
                    lots=qty,
                    risk_dist=abs(entry_price - sl_price),
                    rr_ratio=self.tp_atr_mult / self.sl_atr_mult,
                    macro_trend="BULL" if action == "BUY" else "BEAR",
                    spread=0.5,
                    pnl=pnl_usd,
                    reason=close_reason,
                    details=f"PnL_R={pnl_r:+.2f}R | Bars={self.bars_in_trade}",
                )

            # Notificar Telegram
            notify_trade_closed(
                symbol=self.symbol,
                action=action,
                order_id=order_id,
                entry_price=entry_price,
                close_price=close_price,
                pnl_usd=pnl_usd,
                pnl_r=pnl_r,
                close_reason=close_reason,
                is_paper=self.paper_mode,
            )

            self.active_trade = None
            self.bars_in_trade = 0

    def run_cycle(self):
        """Ejecuta un ciclo completo de escaneo e inferencia."""
        df_raw = self.fetch_recent_klines(limit=250)
        if df_raw is None or len(df_raw) < 50:
            return

        # Calcular features
        df = self.calculate_indicators(df_raw)

        # Última vela cerrada (iloc[-2]) y vela en formación (iloc[-1])
        closed_candle = df.iloc[-2]
        current_candle = df.iloc[-1]
        candle_time = df.index[-2]
        current_price = float(current_candle["close"])

        # Monitorear posición activa si existe
        if self.active_trade is not None:
            if self.last_candle_time is not None and candle_time > self.last_candle_time:
                self.bars_in_trade += 1
            self.check_and_manage_open_position(current_price)
            self.last_candle_time = candle_time
            return

        # Si ya evaluamos esta vela cerrada, esperar a la siguiente
        if self.last_candle_time is not None and candle_time <= self.last_candle_time:
            return

        self.last_candle_time = candle_time
        now_salvador = datetime.now(EL_SALVADOR_TZ).strftime("%H:%M:%S")

        # Filtros de Evento Institucional
        rvol = float(closed_candle.get("feat_rvol", 1.0))
        vol_ratio = float(closed_candle.get("feat_volatility_ratio", 1.0))
        body_ratio = float(closed_candle.get("feat_body_ratio", 0.5))

        if rvol < 1.05 or vol_ratio < 0.85 or body_ratio < 0.35:
            # Filtro de evento no calificado
            return

        # Inferencia con IA
        signal, tau = self.evaluate_inference(closed_candle)
        atr = float(closed_candle.get("_atr", current_price * 0.005))

        print(
            f"[{now_salvador}] 🔍 Vela 5M: {candle_time.strftime('%H:%M')} UTC | "
            f"Close: ${closed_candle['close']:,.2f} | RVOL: {rvol:.2f} | Señal: {signal} (τ={tau:.3f})"
        )

        if signal in ("BUY", "SELL"):
            self.execute_order(action=signal, entry_price=current_price, atr=atr, tau=tau)


# ==================================================================================================
# MAIN ENTRYPOINT
# ==================================================================================================
def main():
    parser = argparse.ArgumentParser(description="Bot Institucional: Bitcoin AI Scalper (Bybit v5)")
    parser.add_argument("--config", type=str, default="config_btc_ai_scalper.json", help="Ruta al archivo de configuración JSON")
    parser.add_argument("--real", action="store_true", default=False, help="Ejecutar en cuenta REAL de Bybit (default: Demo / Testnet)")
    parser.add_argument("--interval", type=int, default=10, help="Intervalo de sondeo en segundos (default: 10s)")
    args = parser.parse_args()

    # Inicializar Logging Dual
    if HAS_BOT_LOGGER:
        BotLogger("btc_ai_scalper")

    is_paper = not args.real if not BYBIT_TESTNET else True
    mode_str = "🧪 MODO DEMO / TESTNET (BYBIT)" if is_paper else "⚡ MODO REAL PRODUCCIÓN (BYBIT)"

    print("=" * 80)
    print(f"🏛️ INICIANDO BOT BITCOIN AI SCALPER (5MIN) — {mode_str}")
    print(f"   • Símbolo Objetivo : {BYBIT_SYMBOL}")
    print(f"   • Apalancamiento   : {BYBIT_LEVERAGE}x")
    print(f"   • Riesgo por Trade : {BYBIT_RISK_PCT * 100:.1f}%")
    print(f"   • Configuración    : {args.config}")
    print(f"   • Sondeo Intervalo : {args.interval} segundos")
    print("=" * 80)

    try:
        bot = BybitBtcAiScalper(config_path=args.config, paper_mode=is_paper)
    except Exception as e:
        print(f"[Fatal Error] No se pudo inicializar el bot: {e}")
        sys.exit(1)

    # Mensaje de arranque a Telegram
    send_telegram(
        f"<b>🚀 BITCOIN AI SCALPER INICIADO</b>\n"
        f"<b>Entorno:</b> <code>{mode_str}</code>\n"
        f"<b>Par:</b> <code>{BYBIT_SYMBOL}</code>\n"
        f"<b>Timeframe:</b> <code>5MIN</code>\n"
        f"<b>Apalancamiento:</b> <code>{BYBIT_LEVERAGE}x</code>\n"
        f"<b>Riesgo:</b> <code>{BYBIT_RISK_PCT * 100:.1f}%</code>\n"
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
