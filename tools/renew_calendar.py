#!/usr/bin/env python3
"""NYSE holidays and early closes -> data/source/xnys-calendar.json (issue #47).

The pages, the TV and the Worker read that file to tell a holiday from a trading day and to find
early 1 PM closes. NYSE holidays move every year (Good Friday follows Easter, a holiday on a
weekend moves to the Friday or Monday next to it), so they come from the `exchange_calendars`
package, calendar XNYS, which knows the rules. It is needed only on the computer that renews the
file, never on the site or in the checks.

Run (README, "Yearly"):
  python -m venv .venv-cal
  .venv-cal/bin/python -m pip install exchange_calendars        (Windows: .venv-cal\\Scripts\\python)
  .venv-cal/bin/python tools/renew_calendar.py --through 2036

The new file keeps the current file's first day (the club's history since Sept 2026 is read against
these dates), and the script refuses to write a file that starts later or ends sooner than the
current one. Dates in the current file that the package does not know (a one-off closure added by
hand, for example a national day of mourning) are kept, and listed.
Dates after the last year NYSE has announced are worked out from today's rules: check them against
NYSE's list (nyse.com, "Holidays & Trading Hours").
The output matches the file's existing format exactly: with version 4.13.2,
`--start 2026-01-01 --through 2027` reproduces the original 2026-2027 file byte for byte.
"""
import argparse
import datetime
import json
import pathlib
import re
import sys
from zoneinfo import ZoneInfo

OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "source" / "xnys-calendar.json"


def build_calendar(start, end):
    import exchange_calendars as xcals
    import pandas as pd

    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    if end_ts < start_ts:
        raise ValueError(f"end ({end}) is before start ({start})")
    # start and end must be given: by default the package stops one year from today.
    cal = xcals.get_calendar("XNYS", start=start_ts, end=end_ts)
    sessions = {d.strftime("%Y-%m-%d") for d in cal.sessions}
    weekday_holidays = [d.strftime("%Y-%m-%d") for d in pd.date_range(start_ts, end_ts, freq="B")
                        if d.strftime("%Y-%m-%d") not in sessions]
    closes = cal.schedule["close"].dt.tz_convert("America/New_York")
    early_closes = {day.strftime("%Y-%m-%d"): t.strftime("%H:%M")
                    for day, t in closes.items() if (t.hour, t.minute) < (16, 0)}
    return {
        "source": f"exchange_calendars {xcals.__version__} XNYS",
        # The stated range, not the first and last sessions: both ends may be holidays or weekends.
        "range": [start_ts.strftime("%Y-%m-%d"), end_ts.strftime("%Y-%m-%d")],
        "weekday_holidays": weekday_holidays,
        "early_closes": early_closes,
    }


def keep_hand_added(old, new):
    """Copy into `new` every holiday or early close of `old` inside new's range that the package left
    out. Returns the copied dates, so the person renewing can check them."""
    lo, hi = new["range"]
    kept = []
    for d in old.get("weekday_holidays", []):
        if lo <= d <= hi and d not in new["weekday_holidays"] and d not in new["early_closes"]:
            new["weekday_holidays"].append(d)
            kept.append(d)
    for d, t in old.get("early_closes", {}).items():
        if lo <= d <= hi and d not in new["early_closes"] and d not in new["weekday_holidays"]:
            new["early_closes"][d] = t
            kept.append(d)
    new["weekday_holidays"].sort()
    new["early_closes"] = dict(sorted(new["early_closes"].items()))
    return sorted(kept)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--through", type=int, required=True, help="last year to cover, for example 2036")
    ap.add_argument("--start", help="first day, YYYY-MM-DD (default: the current file's first day)")
    ap.add_argument("--out", type=pathlib.Path, default=OUT)
    a = ap.parse_args(argv)
    if not 2000 <= a.through <= 2200:
        sys.exit(f"--through {a.through}: give a four-digit year, for example 2036")
    old = json.loads(a.out.read_text(encoding="utf-8")) if a.out.exists() else None
    this_year = f"{datetime.datetime.now(ZoneInfo('America/New_York')).year}-01-01"
    if a.start and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.start):
        sys.exit(f"--start {a.start}: give a date as YYYY-MM-DD, for example 2026-01-01")
    start = a.start or (old["range"][0] if old else this_year)
    end = f"{a.through}-12-31"
    if old and (start > old["range"][0] or end < old["range"][1]):
        sys.exit(f"refusing: the new file ({start} to {end}) would not cover the current one "
                 f"({old['range'][0]} to {old['range'][1]})")
    cal = build_calendar(start, end)
    kept = keep_hand_added(old, cal) if old else []
    a.out.write_text(json.dumps(cal, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {a.out} ({start} to {end})")
    if kept:
        print("kept from the current file (not in exchange_calendars; check they are still right): " + ", ".join(kept))


if __name__ == "__main__":
    main()
