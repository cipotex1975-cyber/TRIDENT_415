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
4. **Protección Macro contra Noticias y Spreads:**
   - **Filtro de Noticias de Alto Impacto:** Se pausa automáticamente ante NFP, CPI, FOMC y declaraciones de bancos centrales.
   - **Filtro de Spread:** Bloquea entradas si el spread en MT5 se amplía de forma anómala durante publicaciones económicas.
   - Se puede desactivar con la bandera `--no-news-filter` si se desea operar sin restricciones.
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
