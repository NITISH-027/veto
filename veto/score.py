"""The ranked-score alternative to vetoing, kept as an experiment.

The shipped system uses the five factors as vetoes: one failure and the trade is
refused. The capacity finding says most refusals are not the factors at all, they
are a full book, so this file answers the other question: if the five readings
were used to rank the candidates that are already available, would the slots go
to better trades?

The protocol is what makes the comparison honest, so it is fixed here and not
parameterised:

  signs come from theory, before any run: regime positive, volatility negative,
  cost-to-edge positive, breadth positive, attention negative;
  every weight is 1.0. There is no second weighting in this file, and no sweep.

Each factor is z-scored across the candidates of that session and the signed
z-scores are summed. Breadth is one number for the whole market, so its
cross-sectional z-score is zero by construction and it cannot separate two
candidates on the same day; it is kept in the sum at its honest value rather
than dropped, so the score is exactly the protocol that was declared.
"""
import math

SIGNS = {"regime": 1.0, "volatility": -1.0, "cost-to-edge": 1.0,
         "breadth": 1.0, "attention": -1.0}


def _clean(v) -> bool:
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def zscore(values: dict) -> dict:
    """Cross-sectional z-scores. A missing reading contributes zero, not a hole."""
    clean = [v for v in values.values() if _clean(v)]
    if len(clean) < 2:
        return {k: 0.0 for k in values}
    mean = sum(clean) / len(clean)
    sd = math.sqrt(sum((v - mean) ** 2 for v in clean) / len(clean))
    if sd < 1e-12:
        return {k: 0.0 for k in values}
    return {k: 0.0 if not _clean(v) else (v - mean) / sd for k, v in values.items()}


def score_candidates(readings: dict) -> dict:
    """{symbol: {gate: raw value}} -> {symbol: signed, equally weighted score}."""
    scores = {sym: 0.0 for sym in readings}
    for gate, sign in SIGNS.items():
        z = zscore({sym: r.get(gate) for sym, r in readings.items()})
        for sym in scores:
            scores[sym] += sign * z[sym]
    return scores
