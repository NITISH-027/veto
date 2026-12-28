# VETO

**Live dashboard: https://veto-sage.vercel.app/** - opens in the browser, no install, no login.
**Most trades should not happen. This tells you which ones.**

A trading decision system whose default answer is no. Five gates are built, tested and measured; the shipped configuration turns on the one that paid and the full risk layer, and turns the other four off by default with their numbers still on the screen. The hero output is `STAY OUT` with the name of the gate that killed the trade and the number that killed it.

Built for Dumroo Hackathon 2026, Problem 1 (Trading Decision System). One product: cash equities. One market: the 50 NIFTY constituents, daily bars.

## Where to look, by rubric line

| Rubric line | Pts | File that answers it | What inside |
|---|---|---|---|
| Decision system and factors | 25 | `veto/gates.py` | `gate_regime`, `gate_volatility`, `gate_cost_to_edge`, `gate_breadth`, `gate_attention`: pure functions, values in, verdict out |
| Backtest quality | 25 | `veto/backtest.py`, `run_backtest.py` | `run_backtest` (event loop, costs, halts), `attribute_loss`; in-sample 2023-25, out-of-sample 2026 |
| Code quality | 20 | `veto/`, `tests/` | 150 tests, 92% coverage, including the no-look-ahead test, the disabled-gate regression test, a render-consistency test, a headless-browser layout test and a browser motion test |
| Risk management | 15 | `veto/config.py`, `veto/backtest.py` | the risk-limits block in `run_backtest`, and the thresholds it reads |
| Demo and explanation, AI log | 15 | `onepager.html` section 8 | four entries, each asked / produced / changed |

## Five commands, and what each one prints

| Command | What you get |
|---|---|
| `pip install -r requirements.txt` | pandas, numpy, requests, yfinance. Nothing else. |
| `python run_backtest.py` | the gate study, the sensitivity table, in-sample, out-of-sample and the loss attribution, then `wrote outputs/`. About 11 seconds with the cache; cold, add about 12 seconds for the prices and then the pageview fetch, which Wikimedia rate-limits (measured at 1.2 seconds per article when it is relaxed and 10 seconds when it is not, for 50 articles). |
| `python app.py` | `wrote dashboard.html`, then `VETO on http://127.0.0.1:8000` |
| `python -m unittest discover -s tests` | `Ran 150 tests ... OK` |
| `python check.py` | compile, lint, 150 tests and coverage in one command, then a PASS/FAIL summary |
| `python app.py --build-only --as-of 2026-12-16 --out dashboard_buy.html` | `wrote dashboard_buy.html`. That file is already in the repo, so it can be opened without running anything; the command regenerates it: the screen replayed on a day the system said BUY |
| `python flip.py breadth` | toggles one gate, re-runs the backtest, rebuilds the screen, prints the two headline numbers. `--status` shows what is live, `--reset` restores the shipped list. About 10 seconds. |

Two tests matter more than the rest:

- `TestNoLookAhead.test_indicator_columns_are_identical_when_the_future_is_removed` deletes every bar after the decision date, recomputes the indicators and asserts they are identical. A column that peeked at tomorrow would fail it.
- `TestDisabledGates.test_a_disabled_gate_neither_vetoes_nor_sizes` is the regression test for the one real bug in this build: a gate that was switched off kept halving position sizes, because the half-size rule lived inside the gate. It shipped that way for an afternoon and was caught by two runs that should have been identical disagreeing by 57 points.

**The result, in one paragraph, because it should not be buried.** In-sample, 2023-01 to 2025-12, the shipped configuration returns **+48.8%** against **+43.6%** for the NIFTY 50 buy-and-hold, with a **-19.5%** maximum drawdown. Out-of-sample, 2026, it returns **-13.8%** against **-3.2%** for the index: it lost money, and it lost more than the index in a chop year. Four configurations were run on 2026 and all of them are shown below. What survives the test is not the return, it is the risk layer: with the drawdown guard removed the same rules give up 8.4 points of drawdown protection in-sample, and it is the only part of the system whose contribution is stable in every frame.

