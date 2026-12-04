# 🧪 Manual del Optimizador Cuantitativo Multi-Núcleo (`optimize_scalp.py`)
## Calibración Paramétrica Masiva y Análisis Visual para SCALP-SURFER SMC

---

## 1. ¿Qué es y Para Qué Sirve el Optimizador?

En lugar de ajustar a ciegas parámetros como el **Ratio Riesgo:Beneficio (R:R)** o el **tamaño de la ventana de barrida de liquidez**, el script `optimize_scalp.py` ejecuta una búsqueda en cuadrícula (*Grid Search*) paralela aprovechando todos los núcleos de tu procesador.

### Características Clave:
* **Pre-cálculo Vectorizado (10x más rápido):** Resamplea 15M y 1H, calcula EMAs, pivotes y ATR una sola vez en memoria antes de evaluar el grid.
* **Multiprocesamiento Paralelo:** Distribuye las combinaciones entre los núcleos de tu CPU para simular meses o años de datos en segundos.
* **Prevención de Sobreajuste (*Anti-Overfitting*):** Penaliza combinaciones con pocas operaciones (< 30 trades) y ayuda a identificar **mesetas de estabilidad** (zonas donde parámetros vecinos también son rentables).
* **Generación de Visualizaciones:** Crea mapas de calor (*heatmaps*) y gráficos de dispersión de riesgo-retorno (*scatter plots*) en alta resolución.
* **Exportación Directa a MT5:** Guarda automáticamente un archivo `config_scalp_<SYMBOL>.json` que el bot en vivo `bot_scalp_mt5.py` lee y aplica de inmediato.

---

## 2. Parámetros Calibrados por el Optimizador

| Parámetro | Variable en Código | Rango de Búsqueda Estándar | Función en la Estrategia |
| :--- | :--- | :---: | :--- |
| **Ratio R:R** | `rr` | `1.3`, `1.5`, `1.8`, `2.0` | Proyección de ganancia respecto al riesgo asumido. |
| **Ventana de Barrida** | `lookback` | `20`, `30`, `45` min | Cuántas velas atrás busca el mínimo/máximo de liquidez. |
| **Tiempo Límite CHoCH** | `choch_wait` | `6`, `8`, `12` velas | Máximo de velas que espera la confirmación del quiebre. |
| **Colchón SL (ATR)** | `sl_mult` | `0.25`, `0.35` x ATR(14) | Margen de seguridad colocado detrás del extremo del sweep. |
| **Cooldown** | `cooldown` | `20` velas | Velas de espera tras cerrar una operación. |

---

## 3. Cómo Ejecutar la Optimización

### A. Modo Rápido (`--quick`) — Para validación preliminar en segundos
Prueba un subconjunto compacto de 16 combinaciones clave:
```powershell
# Optimizar EUR/USD en modo rápido
python optimize_scalp.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --quick

# Optimizar Oro (XAU/USD) en modo rápido
python optimize_scalp.py --csv data/XAU_USD_1min.csv --symbol "XAU/USD" --quick
```

### B. Modo Exhaustivo Completo (Por defecto)
Prueba la cuadrícula completa de 54 a 100+ combinaciones con todos los núcleos:
```powershell
python optimize_scalp.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD"
```

### C. Personalización de Núcleos y Filtros
```powershell
# Limitar el uso a 4 núcleos de CPU
python optimize_scalp.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --workers 4

# Simulación continua 24 horas (sin filtro de horarios de Londres/NY)
python optimize_scalp.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --no-session-filter
```

---

## 4. Salida en Consola: La Tabla de Líderes (Top 10)

Al finalizar la simulación, el script imprime un ranking ordenado por solidez matemática:

```text
========================================================================================
                   TOP 10 CONFIGURACIONES ÓPTIMAS (EUR/USD)
========================================================================================
#   R:R    Lookback  CHoCH   SL Buf   Trades   WinRate   PF      Retorno    MaxDD    Score  
----------------------------------------------------------------------------------------
1   1:1.5  30m       8       0.35     642      41.2%     1.06    +11.80%    10.15%   17.3
2   1:1.5  20m       8       0.35     690      40.8%     1.05    +10.50%    11.20%   15.4
3   1:1.8  30m       6       0.25     512      37.1%     1.04     +9.20%    12.40%   13.4
...
========================================================================================
```

