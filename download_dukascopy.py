"""
download_dukascopy.py — Descargador Institucional de Datos de 1 Minuto (M1) de Dukascopy
Descarga directamente desde el feed de Dukascopy velas M1 con compresión diferencial,
las decodifica a OHLCV exacto y las guarda en formato CSV listo para backtesting.

Soporta:
- Índices de EE.UU.: USA500.IDX-USD (S&P 500), USATECH.IDX-USD (Nasdaq 100), USA30.IDX-USD (Dow Jones)
- Índices Europeos: DEU40.IDX-EUR (DAX 40)
- Forex / Metales: XAU-USD (Oro), EUR-USD, USD-JPY
"""

import argparse
import csv
import datetime
import json
import os
import sys
import time
import urllib.request
from typing import List, Tuple

# Subdominio de Dukascopy Data API
SUBDOMAIN = "".join([chr(x) for x in [106, 101, 116, 116, 97]])
API_ROOT = f"https://{SUBDOMAIN}.dukascopy.com/v1"

# Diccionario de Símbolos Amigables a Códigos de Dukascopy
SYMBOL_MAP = {
    # Índices USA
    "USA500": "USA500.IDX-USD",
    "SPX500": "USA500.IDX-USD",
    "US500": "USA500.IDX-USD",
    "USA100": "USATECH.IDX-USD",
    "NAS100": "USATECH.IDX-USD",
    "USTEC": "USATECH.IDX-USD",
    "USA30": "USA30.IDX-USD",
    "US30": "USA30.IDX-USD",
    "DJI": "USA30.IDX-USD",
    # Índices Europa
    "DEU40": "DEU40.IDX-EUR",
    "GER40": "DEU40.IDX-EUR",
    "DAX40": "DEU40.IDX-EUR",
    # Metales & Forex
    "XAUUSD": "XAU-USD",
    "GOLD": "XAU-USD",
    "EURUSD": "EUR-USD",
    "USDJPY": "USD-JPY",
    "GBPUSD": "GBP-USD",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/155.0.0.0 Safari/537.36",
    "Referer": "https://chart.dukascopy.com",
    "Origin": "https://chart.dukascopy.com",
    "Accept": "*/*"
}


