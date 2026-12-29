# 🤖 AGENTS.MD — Contexto Universal de Arquitectura para Asistentes de IA

> **Propósito:** Este archivo provee el contexto completo y conciso del ecosistema **TRIDENT_415** para que cualquier modelo o agente de Inteligencia Artificial (Antigravity, Cursor, Copilot, Claude Code, Windsurf, Aider, etc.) comprenda la arquitectura, estrategias, convenciones de archivos y reglas de seguridad sin necesidad de leer todo el árbol de archivos.

---

## 🏛️ 1. Visión General del Proyecto
**TRIDENT_415** es un ecosistema cuantitativo e institucional de trading algorítmico diseñado en **Python 3.10+** para operar en **MetaTrader 5 (MT5)** y exchanges cripto (**Bybit v5 API**), enfocado en Forex, Metales (`XAUUSD`), Índices (`USNDAQ100`, `DEU40`) y Criptomonedas (`BITCOIN`).

---

## 🔱 2. Mapa de Estrategias y Magic Numbers (MT5)

Cada bot en MT5 utiliza un **Magic Number** único para aislar sus órdenes, posiciones y bitácoras sin interferir con las demás:

| Estrategia | Bot en Vivo | Backtest / Optimizador | Configuración | Magic Number | Mercados / Símbolos |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Trident 415** | `bot_trident_mt5.py` | `backtest.py`<br>`optimize_trident.py` | Hardcoded / Watchlist | `415001` (Auto)<br>`415000` (Scan) | Multi-Activo (Forex, Oro, Índices) |
| **Scalp-Surfer Retest (SMC)** | `bot_scalp_retest_mt5.py` | `backtest_scalp_retest.py`<br>`optimize_scalp_retest.py` | `config_scalp_retest_*.json` | `415002` | `XAUUSD`, `USNDAQ100`, `EURUSD` |
| **Judas Swing** | `bot_judas_mt5.py` | `backtest_judas.py`<br>`optimize_judas.py` | `config_judas_*.json` | `415003` | `EURUSD`, `DEU40`, `GBPUSD` |
| **VSA-Absorption 151** | `bot_vsa_absorption_mt5.py` | `backtest_vsa_absorption.py`<br>`optimize_vsa_absorption.py` | `config_vsa_*.json` | `415004` (o `151001`) | `GOLD` (`XAUUSD`), `USNDAQ100` |
| **Range-Box 115** | `bot_range_box_mt5.py` | `backtest_range_box.py`<br>`optimize_range_box.py` | `config_range_box_*.json` | `415006` | Forex en rango (`EURGBP`, `AUDNZD`) |
| **Gold AI Scalper (ML)** | `bot_gold_ai_scalper_mt5.py` | `train_gold_ai_scalper.py`<br>`backtest_gold_ai_scalper.py` | `config_gold_ai_scalper.json` | `415005` | `XAUUSD` / `GOLD` (Riesgo: 1%) |
| **Bitcoin AI Scalper (ML)** | `bot_btc_ai_scalper_mt5.py`<br>`bot_btc_ai_scalper_bybit.py` | `train_gold_ai_scalper.py`<br>`backtest_gold_ai_scalper.py` | `config_btc_ai_scalper.json` | `415005` | `BITCOIN` / `BTCUSDT` (Riesgo: 3%) |

---

## 🧠 3. Metodología de Machine Learning (López de Prado)
Los bots de IA (`bot_gold_ai_scalper_*.py`, `bot_btc_ai_scalper_*.py`) se entrenan con `train_gold_ai_scalper.py` siguiendo principios de *Advances in Financial Machine Learning*:
1. **Triple Barrier Method:** Barreras dinámicas de Take Profit (1.5x - 1.8x ATR), Stop Loss (1.0x ATR) y Time-Stop (límite de velas).
2. **Event-Driven Sampling:** Filtros de volumen relativo ($RVOL \ge 1.05$), ratio de cuerpo y volatilidad para eliminar ruido y no operar en mercados muertos.
3. **Purged Walk-Forward Cross-Validation:** Separación temporal estricta con zonas de purga para evitar fuga de información (*Data Leakage* / *Lookahead Bias*).
4. **Calibración de Probabilidad OOS:** Optimización de umbrales $\tau_{buy}$ y $\tau_{sell}$ y reporte de Sharpe / Sortino Ratio anualizados.
5. **Modelos Persistidos:** Guardados en formato `.joblib` en `models/`.

