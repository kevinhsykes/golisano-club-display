"""Speaking from Experience (SFE) recap for web/sfe.html, called from build.py (payload "sfe").

SFE dates come from data/source/sfe-calendar.json (an academic calendar the club manager edits):
every Wednesday during classes, except
  - a Wednesday in the first 7 days of classes (date < classes_start + 7 days),
  - the last Wednesday on or before classes_end (finals week),
  - a Wednesday in a break or on a closed day;
then "remove" takes dates out and "add" puts dates in (add wins if a date is in both).

Recap window, with today = the build time in America/New_York:
  target SFE   = the first SFE on or after today
  previous SFE = the SFE before it (any quarter)
  start        = the close of the last NYSE session before the previous SFE, clamped to the club's
                 first history point when the previous SFE is earlier or missing
  end          = the close of the last NYSE session before the target SFE; while that close has
                 not happened yet, the latest saved point ("so far")
History can hold two snapshots on one date (the last one counts) and has gap days with no
saved prices (the latest point on or before the date is used). The dates actually used are in
the block, so the page can say them.

Club return = time-weighted, (1 + twr_end) / (1 + twr_start) - 1. S&P 500 = SPY price at the
same two snapshots (price only, dividends not counted).
"""
import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
WEDNESDAY = 2
FIRST_WEEK_DAYS = 7
WARN_MIN_FUTURE = 4      # warn when fewer future SFE dates than this remain
WARN_DAYS = 45           # warn, and show a note on the page, when the calendar ends this soon
MARKET = "SPY"
D = datetime.date.fromisoformat
WEEK = datetime.timedelta(days=7)
DAY = datetime.timedelta(days=1)


# ---------- calendar ----------

def _date(x, where):
    try:
        return D(x)
    except (TypeError, ValueError):
        raise ValueError(f"sfe-calendar.json: {where}: {x!r} is not a YYYY-MM-DD date")


def _overrides(rows, key):
    out = {}
    for i, r in enumerate(rows or []):
        if isinstance(r, str):
            out[_date(r, f"{key}[{i}]")] = ""
        elif isinstance(r, dict):
            out[_date(r.get("date"), f"{key}[{i}].date")] = r.get("reason") or ""
        else:
            raise ValueError(f"sfe-calendar.json: {key}[{i}] must be a date or {{date, reason}}")
    return out


def parse_calendar(doc):
    """The calendar document as dates. Raises ValueError with the place of the first problem."""
    qs = []
    for i, q in enumerate(doc.get("quarters") or []):
        name = q.get("name") or f"quarters[{i}]"
        start, end = _date(q.get("classes_start"), f"{name}.classes_start"), _date(q.get("classes_end"), f"{name}.classes_end")
        if end < start:
            raise ValueError(f"sfe-calendar.json: {name}: classes_end is before classes_start")
        breaks = []
        for j, b in enumerate(q.get("breaks") or []):
            bs, be = _date(b.get("start"), f"{name}.breaks[{j}].start"), _date(b.get("end"), f"{name}.breaks[{j}].end")
            if be < bs:
                raise ValueError(f"sfe-calendar.json: {name}.breaks[{j}]: end is before start")
            breaks.append((bs, be, b.get("label") or "break"))
        closed = {_date(c.get("date"), f"{name}.closed_days[{j}]"): c.get("label") or "school closed"
                  for j, c in enumerate(q.get("closed_days") or [])}
        qs.append({"name": name, "start": start, "end": end, "breaks": breaks, "closed": closed})
    if not qs:
        raise ValueError("sfe-calendar.json: no quarters")
    qs.sort(key=lambda q: q["start"])
    for a, b in zip(qs, qs[1:]):
        if b["start"] <= a["end"]:
            raise ValueError(f"sfe-calendar.json: {a['name']} and {b['name']} overlap")
    return {"quarters": qs, "add": _overrides(doc.get("add"), "add"), "remove": _overrides(doc.get("remove"), "remove")}


