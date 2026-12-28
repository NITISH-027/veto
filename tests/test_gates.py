"""Tests for the gates, the decision engine and the no-look-ahead rule.

    python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.attention import robust_z            # noqa: E402
from veto.config import Config, Costs          # noqa: E402
from veto.backtest import trailing_stop        # noqa: E402
from veto.engine import BUY, STAY_OUT, decide, exit_reason   # noqa: E402
from veto.gates import (gate_attention, gate_breadth, gate_cost_to_edge,  # noqa: E402
                        gate_regime, gate_volatility)
from veto.indicators import add_indicators     # noqa: E402

CFG = Config()
COSTS = Costs()


def row(close=100.0, sma200=95.0, slope=1.0, vol_pct=40.0, atr=5.0,
        breakout=True, sma50=98.0, prev_close=100.0, prev_sma50=97.0):
    return {"close": close, "sma200": sma200, "sma200_slope": slope,
            "vol_pct": vol_pct, "atr": atr, "breakout": breakout,
            "sma50": sma50, "prev_close": prev_close, "prev_sma50": prev_sma50}


class TestRegime(unittest.TestCase):
    def test_passes_when_price_and_slope_are_up(self):
        self.assertTrue(gate_regime(110.0, 100.0, 2.0, CFG).passed)

    def test_vetoes_below_the_200_day(self):
        g = gate_regime(90.0, 100.0, 2.0, CFG)
        self.assertFalse(g.passed)
        self.assertIn("regime", g.label)

    def test_vetoes_when_the_200_day_itself_is_falling(self):
        self.assertFalse(gate_regime(110.0, 100.0, -1.0, CFG).passed)

    def test_vetoes_on_missing_history(self):
        self.assertFalse(gate_regime(110.0, float("nan"), 1.0, CFG).passed)


class TestVolatility(unittest.TestCase):
    def test_quiet_day_passes_at_full_size(self):
        g = gate_volatility(40.0, CFG)
        self.assertTrue(g.passed)
        self.assertEqual(g.size_mult, 1.0)

    def test_middle_band_passes_at_half_size(self):
        g = gate_volatility(70.0, CFG)
        self.assertTrue(g.passed)
        self.assertEqual(g.size_mult, 0.5)

    def test_violent_day_vetoes(self):
        self.assertFalse(gate_volatility(85.0, CFG).passed)

    def test_boundary_80_is_not_a_veto(self):
        self.assertTrue(gate_volatility(80.0, CFG).passed)


class TestCostToEdge(unittest.TestCase):
    def test_wide_range_clears_the_cost(self):
        g = gate_cost_to_edge(atr=5.0, close=100.0, cfg=CFG, costs=COSTS)
        self.assertTrue(g.passed)
        # 1.5 * 5 / 100 = 7.5% expected move against a ~0.43% round trip
        self.assertAlmostEqual(g.value, 7.5 / (COSTS.round_trip() * 100), places=1)

    def test_quiet_name_is_vetoed(self):
        g = gate_cost_to_edge(atr=0.2, close=100.0, cfg=CFG, costs=COSTS)
        self.assertFalse(g.passed)
        self.assertLess(g.value, CFG.edge_min_ratio)

    def test_round_trip_cost_is_realistic(self):
        rt = COSTS.round_trip() * 100
        self.assertGreater(rt, 0.30)
        self.assertLess(rt, 0.60)


class TestBreadth(unittest.TestCase):
    def test_thin_market_vetoes(self):
        self.assertFalse(gate_breadth(39.0, CFG).passed)

    def test_threshold_is_inclusive(self):
        self.assertTrue(gate_breadth(40.0, CFG).passed)

    def test_broad_market_passes(self):
        self.assertTrue(gate_breadth(68.0, CFG).passed)


class TestAttention(unittest.TestCase):
    def test_quiet_name_passes(self):
        self.assertTrue(gate_attention(0.4, CFG).passed)

    def test_spike_vetoes(self):
        self.assertFalse(gate_attention(3.4, CFG).passed)

    def test_missing_article_is_neutral_not_a_pass_of_convenience(self):
        g = gate_attention(None, CFG)
        self.assertTrue(g.passed)
        self.assertIn("neutral", g.label)


class TestEngine(unittest.TestCase):
    def test_buy_when_all_five_clear(self):
        d = decide("X", row(), breadth_pct=70.0, attention_z=0.2, cfg=CFG, costs=COSTS)
        self.assertEqual(d.action, BUY)
        self.assertTrue(d.reason.startswith("ENTER"))
        self.assertEqual(d.size_mult, 1.0)

    def test_first_failure_is_the_only_reason(self):
        # regime fails and so does breadth: the reason must name regime only
        d = decide("X", row(sma200=200.0), breadth_pct=10.0, attention_z=9.0,
                   cfg=CFG, costs=COSTS)
        self.assertEqual(d.action, STAY_OUT)
        self.assertEqual(d.gate.name, "regime")
        self.assertNotIn("breadth", d.reason)
        self.assertEqual(len(d.gates), 1)

    def test_half_size_propagates_from_the_vol_gate(self):
        d = decide("X", row(vol_pct=70.0), breadth_pct=70.0, attention_z=0.0,
                   cfg=CFG, costs=COSTS)
        self.assertEqual(d.action, BUY)
        self.assertEqual(d.size_mult, 0.5)

    def test_no_setup_is_not_a_gate_outcome(self):
        d = decide("X", row(breakout=False), breadth_pct=70.0, attention_z=0.0,
                   cfg=CFG, costs=COSTS)
        self.assertEqual(d.action, STAY_OUT)
        self.assertIsNone(d.gate)
        self.assertIn("no setup", d.reason)

    def test_exit_rule(self):
        self.assertEqual(exit_reason(99.0, 100.0), "close below 50d")
        self.assertIsNone(exit_reason(101.0, 100.0))
        self.assertIsNone(exit_reason(float("nan"), 100.0))


class TestTrailingStop(unittest.TestCase):
    def test_initial_stop_governs_until_the_trail_rises_above_it(self):
        s = trailing_stop(entry_stop=95.0, highest_close=100.0, atr=2.0, cfg=CFG)
        self.assertEqual(s, 95.0)

    def test_trail_takes_over_as_the_position_makes_highs(self):
        # highest close 120, ATR 2, 4 x ATR = 8 -> trail at 112, above the 95 stop
        s = trailing_stop(entry_stop=95.0, highest_close=120.0, atr=2.0, cfg=CFG)
        self.assertAlmostEqual(s, 120.0 - CFG.trailing_atr_mult * 2.0)
        self.assertAlmostEqual(s, 112.0)

    def test_trail_never_moves_down(self):
        low = trailing_stop(entry_stop=95.0, highest_close=130.0, atr=2.0, cfg=CFG)
        later = trailing_stop(entry_stop=95.0, highest_close=128.0, atr=2.0, cfg=CFG)
        self.assertGreaterEqual(later, 95.0)
        self.assertLess(later, low)

    def test_no_day_cap_in_the_frozen_config(self):
        self.assertEqual(CFG.hold_days, 0)


class TestNoLookAhead(unittest.TestCase):
    def _frame(self, n=400):
        rng = np.random.default_rng(7)
        close = 100 * np.cumprod(1 + rng.normal(0.0004, 0.012, n))
        df = pd.DataFrame({
            "open": close * 0.999, "high": close * 1.006,
            "low": close * 0.994, "close": close,
            "volume": rng.integers(100000, 900000, n).astype(float),
        })
        df.index = pd.bdate_range("2022-01-03", periods=n)
        return df

    def test_indicator_columns_are_identical_when_the_future_is_removed(self):
        df = self._frame()
        full = add_indicators(df, CFG)
        cut = 300
        part = add_indicators(df.iloc[:cut], CFG)
        cols = ["sma50", "sma200", "sma200_slope", "atr", "vol20", "vol_pct",
                "prior_high", "breakout"]
        pd.testing.assert_frame_equal(full[cols].iloc[:cut], part[cols],
                                      check_names=False)

    def test_breakout_uses_the_prior_20_days_not_today(self):
        df = self._frame()
        ind = add_indicators(df, CFG)
        i = 250
        manual = df["high"].iloc[i - 20:i].max()
        self.assertAlmostEqual(ind["prior_high"].iloc[i], manual)


class TestAttentionZ(unittest.TestCase):
    def test_spike_is_flagged_and_lag_is_applied(self):
        rng = np.random.default_rng(3)
        idx = pd.date_range("2024-01-01", periods=200, freq="D")
        base = 1000 + rng.normal(0, 40, 200)
        base[160] = 9000.0                      # one viral day
        z = robust_z(pd.Series(base, index=idx), CFG)
        # a decision taken on the spike day itself sees the day before it, so the
        # spike cannot leak into its own z-score
        self.assertLess(z.loc[idx[160]], 3.0)
        self.assertGreater(z.loc[idx[161]], 3.0)


class TestDisabledGates(unittest.TestCase):
    """Regression test for the bug that shipped once: a disabled gate kept
    sizing positions after its veto was switched off, because the half-size
    rule lived inside the gate. Found by comparing two runs that should have
    been identical and disagreed by 57 points."""

    def test_a_disabled_gate_neither_vetoes_nor_sizes(self):
        # at p85 volatility would veto, at p70 it would halve the position
        for vol in (85.0, 70.0):
            d = decide("X", row(vol_pct=vol), breadth_pct=70.0, attention_z=0.0,
                       cfg=CFG, costs=COSTS, disabled=frozenset({"volatility"}))
            self.assertEqual(d.action, BUY, f"disabled gate vetoed at p{vol}")
            self.assertEqual(d.size_mult, 1.0, f"disabled gate sized at p{vol}")

    def test_a_disabled_gate_is_not_named_in_the_reason(self):
        d = decide("X", row(vol_pct=85.0), breadth_pct=70.0, attention_z=0.0,
                   cfg=CFG, costs=COSTS, disabled=frozenset({"volatility", "attention"}))
        self.assertNotIn("vol p", d.reason)
        self.assertNotIn("attention", d.reason)

    def test_the_enabled_gate_still_speaks(self):
        d = decide("X", row(vol_pct=70.0), breadth_pct=70.0, attention_z=0.0,
                   cfg=CFG, costs=COSTS, disabled=frozenset({"attention"}))
        self.assertIn("vol p70", d.reason)
        self.assertEqual(d.size_mult, 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
