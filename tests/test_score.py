"""Tests for the ranked-score experiment.

The point of these tests is the protocol, not the performance: the signs are the
ones declared before any run, every weight is 1.0, a factor that cannot vary
across the cross-section contributes nothing, and a missing reading is zero
rather than a hole.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.score import SIGNS, score_candidates, zscore   # noqa: E402

GATES = ("regime", "volatility", "cost-to-edge", "breadth", "attention")


class TestProtocol(unittest.TestCase):
    def test_signs_are_the_ones_declared_before_any_run(self):
        self.assertEqual(SIGNS, {"regime": 1.0, "volatility": -1.0,
                                 "cost-to-edge": 1.0, "breadth": 1.0,
                                 "attention": -1.0})

    def test_every_weight_is_one(self):
        for gate, sign in SIGNS.items():
            self.assertIn(sign, (1.0, -1.0), f"{gate} is not an equal weight")
            self.assertEqual(abs(sign), 1.0)


class TestZScore(unittest.TestCase):
    def test_a_standard_cross_section_is_centred_and_scaled(self):
        z = zscore({"A": 1.0, "B": 2.0, "C": 3.0})
        self.assertAlmostEqual(sum(z.values()), 0.0, places=9)
        self.assertAlmostEqual(z["A"], -1.2247, places=3)
        self.assertAlmostEqual(z["C"], 1.2247, places=3)

    def test_a_constant_cross_section_has_no_signal(self):
        self.assertEqual(zscore({"A": 5.0, "B": 5.0, "C": 5.0}), {"A": 0.0, "B": 0.0, "C": 0.0})

    def test_one_candidate_is_not_enough_to_rank(self):
        self.assertEqual(zscore({"A": 9.0}), {"A": 0.0})

    def test_a_missing_reading_contributes_nothing(self):
        z = zscore({"A": 1.0, "B": 2.0, "C": float("nan"), "D": None})
        self.assertEqual(z["C"], 0.0)
        self.assertEqual(z["D"], 0.0)
        self.assertLess(z["A"], 0.0)


class TestScore(unittest.TestCase):
    def reading(self, **kw):
        base = {"regime": 0.0, "volatility": 50.0, "cost-to-edge": 5.0,
                "breadth": 60.0, "attention": 0.0}
        base.update(kw)
        return base

    def test_a_stronger_regime_ranks_higher(self):
        s = score_candidates({"A": self.reading(regime=10.0), "B": self.reading(regime=-10.0)})
        self.assertGreater(s["A"], s["B"])

    def test_higher_volatility_ranks_lower(self):
        s = score_candidates({"A": self.reading(volatility=90.0), "B": self.reading(volatility=10.0)})
        self.assertLess(s["A"], s["B"])

    def test_a_bigger_cost_to_edge_ratio_ranks_higher(self):
        s = score_candidates({"A": self.reading(**{"cost-to-edge": 12.0}),
                              "B": self.reading(**{"cost-to-edge": 4.0})})
        self.assertGreater(s["A"], s["B"])

    def test_more_attention_ranks_lower(self):
        s = score_candidates({"A": self.reading(attention=6.0), "B": self.reading(attention=-1.0)})
        self.assertLess(s["A"], s["B"])

    def test_breadth_cannot_separate_two_candidates(self):
        # breadth is one number for the market, so it is identical for every
        # candidate on a session and its z-score is zero: it cannot rank
        s = score_candidates({"A": self.reading(regime=5.0), "B": self.reading(regime=-5.0)})
        self.assertGreater(s["A"], s["B"])
        self.assertAlmostEqual(s["A"] + s["B"], 0.0, places=9)

    def test_a_nan_reading_does_not_break_the_ranking(self):
        s = score_candidates({"A": self.reading(attention=float("nan")),
                              "B": self.reading(attention=2.0)})
        for v in s.values():
            self.assertFalse(math.isnan(v))

    def test_the_score_is_symmetric_around_zero(self):
        s = score_candidates({"A": self.reading(regime=3.0), "B": self.reading(regime=-3.0)})
        self.assertAlmostEqual(s["A"], -s["B"], places=9)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestScoreModeInTheEngine(unittest.TestCase):
    """The engine must run in score mode without vetoing anything."""

    def test_a_short_window_runs_in_score_mode(self):
        from veto import attention as att, data as d
        from veto.backtest import run_backtest
        from veto.config import DEFAULT_COSTS, DEFAULT_CONFIG

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        data_dir = os.path.join(root, "data")
        if not os.path.exists(os.path.join(data_dir, "nifty50.csv")):
            self.skipTest("no cached prices")
        symbols = d.symbol_list(os.path.join(data_dir, "nifty50.csv"))
        prices = d.load_prices(data_dir, symbols)
        if not prices:
            self.skipTest("no cached prices")
        attn = att.attention_lookup(DEFAULT_CONFIG, os.path.join(data_dir, "attention"))
        res = run_backtest(prices, attn, DEFAULT_CONFIG, DEFAULT_COSTS,
                           "2024-01-01", "2024-03-31", label="probe",
                           rank_candidates=True, mode="score")
        self.assertEqual(res["mode"], "score")
        self.assertEqual(res["declined"], 0, "score mode must never veto a candidate")
        self.assertGreater(res["candidates"], 0)
        self.assertIsInstance(res["sessions_over_subscribed"], int)
