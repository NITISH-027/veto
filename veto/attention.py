"""Gate 5's data: daily Wikipedia pageviews, free and keyless.

One request per article for the whole range, cached to data/attention/<SYM>.json.
The z-score is robust: distance from the trailing 90-day median in units of the
trailing median absolute deviation, so a single viral day does not inflate the
baseline it is measured against.

Pageviews for day T are published after T, so the value used at the close of T
is the one for T-1. That one-day lag is the difference between a factor and a
look-ahead bug.
"""
import json
import os
import time
from typing import Dict, Optional

import pandas as pd
import requests

from .config import Config
from .symbols import TITLE_ALTERNATIVES, wiki_title

PV_URL = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
          "en.wikipedia/all-access/user/{title}/daily/{start}/{end}")
PV_UA = ("VETO-hackathon/1.0 (NIFTY50 attention factor, research use) "
         "python-requests/2.32")
API = "https://en.wikipedia.org/w/api.php"

START = "20220601"
END = "20261231"


def _path(symbol: str, out_dir: str) -> str:
    return os.path.join(out_dir, f"{symbol}.json")


def canonical_title(title: str) -> str:
    """Follow Wikipedia redirects so the pageviews request hits the real article."""
    try:
        r = requests.get(API, params={"action": "query", "format": "json",
                                      "redirects": 1, "titles": title.replace("_", " ")},
                         headers={"User-Agent": PV_UA}, timeout=30)
        pages = r.json()["query"]["pages"]
        return list(pages.values())[0]["title"].replace(" ", "_")
    except Exception:                                 # noqa: BLE001
        return title


def _pageviews(title: str, start: str, end: str, tries: int = 4) -> Optional[list]:
    url = PV_URL.format(title=title, start=start, end=end)
    delay = 3.0
    for attempt in range(tries):
        try:
            r = requests.get(url, headers={"User-Agent": PV_UA}, timeout=45)
        except Exception:                             # noqa: BLE001
            time.sleep(delay)
            delay *= 2
            continue
        if r.status_code == 200:
            return r.json().get("items", [])
        if r.status_code == 404:
            return None
        time.sleep(delay)                             # 429 and friends
        delay *= 2
    return None


def fetch_attention(symbols: list, out_dir: str = "data/attention",
                    sleep: float = 1.5) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    log = {"cached": [], "fetched": [], "unmapped": [], "empty": []}
    for sym in symbols:
        title = wiki_title(sym)
        if title is None:
            log["unmapped"].append(sym)
            print(f"ATTENTION UNMAPPED {sym}: no article in the map, gate stays neutral")
            continue
        path = _path(sym, out_dir)
        if os.path.exists(path) and os.path.getsize(path) > 500:
            log["cached"].append(sym)
            continue
        items = _pageviews(canonical_title(title), START, END)
        if items is not None and len(items) < 365:
            for alt in TITLE_ALTERNATIVES.get(sym, []):
                time.sleep(sleep)
                more = _pageviews(alt, START, END)
                if more and len(more) > len(items or []):
                    items, title = more, alt
        if not items:
            log["empty"].append(f"{sym}: no pageviews for {title}")
            print(f"ATTENTION MISS {sym} ({title})")
            continue
        with open(path, "w") as fh:
            json.dump({"title": title, "items": items}, fh)
        log["fetched"].append(sym)
        print(f"ATTENTION {sym:12s} {title:44s} {len(items):4d} days")
        time.sleep(sleep)
    return log


def load_attention(out_dir: str = "data/attention") -> Dict[str, pd.Series]:
    """{symbol: Series of daily views indexed by date}."""
    out = {}
    if not os.path.isdir(out_dir):
        return out
    for f in sorted(os.listdir(out_dir)):
        if not f.endswith(".json") or f.startswith("_"):
            continue
        sym = f[:-5]
        with open(os.path.join(out_dir, f)) as fh:
            payload = json.load(fh)
        rows = [(pd.Timestamp(i["timestamp"][:8]), float(i["views"]))
                for i in payload.get("items", [])]
        if not rows:
            continue
        s = pd.Series(dict(rows)).sort_index()
        out[sym] = s
    return out


def robust_z(views: pd.Series, cfg: Config) -> pd.Series:
    """Trailing robust z-score of daily views, lagged by cfg.attention_lag days.

    z = (x - trailing median) / (1.4826 * trailing MAD), the standard robust
    z-score, with the scale floored at 5% of the trailing median so a quiet
    series cannot manufacture an infinite z.
    """
    v = views.astype(float)
    med = v.rolling(cfg.attention_window, min_periods=cfg.attention_min_days).median()
    mad = (v - med).abs().rolling(
        cfg.attention_window, min_periods=cfg.attention_min_days).median()
    # Floor the scale at 5% of the median level. A perfectly flat series has
    # MAD 0, and dividing by a floor of one view would turn a 100-view day into
    # a 100-sigma event. At 5% of the level, a 15% jump is 3 sigma, which is the
    # behaviour we want on a count series.
    floor = (0.05 * med).clip(lower=1.0)
    scale = (mad * 1.4826).combine(floor, max)
    z = (v - med) / scale
    return z.shift(cfg.attention_lag)


def attention_lookup(cfg: Config, out_dir: str = "data/attention") -> Dict[str, Dict[pd.Timestamp, float]]:
    """{symbol: {date: z}} ready for the backtest loop."""
    out = {}
    for sym, views in load_attention(out_dir).items():
        z = robust_z(views, cfg).dropna()
        out[sym] = {d.normalize(): float(val) for d, val in z.items()}
    return out


def z_on(lookup: Dict[str, Dict[pd.Timestamp, float]], symbol: str,
         date: pd.Timestamp) -> Optional[float]:
    return lookup.get(symbol, {}).get(pd.Timestamp(date).normalize())
