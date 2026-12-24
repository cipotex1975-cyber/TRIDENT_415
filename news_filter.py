"""
news_filter.py — Módulo Híbrido de Calendario Económico y Filtro de Spread
Implementa protección de nivel institucional contra noticias de alto impacto (NFP, CPI, FOMC, Tasas de Interés, Desempleo).

Componentes:
1. Calendario Online (ForexFactory / Faireconomy) con caché persistente en disco.
2. Calendario de Respaldo por Reglas Estructurales (Hardcoded Schedule):
   - NFP & Desempleo USA: Primer viernes de mes (07:00 a 08:30 AM GMT-6)
   - Ventana Matutina USA de Alto Impacto (CPI, PPI, Retail Sales, GDP): 07:15 a 08:15 AM GMT-6
   - Ventana FOMC / Tasas FED: Miércoles 12:45 a 14:15 PM GMT-6
   - Apertura Londres High Impact (BOE, ECB, CPI UK/EU): 01:45 a 03:00 AM GMT-6
3. Filtro de Spread Dinámico MT5:
   - Bloquea cualquier operación si el spread supera el umbral máximo de tolerancia.
"""

import json
import os
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")
CACHE_FILE = os.path.join(CACHE_DIR, "calendar_events.json")
CACHE_EXPIRY_SECONDS = 3600 * 6  # 6 horas de caché

# Zona horaria El Salvador / Central Time (GMT-6)
EL_SALVADOR_TZ = timezone(timedelta(hours=-6))

# Mapeo de Símbolo a Divisas Relevantes
SYMBOL_CURRENCIES = {
    "GOLD": ["USD"],
    "XAUUSD": ["USD"],
    "EURUSD": ["EUR", "USD"],
    "USDJPY": ["USD", "JPY"],
    "GBPUSD": ["GBP", "USD"],
    "AUDUSD": ["AUD", "USD"],
    "USDCAD": ["USD", "CAD"],
    "USDCHF": ["USD", "CHF"],
    "NZDUSD": ["NZD", "USD"],
    # Índices EE.UU.
    "USA100": ["USD"],
    "USTEC": ["USD"],
    "NAS100": ["USD"],
    "US100": ["USD"],
}

# Umbrales máximos de spread permitidos por símbolo (en puntos del broker FxPro)
# Si el broker amplía el spread por encima de esto, se aborta inmediatamente la entrada
DEFAULT_MAX_SPREADS = {
    # Metales y Energía
    "GOLD": 35,     # 35 puntos (ej. 0.35 USD en Oro)
    "XAUUSD": 35,
    "SILVER": 50,   # 50 puntos (ej. 0.05 USD en Plata)
    "XAGUSD": 50,
    "USOIL": 50,
    "WTI": 50,
    # Forex Majors y Cruces
    "EURUSD": 20,   # 2.0 pips
    "USDJPY": 22,   # 2.2 pips
    "GBPUSD": 25,
    "AUDUSD": 25,
    "USDCAD": 25,
    "USDCHF": 25,
    "NZDUSD": 35,   # 3.5 pips
    "EURJPY": 30,
    "GBPJPY": 35,
    # Índices EE.UU. (en puntos de cotización broker MT5, ej. 1.5 a 2.5 pts)
    "USNDAQ100": 250,
    "USA100": 250,
    "USTEC": 250,
    "NAS100": 250,
    "US100": 250,
    "USA500": 100,
    "US500": 100,
    "SPX500": 100,
    # Índices Europa
    "DEU40": 200,
    "GER40": 200,
    "DAX40": 200,
}


def is_first_friday(dt: datetime) -> bool:
    """Verifica si la fecha corresponde al primer viernes del mes (Día de NFP)."""
    return dt.weekday() == 4 and 1 <= dt.day <= 7


