"""Event-driven daily backtest.

Timing, stated once and enforced everywhere: every gate is evaluated on the
close of day T, and the position is entered at the open of day T+1. Exits are
the initial stop, the trailing ATR stop and the 50-day rule, all executed at the
next open after the close that set them, except a stop, which is a live order
and fills intraday. There is no other path in.
"""
from collections import Counter
from dataclasses import dataclass, field

import pandas as pd

from .attention import z_on
from .config import Costs, Config
from .engine import BUY, decide, evaluate_gates
from .score import score_candidates
from .indicators import add_indicators


@dataclass
class Position:
    symbol: str
    entry_date: pd.Timestamp
    entry_price: float
    shares: float
    stop: float                 # live stop for today
    initial_stop: float
    atr: float
    size_mult: float
    days_held: int = 0
    highest_close: float = 0.0
    entry_cost: float = 0.0
    gates: list = field(default_factory=list)


ROW_KEYS = ("open", "high", "low", "close", "prev_close", "sma50", "prev_sma50",
            "sma200", "sma200_slope", "atr", "vol_pct", "breakout")


_PANEL_CACHE = {}


def build_panel(prices: dict, cfg: Config) -> tuple:
    """{date: {symbol: {row}}} plus the sorted trading calendar.

    The panel depends only on the price data and the indicator settings, and
    every backtest in a run rebuilds it identically. Caching it is the
    difference between a one-minute run and a ten-second one, which matters
    when the run is the demo.
    """
    key = (id(prices), tuple(sorted(vars(cfg).items())))
    if key in _PANEL_CACHE:
        return _PANEL_CACHE[key]
    panel = {}
    for sym, df in prices.items():
        ind = add_indicators(df, cfg)
        ind["prev_close"] = ind["close"].shift(1)
        ind["prev_sma50"] = ind["sma50"].shift(1)
        for ts, row in ind.iterrows():
            panel.setdefault(ts, {})[sym] = {k: row[k] for k in ROW_KEYS}
    calendar = sorted(panel)
    _PANEL_CACHE[key] = (panel, calendar)
    return panel, calendar


def breadth_by_date(panel: dict, calendar: list) -> dict:
    """Percent of the universe above its own 50-day SMA, per date."""
    out = {}
    for d in calendar:
        flags = [r["close"] > r["sma50"] for r in panel[d].values()
                 if r["sma50"] == r["sma50"] and r["sma50"]]
        out[d] = 100.0 * sum(flags) / len(flags) if flags else float("nan")
    return out


def trailing_stop(entry_stop: float, highest_close: float, atr: float, cfg: Config) -> float:
    """The stop in force tomorrow: the initial stop, or the trailing one if higher.

    The trailing stop is 3 x ATR20 below the highest close since entry. It only
    ever ratchets up, so a trend that keeps making highs keeps the position and
    a trend that rolls over gives the gain back slowly instead of all at once.
    """
    if atr != atr or highest_close <= 0:
        return entry_stop
    return max(entry_stop, highest_close - cfg.trailing_atr_mult * atr)


