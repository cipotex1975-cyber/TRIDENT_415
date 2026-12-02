# 🏄 Estrategia SCALP-SURFER (15M -> 1M)
## Scalping Tendencial Multi-Temporal de Alta Precisión

---

## 1. Filosofía y Principio Rector
El error #1 de los traders en scalping (1M / 5M) es **operar contra la tendencia mayor** intentando adivinar techos o pisos. 

El principio fundamental de **SCALP-SURFER** es:
> **"La tendencia mayor es la autopista; la temporalidad menor es el vehículo."**
> Jamás se abre una venta si la tendencia mayor es alcista, y jamás se abre una compra si es bajista. No se persigue el precio extendido: solo se compra en **descuento (pullbacks)** y se vende en **prima (rallies)** dentro del flujo institucional.

---

## 2. Marco Multi-Temporal (MTF)

| Nivel | Temporalidad | Función | Indicadores Clave |
| :--- | :---: | :--- | :--- |
| **Macro / Sesgo** | **15M** | Define la dirección permitida (Semáforo) | **EMA 200** + **EMA 50** |
| **Gatillo / Entrada** | **1M** | Identifica el retroceso y el momento exacto | **EMA 21** + **EMA 50** + **RSI (14)** + **Vela Gatillo** |

---

## 3. Reglas de No Contra-Tendencia (El Semáforo 15M)

Antes de buscar cualquier operación en 1M, se evalúa la tendencia en **15M**:

### Semáforo ALCISTA (Solo Compras Permitidas 🟢)
1. **Precio 15M > EMA 200 (15M)**.
2. **EMA 50 (15M) > EMA 200 (15M)** (Alineación de momentum).
3. **Estructura 15M:** Último quiebre estructural fue un Higher High (HH).

### Semáforo BAJISTA (Solo Ventas Permitidas 🔴)
1. **Precio 15M < EMA 200 (15M)**.
2. **EMA 50 (15M) < EMA 200 (15M)**.
3. **Estructura 15M:** Último quiebre estructural fue un Lower Low (LL).

*(Si el precio está cruzando repetidamente la EMA 200 en 15M o las EMAs están planas, el mercado está en rango: **SEMANA / DÍA EN ESPERA**).*

---

## 4. Reglas Operativas de Entrada (Gatillo 1M)

### 🟢 Configuración de COMPRA (Long Scalp)
1. **Filtro Macro:** Semáforo 15M en **VERDE**.
2. **Retroceso (Pullback 1M):**
   - El precio en 1M realiza un retroceso hacia la **Zona de Valor** (espacio entre la EMA 21 y la EMA 50 de 1M).
   - El **RSI (14)** en 1M retrocede entre **35 y 48** (zona de soporte dinámico en tendencia alcista, sin sobreventa extrema).
3. **Vela Gatillo (Confirmación):**
   - Vela que rechaza la EMA 21 o EMA 50 con **mecha inferior significativamente mayor que el cuerpo** (rechazo alcista), **O**
   - Una vela envolvente alcista verde cuyo cierre supera el máximo de las 2 velas anteriores.
4. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Por debajo del mínimo del retroceso (Swing Low en 1M) + `0.5 * ATR(14)` de buffer.
   - **Take Profit (TP):** Ratio fijo **1:1.5** (o **1:2.0** en activos volátiles como Oro).
   - **Riesgo por trade:** Máximo 0.5% - 1.0% de la cuenta.

---

### 🔴 Configuración de VENTA (Short Scalp)
1. **Filtro Macro:** Semáforo 15M en **ROJO**.
2. **Retroceso (Rally 1M):**
   - El precio en 1M sube hacia la **Zona de Valor** (entre EMA 21 y EMA 50 de 1M).
   - El **RSI (14)** en 1M sube entre **52 y 65** (resistencia dinámica en tendencia bajista).
3. **Vela Gatillo (Confirmación):**
   - Vela con **mecha superior prominente** que rechaza la EMA 21 o EMA 50, **O**
   - Vela envolvente bajista roja que cierra por debajo del mínimo de las 2 velas previas.
4. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Por encima del máximo del rally (Swing High en 1M) + `0.5 * ATR(14)` de buffer.
   - **Take Profit (TP):** Ratio fijo **1:1.5** a **1:2.0**.

---

## 5. Filtro de Sesión y Volatilidad

* **Horarios Operativos Óptimos (GMT-6):**
  - **Sesión Londres:** 01:30 AM a 04:30 AM.
  - **Sesión Nueva York (Solapamiento y Apertura):** 06:30 AM a 11:30 AM.
  - Fuera de estos horarios el spread se ensancha y la liquidez disminuye, lo cual es veneno para el scalping.
* **Filtro de Noticias:** No operar 5 minutos antes ni 5 minutos después de noticias rojas (NFP, CPI, Tasas de Interés de la Fed/BCE).
* **Cooldown:** Mínimo 15 minutos entre trades consecutivos en el mismo par para evitar revanchas psicológicas.

---

## 6. Ventajas Estadísticas de SCALP-SURFER

1. **Inmunidad al Contratendencia:** Al exigir `EMA50 > EMA200` en 15M, el 100% de los trades siguen la fuerza institucional.
2. **Alta Frecuencia:** Al ejecutarse en 1M con retrocesos a la EMA 21/50, ofrece múltiples oportunidades durante la mañana.
3. **Riesgo Asimétrico:** Stop loss corto y ajustado al swing de 1M, permitiendo un ratio beneficio/riesgo favorable con un tiempo de exposición mínimo al mercado (trades de 3 a 20 minutos).