def load_calendar(path):
    return parse_calendar(json.loads(Path(path).read_text(encoding="utf-8")))


def quarter_of(cal, d):
    return next((q for q in cal["quarters"] if q["start"] <= d <= q["end"]), None)


def last_wednesday_on_or_before(d):
    return d - datetime.timedelta(days=(d.weekday() - WEDNESDAY) % 7)


def _break_label(cal, d):
    for q in cal["quarters"]:
        for bs, be, label in q["breaks"]:
            if bs <= d <= be:
                return label, "break"
        if d in q["closed"]:
            return q["closed"][d], "closed"
    return None, None


def status(cal, d):
    """(is_sfe, reason, kind) for one date. kind: sfe | added | removed | first-week | finals | break |
    closed | between | not-wednesday."""
    if d in cal["add"]:
        return True, cal["add"][d] or "added", "added"
    if d in cal["remove"]:
        return False, cal["remove"][d] or "removed", "removed"
    if d.weekday() != WEDNESDAY:
        return False, "not a Wednesday", "not-wednesday"
    q = quarter_of(cal, d)
    label, kind = _break_label(cal, d)
    if q is None:
        return False, label or "between quarters", kind or "between"
    if d < q["start"] + datetime.timedelta(days=FIRST_WEEK_DAYS):
        return False, "first week of classes", "first-week"
    if d == last_wednesday_on_or_before(q["end"]):
        return False, "finals week", "finals"
    if label:
        return False, label, kind
    return True, None, "sfe"


def sfe_dates(cal):
    """Every SFE date in the calendar, oldest first."""
    first, last = cal["quarters"][0]["start"], cal["quarters"][-1]["end"]
    d = first + datetime.timedelta(days=(WEDNESDAY - first.weekday()) % 7)
    out = set()
    while d <= last:
        if status(cal, d)[0]:
            out.add(d)
        d += WEEK
    out |= set(cal["add"])
    return sorted(out)


def quarter_dates(cal):
    """{quarter name: [SFE dates in its classes]}."""
    dates = sfe_dates(cal)
    return {q["name"]: [d for d in dates if q["start"] <= d <= q["end"]] for q in cal["quarters"]}


# ---------- NYSE sessions (payload "calendar": weekends + weekday_holidays, early_closes) ----------

def is_session(d, nyse):
    return d.weekday() < 5 and d.isoformat() not in nyse.get("weekday_holidays", [])


def session_before(d, nyse):
    x = d - DAY
    while not is_session(x, nyse):
        x -= DAY
    return x


def close_at(d, nyse):
    hhmm = (nyse.get("early_closes") or {}).get(d.isoformat(), "16:00")
    return datetime.datetime.combine(d, datetime.time.fromisoformat(hhmm), ET)


# ---------- history points ----------

def utc(iso):
    return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def et_date(iso):
    return utc(iso).astimezone(ET).date()


def daily_points(history, now=None):
    """The last saved point of each ET date, oldest first, ignoring points after `now`."""
    by = {}
    for pt in sorted(history, key=lambda p: p["as_of_utc"]):
        if now is not None and utc(pt["as_of_utc"]) > now:
            continue
        by[et_date(pt["as_of_utc"])] = pt
    return [by[d] for d in sorted(by)]


def on_or_before(points, d):
    hit = [p for p in points if et_date(p["as_of_utc"]) <= d]
    return hit[-1] if hit else None


def month_day(d):
    return f"{d.strftime('%b').replace('Sep', 'Sept')} {d.day}"


def fmt_time(t):
    return t.strftime("%I:%M %p").lstrip("0") + " ET"


