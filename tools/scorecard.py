"""Scorecard math: are we beating what analysts and beta predicted?

A recorded projection gives each symbol a 12-month expected return E (analysts: consensus target /
price - 1; CAPM: risk-free + beta x premium). The pace of a 12-month figure after `days` is
(1 + E)^(days/365) - 1: the same annual rate, compounded over the time that has passed.

The portfolio's pace is chained over the same saved points as the club's time-weighted return.
For each period between two points the expected return is the weighted average of each holding's
pace over that period, with weights = the holdings at the START of the period valued at that
point's prices (no look-ahead; a symbol bought later enters at the first point after the buy).
Symbols without an expectation (no dated analyst target) are left out and the remaining weights are
scaled to sum to 1; the covered share is reported per period so thin coverage is visible.
"""


def pace(e, days, horizon=365.0):
    """The part of a `horizon`-day expected return `e` earned after `days` at the same compound rate."""
    if e is None:
        return None
    return (1.0 + float(e)) ** (float(days) / horizon) - 1.0


def period_return(weights, expected, days):
    """(expected return over `days`, covered weight) for {symbol: weight} and {symbol: E or None}.
    Returns (None, 0.0) when no weight is covered."""
    total = sum(float(w) for w in weights.values() if float(w) > 0)
    cov = {s: float(w) for s, w in weights.items() if float(w) > 0 and expected.get(s) is not None}
    w = sum(cov.values())
    if w <= 0 or total <= 0:
        return None, 0.0
    return sum(cw / w * pace(expected[s], days) for s, cw in cov.items()), w / total


def chain(periods):
    """[(days, weights, expected)] -> list of (cumulative expected return, covered weight) after each period.
    A period with no covered weight carries the previous cumulative value forward."""
    out, cum = [], 0.0
    for days, weights, expected in periods:
        r, cov = period_return(weights, expected, days)
        if r is not None:
            cum = (1.0 + cum) * (1.0 + r) - 1.0
        out.append((cum, cov))
    return out
