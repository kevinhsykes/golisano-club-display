"""Checks for tools/renew_calendar.py (issue #47) that need no exchange_calendars package: a renewal
never shortens the file and never drops a closure added by hand.
Run: python3 -m unittest discover -s test -p 'test_*.py'"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import renew_calendar as rc  # noqa: E402


class RenewCalendar(unittest.TestCase):
    def test_a_closure_added_by_hand_is_kept_inside_the_range_only(self):
        old = {"range": ["2026-01-01", "2036-12-31"], "weekday_holidays": ["2026-01-01", "2030-06-05", "2040-01-02"],
               "early_closes": {"2026-12-24": "13:00", "2031-07-07": "13:00"}}
        new = {"range": ["2026-01-01", "2036-12-31"], "weekday_holidays": ["2026-01-01", "2030-07-04"],
               "early_closes": {"2026-12-24": "13:00"}}
        self.assertEqual(rc.keep_hand_added(old, new), ["2030-06-05", "2031-07-07"])
        self.assertEqual(new["weekday_holidays"], ["2026-01-01", "2030-06-05", "2030-07-04"])
        self.assertEqual(list(new["early_closes"]), ["2026-12-24", "2031-07-07"])

    def test_a_renewal_that_starts_later_or_ends_sooner_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cal.json"
            out.write_text(json.dumps({"range": ["2026-01-01", "2036-12-31"]}), encoding="utf-8")
            for args in (["--through", "2030"], ["--start", "2027-01-01", "--through", "2036"]):
                with self.assertRaises(SystemExit) as stop:
                    rc.main(args + ["--out", str(out)])
                self.assertIn("refusing", str(stop.exception.code))
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), {"range": ["2026-01-01", "2036-12-31"]})


if __name__ == "__main__":
    unittest.main()
