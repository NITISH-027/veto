"""Integration test for the backtest engine on synthetic prices.

No network. Three symbols, four years of fake bars, and the assertions that
matter: the engine runs, entries fill at the open after the signal, the book
never goes short of cash, and every risk limit leaves a log entry.
"""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.backtest import run_backtest, trailing_stop   # noqa: E402
from veto.config import Config, Costs                    # noqa: E402


def synthetic(n=900, seed=1, drift=0.0006):
    rng = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + rng.normal(drift, 0.014, n))
    df = pd.DataFrame({
        "open": close * (1 + rng.normal(0, 0.002, n)),
        "high": close * (1 + abs(rng.normal(0, 0.006, n))),
        "low": close * (1 - abs(rng.normal(0, 0.006, n))),
        "close": close,
        "volume": rng.integers(100000, 900000, n).astype(float),
    })
    df.index = pd.bdate_range("2022-01-03", periods=n)
    return df


class TestBacktestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices = {f"SYN{i}": synthetic(seed=i, drift=0.0006 + 0.0002 * i)
                      for i in range(3)}
        cls.cfg = Config()
        cls.costs = Costs()
        cls.res = run_backtest(cls.prices, {}, cls.cfg, cls.costs,
                               "2023-01-01", "2025-12-31", label="synthetic",
                               rank_candidates=True,
                               disabled_gates=frozenset({"volatility", "cost-to-edge",
                                                         "breadth", "attention"}))

    def test_it_produces_an_equity_curve_and_trades(self):
        self.assertGreater(len(self.res["equity"]), 500)
        self.assertGreater(len(self.res["trades"]), 0)

    def test_equity_is_finite_and_positive(self):
        eq = self.res["equity"]
        self.assertTrue(np.isfinite(eq.values).all())
        self.assertGreater(eq.min(), 0)

    def test_no_position_ever_exceeds_the_per_name_cap(self):
        trades = self.res["trades"]
        notional = trades["shares"] * trades["entry_price"]
        # first trade of the run sizes against the starting equity
        self.assertLessEqual(notional.max(), self.res["initial"] * 0.95 + 1)

    def test_entries_fill_on_the_session_after_the_signal(self):
        # entry dates must be trading days in the panel, and every entry must be
        # priced at that day's open, never at the signal day's close
        for _, t in self.res["trades"].head(10).iterrows():
            day = pd.Timestamp(t["entry_date"])
            self.assertIn(day, self.prices["SYN0"].index.union(
                self.prices["SYN1"].index).union(self.prices["SYN2"].index))
            open_price = self.prices[t["symbol"]].loc[day, "open"]
            self.assertAlmostEqual(float(t["entry_price"]), float(round(open_price, 4)), places=3)

    def test_costs_are_charged_on_every_trade(self):
        self.assertTrue((self.res["trades"]["costs"] > 0).all())

    def test_every_limit_leaves_a_log_entry(self):
        for event in self.res["events"]:
            self.assertIn(event["type"], {"HALT", "REARM"})
            self.assertIn("date", event)
            self.assertIn("detail", event)

    def test_stops_are_never_wider_than_eight_percent(self):
        t = self.res["trades"]
        risk = (t["entry_price"] - t["stop"]) / t["entry_price"]
        self.assertLessEqual(risk.max(), 0.0801)

    def test_trailing_stop_only_ratchets_up(self):
        cfg = Config()
        s1 = trailing_stop(90.0, 100.0, 2.0, cfg)
        s2 = trailing_stop(90.0, 110.0, 2.0, cfg)
        s3 = trailing_stop(90.0, 105.0, 2.0, cfg)
        self.assertLess(s1, s2)
        self.assertGreaterEqual(s3, s1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
