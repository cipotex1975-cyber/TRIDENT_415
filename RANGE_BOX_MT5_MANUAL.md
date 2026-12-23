# Manual Operativo: Bot MT5 RANGE-BOX 115 (1H - 15M - 5M)
## Sistema Automatizado de Reversión a la Media en Cajas de Consolidación

Este manual describe paso a paso cómo calibrar, configurar y ejecutar el bot institucional **RANGE-BOX 115** en MetaTrader 5 para capitalizar los períodos de rango y consolidación del mercado.

---

## 1. 📋 Resumen Rápido de la Estrategia

* **Mercado Objetivo:** Consolidaciones y rangos que representan el 70%-80% del tiempo de mercado.
* **Ciclo de 3 Toques:**
  1. **Toque 1:** Techo o Suelo A identificado en 1H.
  2. **Toque 2:** Extremo opuesto B delimitando la Caja de Rango.
  3. **Toque 3 (Entrada):** Primer retesteo del Nivel A con rechazo de mecha en 15M y gatillo en 5M.
* **Gestión de Salida:**
  * **TP 1:** 50% del rango (cobro de la mitad de la posición y Stop Loss automático a Break-Even $+0.1R$).
  * **TP 2:** Extremo opuesto (Toque 2).
* **Magic Number Asignado:** `115001`.

---

## 2. 🚀 Comandos de Calibración y Optimización

### A. Descargar Historial 1M (Dukascopy)
```powershell
python download_dukascopy.py --symbol EURGBP --years 2
```

### B. Optimizar Parámetros por Activo
Para encontrar la mejor combinación de ancho de zona, filtro ADX y ratios:
```powershell
python optimize_range_box.py --symbol EURGBP --bars 240000 --workers 4
```
*Esto generará automáticamente el archivo de configuración calibrada `config_range_box_EURGBP.json`.*

---

## 3. ⚙️ Estructura del Archivo de Configuración (`config_range_box_<SYMBOL>.json`)

Cada par posee su propio perfil cuantitativo optimizado:

```json
{
  "symbol": "EURGBP",
  "min_range_atr_1h": 1.8,
  "max_adx_1h": 22.0,
  "zone_tolerance_atr": 0.25,
  "min_separation_bars_1h": 8,
  "wick_ratio_min_15m": 0.40,
  "sl_buffer_atr_1h": 0.50,
  "tp1_ratio": 0.50,
  "tp2_full": true,
  "risk_pct": 0.01,
  "cooldown_minutes": 180,
  "stats": {
    "win_rate": 72.5,
    "profit_factor": 2.85,
    "net_r": 18.2,
    "trades": 28,
    "max_drawdown_pct": 2.0
  }
}
```

### Glosario de Parámetros:
* `min_range_atr_1h`: Mínimo ancho exigido para la caja en múltiplos de $ATR(1H)$ (ej. 1.8x).
* `max_adx_1h`: Umbral máximo de ADX. Si es superior a 22, se bloquea la entrada por exceso de tendencia.
* `zone_tolerance_atr`: Ancho de la zona de entrada alrededor del Toque 1.
* `min_separation_bars_1h`: Mínimo de velas de 1H entre el Toque 1 y Toque 2 para validar la caja.
* `wick_ratio_min_15m`: Porcentaje mínimo de mecha exigido en la vela de rechazo de 15M (ej. 0.40 = 40%).
* `sl_buffer_atr_1h`: Colchón de seguridad por fuera del techo/suelo para evitar barridas de liquidez.

---

## 4. 🖥️ Ejecución en Tiempo Real (MT5)

### Lanzamiento Individual:
Haz doble clic en **`run_range_box.bat`** o desde la consola:
```powershell
python bot_range_box_mt5.py --symbols EURGBP,AUDNZD,USDCAD
```

### Lanzamiento en Flota:
Al iniciar **`run_fleet.bat`**, el orquestador levantará este bot en su propia ventana dedicada.

---

## 5. 🛡️ Gestión de Riesgo y Salidas

```
[Entrada SELL en Toque 3] ────────────────────────── (SL: Techo + 0.5x ATR)
         │
         ▼
[Precio alcanza el 50% del Rango] ──────────────────► CIERRE PARCIAL DEL 50% DEL LOTE
                                                     ► MOVER SL AUTOMÁTICO A BREAK-EVEN (+0.1R)
                                                     ► EL TRADE ES AHORA 100% LIBRE DE RIESGO
         │
         ▼
[Precio alcanza el Suelo B (Toque 2)] ──────────────► CIERRE DEL 50% RESTANTE (TP COMPLETO)
```

---

## 6. 🕒 Sesiones y Activos Recomendados

| Activo | Sesión Recomendada (GMT-6) | Razón Técnica |
| :--- | :--- | :--- |
| **`EURGBP`** | **Londres** (01:00 AM - 05:00 AM) | Mínima correlación con USD, oscilaciones limpias. |
| **`DEU40`** | **Frankfurt / Londres** (01:00 AM - 06:00 AM) | Rangos estructurales limpios previos al mediodía. |
| **`USDCAD`** | **Londres & NY** (01:00 AM - 12:00 PM) | Frecuentes acumulaciones laterales en 1H. |
| **`AUDNZD`** | **Londres** (01:00 AM - 05:00 AM) | Divisas oceánicas de rango muy estable. |

---

## 7. ❓ Solución de Problemas (Troubleshooting)

1. **"El bot no abre trades en varias semanas":**
   * Es normal si el par entra en una tendencia fuerte (el filtro `ADX < 22` lo protegerá bloqueando entradas).
2. **"Se canceló una orden antes de llegar al TP":**
   * Si el precio rompe el extremo opuesto con volumen expansivo o se activa el filtro de noticias de alto impacto, el bot cancela órdenes pendientes para preservar el balance.
3. **"Falso rompimiento tocó el Stop Loss":**
   * Aumenta ligeramente `sl_buffer_atr_1h` a `0.6` o `0.8` en el archivo JSON del par para darle mayor margen contra mechas de manipulación institucional.
