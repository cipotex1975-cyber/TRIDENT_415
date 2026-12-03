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

1. Abre tu terminal de **MetaTrader 5** en tu cuenta Demo (déjala abierta en segundo plano).
2. En tu terminal de PowerShell, ejecuta:

```powershell
# Monitorear Oro (XAUUSD) y EURUSD
python bot_scalp_mt5.py --symbols XAUUSD EURUSD
```

*(Si los nombres de los símbolos en tu broker tienen sufijo como `XAUUSD.pro` o `XAUUSDm`, simplemente ponlos como `--symbols XAUUSD.pro EURUSD.pro`).*

---

## 5. Horarios Operativos y Funcionamiento Automático

* **Horarios activos (GMT-6 El Salvador):**
  - **Sesión Londres:** 01:30 AM a 04:30 AM.
  - **Sesión Nueva York:** 06:30 AM a 11:30 AM.
  *(Fuera de estas sesiones el bot se mantiene en espera para evitar spreads altos).*
  - Si quieres probarlo a cualquier hora sin importar la sesión, agrega `--force`:
    ```powershell
    python bot_scalp_mt5.py --symbols XAUUSD EURUSD --force
    ```

* **Flujo de Ejecución:**
  1. Escanea cada 2 segundos las velas cerradas de 1M, el sesgo de 15M y el filtro macro de 1H.
  2. **Filtro Anti-Colapso 1H:** Prohíbe compras si el precio en 1H cae por debajo de EMA 20 y EMA 50; prohíbe ventas si sube con fuerza por encima de ambas.
  3. **Barrida de Liquidez (Sweep):** Monitorea quiebres falsos en ventana de 30 velas (30 min) en 1M.
  4. **Quiebre de Estructura (CHoCH):** Espera confirmación en las siguientes 8 velas rompiendo el micro-pivote de las últimas 5 velas.
  5. Lee tu balance real de MT5 y calcula los lotes exactos para arriesgar el 1% (o el valor de `RISK_PCT`).
  6. Envía la orden directa a mercado con **Stop Loss** y **Take Profit (1:1.5)**.
  7. Te envía el ticket de la orden por Telegram con los detalles de entrada, SL y TP.