---

## 5. Visualizaciones y Reportes Generados (`reports/`)

Los reportes se guardan automáticamente en la carpeta `reports/`:

### 1. Dashboard Interactivo en HTML (`report_scalp_<SYMBOL>.html`)
* **Apertura instantánea:** Haz doble clic sobre el archivo para abrirlo en cualquier navegador (Chrome, Edge, Firefox).
* **Métricas Clave:** Tarjetas superiores con la combinación ganadora, Retorno Neto, Win Rate, Profit Factor y Max Drawdown.
* **Gráficos Integrados:** Visualiza tanto el Mapa de Calor como la Dispersión de Riesgo/Retorno en un solo lugar.
* **Tabla 100% Interactiva:**
  * **Ordenación por columnas:** Haz clic en cualquier encabezado (ej. *Profit Factor*, *Max DD*, *Win Rate*, *Retorno*) para ordenar de mayor a menor o viceversa.
  * **Filtro de búsqueda en vivo:** Escribe en la caja de texto (ej. `1:1.5` o `30m`) para filtrar combinaciones instantáneamente.
  * **Funciona sin internet:** JavaScript puro y autocontenido (no requiere librerías externas ni conexión a la red).

### 2. Mapa de Calor (*Heatmap*: `heatmap_scalp_<SYMBOL>.png`)
* **Eje X:** Ratio R:R (`1:1.3` a `1:2.0`).
* **Eje Y:** Ventana de Barrida (`20m`, `30m`, `45m`).
* **Color / Valor:** Promedio de Profit Factor.
* **Cómo interpretarlo:** Busca una **"meseta" verde** (zona donde varias celdas adyacentes son rentables). Evita elegir una celda aislada rodeada de casillas rojas (indicio de sobreajuste).

### 3. Dispersión Riesgo-Retorno (*Scatter Plot*: `scatter_risk_return_<SYMBOL>.png`)
* **Eje X:** Máximo Drawdown (%).
* **Eje Y:** Retorno Total Acumulado (%).
* **Tamaño del Punto:** Volumen de operaciones.
* **Estrella Verde:** La configuración número 1 recomendada por puntuación compuesta.

---

## 6. Integración Automática con MetaTrader 5 (`bot_scalp_mt5.py`)

Al terminar la optimización, el script exporta automáticamente un archivo JSON:
`config_scalp_<SYMBOL>.json` (por ejemplo `config_scalp_EURUSD.json` o `config_scalp_GOLD.json`).

### Contenido del Archivo:
```json
{
    "symbol": "EUR/USD",
    "clean_symbol": "EURUSD",
    "updated_at": "2026-12-04T08:15:00",
    "parameters": {
        "rr_ratio": 1.5,
        "lookback_swing": 30,
        "max_choch_wait": 8,
        "sl_atr_mult": 0.35,
        "cooldown_bars": 20
    },
    "performance": {
        "total_trades": 642,
        "win_rate": 41.2,
        "profit_factor": 1.06,
        "net_return_pct": 11.8,
        "max_drawdown_pct": 10.15,
        "score": 17.3
    }
}
```

### ¿Cómo lo usa el Bot?
¡No tienes que tocar nada de código! Al arrancar `bot_scalp_mt5.py`:
```powershell
python bot_scalp_mt5.py --symbols EURUSD GOLD USDJPY
```
El bot busca si existe `config_scalp_EURUSD.json`. Si lo encuentra, verás en consola:
```text
[Config] ✓ EURUSD: Cargada configuración optimizada desde config_scalp_EURUSD.json (R:R 1:1.5 | Lookback: 30m | CHoCH: 8 | SL Buf: 0.35)
```
Si un símbolo no tiene archivo JSON (como un par nuevo), el bot opera automáticamente con los parámetros institucionales por defecto.

---

## 7. Flujo Completo Recomendado de Trabajo

```mermaid
flowchart LR
    A["1. Descargar 1M<br>(download_dukascopy.py)"] --> B["2. Optimizar Grid<br>(optimize_scalp.py)"]
    B --> C["3. Validar Heatmap<br>(reports/*.png)"]
    C --> D["4. Exportación JSON<br>(config_scalp_*.json)"]
    D --> E["5. Operar en MT5<br>(bot_scalp_mt5.py)"]
```
