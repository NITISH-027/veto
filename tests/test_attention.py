"""Offline tests for the attention gate's data: pageviews, the robust z-score
and the one-day lag that keeps it out of the future.

No network: the request layer is replaced by fake responses, and the cache is a
temporary directory.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto import attention as att   # noqa: E402
from veto.config import DEFAULT_CONFIG   # noqa: E402


def fake_response(status=200, payload=None):
    r = mock.Mock()
    r.status_code = status
    r.json = mock.Mock(return_value=payload if payload is not None else {})
    return r


def items(days, views=100):
    """Pageview rows shaped like the API's: YYYYMMDD00."""
    dates = pd.date_range("2023-01-01", periods=days)
    return [{"timestamp": d.strftime("%Y%m%d00"), "views": views} for d in dates]


class TestTitleResolution(unittest.TestCase):
    def test_a_redirect_is_followed_and_underscored(self):
        resp = fake_response(payload={"query": {"pages": {"1": {"title": "Adani Ports and SEZ"}}}})
        with mock.patch.object(att.requests, "get", return_value=resp):
            self.assertEqual(att.canonical_title("Adani_Ports_%26_SEZ"), "Adani_Ports_and_SEZ")

    def test_a_broken_lookup_falls_back_to_the_given_title(self):
        with mock.patch.object(att.requests, "get", side_effect=RuntimeError("offline")):
            self.assertEqual(att.canonical_title("Infosys"), "Infosys")


class TestPageviewFetch(unittest.TestCase):
    def setUp(self):
        self.sleep = mock.patch.object(att.time, "sleep", return_value=None)
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()

    def test_a_200_returns_the_items(self):
        with mock.patch.object(att.requests, "get", return_value=fake_response(payload={"items": items(3)})):
            self.assertEqual(len(att._pageviews("Infosys", "20230101", "20230131")), 3)

    def test_a_404_returns_none_without_retrying(self):
        with mock.patch.object(att.requests, "get", return_value=fake_response(status=404)) as get:
            self.assertIsNone(att._pageviews("No_Such_Article", "20230101", "20230131"))
            self.assertEqual(get.call_count, 1)

    def test_a_throttled_request_is_retried(self):
        seq = [fake_response(status=429), fake_response(payload={"items": items(2)})]
        with mock.patch.object(att.requests, "get", side_effect=seq):
            self.assertEqual(len(att._pageviews("Infosys", "20230101", "20230131")), 2)

    def test_a_connection_error_is_retried_then_gives_up(self):
        with mock.patch.object(att.requests, "get", side_effect=RuntimeError("dns")) as get:
            self.assertIsNone(att._pageviews("Infosys", "20230101", "20230131", tries=2))
            self.assertEqual(get.call_count, 2)


class TestFetchAttention(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.sleep = mock.patch.object(att.time, "sleep", return_value=None)
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_an_unmapped_symbol_is_logged_and_skipped(self):
        with contextlib.redirect_stdout(io.StringIO()):
            log = att.fetch_attention(["NOT_A_SYMBOL"], self.dir, sleep=0)
        self.assertEqual(log["unmapped"], ["NOT_A_SYMBOL"])
        self.assertEqual(os.listdir(self.dir), [])

    def test_a_cached_series_is_not_downloaded(self):
        with open(os.path.join(self.dir, "INFY.json"), "w") as fh:
            fh.write(json.dumps({"title": "Infosys", "items": items(400)}))
        with mock.patch.object(att, "_pageviews") as pv:
            log = att.fetch_attention(["INFY"], self.dir, sleep=0)
            pv.assert_not_called()
        self.assertEqual(log["cached"], ["INFY"])

    def test_a_fresh_series_is_written_to_the_cache(self):
        with mock.patch.object(att, "canonical_title", return_value="Infosys"), \
                mock.patch.object(att, "_pageviews", return_value=items(400)), \
                contextlib.redirect_stdout(io.StringIO()):
            log = att.fetch_attention(["INFY"], self.dir, sleep=0)
        self.assertEqual(log["fetched"], ["INFY"])
        self.assertTrue(os.path.exists(os.path.join(self.dir, "INFY.json")))

    def test_a_short_series_is_retried_against_the_alternatives(self):
        calls = []

        def pv(title, start, end, tries=4):
            calls.append(title)
            return items(400) if len(calls) > 1 else items(10)

        with mock.patch.object(att, "canonical_title", return_value="BSE_Limited"), \
                mock.patch.object(att, "_pageviews", side_effect=pv), \
                contextlib.redirect_stdout(io.StringIO()):
            log = att.fetch_attention(["BSE"], self.dir, sleep=0)
        self.assertEqual(log["fetched"], ["BSE"])
        self.assertGreater(len(calls), 1, "the alternative title was never tried")

    def test_no_pageviews_at_all_is_logged_as_empty(self):
        with mock.patch.object(att, "canonical_title", return_value="Infosys"), \
                mock.patch.object(att, "_pageviews", return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            log = att.fetch_attention(["INFY"], self.dir, sleep=0)
        self.assertEqual(len(log["empty"]), 1)
        self.assertEqual(log["fetched"], [])


class TestLoadingAndScoring(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def write(self, symbol, payload):
        with open(os.path.join(self.dir, f"{symbol}.json"), "w") as fh:
            fh.write(json.dumps(payload))

    def test_load_attention_parses_dates_and_skips_the_resolved_map(self):
        self.write("INFY", {"title": "Infosys", "items": items(3)})
        self.write("_resolved", {"INFY": "Infosys"})
        out = att.load_attention(self.dir)
        self.assertEqual(list(out), ["INFY"])
        self.assertEqual(str(out["INFY"].index[0].date()), "2023-01-01")

    def test_a_missing_directory_loads_nothing(self):
        self.assertEqual(att.load_attention(os.path.join(self.dir, "nope")), {})

    def test_the_z_score_fires_on_a_spike_and_lags_it_by_a_day(self):
        idx = pd.bdate_range("2023-01-02", periods=200)
        views = pd.Series(100.0, index=idx)
        views.iloc[150] = 200.0
        z = att.robust_z(views, DEFAULT_CONFIG)
        # the lag means the spike shows up on the session after it happened
        self.assertAlmostEqual(float(z.iloc[150]), 0.0, places=6)
        self.assertGreater(float(z.iloc[151]), 3.0)

    def test_a_flat_series_produces_no_signal(self):
        idx = pd.bdate_range("2023-01-02", periods=200)
        z = att.robust_z(pd.Series(100.0, index=idx), DEFAULT_CONFIG).dropna()
        self.assertEqual(float(z.abs().max()), 0.0)

    def test_attention_lookup_and_z_on_agree(self):
        self.write("INFY", {"title": "Infosys", "items": items(200)})
        lookup = att.attention_lookup(DEFAULT_CONFIG, self.dir)
        self.assertIn("INFY", lookup)
        day = sorted(lookup["INFY"])[-1]
        self.assertEqual(att.z_on(lookup, "INFY", day), lookup["INFY"][day])
        self.assertIsNone(att.z_on(lookup, "NOSUCH", day))


if __name__ == "__main__":
    unittest.main(verbosity=2)
