import argparse
import os
from datetime import datetime, timedelta, timezone

import dukascopy_python
from dukascopy_python import OfferSide, TimeUnit
import pandas as pd

INTERVAL_MAP = {
    "4h": (4, TimeUnit.HOUR),
    "15min": (15, TimeUnit.MINUTE),
    "5min": (5, TimeUnit.MINUTE),
    "1min": (1, TimeUnit.MINUTE),
}


def download_dukascopy(symbol: str, interval_name: str, years: float) -> pd.DataFrame:
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=int(years * 365))
    interval_val, time_unit = INTERVAL_MAP[interval_name]

    code = symbol.replace("/", "-")

    candles = dukascopy_python.fetch_candles(
        instrument=code,
        interval=interval_val,
        time_unit=time_unit,
        offer_side=OfferSide.BID,
        start=start,
        end=end,
    )
    df = dukascopy_python.to_dataframe(candles)
    if df is None or df.empty:
        return pd.DataFrame()

    df = df.reset_index()
    ts_col = "timestamp" if "timestamp" in df.columns else df.columns[0]
    df["datetime"] = pd.to_datetime(df[ts_col]).dt.tz_convert(None)
    return df[["datetime", "open", "high", "low", "close"]].sort_values("datetime").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Descargar datos históricos gratuitos desde Dukascopy")
    parser.add_argument("--years", type=float, default=1.0, help="Años de historia a descargar (ej. 1, 2, 3)")
    parser.add_argument("--symbols", nargs="+", default=["XAU/USD"], help="Lista de pares")
    parser.add_argument("--intervals", nargs="+", default=["1min"], help="Intervalos a descargar (1min, 5min, 15min, 4h)")
    args = parser.parse_args()

    os.makedirs("data", exist_ok=True)
    for sym in args.symbols:
        sym_safe = sym.replace("/", "_")
        for interval in args.intervals:
            print(f"Descargando {sym} ({interval}) - {args.years} año(s) desde Dukascopy...")
            df = download_dukascopy(sym, interval, args.years)
            if not df.empty:
                out_path = os.path.join("data", f"{sym_safe}_{interval}.csv")
                df.to_csv(out_path, index=False)
                print(f"  -> Guardado en {out_path} ({len(df)} velas)")
            else:
                print(f"  -> Sin datos para {sym} {interval}")


if __name__ == "__main__":
    main()
