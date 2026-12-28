"""Tests for the live decision panel: the thing the screen renders."""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.config import Config, Costs                      # noqa: E402
from veto.live import live_decision                        # noqa: E402

SHIPPED = frozenset({"volatility", "cost-to-edge", "breadth", "attention"})


def synthetic(n=900, seed=1, drift=0.0015):
    rng = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + rng.normal(drift, 0.013, n))
    df = pd.DataFrame({
        "open": close * (1 + rng.normal(0, 0.002, n)),
        "high": close * (1 + abs(rng.normal(0, 0.005, n))),
        "low": close * (1 - abs(rng.normal(0, 0.005, n))),
        "close": close,
        "volume": rng.integers(100000, 900000, n).astype(float),
    })
    df.index = pd.bdate_range("2022-01-03", periods=n)
    return df


class TestLiveDecision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices = {f"SYN{i}": synthetic(seed=i, drift=0.0015 + 0.0003 * i) for i in range(4)}
        cls.live = live_decision(cls.prices, Config(), Costs(), attention=None,
                                 as_of="2025-12-31", disabled=SHIPPED)

    def test_it_returns_a_decision_and_a_reason(self):
        self.assertIn(self.live["action"], {"BUY", "STAY OUT"})
        self.assertTrue(self.live["reason"])

    def test_all_five_gates_are_reported(self):
        self.assertEqual(len(self.live["gates"]), 5)
        self.assertEqual({g["name"] for g in self.live["gates"]},
                         {"regime", "volatility", "cost-to-edge", "breadth", "attention"})

    def test_disabled_gates_are_listed_so_the_screen_can_mark_them(self):
        self.assertEqual(set(self.live["disabled_gates"]), set(SHIPPED))

    def test_a_buy_reason_never_names_a_disabled_gate(self):
        if self.live["action"] != "BUY":
            self.skipTest("no setup on the synthetic series")
        for name in ("vol p", "edge ", "breadth ", "attention"):
            self.assertNotIn(name, self.live["reason"])

    def test_the_log_has_a_row_per_session(self):
        self.assertEqual(len(self.live["log"]), 7)
        self.assertEqual(self.live["log"][0]["date"], self.live["as_of"])

    def test_the_as_of_date_is_respected(self):
        self.assertLessEqual(self.live["as_of"], "2025-12-31")


if __name__ == "__main__":
    unittest.main(verbosity=2)
