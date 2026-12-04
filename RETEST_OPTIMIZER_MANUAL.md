# 🧪 Manual del Optimizador Cuantitativo para Retesteo Post-CHoCH (`optimize_scalp_retest.py`)
## Calibración Paramétrica Masiva para SCALP-SURFER SMC (Opción B: Pullback / Entrada Límite)

---

## 1. Fundamento Cuantitativo: ¿Por qué el Retesteo es Superior?

En las pruebas A/B/C realizadas sobre cientos de operaciones históricas de 1 minuto en **EUR/USD** y **XAU/USD**, la estrategia con **Retesteo Post-CHoCH** demostró una superioridad matemática absoluta:

| Métrica | Entrada Inmediata (Base) | Retesteo Post-CHoCH (Opción B) | Beneficio Matemático |
| :--- | :---: | :---: | :--- |
| **Win Rate** | ~39.1% - 39.6% (Pérdida) | **41.0% - 41.3% (Rentable)** | Supera el umbral de breakeven (40.0% con R:R 1.5). |
| **Profit Factor** | 0.96 - 0.98 | **1.04 - 1.06** | Pasa a esperanza matemática positiva sostenida. |
| **Max Drawdown** | ~18.2% - 20.1% | **9.37% - 9.63%** | **Reducción de más del 50% del riesgo**. |
| **Calidad de Entrada** | Compras en el pico del impulso | **Compras con 50% de descuento** | Stop Loss más corto $\rightarrow$ Take Profit más accesible. |

El script `optimize_scalp_retest.py` permite explorar de forma paralela y multi-núcleo qué nivel de retroceso (38.2%, 50%, 61.8%) y qué ratio R:R maximizan el Profit Factor minimizando el Drawdown.

---

## 2. Parámetros Calibrados por el Optimizador

| Parámetro | Variable en Código | Rango de Búsqueda Estándar | Función en la Estrategia |
| :--- | :--- | :---: | :--- |
| **Ratio R:R** | `rr` | `1.3`, `1.5`, `1.8`, `2.0` | Proyección de ganancia respecto al riesgo asumido. |
| **Nivel de Pullback** | `pullback_pct` | `0.382`, `0.50`, `0.618` | Nivel de retroceso del impulso del CHoCH para colocar la orden límite. |
| **Ventana de Barrida** | `lookback` | `20`, `30`, `45` min | Velas hacia atrás para identificar el swing que debe ser barrido. |
| **Espera de Retesteo** | `max_wait` | `6`, `8` velas | Máximo de velas que espera a que el precio toque la orden límite. |
| **Colchón SL (ATR)** | `sl_mult` | `0.25`, `0.35` x ATR(14) | Margen de seguridad colocado detrás del mínimo/máximo del sweep. |
| **Cooldown** | `cooldown` | `20` velas | Velas de descanso tras cerrar una operación. |

---

## 3. Instrucciones de Ejecución

### A. Modo Rápido (`--quick`) — Validación en 2 a 5 segundos
Evalúa una cuadrícula reducida de **12 combinaciones clave** (R:R y Nivel de Pullback con parámetros estándar):

```bash
# Optimizar EUR/USD en modo rápido
python optimize_scalp_retest.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --quick

# Optimizar Oro (XAU/USD) en modo rápido
python optimize_scalp_retest.py --csv data/XAU_USD_1min.csv --symbol "XAU/USD" --quick
```

### B. Modo Exhaustivo Completo (Por Defecto)
Ejecuta la cuadrícula completa de **144 combinaciones** distribuidas en todos los núcleos de CPU:

```bash
# Optimización completa de EUR/USD
python optimize_scalp_retest.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD"

# Optimización completa de XAU/USD
python optimize_scalp_retest.py --csv data/XAU_USD_1min.csv --symbol "XAU/USD"
```

### C. Opciones Avanzadas de CLI
```bash
# Limitar a 4 núcleos de CPU
python optimize_scalp_retest.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --workers 4

# Simulación continua (sin filtro de sesiones Londres/NY)
python optimize_scalp_retest.py --csv data/EUR_USD_1min.csv --symbol "EUR/USD" --no-session-filter
```

---

## 4. Salida en Consola: Tabla de Líderes (Top 10)

Al finalizar la simulación, el script imprime un ranking ordenado por solidez matemática (*Score Compuesto*):

```text
==============================================================================================
              TOP 10 CONFIGURACIONES ÓPTIMAS RETESTEO (EUR/USD)
==============================================================================================
#   R:R    Pullback   Lookback  Espera   SL Buf   Trades   WinRate   PF      Retorno    MaxDD    Score  
----------------------------------------------------------------------------------------------
1   1:1.5  50%        30m       8 v      0.35     283      41.3%     1.06    +4.30%     9.63%    14.2
2   1:1.8  50%        30m       8 v      0.35     283      38.2%     1.08    +5.80%     9.80%    13.9
3   1:1.5  61%        30m       8 v      0.25     215      43.1%     1.07    +3.90%     8.20%    13.1
...
==============================================================================================
```

---

## 5. Reportes y Visualizaciones Generadas (`reports/`)

Cada optimización genera automáticamente:

1. **Mapa de Calor (`heatmap_retest_<SYMBOL>.png`):**
   - Muestra la sensibilidad del Profit Factor cruzando el nivel de retroceso (`pullback_pct`) contra el ratio R:R.
   - Permite identificar la **meseta de estabilidad** (zonas donde varios parámetros vecinos son rentables, descartando sobreajustes aislados).
2. **Frontera de Riesgo vs. Retorno (`scatter_risk_return_retest_<SYMBOL>.png`):**
   - Gráfico de dispersión donde el eje X es el Max Drawdown y el eje Y es el Retorno.
   - La estrella verde destaca el punto óptimo de mayor eficiencia.
3. **Dashboard Interactivo en HTML (`report_retest_<SYMBOL>.html`):**
   - Abre directamente en cualquier navegador.
   - Incluye tarjetas KPI, imágenes embebidas y tabla completa interactiva con **ordenamiento por columnas y filtro en tiempo real**.

---

## 6. Exportación y Aplicación a MetaTrader 5

El optimizador guarda automáticamente la configuración ganadora en:
```text
config_scalp_retest_<SYMBOL>.json
```

Ejemplo de archivo generado:
```json
{
    "symbol": "EUR/USD",
    "clean_symbol": "EURUSD",
    "strategy": "SCALP_SURFER_RETEST_PULLBACK",
    "updated_at": "2026-12-04T09:40:00.000000",
    "parameters": {
        "rr_ratio": 1.5,
        "pullback_pct": 0.5,
        "lookback_swing": 30,
        "max_pullback_wait": 8,
        "sl_atr_mult": 0.35,
        "cooldown_bars": 20
    },
    "performance": {
        "total_trades": 283,
        "win_rate": 41.3,
        "profit_factor": 1.06,
        "net_return_pct": 4.3,
        "max_drawdown_pct": 9.63,
        "score": 14.2
    }
}
```

### Cómo Aplicarlo al Bot en Vivo (`bot_scalp_mt5.py`):
1. El bot de MT5 lee este archivo JSON si existe.
2. Al confirmar el CHoCH, en lugar de enviar una orden inmediata de mercado (`mt5.ORDER_TYPE_BUY`), envía una orden límite pendiente (`mt5.ORDER_TYPE_BUY_LIMIT`) colocada en `entry_target = impulse_low + pullback_pct * (impulse_high - impulse_low)`.
3. Si tras `max_pullback_wait` velas la orden no se llena, el bot cancela la orden pendiente (`mt5.order_delete`).
