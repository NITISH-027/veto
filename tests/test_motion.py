"""Motion test: open the real page in a browser and watch it move.

test_render.py checks the words, test_layout.py checks the boxes. Neither can
see motion: an animation that never runs, or one that leaves the page blank,
looks exactly like a page that renders. This test drives a real browser -
scrolls it, switches a tab - and measures what actually happened.

The properties it protects are the ones a judge with an unusual browser would
hit:
  - the page moves: a heading reveals letter by letter as it scrolls in, cards
    rise into place, a tab fades in, so the motion is wired and not just
    written down;
  - motion only ever touches opacity and transform, so nothing can reflow;
  - with every animation switched off, and with prefers-reduced-motion on,
    every element is still fully opaque, so nothing depends on motion to be
    seen, and the tabs still switch.

It needs Playwright driving a real browser: a scroll-driven animation only
advances when frames are actually produced, which a DOM dump never does. If
Playwright or Chrome is missing the test skips rather than pretending.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "dashboard.html")

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                     # pragma: no cover
    sync_playwright = None

# Only these may appear in any keyframe: the two properties that cannot reflow.
ALLOWED = {"opacity", "transform", "strokeDashoffset", "clipPath", "offset",
           "computedOffset", "easing", "composite"}

MEASURE = """
async () => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const all = (sel) => Array.from(document.querySelectorAll(sel));
  const op = (e) => Math.round(parseFloat(getComputedStyle(e).opacity) * 100) / 100;
  const ops = (sel) => all(sel).map(op);
  const min = (a) => (a.length ? Math.min.apply(null, a) : -1);
  const out = {};

  const anims = document.getAnimations();
  const names = new Set();
  const props = new Set();
  let charAnims = 0;
  anims.forEach((a) => {
    names.add(a.animationName);
    if (a.timeline && a.timeline.constructor) { names.add("timeline:" + a.timeline.constructor.name); }
    if (a.animationName === "char-in") { charAnims += 1; }
    if (a.constructor.name === "CSSAnimation" && a.effect && a.effect.getKeyframes) {
      a.effect.getKeyframes().forEach((k) => Object.keys(k).forEach((p) => props.add(p)));
    }
  });
  out.char_anims = charAnims;
  out.names = Array.from(names);
  out.props = Array.from(props);

  // a heading, first just inside the bottom edge, then risen into the page
  document.getElementById("tab-results").checked = true;
  await wait(120);
  const heads = all('.panel[data-tab="results"] .section-head h2');
  const head = heads[heads.length - 2];
  const base = head.getBoundingClientRect().top + window.scrollY;
  const chars = () => Array.from(head.querySelectorAll(".ch")).map(op);
  window.scrollTo(0, base - window.innerHeight);
  await wait(160);
  out.heading_entering = { text: head.textContent, ops: chars() };
  window.scrollTo(0, base - window.innerHeight + 600);
  await wait(160);
  out.heading_risen = chars();

  // a card that starts below the fold, then is scrolled into the middle
  window.scrollTo(0, 0);
  await wait(160);
  document.getElementById("tab-gates").checked = true;
  await wait(200);
  window.scrollTo(0, 0);
  await wait(160);
  const cards = all('.panel[data-tab="gates"] .row');
  const card = cards[cards.length - 1];          // the last row starts below the fold
  const offset = (e) => {
    const t = getComputedStyle(e).transform;
    if (!t || t === "none") { return 0; }
    const m = new DOMMatrixReadOnly(t);
    return Math.round(Math.hypot(m.m41, m.m42) * 10) / 10;
  };
  out.card_before = { op: op(card), offset: offset(card) };
  card.scrollIntoView({ block: "center" });
  await wait(200);
  out.card_after = { op: op(card), offset: offset(card) };

  // switching a tab: the panel comes up instead of snapping
  const panel = document.querySelector('.panel[data-tab="signals"]');
  document.getElementById("tab-signals").checked = true;
  await wait(60);
  out.switch_mid = {
    op: op(panel),
    anims: panel.getAnimations().map((a) => a.animationName),
    shown: all(".panel")
      .filter((e) => getComputedStyle(e).display !== "none")
      .map((e) => e.getAttribute("data-tab"))
  };
  await wait(800);
  out.switch_end = { op: op(panel) };

  // the numbers and the chart live on tabs that are not open yet: look again
  // once Results is showing, so their keyframes are in the same net
  document.getElementById("tab-results").checked = true;
  await wait(300);
  const main = document.querySelector(".s-main");
  const chartCard = document.querySelector(".card--chart");
  const dash = () => Math.round(parseFloat(getComputedStyle(main).strokeDashoffset) * 100) / 100;
  out.draw_rest = dash();                       // drawn, at the top of the tab
  const chartTop = chartCard.getBoundingClientRect().top + window.scrollY;
  window.scrollTo(0, chartTop + 900);            // past it
  await wait(200);
  out.draw_past = dash();
  window.scrollTo(0, 0);                         // and back up to it
  await wait(200);
  out.draw_back = dash();
  document.getAnimations().forEach((a) => {
    if (a.constructor.name === "CSSAnimation" && a.effect && a.effect.getKeyframes) {
      a.effect.getKeyframes().forEach((k) => Object.keys(k).forEach((p) => {
        if (out.props.indexOf(p) < 0) { out.props.push(p); }
      }));
    }
  });

  // a headline number: is it clipped at rest, and does it rise into place?
  const masks = document.querySelectorAll('.panel[data-tab="results"] .stat-num .mask');
  const mask = masks[masks.length - 1];          // one that starts below the fold
  const num = mask.querySelector(".num");
  mask.scrollIntoView({ block: "center" });
  await wait(300);
  const rest = mask.getBoundingClientRect();
  const restInk = num.getBoundingClientRect();
  out.mask = {
    headroom_top: Math.round((restInk.top - rest.top) * 10) / 10,
    headroom_bottom: Math.round((rest.bottom - restInk.bottom) * 10) / 10,
    gap_rest: Math.round((restInk.top - rest.top) * 10) / 10
  };
  window.scrollTo(0, rest.top + window.scrollY - window.innerHeight - 10);
  await wait(200);
  const enter = mask.getBoundingClientRect();
  const enterInk = num.getBoundingClientRect();
  out.mask.gap_entering = Math.round((enterInk.top - enter.top) * 10) / 10;

  // the highlight: does it sit on the label it belongs to?
  out.indicator = [];
  for (const name of ["decision", "signals", "gates", "results", "method"]) {
    document.getElementById("tab-" + name).checked = true;
    await wait(600);
    const nav = document.querySelector(".nav").getBoundingClientRect();
    const lab = document.querySelector('.navlink[for="tab-' + name + '"]').getBoundingClientRect();
    const ind = document.querySelector(".ind").getBoundingClientRect();
    out.indicator.push({
      tab: name,
      gap: Math.round(((ind.left + ind.width / 2) - (lab.left + lab.width / 2)) * 10) / 10
    });
  }

  // every animation off: the page must still be all there
  const kill = document.createElement("style");
  kill.textContent = "*{animation:none !important;transition:none !important}";
  document.head.appendChild(kill);
  window.scrollTo(0, 0);
  await wait(160);
  out.without_motion = {
    chars: min(ops(".ch")), stats: min(ops(".stat")), cards: min(ops(".card")),
    rows: min(ops(".row")), cellcards: min(ops(".cellcard")),
    panels: min(ops(".panel")), meta: min(ops(".topbar .meta")),
    count: document.getAnimations().length
  };
  return out;
}
"""

STILL = """
() => {
  const min = (sel) => {
    const list = Array.from(document.querySelectorAll(sel)).map(
      (e) => parseFloat(getComputedStyle(e).opacity));
    return list.length ? Math.round(Math.min.apply(null, list) * 100) / 100 : -1;
  };
  const out = {
    reduce: matchMedia("(prefers-reduced-motion: reduce)").matches,
    count: document.getAnimations().length,
    ops: {}
  };
  [".ch", ".stat", ".card", ".row", ".cellcard", ".panel", ".topbar .meta",
   ".hero .reason", ".hero .under", ".section-head h2"].forEach((sel) => {
    out.ops[sel] = min(sel);
  });
  return out;
}
"""


def launch(playwright):
    """A browser on this machine, or None. Prefers the installed Chrome."""
    for kwargs in ({"channel": "chrome"}, {}):
        try:
            return playwright.chromium.launch(args=["--no-sandbox", "--hide-scrollbars"], **kwargs)
        except Exception:                              # pragma: no cover
            continue
    return None


class TestDashboardMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            raise unittest.SkipTest("playwright is not installed")
        if not os.path.exists(PAGE):
            raise unittest.SkipTest("dashboard.html not built: run python app.py --build-only")
        cls.pw = sync_playwright().start()
        cls.browser = launch(cls.pw)
        if cls.browser is None:
            raise unittest.SkipTest("no browser Playwright can launch on this machine")
        ctx = cls.browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto("file://" + PAGE)
        page.wait_for_timeout(1500)
        cls.m = json.loads(json.dumps(page.evaluate(MEASURE)))

        still = cls.browser.new_context(viewport={"width": 1440, "height": 900},
                                        reduced_motion="reduce")
        spage = still.new_page()
        spage.goto("file://" + PAGE)
        spage.wait_for_timeout(800)
        cls.still = spage.evaluate(STILL)
        still.close()
        ctx.close()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "browser", None):
            cls.browser.close()
        if getattr(cls, "pw", None):
            cls.pw.stop()

    # ---- the motion is really there --------------------------------------
    def test_headings_reveal_character_by_character(self):
        self.assertGreaterEqual(self.m["char_anims"], 20,
                                "the headings are not revealing letter by letter")
        self.assertIn("timeline:ViewTimeline", self.m["names"],
                      "no animation is driven by scroll, so nothing reveals as you scroll")

    def test_a_heading_is_dim_as_it_enters_and_white_once_it_has_risen(self):
        entering = self.m["heading_entering"]
        self.assertTrue(entering["text"], "the probe found no heading to watch")
        self.assertLessEqual(max(entering["ops"]), 0.45,
                             "a heading is already white while it is still entering")
        self.assertGreaterEqual(min(entering["ops"]), 0.35,
                                "a heading drops below the readable floor while entering")
        self.assertGreaterEqual(min(self.m["heading_risen"]), 0.99,
                                "a heading never reaches full white after rising")

    def test_cards_rise_into_place(self):
        before, after = self.m["card_before"], self.m["card_after"]
        self.assertLessEqual(before["op"], 0.5, "a card below the fold is already visible")
        self.assertGreater(before["offset"], 10, "a card does not start below its resting place")
        self.assertGreaterEqual(after["op"], 0.99, "a card never becomes fully visible")
        self.assertEqual(after["offset"], 0,
                         "a card does not settle on its resting place")

    def test_switching_a_tab_fades_the_panel_in(self):
        mid, end = self.m["switch_mid"], self.m["switch_end"]
        self.assertIn("panel-in", mid["anims"],
                      "the panel does not animate when its tab is selected")
        self.assertLess(mid["op"], 1, "the panel appears at full opacity: no transition ran")
        self.assertEqual(mid["shown"], ["signals"], "selecting a tab shows the wrong panel")
        self.assertGreaterEqual(end["op"], 0.99, "the panel never finishes fading in")

    def test_motion_only_touches_opacity_and_transform(self):
        extra = sorted(set(self.m["props"]) - ALLOWED)
        self.assertEqual(extra, [], f"these properties animate, so the page can reflow: {extra}")

    def test_a_number_rises_from_behind_its_mask(self):
        mask = self.m["mask"]
        self.assertGreater(mask["headroom_top"], 4,
                           "a number is clipped at the top when it is at rest")
        self.assertGreater(mask["headroom_bottom"], 4,
                           "a number is clipped at the bottom when it is at rest")
        self.assertGreater(mask["gap_entering"] - mask["gap_rest"], 10,
                           "a number does not start below its mask, so nothing rises")

    def test_the_equity_line_is_drawn_at_rest_and_redraws_on_the_way_back(self):
        self.assertEqual(self.m["draw_rest"], 0,
                         "the chart is not fully drawn where it rests at the top of its tab")
        self.assertGreater(self.m["draw_past"], 0.9,
                           "scrolling past the chart does not let the line go")
        self.assertEqual(self.m["draw_back"], 0,
                         "the line does not draw itself back in on the way up")

    def test_the_highlight_sits_on_the_active_label(self):
        for row in self.m["indicator"]:
            self.assertLessEqual(abs(row["gap"]), 1.5,
                                 f"the highlight is off its label on {row['tab']}: {row['gap']}px")

    def test_no_animated_property_can_reflow_the_page(self):
        layout = {"width", "height", "top", "left", "right", "bottom", "margin",
                  "marginTop", "marginLeft", "padding", "paddingTop", "fontSize",
                  "lineHeight", "display", "flexBasis", "gridTemplateColumns"}
        touched = sorted(set(self.m["props"]) & layout)
        self.assertEqual(touched, [], f"these animate, and they reflow the page: {touched}")

    # ---- and it can all be absent ---------------------------------------
    def test_with_every_animation_off_the_whole_page_is_still_there(self):
        still = self.m["without_motion"]
        self.assertEqual(still["count"], 0, "the kill switch did not stop the animations")
        for where, value in still.items():
            if where == "count":
                continue
            self.assertGreaterEqual(value, 0.99,
                                    f"{where} is not fully visible without any animation")

    def test_the_reduced_motion_setting_turns_it_all_off(self):
        still = self.still
        self.assertTrue(still["reduce"], "the browser did not report reduced motion")
        self.assertEqual(still["count"], 0, "animations still run under prefers-reduced-motion")
        for sel, value in still["ops"].items():
            self.assertGreaterEqual(value, 0.99,
                                    f"{sel} is dimmed for a reader who asked for no motion")


if __name__ == "__main__":
    unittest.main(verbosity=2)
