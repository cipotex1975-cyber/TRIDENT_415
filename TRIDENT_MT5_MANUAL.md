# 🔱 Manual de Operación: Bot TRIDENT 415 en MetaTrader 5 (MT5)

Este bot automatiza la estrategia institucional **TRIDENT 415** (4H $\to$ 15M $\to$ 5M) conectándose directamente a tu terminal de **MetaTrader 5** en Python para gestionar órdenes pendientes Limit y ejecuciones a mercado en milisegundos.

---

## 1. Convivencia con SCALP-SURFER SMC

Ambos bots pueden ejecutarse simultáneamente en la misma cuenta de MT5 gracias al aislamiento por número mágico:

| Bot | Script | Temporalidades | Tipo de Orden | Magic Number |
| :--- | :--- | :---: | :---: | :---: |
| **SCALP-SURFER SMC (Retesteo)** | `bot_scalp_retest_mt5.py` | 1H $\to$ 15M $\to$ 1M | Límite Fibo (38% / 50%) Post-CHoCH | **`415003`** |
| **SCALP-SURFER SMC (Original)** | `bot_scalp_mt5.py` | 1H $\to$ 15M $\to$ 1M | A Mercado Post-CHoCH | **`415001`** |
| **TRIDENT 415** | `bot_trident_mt5.py` | 4H $\to$ 15M $\to$ 5M | Limit al 40% de Retroceso | **`415002`** |

---

## 2. Horarios Operativos Duales (GMT-6 El Salvador)

TRIDENT 415 cubre los dos bloques de mayor liquidez global:
* **Sesión Londres (Apertura y Flujo Europeo):** 01:00 AM a 05:00 AM.
* **Pausa Inter-sesión (Protección de Spreads):** 05:00 AM a 06:30 AM (Espera pasiva).
* **Sesión Nueva York (Apertura y Overlap):** 06:30 AM a 03:00 PM.
* **Fin de Semana:** Inactivo automáticamente de viernes 3:00 PM a domingo noche.

---

## 3. Cómo Ejecutar el Bot

Abre tu terminal de **MetaTrader 5** (FxPro u otro broker) en segundo plano y en tu terminal de PowerShell ejecuta:

### A. Ejecución Normal (Respeta Sesiones Londres + NY):
```powershell
python bot_trident_mt5.py --symbols XAUUSD USDCHF USDJPY AUDUSD USDCAD
```

*(Si tus símbolos en FxPro u otro broker tienen nombres como `GOLD`, `EURUSD`, `USDCHF.pro`, pon los nombres exactos de tu Market Watch).*
Por ejemplo:
```powershell
python bot_trident_mt5.py --symbols GOLD USDCHF USDJPY AUDUSD USDCAD
```

### B. Modo Continuo 24 Horas (`--force`):
Si deseas que el bot analice y abra operaciones a cualquier hora sin importar la sesión:
```powershell
python bot_trident_mt5.py --symbols GOLD USDCHF USDJPY AUDUSD USDCAD --force
```

---

## 4. Gestión Automatizada de Órdenes Pendientes Limit

1. **Entrada al 40% de Retroceso:**
   - Al confirmarse el quiebre de estructura en 5M, el bot calcula el precio límite al 40% de retroceso de la vela.
   - Si el precio actual está fuera de la zona, coloca una orden pendiente `BUY_LIMIT` o `SELL_LIMIT`.
   - Si el precio ya alcanzó o superó el nivel, ingresa de inmediato a mercado.
2. **Cancelación Automática por Timeout (30 Minutos):**
   - Si el mercado se aleja y la orden pendiente Limit no es activada en 6 velas de 5 minutos (30 minutos), el bot cancela la orden pendiente para no quedar expuesto a trampas tardías.
   - Te envía una notificación a Telegram informando de la cancelación.
3. **Gestión de Riesgo Integrada:**
   - Stop Loss calculado con el buffer ATR 0.8 sobre el rechazo de la mecha de 15M.
   - Take Profit fijado en ratio **1:2.0**.
4. **Protección Macro contra Noticias, Correlación y Spreads:**
   - **Filtro de Noticias de Alto Impacto:** Se pausa automáticamente ante NFP, CPI, FOMC y declaraciones de bancos centrales.
   - **Pre-News Break-Even en Posiciones Abiertas:** Si una posición ya está abierta y en ganancia cuando se aproxima una noticia de alto impacto, el bot mueve automáticamente el Stop Loss a Break-Even (+ spread) para blindar el capital contra latigazos de volatilidad. (Desactivable con `--no-pre-news-be`).
   - **Filtro de Correlación Máxima por Divisa (`--max-currency-exposure 1`):** Impide la sobreexposición direccional en una misma divisa. Por ejemplo, si ya hay una posición compradora de USD abierta (como BUY USDCAD), el bot rechaza automáticamente cualquier otra señal que apueste a favor del USD (como SELL NZDUSD o BUY USDJPY), evitando acumular -3R de pérdida por un solo movimiento del DXY.
   - **Modo Seguridad Estricto (Solo Pares Optimizados):** El bot solo ejecuta órdenes reales en MT5 para activos que cuenten con su archivo `config_trident_<SYMBOL>.json` validado. Si el escáner semanal propone un par no optimizado (ej. que solo estaba cerca de zona 4H), el bot lo mantiene en monitoreo y, si detecta una señal, **bloquea la orden en MT5** y te envía una alerta detallada a Telegram con el gráfico y el comando exacto para optimizarlo (`python optimize_trident.py --symbols <PAR>`), protegiendo tu cuenta de operar con parámetros genéricos. (Desactivable con `--allow-unoptimized`).
   - **Filtro de Spread:** Bloquea entradas si el spread en MT5 se amplía de forma anómala durante publicaciones económicas.
   - Se puede desactivar el filtro de noticias con la bandera `--no-news-filter` si se desea operar sin restricciones.
   - Lotaje calculado automáticamente según tu balance real para arriesgar el 1% (`RISK_PCT`).

