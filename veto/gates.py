"""The five gates. Pure functions: values in, verdict out. No I/O, no state.

Each gate answers a different question and can veto on its own. A gate returns
a Gate with passed, the number that decided it, and a label a human can read
out loud on a demo call.
"""
from dataclasses import dataclass
from typing import Optional

from .config import Config, Costs


@dataclass(frozen=True)
class Gate:
    name: str
    passed: bool
    value: float
    label: str
    size_mult: float = 1.0
    detail: str = ""


def gate_regime(close: float, sma200: float, sma200_slope: float, cfg: Config) -> Gate:
    """Is the tide going out? Long only when price and the 200d's own slope are up."""
    if not _ok(close, sma200, sma200_slope) or sma200 <= 0:
        return Gate("regime", False, float("nan"), "regime n/a", detail="not enough history")
    above_pct = (close / sma200 - 1.0) * 100.0
    slope_pct = (sma200_slope / sma200) * 100.0
    passed = above_pct > 0.0 and slope_pct > 0.0
    label = f"regime {above_pct:+.1f}% vs 200d, slope {slope_pct:+.2f}%"
    return Gate("regime", passed, above_pct, label)


def gate_volatility(vol_pct: float, cfg: Config) -> Gate:
    """Is today normal or violent? A sizer, not a predictor."""
    if not _ok(vol_pct):
        return Gate("volatility", False, float("nan"), "vol n/a", detail="not enough history")
    if vol_pct > cfg.vol_veto_pct:
        return Gate("volatility", False, vol_pct, f"vol p{vol_pct:.0f} > p{cfg.vol_veto_pct:.0f}")
    if vol_pct > cfg.vol_half_pct:
        return Gate("volatility", True, vol_pct, f"vol p{vol_pct:.0f}, half size", size_mult=0.5)
    return Gate("volatility", True, vol_pct, f"vol p{vol_pct:.0f}")


def gate_cost_to_edge(atr: float, close: float, cfg: Config, costs: Costs) -> Gate:
    """Is the trade worth its own friction? Expected move / round-trip cost."""
    if not _ok(atr, close) or close <= 0 or atr <= 0:
        return Gate("cost-to-edge", False, float("nan"), "edge n/a", detail="not enough history")
    expected_move_pct = cfg.edge_atr_mult * atr / close * 100.0
    rt_pct = costs.round_trip() * 100.0
    ratio = expected_move_pct / rt_pct
    passed = ratio >= cfg.edge_min_ratio
    label = (
        f"edge {ratio:.1f}x cost "
        f"({expected_move_pct:.2f}% move vs {rt_pct:.2f}% round trip)"
    )
    return Gate("cost-to-edge", passed, ratio, label)


def gate_breadth(breadth_pct: float, cfg: Config) -> Gate:
    """Is the whole market agreeing? One number, nothing to tune."""
    if not _ok(breadth_pct):
        return Gate("breadth", False, float("nan"), "breadth n/a", detail="not enough history")
    passed = breadth_pct >= cfg.breadth_min_pct
    return Gate("breadth", passed, breadth_pct, f"breadth {breadth_pct:.0f}% above 50d")


def gate_attention(z: Optional[float], cfg: Config) -> Gate:
    """Is this name being talked about too much? Free public pageviews, own 90d baseline.

    A missing article is not evidence of low attention, so it passes neutral.
    """
    if z is None or not _ok(z):
        return Gate("attention", True, 0.0, "attention n/a, neutral",
                    detail="no wikipedia article resolved")
    passed = z <= cfg.attention_z
    return Gate("attention", passed, z, f"attention {z:+.1f} sigma")


def _ok(*vals) -> bool:
    for v in vals:
        if v is None:
            return False
        try:
            if v != v:  # NaN
                return False
        except TypeError:
            return False
    return True
