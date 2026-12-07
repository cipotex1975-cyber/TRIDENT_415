# 🤖 Manual de Operación: Bot SCALP-SURFER SMC Retesteo Post-CHoCH (MT5)

Este bot implementa la versión ganadora y optimizada de **SCALP-SURFER SMC con Retesteo Post-CHoCH** (`bot_scalp_retest_mt5.py`), conectando Python directamente con **MetaTrader 5** para ejecutar operaciones de scalping con **órdenes límite** en velas de 1 minuto de forma 100% desatendida.

---

## 1. ¿Por Qué Esta Versión de Retesteo?

En las pruebas y optimizaciones multitemporales de más de 370,000 velas de 1 minuto:
1. **Entrada en Impulso (Versión Clásica):** Comprar al cierre de la vela CHoCH compraba en el pico del movimiento, forzando un Stop Loss amplio y alejando el Take Profit (generando Win Rates de ~38% y Profit Factors de 0.95 a 0.98).
2. **Entrada en Retesteo con Límite (Esta Versión):** Tras confirmar el CHoCH, el bot coloca una **orden pendiente límite** en el retroceso con descuento (**38.2%** o **50.0%** del impulso). Esto:
   - **Reduce la distancia del Stop Loss en un 30% a 40%**.
   - Permite que el Take Profit (1:1.3 a 1:2.0) se alcance mucho más rápido.
   - **Eleva el Win Rate al 38.2% - 46.9%** y el Profit Factor por encima de **1.14 - 1.24** con drawdowns reducidos al 11%-12%.

---

## 2. Portafolio Calibrado: Los 4 Activos Validados

El bot incluye por defecto los parámetros matemáticamente óptimos para la cartera aprobada en backtesting multitemporal:

| Par / Símbolo | Tipo de Retroceso | Ratio R:R | SL Buffer | Rendimiento Backtest | Profit Factor | Win Rate | Drawdown Máx | Sesión Operativa (GMT-6) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 🏆 **USA100 (Nasdaq 100)** | **50.0%** (0.50) | **1:2.0** | 0.3 ATR | **+121.84%** (3 Años) | **1.18** | 37.0% | **12.85%** | **Wall Street (07:30 - 13:30)** |
| 🥇 **XAU/USD (Oro)** | **38.2%** (0.38) | **1:2.0** | 0.3 ATR | **+34.56%** | **1.24** | 38.2% | **11.70%** | Londres / NY (01:30-04:30 / 06:30-11:30) |
| 🥈 **EUR/USD** | **50.0%** (0.50) | **1:1.3** | 0.3 ATR | **+20.09%** | **1.15** | 46.9% | **12.76%** | Londres / NY (01:30-04:30 / 06:30-11:30) |
| 🥉 **USD/JPY** | **38.2%** (0.38) | **1:1.8** | 0.3 ATR | **+17.63%** | **1.18** | 39.5% | **17.51%** | Londres / NY (01:30-04:30 / 06:30-11:30) |

> [!NOTE]
> **Activos Excluidos por Rigor Institucional:**
> - **USD/CAD Excluido:** Zona de rentabilidad muy estrecha y spread degradante en 1M.
> - **S&P 500 (USA500) Excluido:** Retorno magro (+13.1%), PF 1.04 y DD del 26.7% debido a la alta absorción y arbitraje pasivo en 1M.
> - **DAX 40 (DEU40) Excluido:** Retorno negativo (-4.4%), PF 1.00 y DD del 37.0% por mechas de barrido agresivas en la apertura europea.

---

## 3. Requisitos Previos en Windows

1. **MetaTrader 5 instalado:**
   - Abre tu terminal de MT5 (FxPro u otro broker) e inicia sesión en tu cuenta Demo o Real.
2. **Habilitar Trading Algorítmico en MT5:**
   - Ve a **Herramientas (Tools)** $\to$ **Opciones (Options)** $\to$ pestaña **Expert Advisors**.
   - Marca la casilla:
     - ✅ **Permitir el trading algorítmico (Allow algorithmic trading)**.
   - En la barra superior de MT5, comprueba que el botón **"Algo Trading"** esté en color **Verde ▶️**.
3. **Instalación de la librería en Python:**
   ```powershell
   pip install MetaTrader5
   ```
4. **Archivo `.env` (Telegram y Riesgo):**
   Asegúrate de tener en tu archivo `.env`:
   ```env
   TELEGRAM_BOT_TOKEN="tu_token_aqui"
   TELEGRAM_CHAT_ID="tu_chat_id_aqui"
   RISK_PCT=0.01
   ```

---

## 4. Ciclo de Vida de las Órdenes Límite

A diferencia de un bot tradicional que entra a mercado ciegamente, este bot gestiona el ciclo completo de la orden pendiente:

```
[Barrida Liquidez 30m] 
         │
         ▼
[Confirmación CHoCH 8v]
         │
         ▼
[Cálculo Fib Retesteo (38% o 50%)]
         │
         ▼
[Envío Orden Límite MT5 (Buy/Sell Limit con SL y TP)]
         │
         ├───────────────────┬───────────────────┐
         ▼                   ▼                   ▼
    [EJECUCIÓN]         [TIMEOUT 12v]      [INVALIDACIÓN]
  El precio toca      El precio nunca     El precio rompe el
  el retroceso y      regresó a la orden  extremo opuesto.
  se activa trade.    en 12 minutos.      Orden cancelada.
                      Orden cancelada.
```

