"""The decision engine: one candidate in, one of three decisions out.

Gates are evaluated cheapest first and the first failure stops evaluation. That
is deliberate: one reason, not five. A decision with five reasons is a score,
and a score is not a veto.
"""
from dataclasses import dataclass, field
from typing import List, Optional

from .config import Config, Costs
from .gates import (Gate, gate_attention, gate_breadth, gate_cost_to_edge,
                    gate_regime, gate_volatility)

BUY = "BUY"
STAY_OUT = "STAY OUT"
SELL = "SELL"


@dataclass
class Decision:
    action: str
    symbol: str
    reason: str
    gate: Optional[Gate] = None          # the gate that vetoed, if any
    gates: List[Gate] = field(default_factory=list)   # gates evaluated so far
    size_mult: float = 1.0
    detail: str = ""


def evaluate_gates(symbol: str, row, breadth_pct: float, attention_z: Optional[float],
                   cfg: Config, costs: Costs) -> List[Gate]:
    """All five gates, in the order they are evaluated. Used by the screen."""
    return [
        gate_regime(row["close"], row["sma200"], row["sma200_slope"], cfg),
        gate_volatility(row["vol_pct"], cfg),
        gate_cost_to_edge(row["atr"], row["close"], cfg, costs),
        gate_breadth(breadth_pct, cfg),
        gate_attention(attention_z, cfg),
    ]


def decide(symbol: str, row, breadth_pct: float, attention_z: Optional[float],
           cfg: Config, costs: Costs, disabled: frozenset = frozenset()) -> Decision:
    """Veto pass over one candidate. First gate that fails becomes the reason.

    `disabled` names gates that are evaluated and reported but not allowed to
    veto. It exists so the report can measure what each gate is worth.
    """
    if not row["breakout"]:
        return Decision(STAY_OUT, symbol, "no setup: close not above the prior "
                        f"{cfg.breakout_days}d high")

    passed = []
    for gate in evaluate_gates(symbol, row, breadth_pct, attention_z, cfg, costs):
        if gate.name in disabled:
            # a gate that is switched off must not veto AND must not size: its
            # half-size rule would otherwise keep acting while its veto did not
            gate = Gate(gate.name, True, gate.value, gate.label + " (gate off)",
                        1.0, gate.detail)
        passed.append(gate)
        if not gate.passed:
            return Decision(
                STAY_OUT, symbol,
                f"VETO \u00b7 {gate.name} \u00b7 {gate.label}",
                gate=gate, gates=passed,
            )

    size_mult = 1.0
    live = []
    for g in passed:
        if g.name in disabled:
            continue          # a gate that is off does not size and does not speak
        live.append(g)
        size_mult *= g.size_mult
    reason = "ENTER \u00b7 " + " \u00b7 ".join(g.label for g in live)
    return Decision(BUY, symbol, reason, gates=passed, size_mult=size_mult)


def exit_reason(close_prev: float, sma50_prev: float) -> Optional[str]:
    """The trend exit. Never a gate outcome: the system never confuses
    'stop buying' with 'start selling'."""
    if close_prev != close_prev or sma50_prev != sma50_prev:
        return None
    if close_prev < sma50_prev:
        return "close below 50d"
    return None
