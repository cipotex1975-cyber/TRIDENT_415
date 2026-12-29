# 🧭 PROJECT_CONTEXT.MD — Ecosistema Cuantitativo TRIDENT_415

Este documento resume la arquitectura técnica del repositorio para desarrolladores y sistemas de IA.

---

### 📌 Resumen Rápido
- **Especialidad:** Trading Algorítmico Cuantitativo y Machine Learning Financiero.
- **Plataformas de Ejecución:** MetaTrader 5 (MT5 Python API) y Bybit v5 API (`pybit`).
- **Lenguaje:** Python 3.10+ (NumPy, Pandas, LightGBM / XGBoost, Joblib, MetaTrader5, Pybit).
- **Control de Flota:** Magic Numbers únicos por bot (`415001` - `415006`), logger estructurado en JSONL y alertas en tiempo real vía Telegram.

---

### 🗺️ Guía de Referencia Rápida de Archivos

| Necesidad | Archivo / Script |
| :--- | :--- |
| **Contexto Completo para IAs** | `AGENTS.md` |
| **Descargar Historial M1** | `download_dukascopy.py` |
| **Entrenar Modelo IA** | `train_gold_ai_scalper.py` |
| **Backtest IA con Fricción** | `backtest_gold_ai_scalper.py` |
| **Bot MT5 Bitcoin IA** | `bot_btc_ai_scalper_mt5.py` / `run_btc_ai_mt5.bat` |
| **Bot MT5 Oro IA** | `bot_gold_ai_scalper_mt5.py` / `run_gold_ai_mt5.bat` |
| **Bot Bybit Bitcoin IA** | `bot_btc_ai_scalper_bybit.py` / `run_btc_ai_bybit.bat` |
| **Bot MT5 Judas Swing** | `bot_judas_mt5.py` / `run_judas_bot.bat` |
| **Bot MT5 Scalp Retest** | `bot_scalp_retest_mt5.py` / `run_scalp_retest_bot.bat` |
| **Bot MT5 VSA Absorption** | `bot_vsa_absorption_mt5.py` / `run_vsa_bot.bat` |
| **Bot MT5 Range Box** | `bot_range_box_mt5.py` / `run_range_box_bot.bat` |
| **Bot MT5 Trident 415** | `bot_trident_mt5.py` / `run_trident_bot.bat` |
| **Escáner Semanal 4H** | `scan_trident_weekly.py` / `run_scanner.bat` |
| **Lanzador Maestro Flota** | `run_fleet.bat` |

---

### ⚙️ Reglas de Operación
1. **Riesgo:** 1% por trade para Forex / Metales / Índices (`risk_pct = 0.01`), 3% para Bitcoin (`risk_pct = 0.03`).
2. **Fricción Real:** Siempre incluir spread dinámico, comisiones y slippage en backtests.
3. **Métricas Clave:** Win Rate, Profit Factor, Net R, Max Drawdown, Sharpe Ratio Anualizado, Sortino Ratio Anualizado.
4. **Documentación Viva:** Cualquier cambio estructural, nuevo bot o nueva métrica debe documentarse de inmediato en `AGENTS.md` y manuales correspondientes.