---

## 5. Sistema de Logging Dual y Auditoría (`logs/`)

TRIDENT 415 integra el módulo `bot_logger.py` para asegurar persistencia y auditoría de operaciones:

1. **Registro Diario en Texto (`logs/trident_YYYY-MM-DD.log`):**  
   Guarda segundo a segundo todas las impresiones de consola, zonas 4H detectadas, rechazos de mecha 15M y eventos de MT5.
2. **Bitácora de Trades en CSV (`logs/trident_trades.csv`):**  
   Registra orden por orden:
   `timestamp,symbol,magic,event_type,ticket,order_type,price,sl,tp,lots,risk_dist,spread,pnl,reason`
   Eventos auditados: `ORDER_PENDING`, `ORDER_FILLED`, `ORDER_CANCELLED`, `ORDER_BLOCKED`.
3. **Desactivar Guardado en Disco:**  
   Usa la bandera `--no-file-log`:
   ```powershell
   python bot_trident_mt5.py --symbols XAUUSD USDCHF USDJPY --no-file-log
   ```

---

## 6. Escáner Semanal Multi-Activo (`scan_trident_weekly.py`)

Para maximizar las oportunidades sin sobrecargar la cuenta, el sistema incluye un **Escáner Cuantitativo Semanal** que audita más de 25 activos y clasifica los que presentan configuraciones de mayor probabilidad de rebote institucional.

### Universos Analizados:
1. **Forex Majors & Cruces:** `EURUSD`, `GBPUSD`, `USDJPY`, `AUDUSD`, `NZDUSD`, `USDCAD`, `USDCHF`, `EURJPY`, `GBPJPY`.
2. **Metales & Energía:** `GOLD` (XAUUSD), `SILVER` (XAGUSD), `USOIL` (WTI).
3. **Índices Globales:** `USNDAQ100`, `USA500`, `DEU40`.
4. **Acciones Líderes (MegaCaps US):** `NVDA`, `AAPL`, `MSFT`, `AMZN`, `GOOGL`, `META`, `TSLA`.

### Sistema de Puntuación (Score 0 a 100):
* **Proximidad a Zonas 4H (55 pts):** Mide la distancia en múltiplos de ATR (14 periodos 4H) hacia la zona activa de soporte/resistencia:
  * `0.0 ATR` (Dentro de zona): 55 pts (`🔥 EN ZONA`).
  * `< 0.5 ATR` (Zona caliente): 45–54 pts (`🟡 ZONA CALIENTE`).
  * `0.5 a 1.2 ATR` (Aproximación semanal): 30–44 pts (`🟢 APROXIMACIÓN`).
  * `> 1.5 ATR` (Lejos): 0–15 pts (`⚪ LEJOS`).
* **Tendencia 4H & EMA 50 (25 pts):** Evalúa la alineación del precio con la EMA50 y su pendiente. Penaliza sobre-extensiones mayores a 3 ATR.
* **Eficiencia de Spread (20 pts):** Bonifica activos donde el spread representa menos del 3% del ATR 4H y penaliza spreads excesivos.

### Reportes con Gráficos 4H en Telegram:
Para los activos del Top 3 a 5 con estado `🔥 EN ZONA` o `🟡 ZONA CALIENTE`, el escáner genera automáticamente una captura gráfica técnica de alta resolución en tema oscuro mostrando:
* Velas 4H de los últimos 2 meses.
* Línea azul de la EMA50 institucional.
* Franjas de Soporte (verde) y Resistencia (rojo).
* Precio actual y etiqueta con la zona objetivo TRIDENT.
* Distancia en ATR y pips.

### Formas de Ejecución del Escáner:
1. **Modo Continuo para VPS (`--daemon`):**
   ```cmd
   run_scanner.bat
   ```
   *(O directamente: `python scan_trident_weekly.py --daemon`)*.  
   Queda en reposo en el VPS sin consumir CPU y se activa de forma autónoma todos los **domingos entre 12:00 PM y 06:00 PM GMT-6** (antes de la apertura de los mercados asiáticos) o cuando hayan transcurrido más de 6 días desde el último escaneo.
