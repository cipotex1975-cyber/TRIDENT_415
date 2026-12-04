# 🤖 Manual de Operación: Bot SCALP-SURFER SMC en MetaTrader 5 (MT5)

Este bot conecta **Python con MetaTrader 5** para ejecutar operaciones de scalping en **milisegundos** de forma 100% desatendida.

---

## 1. Requisitos Previos en Windows

1. **MetaTrader 5 instalado:**
   - Ya tienes el acceso directo de **FxPro - MetaTrader 5** en tu escritorio.
   - Ábrelo e inicia sesión en una **Cuenta Demo**.
2. **Habilitar el Trading Algorítmico en MT5:**
   - En el menú superior de MT5: **Herramientas (Tools)** $\to$ **Opciones (Options)** $\to$ pestaña **Expert Advisors**.
   - Marca la casilla:
     - ✅ **Permitir el trading algorítmico (Allow algorithmic trading)**.
   - En la barra de herramientas superior de MT5, asegúrate de que el botón **"Algo Trading"** esté en color **Verde ▶️** (activo).

---

## 2. Instalación de la librería MetaTrader5 en Python

En tu terminal de PowerShell en Windows, ejecuta:

```powershell
pip install MetaTrader5
```

---

## 3. Configuración del Bot

El script lee automáticamente tu archivo `.env` para las notificaciones a Telegram:
* `TELEGRAM_BOT_TOKEN`
* `TELEGRAM_CHAT_ID`
* `RISK_PCT` (por defecto `0.01` = 1.0% de tu balance real en MT5 por trade).

---

## 4. Cómo Iniciar el Bot

1. Abre tu terminal de **MetaTrader 5** en tu cuenta Demo o Real (déjala abierta en segundo plano).
2. En tu terminal de PowerShell, elige el modo de ejecución:

### Modo Institucional (Recomendado - Respeta Sesiones Londres/NY):
```powershell
# Monitorear Oro y Euro en las sesiones de alta liquidez
python bot_scalp_mt5.py --symbols GOLD EURUSD
```

### Modo Continuo 24 Horas (`--force`):
Si quieres que el bot evalúe velas de 1 minuto y tome trades a cualquier hora del día (por ejemplo en la tarde o sesión asiática), agrega el parámetro `--force`:
```powershell
python bot_scalp_mt5.py --symbols GOLD EURUSD --force
```

*(Nota: Adapta los nombres según tu broker, por ejemplo `GOLD` en FxPro, o `XAUUSD`, `EURUSD.pro`).*

---

## 5. Horarios Operativos y Funcionamiento Automático

* **Horarios activos (GMT-6 El Salvador):**
  - **Sesión Londres:** 01:30 AM a 04:30 AM.
  - **Sesión Nueva York:** 06:30 AM a 11:30 AM.
  - **Comportamiento sin `--force`:** Fuera de estos horarios el bot permanece despierto pero en espera pasiva sin enviar órdenes.
  - **Comportamiento con `--force`:** Desactiva la restricción horaria y ejecuta operaciones siempre que se cumpla la estrategia.

* **Flujo de Ejecución:**
  1. Escanea cada 2 segundos las velas cerradas de 1M, el sesgo de 15M (vela cerrada confirmada `iloc[-2]`) y el filtro macro de 1H (vela cerrada confirmada `iloc[-2]`). Usar velas cerradas evita el repintado (*repainting*) provocado por mechas transitorias en velas vivas.
  2. **Filtro Anti-Colapso 1H:** Prohíbe compras si el precio de cierre en 1H cae por debajo de EMA 20 y EMA 50; prohíbe ventas si sube con fuerza por encima de ambas.
  3. **Barrida de Liquidez (Sweep):** Monitorea quiebres falsos en ventana de 30 velas (30 min) en 1M.
  4. **Quiebre de Estructura (CHoCH):** Espera confirmación en las siguientes 8 velas rompiendo el micro-pivote de las últimas 5 velas.
  5. Lee tu balance real de MT5 y calcula los lotes exactos para arriesgar el 1% (o el valor de `RISK_PCT`).
  6. Envía la orden directa a mercado con **Stop Loss** y **Take Profit (1:1.5)**.
  7. Te envía el ticket de la orden por Telegram con los detalles de entrada, SL y TP.
