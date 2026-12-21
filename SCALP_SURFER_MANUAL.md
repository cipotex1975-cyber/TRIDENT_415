# 🏄 Estrategia SCALP-SURFER SMC (1H -> 15M -> 1M)
## Scalping Institucional: Filtro Macro 1H + Semáforo 15M + Liquidity Sweep & CHoCH en 1M

---

## 1. Filosofía Institucional
En scalping de 1 minuto, las medias móviles suelen ser penetradas por los algoritmos para **cazar stops (Stop Hunts)** antes de iniciar el movimiento tendencial. Adicionalmente, operar en 15M sin mirar la estructura de 1H puede llevar a comprar en "cuchillos cayendo" durante desplomes intradiarios.

Por tanto:
> **"Validamos que la estructura macro 1H no esté colapsando, confirmamos la tendencia intermedia en 15M, esperamos a que los algoritmos barran la liquidez en 1M, y entramos cuando el precio confirma el cambio de estructura (CHoCH) a favor del flujo mayor."**

---

## 2. Marco Multi-Temporal Triple (3TF)

| Nivel | Temporalidad | Función | Regla Mecánica |
| :--- | :---: | :--- | :--- |
| **Macro / Seguridad** | **1H** | Filtro Anti-Desplome / Anti-Rally | **EMA 20** + **EMA 50** en 1H (Vela Cerrada `iloc[-2]`) |
| **Intermedio / Sesgo**| **15M** | Dirección de Tendencia (Semáforo) | **EMA 200** + **EMA 50** en 15M (Vela Cerrada `iloc[-2]`) |
| **Micro / Gatillo** | **1M** | Barrida de Liquidez + CHoCH | **Sweep de Swing (30 velas) + Quiebre Micro (últimas 5 velas)** |

---

## 3. Reglas de Filtrado Macro e Intermedio

> [!IMPORTANT]
> **Confirmación por Velas Cerradas:**
> Tanto el semáforo intermedio de 15M como la protección macro de 1H se calculan estrictamente sobre la **última vela cerrada confirmada** (`iloc[-2]` en tiempo real y `.shift(1)` en backtesting).
> Esto elimina el riesgo de *repintado* (flickering), impidiendo que una mecha transitoria dentro de una vela en formación engañe al algoritmo y dispare órdenes sin confirmación de cierre.

### A. Semáforo Intermedio (15M)
* **🟢 MODO COMPRAS (Bullish):** $Close_{15M} > EMA200_{15M}$ y $EMA50_{15M} > EMA200_{15M}$.
* **🔴 MODO VENTAS (Bearish):** $Close_{15M} < EMA200_{15M}$ y $EMA50_{15M} < EMA200_{15M}$.

### B. Filtro de Protección Macro (1H)
* **Protección de Compras (Anti-Crash):** Prohibido comprar si $Close_{1H} < EMA20_{1H}$ y $Close_{1H} < EMA50_{1H}$. El precio en 1H no debe estar en caída libre por debajo de ambas medias.
* **Protección de Ventas (Anti-Breakout):** Prohibido vender si $Close_{1H} > EMA20_{1H}$ y $Close_{1H} > EMA50_{1H}$.

---

## 4. Reglas de Entrada al Mercado (1M)

### 🟢 Configuración de COMPRA (Long Sweep + CHoCH)
1. **Filtros Macro & Intermedio:** 15M en Modo Compras y 1H alineado (precio no colapsado).
2. **Paso 1: La Barrida (Liquidity Sweep):**
   - El precio en 1M retrocede y **rompe por debajo del mínimo de las últimas 30 velas (30 min Swing Low)**.
   - Esa vela no logra sostenerse abajo y recupera el nivel rápidamente (toma de liquidez institucional).
3. **Paso 2: El Quiebre de Estructura (CHoCH):**
   - Dentro de las siguientes **1 a 8 velas**, el precio produce un impulso alcista que **cierra por encima del micro-máximo de las últimas 5 velas**.
4. **Paso 3: Entrada:**
   - A mercado al cierre de la vela que confirma el CHoCH.
5. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Mínimo de la barrida (Sweep Low) - `0.3 * ATR(14)`.
   - **Take Profit (TP):** Ratio fijo **1:1.5** (o 1:2.0).

---

### 🔴 Configuración de VENTA (Short Sweep + CHoCH)
1. **Filtros Macro & Intermedio:** 15M en Modo Ventas y 1H alineado (precio no en despegue parabólico).
2. **Paso 1: La Barrida (Liquidity Sweep):**
   - El precio en 1M realiza un rally y **rompe por encima del máximo de las últimas 30 velas (30 min Swing High)**.
3. **Paso 2: El Quiebre de Estructura (CHoCH):**
   - En las siguientes **1 a 8 velas**, una vela bajista fuerte **cierra por debajo del micro-mínimo de las últimas 5 velas**.
4. **Paso 3: Entrada:**
   - A mercado al cierre de la vela de quiebre.
5. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Máximo de la barrida (Sweep High) + `0.3 * ATR(14)`.
   - **Take Profit (TP):** Ratio fijo **1:1.5**.

---

## 5. Filtros de Calidad y Horarios
* **Horarios de Alta Liquidez (GMT-6 El Salvador):**
  - **Londres:** 01:30 AM a 04:30 AM.
  - **Nueva York:** 06:30 AM a 11:30 AM.
* **Cooldown de Sobre-operativa:** Mínimo 15 minutos tras cerrar una operación en el mismo activo.

---

## 6. Resultados Cuantitativos Validados (Pruebas A/B)