def endpoint(pt, nyse, nominal=None, so_far=False):
    t = utc(pt["as_of_utc"]).astimezone(ET)
    d, kind = t.date(), pt.get("kind") or ""
    if kind == "statement":
        label, at_close = f"{month_day(d)} statement", False
    elif kind.startswith("after-hours"):
        label, at_close = f"{month_day(d)} after hours", True
    elif t >= close_at(d, nyse):
        label, at_close = f"{month_day(d)} close", True
    else:
        label, at_close = f"{month_day(d)}, {fmt_time(t)}", False
    return {"date": d.isoformat(), "as_of_utc": pt["as_of_utc"], "kind": kind, "label": label, "at_close": at_close,
            "nominal_date": nominal.isoformat() if nominal else None,
            "exact": nominal is None or d == nominal, "so_far": so_far}


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def measure(a, b):
    """(club, spy) returns between two history points; None where unknown."""
    ta, tb = _num(a.get("twr")), _num(b.get("twr"))
    sa, sb = _num(a.get("spy")), _num(b.get("spy"))
    club = (1 + tb) / (1 + ta) - 1 if ta is not None and tb is not None else None
    spy = sb / sa - 1 if sa and sb else None
    return club, spy


def r6(x):
    return None if x is None else round(x, 6)


def window(points, nyse, start_nominal, end_pt, end_info, label, first=None):
    """One return window. start_nominal: the date whose close starts it (None = club start).
    first: the club's first saved point (kept even when a later point shares its date)."""
    out = {"name": label, "start": None, "end": end_info, "club": None, "spy": None, "clamped": False, "note": None}
    if not points or end_pt is None:
        out["note"] = "No saved prices yet."
        return out, None
    first = first or points[0]
    if start_nominal is not None and start_nominal >= et_date(end_pt["as_of_utc"]):
        # The window has not started yet (e.g. a quarter whose classes begin after the last saved point).
        out["note"] = f"Starts at the {month_day(start_nominal)} close."
        return out, None
    if start_nominal is None or start_nominal < et_date(first["as_of_utc"]):
        start_pt, out["clamped"] = first, start_nominal is not None
        out["start"] = endpoint(first, nyse, None)
    else:
        start_pt = on_or_before(points, start_nominal)
        out["start"] = endpoint(start_pt, nyse, start_nominal)
    if utc(end_pt["as_of_utc"]) <= utc(start_pt["as_of_utc"]):
        out["note"] = "No saved prices in this window yet."
        return out, start_pt
    club, spy = measure(start_pt, end_pt)
    out["club"], out["spy"] = r6(club), r6(spy)
    return out, start_pt


# ---------- stock prices (web/data/history/<SYM>.json, split-adjusted daily closes) ----------

def load_series(history_dir, symbol):
    p = Path(history_dir) / f"{symbol.replace('/', '-')}.json"
    if not p.exists():
        return None
    doc = json.loads(p.read_text(encoding="utf-8"))
    bars = sorted((D(c["date"]), float(c["close"])) for c in doc.get("closes", [])
                  if c.get("close") is not None and float(c["close"]) > 0)
    return {"bars": bars, "as_of_utc": doc.get("as_of_utc")}


def price_at(series, ts, nyse, allow_open=False):
    """(date, price, final) of the latest bar whose close is at or before `ts` (aware datetime).
    With allow_open, a still-open bar on ts's own date counts too (a 'so far' end)."""
    if not series or not series["bars"]:
        return None
    asof = utc(series["as_of_utc"]).astimezone(ET) if series.get("as_of_utc") else None
    best = None
    for d, px in series["bars"]:
        final = not (asof and asof.date() == d and asof < close_at(d, nyse))
        if final and close_at(d, nyse) <= ts:
            best = (d, px, True)
        elif allow_open and d == ts.astimezone(ET).date():
            best = (d, px, final)
    return best