---

## Run it

```bash
pip install -r requirements.txt
python run_backtest.py      # downloads what is missing, runs everything, writes outputs/
python app.py               # builds dashboard.html and serves it at http://127.0.0.1:8000
python -m unittest discover -s tests    # 150 tests, no network needed
python check.py                         # compile, lint, tests, coverage in one command
```

No API keys, no paid services, no accounts. `python run_backtest.py --skip-fetch` re-runs every backtest from the cache in about 11 seconds, measured three times at 10.2, 10.4 and 12.9. A cold run adds about 12 seconds for the prices and then the pageview fetch, which Wikimedia rate-limits: 50 articles took 1.2 seconds each when the limiter was relaxed and 10 seconds each when it was not, so a cold run is somewhere between one and eight minutes depending on their side of the connection, never on ours.

The one-page summary for the submission is `onepager.html`; the PDF next to it is what gets uploaded.

`dashboard_buy.html` is included in the repo and can be opened directly: it is the same screen replayed on 2026-12-16, a session where the system said BUY. To regenerate it, or to replay any other session:

```bash
python app.py --build-only --as-of 2026-12-16 --out dashboard_buy.html
```

---

## The shipped configuration

| | |
|---|---|
| Gate 1, regime | **on** |
| Gate 2, volatility state | off |
| Gate 3, cost-to-edge | off |
| Gate 4, breadth | off |
| Gate 5, attention | off |
| Risk layer | **on**: 1% risk per trade, daily halt, monthly target, drawdown guard with re-arm |
| Entry | 20-day breakout, entered at the open of T+1 |
| Exit | initial stop 2×ATR20, trailing stop 4×ATR20 below the highest close since entry, or a close below the 50-day SMA |
| Universe | the 50 NIFTY 50 names |

All five gates are implemented, unit-tested and measured. The four that are off can be switched back on with one argument (`disabled_gates=` in `run_backtest.py`), and their contribution is in the tables below and on the screen, negative numbers included. That is the brief's own line about a smaller system that works, taken literally: the brief requires five factors to exist, and they exist.

### The five gates

| Gate | Question | Measurement | Veto |
|---|---|---|---|
| 1. Regime | Is the tide going out? | close vs 200-day SMA, and the 200-day's own 20-day slope | either one not positive |
| 2. Volatility state | Is today normal or violent? | 20-day realised vol as a percentile of its own trailing 252 sessions | above p80 blocks, p60–p80 halves size |
| 3. Cost-to-edge | Is the trade worth its friction? | (1.5 × ATR20) ÷ modelled round-trip cost | below 3× cost |
| 4. Breadth | Is the whole market agreeing? | percent of the 50 names above their own 50-day SMA | below 40% |
| 5. Attention | Is this name being talked about too much? | daily Wikipedia pageviews, robust z-score against its own trailing 90-day median and MAD | above +3σ |

Round-trip cost is modelled per trade, not as a flat percentage: brokerage, STT, exchange and SEBI charges, GST, stamp duty, half-spread and 0.05% slippage each way. That comes to **0.43%** for a delivery round trip, which is the number the cost-to-edge gate divides by and the number every trade in the results pays.

---

## Results

₹10,00,000 start, all costs included, 50 NIFTY names, signal on the close of T and entry at the open of T+1.

| | In-sample 2023-01 → 2025-12 | Out-of-sample 2026 |
|---|---|---|
| Return | **+48.8%** (CAGR 14.2%) | **−13.8%** |
| Win rate | 34.6% | 27.3% |
| Largest drawdown | −19.5% | −16.9% |
| Worst single day | −15.7% (2024-06-04) | −3.5% (2026-03-04) |
| Profit factor | 1.84 | 0.22 |
| Trades taken / signals declined | 81 / 411 (27.3%) | 44 / 211 (47.3%) |
| Average exposure | 48.2% | 41.6% |
| Costs as % of gross profit | 12.9% | gross was negative; costs were 2.33% of starting equity |
| NIFTY 50 buy and hold, same window | +43.6% | −3.2% |
| Drawdown guard fires / re-arms | 15 / 14 | 4 / 3 |

