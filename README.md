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

1. **`bot_trident_mt5.py`:** Bot de ejecución automática de la estrategia **TRIDENT 415** (4H $\to$ 15M $\to$ 5M) para MetaTrader 5 (MT5). Coloca órdenes pendientes Limit al 40% de retroceso, gestiona cancelación por timeout (30 min) y opera con RR 1:2.0. Magic Number: `415002`.
2. **`bot_scalp_mt5.py`:** Bot de ejecución algorítmica ultra-rápida conectado a MetaTrader 5 (MT5). Ejecuta la estrategia institucional **SCALP-SURFER SMC** con sincronía 1H / 15M / 1M. Magic Number: `415001`.
3. **`monitor_mtf.py`:** Monitor continuo en vivo para Render (Web Service gratuito con keep-alive). Monitorea los 5 activos, calcula automáticamente el tamaño de posición (lotes/microlotes) y envía gráficos a Telegram.
4. **`backtest_scalp.py`:** Motor de simulación y backtesting multi-temporal (1H, 15M, 1M) para SCALP-SURFER SMC con generación automática de curvas de capital y test comparativo A/B (`--no-1h-filter`).
5. **`download_dukascopy.py`:** Descargador gratuito de datos históricos de Dukascopy en formato CSV (sin límites ni API key, soporta 1min, 5min, 15min, 1h, 4h).
6. **`backtest.py`:** Motor de simulación histórica de la estrategia TRIDENT 415 con curva de capital y métricas de rendimiento.
7. **`xauusd_mtf_sr.pine`:** Indicador completo para TradingView en Pine Script v5 con alertas JSON webhook.
8. **`TRIDENT_MT5_MANUAL.md`:** Manual de instalación, configuración y ejecución del bot MT5 para TRIDENT 415.
9. **`SCALP_SURFER_MANUAL.md`:** Manual institucional de la estrategia SCALP-SURFER SMC (Filtro 1H, Semáforo 15M, Sweeps y CHoCH en 1M con métricas validadas).
10. **`MT5_BOT_MANUAL.md`:** Guía de operación, instalación y ejecución del bot MT5 de scalping en Windows y VPS.
11. **`optimize_scalp.py`:** Optimizador cuantitativo multi-núcleo (Grid Search paralelo) para calibrar R:R, Lookback de barrida, tiempo de espera CHoCH y colchón ATR de SL, con generación de heatmaps y exportación a JSON.
12. **`OPTIMIZER_MANUAL.md`:** Manual completo del optimizador de parámetros, interpretación de mapas de calor e integración directa con MT5.
13. **`BACKTEST_MANUAL.md`:** Manual paso a paso para descargar datos y realizar simulaciones.
14. **`bot_judas_mt5.py`:** Bot MT5 autónomo para la estrategia institucional **JUDAS SWING** (Apertura de Frankfurt y Londres 01:00 - 03:30 GMT-6). Opera barridas de rangos asiáticos con Magic Number `415003`.
15. **`backtest_judas.py` & `optimize_judas.py`:** Motor y optimizador paralelo multi-núcleo para Judas Swing con generación de reportes HTML interactivos y exportación JSON.
16. **`JUDAS_MANUAL.md`:** Manual operativo y fundamentos cuantitativos del Judas Swing en EURUSD (PF 1.54, +138.26%) y DEU40 (PF 1.10, +24.34%).
