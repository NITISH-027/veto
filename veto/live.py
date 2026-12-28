"""The decision the system would make right now, from the cached bars.

Also returns the decision log for the last few sessions, which is what the
screen shows under the hero: the system's job is mostly to say no, and the log
is the proof.
"""
import pandas as pd

from .attention import z_on
from .backtest import breadth_by_date, build_panel
from .config import Config, Costs
from .engine import BUY, STAY_OUT, Decision, decide, evaluate_gates

LOOKBACK = 20      # sessions to look back for the last real setup
LOG_DAYS = 7       # rows in the decision log


def plural(count: int, word: str) -> str:
    """'1 candidate', '4 candidates': the screen reads its own count out loud."""
    return f"{count} {word}" + ("" if count == 1 else "s")


def live_decision(prices: dict, cfg: Config, costs: Costs, attention: dict = None,
                  as_of: str = None, disabled: frozenset = frozenset()) -> dict:
    panel, calendar = build_panel(prices, cfg)
    breadth = breadth_by_date(panel, calendar)

    dates = list(calendar)
    if as_of is not None:
        dates = [d for d in dates if d <= pd.Timestamp(as_of)]
    elif dates and dates[-1] >= pd.Timestamp.now().normalize():
        # a bar dated today is still forming while the market is open
        dates = dates[:-1]

    latest = dates[-1]
    chosen, hero, candidates = None, None, []
    for d in reversed(dates[-LOOKBACK:]):
        candidates = _candidates(panel[d], breadth[d], attention, d, cfg, costs, disabled)
        if candidates:
            chosen, hero = d, _pick(candidates, panel[d])
            break
    if chosen is None:
        chosen = latest
        candidates = []
        hero = _fallback(panel, chosen, breadth, attention, cfg, costs)

    n_live = 5 - len(disabled)
    note = (f"all live gates cleared, {n_live} of 5 live" if hero.action == BUY
            else (f"closest miss of {plural(len(candidates), 'candidate')}" if candidates
                  else "no breakout candidate"))

    gate_rows = []
    for g in hero.gates:
        gate_rows.append({"name": g.name, "passed": bool(g.passed),
                          "value": None if g.value != g.value else round(float(g.value), 2),
                          "label": g.label, "size_mult": g.size_mult, "reached": True})
    evaluated = {g["name"] for g in gate_rows}
    if len(gate_rows) < 5:
        for g in evaluate_gates(hero.symbol, panel[chosen][hero.symbol], breadth[chosen],
                                z_on(attention, hero.symbol, chosen) if attention else None,
                                cfg, costs):
            if g.name in evaluated:
                continue
            gate_rows.append({"name": g.name, "passed": True,
                              "value": None if g.value != g.value else round(float(g.value), 2),
                              "label": g.label + " \u00b7 not reached",
                              "size_mult": g.size_mult, "reached": False})

    passed_count = sum(1 for c in candidates if c.action == BUY)
    gap = len([d for d in dates if d > chosen])

    # decision log: the last few sessions, most recent first
    log = []
    for d in reversed(dates[-LOG_DAYS:]):
        cands = _candidates(panel[d], breadth[d], attention, d, cfg, costs, disabled)
        if cands:
            h = _pick(cands, panel[d])
            if h.gate is not None:
                short = f"{h.gate.name} \u00b7 {h.gate.label}"
            else:
                short = h.reason.replace("no setup \u00b7 ", "")
            log.append({"date": d.date().isoformat(), "symbol": h.symbol,
                        "action": h.action, "reason": short,
                        "candidates": len(cands)})
        else:
            log.append({"date": d.date().isoformat(), "symbol": "\u2014",
                        "action": "NO SETUP", "reason": "no close above the prior 20d high",
                        "candidates": 0})

    return {
        "as_of": chosen.date().isoformat(),
        "latest_session": latest.date().isoformat(),
        "sessions_since": gap,
        "symbol": hero.symbol,
        "action": hero.action,
        "reason": hero.reason,
        "gates": gate_rows,
        "candidates_today": len(candidates),
        "passed_today": passed_count,
        "vetoed_today": len(candidates) - passed_count,
        "breadth_pct": round(float(breadth[chosen]), 1) if breadth[chosen] == breadth[chosen] else None,
        "note": note,
        "universe": len(panel[chosen]),
        "disabled_gates": sorted(disabled),
        "log": log,
    }


def _candidates(rows: dict, breadth_pct: float, attention: dict, d, cfg, costs, disabled):
    out = []
    for sym, row in rows.items():
        if not row["breakout"]:
            continue
        z = z_on(attention, sym, d) if attention else None
        out.append(decide(sym, row, breadth_pct, z, cfg, costs, disabled))
    return out


def _pick(candidates, rows) -> Decision:
    buys = [c for c in candidates if c.action == BUY]
    if buys:
        buys.sort(key=lambda c: -(c.gates[2].value if len(c.gates) > 2 else 0))
        return buys[0]
    ranked = sorted(candidates, key=lambda c: (-len(c.gates), c.symbol))
    return ranked[0]


def _fallback(panel, d, breadth, attention, cfg, costs) -> Decision:
    sym, row = max(panel[d].items(), key=lambda kv: (kv[1]["atr"] or 0) / kv[1]["close"])
    return Decision(STAY_OUT, sym,
                    f"no setup \u00b7 close not above the prior {cfg.breakout_days}d high",
                    gates=evaluate_gates(sym, row, breadth[d],
                                         z_on(attention, sym, d) if attention else None,
                                         cfg, costs))
