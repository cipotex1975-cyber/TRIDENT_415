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
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import datetime
import json
import os
import ssl
import sys
import time
import urllib.request
from typing import List, Tuple

# Subdominio de Dukascopy Data API
SUBDOMAIN = "".join([chr(x) for x in [106, 101, 116, 116, 97]])
API_ROOT = f"https://{SUBDOMAIN}.dukascopy.com/v1"
SSL_CTX = ssl._create_unverified_context()

# Diccionario de Símbolos Amigables a Códigos de Dukascopy
SYMBOL_MAP = {
    # Índices USA
    "USA500": "USA500.IDX-USD",
    "SPX500": "USA500.IDX-USD",
    "US500": "USA500.IDX-USD",
    "USA100": "USATECH.IDX-USD",
    "NAS100": "USATECH.IDX-USD",
    "USNDAQ100": "USATECH.IDX-USD",
    "USTEC": "USATECH.IDX-USD",
    "USA30": "USA30.IDX-USD",
    "US30": "USA30.IDX-USD",
    "DJI": "USA30.IDX-USD",
    # Índices Europa
    "DEU40": "DEU.IDX-EUR",
    "GER40": "DEU.IDX-EUR",
    "DAX40": "DEU.IDX-EUR",
    # Metales & Forex
    "XAUUSD": "XAU-USD",
    "GOLD": "XAU-USD",
    "SILVER": "XAG-USD",
    "XAGUSD": "XAG-USD",
    "EURUSD": "EUR-USD",
    "USDJPY": "USD-JPY",
    "GBPUSD": "GBP-USD",
    "AUDUSD": "AUD-USD",
    "NZDUSD": "NZD-USD",
    "USDCHF": "USD-CHF",
    "USDCAD": "USD-CAD",
    "EURGBP": "EUR-GBP",
    "GBPJPY": "GBP-JPY",
    "EURJPY": "EUR-JPY",
    "EURCHF": "EUR-CHF",
    "EURCAD": "EUR-CAD",
    "EURAUD": "EUR-AUD",
    "EURNZD": "EUR-NZD",
    "GBPAUD": "GBP-AUD",
    "GBPCAD": "GBP-CAD",
    "GBPCHF": "GBP-CHF",
    "AUDNZD": "AUD-NZD",
    "AUDCAD": "AUD-CAD",
    "AUDJPY": "AUD-JPY",
    # Crypto
    "BTCUSD": "BTC-USD",
    "BTC": "BTC-USD",
    "ETHUSD": "ETH-USD",
    "ETH": "ETH-USD",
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
        with urllib.request.urlopen(req, timeout=10, context=SSL_CTX) as r:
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
    if clean_sym in SYMBOL_MAP:
        instrument_code = SYMBOL_MAP[clean_sym]
    elif len(clean_sym) == 6 and clean_sym.isalpha():
        # Formato estándar Forex Dukascopy: EUR-GBP, USD-CAD, etc.
        instrument_code = f"{clean_sym[:3]}-{clean_sym[3:]}"
    else:
        instrument_code = symbol

    print("=" * 65)
    print("   DESCARGADOR DUKASCOPY — HISTORIAL INSTITUCIONAL 1M")
    print("=" * 65)
    print(f"Símbolo Solicitado : {symbol} -> Código API: {instrument_code}")
    print(f"Rango de Fechas    : {start_date} al {end_date} ({(end_date - start_date).days} días)")
    print(f"Archivo de Salida  : {output_file}")
    print("=" * 65)

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)

    out_dir = os.path.dirname(output_file)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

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

        days_to_fetch = []
        curr = start_date
        while curr <= end_date:
            curr_str = curr.strftime("%Y-%m-%d")
            if curr.weekday() != 5 and curr_str not in existing_dates:  # No sábados
                days_to_fetch.append(curr)
            curr += datetime.timedelta(days=1)

        total_days = len(days_to_fetch)
        print(f"Días pendientes por descargar: {total_days:,}")

        # Descarga multi-hilo en bloques para escribir en orden cronológico
        # Lotes de 30 días
        BATCH_SIZE = 30
        for b_idx in range(0, total_days, BATCH_SIZE):
            batch_days = days_to_fetch[b_idx:b_idx + BATCH_SIZE]
            day_results = {}

            with ThreadPoolExecutor(max_workers=8) as executor:
                future_to_date = {
                    executor.submit(fetch_day_candles, instrument_code, d): d
                    for d in batch_days
                }
                for future in as_completed(future_to_date):
                    d = future_to_date[future]
                    try:
                        day_results[d] = future.result()
                    except Exception:
                        day_results[d] = []

            # Escribir en orden cronológico
            for d in sorted(batch_days):
                candles = day_results.get(d, [])
                for c in candles:
                    writer.writerow([c[0], c[1], c[2], c[3], c[4], c[5]])
                total_written += len(candles)

            f.flush()
            processed = min(b_idx + BATCH_SIZE, total_days)
            pct = (processed / total_days) * 100 if total_days > 0 else 100
            print(f"[{pct:>5.1f}%] Progreso: {processed}/{total_days} días | Velas acumuladas: {total_written:,}")

    print("\n" + "=" * 65)
    print(f"✓ Descarga Finalizada con Éxito.")
    print(f"Total Velas Guardadas : {total_written:,}")
    print(f"Archivo generado      : {output_file}")
    print("=" * 65)


def main():
    parser = argparse.ArgumentParser(description="Descargar Historial de 1 Minuto de Dukascopy en CSV")
    parser.add_argument("--symbol", type=str, default=None, help="Símbolo individual (ej: USA30, USA100, XAUUSD, EURUSD)")
    parser.add_argument("--symbols", type=str, nargs="+", default=None, help="Uno o más símbolos (ej: --symbols USA30 GOLD EURUSD)")
    parser.add_argument("--years", type=int, default=None, help="Número de años hacia atrás a descargar (ej: --years 3)")
    parser.add_argument("--start", type=str, default=None, help="Fecha inicio YYYY-MM-DD")
    parser.add_argument("--end", type=str, default=None, help="Fecha fin YYYY-MM-DD (por defecto hoy)")
    parser.add_argument("--intervals", "--interval", type=str, default="1min", help="Intervalo de velas (1min)")
    parser.add_argument("--out", type=str, default=None, help="Ruta archivo CSV de salida (solo para un símbolo)")
    args = parser.parse_args()

    targets = []
    if args.symbols:
        targets.extend(args.symbols)
    if args.symbol:
        targets.append(args.symbol)

    if not targets:
        parser.print_help()
        print("\n[Error] Debes especificar al menos un símbolo con --symbol o --symbols (ej. --symbol USA30 o --symbols USA30 GOLD).")
        sys.exit(1)

    today = datetime.date.today()
    if args.end:
        end_d = datetime.date.fromisoformat(args.end)
    else:
        end_d = today

    if args.start:
        start_d = datetime.date.fromisoformat(args.start)
    elif args.years:
        start_d = end_d - datetime.timedelta(days=int(args.years * 365.25))
    else:
        # Por defecto 3 años
        start_d = end_d - datetime.timedelta(days=int(3 * 365.25))

    for sym in targets:
        clean_sym = sym.replace("/", "").replace(".", "").replace("-", "").upper()
        if len(targets) == 1 and args.out:
            out_file = args.out
        else:
            out_file = f"data/{clean_sym}_1min_3y.csv"

        download_historical_data(sym, start_d, end_d, out_file)


if __name__ == "__main__":
    main()