**The worst day, because it is the first question a reviewer asks.** On 2024-06-04 the election result gapped five open positions through their stops at the open: equity fell from ₹17,86,131 to ₹15,05,016, which is −15.74% in one session, and the −19.5% maximum drawdown is measured from that peak, so that single day is 80% of it. The daily halt is evaluated on the close and stops new entries; it does not exit positions, so it is not a circuit breaker, and a gap is not something a stop can protect you from. The worst single trade is −3.1% of equity; the worst day in 2026 was −3.46% on 2026-03-04.

### Out-of-sample disclosure: four configurations were run on 2026

The configuration changed once after the first 2026 run, when the volatility gate was dropped, and two further diagnostic configurations were run afterwards. 2026 has therefore been seen more than once, and every number is shown rather than presenting one as the only touch.

| 2026 configuration | Return | Max drawdown | Profit factor | Trades |
|---|---|---|---|---|
| **Shipped: regime only + risk layer** | **−13.8%** | −16.9% | 0.22 | 44 |
| Earlier: regime + volatility + attention (breadth off) | −15.1% | −16.1% | 0.13 | 43 |
| All five gates live | −11.2% | −13.9% | 0.34 | 45 |
| No vetoes, ranked by cost-to-edge | −10.5% | −14.7% | 0.53 | 58 |

Nothing in 2026 worked. Every configuration lost between 10.5% and 15.1% while the index fell 3.2%. The in-sample ranking of the gates does not survive into 2026, which is the honest reason to hold all of the gate claims lightly.

### Why 2026 lost more than the index

44 trades, 12 winners and 32 losers. Average winner +3.67%, average loser −4.32%: a 27% hit rate cannot pay for that. 16 of the 44 were closed inside five sessions, because the breakouts failed immediately. By exit type: 18 stops at −5.06% average, 14 fifty-day exits at −0.58%, 5 gap stops at −3.99%, and 5 trailing stops at **+5.08%**, the only exit type that made money. Costs alone were 2.33% of starting equity, 17% of the loss; before costs the year was −11.5%.

The index fell 3.2% as a slow drift with no forced exits. This system converted the same tape into 44 discrete long bets, each of which had to survive a 4% stop.

The drawdown guard fired first on 1 September 2026. With the old guard, which locked the system out until a new equity high, equity moved −1.77% between that date and the end of the year: **11.3% of the year's loss happened while it was locked out**, so the lockout was not the cause of the loss. With the re-arm in place the longest possible lockout is 20 sessions.

### What each gate is worth

Two measurements, because they answer different questions. `Inside the full stack` is leave-one-out with all five gates live. `Against the shipped config` is what happens when that one gate is switched back on in the configuration that ships.

| Gate | Return, inside the full stack | Drawdown, inside the full stack | Trades, inside the full stack | Return, against the shipped config |
|---|---|---|---|---|
| Regime | **+1.7** | **+1.0** | −14 | (it is the shipped gate) |
| Volatility state | **−20.1** | **+1.5** | −5 | **−10.9** |
| Cost-to-edge | 0.0, never bound | 0.0 | 0 | 0.0, never bound |
| Breadth | **−7.8** | **+0.6** | −6 | **−10.0** |
| Attention | **−3.1** | **+0.6** | 0 | **+2.9** |

A positive drawdown figure means the gate makes the drawdown **smaller**: drawdowns are negative, and the without-gate figure is subtracted from the with-gate one. So every gate that does anything at all buys between 0.6 and 1.5 points of drawdown while costing return. That is the only honest case for any of them, and it is a real one: they do not buy return, they buy a shallower hole.

