"""Tests for the symbol map: NSE ticker to Wikipedia article title.

The map is hand-written, so the tests that matter are the ones that catch a
silent gap: a NIFTY name with no article, or an article title that would send
the pageviews request to the wrong page.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.symbols import (ARTICLE_MAP, TITLE_ALTERNATIVES, TITLE_OVERRIDES,   # noqa: E402
                          load_resolved, wiki_title)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestWikiTitle(unittest.TestCase):
    def test_an_unmapped_symbol_returns_none(self):
        self.assertIsNone(wiki_title("NOT_A_LISTED_COMPANY"))

    def test_a_plain_article_is_underscored(self):
        self.assertEqual(wiki_title("INFY"), "Infosys")
        self.assertEqual(wiki_title("RELIANCE"), "Reliance_Industries")

    def test_an_ampersand_is_escaped_when_it_is_not_overridden(self):
        # the pageviews API needs %26, and only the overrides skip the escape
        self.assertEqual(wiki_title("M&M"), "Mahindra_%26_Mahindra")

    def test_an_override_wins_over_the_generic_escape(self):
        self.assertEqual(wiki_title("ADANIPORTS"), "Adani_Ports_and_SEZ")
        self.assertEqual(wiki_title("DRREDDY"), "Dr._Reddy's_Laboratories")

    def test_every_override_key_is_a_real_article(self):
        for article in TITLE_OVERRIDES:
            self.assertIn(article, ARTICLE_MAP.values(),
                          f"override {article!r} is not an article in the map")

    def test_every_alternative_is_underscored(self):
        for sym, alts in TITLE_ALTERNATIVES.items():
            self.assertIn(sym, ARTICLE_MAP, f"alternatives for an unmapped symbol: {sym}")
            for alt in alts:
                self.assertNotIn(" ", alt, f"{sym} alternative {alt!r} has a space")

    def test_the_whole_cached_universe_is_mapped(self):
        path = os.path.join(ROOT, "data", "nifty50.csv")
        if not os.path.exists(path):
            self.skipTest("no cached NIFTY list")
        import pandas as pd
        symbols = [str(s).strip() for s in pd.read_csv(path)["Symbol"].tolist()]
        missing = [s for s in symbols if wiki_title(s) is None]
        self.assertEqual(missing, [], f"symbols with no Wikipedia article: {missing}")


class TestResolvedMap(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "_resolved.json")

    def tearDown(self):
        if os.path.exists(self.path):
            os.remove(self.path)
        os.rmdir(self.dir)

    def test_a_missing_file_returns_an_empty_map(self):
        self.assertEqual(load_resolved(self.path), {})

    def test_a_present_file_is_parsed(self):
        with open(self.path, "w") as fh:
            json.dump({"INFY": "Infosys"}, fh)
        self.assertEqual(load_resolved(self.path), {"INFY": "Infosys"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
