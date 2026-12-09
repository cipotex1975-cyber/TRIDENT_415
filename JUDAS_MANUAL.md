# 🏛️ MANUAL OPERATIVO: BOT JUDAS SWING (FRANKFURT & LONDON OPEN)
### Estrategia Cuantitativa de Barrida de Liquidez Asiática y Expansión Institucional
**Identificador MT5 (Magic Number):** `415003`  
**Temporalidad:** 1 Minuto (M1) con cálculo de contexto en 1 Hora (H1)  
**Activos Clave Validados:** `EURUSD`, `AUDUSD`, `USDCAD` (Forex) y `DEU40` / `DAX40` (Índice Europeo)  

---

## 📖 1. ¿Qué es el Judas Swing?

El **Judas Swing** es un patrón algorítmico institucional documentado en la microestructura del mercado de divisas y futuros europeos:
1. **Acumulación Asiática (18:00 a 01:00 GMT-6):** Durante la noche de Tokio/Sídney, el volumen es menor y el precio queda atrapado en un rango estrecho (*Asian Range*). Los traders minoristas colocan órdenes de *Stop Loss* y órdenes de rotura por encima del máximo asiático (*Asia High*) y por debajo del mínimo asiático (*Asia Low*).
2. **La Trampa de Apertura (01:00 a 03:30 GMT-6):** Al abrir Frankfurt (**01:00 AM**) y Londres (**02:00 AM**), los creadores de mercado inyectan liquidez agresiva en una dirección falsa ("el engaño de Judas") para barrer los stops minoristas e inducir a los traders de rompimiento a entrar en la dirección equivocada.
3. **La Reversión y Expansión Real:** Una vez absorbida la liquidez acumulada en los extremos, el precio rechaza violentamente y se expande en la verdadera dirección del día.

```
       [ Asia High ] ------------------------------+  <- Falsa ruptura alcista (Venta institucional)
                                                  / \
           RANGO ASIÁTICO (Consolidación)        /   \  Reingreso agresivo
       [ Asia Low  ] ---------------------------+     \=========> Expansión hacia Asia Low
```

---

## 📊 2. Resultados Cuantitativos Validados (3 Años M1 — Dukascopy)

Se evaluó la estrategia sobre datos históricos institucionales de 1 minuto (más de 1,000,000 de velas M1 por activo) abarcando de 2024 a 2026:

| Activo | Total Trades | Win Rate | Profit Factor | Retorno Total | Max Drawdown | Target Mode | Tipo de Entrada |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **EURUSD** | **270** | **46.7%** | **1.54** | **+138.26%** | **10.80%** | **Asia Opposite** | Retesteo (5 velas) |
| **AUDUSD** | **365** | **48.8%** | **1.44** | **+139.20%** | **13.01%** | **Asia Opposite** | Retesteo (5 velas) |
| **USDCAD** | **327** | **41.9%** | **1.40** | **+117.03%** | **13.50%** | **Asia Opposite** | Retesteo (5 velas) |
| **DEU40 (DAX 40)** | **333** | **34.2%** | **1.10** | **+24.34%** | **17.27%** | **R:R 1:3.0** | Re-entry Directo |

> [!TIP]
> **Conclusiones Institucionales:**
> 1. En **EURUSD**, el objetivo óptimo es **Asia Opposite** (buscar la barrida del extremo contrario del rango asiático), logrando un **Profit Factor de 1.54** y más de **+138% de retorno** con un Drawdown de solo **10.8%**.
> 2. En **AUDUSD**, replica la misma efectividad con un **Profit Factor de 1.44** y **+139.20% de retorno**.
> 3. En **USDCAD**, la trampa de apertura europea produce un **Profit Factor de 1.40** y **+117.03% de retorno** con objetivo **Asia Opposite**, capitalizando las manipulaciones institucionales antes de la apertura de Nueva York.
> 4. En **DEU40**, las mechas violentas de apertura que antes perjudicaban a los sistemas de tendencia ahora generan **+24.34% de ganancia** con un ratio fijo **1:3.0**, confirmando la robustez de operar *en contra* de la trampa.

---

## ⏰ 3. Mapa de Horarios y Ventanas Operativas

Todos los horarios están sincronizados con la zona horaria **GMT-6 (El Salvador / Central Time)**:

