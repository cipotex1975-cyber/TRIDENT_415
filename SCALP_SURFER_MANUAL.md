# 🏄 Estrategia SCALP-SURFER SMC (15M -> 1M)
## Scalping Institucional: Liquidity Sweep + Quiebre de Estructura (CHoCH)

---

## 1. Filosofía Institucional
En scalping de 1 minuto, las medias móviles suelen ser penetradas por los algoritmos para **cazar stops (Stop Hunts)** antes de iniciar el movimiento tendencial.

En lugar de entrar de inmediato cuando el precio toca una media móvil:
> **"Esperamos a que los algoritmos barran la liquidez de los traders minoristas, y entramos cuando el precio confirma el cambio de estructura a favor de la tendencia mayor."**

---

## 2. Marco Multi-Temporal (MTF)

| Nivel | Temporalidad | Función | Regla Mecánica |
| :--- | :---: | :--- | :--- |
| **Macro / Sesgo** | **15M** | Dirección Obligatoria (Semáforo) | **EMA 200** + **EMA 50** |
| **Micro / Ejecución** | **1M** | Barrida de Liquidez + CHoCH | **Sweep de Swing Low/High (15 velas) + Quiebre de Micro-Estructura** |

---

## 3. Semáforo de Tendencia (15M)
* **🟢 MODO COMPRAS (Bullish):** Precio 15M > EMA 200 y EMA 50 > EMA 200.
* **🔴 MODO VENTAS (Bearish):** Precio 15M < EMA 200 y EMA 50 < EMA 200.

---

## 4. Reglas de Entrada (1M)

### 🟢 Configuración de COMPRA (Long Sweep + CHoCH)
1. **Filtro 15M:** Semáforo en **VERDE** (Tendencia alcista).
2. **Paso 1: La Barrida (Liquidity Sweep):**
   - El precio en 1M retrocede y **rompe por debajo del mínimo de las últimas 15 velas (Swing Low previo)**.
   - Esa vela no logra sostenerse abajo y cierra rápidamente dejando mecha o recuperando el nivel (toma de liquidez institucional).
3. **Paso 2: El Quiebre de Estructura (CHoCH):**
   - Dentro de las siguientes 1 a 6 velas, el precio produce un impulso alcista que **cierra por encima del micro-máximo más reciente**.
4. **Paso 3: Entrada:**
   - A mercado al cierre de la vela que confirma el CHoCH.
5. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Justo por debajo del mínimo de la barrida (Sweep Low) + `0.3 * ATR(14)`.
   - **Take Profit (TP):** Ratio fijo **1:1.5** o **1:2.0**.

---

### 🔴 Configuración de VENTA (Short Sweep + CHoCH)
1. **Filtro 15M:** Semáforo en **ROJO** (Tendencia bajista).
2. **Paso 1: La Barrida (Liquidity Sweep):**
   - El precio en 1M realiza un rally y **rompe por encima del máximo de las últimas 15 velas (Swing High previo)**.
   - La vela deja mecha superior o falla en consolidar arriba.
3. **Paso 2: El Quiebre de Estructura (CHoCH):**
   - En las siguientes 1 a 6 velas, una vela bajista fuerte **cierra por debajo del micro-mínimo más reciente**.
4. **Paso 3: Entrada:**
   - A mercado al cierre de la vela de quiebre.
5. **Gestión de Riesgo:**
   - **Stop Loss (SL):** Justo por encima del máximo de la barrida (Sweep High) + `0.3 * ATR(14)`.
   - **Take Profit (TP):** Ratio fijo **1:1.5** o **1:2.0**.

---

## 5. Filtros de Calidad
* **Horarios Operativos (GMT-6):** Londres (01:30 - 04:30) y Nueva York (06:30 - 11:30).
* **Cooldown:** Mínimo 15 minutos tras cerrar una operación para evitar ciclos repetitivos en la misma zona.
