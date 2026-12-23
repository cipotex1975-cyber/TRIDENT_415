# Estrategia Institucional: RANGE-BOX 115 (1H - 15M - 5M)
## Reversión a la Media en Cajas de Consolidación (Range Boundary Mean-Reversion)

> **Resumen Ejecutivo:** Diseñada específicamente para capitalizar el 70% - 80% del tiempo en que los mercados financieros no tienen tendencia y oscilan entre límites de liquidez definidos. Explota el ciclo pendular institucional de 3 toques (*Test del Límite de Rango*) con Stop Loss milimétrico y Take Profit asimétrico hacia el extremo opuesto.

---

## 1. Tesis Institucional y Fundamento Cuantitativo

La gran mayoría de los sistemas algorítmicos minoristas fallan porque están diseñados para seguir tendencias (*Trend Following*) o buscar quiebres (*Breakout Trading*). En mercados laterales, los intentos de quiebre se convierten en **falsas rupturas (*Fakeouts / Bull Traps / Bear Traps*)** que barren los Stop Loss.

La estrategia **RANGE-BOX 115** invierte la lógica:
1. Asume que todo intento de salir del rango fracasará hasta que se demuestre lo contrario.
2. Identifica la **Caja de Rango (Techo y Suelo estructurales)** en temporalidad macro (1H).
3. Espera el **Toque 3 (primer retesteo del nivel A)** para ejecutar una entrada en reversión con el mejor precio posible (*Discount / Premium*), buscando el viaje completo hacia el extremo opuesto (Nivel B).

---

## 2. Anatomía Geométrica del Ciclo de 3 Toques

```
                     [TOQUE 1: Techo A]                 [TOQUE 3: ENTRADA SELL]
RESISTENCIA (1H) ─────────────▲────────────────────────────────────▲──────────── (SL: Techo + 0.5x ATR)
                              │                                    │  │
                              │           Caja de Rango 1H         │  ▼ TP 1: 50% (Media / POC)
                              │       (Ancho >= 1.8x ATR 1H)       │  │ (Pasa a Break-Even)
                              ▼                                    │  │
SOPORTE (1H)     ───────────────────────────▼──────────────────────┼──▼ TP 2: Toque 2 (Soporte B)
                                    [TOQUE 2: Suelo B]             │
                                                                   ▼
```

### El Ciclo de Formación:
1. **Toque 1 (Nivel A - Swing 1H):** El precio marca un pivote claro (ej. Máximo relativo).
2. **Toque 2 (Nivel B - Swing 1H):** El precio retrocede hacia el extremo contrario y marca el pivote opuesto (Mínimo relativo). **Aquí queda formalmente delimitada la Caja de Rango.**
3. **Toque 3 (Gatillo de Entrada):** El precio regresa a la zona del Toque 1. Al interactuar con la zona de resistencia delimitada por el ATR, se gatilla la venta (*Sell*), proyectando el retorno pendular al Toque 2.

*(La lógica para compras es simétrica: Suelo A $\to$ Techo B $\to$ Retesteo Suelo A $\to$ BUY hacia Techo B).*

---

## 3. Filtros Matemáticos y Reglas de Validación

### A. Filtro de Régimen de Mercado (Anti-Tendencia)
Para evitar quedar atrapados en un movimiento tendencial fuerte:
* **ADX de 1H ($14$ períodos):** $\text{ADX} < 22$ (Mercado en consolidación o baja direccionalidad).
* **Pendiente de la Media:** $\text{EMA}_{50}(1H)$ debe tener una inclinación plana ($|\text{pendiente}| \le 0.1 \times ATR$).

### B. Filtro de Ancho Mínimo de la Caja (Rentabilidad vs. Spread)
* Sea $\text{Ancho} = |\text{Techo}_A - \text{Suelo}_B|$:
  $$\text{Ancho} \ge 1.8 \times ATR_{14}(1H)$$
  *Si el rango es inferior a $1.8 \times ATR$, se descarta por ser ruido de compresión.*

