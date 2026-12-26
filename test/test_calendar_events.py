"""Checks for tools/snapshot_calendar.py and build.py's calendar_events block (issue #42).
No network: saved, trimmed copies of real responses in test/fixtures/calendar/ (captured Dec 10, 2026).
Run: python3 -m unittest discover -s test -p 'test_*.py'"""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "test" / "fixtures" / "calendar"
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import snapshot_calendar as sc  # noqa: E402
import build  # noqa: E402

NOW = "2026-12-10T05:00:00Z"
TODAY = "2026-12-10"
HOLIDAYS = set(json.loads((ROOT / "data" / "source" / "xnys-calendar.json").read_text())["weekday_holidays"])


def page(sym):
    return (FIX / f"yahoo_quote_{sym}.html").read_text(encoding="utf-8")


def nasdaq(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def ev(sym, typ, date, **kw):
    return {"symbol": sym, "type": typ, "date": date, "source_url": "https://example.com/" + sym,
            "retrieved_at_utc": "2026-12-01T05:00:00Z", **kw}


class YahooPage(unittest.TestCase):
    def test_estimated_date_is_not_confirmed_and_has_no_time(self):
        e = sc.yahoo_earnings(sc.yahoo_calendar(page("AAPL")), "AAPL", "https://finance.yahoo.com/quote/AAPL/", NOW, TODAY)
        self.assertEqual((e["date"], e["confirmed"], e["time"]), ("2027-01-28", False, None))
        self.assertEqual(e["source_url"], "https://finance.yahoo.com/quote/AAPL/")
        self.assertEqual(e["retrieved_at_utc"], NOW)

    def test_announced_date_is_confirmed_with_its_time(self):
        mu = sc.yahoo_earnings(sc.yahoo_calendar(page("MU")), "MU", "u", NOW, TODAY)
        self.assertEqual((mu["date"], mu["confirmed"], mu["time"]), ("2026-12-17", True, "after close"))
        cat = sc.yahoo_earnings(sc.yahoo_calendar(page("CAT")), "CAT", "u", NOW, TODAY)
        self.assertEqual((cat["date"], cat["confirmed"], cat["time"]), ("2027-02-02", True, "before open"))

    def test_fund_page_has_no_calendar(self):
        cal = sc.yahoo_calendar(page("SPY"))
        self.assertIsNone(sc.yahoo_earnings(cal, "SPY", "u", NOW, TODAY))
        self.assertIsNone(sc.yahoo_ex_dividend(cal, "SPY", "u", NOW, TODAY))

    def test_past_ex_date_is_not_upcoming(self):
        # AAPL's page shows its Nov 12 ex-date, already past on Dec 10.
        self.assertIsNone(sc.yahoo_ex_dividend(sc.yahoo_calendar(page("AAPL")), "AAPL", "u", NOW, TODAY))
        e = sc.yahoo_ex_dividend(sc.yahoo_calendar(page("AAPL")), "AAPL", "u", NOW, "2026-11-01")
        self.assertEqual((e["date"], e["amount"], e["pay_date"]), ("2026-11-12", None, "2026-11-16"))

    def test_a_changed_or_blocked_page_is_an_error_not_an_empty_calendar(self):
        with self.assertRaises(ValueError):
            sc.yahoo_calendar("<html><body>Too Many Requests</body></html>")

    def test_estimate_window_keeps_both_ends(self):
        cal = {"earnings": {"earningsDate": [{"raw": 1801170000, "fmt": "2027-01-28"}, {"raw": 1801602000, "fmt": "2027-02-02"}],
                            "isEarningsDateEstimate": True}}
        e = sc.yahoo_earnings(cal, "AAPL", "u", NOW, TODAY)
        self.assertEqual((e["date"], e["date_end"], e["confirmed"]), ("2027-01-28", "2027-02-02", False))

    def test_missing_estimate_flag_is_not_confirmed(self):
        cal = {"earnings": {"earningsDate": [{"raw": 1801170000, "fmt": "2027-01-28"}]}}
        self.assertFalse(sc.yahoo_earnings(cal, "AAPL", "u", NOW, TODAY)["confirmed"])


class Nasdaq(unittest.TestCase):
    def test_earnings_fallback_is_never_confirmed(self):
        ups = sc.nasdaq_earnings(nasdaq("nasdaq_earnings_UPS.json"), "UPS", "u", NOW, TODAY)
        self.assertEqual((ups["date"], ups["confirmed"], ups["time"]), ("2027-01-26", False, None))
        mu = sc.nasdaq_earnings(nasdaq("nasdaq_earnings_MU.json"), "MU", "u", NOW, TODAY)
        self.assertEqual((mu["date"], mu["confirmed"], mu["time"]), ("2026-12-17", False, "after close"))

    def test_no_date_from_zacks(self):
        self.assertIsNone(sc.nasdaq_earnings(nasdaq("nasdaq_earnings_CAT.json"), "CAT", "u", NOW, TODAY))

    def test_dividend_calendar_row(self):
        url = sc.NASDAQ_DIVIDENDS.format(d="2026-12-14")
        rows = sc.nasdaq_dividend_rows(nasdaq("nasdaq_dividends_2026-12-14.json"))
        found = sc.nasdaq_ex_dividends(rows, ["META", "MU"], url, NOW)
        self.assertEqual(len(found), 1)
        e = found[0]
        self.assertEqual((e["symbol"], e["type"], e["date"], e["amount"]), ("META", "ex_dividend", "2026-12-14", "0.525"))
        self.assertEqual((e["pay_date"], e["record_date"], e["declared_date"]), ("2026-12-22", "2026-12-14", "2026-12-03"))
        self.assertEqual(e["source_url"], "https://api.nasdaq.com/api/calendar/dividends?date=2026-12-14")

    def test_class_share_symbols_match(self):
        rows = [{"symbol": "BRK.B", "dividend_Ex_Date": "01/05/2027", "dividend_Rate": 1.5}]
        self.assertEqual(sc.nasdaq_ex_dividends(rows, ["BRK/B"], "u", NOW)[0]["symbol"], "BRK/B")
        self.assertEqual(sc.nasdaq_ex_dividends(rows, ["BRK/A"], "u", NOW), [])

    def test_row_without_an_amount_is_not_a_declared_dividend(self):
        rows = [{"symbol": "META", "dividend_Ex_Date": "12/14/2026", "dividend_Rate": "N/A"}]
        self.assertEqual(sc.nasdaq_ex_dividends(rows, ["META"], "u", NOW), [])

    def test_sessions_skip_weekends_and_holidays(self):
        s = sc.sessions("2026-12-24", 4, HOLIDAYS)
        self.assertEqual(s, ["2026-12-24", "2026-12-28"])


class Collect(unittest.TestCase):
    """collect() with every request answered from the fixtures (or failing on purpose)."""

    def run_collect(self, symbols, previous=(), fail=(), funds=("SPY",)):
        def fake(url):
            if any(f in url for f in fail):
                raise OSError("planted failure")
            for sym in ("AAPL", "MU", "CAT", "SPY"):
                if url == sc.YAHOO_PAGE.format(y=sym):
                    return page(sym)
            for sym in ("UPS", "MU", "CAT"):
                if url == sc.NASDAQ_EARNINGS.format(n=sym):
                    return (FIX / f"nasdaq_earnings_{sym}.json").read_text()
            if url == sc.NASDAQ_DIVIDENDS.format(d="2026-12-14"):
                return (FIX / "nasdaq_dividends_2026-12-14.json").read_text()
            if url.startswith("https://api.nasdaq.com/api/calendar/dividends"):
                return json.dumps({"data": {"calendar": {"rows": []}}})
            if url.startswith("https://finance.yahoo.com/quote/"):
                return page("SPY").replace('"calendarEvents"', '"x"')   # a page with no calendar
            if url.startswith("https://api.nasdaq.com/api/analyst/"):
                return (FIX / "nasdaq_earnings_CAT.json").read_text()   # Zacks has no date
            raise AssertionError(f"unexpected request {url}")
        err = io.StringIO()
        with mock.patch.object(sc, "fetch_text", fake), redirect_stderr(err):
            events = sc.collect(list(symbols), set(funds), list(previous), NOW, TODAY, HOLIDAYS, pause=0)
        return events, err.getvalue()

    def test_every_held_symbol_and_every_event_has_a_source(self):
        events, err = self.run_collect(["AAPL", "MU", "CAT", "SPY", "META", "UPS"])
        # META's fixture page has no calendar and Zacks has no date: the one warning.
        self.assertEqual(err.strip().splitlines(), ["WARNING META: no source has an upcoming earnings date; kept 0 previous event(s)"])
        earn = {e["symbol"]: e for e in events if e["type"] == "earnings"}
        self.assertEqual(set(earn), {"AAPL", "MU", "CAT", "UPS"})
        self.assertNotIn("SPY", earn)                       # funds: no earnings
        self.assertIn("api.nasdaq.com", earn["UPS"]["source_url"])   # Yahoo had none: Nasdaq fallback
        self.assertEqual([(e["symbol"], e["date"]) for e in events if e["type"] == "ex_dividend"], [("META", "2026-12-14")])
        for e in events:
            self.assertTrue(e["source_url"].startswith("https://"), e)
            self.assertGreaterEqual(e["date"], TODAY)

    def test_failed_symbol_keeps_its_previous_events_and_warns(self):
        prev = [ev("AAPL", "earnings", "2027-01-29", confirmed=False),
                ev("AAPL", "earnings", "2026-11-01", confirmed=True),            # past: dropped
                ev("TSLA", "earnings", "2027-01-27", confirmed=False)]           # no longer held: dropped
        events, err = self.run_collect(["AAPL", "MU"], prev, fail=("quote/AAPL", "analyst/AAPL"))
        aapl = [e for e in events if e["symbol"] == "AAPL"]
        self.assertEqual(aapl, [prev[0]])                                     # unchanged, old retrieved_at_utc
        self.assertIn("WARNING AAPL: earnings date fetch failed; kept 1 previous event(s)", err)
        self.assertFalse(any(e["symbol"] == "TSLA" for e in events))
        self.assertTrue(any(e["symbol"] == "MU" and e["retrieved_at_utc"] == NOW for e in events))

    def test_failed_dividend_day_keeps_that_days_previous_event(self):
        prev = [ev("META", "ex_dividend", "2026-12-14", amount="0.525"), ev("MU", "ex_dividend", "2026-12-29", amount="0.15")]
        events, err = self.run_collect(["META", "MU"], prev, fail=("dividends?date=2026-12-14",))
        divs = [(e["symbol"], e["date"], e["retrieved_at_utc"]) for e in events if e["type"] == "ex_dividend"]
        # Dec 14 failed: META's previous row is kept. Dec 29 answered with no MU row: MU's is gone.
        self.assertEqual(divs, [("META", "2026-12-14", "2026-12-01T05:00:00Z")])
        self.assertIn("WARNING Nasdaq dividend calendar 2026-12-14 failed", err)

    def test_nasdaq_timeouts_leave_time_to_save_yahoo_and_previous_dates(self):
        # The Pages step stops at 300 seconds. Charge each failed batch its full socket timeout.
        import math
        calls = []
        def fetch(req, timeout):
            if "finance.yahoo.com" in req.full_url:
                return io.BytesIO(page("MU").encode())
            calls.append(timeout)
            raise TimeoutError("Nasdaq did not answer")

        prev = ev("MU", "ex_dividend", "2026-12-29", amount="0.15")
        with mock.patch.object(sc.urllib.request, "urlopen", fetch), redirect_stderr(io.StringIO()):
            events = sc.collect(["MU"], set(), [prev], NOW, TODAY, HOLIDAYS, pause=0)
        self.assertIn(prev, events)
        self.assertTrue(any(e["type"] == "earnings" and e["date"] == "2026-12-17" for e in events))
        self.assertLess(math.ceil(len(calls) / sc.DAY_WORKERS) * (max(calls) + sc.PAUSE), 300)

    def test_every_source_down_never_raises(self):
        prev = [ev("MU", "earnings", "2026-12-17", confirmed=True)]
        events, err = self.run_collect(["MU", "SPY"], prev, fail=("https://",))
        self.assertEqual(events, prev)
        self.assertIn("WARNING", err)


class Freshness(unittest.TestCase):
    def test_only_retained_rows_do_not_reset_the_age_of_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "calendar-events.json"
            previous = [ev("MU", "earnings", "2027-03-24")]
            f.write_text(json.dumps({"collected_at_utc": NOW, "events": previous}))
            with mock.patch.object(sc, "OUT", f), mock.patch.object(sc, "collect", return_value=previous):
                sc.main([])
            self.assertEqual(json.loads(f.read_text())["collected_at_utc"], NOW)

    def test_once_a_day_gate(self):
        import datetime
        tmp = Path(tempfile.mkdtemp())
        try:
            f = tmp / "calendar-events.json"
            now = datetime.datetime(2026, 12, 10, 15, 0, tzinfo=datetime.timezone.utc)
            self.assertFalse(sc.fresh(f, 20, now))                        # no file yet
            f.write_text(json.dumps({"collected_at_utc": "2026-12-10T05:00:00Z"}))
            self.assertTrue(sc.fresh(f, 20, now))                         # 10 hours old
            self.assertFalse(sc.fresh(f, 20, now + datetime.timedelta(hours=11)))
            f.write_text("not json")
            self.assertFalse(sc.fresh(f, 20, now))
        finally:
            shutil.rmtree(tmp)


class BuildWindow(unittest.TestCase):
    CAL = {"schema": "calendar-events.v1", "collected_at_utc": NOW, "events": [
        ev("MU", "earnings", "2026-12-09"),                  # yesterday
        ev("MU", "earnings", "2026-12-10"),                  # today: in
        ev("META", "ex_dividend", "2027-02-08", amount="0.525"),   # day 60: in
        ev("MSFT", "ex_dividend", "2027-02-09", amount="0.98"),    # day 61: out
        ev("TSLA", "earnings", "2026-12-20"),                # not held: out
        ev("AAPL", "split", "2026-12-20"),                   # unknown type: out
        {**ev("CAT", "earnings", "2026-12-20"), "source_url": ""},  # no source: out
    ]}

    def test_sixty_day_window_held_symbols_with_a_source(self):
        with redirect_stderr(io.StringIO()) as err:
            b = build.calendar_events_block(self.CAL, {"MU", "META", "MSFT", "AAPL", "CAT"}, TODAY)
        self.assertEqual([(e["symbol"], e["date"]) for e in b["events"]], [("MU", "2026-12-10"), ("META", "2027-02-08")])
        self.assertEqual((b["from"], b["to"], b["days"], b["collected_at_utc"]), (TODAY, "2027-02-08", 60, NOW))
        self.assertIn("CAT earnings 2026-12-20 has no source_url", err.getvalue())

    def test_no_file_no_block(self):
        self.assertIsNone(build.calendar_events_block(None, {"MU"}, TODAY))


class BuildWithCalendar(unittest.TestCase):
    """The real build on a scratch copy: a declared future ex-date is shown, never counted as earned."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-cal-"))
        shutil.copy(ROOT / "build.py", self.tmp)
        shutil.copytree(ROOT / "tools", self.tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data", self.tmp / "data")
        (self.tmp / "web").mkdir()
        self.src = self.tmp / "data" / "source"
        newest = max(q["provider_update_at_utc"] for q in json.loads((self.src / "quotes-current.json").read_text())["quotes"])
        sys.path.insert(0, str(ROOT / "tools"))
        import extras
        import datetime
        self.today = extras.et_date(newest)
        self.ex = (datetime.date.fromisoformat(self.today) + datetime.timedelta(days=5)).isoformat()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, *args):
        out = self.tmp / "out.json"
        r = subprocess.run([sys.executable, "build.py", *args, "--out", str(out)], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(out.read_text())

    def test_future_ex_date_is_listed_in_both_payloads_but_not_earned(self):
        before = self.build()["dividends"]
        (self.src / "calendar-events.json").write_text(json.dumps({"schema": "calendar-events.v1", "collected_at_utc": NOW,
            "events": [ev("AAPL", "ex_dividend", self.ex, amount="0.27"), ev("MU", "earnings", self.ex, confirmed=False)]}))
        for args in ((), ("--public",)):
            p = self.build(*args)
            self.assertEqual([(e["symbol"], e["type"]) for e in p["calendar_events"]["events"]],
                             [("AAPL", "ex_dividend"), ("MU", "earnings")], args)
            self.assertFalse(any(d["ex_date"] == self.ex for d in p["dividends"]), args)
        self.assertEqual(self.build()["dividends"], before)

    def test_build_without_the_file(self):
        (self.src / "calendar-events.json").unlink(missing_ok=True)
        self.assertIsNone(self.build()["calendar_events"])


class CommittedFile(unittest.TestCase):
    def test_committed_calendar_follows_the_schema(self):
        f = ROOT / "data" / "source" / "calendar-events.json"
        d = json.loads(f.read_text())
        self.assertEqual(d["schema"], "calendar-events.v1")
        for e in d["events"]:
            self.assertIn(e["type"], ("earnings", "ex_dividend"))
            self.assertTrue(e["source_url"].startswith("https://"), e)
            self.assertTrue(e["retrieved_at_utc"].endswith("Z"), e)
            if e["type"] == "earnings":
                self.assertIsInstance(e["confirmed"], bool)
            else:
                self.assertNotIn("status", e)                  # a date, never "earned" or "paid"
                self.assertNotIn("total", e)


if __name__ == "__main__":
    unittest.main()
