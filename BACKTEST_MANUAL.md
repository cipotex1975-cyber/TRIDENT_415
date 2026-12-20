# Manual del Simulador (Backtest MTF)

Este manual explica cómo descargar datos históricos y simular la estrategia (`4H -> 15M -> 5M` con **Buy/Sell Limit al 40%**) sin afectar el bot en vivo de Render.

---

## Paso 1: Descargar Datos Históricos (`download_data.py`)

El script `download_data.py` descarga velas de `4h`, `15min` y `5min` desde TwelveData y las guarda en la carpeta `data/` en formato CSV.

> **Nota:** Solo necesitas descargar los datos **una vez**. Después podrás correr el backtest todas las veces que quieras sin gastar créditos de la API.

### Ejemplos de uso

1. **Descargar 1 año para los pares por defecto (`XAU/USD`, `USD/CAD`, `USD/JPY`):**
   ```powershell
   python download_data.py
   ```
   *(Consume ~63 créditos de TwelveData en total).*

2. **Descargar 2 años de historia:**
   ```powershell
   python download_data.py --years 2
   ```

3. **Descargar pares personalizados (ej. agregando `EUR/USD` y `GBP/USD`):**
   ```powershell
   python download_data.py --years 1 --symbols XAU/USD USD/CAD EUR/USD GBP/USD
   ```

### Opción B: Descargar varios años gratis con Dukascopy (`download_dukascopy.py`)
Si quieres descargar **1, 2, 3 o más años** en temporalidad de 1 minuto (M1) de forma 100% gratuita, sin límites y sin requerir ninguna API key ni librerías externas (utiliza librerías estándar de Python):

1. **Descargar uno o varios activos para 3 años:**
   ```powershell
   # Un solo símbolo (ejemplo: Dow Jones / US30)
   python download_dukascopy.py --symbol USA30 --years 3

   # Varios símbolos en un solo comando
   python download_dukascopy.py --symbols USA30 USA100 GOLD EURUSD USDCAD --years 3
   ```

2. **Descargar con rango de fechas específico:**
   ```powershell
   python download_dukascopy.py --symbol USA100 --start 2023-01-01 --end 2026-12-18
   ```

3. **Tabla de símbolos soportados:**
   * **Índices USA:** `USA30` (Dow Jones / US30), `USA100` o `USNDAQ100` (Nasdaq 100), `USA500` (S&P 500)
   * **Índices Europa:** `DEU40` o `DAX40` (DAX 40)
   * **Metales:** `GOLD` o `XAUUSD` (Oro)
   * **Forex:** `EURUSD`, `GBPUSD`, `USDJPY`, `AUDUSD`, `USDCAD`, `GBPJPY`, `EURJPY`
   * **Cripto:** `BTCUSD`, `ETHUSD`

*Los archivos se guardan automáticamente en `data/<SIMBOLO>_1min_3y.csv` con columnas `datetime, open, high, low, close, tick_volume` listos para cualquier simulador u optimizador.*

---

## Paso 2: Ejecutar el Backtest (`backtest.py`)

Una vez descargados los CSV en `data/`, ejecuta `backtest.py` (no consume créditos de TwelveData).

### Ejemplos de uso

1. **Simulación estándar (`$1,000` iniciales, `1%` de riesgo por operación):**
   ```powershell
   python backtest.py
   ```

2. **Simular con otro capital inicial y otro porcentaje de riesgo (ej. `$5,000` y `0.5%`):**
   ```powershell
   python backtest.py --capital 5000 --risk 0.005
   ```

3. **Simular solo pares específicos:**
   ```powershell
   python backtest.py --symbols XAU/USD EUR/USD
   ```

4. **Simular las 24 horas continuas (sin restricción de horario 6:00-16:00):**
   ```powershell
   python backtest.py --symbols XAU/USD USD/CHF USD/JPY AUD/USD USD/CAD --no-session-filter
   ```

---

## Paso 3: Revisar los Resultados (`results/`)

Al finalizar, el simulador crea la carpeta `results/` con 3 archivos:

| Archivo | Qué contiene |
| :--- | :--- |
| **`results/reporte_backtest.txt`** | Resumen por cada par (fechas testeadas, cantidad de velas, rechazos `15M`, órdenes límite creadas/activadas, Win Rate, retorno en `R`) y resumen global (Profit Factor, Capital Final, Max Drawdown). |
| **`results/trades.csv`** | Lista detallada de cada operación simulada (par, dirección `LONG`/`SHORT`, fecha de entrada/salida, precios `entry`, `sl`, `tp` y resultado en `R`). |
| **`results/equity_curve.png`** | Gráfico de la curva de evolución de tu capital desde `$1,000` a lo largo de todo el periodo simulado. |

---

## Paso 4: Probar la Variante de Estructura (`backtest_smc.py`)

Si quieres comparar la estrategia actual contra la variante con **estructura formal (`HH/HL` y `LH/LL` en 4H + `CHoCH` en 5M)** usando los mismos CSV de `data/`:

```powershell
python backtest_smc.py --symbols XAU/USD USD/CAD USD/JPY EUR/USD GBP/USD GBP/JPY
```

Sus resultados se guardan aparte en **`results_smc/`** (`reporte_smc.txt`, `trades_smc.csv` y `equity_curve_smc.png`) sin sobrescribir `results/`.
