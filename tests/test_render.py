"""Render-consistency test: the screen must say what the numbers say.

The bug this guards against shipped twice: a gate that was switched off kept
acting on the decision, and the screen kept naming it next to a BUY. So this
test renders the real page from the real outputs and asserts two things.

1. The headline numbers on the screen are the numbers in metrics.json, and the
   three signal buckets sit in their own cards and add up to the total.
2. No gate that ships switched off is named in the hero, the subtitle, the
   decision reason or the footnotes. The gate table is the one place a disabled
   gate may appear, and there it must read "off" and say "(gate off)" next to
   its reading.

It also locks the chart language: three horizontal gridlines, one dashed
boundary, one dot on the last value, no vertical gridlines.

It renders the page rather than mocking it, so the renderer is exercised by the
same code path that writes dashboard.html.
"""
import html
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from veto.config import SHIPPED_DISABLED_GATES   # noqa: E402
from veto.dashboard import render, write  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATES = ("regime", "volatility", "cost-to-edge", "breadth", "attention")
TABS = ("decision", "signals", "gates", "results", "method")


def block(html: str, pattern: str) -> str:
    """The text inside the first element matching pattern, or empty."""
    m = re.search(pattern, html, re.S)
    return m.group(1) if m else ""


def drop_block(css: str, marker: str) -> str:
    """The stylesheet with every block whose opening line contains marker cut
    out, braces matched. What is left is the cascade that always applies."""
    out, i = [], 0
    while True:
        j = css.find(marker, i)
        if j < 0:
            out.append(css[i:])
            return "".join(out)
        start = css.rfind("\n", 0, j) + 1
        depth, k = 0, css.find("{", j)
        while k < len(css):
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        out.append(css[i:start])
        i = k + 1


def rules(css: str):
    """Every (selector, body) pair in a flat stylesheet."""
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


