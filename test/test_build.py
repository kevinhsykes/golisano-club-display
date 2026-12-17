"""build.py guards, run against a scratch copy of the inputs: python3 -m unittest discover -s test -p 'test_*.py'"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402


class BuildGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-build-"))
        shutil.copy(ROOT / "build.py", self.tmp)
        shutil.copytree(ROOT / "tools", self.tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data", self.tmp / "data")
        (self.tmp / "web").mkdir()
        self.src = self.tmp / "data" / "source"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self):
        return subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                              capture_output=True, text=True)

    def edit(self, name, fn):
        p = self.src / name
        d = json.loads(p.read_text())
        fn(d)
        p.write_text(json.dumps(d))

    def test_builds_as_committed(self):
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_daily_spy_is_the_spy_close_on_each_date(self):
        # web/analytics.js dayRows() sets the club's day beside SPY's from daily.spy: one value per point,
        # none for the 9:45 AM statement point, and each the SPY close the daily series valued SPY at that
        # day. Check: SPY's value that day (weight x value) / daily.spy is a whole number of shares. A list
        # shifted by one day, or a close from another source, gives fractional shares.
        shutil.copytree(ROOT / "web" / "data" / "history", self.tmp / "web" / "data" / "history")
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads((self.tmp / "out.json").read_text())["daily"]
        self.assertIsNotNone(d)
        self.assertEqual(len(d["spy"]), len(d["dates"]))
        self.assertIsNone(d["spy"][0])
        for i in range(1, len(d["dates"])):
            px, w, v = d["spy"][i], d["weight"]["SPY"][i], float(d["value"][i])
            self.assertIsNotNone(px, d["dates"][i])
            shares = w * v / px
            self.assertAlmostEqual(shares, round(shares), delta=0.01, msg=f'{d["dates"][i]}: {shares} SPY shares')

    def test_saved_snapshot_without_a_held_symbol_is_skipped_not_fatal(self):
        # A snapshot saved after the MU/CAT buy but before they were recorded (no MU/CAT quotes).
        cur = json.loads((self.src / "quotes-current.json").read_text())
        stale = {**cur, "collected_at_utc": "2026-11-11T18:32:11Z",
                 "quotes": [{**q, "provider_update_at_utc": "2026-11-11T18:32:00Z"} for q in cur["quotes"] if q["symbol"] not in ("MU", "CAT")]}
        self.edit("historical-quotes.json", lambda h: h.append(stale))
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipped", r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        self.assertNotIn("2026-11-11T18:32:00Z", [h["as_of_utc"] for h in out["history"]])

    def test_current_quotes_missing_a_holding_refuses(self):
        self.edit("quotes-current.json", lambda d: d.update(quotes=[q for q in d["quotes"] if q["symbol"] != "MU"]))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("MU", r.stderr)

    def test_trade_after_the_newest_quote_refuses(self):
        # Derive the time from the saved quotes: a fixed date stops being "late" once newer quotes land.
        cur = json.loads((self.src / "quotes-current.json").read_text())
        newest = max(datetime.datetime.fromisoformat(q["provider_update_at_utc"].replace("Z", "+00:00"))
                     for q in cur["quotes"])
        late = newest + datetime.timedelta(minutes=5)

        def add(d):
            d["transactions"].append({"id": "late", "type": "buy", "symbol": "AAPL", "trade_date": late.date().isoformat(),
                                      "executed_at_utc": late.strftime("%Y-%m-%dT%H:%M:%SZ"), "shares": "1", "price": "355",
                                      "fees": None, "status": "confirmed"})
        self.edit("positions.json", add)
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("after the newest saved quote", r.stderr)

    def test_unconfirmed_trade_refuses(self):
        self.edit("positions.json", lambda d: d["transactions"][0].update(status="pending_fill"))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pending_fill", r.stderr)

    def write_spy_history(self, last):
        d = self.tmp / "web" / "data" / "history"
        d.mkdir(parents=True, exist_ok=True)
        (d / "SPY.json").write_text(json.dumps({"symbol": "SPY", "closes": [{"date": "2026-01-02", "close": 1},
                                                                           {"date": last, "close": 1}]}))

    def test_fresh_price_history_does_not_warn(self):
        today = datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        self.write_spy_history(today)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("price history", r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        self.assertEqual(out["price_history"], {"spy_last_close_date": today})

    def test_stale_price_history_warns_but_builds(self):
        self.write_spy_history("2026-01-05")
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)   # a warning only: a failure would stop deploys
        self.assertIn("WARNING: SPY price history ends 2026-01-05", r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        self.assertEqual(out["price_history"], {"spy_last_close_date": "2026-01-05"})

    def build_in_actions(self):
        gh_out = self.tmp / "gh_output"
        gh_out.write_text("")
        env = {**os.environ, "GITHUB_ACTIONS": "true", "GITHUB_OUTPUT": str(gh_out)}
        r = subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                           capture_output=True, text=True, env=env)
        return r, gh_out.read_text()

    def test_stale_price_history_sets_the_workflow_output(self):
        # pages.yml opens the "Price history stale" issue from this output.
        self.write_spy_history("2026-01-05")
        r, gh_out = self.build_in_actions()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("history_stale=true", gh_out.splitlines())
        self.assertIn("::warning title=Price history stale::SPY price history ends 2026-01-05", r.stdout)

    def test_fresh_price_history_leaves_the_workflow_output_empty(self):
        self.write_spy_history(datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat())
        r, gh_out = self.build_in_actions()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(gh_out, "")
        self.assertNotIn("::warning", r.stdout)


    def test_trade_without_a_source_refuses(self):
        self.edit("positions.json", lambda d: d["transactions"][0].update(source=" "))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("`source` is empty", r.stderr)

    def test_estimated_trade_without_a_price_note_refuses(self):
        def drop(d):
            t = next(t for t in d["transactions"] if t.get("estimated"))
            t.pop("price_note")
        self.edit("positions.json", drop)
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("needs a `price_note`", r.stderr)

    def test_dividend_on_shares_bought_on_the_ex_date_refuses(self):
        # MU was first bought on 2026-11-11 (7 shares): a dividend going ex that day earns nothing.
        (self.src / "dividends.json").write_text(json.dumps(
            {"events": [{"symbol": "MU", "ex_date": "2026-11-11", "amount_per_share": "0.15", "shares": "7"}]}))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("dividend MU 2026-11-11", r.stderr)

    def test_dividends_file_that_follows_the_rules_builds(self):
        # Includes an announced dividend dated a year ahead: listed, not counted, so the build runs.
        (self.src / "dividends.json").write_text(json.dumps(
            {"events": [{"symbol": "MU", "ex_date": "2026-11-12", "amount_per_share": "0.15", "shares": "7"},
                        {"symbol": "AAPL", "ex_date": "2026-11-12", "amount_per_share": "0.27"},
                        {"symbol": "AAPL", "ex_date": "2027-12-10", "amount_per_share": "0.27", "status": "announced"}]}))
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_announced_dividend_counted_as_paid_refuses(self):
        (self.src / "dividends.json").write_text(json.dumps(
            {"events": [{"symbol": "AAPL", "ex_date": "2027-12-10", "amount_per_share": "0.27", "status": "paid"}]}))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("dividend AAPL 2027-12-10: counted as earned or paid", r.stderr)


class DataChecks(unittest.TestCase):
    """build.check_data on the committed positions.json, with one planted mistake at a time."""
    POSITIONS = json.loads((ROOT / "data" / "source" / "positions.json").read_text())
    NEWEST = "2026-12-09T21:00:02Z"  # 4:00 PM ET on Dec 9

    def check(self, dividends=None, positions=None):
        return build.check_data(positions or self.POSITIONS, self.NEWEST, dividends)

    def test_committed_data_passes(self):
        self.assertEqual(self.check(), [])

    def test_missing_source_is_named(self):
        p = json.loads(json.dumps(self.POSITIONS))
        p["transactions"][1].pop("source")
        problems = self.check(positions=p)
        self.assertEqual(len(problems), 1)
        self.assertIn(p["transactions"][1]["id"], problems[0])

    def test_dividend_counts_only_shares_held_before_the_ex_date(self):
        def div(ex, shares):
            return {"events": [{"symbol": "MU", "ex_date": ex, "amount_per_share": "0.15", "shares": shares}]}
        self.assertEqual(self.check(div("2026-11-12", "7")), [])
        self.assertEqual(self.check(div("2026-11-11", "0")), [])
        self.assertIn("only 0 were held", self.check(div("2026-11-11", "7"))[0])
        self.assertIn("only 0 were held", self.check(div("2026-11-10", "1"))[0])

    def test_sold_shares_do_not_count_after_the_sale(self):
        # All 20 DOCN shares were sold on Dec 9 (afternoon); held the night before, gone after.
        div = lambda ex: {"symbols": {"DOCN": [{"ex_date": ex, "amount": "0.01", "shares": "20"}]}}
        self.assertEqual(self.check(div("2026-12-09")), [])
        self.assertEqual(self.check(div("2026-12-08")), [])

    def test_announced_dividend_is_allowed_but_not_counted(self):
        # An announced dividend (ex-date after the newest quote) is normal data: it must never stop
        # the scheduled price refresh. Counting it as earned or paid is the mistake.
        div = lambda **kw: {"events": [{"symbol": "AAPL", "ex_date": "2026-12-10", "amount_per_share": "0.27", **kw}]}
        self.assertEqual(self.check(div()), [])
        self.assertEqual(self.check(div(status="announced")), [])
        for counted in ({"status": "earned"}, {"status": "Paid"}, {"status": "received"}, {"total": "2.70"}):
            problems = self.check(div(**counted))
            self.assertEqual(len(problems), 1, counted)
            self.assertIn("counted as earned or paid, but its ex-date is after the newest saved quote (2026-12-09)",
                          problems[0])
        # A quote saved at 8 PM ET Dec 9 is Dec 10 in UTC, but still Dec 9 in New York.
        self.assertIn("(2026-12-09)", build.check_data(self.POSITIONS, "2026-12-10T01:00:00Z", div(status="paid"))[0])
        # Once the ex-date has passed, an earned dividend is fine.
        self.assertEqual(self.check({"events": [{"symbol": "AAPL", "ex_date": "2026-12-09", "status": "earned"}]}), [])


class PriceHistoryAge(unittest.TestCase):
    """Session counting against the NYSE calendar in data/source/xnys-calendar.json."""
    CAL = json.loads((ROOT / "data" / "source" / "xnys-calendar.json").read_text())

    def test_weekend_and_holiday_are_not_sessions(self):
        # Wed 2026-11-25 close; Thanksgiving 11-26 is a holiday; Fri 11-27 is a session; weekend; today Mon 11-30.
        self.assertEqual(build.sessions_after("2026-11-25", "2026-11-30", self.CAL), 1)

    def test_today_is_not_counted(self):
        self.assertEqual(build.sessions_after("2026-11-30", "2026-12-01", self.CAL), 0)

    def test_limit_is_more_than_five_sessions(self):
        hist = Path(tempfile.mkdtemp(prefix="club-hist-"))
        self.addCleanup(shutil.rmtree, hist)
        old = build.HISTORY_DIR
        build.HISTORY_DIR = hist
        self.addCleanup(setattr, build, "HISTORY_DIR", old)

        def status(last, today):
            (hist / "SPY.json").write_text(json.dumps({"closes": [{"date": last, "close": 1}]}))
            return build.price_history_status(self.CAL, today=today)

        # Mon 2026-11-30 close; Tue-Mon is five sessions (12-01..12-07) before Tue 12-08: no warning.
        self.assertEqual(status("2026-11-30", "2026-12-08"), ({"spy_last_close_date": "2026-11-30"}, None))
        # One more session (Tue 12-08) before Wed 12-09: six sessions, so warn.
        _, warning = status("2026-11-30", "2026-12-09")
        self.assertIn("6 NYSE sessions ago", warning)


if __name__ == "__main__":
    unittest.main()