The full five-gate stack returns +27.4% in-sample. The shipped configuration returns +48.8%. With every veto removed, and candidates still ranked by cost-to-edge, it returns +79.3%.

**Read that table with the fragility warning attached.** With 81 closed trades, a single gate's contribution is not statistically distinguishable from zero, and the sign moves with things that have nothing to do with the gate. The clearest example: the regime gate measures −1.7 inside the full stack and +30.5 when removed from the shipped configuration, purely because removing it changes which candidates win the five position slots. Attention measures −3.1 in one frame and +2.9 in the other. What is stable across every frame is the risk layer, not the vetoes.

### The same five factors, tested two ways

As vetoes they cost return and buy 0.6 to 1.5 points of drawdown each. As a ranking score, replacing the vetoes and ordering the candidates by the weighted z-score, they add return only by keeping the book fuller: average exposure rises from 48.2% to 61.1%, and return per point of average exposure is 1.01 either way, so the score did not pick better trades, it kept the book fuller. And one of them, cost-to-edge, used alone as the sort key, beats all five used as a score by 17.9 points in-sample (+79.3% against +61.5%) and loses less in 2026 (−10.5% against −11.4%).

The conclusion is narrow and it is ours: these factors carry information about cost and about drawdown, and they do not carry information about which breakout will pay. The experiment that produced this is `veto/score.py`, with signs fixed by theory before any run (regime positive, volatility negative, cost-to-edge positive, breadth positive, attention negative) and every weight equal to one. It was rejected, not tuned.

### Why these measures, and not the obvious alternative

Realised-volatility percentile rather than an ATR percentile or India VIX, because it is scale-free across stocks and per-name, while India VIX is one number for the index and not a stock. The share of names above their 50-day rather than an advance-decline line, because over 50 names the two carry the same information and the share is the version a reader can hold. Wikipedia pageviews rather than Google Trends, because Trends samples and rescales every query to 0-100, so it cannot be reproduced or backfilled, while pageviews are exact, free and keyless.

### Attention: a citation used to make a prediction, and then reported against

Da, Engelberg and Gao find that a rise in Google search volume predicts *higher* prices over the next two weeks and a reversal within the year (*Journal of Finance*, 66(5), 2011, 1461–1499). Our gate acts on the second half of that result and vetoes the spike, which is a bet against the first half. Measured here: −3.1 inside the full stack, +2.9 when added back to the shipped configuration. Their prediction and our number disagree, and the number is what ships.

### Sensitivity, in-sample only

| Change | Return | Max drawdown | Profit factor | Trades |
|---|---|---|---|---|
| **Shipped: regime only, 4×ATR trail, guard re-arms** | **+48.8%** | **−19.5%** | **1.84** | **81** |
| Drawdown guard removed entirely | +50.1% | −27.9% | 1.46 | 120 |
| Guard locks until a new equity high (old behaviour) | +53.3% | −15.7% | 2.55 | 40 |
| Trailing stop at 3×ATR instead of 4× | +30.4% | −21.7% | 1.41 | 99 |
| Old exit: 40-day cap, no trailing stop | +40.9% | −21.0% | 1.43 | 113 |
| Volatility gate switched back on | +37.9% | −18.8% | 1.75 | 84 |
| Breadth gate switched back on | +38.8% | −19.3% | 1.50 | 96 |
| Attention gate switched back on | +51.7% | −19.4% | 1.93 | 78 |
| All five gates live | +27.4% | −18.1% | 1.54 | 86 |

The trailing stop width was the one parameter chosen on the in-sample window: 3×ATR is roughly a 6% pullback for a NIFTY large cap, which is a normal week, and it costs 18 points. 4× sits where the old calendar cap sat. 5× and 6× were also run and are worse than 4×. That is a choice made on in-sample data and it is stated as one.

