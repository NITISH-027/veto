"""Per-symbol indicator columns. One function, no state, no look-ahead.

Every column at row T uses data up to and including the close of T only.
"""
import numpy as np
import pandas as pd

from .config import Config


def true_range(df: pd.DataFrame) -> pd.Series:
    prev_close = df["close"].shift(1)
    a = df["high"] - df["low"]
    b = (df["high"] - prev_close).abs()
    c = (df["low"] - prev_close).abs()
    return pd.concat([a, b, c], axis=1).max(axis=1)


def add_indicators(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Return a copy of df with every column the gates and the engine need."""
    out = df.copy().sort_index()
    close = out["close"]

    # trend
    out["sma50"] = close.rolling(cfg.breadth_sma).mean()
    out["sma200"] = close.rolling(cfg.regime_sma).mean()
    out["sma200_slope"] = out["sma200"] - out["sma200"].shift(cfg.regime_slope)

    # volatility
    out["atr"] = true_range(out).rolling(cfg.atr_window).mean()
    out["ret1"] = close.pct_change(fill_method=None)
    out["vol20"] = out["ret1"].rolling(cfg.vol_window).std() * np.sqrt(252.0)
    out["vol_pct"] = (
        out["vol20"].rolling(cfg.vol_pct_window, min_periods=120).rank(pct=True) * 100.0
    )

    # breakout candidate: close above the highest high of the prior 20 sessions
    out["prior_high"] = out["high"].shift(1).rolling(cfg.breakout_days).max()
    out["breakout"] = close > out["prior_high"]

    # breadth input
    out["above_sma50"] = close > out["sma50"]

    # convenience for the gate rows on screen
    out["above_sma200_pct"] = (close / out["sma200"] - 1.0) * 100.0
    return out


def median_abs_dev(x: np.ndarray) -> float:
    med = np.median(x)
    return float(np.median(np.abs(x - med)))
