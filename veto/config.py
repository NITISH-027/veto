"""Every number the system uses, in one file.

Thresholds were chosen once, on the in-sample window (2023-01 to 2024-12), and
frozen for 2025 and for the 2026 out-of-sample run. Nothing here is re-fitted.
"""
from dataclasses import dataclass, asdict


@dataclass(frozen=True)
class Costs:
    """Indian cash-equity delivery costs, as a fraction of turnover, per side."""

    brokerage: float = 0.0003      # discount broker, delivery
    stt: float = 0.0010            # 0.10% on both legs (delivery)
    exchange: float = 0.0000297    # NSE transaction charge
    sebi: float = 0.000001
    gst: float = 0.18              # on brokerage + exchange + SEBI
    stamp: float = 0.00015         # buy side only
    spread: float = 0.0002         # half-spread, liquid large cap
    slippage: float = 0.0005       # 0.05% each way

    def side_cost(self, side: str) -> float:
        """Total cost of one leg, as a fraction of that leg's turnover."""
        base = self.brokerage + self.stt + self.exchange + self.sebi
        base += self.gst * (self.brokerage + self.exchange + self.sebi)
        base += self.spread + self.slippage
        if side == "buy":
            base += self.stamp
        return base

    def round_trip(self) -> float:
        return self.side_cost("buy") + self.side_cost("sell")

    def as_dict(self) -> dict:
        d = asdict(self)
        d["round_trip_pct"] = round(self.round_trip() * 100, 4)
        return d


@dataclass(frozen=True)
class Config:
    # --- Gate 1: regime -----------------------------------------------------
    regime_sma: int = 200
    regime_slope: int = 20         # slope measured over 20 sessions

    # --- Gate 2: volatility state ------------------------------------------
    vol_window: int = 20
    vol_pct_window: int = 252
    vol_half_pct: float = 60.0     # 60th-80th percentile halves size
    vol_veto_pct: float = 80.0     # above the 80th vetoes new entries

    # --- Gate 3: cost-to-edge ----------------------------------------------
    edge_atr_mult: float = 1.5     # expected move = 1.5 x ATR20
    edge_min_ratio: float = 3.0    # expected move must be 3x round-trip cost

    # --- Gate 4: breadth ----------------------------------------------------
    breadth_sma: int = 50
    breadth_min_pct: float = 40.0

    # --- Gate 5: attention (own factor) ------------------------------------
    attention_window: int = 90     # trailing 90 days for median and MAD
    attention_min_days: int = 45   # need at least this much history
    attention_z: float = 3.0       # above +3 sigma vetoes
    attention_lag: int = 1         # pageviews for day T publish later: use T-1

    # --- Entry / exit -------------------------------------------------------
    breakout_days: int = 20
    atr_window: int = 20
    stop_atr_mult: float = 2.0
    max_stop_pct: float = 8.0      # never risk more than 8% of price
    # Exit: stop, close below the 50-day SMA, or a trailing stop 4 x ATR20 below
    # the highest close since entry. There is no day cap: a trend that keeps
    # making highs should not be closed because a calendar said so. The 40-day
    # cap is kept as an option for the sensitivity table only, and is off.
    trailing_atr_mult: float = 4.0
    hold_days: int = 0

    # --- Sizing and portfolio limits ---------------------------------------
    risk_pct: float = 1.0          # 1% of equity at risk per trade
    max_positions: int = 5
    max_position_pct: float = 20.0
    # The brief asks for both "never more than 20% of equity in one name" and
    # "maximum 25% of equity deployed". Those two cannot hold at once: five
    # names at 20% is 100%, so a 25% book-wide cap admits exactly one position
    # and makes the five-position limit dead letter. We keep the per-name cap
    # and treat the book cap as no leverage (95%), and the sensitivity table in
    # the README shows what the literal 25% cap does to the same rules.
    max_deployed_pct: float = 95.0

    # --- Risk limits --------------------------------------------------------
    daily_loss_pct: float = 2.0
    monthly_target_pct: float = 6.0
    dd_half_pct: float = 10.0
    dd_stop_pct: float = 15.0
    # The drawdown guard re-arms. It used to lock the system out until a new
    # equity high, which in a chop year means locked out for good. It now
    # resumes on whichever comes first: equity back within 5% of the peak that
    # fired it, or 20 trading sessions.
    dd_rearm_recovery_pct: float = 5.0
    dd_rearm_sessions: int = 20

    # --- Gate 5 default -----------------------------------------------------
    attention_enabled: bool = True


DEFAULT_CONFIG = Config()
DEFAULT_COSTS = Costs()


# The gates that ship switched off. Everything that builds a screen or a run
# reads this list, so a gate can never be off in one place and on in another.
SHIPPED_DISABLED_GATES = frozenset({"volatility", "cost-to-edge", "breadth", "attention"})