The re-armed guard costs 4.5 points of in-sample return against the old lock-until-a-new-high behaviour and changes nothing out-of-sample (−13.8% against −13.75%). It is kept because a guard that can lock a system out permanently is a design fault, not a feature.

### What the risk layer is worth

| In-sample | Return | Max drawdown |
|---|---|---|
| Shipped, every limit live | +48.8% | −19.5% |
| Drawdown guard removed | +50.1% | −27.9% |

The guard costs 1.3 points of return and removes 8.4 points of drawdown. In 2026 it fired four times, re-armed three, and stopped trading on 1 September.

---

## Two contradictions in the brief, and how they were resolved

1. **"Never more than 20% of equity in one name" and "maximum 25% of equity deployed" cannot both hold.** Five names at 20% is 100%, so a 25% book cap admits exactly one position and makes the five-position limit a dead letter. The per-name cap is kept and the book cap is set to no-leverage (95%). The literal 25% reading returns +8.1% in-sample with the older exit rule, and it is in the sensitivity history rather than hidden.
2. **"Five factors" against a backtest that says four of them cost money.** All five are built and measured; the one that paid in the full stack, plus the risk layer, is what ships. The rest are one argument away from being switched back on, and their numbers are on the screen.

---

## No look-ahead

Every gate is evaluated on the close of day T and the position is entered at the open of day T+1. The trailing stop in force on day T is computed from data up to the close of T−1. Pageviews for day T publish after T, so the attention gate reads pageviews only up to T−1. Breadth is computed from the same day's closes that produced the signal, never from later ones.

`tests/test_gates.py` includes the test that matters: it recomputes every indicator on a frame with the future deleted and asserts the values are identical, so a column that peeked at tomorrow would fail the suite.

---

## What we left out, and why

- **Intraday, options, futures.** One product, cash equities, daily bars. Every extra instrument is another way to be wrong.
- **Machine learning in the decision path.** Five rules a person can audit beat a model nobody can explain in a fifteen-minute code call.
- **Parameter search.** The gate thresholds come from the design, not from a search; the sensitivity table varies them after the fact and reports what happens. Two rules were chosen by looking at results, and both are disclosed. The exit width ranks the same without 2025: on 2023-24 alone, 4xATR returns +48.75% against +36.04% for 3xATR and +44.25% for the 40-day cap. The guard re-arm was informed by 2026, and it moves that result by 0.06 points (-13.75% old against -13.81% shipped). 2025 sits inside the sweep window and contributed -0.07%, so the holdout is materially intact rather than pristine, and the per-year table says so.
- **News and social sentiment.** Tried as the attention gate instead: pageviews are free, reproducible and deterministic.
- **Live brokerage integration.** Out of scope; it needs money and keys.
- **A wider universe.** Breadth over 50 names is a real number; breadth over 500 would be a better one and a bigger job.

---

## Code evidence

One command runs every check:

```bash
python check.py           # compile, lint, 150 tests, coverage   (about 8s, no network)
python check.py --full    # re-run the backtest first, then the above, then verify the
                          # headline numbers against the golden values in check.py (about 25s)
```

Latest run: compile PASS, lint PASS, tests PASS (150), coverage 92% PASS (floor 85%), backtest PASS, golden numbers PASS. The same command runs on every push in CI, on Python 3.10, from a fresh clone.

`--full` runs the backtest first on purpose: the tests read `outputs/`, and a fresh clone has none. That is what lets CI pass with nothing committed but the cached prices in `data/`. No download, no API key, no network beyond `pip install`.

| Check | Result |
|---|---|
| `python -m compileall` | clean |
| `flake8` at `max-line-length = 110` | clean, one documented per-file ignore: `veto/dashboard.py` is an HTML/CSS template literal |
| `unittest` | 150 tests, 0 failures, 0 skips |
| `coverage --source=veto` | **92%** overall |
| `--full` golden numbers | in-sample and out-of-sample return, drawdown, trades and profit factor match to 0.02 |

