# 🏛️ Documentación Oficial: GOLD AI SCALPER (XAUUSD M5)

Sistema Cuantitativo de Trading Institucional basado en **Machine Learning (LightGBM)**, **Etiquetado por Triple Barrera (Triple Barrier Method)** y **Muestreo por Eventos (Event-Driven Meta-Labeling)** con ejecución automatizada en **MetaTrader 5**, auditoría dual en logs/CSV y notificaciones en tiempo real vía **Telegram**.

---

## 📑 Tabla de Contenidos
1. [Arquitectura Cuantitativa y Machine Learning](#1-arquitectura-cuantitativa-y-machine-learning)
2. [Estructura de Archivos del Proyecto](#2-estructura-de-archivos-del-proyecto)
3. [Requisitos e Instalación](#3-requisitos-e-instalación)
4. [Configuración de Variables de Entorno (`.env`)](#4-configuración-de-variables-de-entorno-env)
5. [Guía de Operación Paso a Paso](#5-guía-de-operación-paso-a-paso)
   - [Paso 1: Entrenamiento y Calibración de la IA](#paso-1-entrenamiento-y-calibración-de-la-ia)
   - [Paso 2: Backtesting y Validación Ciega con Fricción Real](#paso-2-backtesting-y-validación-ciega-con-fricción-real)
   - [Paso 3: Ejecución en Modo Simulación (`--dry-run`)](#paso-3-ejecución-en-modo-simulación---dry-run)
   - [Paso 4: Ejecución en Vivo en MetaTrader 5](#paso-4-ejecución-en-vivo-en-metatrader-5)
6. [Sistema de Auditoría y Logging Estructurado](#6-sistema-de-auditoría-y-logging-estructurado)
7. [Integración y Alertas de Telegram](#7-integración-y-alertas-de-telegram)
8. [Gestión de Riesgo y Parámetros Institucionales](#8-gestión-de-riesgo-y-parámetros-institucionales)

---

## 1. Arquitectura Cuantitativa y Machine Learning

El sistema sigue la metodología estándar de fondos cuantitativos (*Marcos López de Prado - Advances in Financial Machine Learning*):

```
┌────────────────────────────────────────────────────────────────────────┐
│                        DATASET HISTÓRICO (6 AÑOS)                      │
│                  2,126,695 Velas 1M  ->  425,449 Velas 5M              │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                  FEATURE ENGINEERING MICROESTRUCTURAL (23)             │
│  • Volatilidad: ATR(14) Normalizado, Squeeze Ratio (ATR_14 / ATR_50)  │
│  • Anatomía de Velas: Body Ratio, Upper Wick, Lower Wick               │
│  • Momentum Logarítmico: Retornos 1, 2, 3, 5, 8 y 13 periodos          │
│  • Medias Institucionales: Distancias a EMA9, EMA21, EMA50, EMA200     │
│  • Filtro Macro: Distancia a EMA50 de 1H y 4H                          │
│  • Order Flow Proxy: Delta de presión compradora/vendedora * RVOL      │
│  • Oscilador: RSI(14) Normalizado + Pendiente de aceleración (3 velas) │
│  • Ciclado Horario: Encodings Seno/Coseno de hora UTC + Flag de Sesión │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│             FILTRO DE EVENTOS (EVENT-DRIVEN META-LABELING)             │
│  • Sesión Activa Londres/NY: 07:00 a 19:00 UTC (01:00 a 13:00 GMT-6)  │
│  • RVOL >= 1.05  O  Volatility Ratio >= 0.85                          │
│  • Body Ratio >= 0.35 (Descarta el 85% de consolidación plana)         │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│                 TRIPLE BARRIER METHOD & ENSEMBLE ML                    │
│  • Barrera TP: +1.6x ATR(14) | Barrera SL: -1.0x ATR(14)               │
│  • Barrera Temporal: Expiración a 20 velas (100 minutos)               │
│  • Sub-Modelos Independientes: LightGBM (BUY) + LightGBM (SELL)        │
│  • Optimización de Umbral: Calibración empírica Tau (τ >= 0.42)        │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Estructura de Archivos del Proyecto

| Archivo | Descripción |
| :--- | :--- |
| `train_gold_ai_scalper.py` | Pipeline completo de entrenamiento, feature engineering, etiquetado y exportación de modelos. |
| `backtest_gold_ai_scalper.py` | Motor de simulación y validación sobre datos ciegos Out-of-Sample con spread y comisiones reales. |
| `bot_gold_ai_scalper_mt5.py` | Bot de ejecución en tiempo real conectado a MetaTrader 5, Telegram y auditoría. |
| `run_gold_ai.bat` | Lanzador por lotes (.bat) para Windows con detección automática de Python y configuración de producción. |
| `run_fleet.bat` | Lanzador maestro que orquesta la flota completa de bots institucionales en ventanas independientes. |
| `config_gold_ai_scalper.json` | Archivo central de configuración con umbrales de IA ($\tau$), ratios de riesgo y features. |
| `bot_logger.py` | Sistema centralizado de logging dual (consola + archivo diario) y auditoría estructurada en CSV. |
| `news_filter.py` | Módulo de protección macroeconómica contra noticias de alto impacto (NFP, CPI, FOMC) y spread excesivo. |
| `models/` | Directorio con los clasificadores binarios serializados (`gold_ai_buy_model.joblib` y `gold_ai_sell_model.joblib`). |
| `logs/` | Directorio con logs diarios (`gold_ai_scalper_YYYY-MM-DD.log`) y auditoría (`gold_ai_scalper_trades.csv`). |

---

## 3. Requisitos e Instalación

Asegúrate de contar con **Python 3.10+** y ejecutar la instalación de librerías requeridas:

```bash
pip install MetaTrader5 lightgbm scikit-learn pandas numpy requests python-dotenv joblib matplotlib
```

---

## 4. Configuración de Variables de Entorno (`.env`)

Crea o edita tu archivo `.env` en la raíz del proyecto con tus credenciales:

```env
# ==============================================================================
# CONFIGURACIÓN DE TELEGRAM NOTIFICATIONS
# ==============================================================================
TELEGRAM_BOT_TOKEN=1234567890:ABCdefGHIjklMNOpqrsTUVwxyz
TELEGRAM_CHAT_ID=-1001234567890

# ==============================================================================
# GESTIÓN DE RIESGO
# ==============================================================================
RISK_PCT=0.01                 # 1% de riesgo por trade
MAX_SPREAD_POINTS=35          # Spread máximo permitido (35 puntos = $0.35 en Oro)
```

---

## 5. Guía de Operación Paso a Paso

### Paso 1: Entrenamiento y Calibración de la IA
Entrena los sub-modelos de Compra y Venta sobre el histórico de Oro con el time-frame óptimo de 5 minutos:

```powershell
python train_gold_ai_scalper.py --csv data\GOLD_1min_6y.csv --bars 2160000 --timeframe 5min --tp-mult 1.6 --sl-mult 1.0 --hold-bars 20
```

*Salida:* Genera `models/gold_ai_buy_model.joblib`, `models/gold_ai_sell_model.joblib` y `config_gold_ai_scalper.json`.

---

### Paso 2: Backtesting y Validación Ciega con Fricción Real
Evalúa el desempeño en el año fuera de muestra (OOS) simulando un spread real de $0.25 (2.5 pips):

```powershell
python backtest_gold_ai_scalper.py --csv data\GOLD_1min_6y.csv --bars 360000 --spread 2.5
```

*Métricas esperadas (Test Ciego OOS 1 Año):*
* **Trades ejecutados:** ~268
* **Win Rate:** **43.3%** (vs 38.5% breakeven en ratio 1:1.6)
* **Profit Factor:** **1.12**
* **Retorno Neto:** **+18.38 R**

---

### Paso 3: Ejecución en Modo Simulación (`--dry-run`)
Prueba la conexión a MT5, el cálculo de features, la inferencia de la IA, el registro de auditoría y las alertas de Telegram sin arriesgar capital real:

```powershell
python bot_gold_ai_scalper_mt5.py --symbol GOLD --dry-run
```

---

### Paso 4: Ejecución en Vivo en MetaTrader 5
Inicia el bot en modo de trading real:

```powershell
python bot_gold_ai_scalper_mt5.py --symbol GOLD --risk 0.01 --max-spread 35
```

#### Argumentos de Línea de Comandos:
* `--symbol`: Símbolo del activo en tu broker (ej. `GOLD`, `XAUUSD`, `GOLD.a`, `XAUUSDm`). Por defecto: `GOLD`.
* `--risk`: Fracción de balance a arriesgar por trade (ej. `0.01` = 1%).
* `--max-spread`: Límite máximo de spread en puntos para abortar entradas (default: `35`).
* `--dry-run`: Modo paper trading (simulado).
* `--once`: Ejecuta una sola evaluación y finaliza (ideal para tareas programadas).
* `--interval`: Segundos entre cada sondeo (default: `10`).
* `--no-news-filter`: Desactiva el bloqueo preventivo por noticias económicas.

---

## 6. Sistema de Auditoría y Logging Estructurado

El bot integra `bot_logger.py` para cumplir con estándares de auditoría financiera:

### 1. Archivo de Log Diario (`logs/gold_ai_scalper_YYYY-MM-DD.log`)
Registra cada mensaje de consola, evaluación de velas, ticks, scores de convicción de la IA y respuestas del servidor de MT5 con marca de tiempo precisa en hora local (GMT-6).

### 2. CSV Estructurado de Auditoría (`logs/gold_ai_scalper_trades.csv`)
Cada evento del ciclo de vida de una orden se guarda con las siguientes columnas:
* `timestamp`: Fecha y hora exacta (GMT-6).
* `symbol`: Símbolo operado (ej. `GOLD`).
* `magic`: Magic Number del bot (`415003`).
* `event_type`: Tipo de evento (`ORDER_FILLED`, `TRADE_CLOSED`, `ORDER_BLOCKED`, `SIGNAL_AI`).
* `ticket`: Número de ticket asignado por MT5.
* `order_type`: `BUY` o `SELL`.
* `price`: Precio de ejecución.
* `sl`: Nivel de Stop Loss fijado por ATR.
* `tp`: Nivel de Take Profit fijado por ATR.
* `lots`: Volumen calculado.
* `risk_dist`: Distancia en precio del Stop Loss ($1.0 \times \text{ATR}$).
* `rr_ratio`: Ratio Riesgo:Beneficio (`1:1.60`).
* `spread`: Spread en puntos al momento del trade.
* `pnl`: Ganancia/Pérdida en USD tras el cierre.
* `reason`: Motivo de cierre o bloqueo (`TAKE_PROFIT`, `STOP_LOSS`, `TIME_EXPIRED`, `SPREAD_HIGH`, `NEWS_BLOCKED`).
* `details`: Score de convicción $\tau$, ATR y datos complementarios.

---

## 7. Integración y Alertas de Telegram

El bot envía notificaciones formateadas en HTML en tres momentos clave:

### 🟢 1. Notificación de Entrada (Orden Ejecutada)
```html
🏛️ GOLD AI SCALPER — SEÑAL EJECUTADA
━━━━━━━━━━━━━━━━━━━━━━
Símbolo: GOLD
Dirección: 🟢 [BUY]
Ticket: #98412034
Precio Entrada: 2642.50
Stop Loss: 2636.10 (-6.40)
Take Profit: 2652.74 (+10.24)
Ratio R:R: 1:1.60
Volumen: 0.16 Lotes (~$100.00 riesgo)
━━━━━━━━━━━━━━━━━━━━━━
🧠 Convicción IA (τ): 48.7%
📊 ATR(14) 5M: $6.40
🛡️ Spread Entrada: 18.0 pts ($0.18)
⏰ Hora: 08:35:00 GMT-6
```

### 🏁 2. Notificación de Salida (Posición Cerrada)
```html
📊 GOLD AI SCALPER — POSICIÓN CERRADA
━━━━━━━━━━━━━━━━━━━━━━
Símbolo: GOLD (#98412034)
Resultado: 🎉 GANADORA (TP ALCANZADO)
PnL Neto ($): +$160.00
Retorno (R): +1.60 R
Entrada: 2642.50 | Salida: 2652.74
Motivo: TAKE_PROFIT
Duración: 42.5 min
⏰ Hora: 09:17:30 GMT-6
```

---

## 8. Gestión de Riesgo y Parámetros Institucionales

1. **Cálculo de Lotes Dinámico:**
   $$\text{Lotes} = \frac{\text{Balance} \times \text{RiskPct}}{\text{Distancia SL} \times \text{ContractSize}}$$
2. **Tope de Seguridad (Max Lot Cap):**
   Máximo $0.50$ lotes por cada $\$1,000$ USD de balance para prevenir anomalías de apalancamiento.
3. **Time-Stop / Exhalación Temporal:**
   Si una posición permanece abierta por más de **20 velas de 5 minutos (100 minutos)** sin alcanzar ni TP ni SL, el bot evalúa su cierre a mercado para evitar quedar atrapado en pérdida de liquidez o cambios de sesión.
4. **Magic Number:**
   `415003` para aislar las órdenes del Scalper de cualquier otra estrategia manual o automática en la misma cuenta.