def run_backtest(prices: dict, attention: dict, cfg: Config, costs: Costs,
                 start: str, end: str, initial: float = 1_000_000.0,
                 attention_enabled: bool = True, label: str = "",
                 benchmark: pd.Series = None, rank_candidates: bool = False,
                 disabled_gates: frozenset = frozenset(), mode: str = "veto") -> dict:
    panel, calendar = build_panel(prices, cfg)
    breadth = breadth_by_date(panel, calendar)
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    calendar = [d for d in calendar if start_ts <= d <= end_ts]

    cash = initial
    positions = {}
    pending = []
    equity_rows = []
    trades = []
    events = []
    veto_counts = Counter()
    n_candidates = 0
    n_declined = 0
    n_capacity = 0
    sessions_over = 0
    peak = initial
    dd_stop = False
    dd_fire_peak = 0.0
    dd_fire_index = None
    day_blocked_until = None
    month_blocked = None
    month_start_equity = initial
    current_month = None
    deployed_sum = 0.0
    guard_fires = 0
    guard_rearms = 0

    for idx, d in enumerate(calendar):
        rows = panel[d]
        m = (d.year, d.month)
        if m != current_month:
            current_month = m
            month_start_equity = equity_rows[-1]["equity"] if equity_rows else initial
            month_blocked = None

        # ---------- 1. exits, at the open ----------
        for sym in list(positions):
            pos = positions[sym]
            row = rows.get(sym)
            if row is None:
                continue
            pos.days_held += 1
            price = None
            reason = None
            if (row["prev_close"] == row["prev_close"] and row["prev_sma50"] == row["prev_sma50"]
                    and row["prev_close"] < row["prev_sma50"]):
                price, reason = row["open"], "close below 50d"
            elif row["open"] <= pos.stop:
                price, reason = row["open"], "stop (gap)"
            elif row["low"] <= pos.stop:
                price, reason = pos.stop, ("trail stop" if pos.stop > pos.initial_stop else "stop")
            elif cfg.hold_days and pos.days_held >= cfg.hold_days:
                price, reason = row["open"], f"time {cfg.hold_days}d"
            if price is None:
                continue
            exit_cost = price * pos.shares * costs.side_cost("sell")
            cash += price * pos.shares - exit_cost
            gross = (price - pos.entry_price) * pos.shares
            net = gross - pos.entry_cost - exit_cost
            trades.append({
                "symbol": sym,
                "entry_date": pos.entry_date.date().isoformat(),
                "entry_price": round(pos.entry_price, 4),
                "exit_date": d.date().isoformat(),
                "exit_price": round(price, 4),
                "shares": round(pos.shares, 2),
                "stop": round(pos.initial_stop, 4),
                "gross_pnl": round(gross, 2),
                "net_pnl": round(net, 2),
                "return_pct": round(100.0 * net / (pos.shares * pos.entry_price), 3),
                "costs": round(pos.entry_cost + exit_cost, 2),
                "days_held": pos.days_held,
                "exit_reason": reason,
                "size_mult": pos.size_mult,
                "gates_at_entry": " | ".join(g.label for g in pos.gates),
            })
            del positions[sym]

        # ---------- 2. entries, at the open, from yesterday's close ----------
        # When there are more candidates than slots, the ones that clear by the
        # widest margin against their own costs get the slots. Without this the
        # winner would be whichever symbol the loop happened to reach first.
        if rank_candidates:
            pending.sort(key=lambda s: -s.get("edge", 0.0))
        equity_prev = equity_rows[-1]["equity"] if equity_rows else initial
        n_before = len(positions)
        n_offered = sum(1 for s in pending
                        if s["action"] == BUY and s["symbol"] not in positions)
        for sig in pending:
            if sig["action"] != BUY:
                continue
            sym = sig["symbol"]
            if sym in positions:
                continue
            row = rows.get(sym)
            if row is None:
                continue
            if len(positions) >= cfg.max_positions:
                n_capacity += 1
                continue
            if dd_stop or (day_blocked_until == d) or (month_blocked == m):
                n_capacity += 1
                continue
            entry = row["open"]
            if not entry or entry != entry:
                continue
            initial_stop = max(entry - cfg.stop_atr_mult * sig["atr"],
                               entry * (1.0 - cfg.max_stop_pct / 100.0))
            stop_dist = entry - initial_stop
            if stop_dist <= 0:
                continue
            dd_mult = 0.5 if (peak > 0 and equity_prev / peak - 1.0 <= -cfg.dd_half_pct / 100.0) else 1.0
            mult = sig["size_mult"] * dd_mult
            shares = (equity_prev * cfg.risk_pct / 100.0 * mult) / stop_dist
            shares = min(shares, equity_prev * cfg.max_position_pct / 100.0 / entry)
            deployed = sum(p.shares * rows.get(s, {}).get("close", p.entry_price)
                           for s, p in positions.items())
            room = equity_prev * cfg.max_deployed_pct / 100.0 - deployed
            if room <= 0:
                n_capacity += 1
                continue
            shares = min(shares, room / entry)
            shares = min(shares, cash / (entry * (1.0 + costs.side_cost("buy"))))
            if shares < 1:
                n_capacity += 1
                continue
            cost = entry * shares * costs.side_cost("buy")
            cash -= entry * shares + cost
            positions[sym] = Position(
                symbol=sym, entry_date=d, entry_price=entry, shares=shares,
                stop=initial_stop, initial_stop=initial_stop, atr=sig["atr"],
                size_mult=round(mult, 3), highest_close=entry,
                entry_cost=cost, gates=sig["gates"])
        if n_offered > len(positions) - n_before:
            sessions_over += 1
        pending = []

        # ---------- 3. mark to market at the close ----------
        for sym, pos in positions.items():
            px = rows.get(sym, {}).get("close", pos.entry_price)
            pos.highest_close = max(pos.highest_close, px)
            pos.stop = trailing_stop(pos.initial_stop, pos.highest_close,
                                     rows.get(sym, {}).get("atr", pos.atr), cfg)

        value = sum(p.shares * rows.get(s, {}).get("close", p.entry_price)
                    for s, p in positions.items())
        equity = cash + value
        equity_rows.append({"date": d, "equity": equity, "cash": cash,
                            "invested": value,
                            "exposure_pct": 100.0 * value / equity if equity else 0.0})
        deployed_sum += value / equity if equity else 0.0

        # ---------- 4. risk limits, evaluated on the close ----------
        if len(equity_rows) > 1:
            prev_eq = equity_rows[-2]["equity"]
            if prev_eq > 0 and (equity / prev_eq - 1.0) * 100.0 <= -cfg.daily_loss_pct:
                day_blocked_until = calendar[idx + 1] if idx + 1 < len(calendar) else None
                events.append({"date": d.date().isoformat(), "type": "HALT",
                               "detail": f"daily loss limit {(equity / prev_eq - 1) * 100:.2f}%"})
        if peak > 0:
            dd = (equity / peak - 1.0) * 100.0
            if dd <= -cfg.dd_stop_pct and not dd_stop:
                dd_stop = True
                guard_fires += 1
                dd_fire_peak = peak
                dd_fire_index = idx
                events.append({"date": d.date().isoformat(), "type": "HALT",
                               "detail": f"drawdown guard {dd:.2f}%: no new entries"})
        if equity >= peak:
            peak = equity
        if dd_stop:
            recovered = equity >= dd_fire_peak * (1.0 - cfg.dd_rearm_recovery_pct / 100.0)
            timed_out = (idx - dd_fire_index) >= cfg.dd_rearm_sessions
            if recovered or timed_out:
                dd_stop = False
                guard_rearms += 1
                why = ("back within 5% of the peak" if recovered
                       else f"{cfg.dd_rearm_sessions} sessions elapsed")
                events.append({"date": d.date().isoformat(), "type": "REARM",
                               "detail": f"entries re-enabled: {why}"})
        if month_blocked is None and month_start_equity > 0:
            mtd = (equity / month_start_equity - 1.0) * 100.0
            if mtd >= cfg.monthly_target_pct:
                month_blocked = m
                events.append({"date": d.date().isoformat(), "type": "HALT",
                               "detail": f"monthly profit target {mtd:.2f}%: done for the month"})

        # ---------- 5. signals on the close, executed tomorrow ----------
        if not dd_stop and month_blocked != m and mode == "score":
            readings, cache = {}, {}
            for sym, row in rows.items():
                if sym in positions or not row["breakout"]:
                    continue
                n_candidates += 1
                z = z_on(attention, sym, d) if attention_enabled else None
                gates = evaluate_gates(sym, row, breadth[d], z, cfg, costs)
                readings[sym] = {g.name: g.value for g in gates}
                cache[sym] = (gates, row["atr"])
            for sym, sc in score_candidates(readings).items():
                gates, atr = cache[sym]
                pending.append({"symbol": sym, "action": BUY, "size_mult": 1.0,
                                "atr": atr, "gates": gates, "edge": sc})
        elif not dd_stop and month_blocked != m:
            for sym, row in rows.items():
                if sym in positions:
                    continue
                if not row["breakout"]:
                    continue
                n_candidates += 1
                z = z_on(attention, sym, d) if attention_enabled else None
                decision = decide(sym, row, breadth[d], z, cfg, costs, disabled_gates)
                if decision.action == BUY:
                    edge = decision.gates[2].value if len(decision.gates) > 2 else 0.0
                    pending.append({"symbol": sym, "action": BUY,
                                    "size_mult": decision.size_mult,
                                    "atr": row["atr"], "gates": decision.gates,
                                    "edge": edge if edge == edge else 0.0})
                else:
                    n_declined += 1
                    if decision.gate is not None:
                        veto_counts[decision.gate.name] += 1

    # force-close whatever is still open at the last close, so the numbers are closed
    last = calendar[-1]
    for sym, pos in list(positions.items()):
        price = panel[last][sym]["close"]
        exit_cost = price * pos.shares * costs.side_cost("sell")
        cash += price * pos.shares - exit_cost
        gross = (price - pos.entry_price) * pos.shares
        net = gross - pos.entry_cost - exit_cost
        trades.append({
            "symbol": sym, "entry_date": pos.entry_date.date().isoformat(),
            "entry_price": round(pos.entry_price, 4), "exit_date": last.date().isoformat(),
            "exit_price": round(price, 4), "shares": round(pos.shares, 2),
            "stop": round(pos.initial_stop, 4), "gross_pnl": round(gross, 2),
            "net_pnl": round(net, 2),
            "return_pct": round(100.0 * net / (pos.shares * pos.entry_price), 3),
            "costs": round(pos.entry_cost + exit_cost, 2), "days_held": pos.days_held,
            "exit_reason": "end of test", "size_mult": pos.size_mult,
            "gates_at_entry": " | ".join(g.label for g in pos.gates)})
    equity_rows[-1]["equity"] = cash

    eq = pd.Series({r["date"]: r["equity"] for r in equity_rows}).sort_index()
    bench = None
    if benchmark is not None and len(benchmark):
        b = benchmark.reindex(eq.index, method="ffill").dropna()
        if len(b):
            bench = initial * b / b.iloc[0]
    return {
        "label": label,
        "start": str(calendar[0].date()),
        "end": str(calendar[-1].date()),
        "equity": eq,
        "equity_rows": equity_rows,
        "trades": pd.DataFrame(trades),
        "events": events,
        "veto_counts": dict(veto_counts),
        "candidates": n_candidates,
        "declined": n_declined,
        "taken": len(trades),
        "capacity_declines": n_capacity,
        "exposure_avg_pct": 100.0 * deployed_sum / max(len(calendar), 1),
        "attention_enabled": attention_enabled,
        "initial": initial,
        "final": float(eq.iloc[-1]),
        "benchmark": bench,
        "mode": mode,
        "sessions_over_subscribed": sessions_over,
        "guard_fires": guard_fires,
        "guard_rearms": guard_rearms,
    }
