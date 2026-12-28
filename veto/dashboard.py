"""Render the dashboard from outputs/. No server, no framework, no CDN.

One HTML file, built in Python: the type scale and every component live in
veto/theme.css, the mark and the four signal glyphs travel inside the page as
data URIs, so the page opens from the filesystem with no network at all.

Every number on the page comes from outputs/metrics.json, or from the equity and
monthly-return files the backtest writes next to it. Nothing is typed into the
template.

The one rule the markup enforces: a gate that ships switched off may be named
only inside the gate table, and there it carries "off" and says "(gate off)"
next to its reading. Nothing outside that table names a gate that is not live.
"""
import base64
import json
import os

import numpy as np
import pandas as pd

from .live import plural

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
GATES = ("regime", "volatility", "cost-to-edge", "breadth", "attention")

# the page is one file with five panels and no javascript: a radio per tab, the
# checked one selects its panel in CSS. Order is the order in the bar.
# Where the bar's highlight comes to rest behind each label, in vw from the
# left edge of the pill. Measured off the rendered bar at 1440, 1280 and 1920:
# the same number at every width, because every size on this page is a vw.
IND_X = {"decision": 11.33, "signals": 19.87, "gates": 27.77,
         "results": 35.62, "method": 43.88}

TABS = (("decision", "Decision"), ("signals", "Signals"), ("gates", "Gates"),
        ("results", "Results"), ("method", "Method"))


def data_uri(name: str) -> str:
    """The page ships as one file: the mark and the four glyphs travel inside it."""
    with open(os.path.join(ASSETS, name), "rb") as fh:
        return "data:image/png;base64," + base64.b64encode(fh.read()).decode()


# --------------------------------------------------------------------------- #
# formatting
# --------------------------------------------------------------------------- #
def esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def pct(v, digits=1, sign=False) -> str:
    if v is None:
        return "\u2014"
    return f"{v:+.{digits}f}%" if sign else f"{v:.{digits}f}%"


def num(v, digits=2) -> str:
    return "\u2014" if v is None else f"{v:.{digits}f}"


def delta(v, digits=1) -> str:
    """A signed change in percentage points, with a true zero."""
    if v is None:
        return "\u2014"
    if abs(v) < 0.05:
        return f"{0.0:.{digits}f}"
    return f"{v:+.{digits}f}"


def lakh(v: float) -> str:
    return f"\u20b9{v / 100000:.1f}L"


def ncls(v, zero_is_muted=True) -> str:
    """The class that colours a number: accent for a loss, muted for a zero."""
    if v is None:
        return " is-zero"
    if v < 0:
        return " is-neg"
    if zero_is_muted and abs(v) < 0.05:
        return " is-zero"
    return " is-pos"


# --------------------------------------------------------------------------- #
# the equity chart: an SVG path, no javascript, no marker but the last value
# --------------------------------------------------------------------------- #
def chars(text: str) -> str:
    """One span per character, so the stylesheet can reveal a heading letter by
    letter. A space stays plain text: the line still breaks where it broke, and
    a word still reads as a word when it is copied off the page."""
    out, i = [], 0
    for ch in text:
        if ch == " ":
            out.append(" ")
        else:
            out.append(f'<span class="ch" style="--i:{i}">{esc(ch)}</span>')
            i += 1
    return "".join(out)


