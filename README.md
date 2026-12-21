# 🔱 TRIDENT 415 - Multi-Timeframe Trading System

Estrategia cuantitativa y monitor en tiempo real basado en la sincronía de 3 temporalidades:
- **Macro (4H):** Identificación de zonas vivas de Soporte/Resistencia dinámicas e invalidación de zonas rotas + Filtro de tendencia con **EMA 50**.
- **Intermedio (15M):** Trampa de mechas institucionales (ratio mecha/cuerpo $\ge 2.5$).
- **Micro (5M):** Confirmación de quiebre de estructura e ingreso con **Buy/Sell Limit al 40% de retroceso** con Stop Loss en buffer ATR 0.8 y objetivo **RR 1:2.0**.

---

## 🏆 Métricas Cuantitativas Validadas (3 Años de Datos Reales 2023–2026)

Simulado sobre más de 1.1 millones de velas en los 5 pares líderes:

| Métrica | Portafolio Top 5 |
| :--- | :--- |
| **Activos Líderes** | `XAU/USD`, `USD/CHF`, `USD/JPY`, `AUD/USD`, `USD/CAD` |
| **Win Rate Global** | **57.9%** (con ratio 1:2.0) |
| **Profit Factor** | **2.75** |
| **Max Drawdown** | **4.99%** (en 3 años continuos) |
| **Rendimiento Acumulado** | **+161.69%** ($1,000 → $2,616.88 arriesgando 1% por trade) |
| **Horario de Operación** | Sesión Activa **6:00 AM a 4:00 PM GMT-6** (Lunes a Viernes) |

---

## 📁 Componentes del Sistema

1. **`bot_vsa_absorption_mt5.py`:** Bot institucional de auto-ejecución MT5 para la estrategia **VSA-Absorption 151** (1H $\to$ 5M $\to$ 1M). Combina S/R de 1H con filtro de volumen Wyckoff en 5M ($RVol \ge 1.3 - 1.5$) y ejecución quirúrgica en 1M (MARKET para NASDAQ y LIMIT para Oro/Forex). Magic Number: `151001`.
2. **`run_vsa_bot.bat`:** Lanzador por lotes en un clic para el bot VSA-Absorption 151 en Windows.
3. **`backtest_vsa_absorption.py`:** Motor vectorizado de alta velocidad para simulación histórica de VSA-Absorption 151.
4. **`optimize_vsa_absorption.py`:** Optimizador multi-núcleo en grilla exhaustiva (1,620 combinaciones) para calibrar el modo de entrada, R:R, RVol y S/R por activo.
5. **`ESTRATEGIA_ABSORCION_VSA_1H_5M_1M.md`:** Documentación técnica completa de la estrategia VSA-Absorption 151 y resultados cuantitativos.
6. **`bot_trident_mt5.py`:** Bot de ejecución automática de la estrategia **TRIDENT 415** (4H $\to$ 15M $\to$ 5M) para MetaTrader 5 (MT5). Coloca órdenes pendientes Limit al 40% de retroceso, gestiona cancelación por timeout (30 min), opera con RR 1:2.0 y soporta carga dinámica de activos recomendados con `--from-watchlist`. Magic Number: `415002`.
2. **`scan_trident_weekly.py`:** Escáner semanal multi-activo (Forex, Metales, Índices y Acciones Líderes como NVDA, AAPL). Clasifica oportunidades con un Opportunity Score (0-100), genera gráficos técnicos 4H en tema oscuro enviados a Telegram y exporta la selección a `watchlist_trident.json`.
3. **`run_scanner.bat`:** Lanzador por lotes del escáner semanal con soporte para modo continuo `--daemon` (ideal para VPS, chequeo autónomo los domingos) o escaneo manual inmediato (`--now`).
4. **`run_fleet.bat`:** Lanzador maestro de la flota institucional completa en 4 ventanas independientes: Bot Judas, Bot Scalp-Surfer, Bot Trident y Escáner Semanal en background.
5. **`bot_scalp_retest_mt5.py`:** Bot de scalping ultra-rápido sobre retesteos post-CHoCH con Fibo limit en 1M. Magic Number: `415003`.
6. **`bot_scalp_mt5.py`:** Bot de ejecución algorítmica ultra-rápida conectado a MetaTrader 5 (MT5). Ejecuta la estrategia institucional **SCALP-SURFER SMC** con sincronía 1H / 15M / 1M. Magic Number: `415001`.
7. **`monitor_mtf.py`:** Monitor continuo en vivo para Render (Web Service gratuito con keep-alive). Monitorea los 5 activos, calcula automáticamente el tamaño de posición (lotes/microlotes) y envía gráficos a Telegram.
8. **`backtest_scalp.py`:** Motor de simulación y backtesting multi-temporal (1H, 15M, 1M) para SCALP-SURFER SMC con generación automática de curvas de capital y test comparativo A/B (`--no-1h-filter`).
9. **`download_dukascopy.py`:** Descargador gratuito de datos históricos institucionales en 1M directamente desde Dukascopy en formato CSV (sin límites, sin API key y sin librerías externas; soporta `--symbol`, `--symbols`, `--years`, `--start` y `--end` con reanudación automática).
10. **`backtest.py`:** Motor de simulación histórica de la estrategia TRIDENT 415 con curva de capital y métricas de rendimiento.
11. **`xauusd_mtf_sr.pine`:** Indicador completo para TradingView en Pine Script v5 con alertas JSON webhook.
12. **`TRIDENT_MT5_MANUAL.md`:** Manual de instalación, configuración, escáner semanal multi-activo y ejecución del bot MT5 para TRIDENT 415.
13. **`SCALP_SURFER_MANUAL.md`:** Manual institucional de la estrategia SCALP-SURFER SMC (Filtro 1H, Semáforo 15M, Sweeps y CHoCH en 1M con métricas validadas).
14. **`MT5_BOT_MANUAL.md`:** Guía de operación, instalación y ejecución del bot MT5 de scalping en Windows y VPS.
15. **`optimize_scalp.py`:** Optimizador cuantitativo multi-núcleo (Grid Search paralelo) para calibrar R:R, Lookback de barrida, tiempo de espera CHoCH y colchón ATR de SL, con generación de heatmaps y exportación a JSON.
16. **`OPTIMIZER_MANUAL.md`:** Manual completo del optimizador de parámetros, interpretación de mapas de calor e integración directa con MT5.
17. **`BACKTEST_MANUAL.md`:** Manual paso a paso para descargar datos y realizar simulaciones.
18. **`bot_judas_mt5.py`:** Bot MT5 autónomo para la estrategia institucional **JUDAS SWING** (Apertura de Frankfurt y Londres 01:00 - 03:30 GMT-6). Opera barridas de rangos asiáticos con Magic Number `415003`.
19. **`backtest_judas.py` & `optimize_judas.py`:** Motor y optimizador paralelo multi-núcleo para Judas Swing con generación de reportes HTML interactivos y exportación JSON.
20. **`JUDAS_MANUAL.md`:** Manual operativo y fundamentos cuantitativos del Judas Swing en EURUSD (PF 1.54, +138.26%) y DEU40 (PF 1.10, +24.34%).