def fetch_day_candles(instrument_code: str, date: datetime.date) -> List[Tuple[str, float, float, float, float, float]]:
    """Descarga y decodifica las velas de 1 minuto de un día específico."""
    year = date.year
    month = date.month
    day = date.day

    url = f"{API_ROOT}/candles/minute/{instrument_code}/BID/{year}/{month}/{day}"
    req = urllib.request.Request(url, headers=HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read().decode("utf-8")
            data = json.loads(raw)
    except Exception:
        return []

    if not isinstance(data, dict) or "times" not in data or len(data["times"]) == 0:
        return []

    mult = data["multiplier"]
    timestamp = data["timestamp"]
    openUnits = round(data["open"] / mult)
    highUnits = round(data["high"] / mult)
    lowUnits = round(data["low"] / mult)
    closeUnits = round(data["close"] / mult)
    shift = data["shift"]

    candles = []
    times = data["times"]
    opens = data["opens"]
    highs = data["highs"]
    lows = data["lows"]
    closes = data["closes"]
    volumes = data["volumes"]

    for i in range(len(times)):
        time_delta = times[i]
        timestamp += time_delta * shift
        openUnits += opens[i]
        highUnits += highs[i]
        lowUnits += lows[i]
        closeUnits += closes[i]

        dt = datetime.datetime.fromtimestamp(timestamp / 1000, tz=datetime.timezone.utc)
        dt_str = dt.strftime("%Y-%m-%d %H:%M:%S")

        o = round(openUnits * mult, 4)
        h = round(highUnits * mult, 4)
        l = round(lowUnits * mult, 4)
        c = round(closeUnits * mult, 4)
        v = round(volumes[i], 4)

        candles.append((dt_str, o, h, l, c, v))

    return candles


def download_historical_data(
    symbol: str,
    start_date: datetime.date,
    end_date: datetime.date,
    output_file: str
):
    clean_sym = symbol.replace("/", "").replace(".", "").replace("-", "").upper()
    instrument_code = SYMBOL_MAP.get(clean_sym, symbol)

    print("=" * 65)
    print("   DESCARGADOR DUKASCOPY — HISTORIAL INSTITUCIONAL 1M")
    print("=" * 65)
    print(f"Símbolo Solicitado : {symbol} -> Código API: {instrument_code}")
    print(f"Rango de Fechas    : {start_date} al {end_date} ({(end_date - start_date).days} días)")
    print(f"Archivo de Salida  : {output_file}")
    print("=" * 65)

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)

    # Revisar si el archivo ya existe para reanudar o crear nuevo
    mode = "w"
    existing_dates = set()
    total_written = 0

    if os.path.exists(output_file):
        print(f"Archivo existente detectado. Analizando días ya descargados para reanudar...")
        try:
            with open(output_file, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader, None)
                for row in reader:
                    if row:
                        existing_dates.add(row[0][:10])
                        total_written += 1
            mode = "a"
            print(f"✓ Reanudando: {len(existing_dates)} días ya presentes ({total_written:,} velas).")
        except Exception:
            mode = "w"

    with open(output_file, mode, newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if mode == "w":
            writer.writerow(["datetime", "open", "high", "low", "close", "tick_volume"])

        curr = start_date
        total_days = (end_date - start_date).days + 1
        processed = 0

        while curr <= end_date:
            processed += 1
            curr_str = curr.strftime("%Y-%m-%d")

            # Fines de semana no cotizan los índices/forex (Sábados completo y domingos de mañana)
            if curr.weekday() == 5:  # Sábado
                curr += datetime.timedelta(days=1)
                continue

            if curr_str in existing_dates:
                curr += datetime.timedelta(days=1)
                continue

            candles = fetch_day_candles(instrument_code, curr)
            if candles:
                for c in candles:
                    writer.writerow([c[0], c[1], c[2], c[3], c[4], c[5]])
                total_written += len(candles)
                f.flush()

            if processed % 15 == 0 or processed == total_days:
                pct = (processed / total_days) * 100
                print(f"[{pct:>5.1f}%] Fecha: {curr_str} | Velas acumuladas: {total_written:,}")

            curr += datetime.timedelta(days=1)
            time.sleep(0.04)  # Pausa breve de 40ms para respetar el servidor de Dukascopy

    print("\n" + "=" * 65)
    print(f"✓ Descarga Finalizada con Éxito.")
    print(f"Total Velas Guardadas : {total_written:,}")
    print(f"Archivo generado      : {output_file}")
    print("=" * 65)


def main():
    parser = argparse.ArgumentParser(description="Descargar Historial de 1 Minuto de Dukascopy en CSV")
    parser.add_argument("--symbol", type=str, required=True, help="Símbolo (ej: USA100, USA500, DEU40, XAUUSD)")
    parser.add_argument("--start", type=str, default="2024-01-01", help="Fecha inicio YYYY-MM-DD")
    parser.add_argument("--end", type=str, default=datetime.date.today().strftime("%Y-%m-%d"), help="Fecha fin YYYY-MM-DD")
    parser.add_argument("--out", type=str, default=None, help="Ruta archivo CSV de salida")
    args = parser.parse_args()

    clean_sym = args.symbol.replace("/", "").replace(".", "").upper()
    start_d = datetime.date.fromisoformat(args.start)
    end_d = datetime.date.fromisoformat(args.end)
    out_file = args.out or f"data/{clean_sym}_1min_3y.csv"

    download_historical_data(args.symbol, start_d, end_d, out_file)


if __name__ == "__main__":
    main()
