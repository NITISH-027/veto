"""Data layer: the official NIFTY 50 list, then one cached CSV per symbol.

Nothing is downloaded twice. A symbol that comes back empty is logged and
skipped, never silently dropped.
"""
import io
import os
import time

import pandas as pd
import requests

NIFTY50_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")

START = "2022-06-01"          # 7 months of warm-up before the 2023 trading window
END = "2027-01-01"          # yfinance's end is exclusive


def fetch_symbol_list(path: str = "data/nifty50.csv") -> pd.DataFrame:
    if os.path.exists(path):
        return pd.read_csv(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    r = requests.get(NIFTY50_URL, headers={"User-Agent": UA}, timeout=90)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = [c.strip() for c in df.columns]
    df.to_csv(path, index=False)
    return df


def symbol_list(path: str = "data/nifty50.csv") -> list:
    df = fetch_symbol_list(path)
    return [str(s).strip() for s in df["Symbol"].tolist()]


def price_path(symbol: str, data_dir: str = "data") -> str:
    return os.path.join(data_dir, f"{symbol}.csv")


def fetch_prices(symbols: list, data_dir: str = "data", sleep: float = 0.4) -> dict:
    """Download daily bars for any symbol not already cached. Returns a log."""
    import yfinance as yf

    os.makedirs(data_dir, exist_ok=True)
    log = {"cached": [], "fetched": [], "empty": [], "failed": []}
    for sym in symbols:
        path = price_path(sym, data_dir)
        if os.path.exists(path) and os.path.getsize(path) > 200:
            log["cached"].append(sym)
            continue
        try:
            hist = yf.Ticker(f"{sym}.NS").history(
                start=START, end=END, auto_adjust=True, actions=False)
        except Exception as exc:                      # noqa: BLE001
            log["failed"].append(f"{sym}: {exc}")
            continue
        if hist is None or hist.empty:
            log["empty"].append(sym)
            print(f"EMPTY {sym} (renamed ticker? logged and skipped)")
            continue
        hist = hist.reset_index()
        hist.columns = [str(c).lower().replace(" ", "_") for c in hist.columns]
        keep = [c for c in ("date", "open", "high", "low", "close", "volume") if c in hist.columns]
        hist = hist[keep]
        hist["date"] = pd.to_datetime(hist["date"]).dt.tz_localize(None).dt.normalize()
        hist.to_csv(path, index=False)
        log["fetched"].append(sym)
        print(f"{sym:12s} {len(hist):4d} rows  {hist['date'].min().date()} to {hist['date'].max().date()}")
        time.sleep(sleep)
    return log


def load_prices(data_dir: str = "data", symbols: list = None) -> dict:
    """Return {symbol: DataFrame indexed by date, OHLCV float columns}."""
    out = {}
    if symbols is None:
        symbols = [f[:-4] for f in sorted(os.listdir(data_dir))
                   if f.endswith(".csv") and f != "nifty50.csv"]
    for sym in symbols:
        path = price_path(sym, data_dir)
        if not os.path.exists(path):
            continue
        df = pd.read_csv(path, parse_dates=["date"])
        if df.empty:
            continue
        df = df.set_index("date").sort_index()
        for c in ("open", "high", "low", "close", "volume"):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        df = df.dropna(subset=["open", "high", "low", "close"])
        out[sym] = df
    return out
