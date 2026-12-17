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

The new file always starts on January 1 of the current year (New York), so the rest of this year
stays covered. It refuses to write a file that ends sooner than the one it replaces.
Dates after the last year NYSE has announced are worked out from today's rules: a new holiday or a
one-off closure (for example a national day of mourning) is added to `weekday_holidays` by hand,
through a pull request (docs/HANDOFF.md).
The output matches the file's existing format exactly: a renewal with the same version and range
reproduces the old file byte for byte (checked for 4.13.2 and 4.13.4, 2026-2027).
"""
import argparse
import datetime
import json
import pathlib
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--through", type=int, required=True, help="last year to cover, for example 2036")
    ap.add_argument("--start", help="first day, YYYY-MM-DD (default: January 1 of this year, New York)")
    ap.add_argument("--out", type=pathlib.Path, default=OUT)
    a = ap.parse_args(argv)
    start = a.start or f"{datetime.datetime.now(ZoneInfo('America/New_York')).year}-01-01"
    end = f"{a.through}-12-31"
    if a.out.exists():
        old_end = json.loads(a.out.read_text(encoding="utf-8"))["range"][1]
        if end < old_end:
            sys.exit(f"refusing: the new file would end {end}, before the current one ({old_end})")
    text = json.dumps(build_calendar(start, end), indent=1) + "\n"
    a.out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {a.out} ({start} to {end})")


if __name__ == "__main__":
    main()