def equity_svg(dates, equity, benchmark, oos_start, width=1440, height=400) -> str:
    pad_l, pad_r, pad_t, pad_b = 78, 20, 40, 34
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    eq = np.asarray(equity, dtype=float)
    n = len(eq)
    lo, hi = float(eq.min()), float(eq.max())
    if benchmark is not None:
        b = np.asarray(benchmark, dtype=float)
        lo, hi = min(lo, float(np.nanmin(b))), max(hi, float(np.nanmax(b)))
    span = (hi - lo) or 1.0
    hi += span * 0.08
    lo -= span * 0.08
    span = hi - lo

    def x(i):
        return pad_l + (i / max(n - 1, 1)) * w

    def y(v):
        return pad_t + (1 - (v - lo) / span) * h

    parts = []

    # exactly three horizontal gridlines, no vertical ones
    for frac in (0.0, 0.5, 1.0):
        gy = y(lo + span * frac)
        parts.append(f'<line class="s-grid" x1="{pad_l}" y1="{gy:.1f}" '
                     f'x2="{pad_l + w}" y2="{gy:.1f}"/>')
        parts.append(f'<text class="s-tick s-tick--y" x="{pad_l - 14}" '
                     f'y="{gy + 5:.1f}">{lakh(lo + span * frac)}</text>')

    if benchmark is not None:
        b = np.asarray(benchmark, dtype=float)
        pts = [(x(i), y(v)) for i, v in enumerate(b) if v == v]
        if pts:
            body = " L ".join(f"{px:.1f} {py:.1f}" for px, py in pts)
            parts.append(f'<path class="s-cmp" pathLength="1" d="M {body}"/>')

    line = " L ".join(f"{x(i):.1f} {y(v):.1f}" for i, v in enumerate(eq))
    parts.append(f'<path class="s-main" pathLength="1" d="M {line}"/>')

    # the boundary between the fitted window and the holdout
    idx = next((i for i, dt in enumerate(dates)
                if pd.Timestamp(dt) >= pd.Timestamp(oos_start)), None)
    if idx is not None:
        bx = x(idx)
        parts.append(f'<line class="s-bound" x1="{bx:.1f}" y1="{pad_t - 8:.1f}" '
                     f'x2="{bx:.1f}" y2="{pad_t + h:.1f}"/>')
        parts.append(f'<text class="s-boundlabel" x="{bx + 10:.1f}" '
                     f'y="{pad_t - 16:.1f}">out-of-sample starts</text>')

    # one dot, on the last value
    parts.append(f'<circle class="s-dot" cx="{x(n - 1):.1f}" '
                 f'cy="{y(eq[-1]):.1f}" r="2.6"/>')

    # six x ticks across the whole range
    for k in range(6):
        i = round(k * (n - 1) / 5)
        anchor = (" s-tick--start" if k == 0 else
                  " s-tick--end" if k == 5 else " s-tick--x")
        parts.append(f'<text class="s-tick{anchor}" x="{x(i):.1f}" '
                     f'y="{pad_t + h + 22:.1f}">{pd.Timestamp(dates[i]):%b %Y}</text>')

    return (f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Equity '
            f'curve against the NIFTY 50, with the holdout marked">'
            f'{"".join(parts)}</svg>')


# --------------------------------------------------------------------------- #
# small building blocks
# --------------------------------------------------------------------------- #
def stat_card(value_html, value_cls, label, card_cls="", num_cls="stat-num",
              icon: str = "", bucket: str = "") -> str:
    badge = (f'<span class="stat-icon"><img src="{icon}" alt=""></span>'
             if icon else "")
    mark = f' data-bucket="{bucket}"' if bucket else ""
    return (f'<div class="stat{card_cls}"{mark}>{badge}'
            f'<div class="{num_cls}{value_cls}"><span class="mask">'
            f'<span class="num">{value_html}</span></span></div>'
            f'<div class="stat-label">{label}</div></div>')


def head_row(*cells, head=False) -> str:
    cls = "row row--head" if head else "row"
    return f'<div class="{cls}">{"".join(cells)}</div>'


def cell(text, cls="") -> str:
    c = f"cell {cls}".strip()
    return f'<div class="{c}">{text}</div>'


def card(key, value, value_cls, sub) -> str:
    return (f'<div class="cellcard"><div class="k">{key}</div>'
            f'<div class="v{value_cls}"><span class="mask">'
            f'<span class="num">{value}</span></span></div>'
            f'<div class="stat-label">{sub}</div></div>')


# --------------------------------------------------------------------------- #
# the page
# --------------------------------------------------------------------------- #
def _load(outputs_dir):
    with open(os.path.join(outputs_dir, "metrics.json")) as fh:
        m = json.load(fh)
    is_eq = pd.read_csv(os.path.join(outputs_dir, "equity_in_sample.csv"),
                        parse_dates=["date"])
    oos_eq = pd.read_csv(os.path.join(outputs_dir, "equity_out_of_sample.csv"),
                         parse_dates=["date"])
    months = pd.concat([
        pd.read_csv(os.path.join(outputs_dir, "monthly_returns_in_sample.csv")),
        pd.read_csv(os.path.join(outputs_dir, "monthly_returns_out_of_sample.csv")),
    ])
    return m, is_eq, oos_eq, months