def movers(positions, start_pt, end_pt, nyse, series_for, holdings_at, transactions, names, so_far, n=3):
    """Top n and bottom n holdings (held at the window end, SPY excluded) by price change over the
    window. A holding not held at the window start is measured from its first buy in the window."""
    held_end, _ = holdings_at(positions, end_pt["as_of_utc"])
    held_start, _ = holdings_at(positions, start_pt["as_of_utc"])
    t0, t1 = utc(start_pt["as_of_utc"]), utc(end_pt["as_of_utc"])
    rows, missing = [], []
    for sym in held_end:
        if sym == MARKET:
            continue
        s = series_for(sym)
        end = price_at(s, t1, nyse, allow_open=so_far)
        if sym in held_start:
            start = price_at(s, t0, nyse)
            bought = None
        else:
            buys = [t for t in transactions(positions) if t["symbol"] == sym and t["type"] == "buy"
                    and t0 < utc(t["executed_at_utc"]) <= t1]
            bought = buys[0] if buys else None
            start = (et_date(bought["executed_at_utc"]), float(bought["price"]), True) if bought else None
        if not start or not end or start[1] <= 0:
            missing.append(sym)
            continue
        rows.append({"symbol": sym, "name": names.get(sym, sym), "change": r6(end[1] / start[1] - 1),
                     "start_date": start[0].isoformat(), "start_price": round(start[1], 4),
                     "end_date": end[0].isoformat(), "end_price": round(end[1], 4), "end_final": end[2],
                     "bought_in_window": bool(bought),
                     "bought_date": bought["trade_date"] if bought else None})
    rows.sort(key=lambda r: (-r["change"], r["symbol"]))
    top = rows[:n]
    bottom = [r for r in rows[::-1] if r not in top][:n]
    return {"top": top, "bottom": bottom, "count": len(rows), "missing": sorted(missing), "excluded": [MARKET]}


# ---------- the payload block ----------

def _skips_note(cal, today, target):
    """Plain words for Wednesdays with no SFE between today and the target, or None."""
    w = today + datetime.timedelta(days=(WEDNESDAY - today.weekday()) % 7)
    skipped = []
    while w < target:
        ok, reason, kind = status(cal, w)
        if not ok:
            skipped.append((w, reason, kind))
        w += WEEK
    if not skipped:
        return None, []
    reasons = {(r, k) for _, r, k in skipped}
    if len(reasons) == 1 and next(iter(reasons))[1] in ("break", "between"):
        note = f"{next(iter(reasons))[0]} until then"
    else:
        note = "no SFE " + "; ".join(f"{month_day(d)}: {r}" for d, r, _ in skipped)
    return note, [{"date": d.isoformat(), "reason": r} for d, r, _ in skipped]


