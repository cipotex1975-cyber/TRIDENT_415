# 🏛️ Documentación Oficial: BITCOIN AI SCALPER (BTCUSDT M5) — Bybit v5

Sistema Cuantitativo de Trading Institucional de Criptoactivos basado en **Machine Learning (LightGBM)**, **Etiquetado por Triple Barrera (Triple Barrier Method)** y **Muestreo por Eventos Microestructurales (Event-Driven Meta-Labeling)** con ejecución automatizada vía la **API v5 de Bybit (Futuros Perpetuos USDT)**, auditoría dual en logs/CSV y notificaciones en tiempo real vía **Telegram**.

---

## 📑 Tabla de Contenidos
1. [Arquitectura Cuantitativa y Machine Learning](#1-arquitectura-cuantitativa-y-machine-learning)
2. [Estructura de Archivos del Proyecto](#2-estructura-de-archivos-del-proyecto)
3. [Requisitos e Instalación de Dependencias](#3-requisitos-e-instalación-de-dependencias)
4. [Configuración de Variables de Entorno (`.env`)](#4-configuración-de-variables-de-entorno-env)
5. [Guía de Operación Paso a Paso](#5-guía-de-operación-paso-a-paso)
   - [Paso 1: Configurar Credenciales de Bybit](#paso-1-configurar-credenciales-de-bybit)
   - [Paso 2: Entrenar y Serializar los Modelos de Bitcoin](#paso-2-entrenar-y-serializar-los-modelos-de-bitcoin)
   - [Paso 3: Ejecución en Modo Demo / Testnet](#paso-3-ejecución-en-modo-demo--testnet)
   - [Paso 4: Ejecución en Producción Real](#paso-4-ejecución-en-producción-real)
6. [Gestión de Riesgo y Margen Aislado](#6-gestión-de-riesgo-y-margen-aislado)
7. [Sistema de Auditoría y Logging Estructurado](#7-sistema-de-auditoría-y-logging-estructurado)
8. [Integración y Alertas de Telegram](#8-integración-y-alertas-de-telegram)

---

## 1. Arquitectura Cuantitativa y Machine Learning

El bot de Bitcoin aplica la metodología de fondos cuantitativos (*Advances in Financial Machine Learning*):

```
┌────────────────────────────────────────────────────────────────────────┐
│                      HISTÓRICO 5 AÑOS DE BITCOIN                       │
│                  2,160,000 Velas 1M  ->  439,131 Velas 5M              │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                  FEATURE ENGINEERING MICROESTRUCTURAL (24)             │
│  • Volatilidad: ATR(14) Normalizado, Squeeze Ratio (ATR_14 / ATR_50)  │
│  • Anatomía de Velas: Body Ratio, Upper Wick, Lower Wick               │
│  • Momentum Logarítmico: Retornos 1, 2, 3, 5, 8 y 13 periodos          │
│  • Medias Institucionales: Distancias a EMA9, EMA21, EMA50, EMA200     │
│  • Filtro Macro: Distancia a EMA50 de 1H y 4H                          │
│  • Order Flow Proxy: Delta de presión compradora/vendedora * RVOL      │
│  • Oscilador: RSI(14) Normalizado + Pendiente de aceleración (3 velas) │
│  • Ciclado Horario: Encodings Seno/Coseno de hora UTC (24/7)           │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│             FILTRO DE EVENTOS (EVENT-DRIVEN META-LABELING)             │
│  • RVOL >= 1.05  O  Volatility Ratio >= 0.85                          │
│  • Body Ratio >= 0.35 (Filtra ruido plano y consolidaciones falsas)    │
│  • Muestra filtrada: 121,839 eventos de alta liquidez calificados     │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                 TRIPLE BARRIER METHOD & ENSEMBLE ML                    │
│  • Barrera TP: +1.5x ATR(14) | Barrera SL: -1.0x ATR(14)               │
│  • Barrera Temporal (Time-Stop): 20 velas de 5M (100 minutos)          │
│  • Sub-Modelos Independientes: LightGBM (BUY) + LightGBM (SELL)        │
│  • Umbrales Óptimos Calibrados: Tau BUY >= 0.393 | Tau SELL >= 0.403   │
│  • Rendimiento Ciego OOS: Win Rate 47.1% | Profit Factor 1.33 | DD 3.5R│
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Estructura de Archivos del Proyecto

| Archivo | Tipo | Descripción |
| :--- | :--- | :--- |
| `bot_btc_ai_scalper_bybit.py` | Python Script | Bot de trading en vivo conectado a Bybit API v5 |
| `config_btc_ai_scalper.json` | JSON Config | Parámetros del modelo Sniper, features y umbrales $\tau$ |
| `train_gold_ai_scalper.py` | Python Script | Motor de entrenamiento y feature engineering del ensamble |
| `run_btc_ai_bybit.bat` | Batch Script | Lanzador rápido para Windows con detección de Python |
| `requirements.txt` | Dependencias | Incluye `pybit>=5.8.0`, `lightgbm`, `scikit-learn` |
| `logs/btc_ai_scalper_YYYY-MM-DD.log` | Log Diario | Registro completo con timestamps y diagnóstico |
| `logs/btc_ai_scalper_trades.csv` | Auditoría CSV | Registro estructurado de cada orden y PnL |

---

## 3. Requisitos e Instalación de Dependencias

Para instalar las dependencias necesarias en tu entorno Python:

```bash
pip install -r requirements.txt
```

O instalando directamente el SDK de Bybit y ML:

```bash
pip install pybit lightgbm scikit-learn joblib pandas numpy requests python-dotenv
```

---

## 4. Configuración de Variables de Entorno (`.env`)

Abre o crea el archivo `.env` en la raíz del proyecto y agrega tus credenciales de Bybit:

```env
# ==============================================================================
# CONFIGURACIÓN BYBIT (FUTUROS PERPETUOS USDT)
# ==============================================================================
BYBIT_API_KEY=tu_api_key_de_bybit_aqui
BYBIT_API_SECRET=tu_api_secret_de_bybit_aqui
BYBIT_TESTNET=True               # True = Cuenta Demo / Testnet | False = Cuenta Real
BYBIT_SYMBOL=BTCUSDT             # Símbolo en Bybit
BYBIT_LEVERAGE=10                # Apalancamiento en Margen Aislado (ej. 10x)
BYBIT_RISK_PCT=0.03              # Riesgo por trade (0.03 = 3% = $30 USD en cuenta de $1,000)

# ==============================================================================
# NOTIFICACIONES DE TELEGRAM
# ==============================================================================
TELEGRAM_BOT_TOKEN=tu_token_de_bot_aqui
TELEGRAM_CHAT_ID=tu_chat_id_aqui
```

---

## 5. Guía de Operación Paso a Paso

### Paso 1: Configurar Credenciales de Bybit
1. Inicia sesión en Bybit (ya sea en Testnet https://testnet.bybit.com o en Demo / Producción).
2. Ve a **API Management** -> **Create New Key**.
3. Selecciona **System-generated API Keys** y otorga permisos de **Orders** y **Positions** en el módulo **Contract / Unified Trading**.
4. Pega la `API Key` y `API Secret` en tu archivo `.env`.

### Paso 2: Entrenar y Serializar los Modelos de Bitcoin
Para entrenar o refrescar los pesos del modelo con los 5 años de datos de Dukascopy:

```bash
python train_gold_ai_scalper.py --csv data\BTCUSD_1min_5y.csv --bars 2160000 --timeframe 5min --tp-mult 1.5 --sl-mult 1.0 --hold-bars 20 --export-prefix btc_ai --config-path config_btc_ai_scalper.json --symbol BTCUSDT
```

Esto generará automáticamente:
* `models/btc_ai_buy_model.joblib`
* `models/btc_ai_sell_model.joblib`
* `config_btc_ai_scalper.json`

### Paso 3: Ejecución en Modo Demo / Testnet
Para iniciar el bot en tu cuenta Demo:

* **Opción A (Recomendada en Windows):** Haz doble clic en `run_btc_ai_bybit.bat`.
* **Opción B (Terminal):**
  ```bash
  python bot_btc_ai_scalper_bybit.py
  ```

### Paso 4: Ejecución en Producción Real
Cuando desees pasar a cuenta real:
1. En `.env`, cambia `BYBIT_TESTNET=False`.
2. Actualiza tu `BYBIT_API_KEY` y `BYBIT_API_SECRET` con las credenciales de tu cuenta real.
3. Ejecuta el bot:
   ```bash
   python bot_btc_ai_scalper_bybit.py --real
   ```

---

## 6. Gestión de Riesgo y Margen Aislado

1. **Margen Aislado (*Isolated Margin*):**
   * El bot configura automáticamente la posición en margen aislado con apalancamiento $10\times$.
   * Esto garantiza que en ningún escenario una operación pueda comprometer el resto del capital de la cuenta.

2. **Cálculo Dinámico del Tamaño de Posición ($Q_{\text{BTC}}$):**
   $$\text{Riesgo USD} = \text{Balance USDT} \times \text{BYBIT\_RISK\_PCT} \quad (\text{ej. } \$1,000 \times 0.03 = \$30.00)$$
   $$\Delta_{\text{Stop}} = 1.0 \times \text{ATR}(14)_{5\text{M}}$$
   $$Q_{\text{BTC}} = \frac{\text{Riesgo USD}}{\Delta_{\text{Stop}}}$$

   *Ejemplo:* Si Bitcoin cotiza a $\$90,000$, $\text{ATR} = \$300$, y arriesgas $\$30$:
   $$Q_{\text{BTC}} = \frac{\$30}{\$300} = 0.100\text{ BTC}$$
   Si el precio toca el Stop Loss ($\Delta = \$300$), la pérdida exacta será de $\$30.00\text{ USDT}$ ($3.0\%$).

3. **Órdenes Atómicas con Take Profit y Stop Loss:**
   * La orden a mercado se envía con los parámetros `takeProfit` y `stopLoss` vinculados en el motor de Bybit, garantizando ejecución inmediata sin latencia local.

4. **Time-Stop Institucional (20 Velas = 100 Minutos):**
   * Si la posición no alcanza ni el TP ni el SL tras 20 velas de 5M, el bot envía una orden de cierre a mercado (`reduceOnly=True`) para proteger la curva de equidad contra consolidaciones muertas.

---

## 7. Sistema de Auditoría y Logging Estructurado

El bot registra cada evento en dos capas independientes:

1. **Log Diario de Consola (`logs/btc_ai_scalper_YYYY-MM-DD.log`):**
   Registra cada ciclo de escaneo, klines descargados, valores de features e inferencia de LightGBM.
2. **Auditoría CSV (`logs/btc_ai_scalper_trades.csv`):**
   Columnas estructuradas para análisis en Excel/Pandas:
   * `timestamp`, `symbol`, `event_type`, `order_type`, `price`, `sl`, `tp`, `lots`, `risk_dist`, `rr_ratio`, `pnl`, `reason`, `details`.

---

## 8. Integración y Alertas de Telegram

El bot envía notificaciones formateadas en HTML:

* 🟢 **Apertura de Operación:** Dirección (BUY/SELL), Order ID, Convicción IA ($\tau$), Precio de Entrada, SL, TP, Cantidad en BTC y Riesgo en USDT.
* 📊 **Cierre de Operación:** Motivo de salida (Take Profit, Stop Loss o Time-Stop), Precio de Salida, PnL en USDT y Rendimiento en unidades $R$.
* 🚀 **Heartbeat de Inicio:** Confirmación del entorno (Demo vs Real), apalancamiento y porcentaje de riesgo.