class TestRenderedScreenV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = os.path.join(ROOT, "outputs")
        if not os.path.exists(os.path.join(src, "metrics.json")):
            raise unittest.SkipTest("outputs/ not built: run python run_backtest.py first")
        cls.tmp = tempfile.mkdtemp()
        for f in ("metrics.json", "live_decision.json",
                  "equity_in_sample.csv", "equity_out_of_sample.csv",
                  "monthly_returns_in_sample.csv",
                  "monthly_returns_out_of_sample.csv"):
            shutil.copy(os.path.join(src, f), os.path.join(cls.tmp, f))
        cls.html = render(cls.tmp)
        with open(os.path.join(src, "metrics.json")) as fh:
            cls.m = json.load(fh)
        cls.is_m = cls.m["in_sample"]
        cls.oos_m = cls.m["out_of_sample"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- 1. the numbers ---------------------------------------------------
    def test_headline_numbers_appear_on_the_screen(self):
        pairs = [
            ("in-sample return", f"{self.is_m['total_return_pct']:.1f}%"),
            ("out-of-sample return", f"{self.oos_m['total_return_pct']:.1f}%"),
            ("benchmark return", f"{self.is_m['benchmark_return_pct']:.1f}%"),
            ("max drawdown", f"{self.is_m['max_drawdown_pct']:.1f}%"),
            ("profit factor", f"{self.is_m['profit_factor']:.2f}"),
            ("win rate", f"{self.is_m['win_rate_pct']:.0f}%"),
            ("signal count", str(self.is_m["candidates"])),
            ("taken", str(self.is_m["taken"])),
        ]
        for label, text in pairs:
            self.assertIn(text, self.html, f"{label} ({text}) is not on the screen")

    def _bucket_card(self, bucket: str) -> str:
        m = re.search(r'<div class="stat[^"]*" data-bucket="%s">(.*?)</div></div>'
                      % re.escape(bucket), self.html, re.S)
        self.assertIsNotNone(m, f"no stat card carries data-bucket={bucket!r}")
        return m.group(1)

    def test_the_three_signal_buckets_all_appear_in_their_own_card(self):
        for key, bucket in (("taken", "taken"), ("declined", "gate-refused"),
                            ("capacity_declines", "capacity-refused")):
            card = self._bucket_card(bucket)
            self.assertIn(f">{self.is_m[key]}<", card,
                          f"signal bucket {key} is missing from the {bucket} card")

    def test_the_buckets_add_up_to_the_signals_evaluated(self):
        total = self._bucket_card("evaluated")
        self.assertIn(f">{self.is_m['candidates']}<", total)
        self.assertEqual(self.is_m["taken"] + self.is_m["declined"]
                         + self.is_m["capacity_declines"], self.is_m["candidates"])

    def test_risk_numbers_appear(self):
        worst = self.is_m["worst_trade"]
        self.assertIn(f"{worst['return_pct']:.1f}%", self.html)
        self.assertIn(f"{worst['equity_pct']:.1f}%", self.html)
        self.assertIn(f"{self.is_m['worst_day']['pct']:.1f}%", self.html)

    # ---- 2. no disabled gate speaks --------------------------------------
    def test_no_disabled_gate_named_in_the_hero_or_subtitle(self):
        header = block(self.html, r"<header[^>]*>(.*?)</header>")
        under = block(self.html, r'<div class="under">(.*?)</div>')
        kicker = block(self.html, r'<div class="tag kicker">(.*?)</div>')
        self.assertTrue(under, "the screen carries no subtitle line")
        self.assertTrue(kicker, "the screen carries no decision tag")
        for where, text in (("header", header), ("subtitle", under), ("kicker", kicker)):
            for gate in sorted(SHIPPED_DISABLED_GATES):
                self.assertNotIn(gate, text.lower(),
                                 f"disabled gate {gate!r} is named in the {where}")

    def test_decision_reason_names_only_enabled_gates(self):
        reason = block(self.html, r'<div class="reason">(.*?)</div>').lower()
        self.assertTrue(reason, "the screen carries no decision reason")
        named = [g for g in GATES if g in reason]
        for gate in named:
            self.assertNotIn(gate, SHIPPED_DISABLED_GATES,
                             f"the decision reason names {gate!r}, which ships switched off")

    def test_footer_does_not_name_a_disabled_gate(self):
        foot = block(self.html, r"<footer[^>]*>(.*?)</footer>").lower()
        self.assertTrue(foot, "the screen has no footer")
        for gate in sorted(SHIPPED_DISABLED_GATES):
            self.assertNotIn(gate, foot, f"disabled gate {gate!r} is named in the footnotes")

    # ---- 3. the gate table tells the truth about what ships --------------
    def _gate_rows(self):
        panel = self.html.split('<div class="rows rows--gates gates">')[1]
        rows = {}
        for name in GATES:
            m = re.search(r'<div class="row gate" data-gate="%s">(.*?)</div>\s*</div>'
                          % re.escape(name), panel, re.S)
            if m:
                rows[name] = m.group(1)
        return rows

    def test_the_gate_table_has_all_five_rows(self):
        rows = self._gate_rows()
        self.assertEqual(len(rows), 5, f"expected five gate rows, found {sorted(rows)}")

    def test_every_gate_says_whether_it_ships(self):
        for gate, row in self._gate_rows().items():
            if gate in SHIPPED_DISABLED_GATES:
                self.assertIn(">off</span>", row, f"{gate} should read off")
                self.assertNotIn(">live</span>", row, f"{gate} must not read live")
            else:
                self.assertIn(">live</span>", row, f"{gate} should read live")
                self.assertNotIn(">off</span>", row, f"{gate} must not read off")

    def test_a_disabled_gate_says_so_in_words(self):
        for gate, row in self._gate_rows().items():
            if gate in SHIPPED_DISABLED_GATES:
                self.assertIn("(gate off)", row, f"{gate} row does not say it is switched off")
            else:
                self.assertNotIn("(gate off)", row, f"{gate} is live but reads as switched off")

    # ---- 4. the chart keeps the language the spec asks for ---------------
    def test_the_curve_has_three_gridlines_one_boundary_and_one_dot(self):
        svg = block(self.html, r"(<svg .*?</svg>)")
        self.assertTrue(svg, "the screen carries no chart")
        self.assertEqual(svg.count('class="s-grid"'), 3, "expected exactly three gridlines")
        self.assertEqual(svg.count('class="s-bound"'), 1, "expected one holdout boundary")
        self.assertEqual(svg.count('class="s-dot"'), 1, "expected one dot, on the last value")
        self.assertEqual(svg.count('class="s-cmp"'), 1, "expected one comparison curve")
        self.assertEqual(svg.count('class="s-main"'), 1, "expected one equity path")
        self.assertNotIn("<rect", svg, "no bars: the curve is a path")

        def attr(line, name):
            return float(re.search(name + r'="([-\d.]+)"', line).group(1))

        for line in re.findall(r'<line class="s-grid"[^>]*>', svg):
            self.assertAlmostEqual(attr(line, "y1"), attr(line, "y2"), places=1,
                                   msg="a gridline must be horizontal")
            self.assertGreater(attr(line, "x2"), attr(line, "x1"),
                               "a gridline must not be vertical")
        for line in re.findall(r'<line class="s-bound"[^>]*>', svg):
            self.assertAlmostEqual(attr(line, "x1"), attr(line, "x2"), places=1,
                                   msg="the boundary must be vertical")
        self.assertRegex(self.html, r"\.s-bound\s*\{[^}]*stroke-dasharray",
                         "the boundary rule must be dashed")

    def test_every_number_on_the_page_comes_from_the_outputs(self):
        # the two figures that used to be typed into the template
        with open(os.path.join(self.tmp, "metrics.json")) as fh:
            frozen = json.load(fh)["frozen"]
        self.assertIn(f"{frozen['costs']['slippage'] * 100:.2f}%", self.html)
        self.assertIn(f"{frozen['config']['stop_atr_mult']:.0f}\u00d7ATR", self.html)

    # ---- 5. five panels behind one bar -----------------------------------
    def _panels(self):
        """The page split at every panel open tag: name -> everything inside it."""
        parts = re.split(r'<section class="panel" data-tab="([a-z]+)">', self.html)
        return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}

    def test_every_tab_has_a_label_and_a_panel(self):
        labels = re.findall(r'<label class="navlink" for="tab-([a-z]+)">', self.html)
        panels = re.findall(r'<section class="panel" data-tab="([a-z]+)">', self.html)
        self.assertEqual(labels, list(TABS), "the bar and the panels disagree")
        self.assertEqual(panels, list(TABS))

    def test_exactly_one_tab_is_selected_and_it_is_the_first(self):
        self.assertEqual(self.html.count('name="tab" id="tab-'), len(TABS))
        self.assertEqual(self.html.count(" checked>"), 1, "one tab opens, not zero and not two")
        self.assertIn('id="tab-decision" checked>', self.html)
        for name in TABS:
            self.assertIn(f'#tab-{name}:checked ~ .wrap .panel[data-tab="{name}"]',
                          self.html, f"no rule shows the {name} panel")

    def test_no_section_sits_outside_a_panel(self):
        inside = self._panels()
        self.assertEqual(list(inside), list(TABS))
        for name, body in inside.items():
            self.assertGreater(len(body), 500, f"the {name} panel is empty")
            self.assertRegex(body, r'<(section class="section"|footer|section class="hero")',
                             f"the {name} panel carries no section")
        total = sum(body.count('<section class="section">') for body in inside.values())
        self.assertEqual(total, self.html.count('<section class="section">'),
                         "a section is on the page but not in a panel")

    def test_the_page_references_nothing_outside_itself(self):
        refs = re.findall(r'(?:src|href)="([^"]*)"', self.html)
        self.assertTrue(refs, "the page has no references at all, which cannot be right")
        for ref in refs:
            self.assertTrue(
                ref.startswith("data:") or ref.startswith("mailto:") or ref.startswith("#"),
                f"the page points at {ref!r}, so it would break outside its own folder")

    # ---- 6. the type, split for the motion -------------------------------
    def test_a_split_heading_still_reads_as_its_heading(self):
        headings = [html.unescape(re.sub(r"<[^>]+>", "", body))
                    for body in re.findall(r'<h2 class="split">(.*?)</h2>', self.html, re.S)]
        self.assertEqual(headings, [
            "The last seven sessions",
            "Every signal, accounted for",
            "What each gate killed",
            "The five gates",
            "What the vetoes are worth",
            "Headline numbers",
            "Return by year",
            "Results against the targets we set",
            "Risk",
            "What we left out, and why",
        ], "a heading lost or gained characters on its way into spans")

    def test_the_split_never_cuts_a_word_or_a_number(self):
        spans = [html.unescape(t) for t in
                 re.findall(r'<span class="ch" style="--i:\d+">([^<]*)</span>', self.html)]
        self.assertGreater(len(spans), 100, "the headings are not split at all")
        for ch in spans:
            self.assertEqual(len(ch), 1, f"a span holds {ch!r} rather than one character")
            self.assertFalse(ch.isdigit(),
                             f"the digit {ch!r} was split out of its number")

    def test_each_section_moves_its_own_way(self):
        css = block(self.html, r"<style>(.*?)</style>")
        expected = {
            ".rows--log .row": "from-left",           # a log is read in order, from the left
            ".rows--gates .row": "drop",              # gates descend into place
            ".rows--kv5 .row": "from-right",          # the vetoes, weight on the right
            ".rows--years .row": "wipe-x",            # a ledger line opens from its left edge
            ".rows--kv3 .row": "wipe-y",              # targets unroll from the top
            ".strip:not(.strip--3) > .cellcard": "land",
            ".strip--3 > .cellcard": "land",
        }
        for sel, name in expected.items():
            m = re.search(re.escape(sel) + r"\s*\{\s*animation-name:\s*([a-z-]+)", css)
            self.assertIsNotNone(m, f"{sel} has no move of its own")
            self.assertEqual(m.group(1), name,
                             f"{sel} moves as {m.group(1)}, not {name}")
        self.assertRegex(css,
                         r'\.panel\[data-tab="signals"\] \.stats > \.stat:nth-child\(even\)'
                         r'\s*\{\s*animation-name:\s*from-right',
                         "the signal cards do not fan from alternating sides")
        self.assertRegex(css,
                         r'\.panel\[data-tab="results"\] \.stats > \.stat'
                         r'\s*\{\s*animation-name:\s*none',
                         "the headline cards move as well as their numbers")

    # ---- 7. the motion, and the fact that it can be absent ---------------
    def test_the_motion_is_css_only(self):
        self.assertNotIn("<script", self.html.lower(), "the page carries javascript")
        self.assertNotIn("javascript:", self.html.lower(), "a link carries javascript")

    def test_every_animation_is_guarded(self):
        self.assertIn("@supports (animation-timeline: view())", self.html,
                      "the scroll animations are not behind a support check")
        self.assertIn("@media (prefers-reduced-motion: no-preference)", self.html,
                      "the load animations are not behind a motion preference")
        self.assertIn("@media (prefers-reduced-motion: reduce)", self.html,
                      "there is no reduced-motion block")

    def test_nothing_is_hidden_outside_a_motion_guard(self):
        css = block(self.html, r"<style>(.*?)</style>")
        self.assertTrue(css, "the page has no stylesheet")
        rest = drop_block(drop_block(css, "animation-timeline: view()"),
                          "prefers-reduced-motion: no-preference")
        rest = drop_block(rest, "@keyframes")          # definitions, not applied styles
        hidden = [sel.strip() for sel, body in rules(rest)
                  if re.search(r"opacity:\s*0(\.\d+)?\s*(;|$)", body)
                  and "tabin" not in sel]
        self.assertEqual(hidden, [],
                         f"these selectors hide their content without any animation: {hidden}")

    def test_reduced_motion_turns_everything_off(self):
        css = block(self.html, r"<style>(.*?)</style>")
        reduce_block = drop_block(css, "@media (prefers-reduced-motion: reduce)")
        self.assertNotEqual(reduce_block, css, "there is no reduced-motion block")
        start = css.index("@media (prefers-reduced-motion: reduce)")
        body = css[start:start + 200]
        self.assertRegex(body, r"animation:\s*none\s*!important",
                         "reduced motion does not stop the animations")
        self.assertRegex(body, r"transition:\s*none\s*!important",
                         "reduced motion does not stop the transitions")

    # ---- 5. the writer ---------------------------------------------------
    def test_write_writes_the_page(self):
        out = os.path.join(self.tmp, "dashboard.html")
        self.assertEqual(write(self.tmp, path=out), out)
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("</body></html>", text)
        self.assertIn(f">{self.is_m['taken']}<", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