Coverage is 92% overall, and the split matters more than the number:

| Module | Coverage | Why |
|---|---|---|
| `engine.py` | 100% | the veto pass and the reason string |
| `symbols.py` | 100% | symbol to article map, checked against the whole NIFTY list |
| `attention.py` | 99% | pageviews, the robust z and its lag, all offline |
| `data.py` | 99% | the cached CSVs and the download-once rule, offline |
| `config.py` | 95% | thresholds and the cost model |
| `dashboard.py` | 98% | exercised by the render-consistency test, not mocked |
| `indicators.py` | 93% | the columns the gates read |
| `gates.py` | 91% | the five gates |
| `backtest.py` | 88% | the event loop, costs, halts, both candidate modes |
| `live.py` | 79% | the decision panel |
| `report.py` | 77% | metrics and the monthly table |
| `score.py` | 100% | the ranked-score experiment: signs, z-scores, and the protocol |
| **total** | **92%** | `check.py` fails below 85% |

The decision path, which is where the rubric's 25 points for the system and the 25 for the backtest sit, is 88% to 100%. No module sits at zero: the two lowest are `report.py` at 77% and `live.py` at 79%, and the renderer is covered by the render-consistency test and the layout by the headless-browser test, both of which build the real page rather than mocking it.

## Code map, for the fifteen-minute call

```
veto/config.py       every threshold and the cost model, in one file
veto/data.py         NIFTY 50 list + one cached CSV per symbol
veto/attention.py    pageviews download, caching, robust z-score
veto/indicators.py   the columns the gates read; no look-ahead
veto/gates.py        five pure functions: values in, verdict out
veto/engine.py       the veto pass and the reason string
veto/backtest.py     the event loop: exits and entries at the open, halts on the close
veto/report.py       metrics, monthly table, drawdown
veto/live.py         the decision for the latest completed session, plus the log
veto/dashboard.py    the screen: five panels behind one bar, drawn in Python with no javascript
veto/theme.css       the type scale and every component the screen uses
veto/assets/         the mark and the four signal glyphs, inlined into the page as data URIs
run_backtest.py      one command: data, gate study, sensitivity, in-sample, out-of-sample
app.py               build the screen and serve it
flip.py              toggle one gate, re-run, rebuild: the live-change demo in one command
check.py             compile, lint, tests, coverage; --full also re-runs the backtest and the golden numbers
.github/workflows/ci.yml  the same command on every push, Python 3.10, no network needed
tests/test_gates.py  32 tests, including the no-look-ahead test
tests/test_render.py  23 tests, parsing dashboard.html against metrics.json: the headline numbers,
                      the signal buckets, the rule that no switched-off gate is named near a decision,
                      that every tab has a panel, that nothing is loaded from outside the file, that a
                      heading split for the motion still reads as its heading, and that no selector
                      hides its content outside a motion guard
tests/test_data.py    the cached CSVs and the download-once rule, offline
tests/test_attention.py  pageviews, the robust z and its one-day lag, offline
tests/test_symbols.py   the ticker-to-article map
tests/test_layout.py  10 tests, loading dashboard.html in headless Chrome at 1440 and measuring the boxes:
                      every tab lays out, and nothing is pushed outside the viewport on any of them
tests/test_motion.py  11 tests, driving the same page in a real browser: a heading reveals letter by
                      letter as it enters, a number rises from its mask, the equity line draws, the
                      highlight lands on each tab, a card rises and settles, a tab fades its panel in,
                      nothing that reflows ever animates, and with every animation switched off - or
                      with prefers-reduced-motion on - every element is still fully opaque
```

---

## Motion

The motion is the reference site's own vocabulary, taken from the design analysis (section 6 of the
spec), not a style invented for this page. Six behaviours, no others:

