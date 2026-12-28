"""Tests for the reporting layer: the numbers a judge reads off metrics.json."""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.report import drawdown_series, metrics, monthly_returns   # noqa: E402


def fake_result(trade_pnls, equity_values, initial=1_000_000.0):
    idx = pd.bdate_range("2023-01-02", periods=len(equity_values))
    eq = pd.Series(equity_values, index=idx)
    rows = []
    for i, v in enumerate(equity_values):
        rows.append({"date": idx[i], "equity": v, "cash": v, "invested": 0.0,
                     "exposure_pct": 40.0 + (i % 5)})
    trades = pd.DataFrame([{
        "symbol": f"S{i}", "entry_date": idx[0].date().isoformat(),
        "exit_date": idx[min(i + 1, len(idx) - 1)].date().isoformat(),
        "entry_price": 100.0, "exit_price": 100.0 + p, "shares": 10.0, "stop": 95.0,
        "gross_pnl": p * 10, "net_pnl": p * 10 - 20, "return_pct": p - 2,
        "costs": 20.0, "days_held": 5, "exit_reason": "stop", "size_mult": 1.0,
        "gates_at_entry": "",
    } for i, p in enumerate(trade_pnls)])
    return {"label": "t", "start": "2023-01-02", "end": str(idx[-1].date()),
            "equity": eq, "equity_rows": rows, "trades": trades, "events": [],
            "veto_counts": {"regime": 3}, "candidates": len(trade_pnls) + 40 + 50,
            "declined": 40,
            "taken": len(trades), "capacity_declines": 50,
            "exposure_avg_pct": 42.0, "attention_enabled": True,
            "initial": initial, "final": float(eq.iloc[-1]), "benchmark": None,
            "guard_fires": 2, "guard_rearms": 1}


class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.m = metrics(fake_result([10.0, -5.0, 8.0, -4.0], [100, 110, 105, 120, 115, 130]))

    def test_counts_reconcile(self):
        self.assertEqual(self.m["taken"] + self.m["declined"] + self.m["capacity_declines"],
                         self.m["candidates"])

    def test_win_rate_and_profit_factor(self):
        self.assertEqual(self.m["win_rate_pct"], 50.0)
        self.assertAlmostEqual(self.m["profit_factor"], 140.0 / 130.0, places=2)

    def test_drawdown_is_negative(self):
        self.assertLess(self.m["max_drawdown_pct"], 0)

    def test_peak_exposure_is_the_max_of_the_rows(self):
        self.assertEqual(self.m["exposure_peak_pct"], 44.0)

    def test_worst_and_best_trade(self):
        self.assertEqual(self.m["worst_trade"]["return_pct"], -7.0)
        self.assertEqual(self.m["best_trade"]["return_pct"], 8.0)

    def test_worst_day_is_the_lowest_session_move(self):
        wd = self.m["worst_day"]
        self.assertAlmostEqual(wd["pct"], -4.55, places=2)
        self.assertAlmostEqual(wd["rupees"], -5.0, places=2)
        self.assertEqual(wd["date"], "2023-01-04")

    def test_costs_are_reported_as_a_share_of_gross(self):
        self.assertIsNotNone(self.m["cost_pct_of_gross"])


class TestCurves(unittest.TestCase):
    def test_drawdown_series_hits_zero_at_a_new_high(self):
        eq = pd.Series([100.0, 90.0, 110.0], index=pd.bdate_range("2024-01-01", periods=3))
        dd = drawdown_series(eq)
        self.assertEqual(dd.iloc[0], 0.0)
        self.assertAlmostEqual(dd.iloc[1], -10.0)
        self.assertEqual(dd.iloc[2], 0.0)

    def test_monthly_returns_compound_to_the_total(self):
        idx = pd.bdate_range("2024-01-01", periods=60)
        eq = pd.Series(np.linspace(100, 150, 60), index=idx)
        mr = monthly_returns(eq)
        compounded = np.prod(1 + mr["return_pct"] / 100.0) - 1
        self.assertAlmostEqual(compounded * 100, 50.0, places=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