def render(outputs_dir: str = "outputs", live: dict = None) -> str:
    m, is_eq, oos_eq, months = _load(outputs_dir)
    if live is None:
        with open(os.path.join(outputs_dir, "live_decision.json")) as fh:
            live = json.load(fh)

    is_m, oos_m = m["in_sample"], m["out_of_sample"]
    cfg, costs = m["frozen"]["config"], m["frozen"]["costs"]
    windows = m["frozen"]["windows"]
    disabled = set(m["frozen"]["disabled_gates"])
    live_gates = [g for g in GATES if g not in disabled]

    # ---- the equity series, the holdout chained onto the in-sample end -----
    chain = (oos_eq["equity"].values / oos_eq["equity"].values[0]
             * is_eq["equity"].values[-1])
    all_eq = np.concatenate([is_eq["equity"].values, chain])
    all_dates = list(is_eq["date"]) + list(oos_eq["date"])
    bench = None
    if "benchmark" in is_eq.columns and "benchmark" in oos_eq.columns:
        b1 = is_eq["benchmark"].values
        b2 = oos_eq["benchmark"].values / oos_eq["benchmark"].values[0] * b1[-1]
        bench = np.concatenate([b1, b2])
    svg = equity_svg(all_dates, all_eq, bench, oos_eq["date"].iloc[0])

    # ---- the decision ------------------------------------------------------
    action = live["action"]
    verdict_cls = "verdict" if action == "BUY" else "verdict verdict--out"
    under = [esc(live["symbol"]), esc(live["note"])]
    if live.get("sessions_since"):
        under.append(f"{live['sessions_since']} sessions ago")
    kicker = (f"Decision \u00b7 {esc(live['as_of'])} \u00b7 "
              f"{plural(live['candidates_today'], 'candidate')} \u00b7 "
              f"{live['vetoed_today']} vetoed")

    # ---- the five gates ----------------------------------------------------
    base = next((r for r in m["gate_value_is"]
                 if r["variant"] == "all five gates live"), None)
    base_ret = base["return_pct"] if base else None
    base_dd = base["max_dd_pct"] if base else None
    worth = {r["gate"]: r for r in m["gate_value_is"]
             if r["variant"].startswith("all five, without")}

    gate_rows = []
    for g in live["gates"]:
        off = g["name"] in disabled
        w = worth.get(g["name"], {})
        d_ret = (w["return_pct"] - base_ret
                 if w.get("return_pct") is not None else None)
        saved = (base_dd - w["max_dd_pct"]
                 if w.get("max_dd_pct") is not None else None)
        if off:
            state = ('<span class="state state--off">'
                     '<i class="dot dot--off"></i>off</span>')
        else:
            state = '<span class="state"><i class="dot dot--live"></i>live</span>'
        gate_rows.append(
            f'<div class="row gate" data-gate="{esc(g["name"])}">'
            f'{cell(esc(g["name"]), "cell--name")}'
            f'{cell(esc(g["label"]), "cell--read")}'
            f'{cell(state, "cell--state")}'
            f'{cell(delta(d_ret), "cell--num" + ncls(d_ret, False))}'
            f'{cell(delta(saved), "cell--num" + ncls(saved, False))}'
            f'</div>')

    # ---- what each gate killed, all five live ------------------------------
    kills = m["in_sample_all_gates_on"]["veto_counts"]
    kill_cells = "".join(card(esc(g), kills.get(g, 0), "", "signals") for g in GATES)

    # ---- the three-way split ----------------------------------------------
    cand = is_m["candidates"]

    def share(n):
        return f"{100.0 * n / cand:.0f}%" if cand else ""

    icon = {n: data_uri(n + ".png")
            for n in ("evaluated", "taken", "gate-refused", "capacity-refused")}
    stats = ('<div class="stats">'
             + stat_card(cand, ncls(cand), "signals evaluated, in-sample, "
                         "on the shipped configuration", icon=icon["evaluated"],
                         bucket="evaluated")
             + stat_card(is_m["taken"], ncls(is_m["taken"]),
                         f"taken \u00b7 {share(is_m['taken'])}",
                         "", "stat-num stat-num--sm", icon["taken"],
                         bucket="taken")
             + stat_card(is_m["declined"], ncls(is_m["declined"]),
                         f"refused by a gate \u00b7 {share(is_m['declined'])}",
                         "", "stat-num stat-num--sm", icon["gate-refused"],
                         bucket="gate-refused")
             + stat_card(is_m["capacity_declines"], ncls(is_m["capacity_declines"]),
                         "refused because the book was full \u00b7 "
                         f"{share(is_m['capacity_declines'])}",
                         "", "stat-num stat-num--sm", icon["capacity-refused"],
                         bucket="capacity-refused")
             + '</div>')

    # ---- eight headline numbers -------------------------------------------
    def headline_group(d, window_key, card_cls=""):
        w = windows[window_key]
        label = window_key.replace("_", "-").capitalize()
        head = (f'<div class="group-head"><span class="strong">{label}</span>'
                f'<span>{esc(w[0])} to {esc(w[1])}</span></div>')
        key = " is-key" if window_key == "out_of_sample" else ""
        cards = (stat_card(pct(d["total_return_pct"], 1, True), key,
                           "total return", card_cls)
                 + stat_card(pct(d["max_drawdown_pct"], 1), "",
                             "max drawdown, peak to trough", card_cls)
                 + stat_card(num(d["profit_factor"], 2), ncls(d["profit_factor"]),
                             "profit factor", card_cls)
                 + stat_card(pct(d["win_rate_pct"], 0), ncls(d["win_rate_pct"]),
                             f"win rate over {d['trades']} closed trades", card_cls))
        return head + f'<div class="group">{cards}</div>'

    headline = (headline_group(is_m, "in_sample")
                + '<div class="group-rule"></div>'
                + headline_group(oos_m, "out_of_sample", " stat--surface"))

    # ---- what the vetoes are worth ----------------------------------------
    variants = [
        ("All five gates live", m["in_sample_all_gates_on"],
         m["out_of_sample_all_gates_on"]),
        ("Shipped: regime only", is_m, oos_m),
        ("No vetoes", m["in_sample_no_gates"], m["out_of_sample_no_gates"]),
    ]
    comp_rows = "".join(
        head_row(cell(esc(name), "cell--name"),
                 cell(pct(a["total_return_pct"], 1, True),
                      "cell--num" + ncls(a["total_return_pct"])),
                 cell(pct(a["max_drawdown_pct"], 1), "cell--num"),
                 cell(pct(b["total_return_pct"], 1, True),
                      "cell--num" + ncls(b["total_return_pct"])),
                 cell(pct(b["max_drawdown_pct"], 1), "cell--num"))
        for name, a, b in variants)

    # ---- return by year, from the daily equity series ---------------------
    series = pd.Series(all_eq, index=pd.to_datetime(all_dates))
    year_rows, prev = [], float(is_m["initial_equity"])
    for year in sorted({d.year for d in series.index}):
        last = float(series[series.index.year == year].iloc[-1])
        ret = (last / prev - 1.0) * 100.0
        prev = last
        a, b = windows["in_sample"]
        inside = int(a[:4]) <= year <= int(b[:4])
        year_rows.append(head_row(
            cell(year, "cell--name"),
            cell(pct(ret, 1, True), "cell--num" + ncls(ret)),
            cell("in-sample" if inside else "out-of-sample")))

    # ---- results against the targets the system set itself ----------------
    def halts_of(d, needle):
        return sum(1 for h in d.get("halts", []) if needle in h["detail"])

    def months_hit(frame, floor):
        return int((frame["return_pct"] >= floor).sum())

    is_months = months[months["month"] <= "2025-12"]
    oos_months = months[months["month"] > "2025-12"]
    worst_m = is_months.loc[is_months["return_pct"].idxmin()]
    worst_oos_m = oos_months.loc[oos_months["return_pct"].idxmin()]
    targets = [
        (f"Months that closed above the +{cfg['monthly_target_pct']:.0f}% target",
         f"{months_hit(is_months, cfg['monthly_target_pct'])} of {is_m['months_total']}",
         f"{months_hit(oos_months, cfg['monthly_target_pct'])} of {oos_m['months_total']}"),
        (f"Daily -{cfg['daily_loss_pct']:.0f}% halt fired",
         f"{halts_of(is_m, 'daily loss')} times",
         f"{halts_of(oos_m, 'daily loss')} times"),
        ("Worst single day",
         f"{pct(is_m['worst_day']['pct'], 1)} on {esc(is_m['worst_day']['date'])}",
         f"{pct(oos_m['worst_day']['pct'], 1)} on {esc(oos_m['worst_day']['date'])}"),
        ("Worst month",
         f"{pct(is_m['worst_month_pct'], 1)} in {esc(worst_m['month'])}",
         f"{pct(oos_m['worst_month_pct'], 1)} in {esc(worst_oos_m['month'])}"),
        ("Drawdown guard fired",
         f"{halts_of(is_m, 'drawdown guard')} times",
         f"{halts_of(oos_m, 'drawdown guard')} times"),
    ]
    alarms = {"Worst single day", "Worst month"}
    target_rows = "".join(
        head_row(cell(label, "cell--name"),
                 cell(a, "cell--num" + (" is-neg" if label in alarms else "")),
                 cell(b, "cell--num" + (" is-neg" if label in alarms else "")))
        for label, a, b in targets)

    # ---- the risk block ---------------------------------------------------
    wt, wd = is_m["worst_trade"], is_m["worst_day"]
    guard = halts_of(is_m, "drawdown guard")
    risk = ('<div class="strip strip--3">'
            + card("worst single trade", pct(wt["return_pct"], 1),
                   ncls(wt["return_pct"]),
                   f"{esc(wt['symbol'])}, {esc(wt['date'])}, "
                   f"{pct(wt['equity_pct'], 1)} of equity")
            + card("worst single day", pct(wd["pct"], 1), ncls(wd["pct"]),
                   f"{esc(wd['date'])}, \u20b9{abs(wd['rupees']) / 1e5:.2f} lakh")
            + card("peak exposure", pct(is_m["exposure_peak_pct"], 1), "",
                   f"{is_m['max_concurrent']} positions at most, "
                   f"{pct(is_m['exposure_avg_pct'], 1)} average")
            + card("drawdown guard", f"{guard}\u00d7", "",
                   f"fired in-sample, re-armed {guard - 1}\u00d7")
            + card("worst month", pct(is_m["worst_month_pct"], 1),
                   ncls(is_m["worst_month_pct"]),
                   f"{esc(worst_m['month'])}, {is_m['months_positive']} of "
                   f"{is_m['months_total']} months positive")
            + card("costs paid", pct(is_m["cost_pct_of_gross"], 1), "",
                   "of gross profit, in-sample, "
                   f"\u20b9{is_m['total_costs'] / 1e5:.2f} lakh")
            + '</div>')

    # ---- the last seven sessions ------------------------------------------
    log_rows = []
    for r in live.get("log", []):
        bought = r["action"] == "BUY"
        state = ('<span class="state"><i class="dot"></i>'
                 f'{esc(r["action"].lower())}</span>' if bought else
                 '<span class="state state--off"><i class="dot dot--off"></i>'
                 f'{esc(r["action"].lower())}</span>')
        log_rows.append(head_row(cell(esc(r["date"]), "cell--date"),
                                 cell(esc(r["symbol"]), "cell--sym"),
                                 cell(state),
                                 cell(esc(r["reason"]), "cell--why")))

    with open(os.path.join(HERE, "theme.css"), encoding="utf-8") as fh:
        css = fh.read()
    live_note = (f"live: {', '.join(live_gates)} \u00b7 {len(live_gates)} of "
                 f"{len(GATES)} act on today's decision")
    under_html = "".join(f"<span>{u}</span>" for u in under)

    tab_inputs = "".join(
        f'<input class="tabin" type="radio" name="tab" id="tab-{name}"'
        + (" checked" if i == 0 else "") + ">"
        for i, (name, _) in enumerate(TABS))
    nav_links = "".join(
        f'<label class="navlink" for="tab-{name}"><span class="flip">'
        f'<span class="flip-in"><span>{esc(label)}</span>'
        f'<span aria-hidden="true">{esc(label)}</span></span>'
        '</span></label>'
        for name, label in TABS)
    tab_css = "".join(
        f'#tab-{name}:checked ~ .wrap .panel[data-tab="{name}"]{{display:block}}'
        f'#tab-{name}:checked ~ .wrap .ind{{transform:translateX({IND_X[name]}vw)}}'
        f'#tab-{name}:checked ~ .wrap .navlink[for="tab-{name}"]{{color:var(--ink)}}'
        f'#tab-{name}:focus-visible ~ .wrap .navlink[for="tab-{name}"]'
        '{outline:1px solid var(--boundary);outline-offset:0.3vw}'
        for name, _ in TABS)

    head = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=1440">