### 🥇 XAU/USD (Oro)
| Métrica | Sin Filtro 1H | Con Filtro 1H | Diferencia |
| :--- | :---: | :---: | :---: |
| Operaciones | 639 | 627 | -12 trades tóxicos |
| Win Rate | 40.5% | **41.5%** | **+1.0%** |
| Profit Factor | 1.02 | **1.06** | Mayor consistencia |
| **Resultado Neto (R)** | +8.5 R | **+23.0 R** | **+14.5 R (+170% de mejora)** |
| **Max Drawdown** | 14.21% | **10.30%** | **-3.91% de riesgo** |
| Rendimiento Capital | +3.10% | **+10.86%** | **Casi el triple de ganancia** |

### 💶 EUR/USD (Euro)
| Métrica | Sin Filtro 1H | Con Filtro 1H | Diferencia |
| :--- | :---: | :---: | :---: |
| Operaciones | 666 | 642 | -24 trades filtrados |
| Win Rate | 39.6% (Perdedor) | **41.0% (Rentable)** | **+1.4%** |
| Profit Factor | 0.99 | **1.04** | Expectativa positiva |
| **Resultado Neto (R)** | **-6.0 R** | **+15.5 R** | **Giro a favor de +21.5 R** |
| **Max Drawdown** | 20.20% | **15.89%** | **-4.31% de reducción** |
| Rendimiento Capital | -4.15% | **+6.76%** | **Transformó pérdida en beneficio** |

---

## 7. Cómo Simular la Estrategia (Backtest)

Para evaluar el desempeño histórico sobre datos de 1 minuto antes de operar en real o demo:

### A. Descargar Datos Históricos de 1 Minuto
```bash
# Descarga gratuita desde Dukascopy para 1, 2 o 3 años (sin API keys ni librerías externas)
python download_dukascopy.py --symbols GOLD EURUSD USNDAQ100 USA30 --years 3
```

### B. Simulación Oficial (Con Filtro 1H y Horario de Sesiones)
```bash
# Simulación en Oro (GOLD)
python backtest_scalp.py --csv data/GOLD_1min_3y.csv --symbol "GOLD" --capital 1000 --risk 0.005 --rr 1.5

# Simulación en Euro (EURUSD)
python backtest_scalp.py --csv data/EURUSD_1min_3y.csv --symbol "EURUSD" --capital 1000 --risk 0.005 --rr 1.5
```

### C. Simulación Comparativa A/B (Sin Filtro 1H)
Para verificar la diferencia entre usar y no usar la protección macro 1H:
```bash
python backtest_scalp.py --csv data/XAU_USD_1min.csv --symbol "XAU/USD" --capital 1000 --risk 0.005 --rr 1.5 --no-1h-filter
```

### D. Simulación 24h (Sin Filtro de Sesiones)
Si deseas simular operando todas las horas del día:
```bash
python backtest_scalp.py --csv data/XAU_USD_1min.csv --symbol "XAU/USD" --capital 1000 --risk 0.005 --rr 1.5 --no-session-filter
```

---

## 8. Cómo Activar el Bot en MT5 (En Vivo)

El bot de ejecución automática `bot_scalp_mt5.py` se conecta en milisegundos con MetaTrader 5:

### Modo 1: Operativa Institucional por Horarios (Por defecto, RECOMENDADO)
Opera exclusivamente durante los picos de volumen de Londres y Nueva York (01:30–04:30 y 06:30–11:30 GMT-6). Fuera de estos bloques entra en espera pasiva para proteger la cuenta del spread elevado y consolidaciones sucias:

```powershell
python bot_scalp_mt5.py --symbols GOLD EURUSD
```

### Modo 2: Operativa Continua 24h (`--force`)
Fuerza al bot a escanear el mercado las 24 horas del día de forma ininterrumpida, sin importar si está dentro o fuera de las sesiones de Londres/NY. Ideal para pruebas en tardes, sesión asiática o verificación rápida de setups:

```powershell
python bot_scalp_mt5.py --symbols GOLD EURUSD --force
```

> [!TIP]
> Puedes especificar cualquier lista de símbolos según la nomenclatura de tu broker (por ejemplo `GOLD`, `XAUUSD`, `EURUSD`, `EURUSD.pro`).

---

## 9. Evolución del Sistema: Migración a VSA-Absorption 151

> [!NOTE]
> En entornos de trading real sobre MetaTrader 5, el sistema puramente geométrico de retroceso Fibo (Pullback 38.2% / 50%) mostró el fenómeno de **Sesgo de Selección Adverso**: los movimientos con fuerte aceleración institucional hacia el Take Profit se escapan directamente sin dar retroceso, mientras que solo se ejecutaban órdenes en momentos de desaceleración o consolidación.
> 
> Para solucionar este cuello de botella, la flota institucional evolucionó a la **Estrategia VSA-Absorption 151** ([`ESTRATEGIA_ABSORCION_VSA_1H_5M_1M.md`](file:///c:/Users/ceavalos/Desktop/Proyectos/soportes/ESTRATEGIA_ABSORCION_VSA_1H_5M_1M.md)), la cual:
> 1. Requiere interacción con niveles S/R de 1H (eliminando el 80% del ruido de micro-temporalidad).
> 2. Exige confirmación de absorción institucional con $RVol \ge 1.3 - 1.5$ y mechas en 5M.
> 3. Utiliza ejecución **MARKET** en índices como el NASDAQ (`USNDAQ100`, WR 64.7%, PF 2.38) y **LIMIT** a la mecha local en Oro (`GOLD`, WR 77.8%, PF 4.55).
> 
> El lanzador `run_scalp.bat` ejecuta de forma predeterminada el bot de alta convicción [`bot_vsa_absorption_mt5.py`](file:///c:/Users/ceavalos/Desktop/Proyectos/soportes/bot_vsa_absorption_mt5.py).


