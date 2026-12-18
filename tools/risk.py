"""Beta (how much a holding has tended to move with the market) for build.py.

beta = cov(r_i, r_m) / var(r_m), with r the daily simple returns over the past year and the
market m = SPY. Returns are taken between consecutive dates on which BOTH series have a close,
so a missing day in one file never pairs two different periods. Fewer than MIN_OBS returns
gives None (the pages show an em dash).

Portfolio beta = sum of market-value weight x beta over current holdings (SPY included).
A holding without a beta is left out and the remaining weights are scaled to sum to 1; the
excluded weight is reported so the page can say so.

Closes come from web/data/history/<SYMBOL>.json (Yahoo chart API "close": split-adjusted,
not dividend-adjusted).
"""
import datetime
import json
import statistics
from pathlib import Path
from zoneinfo import ZoneInfo

MIN_OBS = 120
MARKET = "SPY"
BIG_MOVE = 0.40
ET = ZoneInfo("America/New_York")
METHOD = ("cov(r_i, r_m) / var(r_m) on daily simple returns over the past year, market SPY, "
          f"dates where both have a close; at least {MIN_OBS} returns. Portfolio: market-value "
          "weighted, holdings without a beta excluded and the rest re-weighted.")

# Single-day moves beyond BIG_MOVE that a person checked and found real (not a missed split).
# build.py warns about any other one.
REVIEWED_MOVES = {
    # +40.4% close to close. Yahoo lists no split or dividend event for DOCN around this date;
    # it opened at 130.20 (gap up from 108.81), traded 14.95M shares (5.15M the day before),
    # and held the new level the following days. Treated as a real move. Checked 2026-12-01.
    ("DOCN", "2026-05-05"),
}


# Yahoo's daily bar for a session becomes the official close only after the closing auction prints,
# which can be a few minutes after the bell. A bar fetched sooner than this after the close is provisional.
SETTLE = datetime.timedelta(minutes=15)


def close_time(day, calendar=None):
    """The regular close of `day` (a date) in ET: 16:00, or the early close in the exchange calendar."""
    hhmm = ((calendar or {}).get("early_closes") or {}).get(day.isoformat(), "16:00")
    return datetime.datetime.combine(day, datetime.time.fromisoformat(hhmm), ET)


def settled(day, fetched, calendar=None):
    """True when a bar for session `day` fetched at `fetched` (an aware datetime) is that session's
    finished close: fetched at or after the close (16:00 ET or the early close) plus SETTLE."""
    return fetched >= close_time(day, calendar) + SETTLE


def _aware(t):
    """An ISO time string as an aware datetime, or None when it is missing, unreadable or naive
    (no zone: the moment it names is unknown, so it can not bound anything)."""
    try:
        v = datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None
    return v if v.tzinfo else None


def fetched_at(doc):
    """When a history file was fetched (aware datetime), or None. retrieved_at_utc is the fetch time;
    a file without a usable one falls back to as_of_utc (Yahoo's last trade time), which is never later
    than the fetch, so the guard can only be stricter. A time without a zone is not usable."""
    for key in ("retrieved_at_utc", "as_of_utc"):
        v = _aware(doc.get(key)) if doc.get(key) else None
        if v:
            return v
    return None


def newest_session(today, calendar=None):
    """The newest trading session on or before `today` (a date): a weekday that is not an exchange
    holiday in the calendar."""
    holidays = set((calendar or {}).get("weekday_holidays") or [])
    d = today
    while d.weekday() >= 5 or d.isoformat() in holidays:
        d -= datetime.timedelta(days=1)
    return d


def load_closes(history_dir, symbol, calendar=None, now=None):
    """[(date, close)] from a history file, oldest first: finished closes only.

    The history snapshot can run during market hours or just after the bell, so the newest bar can be
    an intraday price or a close from before the closing auction. A bar counts only when the file was
    fetched at or after that session's close (16:00 ET, or the early close in the exchange calendar)
    plus SETTLE (15 minutes); a provisional bar is dropped. Closes of zero or below are dropped (a bad
    bar would divide by zero).

    A file with no usable fetch time can not show its newest bar settled. That bar is dropped when its
    session could still be in progress or before its auction: its date is the newest session on or
    before today (`now`, default the clock, in ET). Older bars are kept as they were before this guard:
    they can not be checked either, but files written by tools/snapshot_history.py always carry
    retrieved_at_utc, so this path is for old or hand-made files. Missing file: None."""
    p = Path(history_dir) / f"{symbol.replace('/', '-')}.json"
    if not p.exists():
        return None
    doc = json.loads(p.read_text(encoding="utf-8"))
    pts = sorted((datetime.date.fromisoformat(c["date"]), float(c["close"]))
                 for c in doc.get("closes", []) if c.get("close") is not None and float(c["close"]) > 0)
    fetched = fetched_at(doc)
    if fetched:
        while pts and not settled(pts[-1][0], fetched, calendar):
            pts.pop()
    else:
        today = (now or datetime.datetime.now(ET)).astimezone(ET).date()
        while pts and pts[-1][0] >= newest_session(today, calendar):
            pts.pop()
    return pts


def one_year(pts):
    """Closes dated within one year (365 days) of the newest one."""
    if not pts:
        return []
    start = pts[-1][0] - datetime.timedelta(days=365)
    return [p for p in pts if p[0] >= start]


def big_moves(pts, limit=BIG_MOVE):
    """[(date, return)] for each day whose close moved more than `limit` from the previous close."""
    return [(pts[i][0], pts[i][1] / pts[i - 1][1] - 1) for i in range(1, len(pts))
            if abs(pts[i][1] / pts[i - 1][1] - 1) > limit]


def paired_returns(asset, market):
    """Daily simple returns of both series between consecutive dates where both have a close."""
    a, m = dict(asset), dict(market)
    days = sorted(set(a) & set(m))
    ra = [a[days[i]] / a[days[i - 1]] - 1 for i in range(1, len(days))]
    rm = [m[days[i]] / m[days[i - 1]] - 1 for i in range(1, len(days))]
    return ra, rm, days


def beta(asset, market, min_obs=MIN_OBS):
    """(beta, number of returns) for two [(date, close)] series; beta is None below min_obs
    returns or when the market did not move at all."""
    ra, rm, _ = paired_returns(asset, market)
    if len(rm) < max(min_obs, 2):
        return None, len(rm)
    var = statistics.variance(rm)
    if var == 0:
        return None, len(rm)
    return statistics.covariance(ra, rm) / var, len(rm)


def portfolio_beta(values, betas):
    """(beta, excluded weight, excluded symbols) from market values and per-holding betas.

    Holdings whose beta is None are left out and the others re-weighted; beta is None when
    nothing is left."""
    total = sum(values.values())
    if total <= 0:
        return None, 1.0, sorted(values)
    missing = sorted(s for s in values if betas.get(s) is None)
    excluded = sum(values[s] for s in missing) / total
    covered = total - sum(values[s] for s in missing)
    if covered <= 0:
        return None, excluded, missing
    b = sum(values[s] * betas[s] for s in values if betas.get(s) is not None) / covered
    return b, excluded, missing