---

## 📁 4. Convención de Archivos y Directorios

```text
├── data/                          # Historiales institucionales CSV de Dukascopy (1-minuto)
├── models/                        # Modelos LightGBM entrenados (.joblib)
├── results/                       # Bitácoras de trades (CSV), reportes (.txt) y curvas de equidad (.png/.html)
├── bot_*.py                       # Motores de ejecución en vivo (MT5 o Bybit)
├── backtest_*.py                  # Motores de simulación histórica
├── optimize_*.py                  # Optimizadores multi-núcleo (Grid Search paralelo)
├── train_*.py                     # Pipelines de entrenamiento de Machine Learning
├── config_*.json                  # Parámetros calibrados por activo y estrategia
├── run_*.bat                      # Lanzadores por lotes de Windows para VPS y local
├── bot_logger.py                  # Logger estructurado (JSONL + Telegram dispatcher)
└── download_dukascopy.py          # Descargador directo de datos M1 sin API key
```

---

## 🛡️ 5. Módulo Central de Logging y Alertas (`bot_logger.py`)
- **Estructura:** Todas las estrategias instancian `BotLogger(bot_name="NOMBRE", magic_number=XXXXXX)`.
- **Destinos:**
  1. Consola con formato visual y colores.
  2. Archivos JSONL rotativos en `logs/bot_audit.jsonl` (auditoría estructurada).
  3. Canal / Grupo de **Telegram** (asíncrono, con manejo de fallas de red y reconexión automática).
- **Mapeo de Símbolos:** Detecta automáticamente sufijos de broker (`XAUUSD.r`, `GOLD_i`, `BITCOIN.raw`) para que el bot funcione en cualquier cuenta.

---

## ⚠️ 6. Reglas Críticas para Cualquier IA que Modifique Este Código

1. **Cero Roturas de Código (Zero Breakage):**
   - Los bots en vivo (`bot_*.py`) y los archivos `.bat` están operando en producción/VPS.
   - NUNCA cambies o elimines nombres de claves existentes en los diccionarios o JSON de configuración (`config_*.json`).
   - Puedes agregar nuevas métricas o campos complementarios (ej. `sharpe_ratio`, `sortino_ratio`), pero sin alterar la estructura previa.
2. **Manejo de Errores e Índices en Pandas:**
   - La columna de tiempo puede ser columna `data["datetime"]` o el índice `DatetimeIndex`. Ambas variantes deben ser soportadas de forma segura:
     ```python
     dts = data["datetime"] if "datetime" in data.columns else data.index
     ```
3. **Gestión de Riesgo y Posición:**
   - Todo trade debe calcular su lotaje exacto en función del balance/equity y el porcentaje de riesgo (`risk_pct`), respetando el `step_lot`, `min_lot` y `max_lot` del broker.
4. **Sincronización Git:**
   - Toda mejora sustancial debe ser probada con compilación previa (`py_compile`) y sincronizada a la rama `main`.
5. **Mantenimiento y Actualización Obligatoria de Documentación:**
   - Siempre que se cree una nueva estrategia, se agregue un nuevo bot o script, se agreguen nuevas métricas (ej. nuevos ratios cuantitativos), o se modifiquen flujos operativos, la IA **DEBE** actualizar inmediatamente la documentación del proyecto (`AGENTS.md`, `PROJECT_CONTEXT.md`, `README.md` o el manual `.md` específico).
   - La documentación nunca debe quedar desactualizada respecto al código en producción.
