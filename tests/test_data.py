"""Offline tests for the data layer: the symbol list and the cached CSVs.

Nothing here touches the network. The one function that downloads is driven by
a fake response object, and the price loader is driven by CSVs written to a
temporary directory.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from types import ModuleType
from unittest import mock

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto import data   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_TEXT = "Company Name,Symbol,Series\nAdani Ports,ADANIPORTS,EQ\nReliance,RELIANCE,EQ\n"


class TestSymbolList(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "nifty50.csv")

    def tearDown(self):
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def test_a_cached_list_is_read_and_never_downloaded(self):
        with open(self.path, "w") as fh:
            fh.write(CSV_TEXT)
        with mock.patch.object(data.requests, "get") as get:
            df = data.fetch_symbol_list(self.path)
            get.assert_not_called()
        self.assertEqual(list(df["Symbol"]), ["ADANIPORTS", "RELIANCE"])

    def test_a_missing_list_is_downloaded_once_and_written(self):
        resp = mock.Mock()
        resp.text = CSV_TEXT
        with mock.patch.object(data.requests, "get", return_value=resp) as get:
            df = data.fetch_symbol_list(self.path)
            self.assertEqual(get.call_count, 1)
        self.assertTrue(os.path.exists(self.path))
        self.assertEqual(list(df["Symbol"]), ["ADANIPORTS", "RELIANCE"])
        # the second call reads the file, not the network
        with mock.patch.object(data.requests, "get") as get2:
            data.fetch_symbol_list(self.path)
            get2.assert_not_called()

    def test_symbol_list_returns_plain_strings(self):
        with open(self.path, "w") as fh:
            fh.write("Symbol\nADANIPORTS\nRELIANCE\n")
        self.assertEqual(data.symbol_list(self.path), ["ADANIPORTS", "RELIANCE"])

    def test_the_download_is_checked_for_http_errors(self):
        resp = mock.Mock()
        resp.raise_for_status.side_effect = RuntimeError("503")
        with mock.patch.object(data.requests, "get", return_value=resp):
            with self.assertRaises(RuntimeError):
                data.fetch_symbol_list(self.path)


class TestPrices(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        for f in os.listdir(self.dir):
            os.remove(os.path.join(self.dir, f))
        os.rmdir(self.dir)

    def write(self, symbol, rows):
        with open(data.price_path(symbol, self.dir), "w") as fh:
            fh.write("date,open,high,low,close,volume\n" + rows)

    def test_price_path_is_one_file_per_symbol(self):
        self.assertEqual(data.price_path("INFY", "/tmp/x"), "/tmp/x/INFY.csv")

    def test_load_prices_indexes_by_date_and_drops_bad_rows(self):
        self.write("INFY", "2023-01-02,1,2,0.5,1.5,100\n2023-01-03,,,,,\n2023-01-04,1,2,0.5,1.6,120\n")
        prices = data.load_prices(self.dir)
        self.assertEqual(list(prices), ["INFY"])
        df = prices["INFY"]
        self.assertEqual(len(df), 2)
        self.assertEqual(str(df.index[0].date()), "2023-01-02")
        self.assertAlmostEqual(float(df["close"].iloc[-1]), 1.6)

    def test_load_prices_skips_a_symbol_with_no_file(self):
        self.assertEqual(data.load_prices(self.dir, ["NOSUCH"]), {})

    def test_fetch_prices_never_downloads_a_cached_symbol(self):
        rows = "".join(f"2023-01-{d:02d},1,2,0.5,1.5,100\n" for d in range(2, 20))
        self.write("INFY", rows)
        fake = ModuleType("yfinance")
        fake.Ticker = mock.Mock(side_effect=AssertionError("should not download"))
        with mock.patch.dict(sys.modules, {"yfinance": fake}), contextlib.redirect_stdout(io.StringIO()):
            log = data.fetch_prices(["INFY"], self.dir, sleep=0)
        self.assertEqual(log["cached"], ["INFY"])
        self.assertEqual(log["fetched"], [])

    def test_fetch_prices_writes_a_csv_and_logs_it(self):
        idx = pd.date_range("2023-01-02", periods=5, name="Date")
        hist = pd.DataFrame({"Open": 1.0, "High": 1.1, "Low": 0.9,
                             "Close": 1.05, "Volume": 100}, index=idx)
        fake = ModuleType("yfinance")
        fake.Ticker = mock.Mock(return_value=mock.Mock(history=mock.Mock(return_value=hist)))
        with mock.patch.dict(sys.modules, {"yfinance": fake}), contextlib.redirect_stdout(io.StringIO()):
            log = data.fetch_prices(["INFY"], self.dir, sleep=0)
        self.assertEqual(log["fetched"], ["INFY"])
        self.assertTrue(os.path.exists(data.price_path("INFY", self.dir)))
        prices = data.load_prices(self.dir)
        self.assertEqual(len(prices["INFY"]), 5)

    def test_an_empty_response_is_logged_not_dropped(self):
        fake = ModuleType("yfinance")
        fake.Ticker = mock.Mock(return_value=mock.Mock(history=mock.Mock(return_value=pd.DataFrame())))
        with mock.patch.dict(sys.modules, {"yfinance": fake}), contextlib.redirect_stdout(io.StringIO()):
            log = data.fetch_prices(["GONE"], self.dir, sleep=0)
        self.assertEqual(log["empty"], ["GONE"])
        self.assertFalse(os.path.exists(data.price_path("GONE", self.dir)))

    def test_a_failed_download_is_logged_with_its_reason(self):
        fake = ModuleType("yfinance")
        fake.Ticker = mock.Mock(side_effect=RuntimeError("rate limited"))
        with mock.patch.dict(sys.modules, {"yfinance": fake}), contextlib.redirect_stdout(io.StringIO()):
            log = data.fetch_prices(["INFY"], self.dir, sleep=0)
        self.assertEqual(len(log["failed"]), 1)
        self.assertIn("rate limited", log["failed"][0])

    def test_the_real_cached_universe_loads(self):
        # the shipped data directory, if it is there, must parse cleanly
        if not os.path.isdir(os.path.join(ROOT, "data")):
            self.skipTest("no data directory")
        prices = data.load_prices(os.path.join(ROOT, "data"), ["RELIANCE", "INFY"])
        self.assertTrue(prices, "the cached universe loaded nothing")
        for sym, df in prices.items():
            self.assertTrue(len(df) > 200, f"{sym} has too few rows")


if __name__ == "__main__":
    unittest.main(verbosity=2)