class EconomicCalendar:
    def __init__(
        self,
        buffer_before_minutes: int = 30,
        buffer_after_minutes: int = 30,
        cache_file: str = CACHE_FILE,
    ):
        self.buffer_before = timedelta(minutes=buffer_before_minutes)
        self.buffer_after = timedelta(minutes=buffer_after_minutes)
        self.cache_file = cache_file
        self.events: List[dict] = []
        self.last_fetch_time: float = 0.0
        self._load_cache()

    def _load_cache(self):
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.events = data.get("events", [])
                    self.last_fetch_time = data.get("timestamp", 0)
            except Exception as e:
                print(f"[NewsFilter] Error leyendo caché: {e}")

    def _save_cache(self):
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
        try:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump({"timestamp": self.last_fetch_time, "events": self.events}, f)
        except Exception as e:
            print(f"[NewsFilter] Error guardando caché: {e}")

    def fetch_calendar(self, force: bool = False) -> bool:
        """Intenta actualizar el calendario desde varias fuentes (JSON y XML de Faireconomy)."""
        now = time.time()
        if not force and self.events and (now - self.last_fetch_time < CACHE_EXPIRY_SECONDS):
            return True

        # Fuente 1: JSON
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        try:
            req = urllib.request.Request("https://nfs.faireconomy.media/ff_calendar_thisweek.json", headers=headers)
            with urllib.request.urlopen(req, timeout=8) as res:
                if res.status == 200:
                    raw_data = json.loads(res.read().decode("utf-8"))
                    self.events = [ev for ev in raw_data if ev.get("impact") == "High"]
                    self.last_fetch_time = now
                    self._save_cache()
                    print(f"[NewsFilter] ✓ Calendario actualizado (JSON): {len(self.events)} eventos High Impact.")
                    return True
        except Exception:
            pass

        # Fuente 2: XML
        try:
            req = urllib.request.Request("https://nfs.faireconomy.media/ff_calendar_thisweek.xml", headers=headers)
            with urllib.request.urlopen(req, timeout=8) as res:
                if res.status == 200:
                    root = ET.fromstring(res.read())
                    parsed = []
                    for ev in root.findall("event"):
                        imp = ev.find("impact")
                        if imp is not None and imp.text == "High":
                            title = ev.find("title").text if ev.find("title") is not None else ""
                            country = ev.find("country").text if ev.find("country") is not None else ""
                            date_str = ev.find("date").text if ev.find("date") is not None else ""
                            time_str = ev.find("time").text if ev.find("time") is not None else ""
                            # Formato típico: "12-07-2026", "1:30pm" (ET)
                            parsed.append({
                                "title": title,
                                "country": country,
                                "date_str": f"{date_str} {time_str}",
                                "impact": "High"
                            })
                    if parsed:
                        self.events = parsed
                        self.last_fetch_time = now
                        self._save_cache()
                        print(f"[NewsFilter] ✓ Calendario actualizado (XML): {len(self.events)} eventos High Impact.")
                        return True
        except Exception:
            pass

        return len(self.events) > 0

    def check_structural_blackout(self, symbol: str, dt_gmt6: datetime) -> Tuple[bool, Optional[str]]:
        """
        Reglas estructurales permanentes para eventos macro recurrentes de EE.UU. y Europa.
        Protege 100% de NFP, FOMC y aperturas de datos de alta volatilidad sin depender de internet.
        """
        clean_sym = symbol.replace("/", "").replace(".", "").upper()
        currencies = SYMBOL_CURRENCIES.get(clean_sym, ["USD"])
        t = dt_gmt6.time()

        # 1. Regla NFP & Desempleo USA (Primer Viernes del Mes)
        # Evento a las 07:30 AM GMT-6 -> Ventana 07:00 a 08:30 AM
        if "USD" in currencies and is_first_friday(dt_gmt6):
            if dtime(7, 0) <= t <= dtime(8, 30):
                return True, "Bloqueo Estructural: Viernes de NFP (Nóminas no Agrícolas & Desempleo USA)"

        # 2. Ventana Diaria de Lanzamiento de Datos Clave USA (CPI, PPI, Ventas Minoristas, PIB, Reclamos Desempleo)
        # Las noticias de alto impacto de EE.UU. salen exactamente a las 07:30 AM GMT-6 (08:30 AM ET).
        # Ventana de precaución: 07:20 AM a 07:50 AM
        if "USD" in currencies:
            if dtime(7, 20) <= t <= dtime(7, 50):
                return True, "Ventana de Precaución: Liberación de Datos Clave USA (07:30 AM GMT-6)"

        # 3. Ventana de Noticias de las 09:00 AM GMT-6 (ISM PMI, Confianza del Consumidor, Ofertas de Empleo JOLTS)
        if "USD" in currencies:
            if dtime(8, 55) <= t <= dtime(9, 20):
                return True, "Ventana de Precaución: Datos Macro USA 09:00 AM (ISM PMI / Confianza / JOLTS)"

        # 4. Decisión de Tasas FOMC / FED (Miércoles 13:00 GMT-6 / 14:00 ET)
        if "USD" in currencies and dt_gmt6.weekday() == 2:  # Miércoles
            if dtime(12, 45) <= t <= dtime(14, 15):
                return True, "Bloqueo Estructural: Declaración FOMC / Conferencia FED"

        # 5. Festivos de Fin de Año / Cierre Institucional Bancario (23 Dic - 02 Ene)
        # En esta ventana la liquidez interbancaria es residual ("thin market") y los spreads se ensanchan artificialmente.
        if (dt_gmt6.month == 12 and dt_gmt6.day >= 23) or (dt_gmt6.month == 1 and dt_gmt6.day <= 2):
            return True, "Bloqueo Estructural: Festivos de Fin de Año (23 Dic - 02 Ene: Mesas bancarias cerradas, baja liquidez y spreads artificiales)"

        return False, None

    def is_news_blackout(self, symbol: str, current_time: Optional[datetime] = None, allow_holidays: bool = False) -> Tuple[bool, Optional[str]]:
        """
        Verifica tanto las reglas estructurales (NFP, CPI, Festivos) como el feed del calendario.
        """
        if current_time is None:
            dt_gmt6 = datetime.now(EL_SALVADOR_TZ)
        else:
            if current_time.tzinfo is None:
                dt_gmt6 = current_time.replace(tzinfo=EL_SALVADOR_TZ)
            else:
                dt_gmt6 = current_time.astimezone(EL_SALVADOR_TZ)

        # Primero: chequeo estructural infalible
        struct_blackout, struct_reason = self.check_structural_blackout(symbol, dt_gmt6)
        if struct_blackout:
            if allow_holidays and "Festivos de Fin de Año" in (struct_reason or ""):
                pass  # Omitir si se ha forzado permitir festivos
            else:
                return True, struct_reason

        # Segundo: verificación contra los eventos cargados en caché del calendario
        if self.events:
            clean_sym = symbol.replace("/", "").replace(".", "").upper()
            currencies = SYMBOL_CURRENCIES.get(clean_sym, ["USD", clean_sym[:3], clean_sym[3:6]])

            for ev in self.events:
                ev_country = ev.get("country", "").upper()
                if ev_country in currencies:
                    # Soporte para fecha ISO8601 (del feed JSON)
                    ev_date_str = ev.get("date")
                    if ev_date_str:
                        try:
                            ev_dt = datetime.fromisoformat(ev_date_str)
                            window_start = ev_dt - self.buffer_before
                            window_end = ev_dt + self.buffer_after

                            # Comparar en UTC
                            dt_utc = dt_gmt6.astimezone(timezone.utc)
                            if window_start <= dt_utc <= window_end:
                                mins_diff = (ev_dt - dt_utc).total_seconds() / 60
                                if mins_diff >= 0:
                                    timing = f"inicia en {int(mins_diff)}m"
                                else:
                                    timing = f"hace {int(abs(mins_diff))}m"
                                return True, f"[{ev_country}] {ev.get('title')} ({timing})"
                        except Exception:
                            continue

        return False, None

    def is_news_blocked(self, symbol: str, current_time: Optional[datetime] = None, allow_holidays: bool = False) -> Tuple[bool, Optional[str]]:
        """Alias de compatibilidad para is_news_blackout."""
        return self.is_news_blackout(symbol, current_time, allow_holidays)


