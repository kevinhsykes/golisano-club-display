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
sys.path.insert(0, str(ROOT / "tools"))
import daily as daily_mod  # noqa: E402
import risk  # noqa: E402


def official_closes(hist, cal):
    """{symbol: {ymd: close}}: the settled Yahoo closes in a history directory (tools/risk.py load_closes)."""
    return {p.stem.replace("-", "/"): {d.isoformat(): c for d, c in risk.load_closes(hist, p.stem, cal) or []}
            for p in Path(hist).glob("*.json")}


def closing_snapshots(src, cal):
    """{ymd: {symbol: price}} from the last saved snapshot at or after each session's close (by the clock,
    as build.py decides it): the documented stand-in while an official close is not published."""
    snaps = json.loads((src / "historical-quotes.json").read_text()) + [json.loads((src / "quotes-current.json").read_text())]
    out = {}
    for snap in sorted((x for x in snaps if x["quotes"]), key=lambda x: max(q["provider_update_at_utc"] for q in x["quotes"])):
        newest = max(q["provider_update_at_utc"] for q in snap["quotes"])
        day = datetime.datetime.fromisoformat(newest.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()
        if newest >= daily_mod.close_utc(day, cal):
            out[day] = {q["symbol"]: float(q["price"]) for q in snap["quotes"]}
    return out


def no_ci_env():
    """The environment without GitHub Actions' variables: a scratch build with lagging history must not
    set history_stale=true for the real workflow (build.py report_stale_history)."""
    return {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GITHUB_OUTPUT")}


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

    def check_finished_days(self, out, hist, min_official=55):
        """Every finished day of `daily`, checked independently of build.py (decision D15):
        - value == sum over every holding held at that close of shares x its official close (any holding,
          not only SPY), or the saved closing snapshot's price where the official close is not published yet;
        - daily.spy == SPY's official close, or that same documented stand-in;
        - a day without an official close comes after the newest official one: only history that lags (the
          automatic refresh keeps deploying when tools/snapshot_history.py fails) can leave one, never a gap.
        Returns the days that used a stand-in."""
        d = out["daily"]
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        positions = json.loads((self.src / "positions.json").read_text())
        official, saved = official_closes(hist, cal), closing_snapshots(self.src, cal)
        self.assertEqual(len(d["spy"]), len(d["dates"]))
        self.assertIsNone(d["spy"][0])
        newest_spy = max(official["SPY"])
        stand_ins, finished = [], 0
        for i in range(1, len(d["dates"])):
            day = d["dates"][i]
            held, _ = build.holdings_at(positions, daily_mod.close_utc(day, cal))
            total = 0.0
            for sym, n in held.items():
                px = official.get(sym, {}).get(day)
                if px is None:
                    self.assertGreater(day, max(official.get(sym) or {"": ""}), f"{day} {sym}: no official close")
                    self.assertIn(sym, saved.get(day, {}), f"{day} {sym}: neither an official close nor a saved closing snapshot")
                    px = saved[day][sym]
                    stand_ins.append((sym, day))
                total += float(n) * px
            self.assertAlmostEqual(float(d["value"][i]), total, delta=0.006, msg=f"{day}: value vs shares x official closes")
            spy = official["SPY"].get(day)
            if spy is None:
                self.assertGreater(day, newest_spy, f"{day}: SPY has no official close but a later day has")
                spy = saved[day]["SPY"]
            else:
                finished += 1
            self.assertEqual(d["spy"][i], spy, f"{day}: daily.spy {d['spy'][i]} is not the official close {spy}")
        self.assertGreaterEqual(finished, min_official)
        return stand_ins

    def test_daily_spy_is_the_spy_close_on_each_date(self):
        # Decision D15: a finished session is valued at Yahoo's official close. web/analytics.js dayRows()
        # sets the club's day beside SPY's from daily.spy: one value per point, none for the 9:45 AM
        # statement point, and on every finished date exactly SPY's official close in web/data/history/SPY.json
        # (after the closing auction), never a saved 4:00 PM quote (Nov 30: $731.66 saved, $732.92 official).
        # Every holding is checked the same way (shares x official close), not only SPY.
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        self.check_finished_days(out, hist)
        d = out["daily"]
        self.assertEqual(d["spy"][d["dates"].index("2026-11-30")], 732.92)

    def test_saved_snapshot_stands_in_until_the_official_close_is_published(self):
        # SPY's history fetched at 4:05 PM ET on the newest day that has a saved closing snapshot: that bar
        # is provisional (tools/risk.py), so the saved closing snapshot values that session, the build says
        # so, and `history` agrees to the cent. Bars after that day are cut, so this always checks a day.
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        doc = json.loads((hist / "SPY.json").read_text())
        have = {c["date"] for c in doc["closes"]}
        last = max(day for day in closing_snapshots(self.src, cal) if day in have)
        doc["closes"] = [c for c in doc["closes"] if c["date"] <= last]
        close = datetime.datetime.fromisoformat(daily_mod.close_utc(last, cal).replace("Z", "+00:00"))
        doc["as_of_utc"] = close.strftime("%Y-%m-%dT%H:%M:%SZ")
        doc["retrieved_at_utc"] = (close + datetime.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        doc["closes"][-1]["close"] = 1.0          # a provisional bar must never be used
        (hist / "SPY.json").write_text(json.dumps(doc))
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        d, h = out["daily"], out["history"]
        saved = closing_snapshots(self.src, cal)[last]["SPY"]
        i = d["dates"].index(last)
        self.assertEqual(d["spy"][i], saved)
        self.assertNotIn(1.0, d["spy"])
        self.assertIn(f"daily SPY: no official close for {last} yet; saved snapshot {saved} used", r.stderr)
        pt = [p for p in h if p["kind"] == "close" and p["date"] == last][-1]
        self.assertEqual(float(pt["spy"]), saved)
        self.assertAlmostEqual(float(pt["value"]), float(d["value"][i]), places=2)

    def check_previous_closes(self, out, hist, min_checked=40):
        """web/analytics.js liveDayOk drops today's row when the quotes' SPY previous close (Yahoo's official
        close) is more than 0.05% from daily.spy on the day before. Checked on every day before whose SPY
        close is official; a stand-in (history lagging) is a saved price and may differ, as documented."""
        d = out["daily"]
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        official = official_closes(hist, cal)["SPY"]
        spy = dict(zip(d["dates"][2:], d["spy"][2:]))
        snaps = json.loads((self.src / "historical-quotes.json").read_text()) + [json.loads((self.src / "quotes-current.json").read_text())]
        checked = 0
        for s in snaps:
            q = next((q for q in s["quotes"] if q["symbol"] == "SPY" and q.get("previous_close")), None)
            if not q:
                continue
            day = datetime.datetime.fromisoformat(q["provider_update_at_utc"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()
            prev = max((x for x in spy if x < day), default=None)
            if prev is None or prev not in official:
                continue
            self.assertLessEqual(abs(float(q["previous_close"]) / spy[prev] - 1), 0.0005, f"{day}: previous close {q['previous_close']} vs daily.spy {prev} {spy[prev]}")
            checked += 1
        self.assertGreaterEqual(checked, min_checked)

    def test_quote_previous_close_is_the_saved_close_before_it(self):
        # Before D15, Dec 1 failed: previous close $732.92 against the saved 4:00 PM $731.66 (0.172%), so
        # today's row vanished all day after a pre-auction snapshot.
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.check_previous_closes(json.loads((self.tmp / "out.json").read_text()), hist)

    def test_lagging_history_uses_the_documented_stand_in_and_the_checks_accept_it(self):
        # The automatic refreshes (pages.yml, tools/fleet_refresh.sh) deploy new quotes even when
        # tools/snapshot_history.py fails, and run these tests first. With every history file two sessions
        # behind, the build must still succeed with the saved closing snapshots standing in (logged), and
        # the same checks the real data runs must pass, so a lagging history never blocks a quote deploy.
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        spy_days = sorted(c["date"] for c in json.loads((hist / "SPY.json").read_text())["closes"])
        cut = spy_days[-3]                        # keep closes through the third-newest session
        for p in hist.glob("*.json"):
            doc = json.loads(p.read_text())
            doc["closes"] = [c for c in doc["closes"] if c["date"] <= cut]
            when = datetime.datetime.fromisoformat(daily_mod.close_utc(cut, cal).replace("Z", "+00:00"))
            doc["as_of_utc"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            doc["retrieved_at_utc"] = (when + datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
            p.write_text(json.dumps(doc))
        r = subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                           capture_output=True, text=True, env=no_ci_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        stand_ins = self.check_finished_days(out, hist)
        self.check_previous_closes(out, hist)
        lagged = [day for day in out["daily"]["dates"] if day > cut]
        self.assertTrue(lagged, "the scratch history should lag the saved closing snapshots")
        self.assertIn(("SPY", lagged[0]), stand_ins)
        self.assertIn(f"daily SPY: no official close for {lagged[0]} yet; saved snapshot", r.stderr)

    def test_overview_quotes_use_the_settled_official_close(self):
        # Decision D15 for the overview: replay Dec 10 as the newest session, with its official closes settled
        # (history fetched 4:30 PM). The saved 4:00 PM quotes put the holdings at $95,343.28 and SPY's day at
        # -2.90%; the official closes give $95,331.29 and -2.93%, the figures `daily` and `history` show. The
        # quotes the overview and the holdings read must carry the official close and keep previous_close.
        day = "2026-12-10"
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        snaps = json.loads((self.src / "historical-quotes.json").read_text())
        newest = lambda x: max(q["provider_update_at_utc"] for q in x["quotes"])
        current = [x for x in snaps if newest(x)[:10] == day and newest(x) >= daily_mod.close_utc(day, cal)][-1]
        (self.src / "quotes-current.json").write_text(json.dumps(current))
        (self.src / "historical-quotes.json").write_text(json.dumps([x for x in snaps if newest(x) < newest(current)]))
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        for p in hist.glob("*.json"):
            doc = json.loads(p.read_text())
            doc["closes"] = [c for c in doc["closes"] if c["date"] <= day]
            doc["as_of_utc"], doc["retrieved_at_utc"] = "2026-12-10T21:00:00Z", "2026-12-10T21:30:00Z"
            p.write_text(json.dumps(doc))
        self.edit("positions.json", lambda d: d.update(transactions=[t for t in d["transactions"] if t["executed_at_utc"] <= newest(current)]))
        r = subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                           capture_output=True, text=True, env=no_ci_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        quotes = {q["symbol"]: q for q in out["quotes"]["items"]}
        official = official_closes(hist, cal)
        saved = {q["symbol"]: q for q in current["quotes"]}
        for sym, q in quotes.items():
            self.assertEqual(float(q["price"]), official[sym][day], sym)
            self.assertEqual(q["previous_close"], saved[sym]["previous_close"], sym)
        value = sum(float(h["shares"]) * float(quotes[h["symbol"]]["price"]) for h in out["holdings"])
        self.assertAlmostEqual(value, 95331.29, delta=0.006)
        self.assertEqual(out["daily"]["dates"][-1], day)
        self.assertAlmostEqual(value, float(out["daily"]["value"][-1]), delta=0.006)
        spy = quotes["SPY"]
        self.assertEqual(round(100 * (float(spy["price"]) / float(spy["previous_close"]) - 1), 2), -2.93)
        old = sum(float(h["shares"]) * float(saved[h["symbol"]]["price"]) for h in out["holdings"])
        self.assertAlmostEqual(old, 95343.28, delta=0.006)          # what the overview showed before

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


class Pitches(unittest.TestCase):
    """data/source/pitches.json (decision D14): a member is named only as a pitch presenter, and only with
    their own consent recorded in the row; nothing else about a member is recorded."""
    POSITIONS = json.loads((ROOT / "data" / "source" / "positions.json").read_text())
    DOC = json.loads((ROOT / "data" / "source" / "pitches.json").read_text())
    TODAY = "2026-12-17"

    def row(self, **kw):
        base = {"id": "MU-x", "symbol": "MU", "source": "test",
                "presenters": [{"name": "A Member", "consent": {"given_by": "A Member", "date": "2026-12-17", "source": "chat"}}]}
        return {"pitches": [base | kw]}

    def check(self, doc):
        return build.check_pitches(self.POSITIONS, doc, self.TODAY)

    def test_committed_pitches_pass(self):
        # against the real date, so a consent recorded after Dec 17 still passes
        today = datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        self.assertEqual(build.check_pitches(self.POSITIONS, self.DOC, today), [])
        self.assertTrue(all(w["consent"]["given_by"] == w["name"] for p in self.DOC["pitches"] for w in p["presenters"]))

    def test_a_well_formed_row_passes(self):
        self.assertEqual(self.check(self.row(trade_ids=["2026-11-11-buy-MU"], pitched_on=None, thesis=None, vote=None, deck_url=None)), [])

    def test_presenter_without_consent_refuses(self):
        for who in ({"name": "A Member"}, {"name": "A Member", "consent": None},
                    {"name": "A Member", "consent": {"given_by": "A Member", "date": "2026-12-17"}}):
            problems = self.check(self.row(presenters=[who]))
            self.assertEqual(len(problems), 1, who)
            self.assertIn("A Member has no consent record", problems[0])

    def test_consent_must_be_the_members_own(self):
        problems = self.check(self.row(presenters=[{"name": "A Member", "consent": {"given_by": "Someone Else", "date": "2026-12-17", "source": "chat"}}]))
        self.assertEqual(len(problems), 1)
        self.assertIn("each member gives their own consent", problems[0])

    def test_consent_dated_after_today_refuses(self):
        problems = self.check(self.row(presenters=[{"name": "A Member", "consent": {"given_by": "A Member", "date": "2026-12-18", "source": "chat"}}]))
        self.assertIn("not after today", problems[0])

    def test_nothing_else_about_a_member_is_allowed(self):
        for extra in ({"email": "a@example.edu"}, {"student_id": "123"}, {"phone": "555"}, {"grade": "A"}):
            who = {"name": "A Member", "consent": {"given_by": "A Member", "date": "2026-12-17", "source": "chat"}} | extra
            problems = self.check(self.row(presenters=[who]))
            self.assertEqual(len(problems), 1, extra)
            self.assertIn("only `name` and `consent` are allowed", problems[0])
        self.assertIn("unknown fields ['email']", self.check(self.row(email="a@example.edu"))[0])

    def test_nested_fields_are_checked(self):
        # council (Astra): extra fields inside a vote, or an object as a consent source, used to be published
        self.assertIn("only", self.check(self.row(vote={"result": "passed", "email": "a@example.edu"}))[0])
        self.assertIn("whole number", self.check(self.row(vote={"result": "passed", "for": "7 incl. A Member"}))[0])
        who = {"name": "A Member", "consent": {"given_by": "A Member", "date": "2026-12-17", "source": {"email": "a@example.edu"}}}
        self.assertIn("must be text", self.check(self.row(presenters=[who]))[0])
        self.assertEqual(self.check(self.row(vote={"result": "passed", "for": 7, "against": 2, "abstain": 0, "date": "2026-11-10"})), [])

    def test_free_text_names_only_this_rows_presenters(self):
        # council (Astra): with the presenters removed, the source still named the member
        problems = self.check(self.row(presenters=[], source="Kevin Sykes in chat: he pitched MU"))
        self.assertTrue(any("names 'Kevin Sykes'" in x for x in problems), problems)
        self.assertEqual(self.check(self.row(source="A Member in chat: pitched Micron Technology")), [])
        self.assertTrue(any("email address" in x for x in self.check(self.row(source="ask a@example.edu"))))
        self.assertTrue(any("long number" in x for x in self.check(self.row(thesis="student 12345678"))))

    def test_unknown_symbol_or_trade_refuses(self):
        self.assertIn("not in positions.json", self.check(self.row(symbol="ZZZZ"))[0])
        self.assertIn("is not in positions.json transactions", self.check(self.row(trade_ids=["no-such-trade"]))[0])
        self.assertIn("is CAT, not MU", self.check(self.row(trade_ids=["2026-11-11-buy-CAT"]))[0])

    def test_missing_source_and_bad_dates_refuse(self):
        self.assertIn("`source` is empty", self.check(self.row(source=""))[0])
        self.assertIn("`pitched_on` must be YYYY-MM-DD", self.check(self.row(pitched_on="Nov 10"))[0])
        self.assertIn("`deck_url` must be an https link", self.check(self.row(deck_url="file:///deck.pdf"))[0])


class PitchBuild(unittest.TestCase):
    """The build itself: a pitch that breaks D14 stops it, and both payloads carry the consented pitches."""
    setUp, tearDown, build, edit = BuildGuards.setUp, BuildGuards.tearDown, BuildGuards.build, BuildGuards.edit

    def test_presenter_without_consent_stops_the_build(self):
        self.edit("pitches.json", lambda d: d["pitches"][0]["presenters"][0].pop("consent"))
        r = self.build()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("has no consent record", r.stderr)

    def test_both_payloads_carry_pitches_without_amounts(self):
        r = subprocess.run([sys.executable, "build.py", "--public", "--out", str(self.tmp / "pub.json")], cwd=self.tmp,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        full = self.build()
        self.assertEqual(full.returncode, 0, full.stderr)
        for name in ("out.json", "pub.json"):
            pitches = json.loads((self.tmp / name).read_text())["pitches"]
            self.assertEqual([p["symbol"] for p in pitches], [p["symbol"] for p in json.loads((self.src / "pitches.json").read_text())["pitches"]])
            for p in pitches:
                self.assertFalse({"shares", "amount", "cost", "value"} & set(p), name)
                for w in p["presenters"]:
                    self.assertEqual(set(w), {"name", "consent"})
                    self.assertEqual(w["consent"]["given_by"], w["name"])
        mu = next(p for p in json.loads((self.tmp / "pub.json").read_text())["pitches"] if p["symbol"] == "MU")
        self.assertEqual((mu["since"]["basis"], mu["since"]["price"]), ("first_buy", "824.70"))
        self.assertIsNone(mu["pitched_on"])
        self.assertIsNone(mu["thesis"])
        self.assertIsNone(mu["vote"])


if __name__ == "__main__":
    unittest.main()