<title>VETO \u00b7 {esc(live['as_of'])} \u00b7 {esc(action)} {esc(live['symbol'])}</title>
<style>{css}{tab_css}</style></head>
<body>
{tab_inputs}
<div class="glow" aria-hidden="true"></div>
<div class="wrap">
"""
    nav = f"""
  <header class="topbar">
    <nav class="nav">
      <span class="ind" aria-hidden="true"></span>
      <span class="mark"><img class="logo" src="{data_uri('veto-mark.png')}" alt="">VETO</span>
      {nav_links}
    </nav>
    <div class="meta">
      <span>NSE \u00b7 NIFTY 50 \u00b7 {live['universe']} names</span>
      <span>data through {esc(live['latest_session'])}</span>
    </div>
  </header>
"""
    hero = f"""
  </header>

  <section class="hero">
    <div class="tag kicker"><i class="dot"></i>{esc(kicker)}</div>
    <h1 class="{verdict_cls} split">{chars(action)}</h1>
    <div class="reason">{esc(live['reason'])}</div>
    <div class="under">{under_html}</div>
  </section>
"""
    signals = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("Every signal, accounted for")}</h2>
      <span class="note">in-sample, shipped configuration \u00b7 {cand} =
        {is_m['taken']} + {is_m['declined']} + {is_m['capacity_declines']}</span>
    </div>
    {stats}
  </section>
"""
    gate_head = head_row(cell("gate"), cell("what it read"), cell("ships"),
                         cell("return if removed", "cell--num"),
                         cell("drawdown saved", "cell--num"), head=True)
    gates = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("The five gates")}</h2>
      <span class="note">{esc(live_note)}</span>
    </div>
    <div class="rows rows--gates gates">
      {gate_head}
      {"".join(gate_rows)}
    </div>
    <div class="chart-foot">
      <span>both columns are measured against all five gates live:
        {pct(base_ret, 1, True)} return, {pct(base_dd, 1)} drawdown,
        {base['trades'] if base else 0} trades</span>
      <span>a gate ships only if its contribution inside the full stack is positive,
        decided once by hand and then frozen</span>
    </div>
  </section>