def recap(cal, now, history, nyse, positions, *, series_for, holdings_at, transactions, names=None,
          risk_block=None, public=False):
    """The payload's "sfe" block for `now` (an aware datetime). Pure: every input is passed in."""
    names = names or {}
    now_et = now.astimezone(ET)
    today = now_et.date()
    dates = sfe_dates(cal)
    target = next((d for d in dates if d >= today), None)
    prev = [d for d in dates if d < (target or today + DAY)]
    previous = prev[-1] if prev else None
    qname = lambda d: (quarter_of(cal, d) or {}).get("name") if d else None

    points = daily_points(history, now)
    kept = sorted((p for p in history if utc(p["as_of_utc"]) <= now), key=lambda p: p["as_of_utc"])
    first = kept[0] if kept else None   # the club start (Sept 22 statement), before any same-day point
    # Window end: the last session's close before the target, or the latest saved point so far.
    if target is not None:
        end_day = session_before(target, nyse)
        closed = now_et >= close_at(end_day, nyse)
    else:
        end_day, closed = None, False
    if closed:
        end_pt = on_or_before(points, end_day)
        end_info = endpoint(end_pt, nyse, end_day) if end_pt else None
    else:
        end_pt = points[-1] if points else None
        end_info = endpoint(end_pt, nyse, end_day, so_far=True) if end_pt else None

    last, start_pt = window(points, nyse, session_before(previous, nyse) if previous else None, end_pt, end_info,
                            "since_last_sfe", first)
    since, _ = window(points, nyse, None, end_pt, end_info, "since_club_start", first)
    q = quarter_of(cal, target) if target else None
    if q is None:
        started = [x for x in cal["quarters"] if x["start"] <= today]
        q = started[-1] if started else cal["quarters"][0]
    qtd, _ = window(points, nyse, session_before(q["start"], nyse), end_pt, end_info, "quarter_to_date", first)
    qtd["quarter"] = q["name"]

    # Trades after the window start point and up to the window end point (the same snapshots the
    # returns use). Only recorded trades; the public build drops share counts.
    trades = []
    if start_pt and end_pt and last["club"] is not None:
        t0, t1 = utc(start_pt["as_of_utc"]), utc(end_pt["as_of_utc"])
        for t in transactions(positions):
            if t0 < utc(t["executed_at_utc"]) <= t1:
                row = {"date": et_date(t["executed_at_utc"]).isoformat(), "side": t["type"], "symbol": t["symbol"],
                       "name": names.get(t["symbol"], t["symbol"]), "price": t["price"],
                       "estimated": bool(t.get("estimated")), "time_note": t.get("time_note")}
                if not public:
                    row["shares"] = t["shares"]
                trades.append(row)
    mv = (movers(positions, start_pt, end_pt, nyse, series_for, holdings_at, transactions, names, not closed)
          if start_pt and end_pt and last["club"] is not None else {"top": [], "bottom": [], "count": 0, "missing": [], "excluded": [MARKET]})

    # Mini chart: club and S&P 500 from the window start, one point per date.
    series = []
    if start_pt and end_pt and last["club"] is not None:
        a, b = utc(start_pt["as_of_utc"]), utc(end_pt["as_of_utc"])
        for p in [start_pt] + [p for p in points if a < utc(p["as_of_utc"])]:
            if utc(p["as_of_utc"]) <= b:
                c, s = measure(start_pt, p)
                series.append({"date": et_date(p["as_of_utc"]).isoformat(), "as_of_utc": p["as_of_utc"],
                               "club": r6(c), "spy": r6(s)})

    note, skipped = _skips_note(cal, today, target) if target else (None, [])
    ends = cal["quarters"][-1]["end"]
    future = [d for d in dates if d >= today]
    days_left = (ends - today).days
    warnings = []
    if len(future) < WARN_MIN_FUTURE:
        warnings.append(f"only {len(future)} future SFE date(s) left")
    if days_left <= WARN_DAYS:
        warnings.append(f"the last quarter ended {ends.isoformat()}" if days_left < 0
                        else f"the last quarter ends {ends.isoformat()} ({days_left} days)")
    return {
        "built_at_et": now_et.isoformat(timespec="minutes"),
        "today": today.isoformat(),
        "target": {"date": target.isoformat(), "quarter": qname(target), "is_today": target == today} if target else None,
        "previous": {"date": previous.isoformat(), "quarter": qname(previous)} if previous else None,
        "next_note": note,
        "skipped": skipped,
        "upcoming": [d.isoformat() for d in future[:4]],
        "windows": {"since_last_sfe": last, "since_club_start": since, "quarter_to_date": qtd},
        "trades": trades,
        "movers": mv,
        "beta": ({"portfolio_beta": risk_block.get("portfolio_beta"), "window_start": risk_block.get("window_start"),
                  "window_end": risk_block.get("window_end"), "market": risk_block.get("market")}
                 if risk_block else None),
        "series": series,
        "calendar_ends": ends.isoformat(),
        "future_sfe_count": len(future),
        "calendar_warning": ("SFE calendar: " + "; ".join(warnings) + ". Update data/source/sfe-calendar.json.")
        if warnings else None,
        "show_calendar_note": days_left <= WARN_DAYS,
        "rule": "Every Wednesday during classes, except the first week of classes, finals week, breaks and closed days.",
    }


if __name__ == "__main__":
    import sys
    cal = load_calendar(Path(__file__).resolve().parent.parent / "data" / "source" / "sfe-calendar.json")
    for name, ds in quarter_dates(cal).items():
        print(f"{name}: {', '.join(d.isoformat() for d in ds)}")
    sys.exit(0)