| Fase | Horario GMT-6 | Horario UTC | Horario Servidor Broker (GMT+2 / GMT+3) | Acción del Algoritmo |
| :--- | :---: | :---: | :---: | :--- |
| **1. Acumulación Asiática** | 18:00 - 01:00 | 00:00 - 07:00 | 02:00 - 09:00 | Rastrear velas y calcular $\text{Asia}_{\text{High}}$, $\text{Asia}_{\text{Low}}$ y $\text{Asia}_{\text{Range}}$. |
| **2. Ventana de Manipulación** | **01:00 - 03:30** | 07:00 - 09:30 | 09:00 - 11:30 | Vigilar rupturas falsas y esperar velas de reingreso o retesteo. |
| **3. Cierre Preventivo Pre-NY** | **06:00** | 12:00 | 14:00 | Si una posición sigue activa a las 06:00, se cierra a mercado para no coincidir con la apertura de Wall Street. |

---

## 🛠️ 4. Reglas Cuantitativas del Algoritmo

### A. Condiciones de Entrada
- **Bullish Judas (Señal de Compra):**
  1. Durante la ventana de 01:00 a 03:30 GMT-6, el precio perfora $\text{Asia}_{\text{Low}}$ por al menos $0.5 \times \text{ATR}_{\text{1M}}$.
  2. La penetración no debe superar $1.2 \times \text{ATR}_{\text{1H}}$ (evita entrar contra desplomes macroeconómicos reales).
  3. Una vela cierra de regreso por encima de $\text{Asia}_{\text{Low}}$.
  4. Ejecución:
     - **Re-entry:** Entrada a mercado al cierre de la vela de confirmación.
     - **Retest:** Colocación de orden límite de compra exactamente en el nivel $\text{Asia}_{\text{Low}}$.
- **Bearish Judas (Señal de Venta):**
  1. El precio perfora $\text{Asia}_{\text{High}}$ por al menos $0.5 \times \text{ATR}_{\text{1M}}$ y $\le 1.2 \times \text{ATR}_{\text{1H}}$.
  2. Una vela cierra de regreso por debajo de $\text{Asia}_{\text{High}}$.
  3. Ejecución: A mercado o límite en $\text{Asia}_{\text{High}}$.

### B. Gestión de Salidas y Riesgo
- **Stop Loss:** Situado en el extremo de la mecha de barrida ($\text{Judas High} / \text{Judas Low}$) $\pm 0.3 \times \text{ATR}_{\text{1M}}$.
- **Take Profit:**
  - *Modo Asia Opposite (Recomendado para Forex):* Nivel de liquidez del extremo contrario del rango asiático.
  - *Modo R:R Fijo (Recomendado para Índices como DEU40):* Ratios de 1:2.5 a 1:3.0.
- **Límite de Trades:** Máximo **1 trade por sesión/día**.
- **Filtro de Compresión:** Si el rango asiático supera $2.0 \times \text{ATR}_{\text{1H}}$, se suspende la operativa por volatilidad nocturna anómala.
- **Filtro de Noticias:** Integración nativa con `news_filter.py` (suspende entradas durante eventos macro europeos de alto impacto).

---

## 🚀 5. Despliegue en MetaTrader 5 (`bot_judas_mt5.py`)

### Parámetros de Ejecución
```bash
# Ejecutar en EURUSD, AUDUSD y USDCAD con riesgo del 1%
py bot_judas_mt5.py --symbols EURUSD AUDUSD USDCAD --risk 0.01
```

### Arquitectura de Convivencia Multibot en MT5
Los tres bots de la flota pueden correr en simultáneo en la misma cuenta de MT5 sin colisiones:
- **TRIDENT 415:** `MAGIC_NUMBER = 415001` (Swing/H1 - Forex & Metales)
- **SCALP-SURFER RETEST:** `MAGIC_NUMBER = 415002` (M1/M15 - Oro, Forex & Nasdaq Cash Session 07:30-13:30)
- **JUDAS SWING:** `MAGIC_NUMBER = 415003` (M1 - Frankfurt/Londres 01:00-03:30 GMT-6)

### Bitácoras y Auditoría
El bot escribe automáticamente:
- **Consola y Archivo Diario:** `logs/judas_YYYY-MM-DD.log`
- **Auditoría Estructurada de Trades:** `logs/judas_trades.csv`