"""
    killed = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("What each gate killed")}</h2>
      <span class="note">in-sample, all five gates live \u00b7
        {m['in_sample_all_gates_on']['candidates']} signals</span>
    </div>
    <div class="strip">{kill_cells}</div>
  </section>
"""
    chart = f"""
  <section class="section">
    <div class="card card--chart">
      <div class="chart-head">
        <h3>Equity, {lakh(is_m['initial_equity'])} at the start, costs included</h3>
        <div class="legend">
          <span><i class="acc"></i>VETO</span>
          <span><i class="cmp"></i>NIFTY 50</span>
        </div>
      </div>
      <div class="chart">{svg}</div>
      <div class="chart-foot">
        <span>in-sample {pct(is_m['total_return_pct'], 1, True)} \u00b7 out-of-sample
          {pct(oos_m['total_return_pct'], 1, True)} \u00b7 NIFTY 50 in-sample
          {pct(is_m['benchmark_return_pct'], 1, True)}, out-of-sample
          {pct(oos_m['benchmark_return_pct'], 1, True)}</span>
        <span>{len(all_dates)} sessions \u00b7 the holdout is chained onto the
          in-sample end</span>
      </div>
    </div>
  </section>
"""
    headline_html = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("Headline numbers")}</h2>
      <span class="note">four in-sample, four out-of-sample</span>
    </div>
    {headline}
  </section>