2. **Escaneo Inmediato Manual (`--now`):**
   ```cmd
   run_scanner.bat --now
   ```
3. **Filtrar por Categoría Específica:**
   ```cmd
   python scan_trident_weekly.py --categories STOCKS INDICES --now
   ```

---

## 7. Auto-Carga de Watchlist en `bot_trident_mt5.py`

El bot TRIDENT puede leer de forma transparente los activos seleccionados por el escáner sin necesidad de escribirlos a mano:

```cmd
run_trident.bat
```
*(O por línea de comando: `python bot_trident_mt5.py --from-watchlist`)*.

* Lee `watchlist_trident.json`.
* Si la watchlist existe y está actualizada, monitorea los activos recomendados y muestra su Score y Estado en la consola.
* Si el archivo no existe aún, conmuta automáticamente a la lista base por defecto (`AUDUSD`, `EURUSD`, `DEU40`, `GOLD`, `USNDAQ100`).

---

## 8. Horarios de Negociación Específicos por Activo

Para evitar operar en horarios ilíquidos o con spreads ampliados:

* **Forex, Metales e Índices:**
  * Sesión Londres: 01:00 AM a 05:00 AM GMT-6.
  * Sesión Nueva York: 06:30 AM a 03:00 PM GMT-6.
* **Acciones de Wall Street (`#AAPL`, `#NVDA`, `#MSFT`, etc.):**
  * Horario oficial de mercado: **08:30 AM a 03:00 PM GMT-6**.  
  *(El bot ignora la sesión europea para acciones, garantizando spreads ajustados y volumen real de Nueva York).*

---

## 10. Calibración y Optimización de Pares (`optimize_trident.py`)

Para evitar operar con parámetros genéricos `[Estándar]`, cada par debe calibrarse mediante búsqueda exhaustiva (Grid Search) sobre datos históricos de alta fidelidad:

### Paso 1: Descargar Datos Históricos de Dukascopy (M1)
Si el activo no está en la carpeta `data/`:
```powershell
python download_dukascopy.py --symbol USDCAD --years 3
python download_dukascopy.py --symbol NZDUSD --years 3
python download_dukascopy.py --symbol USDJPY --years 3
```
*(Crea automáticamente `data/<SYMBOL>_1min_3y.csv` con velas exactas).*

### Paso 2: Ejecutar el Optimizador Multi-Núcleo
```powershell
python optimize_trident.py --symbols USDCAD --months 12 --workers 4
```
* Genera automáticamente las temporalidades 4H, 15M y 5M a partir del histórico M1.
* Evalúa combinaciones de: Lookback 4H (180, 250, 350), Ancho de Zona ATR (0.6, 0.8, 1.0), Wick Ratio 15M (1.3x a 2.2x), Retroceso Límite (38%, 40%, 50%) y R:R (1:1.8 a 1:2.5).
* Imprime la tabla Top 5 con Win Rate, Profit Factor, Net R y Drawdown.
* Guarda automáticamente el perfil ganador en `config_trident_<SYMBOL>.json` para que `bot_trident_mt5.py` lo cargue al iniciar.

### Modo Rápido (Quick Calibration):
```powershell
python optimize_trident.py --symbols USDCAD NZDUSD --months 12 --quick
```

---

## 11. Lista Negra de Pares Inviables (`blacklist_trident.json`)

Cuando un par o activo es evaluado cuantitativamente y resulta inviable (por baja frecuencia de setups, ruido de estructura, correlaciones erráticas o falsas rupturas), se registra en **`blacklist_trident.json`** para descartarlo permanentemente de la operativa.

### Ejemplo de Configuración:
```json
{
  "_comentario": "Lista negra de símbolos descartados para TRIDENT 415.",
  "updated_at": "2026-12-22T11:20:00Z",
  "blacklist": {
    "USDCAD": {
      "status": "PERMANENT_IGNORE",
      "date_added": "2026-12-22",
      "motivo": "Frecuencia operativa nula e inviabilidad estadística en optimización cuantitativa de 12 meses. De 1,620 combinaciones paramétricas exhaustivas evaluadas, únicamente generó 1 solo trade (0.08 trades/mes). El par presenta excesivo ruido estructural intradía, consolidaciones erráticas influenciadas por correlaciones petroleras (WTI) y rupturas sin retroceso limpio a zonas 4H/15M."
    }
  }
}
```

### Comportamiento Automático:
1. **En el Escáner Semanal (`scan_trident_weekly.py`):**
   - Detecta el par en la lista negra y lo omite del análisis de zonas 4H.
   - No lo incluye en `watchlist_trident.json` ni envía alertas de ese activo a Telegram.
2. **En el Bot de Ejecución en Vivo (`bot_trident_mt5.py`):**
   - Al iniciar, filtra los activos activos y elimina cualquier par en lista negra, imprimiendo en consola y bitácora el motivo exacto por el cual fue ignorado.
   - En caso de requerir saltar la lista negra de forma temporal, se puede usar la bandera `--ignore-blacklist`.