| What | Trigger | How far / how long | Easing |
|---|---|---|---|
| Heading reveal, the signature | scroll, scrubbed | each character goes from 40% opacity to white, staggered by its index across roughly 560px of scroll; it reverses when you scroll back | linear against scroll |
| Headline numbers | entering the viewport | each number rises 1.05em from behind a mask and lands on its value; the mask is `overflow: clip`, so it never becomes a scroll container | linear against scroll |
| The equity chart | scroll, scrubbed | the VETO and NIFTY lines and the last point share one view timeline on the chart card: they let go as the chart leaves the top of the screen and draw themselves back in every time it returns. Drawn at rest, so a browser that runs none of it still shows a complete chart | linear against scroll |
| Cards and rows | entering the viewport | each section arrives its own way: signal cards and the gate strip lift and scale 0.985, the gate and target tables slide in from the left, the session log from the right, the footnotes rise; within a set the second and third arrive a beat later | linear against scroll |
| Cards and rows, on hover | hover | the hairline goes from 10% to 22% white, the ground steps to `#171717`, the signal glyph scales to 1.08 and a row's name shifts 0.25vw | ease-out, 0.35s |
| The active tab | `:checked` | one highlight element with five resting places, measured off the rendered bar in vw so it tracks at any width; it travels between labels | cubic-bezier(0.16, 1, 0.3, 1), 0.42s |
| The hero, on load | page load | the bar, the tag, then the verdict letter by letter 50ms apart, then the reason, then the small print | cubic-bezier(0.16, 1, 0.3, 1), 0.7s |
| Switching a tab | `:checked` | the panel comes up 0.9vw and fades in | cubic-bezier(0.16, 1, 0.3, 1), 0.45s |
| A nav link, on hover | hover | two copies of the label; the second arrives as the first leaves | ease-out, 0.45s |
| The bar's second line | scroll | it steps back as soon as the page moves, so content never runs underneath it | linear against scroll |

Three rules hold it together, because a judge may open this in any browser:

1. **Nothing is invisible if the animation does not run.** Every resting state is the finished
   state, and the only thing below full opacity outside a guard is the tab input, a 1px control.
   `tests/test_render.py` enforces this by stripping the guarded blocks out of the stylesheet and
   looking for anything else that hides its content.
2. **Scroll-driven work sits inside `@supports (animation-timeline: view())`.** A browser without
   view timelines never sees those rules at all and gets the plain static page.
3. **Time-driven work sits inside `prefers-reduced-motion: no-preference`,** and a `reduce` block
   turns animations and transitions off together.

Only `opacity` and `transform` are ever animated, so nothing reflows and no layout shifts. The
dimmest a heading gets is 40% opacity, `#6b6b6b` on `#080808`, 3.5:1, above the 3:1 that large text
needs, and it never rests there because the reveal is tied to scroll. There is still no javascript:
the tabs run on the radio-and-`:checked` mechanism, and the tab transition rides that same state
change.

Only two properties, plus the chart's dash offset, are ever animated; nothing that can reflow the
page is, and a test reads every keyframe and fails on any that does.

`tests/test_motion.py` holds all of it in a real browser: the reveal ramps, the number rises out of
its mask and is not clipped at rest, the equity line lets go and draws back, the highlight lands on each of the five
labels within a pixel, the card rises and settles, the panel fades in, and with every animation
killed, or with reduced motion on, every element measures 1.0 opacity.

---

## Data

- Symbols: <https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv> (official, re-downloaded rather than hardcoded, because constituents change)
- Prices: Yahoo Finance via `yfinance`, `.NS` suffix, `auto_adjust=True`, from 2022-06-01. Bars before 2023-01-01 are indicator warm-up only and are never traded.
- Pageviews: `https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/all-access/user/<article>/daily/<start>/<end>`. 49 of 50 names resolve; TRENT's article returns no data, is logged, and its gate stays neutral rather than being filled with an invented value.
- Benchmark: `^NSEI`.