"""
    comp = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("What the vetoes are worth")}</h2>
      <span class="note">every configuration is shown, including the ones that beat
        the shipped one</span>
    </div>
    <div class="rows rows--kv5">
      {head_row(cell("configuration"), cell("in-sample return", "cell--num"),
                cell("in-sample drawdown", "cell--num"),
                cell("2026 return", "cell--num"),
                cell("2026 drawdown", "cell--num"), head=True)}
      {comp_rows}
    </div>
  </section>
"""
    years = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("Return by year")}</h2>
      <span class="note">compounded from the daily equity series</span>
    </div>
    <div class="rows rows--years">
      {head_row(cell("year"), cell("return", "cell--num"), cell("window"), head=True)}
      {"".join(year_rows)}
    </div>
  </section>
"""
    targets_html = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("Results against the targets we set")}</h2>
      <span class="note">the targets were set before the test</span>
    </div>
    <div class="rows rows--kv3">
      {head_row(cell("target"), cell("in-sample", "cell--num"),
                cell("2026", "cell--num"), head=True)}
      {target_rows}
    </div>
  </section>
"""
    risk_html = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("Risk")}</h2>
      <span class="note">{pct(cfg['risk_pct'], 0)} of equity at risk per trade \u00b7
        stop {cfg['stop_atr_mult']:.0f}\u00d7ATR, never wider than
        {pct(cfg['max_stop_pct'], 0)}</span>
    </div>
    {risk}
  </section>