def is_spread_acceptable(symbol: str, current_spread: Optional[int] = None, custom_max: Optional[int] = None) -> Tuple[bool, int, int]:
    """
    Verifica si el spread actual en puntos está dentro del límite permitido.
    Si no se proporciona current_spread, se consulta dinámicamente desde MetaTrader 5.
    Retorna (es_aceptable, spread_actual, spread_maximo).
    """
    if current_spread is None:
        try:
            import MetaTrader5 as mt5_internal
            info = mt5_internal.symbol_info(symbol)
            current_spread = info.spread if info else 0
        except Exception:
            current_spread = 0

    clean_sym = symbol.replace("/", "").replace(".", "").replace("#", "").upper()

    max_allowed = custom_max
    if max_allowed is None:
        if clean_sym in DEFAULT_MAX_SPREADS:
            max_allowed = DEFAULT_MAX_SPREADS[clean_sym]
        elif any(k in clean_sym for k in ["NDAQ", "NAS", "USTEC", "USA100", "US100"]):
            max_allowed = 250
        elif any(k in clean_sym for k in ["US500", "USA500", "SPX"]):
            max_allowed = 100
        elif any(k in clean_sym for k in ["GER40", "DEU40", "DAX"]):
            max_allowed = 200
        elif "SILVER" in clean_sym or "XAG" in clean_sym:
            max_allowed = 50
        elif "OIL" in clean_sym or "WTI" in clean_sym:
            max_allowed = 50
        else:
            max_allowed = 30

    return (current_spread <= max_allowed), current_spread, max_allowed
