"""Layout test: load the real dashboard in a headless browser and measure it.

test_render.py checks that the page says the right things. It cannot catch a CSS
break, because a broken page still parses. This test loads dashboard.html in
headless Chrome at 1440, the width the design is locked to, measures the boxes
the browser actually laid out, and fails if the verdict, the gate table, the
signal grid, the chart, the risk strip or the session log is missing or
collapsed, or if anything is pushed outside the viewport horizontally. The page
bleeds nothing past the edge, so the overflow check is the one that matters
most here.

No browser, no test: if none is installed the test skips rather than pretending.
Chrome is preinstalled on GitHub's ubuntu runners and on the machine this was
built on, so in practice it runs.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
              "chrome", "msedge")

TABS = ("decision", "signals", "gates", "results", "method")

PROBE = """
<script>
(function () {
  var vw = window.innerWidth;
  function panels() {
    return Array.prototype.slice.call(document.querySelectorAll(".panel"));
  }
  function outside() {
    var over = [];
    document.querySelectorAll("body *").forEach(function (e) {
      var r = e.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) { return; }
      if (r.right > vw + 1 || r.left < -1) {
        over.push((e.className || e.tagName) + " right=" + Math.round(r.right));
      }
    });
    return over;
  }
  var radios = Array.prototype.slice.call(document.querySelectorAll('input[name="tab"]'));
  var tabs = radios.map(function (r) {
    r.checked = true;
    var name = r.id.replace(/^tab-/, "");
    var shown = panels().filter(function (p) {
      return getComputedStyle(p).display !== "none";
    }).map(function (p) { return p.getAttribute("data-tab"); });
    var panel = document.querySelector('.panel[data-tab="' + name + '"]');
    var over = outside();
    return {
      tab: name,
      shown: shown,
      panel_h: panel ? Math.round(panel.getBoundingClientRect().height) : 0,
      scroll_w: document.documentElement.scrollWidth,
      overflow_count: over.length,
      overflow: over.slice(0, 6)
    };
  });
  function box(sel) {
    var e = document.querySelector(sel);
    if (!e) { return null; }
    var p = e.closest(".panel");
    if (p) {
      var r = document.getElementById("tab-" + p.getAttribute("data-tab"));
      if (r) { r.checked = true; }
    }
    var b = e.getBoundingClientRect();
    return {w: Math.round(b.width), h: Math.round(b.height)};
  }
  var out = {
    vw: vw,
    verdict: box("h1.verdict"),
    gates: box(".gates"),
    stats: box(".stats"),
    chart: box(".chart svg"),
    strip: box(".strip"),
    log: box(".rows--log"),
    tabs: tabs,
    scroll_w: document.documentElement.scrollWidth
  };
  document.body.setAttribute("data-veto-layout", JSON.stringify(out));
})();
</script>
"""


def find_browser():
    for name in CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    return None


class TestDashboardLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = find_browser()
        if cls.browser is None:
            raise unittest.SkipTest("no headless browser on this machine")
        page = os.path.join(ROOT, "dashboard.html")
        if not os.path.exists(page):
            raise unittest.SkipTest("dashboard.html not built: run python app.py --build-only")
        with open(page, encoding="utf-8") as fh:
            html = fh.read()
        if "</body>" not in html:
            raise AssertionError("dashboard.html has no closing body tag")
        cls.tmp = tempfile.mkdtemp()
        cls.page = os.path.join(cls.tmp, "probe.html")
        with open(cls.page, "w", encoding="utf-8") as fh:
            fh.write(html.replace("</body>", PROBE + "</body>", 1))
        proc = subprocess.run(
            [cls.browser, "--headless", "--disable-gpu", "--no-sandbox",
             "--hide-scrollbars", "--window-size=1440,900",
             "--virtual-time-budget=4000", "--dump-dom", "file://" + cls.page],
            capture_output=True, text=True, timeout=120)
        cls.dom = proc.stdout
        if not cls.dom:
            raise unittest.SkipTest(f"browser produced no DOM: {proc.stderr[:200]}")
        m = re.search(r'data-veto-layout="(.*?)"', cls.dom, re.S)
        if not m:
            raise AssertionError("the probe script did not run: no layout attribute in the DOM")
        cls.box = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "tmp", None):
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_browser_laid_the_page_out_at_its_design_width(self):
        self.assertEqual(self.box["vw"], 1440)

    def test_nothing_is_pushed_outside_the_viewport_on_any_tab(self):
        for tab in self.box["tabs"]:
            self.assertEqual(tab["overflow_count"], 0,
                             f"elements outside the viewport on {tab['tab']}: {tab['overflow']}")

    def test_no_tab_scrolls_sideways(self):
        for tab in self.box["tabs"]:
            self.assertLessEqual(tab["scroll_w"], self.box["vw"] + 1,
                                 f"the {tab['tab']} tab is wider than the viewport")

    def test_every_tab_shows_one_panel_and_lays_it_out(self):
        self.assertEqual([t["tab"] for t in self.box["tabs"]], list(TABS))
        for tab in self.box["tabs"]:
            self.assertEqual(tab["shown"], [tab["tab"]],
                             f"selecting {tab['tab']} shows {tab['shown']}")
            self.assertGreater(tab["panel_h"], 200,
                               f"the {tab['tab']} panel collapsed: {tab['panel_h']}px")

    def test_the_verdict_is_laid_out(self):
        verdict = self.box["verdict"]
        self.assertIsNotNone(verdict, "the verdict is missing")
        self.assertGreater(verdict["w"], 100, f"the verdict collapsed: {verdict}")
        self.assertGreater(verdict["h"], 40, f"the verdict collapsed: {verdict}")

    def test_the_gate_table_is_laid_out(self):
        gates = self.box["gates"]
        self.assertIsNotNone(gates, "the gate table is missing")
        self.assertGreater(gates["w"], 300, f"the gate table collapsed: {gates}")
        self.assertGreater(gates["h"], 200, f"the gate table collapsed: {gates}")

    def test_the_signal_grid_is_laid_out(self):
        stats = self.box["stats"]
        self.assertIsNotNone(stats, "the signal grid is missing")
        self.assertGreater(stats["w"], 300, f"the signal grid collapsed: {stats}")
        self.assertGreater(stats["h"], 200, f"the signal grid collapsed: {stats}")

    def test_the_chart_is_laid_out(self):
        chart = self.box["chart"]
        self.assertIsNotNone(chart, "the chart is missing")
        self.assertGreater(chart["w"], 300, f"the chart collapsed: {chart}")
        self.assertGreater(chart["h"], 100, f"the chart collapsed: {chart}")

    def test_the_risk_strip_is_laid_out(self):
        strip = self.box["strip"]
        self.assertIsNotNone(strip, "the risk strip is missing")
        self.assertGreater(strip["h"], 100, f"the risk strip collapsed: {strip}")

    def test_the_session_log_is_laid_out(self):
        log = self.box["log"]
        self.assertIsNotNone(log, "the session log is missing")
        self.assertGreater(log["h"], 200, f"the session log collapsed: {log}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