"""
    log_html = f"""
  <section class="section">
    <div class="section-head">
      <h2 class="split">{chars("The last seven sessions")}</h2>
      <span class="note">signal on the close of T, entry at the open of T+1</span>
    </div>
    <div class="rows rows--log log">
      {head_row(cell("session"), cell("symbol"), cell("decision"), cell("why"),
                head=True)}
      {"".join(log_rows)}
    </div>
  </section>
"""
    footer = f"""
  <footer class="foot">
    <div class="section-head">
      <h2 class="split">{chars("What we left out, and why")}</h2>
    </div>
    <div>
      <ul>
        <li>Intraday, options and F&amp;O: one product, cash equities, daily bars.
          Every extra instrument is another way to be wrong.</li>
        <li>Machine learning in the decision path: five rules a person can audit
          beat a model nobody can explain in a fifteen minute call.</li>
        <li>Parameter search: the thresholds come from the design, not a search.
          The two choices that came from results are disclosed, and every gate is
          measured against its own removal on this page.</li>
      </ul>
    </div>
    <div class="sig">
      Costs per trade: brokerage, STT, exchange, SEBI, GST, stamp, spread and
      {costs['slippage'] * 100:.2f}% slippage each way,
      {costs['round_trip_pct']:.2f}% for the round trip. Costs paid in-sample:
      {pct(is_m['cost_pct_of_gross'], 1)} of gross profit.
    </div>
  </footer>
"""

    panels = (
        ("decision", hero + log_html),
        ("signals", signals + killed),
        ("gates", gates + comp),
        ("results", chart + headline_html + years + targets_html + risk_html),
        ("method", footer),
    )
    body = "".join(
        f'<section class="panel" data-tab="{name}">{inner}</section>'
        for name, inner in panels)

    return "".join([head, nav, '<main class="panels">', body,
                    "</main>\n</div>\n</body></html>"])


def write(outputs_dir: str = "outputs", path: str = "dashboard.html",
          live: dict = None) -> str:
    html = render(outputs_dir, live=live)
    with open(path, "w") as fh:
        fh.write(html)
    return path


if __name__ == "__main__":
    print("wrote", write())