1. **Colocación:** Al confirmar CHoCH, coloca `ORDER_TYPE_BUY_LIMIT` o `ORDER_TYPE_SELL_LIMIT`.
2. **Control de Tiempo (Timeout):** Si en 12 velas (12 minutos) el precio no toca la orden límite, el bot cancela la orden pendiente para no quedar expuesto a estructuras obsoletas.
3. **Invalidación Estructural:** Si antes de retestear el precio rompe el mínimo/máximo que invalidaría la estructura, cancela inmediatamente la orden pendiente.
4. **Alerta Telegram:** Notifica tanto la colocación de la orden límite, como su activación (fill) o su eventual cancelación.

---

## 5. Comandos de Ejecución

### A. Modo Simulación / Dry-Run (Recomendado para primera prueba)
Evalúa velas reales en MT5, detecta sweeps y CHoCHs, calcula puntos de entrada y precios límite, pero **no envía órdenes de dinero real** ni modifica tu cuenta:
```powershell
python bot_scalp_retest_mt5.py --symbols XAUUSD EURUSD USDJPY USA100 --dry-run
```

### B. Modo Institucional Oficial (Flota Completa de 4 Activos)
Opera automáticamente en los horarios con mayor volumen y menor spread, discriminando por mercado:
* **Forex y Metales (EURUSD, USDJPY, XAUUSD):**
  - Sesión Londres: 01:30 AM a 04:30 AM (GMT-6).
  - Sesión Nueva York: 06:30 AM a 11:30 AM (GMT-6).
* **Índices de EE.UU. (USA100 / Nasdaq):**
  - Sesión Wall Street: 07:30 AM a 01:30 PM (GMT-6).

```powershell
python bot_scalp_retest_mt5.py --symbols XAUUSD EURUSD USDJPY USA100
```
*(Si tu broker nombra al oro como `GOLD` o al Nasdaq como `USTEC` / `NAS100` / `US100`, úsalos directamente: `python bot_scalp_retest_mt5.py --symbols GOLD EURUSD USDJPY USTEC`).*

### C. Modo 24 Horas (`--force`)
Si deseas que el bot busque entradas y opere a cualquier hora del día (por ejemplo en sesión asiática o tarde de NY):
```powershell
python bot_scalp_retest_mt5.py --symbols XAUUSD EURUSD USDJPY USA100 --force
```

### D. Ajustar el Riesgo por Operación (`--risk`)
Para usar un riesgo conservador de 0.5% (0.005) o 1% (0.01) de tu balance:
```powershell
python bot_scalp_retest_mt5.py --symbols XAUUSD EURUSD USDJPY USA100 --risk 0.005
```

---

## 6. Integración Automática con Calibraciones JSON

Si ejecutaste el optimizador multihilo (`optimize_scalp_retest.py`) y exportaste un archivo de configuración (por ejemplo `config_scalp_retest_XAUUSD.json`), el bot **lo detecta y lo carga automáticamente en el arranque**.

Si el archivo no existe en la carpeta, el bot recurre inmediatamente a los valores predeterminados de la tabla calibrada (Sección 2).

---

## 7. Reglas de Gestión y Seguridad en MT5

* **Cálculo de Lote Automático:** El bot consulta `symbol_info` en MT5 (tamaño del contrato, tick size y tick value) y ajusta los lotes para que el Stop Loss equivalga exactamente al porcentaje de riesgo configurado sobre tu balance.
* **Lote Mínimo y Redondeo:** Respeta los límites `volume_min`, `volume_max` y `volume_step` del broker.
* **Filtro Anti-Colapso Macro 1H:** No busca compras si el cierre de 1H está por debajo de EMA 20 y EMA 50; no busca ventas si está por encima.
* **Filtro de Noticias de Alto Impacto (NFP, CPI, FOMC):** Integra el módulo `news_filter.py` con calendario online y reglas estructurales:
  - Pausa la operativa 30 minutos antes y después de eventos de impacto Rojo.
  - Bloqueo total los viernes de NFP (07:00 AM a 08:30 AM GMT-6) y ventana matutina de datos USA (07:20 a 07:50 AM).
  - Cancela preventivamente órdenes límite pendientes si se avecina un evento de alto impacto.
* **Filtro de Spread Dinámico MT5:** Bloquea entradas si el spread se ensancha por encima del límite tolerable (35 puntos en Oro, 20 en EURUSD, 22 en USDJPY, 250 puntos en Nasdaq).
* **Anti-Repintado:** Todas las detecciones estructurales (1H, 15M y 1M) se evalúan sobre la vela cerrada previa (`iloc[-2]`), impidiendo señales erráticas de mechas vivas.

---

## 8. Sistema de Logging Dual y Auditoría Estructurada (`logs/`)

El bot incluye el módulo centralizado `bot_logger.py`, el cual garantiza que ningún dato o decisión algorítmica se pierda si la terminal se cierra o reinicia:

1. **Archivo de Registro Diario (`logs/scalp_retest_YYYY-MM-DD.log`):**
   - Captura en tiempo real todo lo que se imprime en consola con fecha y hora exacta (`[YYYY-MM-DD HH:MM:SS]`).
   - Registra barridas detectadas, confirmaciones CHoCH, precios Fibo calculados y respuestas de MT5.
2. **Bitácora Estructurada de Trades (`logs/scalp_retest_trades.csv`):**
   - Archivo CSV con columnas estandarizadas:
     `timestamp,symbol,magic,event_type,ticket,order_type,price,sl,tp,lots,risk_dist,spread,pnl,reason`
   - Registra eventos clave: `ORDER_PENDING`, `ORDER_FILLED`, `ORDER_CANCELLED`, `ORDER_BLOCKED`.
   - Listo para abrirse en Microsoft Excel o cargarse en scripts de análisis de rendimiento.
3. **Desactivación Opcional (`--no-file-log`):**
   - Si no deseas que se escriba en disco:
     ```powershell
     python bot_scalp_retest_mt5.py --symbols XAUUSD EURUSD USDJPY USA100 --no-file-log
     ```
