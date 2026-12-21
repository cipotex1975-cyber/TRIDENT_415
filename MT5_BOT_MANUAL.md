# 🤖 Manual de Operación: Bot VSA-ABSORPTION 151 & SCALP-SURFER en MetaTrader 5 (MT5)

Este repositorio contiene los bots de alta precisión cuantitativa para **MetaTrader 5** conectados vía la API oficial de Python, ejecutando operaciones en milisegundos de forma 100% desatendida.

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

## 4. Cómo Iniciar el Bot Institucional VSA-Absorption 151 (Recomendado)

La estrategia **VSA-Absorption 151** opera la sincronía 1H (S/R) $\to$ 5M (Absorción Wyckoff) $\to$ 1M (Micro-CHoCH), resolviendo los problemas de órdenes perdidas con ejecución híbrida (Market en NASDAQ y Limit al 50% de la mecha en Oro y Forex):

### Ejecución en un Clic:
Haz doble clic en **`run_scalp.bat`** o **`run_vsa_bot.bat`**.

### Ejecución por Consola:
```powershell
# Ejecución estándar (Carga automática de JSONs por activo)
python bot_vsa_absorption_mt5.py --symbols USNDAQ100 GOLD EURUSD

# Modo Simulación (Dry-Run sin colocar órdenes reales)
python bot_vsa_absorption_mt5.py --symbols USNDAQ100 GOLD EURUSD --dry-run
```

---

## 5. Estrategia Histórica SCALP-SURFER (Legacy)
Si deseas ejecutar la estrategia geométrica anterior basada en barrida y CHoCH en 1M con retroceso Fibo:
```powershell
python bot_scalp_retest_mt5.py --symbols USNDAQ100 GOLD AUDUSD
```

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