### C. Filtro de Separación Temporal (Madurez Estructural)
* La distancia entre el Toque 1 y el Toque 2 debe ser de al menos **8 a 20 velas de 1H** para garantizar que los pivotes son institucionales y no fluctuaciones menores.
* **Regla de la Fatiga del Nivel:** Solo se opera el **Toque 3 (1er retesteo)**. Los toques 4, 5 o posteriores tienen alta probabilidad de quiebre violento y se ignoran.

---

## 4. Gatillo de Entrada Multi-Temporal (1H -> 15M -> 5M)

Para no entrar con órdenes a ciegas y evitar ser cazados por falsos rompimientos (*Upthrusts / Springs*):

1. **Aproximación a la Zona (1H):**
   * Zona de Resistencia = $[\text{Techo}_A - 0.2 \times ATR, \text{Techo}_A + 0.3 \times ATR]$.
   * Zona de Soporte = $[\text{Suelo}_A - 0.3 \times ATR, \text{Suelo}_A + 0.2 \times ATR]$.

2. **Confirmación en 15M (Freno de Impulso):**
   * El precio entra en la zona y la vela de 15M deja una **mecha de rechazo $\ge 40\%$** del rango, cerrando dentro del cuerpo del rango.

3. **Ejecución Quirúrgica en 5M:**
   * **Micro-CHoCH en 5M:** Quiebre del último mínimo relativo dentro de la zona.
   * **Modo de Entrada:**
     * **Modo A (Límite con descuento):** Retroceso del 50% al FVG/bloque del quiebre en 5M.
     * **Modo B (Mercado):** Al cierre de la vela de 5M que confirma el giro.

---

## 5. Gestión de Salida y Ratios Asimétricos

* **Stop Loss (SL):**
  $$\text{SL}_{\text{Sell}} = \text{Techo}_A + (0.5 \times ATR_{14}(1H))$$
  $$\text{SL}_{\text{Buy}} = \text{Suelo}_A - (0.5 \times ATR_{14}(1H))$$
  *(El colchón de $0.5 \times ATR$ protege contra mechas de manipulación institucional).*

* **Take Profit 1 (TP1 - 50% de la posición):**
  * Ubicación: **Punto Medio del Rango (50% Fibo / POC)**.
  * Acción: Al alcanzarse, se cierra la mitad del lote y el Stop Loss del resto se mueve automáticamente a **Break-Even ($+0.1R$)**.

* **Take Profit 2 (TP2 - 50% restante):**
  * Ubicación: **Extremo opuesto del rango (Toque 2 $\pm 0.2 \times ATR$)**.
  * Ratio R:R final: Típicamente entre **1:2.0 y 1:3.2**.

---

## 6. Activos Óptimos para la Estrategia

1. **`EURGBP`:** Máximo exponente global de reversión a la media.
2. **`AUDNZD`:** Oscilaciones cíclicas oceánicas en 1H.
3. **`USDCAD`:** Frecuentes fases de consolidación de varios días.
4. **`DEU40`:** Rangos asiáticos y europeos previos a la apertura de Londres.

---

## 7. Plan de Implementación por Fases

| Fase | Componente | Descripción | Archivo / Entregable |
| :---: | :--- | :--- | :--- |
| **Fase 1** | Especificación Técnica | Documento de arquitectura matemática y reglas (Completado). | `ESTRATEGIA_RANGE_BOX_1H_15M.md` |
| **Fase 2** | Motor Cuantitativo | Algoritmo de detección de cajas de 1H, validación de toques y backtest. | `backtest_range_box.py` |
| **Fase 3** | Optimizador Multi-Núcleo | Calibración sistemática de ancho ATR, filtros ADX y ratios R:R. | `optimize_range_box.py` |
| **Fase 4** | Bot MT5 en Tiempo Real | Ejecución en MetaTrader 5 con gestión de órdenes parciales (TP1/TP2) y BE. | `bot_range_box_mt5.py` |
| **Fase 5** | Automatización de Flota | Lanzador dedicado por lotes e integración al lanzador maestro. | `run_range_box.bat` y `run_fleet.bat` |
