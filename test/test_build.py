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


def day_of(t):
    """The New York date of a UTC time string."""
    return datetime.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()


def session_before(ymd, cal):
    """The NYSE session before `ymd` (weekends and the calendar's weekday holidays skipped)."""
    holidays = set(cal.get("weekday_holidays") or [])
    x = datetime.date.fromisoformat(ymd) - datetime.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in holidays:
        x -= datetime.timedelta(days=1)
    return x.isoformat()


def spy_ex_dividend_day(ymd, cal):
    """SPY's ex-dividend day: the third Friday of March, June, September and December, or the session before
    it when that Friday is a holiday (the same rule as web/analytics.js spyExDividendDay)."""
    d = datetime.date.fromisoformat(ymd)
    if d.month % 3:
        return False
    first = datetime.date(d.year, d.month, 1)
    ex = first + datetime.timedelta(days=(4 - first.weekday()) % 7 + 14)
    if ex.isoformat() in set(cal.get("weekday_holidays") or []):
        ex = datetime.date.fromisoformat(session_before(ex.isoformat(), cal))
    return d == ex


def no_ci_env():
    """The environment without GitHub Actions' variables: a scratch build with lagging history must not
    set history_stale=true for the real workflow (build.py report_stale_history)."""
    return {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "GITHUB_OUTPUT")}


# Council round 4 (Astra): tests that replay a named day read that day's saved closing snapshot and its
# history bars from the live data. A gap the build accepts (that snapshot never saved, a history that lags
# or has slid past the day) must skip such a test, saying which input is missing, never fail it: the
# automatic price refresh runs this suite. With every input present, the test always runs.
REPLAY_DAY, REPLAY_BEFORE = "2026-12-10", "2026-12-09"     # the Dec 10 figures checked by hand ($95,331.29)
MISSING = "the live data lacks this test's inputs: "        # the prefix of every such skip (RealDataGaps)


def newest_quote(snap):
    return max(q["provider_update_at_utc"] for q in snap["quotes"])


def closing_snapshot(src, day, cal):
    """The last saved snapshot in historical-quotes.json taken at or after `day`'s close, or None."""
    snaps = [x for x in json.loads((Path(src) / "historical-quotes.json").read_text()) if x["quotes"]]
    found = [x for x in snaps if day_of(newest_quote(x)) == day and newest_quote(x) >= daily_mod.close_utc(day, cal)]
    return found[-1] if found else None


def history_bar(hist, sym, day):
    """True when `sym`'s history file has a usable bar dated `day` (settled once the replay re-dates the file)."""
    p = Path(hist) / f"{sym.replace('/', '-')}.json"
    return p.exists() and any(c.get("date") == day and (c.get("close") or 0) > 0 for c in json.loads(p.read_text()).get("closes", []))


def replay_gaps(src, hist, day, cal, stale=None):
    """What `BuildGuards.replay(day)` needs that the live data lacks ([] when it can run): `day`'s saved
    closing snapshot, a quote in it for every holding held at that close, and a history bar that day for every
    quoted symbol. With `stale` (a symbol), also the session before: its closing snapshot quoting `stale`, and
    `stale`'s bar that day."""
    snap = closing_snapshot(src, day, cal)
    if snap is None:
        return [f"no saved closing snapshot for {day}"]
    positions = json.loads((Path(src) / "positions.json").read_text())
    quoted = {q["symbol"] for q in snap["quotes"]}
    held = build.holdings_at(positions, daily_mod.close_utc(day, cal))[0]
    gaps = [f"{s} not quoted in {day}'s closing snapshot" for s in sorted(set(held) - quoted)]
    gaps += [f"no {s} history bar for {day}" for s in sorted(quoted) if not history_bar(hist, s, day)]
    if stale:
        before = session_before(day, cal)
        prev = closing_snapshot(src, before, cal)
        if stale not in quoted or stale not in held:
            gaps.append(f"{stale} not held and quoted at {day}'s close")
        if prev is None or stale not in {q["symbol"] for q in prev["quotes"]}:
            gaps.append(f"no saved closing snapshot for {before} quoting {stale}")
        if not history_bar(hist, stale, before):
            gaps.append(f"no {stale} history bar for {before}")
    return gaps


def newest_replayable(src, hist, cal, stale=None):
    """The newest session before the current quotes' day that `replay` can run on, or None."""
    today = day_of(newest_quote(json.loads((Path(src) / "quotes-current.json").read_text())))
    days = sorted({day_of(newest_quote(x)) for x in json.loads((Path(src) / "historical-quotes.json").read_text()) if x["quotes"]}, reverse=True)
    return next((d for d in days if d < today and not replay_gaps(src, hist, d, cal, stale)), None)


def data_skips(src, hist):
    """{test name: skip reason} for the BuildGuards tests (DATA_TESTS) that the live data in `src` and `hist`
    can not run (rule above). RealDataGaps checks a copy's skips of DATA_TESTS against exactly this."""
    cal = json.loads((Path(src) / "xnys-calendar.json").read_text())
    out = {}
    for name, stale in (("test_overview_quotes_use_the_settled_official_close", None),
                        ("test_a_stale_quote_takes_the_finished_session_close", "AAPL")):
        gaps = replay_gaps(src, hist, REPLAY_DAY, cal, stale)
        if gaps:
            out[name] = MISSING + "; ".join(gaps)
    for name, stale in (("test_overview_quotes_on_the_newest_replayable_session", None),
                        ("test_a_stale_quote_on_the_newest_replayable_session", "AAPL")):
        if newest_replayable(src, hist, cal, stale) is None:
            out[name] = MISSING + f"no session before the current quotes can be replayed{' with a stale ' + stale if stale else ''}"
    spy = official_closes(hist, cal).get("SPY", {})
    if spy.get(NOV30) is None:
        out["test_nov_30_is_valued_at_the_official_close"] = MISSING + f"no settled SPY close for {NOV30} in the history"
    return out


NOV30 = "2026-11-30"     # SPY: $731.66 saved at 4:00 PM, $732.92 official (decision D15)
DATA_TESTS = {"test_overview_quotes_use_the_settled_official_close", "test_a_stale_quote_takes_the_finished_session_close",
              "test_overview_quotes_on_the_newest_replayable_session", "test_a_stale_quote_on_the_newest_replayable_session",
              "test_nov_30_is_valued_at_the_official_close"}     # every test data_skips can name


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

    def check_finished_days(self, out, hist):
        """Every finished day of `daily`, checked independently of build.py (decision D15):
        - value == sum over every holding held at that close of shares x its price that day, where the price
          is the official close; or, with none published for that day, the saved closing snapshot's price (the
          documented stand-in); or, with neither, the price used the day before ("previous close used", listed
          in daily.filled). Any holding is checked, not only SPY;
        - daily.spy == SPY's official close, or that same stand-in (the series' dates come from SPY's prices).
        Every case the build accepts and logs is accepted here, so a lagging or partly broken history never
        blocks the automatic refresh (pages.yml, tools/fleet_refresh.sh run these tests); a wrong value fails.
        No floor on the number of official days: a history that stays behind is reported by build.py
        (report_stale_history opens the "Price history stale" issue) without stopping quote deploys. At least
        one official SPY close must be checked, so the check is never empty. Returns the stand-in days."""
        d = out["daily"]
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        positions = json.loads((self.src / "positions.json").read_text())
        official, saved = official_closes(hist, cal), closing_snapshots(self.src, cal)
        filled = {tuple(x) for x in d["filled"]}
        self.assertEqual(len(d["spy"]), len(d["dates"]))
        self.assertIsNone(d["spy"][0])
        stand_ins, finished = [], 0

        def price(sym, day):
            px = official.get(sym, {}).get(day)
            if px is None and sym in saved.get(day, {}):
                px = saved[day][sym]
                stand_ins.append((sym, day))
            return px

        for i in range(1, len(d["dates"])):
            day = d["dates"][i]
            held, _ = build.holdings_at(positions, daily_mod.close_utc(day, cal))
            total = 0.0
            for sym, n in held.items():
                px = price(sym, day)
                if px is None:
                    self.assertIn((day, sym), filled, f"{day} {sym}: no official close, no saved closing snapshot, not listed as filled")
                    # the newest earlier price (official, else the saved stand-in), as the build carries it
                    prices = {**{k: v[sym] for k, v in saved.items() if sym in v}, **official.get(sym, {})}
                    before = sorted(k for k in prices if k < day)
                    self.assertTrue(before, f"{day} {sym}: no earlier price to carry")
                    px = prices[before[-1]]
                total += float(n) * px
            self.assertAlmostEqual(float(d["value"][i]), total, delta=0.006, msg=f"{day}: value vs shares x official closes")
            spy = official["SPY"].get(day)
            if spy is None:
                self.assertIn("SPY", saved.get(day, {}), f"{day}: SPY has neither an official close nor a saved closing snapshot")
                spy = saved[day]["SPY"]
            else:
                finished += 1
            self.assertEqual(d["spy"][i], spy, f"{day}: daily.spy {d['spy'][i]} is not the official close {spy}")
        self.assertGreater(finished, 0, "no official SPY close was checked")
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

    def test_nov_30_is_valued_at_the_official_close(self):
        # The case checked by hand: Nov 30, $732.92 official, never the $731.66 saved at 4:00 PM. Skipped, naming
        # the gap, only when the live history has no settled SPY close that day (council round 4).
        self.require_inputs()
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads((self.tmp / "out.json").read_text())["daily"]
        self.assertEqual(d["spy"][d["dates"].index(NOV30)], 732.92)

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

    def check_previous_closes(self, out, hist):
        """web/analytics.js liveDayOk drops today's row when the quotes' SPY previous close (Yahoo's official
        close) is more than 0.05% from daily.spy on the session before. Checked for every saved snapshot whose
        previous session (by the exchange calendar) is in the series with an official SPY close. Skipped, as
        the build allows: a previous session valued at a stand-in (history lagging: a saved price may differ),
        or one missing from the series (history lagging and that session's closing snapshot never saved: the
        series steps over it, so the close before it is a different session's). At least one is checked. Returns
        the sessions checked at 0.05% (SPY's ex-dividend day is checked at its own rule and left out)."""
        d = out["daily"]
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        official = official_closes(hist, cal)["SPY"]
        spy = dict(zip(d["dates"][2:], d["spy"][2:]))
        snaps = json.loads((self.src / "historical-quotes.json").read_text()) + [json.loads((self.src / "quotes-current.json").read_text())]
        checked = []
        for s in snaps:
            q = next((q for q in s["quotes"] if q["symbol"] == "SPY" and q.get("previous_close")), None)
            if not q:
                continue
            day = day_of(q["provider_update_at_utc"])
            prev = session_before(day, cal)
            if prev not in spy or prev not in official:
                continue
            r = float(q["previous_close"]) / spy[prev] - 1
            if spy_ex_dividend_day(day, cal):   # Yahoo's previous close is the close less the dividend (Dec 18, 2026)
                self.assertTrue(-0.01 <= r <= 0.0005, f"{day} (SPY ex-dividend): previous close {q['previous_close']} vs daily.spy {prev} {spy[prev]}")
                continue   # checked, but not returned: the 0.05% sensitivity test needs an ordinary day
            self.assertLessEqual(abs(r), 0.0005, f"{day}: previous close {q['previous_close']} vs daily.spy {prev} {spy[prev]}")
            checked.append(prev)
        self.assertTrue(checked, "no previous close was checked")
        return checked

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
        # Two sessions before the newest saved closing snapshot (saved_session), not SPY's third-newest bar:
        # during market hours with that snapshot missing, nothing after spy_days[-3] had a price (council round 4).
        cut = session_before(self.saved_session()[0], cal)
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

    def lag_history(self, hist, cut, symbols=None):
        """Cut the scratch history files (all, or `symbols`) to closes through `cut`, fetched that evening."""
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        for p in hist.glob("*.json"):
            if symbols is not None and p.stem.replace("-", "/") not in symbols:
                continue
            doc = json.loads(p.read_text())
            doc["closes"] = [c for c in doc["closes"] if c["date"] <= cut]
            when = datetime.datetime.fromisoformat(daily_mod.close_utc(cut, cal).replace("Z", "+00:00"))
            doc["as_of_utc"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
            doc["retrieved_at_utc"] = (when + datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
            p.write_text(json.dumps(doc))

    def lagging_build(self, cut, symbols=None, drop_snapshot_day=None):
        """Build with the history files (all, or `symbols`; set() for none) cut to closes through `cut`. Can
        run again in the same test (the history is copied afresh)."""
        hist = self.tmp / "web" / "data" / "history"
        shutil.rmtree(hist, ignore_errors=True)
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        self.lag_history(hist, cut, symbols)
        if drop_snapshot_day:                      # that session's saved snapshots never ran
            cal = json.loads((self.src / "xnys-calendar.json").read_text())
            self.edit("historical-quotes.json", lambda h: h.__setitem__(slice(None), [
                x for x in h if not x["quotes"] or day_of(max(q["provider_update_at_utc"] for q in x["quotes"])) != drop_snapshot_day]))
            self.assertNotIn(drop_snapshot_day, closing_snapshots(self.src, cal))
        r = subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                           capture_output=True, text=True, env=no_ci_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((self.tmp / "out.json").read_text()), hist, r

    def saved_session(self, symbol=None):
        """(cut, day) for the fixtures below, chosen from what the data actually has (council round 3, S3):
        `day` is the newest session before the current quotes' day that has a saved closing snapshot in
        historical-quotes.json with a SPY quote (and a `symbol` quote, held at that close, when given); `cut`
        is the session before it. A real gap the build accepts (a closing snapshot never saved, a history that
        lags, a bar fetched before the auction settled) then changes which day is used, never whether the test
        passes. Skips, saying why, only when no session qualifies."""
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        positions = json.loads((self.src / "positions.json").read_text())
        cur = json.loads((self.src / "quotes-current.json").read_text())
        today = day_of(max(q["provider_update_at_utc"] for q in cur["quotes"]))
        hist = json.loads((self.src / "historical-quotes.json").read_text())
        snaps = {}
        for x in hist:
            if x["quotes"]:
                newest = max(q["provider_update_at_utc"] for q in x["quotes"])
                if newest >= daily_mod.close_utc(day_of(newest), cal):
                    snaps[day_of(newest)] = {q["symbol"] for q in x["quotes"]}
        for day in sorted(snaps, reverse=True):
            if day >= today or "SPY" not in snaps[day]:
                continue
            if symbol and (symbol not in snaps[day]
                           or symbol not in build.holdings_at(positions, daily_mod.close_utc(day, cal))[0]):
                continue
            return session_before(day, cal), day
        self.skipTest(f"no saved closing snapshot before {today} has a SPY quote{' and a held ' + symbol + ' quote' if symbol else ''}")

    def test_checks_accept_lagging_history_with_one_closing_snapshot_missing(self):
        # Council round 2 (R7, Astra): history lagging and one session's closing snapshot never saved. The
        # build succeeds (that session has no price at all, so the series steps over it); the checks compared
        # the next quote's previous close (the skipped session's official close) with the close two sessions
        # back and failed, which would block the automatic refresh.
        cut, missing = self.saved_session()
        out, hist, _ = self.lagging_build(cut, drop_snapshot_day=missing)
        self.assertNotIn(missing, out["daily"]["dates"])
        self.check_finished_days(out, hist)
        self.check_previous_closes(out, hist)

    def test_checks_accept_one_symbol_lagging(self):
        # Council round 2 (R7, Astra): only AAPL's history lags (its fetch failed, the others did not). The
        # fixture adds AAPL stand-ins; any other stand-in must be one the build of the data as committed already
        # uses (council round 3, S3: MU lagging alone, or SPY fetched at 4:05 PM, is not the fixture's doing).
        cut, day = self.saved_session("AAPL")
        base = set(self.check_finished_days(*self.lagging_build(cut, symbols=set())[:2]))
        out, hist, r = self.lagging_build(cut, symbols={"AAPL"})
        stand_ins = self.check_finished_days(out, hist)
        self.check_previous_closes(out, hist)
        self.assertIn(("AAPL", day), stand_ins)
        self.assertLessEqual({x for x in stand_ins if x[0] != "AAPL"}, base, stand_ins)
        self.assertIn(f"daily AAPL: no official close for {day} yet; saved snapshot", r.stderr)

    def test_checks_accept_a_filled_day(self):
        # AAPL's history lags and one lagged session's closing snapshot has no AAPL quote: the build carries
        # AAPL's previous price that day (logged, listed in daily.filled); the checks accept the same. Only that
        # AAPL's are new in daily.filled (council round 3, S3).
        cut, day = self.saved_session("AAPL")
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        base = {tuple(x) for x in self.lagging_build(cut, symbols=set())[0]["daily"]["filled"]}

        def drop_aapl(h):
            for x in h:
                if x["quotes"] and day_of(max(q["provider_update_at_utc"] for q in x["quotes"])) == day:
                    x["quotes"] = [q for q in x["quotes"] if q["symbol"] != "AAPL"]
        self.edit("historical-quotes.json", drop_aapl)
        self.assertNotIn("AAPL", closing_snapshots(self.src, cal)[day])
        out, hist, r = self.lagging_build(cut, symbols={"AAPL"})
        new = {tuple(x) for x in out["daily"]["filled"]} - base
        self.assertIn((day, "AAPL"), new)
        # Any other new fill is AAPL's too, after the cut: a session whose closing snapshot was never saved
        # (the series keeps it through SPY's official close) has no AAPL price once AAPL's history lags.
        self.assertTrue(all(s == "AAPL" and d > cut for d, s in new), new)
        self.assertIn(f"daily AAPL: no close on {day}; previous close used", r.stderr)
        self.check_finished_days(out, hist)
        self.check_previous_closes(out, hist)

    def test_checks_still_fail_on_a_wrong_value(self):
        # The relaxed checks must still catch a genuinely wrong figure: a daily value or SPY close off by a cent.
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads((self.tmp / "out.json").read_text())
        for key, i, bump in (("value", -2, 0.02), ("spy", -2, 0.01)):
            bad = json.loads(json.dumps(out))
            bad["daily"][key][i] = (f"{float(bad['daily'][key][i]) + bump:.2f}" if key == "value" else round(bad["daily"][key][i] + bump, 2))
            with self.assertRaises(AssertionError, msg=key):
                self.check_finished_days(bad, hist)
        bad = json.loads(json.dumps(out))
        i = bad["daily"]["dates"].index(self.check_previous_closes(out, hist)[-1])   # a day the check reads
        bad["daily"]["spy"][i] = round(bad["daily"]["spy"][i] * 1.002, 2)   # 0.2% off: liveDayOk would drop the day
        with self.assertRaises(AssertionError):
            self.check_previous_closes(bad, hist)

    def require_inputs(self):
        """Skip, naming what is missing, when the live data lacks this test's inputs (data_skips)."""
        reason = data_skips(self.src, ROOT / "web" / "data" / "history").get(self._testMethodName)
        if reason:
            self.skipTest(reason)

    def replay(self, day, edit_current=None):
        """Rebuild as if `day` were the newest session, finished and settled: its last closing snapshot is the
        current quotes (after `edit_current`), history ends that day (fetched 30 minutes after the close).
        Callers first check replay_gaps (require_inputs, newest_replayable)."""
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        snaps = [x for x in json.loads((self.src / "historical-quotes.json").read_text()) if x["quotes"]]
        current = closing_snapshot(self.src, day, cal)
        cut = newest_quote(current)
        current = json.loads(json.dumps(current))
        if edit_current:
            edit_current(current, snaps)
        (self.src / "quotes-current.json").write_text(json.dumps(current))
        (self.src / "historical-quotes.json").write_text(json.dumps([x for x in snaps if newest_quote(x) < cut]))
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        close = datetime.datetime.fromisoformat(daily_mod.close_utc(day, cal).replace("Z", "+00:00"))
        for p in hist.glob("*.json"):
            doc = json.loads(p.read_text())
            doc["closes"] = [c for c in doc["closes"] if c["date"] <= day]
            doc["as_of_utc"] = close.strftime("%Y-%m-%dT%H:%M:%SZ")
            doc["retrieved_at_utc"] = (close + datetime.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            p.write_text(json.dumps(doc))
        self.edit("positions.json", lambda d: d.update(transactions=[t for t in d["transactions"] if t["executed_at_utc"] <= cut]))
        r = subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json")], cwd=self.tmp,
                           capture_output=True, text=True, env=no_ci_env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads((self.tmp / "out.json").read_text()), hist, cal, current

    def test_replay_gaps_names_each_missing_input(self):
        # Council round 4: the rule that decides a data skip, checked both ways on synthetic snapshots and bars
        # (no live prices): with every input present nothing is missing; each input removed is named.
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        positions = json.loads((self.src / "positions.json").read_text())
        day, before = REPLAY_DAY, REPLAY_BEFORE
        syms = sorted(set(build.holdings_at(positions, daily_mod.close_utc(day, cal))[0]) | {"SPY", "AAPL"})
        hist = self.tmp / "hist"

        def write(snaps, bars):
            (self.src / "historical-quotes.json").write_text(json.dumps(
                [{"collected_at_utc": t, "quotes": [{"symbol": x, "price": "1", "provider_update_at_utc": t} for x in q]} for t, q in snaps]))
            shutil.rmtree(hist, ignore_errors=True)
            hist.mkdir()
            for x in syms:
                (hist / f"{x.replace('/', '-')}.json").write_text(json.dumps({"closes": [{"date": d, "close": 1.0} for d in bars.get(x, (before, day))]}))
        at = lambda d, m: (datetime.datetime.fromisoformat(daily_mod.close_utc(d, cal).replace("Z", "+00:00"))
                           + datetime.timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")
        both = [(at(before, 2), syms), (at(day, 2), syms)]
        (self.src / "quotes-current.json").write_text(json.dumps({"quotes": [{"symbol": "SPY", "provider_update_at_utc": at(day, 60 * 24)}]}))
        write(both, {})
        self.assertEqual(replay_gaps(self.src, hist, day, cal), [])
        self.assertEqual(replay_gaps(self.src, hist, day, cal, "AAPL"), [])
        self.assertEqual(newest_replayable(self.src, hist, cal), day)
        write(both, {"SPY": (before,)})
        self.assertEqual(replay_gaps(self.src, hist, day, cal), [f"no SPY history bar for {day}"])
        self.assertEqual(newest_replayable(self.src, hist, cal), before)
        write([both[0], (at(day, -2), syms)], {})                        # 3:58 PM: not a closing snapshot
        self.assertEqual(replay_gaps(self.src, hist, day, cal), [f"no saved closing snapshot for {day}"])
        held = next(x for x in syms if x not in ("SPY", "AAPL"))
        write([both[0], (at(day, 2), [x for x in syms if x != held])], {})
        self.assertEqual(replay_gaps(self.src, hist, day, cal), [f"{held} not quoted in {day}'s closing snapshot"])
        write([(at(before, 2), [x for x in syms if x != "AAPL"]), both[1]], {"AAPL": (day,)})
        self.assertEqual(replay_gaps(self.src, hist, day, cal), [])
        self.assertEqual(replay_gaps(self.src, hist, day, cal, "AAPL"),
                         [f"no saved closing snapshot for {before} quoting AAPL", f"no AAPL history bar for {before}"])

    def check_settled_quotes(self, day):
        """Replay `day`: the quotes the overview and the holdings read carry each symbol's official close that
        day and the previous official close when available. The holdings add up to the last `daily` value.
        Returns (value at official closes, value at the saved 4:00 PM quotes, the SPY quote)."""
        out, hist, cal, current = self.replay(day)
        quotes = {q["symbol"]: q for q in out["quotes"]["items"]}
        official = official_closes(hist, cal)
        saved = {q["symbol"]: q for q in current["quotes"]}
        for sym, q in quotes.items():
            self.assertEqual(float(q["price"]), official[sym][day], sym)
            prev = official[sym].get(session_before(day, cal), saved[sym]["previous_close"])
            self.assertEqual(float(q["previous_close"]), float(prev), sym)
        value = sum(float(h["shares"]) * float(quotes[h["symbol"]]["price"]) for h in out["holdings"])
        self.assertEqual(out["daily"]["dates"][-1], day)
        self.assertAlmostEqual(value, float(out["daily"]["value"][-1]), delta=0.006)
        old = sum(float(h["shares"]) * float(saved[h["symbol"]]["price"]) for h in out["holdings"])
        return value, old, quotes["SPY"]

    def test_overview_quotes_use_the_settled_official_close(self):
        # Decision D15 for the overview: replay Dec 10 as the newest session, with its official closes settled
        # (history fetched 4:30 PM). The saved 4:00 PM quotes put the holdings at $95,343.28 and SPY's day at
        # -2.90%; the official closes give $95,331.29 and -2.93%, the figures `daily` and `history` show. The
        # quotes the overview and the holdings read must carry the official close and the previous official close.
        # Skipped, naming the gap, only when the live data lacks Dec 10's inputs (council round 4).
        self.require_inputs()
        value, old, spy = self.check_settled_quotes(REPLAY_DAY)
        self.assertAlmostEqual(value, 95331.29, delta=0.006)
        self.assertEqual(round(100 * (float(spy["price"]) / float(spy["previous_close"]) - 1), 2), -2.93)
        self.assertAlmostEqual(old, 95343.28, delta=0.006)          # what the overview showed before

    def test_overview_quotes_on_the_newest_replayable_session(self):
        # The same check on the newest session the live data can replay (council round 4), so it still runs
        # when Dec 10's inputs are gone.
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        day = newest_replayable(self.src, ROOT / "web" / "data" / "history", cal)
        if day is None:
            self.require_inputs()
        self.check_settled_quotes(day)

    def check_stale_quote(self, day, sym):
        """Replay `day` with `sym`'s quote stuck on the session before (its fetch failed): it takes `day`'s
        official close, with the session before's official close as previous_close and `day`'s close time, and
        the holdings still add up to the last `daily` value. Returns that value."""
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        before = session_before(day, cal)

        def stale(current, snaps):
            old = next(q for q in closing_snapshot(self.src, before, cal)["quotes"] if q["symbol"] == sym)
            current["quotes"] = [dict(old) if q["symbol"] == sym else q for q in current["quotes"]]
        out, hist, cal, current = self.replay(day, stale)
        official = official_closes(hist, cal)
        q = next(q for q in out["quotes"]["items"] if q["symbol"] == sym)
        was = next(q for q in current["quotes"] if q["symbol"] == sym)
        self.assertLess(was["provider_update_at_utc"], daily_mod.close_utc(day, cal))     # the fixture is stale
        self.assertEqual(float(q["price"]), official[sym][day])
        self.assertEqual(float(q["previous_close"]), official[sym][before])
        self.assertEqual(q["provider_update_at_utc"], daily_mod.close_utc(day, cal))
        quotes = {q["symbol"]: q for q in out["quotes"]["items"]}
        value = sum(float(h["shares"]) * float(quotes[h["symbol"]]["price"]) for h in out["holdings"])
        self.assertAlmostEqual(value, float(out["daily"]["value"][-1]), delta=0.006)
        return value

    def test_a_stale_quote_takes_the_finished_session_close(self):
        # Council round 2 (R6, Astra): one symbol's quote stuck on an earlier session (AAPL from Dec 9's close,
        # its fetch failed) valued AAPL at Dec 9's price while `daily` used Dec 10's official close, so the
        # overview and the series disagreed. Now it takes Dec 10's official close, with Dec 9's official close
        # as previous_close and Dec 10's close time, so the day's change is Dec 10's. Skipped, naming the gap,
        # only when the live data lacks the Dec 9 and Dec 10 inputs (council round 4).
        self.require_inputs()
        self.assertEqual(session_before(REPLAY_DAY, json.loads((self.src / "xnys-calendar.json").read_text())), REPLAY_BEFORE)
        self.assertAlmostEqual(self.check_stale_quote(REPLAY_DAY, "AAPL"), 95331.29, delta=0.006)

    def test_a_stale_quote_on_the_newest_replayable_session(self):
        # The same check on the newest session the live data can replay with a stale AAPL (council round 4).
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        day = newest_replayable(self.src, ROOT / "web" / "data" / "history", cal, "AAPL")
        if day is None:
            self.require_inputs()
        self.check_stale_quote(day, "AAPL")

    def test_sparklines_and_pitch_prices_skip_a_provisional_bar(self):
        # Council round 2 (R5, Astra, Opus): spark() and close_on() read raw closes; a planted 4:05 PM $1 bar
        # became the last sparkline point (the overview's row) and could become a pitch's start price.
        hist = self.tmp / "hist"
        hist.mkdir()
        doc = {"symbol": "X", "as_of_utc": "2026-12-17T21:00:00Z", "retrieved_at_utc": "2026-12-17T21:05:00Z",
               "closes": [{"date": "2026-12-15", "close": 700.0}, {"date": "2026-12-16", "close": 710.0}, {"date": "2026-12-17", "close": 1.0}]}
        (hist / "X.json").write_text(json.dumps(doc))
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        saved, build.HISTORY = build.HISTORY, hist
        try:
            self.assertEqual(build.spark("X", cal), [700.0, 710.0])
            self.assertIsNone(build.close_on("X", "2026-12-17", cal))
            self.assertEqual(build.close_on("X", "2026-12-16", cal), "710.0")
            doc["retrieved_at_utc"] = "2026-12-17T21:15:00Z"          # settled: the bar is a close
            (hist / "X.json").write_text(json.dumps(doc))
            self.assertEqual(build.spark("X", cal), [700.0, 710.0, 1.0])
            self.assertEqual(build.close_on("X", "2026-12-17", cal), "1.0")
        finally:
            build.HISTORY = saved

    def test_previous_close_uses_the_last_session_without_rounding_or_dividend_adjustment(self):
        cal = json.loads((self.src / "xnys-calendar.json").read_text())
        for sym, day, before, quoted, actual in [
            ("SPY", "2026-12-18", "2026-12-17", "716.80", "719.14"),
            ("SOFI", "2026-12-24", "2026-12-23", "13.30", "13.305"),
            ("MU", "2026-12-09", "2026-12-08", "665.05", "665.15"),
        ]:
            with self.subTest(sym=sym):
                q = {"symbol": sym, "previous_close": quoted, "provider_update_at_utc": day + "T16:00:00Z"}
                prices = {sym: {before: float(actual)}}
                self.assertEqual(build.settle_quotes([q], prices, cal)[0]["previous_close"], actual)
                # A gap must not turn an older session into yesterday's close.
                prices = {sym: {"2026-12-01": 1.0}}
                self.assertEqual(build.settle_quotes([q], prices, cal)[0]["previous_close"], quoted)

    def test_official_closes_are_written_with_two_decimals(self):
        # Council round 2 (R8, Opus): official closes went out as "563.4" beside quotes written "563.40".
        hist = self.tmp / "web" / "data" / "history"
        shutil.copytree(ROOT / "web" / "data" / "history", hist)
        r = subprocess.run([sys.executable, "build.py", "--public", "--out", str(self.tmp / "pub.json")], cwd=self.tmp,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        pub = json.loads((self.tmp / "pub.json").read_text())
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        full = json.loads((self.tmp / "out.json").read_text())
        two = r"^\d+\.\d{2,}$"
        prices = list(pub["approx"]["ref"]["prices"].values())
        self.assertTrue(prices)
        for x in prices:
            self.assertRegex(x, two)
        for out in (pub, full):
            spys = [p["spy"] for p in out["history"] if p.get("spy")]
            self.assertTrue(spys)
            for x in spys:
                self.assertRegex(x, two)
        self.assertEqual(build.close_price(563.4), build.Decimal("563.40"))
        self.assertEqual(str(build.close_price(13.0799)), "13.0799")      # padding only, never rounding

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

    def test_stale_dividends_warn_in_actions_without_stopping_prices(self):
        self.edit("dividends.json", lambda d: d.update(retrieved_at_utc="2026-12-10T00:01:01Z"))
        r, _ = self.build_in_actions()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("::warning title=Dividend records stale::", r.stdout)

    def test_stale_price_history_sets_the_workflow_output(self):
        # pages.yml opens the "Price history stale" issue from this output.
        self.write_spy_history("2026-01-05")
        r, gh_out = self.build_in_actions()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("history_stale=true", gh_out.splitlines())
        self.assertIn("::warning title=Price history stale::SPY price history ends 2026-01-05", r.stdout)

    def test_old_dividends_and_calendar_set_both_outputs_without_blocking_prices(self):
        self.write_spy_history(datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat())
        self.edit("dividends.json", lambda d: d.update(retrieved_at_utc="2026-12-10T00:01:01Z"))
        self.edit("calendar-events.json", lambda d: d.update(collected_at_utc="2026-12-16T09:29:03Z"))
        r, gh_out = self.build_in_actions()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertCountEqual(gh_out.splitlines(), ["dividends_stale=true", "calendar_stale=true"])

    def test_fresh_price_history_leaves_the_workflow_output_empty(self):
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self.edit("dividends.json", lambda d: d.update(retrieved_at_utc=now))
        self.edit("calendar-events.json", lambda d: d.update(collected_at_utc=now))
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


class RealDataGaps(unittest.TestCase):
    """Council rounds 3 and 4 (S3, Astra): the automatic price refresh (pages.yml, tools/fleet_refresh.sh) runs
    the whole Python suite on the data as committed. A gap that build.py accepts must not fail it, or the
    refresh stops. Each case changes a scratch copy of the repository the way real data can go wrong, checks
    both builds still succeed, then runs every test file there as the refresh does (CHROME_PATH=none). Every
    test must pass. Skips: a test whose inputs the copy's data lacks (data_skips) skips exactly when the case
    says the change removes them, on top of what the data as committed already lacks, so a test never skips
    while its inputs are there; any other skip (the browser tests, a check that waits for a closing snapshot,
    the copy's own RealDataGaps) must be one the unchanged copy `as_committed` also makes. The cases run in
    parallel."""
    NESTED = "CLUB_DATA_GAP_NESTED"       # set inside the copy, so the copy does not start copies itself
    DEC10 = {"test_overview_quotes_use_the_settled_official_close", "test_a_stale_quote_takes_the_finished_session_close"}
    runs = None

    @classmethod
    def copy_repo(cls):
        """The repository's files (tracked, or new and not ignored, as they are on disk) in a scratch folder.
        Without git (a downloaded zip), every folder but .git, node_modules and local worktrees."""
        tmp = Path(tempfile.mkdtemp(prefix="club-gaps-"))
        r = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True)
        if r.returncode == 0 and r.stdout:
            for rel in filter(None, r.stdout.decode().split("\0")):
                if (ROOT / rel).is_file():
                    (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(ROOT / rel, tmp / rel)
            return tmp
        shutil.rmtree(tmp)
        shutil.copytree(ROOT, tmp, ignore=shutil.ignore_patterns(".git", "node_modules", "__pycache__", "worktrees"))
        return tmp

    @staticmethod
    def lag(tmp, files, cut, refetch=True):
        """Cut history files to closes through `cut`; with `refetch`, as if fetched that evening."""
        cal = json.loads((tmp / "data" / "source" / "xnys-calendar.json").read_text())
        when = datetime.datetime.fromisoformat(daily_mod.close_utc(cut, cal).replace("Z", "+00:00"))
        for p in files:
            doc = json.loads(p.read_text())
            doc["closes"] = [c for c in doc["closes"] if c["date"] <= cut]
            if refetch:
                doc["as_of_utc"] = when.strftime("%Y-%m-%dT%H:%M:%SZ")
                doc["retrieved_at_utc"] = (when + datetime.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
            p.write_text(json.dumps(doc))

    @staticmethod
    def drop_closing_snapshot(tmp, day):
        src = tmp / "data" / "source"
        cal = json.loads((src / "xnys-calendar.json").read_text())
        p = src / "historical-quotes.json"
        snaps = json.loads(p.read_text())
        p.write_text(json.dumps([x for x in snaps if not (x["quotes"] and day_of(newest_quote(x)) == day
                                                          and newest_quote(x) >= daily_mod.close_utc(day, cal))]))
        assert day not in closing_snapshots(src, cal), day

    # Each case changes the copy and returns the data_skips its change must cause, on top of the committed
    # data's. `spy` is SPY's history dates, oldest first.
    def gap_as_committed(tmp, spy):
        return set()

    def gap_one_closing_snapshot_missing(tmp, spy):
        # Round 3 (Astra): Dec 16's closing snapshot removed; the filled-day fixture raised KeyError: '2026-12-16'.
        src = tmp / "data" / "source"
        today = day_of(newest_quote(json.loads((src / "quotes-current.json").read_text())))
        cal = json.loads((src / "xnys-calendar.json").read_text())
        RealDataGaps.drop_closing_snapshot(tmp, max(d for d in closing_snapshots(src, cal) if d < today))
        return set()

    def gap_ex_date_closing_snapshot_missing(tmp, spy):
        # Dec 18 is SPY's ex-date: `history` counts the dividend one session later than `daily`, a known small difference.
        RealDataGaps.drop_closing_snapshot(tmp, "2026-12-18")
        return set()

    def gap_one_symbol_lagging(tmp, spy):
        RealDataGaps.lag(tmp, [tmp / "web" / "data" / "history" / "MU.json"], spy[-3])   # MU's fetch failed twice
        return set()

    def gap_every_history_lagging(tmp, spy):
        RealDataGaps.lag(tmp, list((tmp / "web" / "data" / "history").glob("*.json")), spy[-3])
        return set()

    def gap_spy_history_fetched_before_the_auction_settled(tmp, spy):
        p = tmp / "web" / "data" / "history" / "SPY.json"        # fetched 4:05 PM on its newest bar's day
        cal = json.loads((tmp / "data" / "source" / "xnys-calendar.json").read_text())
        doc = json.loads(p.read_text())
        close = datetime.datetime.fromisoformat(daily_mod.close_utc(spy[-1], cal).replace("Z", "+00:00"))
        doc["as_of_utc"] = close.strftime("%Y-%m-%dT%H:%M:%SZ")
        doc["retrieved_at_utc"] = (close + datetime.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        p.write_text(json.dumps(doc))
        return set()

    def gap_spy_history_cut_after_the_replay_day(tmp, spy):
        # Round 4 (Astra): only SPY's history cut through Dec 11, the session after the Dec 10 replay. Both builds
        # pass; in the copy, the fixtures that lag every history two SPY sessions (through Dec 9) left the Dec 10
        # replays without Dec 10 bars: KeyError '2026-12-10'. Here Dec 10's inputs are all present: nothing skips.
        after = next((d for d in spy if d > REPLAY_DAY), spy[-1])
        RealDataGaps.lag(tmp, [tmp / "web" / "data" / "history" / "SPY.json"], after, refetch=False)
        return set()

    def gap_replay_day_closing_snapshot_missing(tmp, spy):
        # Round 4 (Astra): Dec 10's closing snapshot removed: the replay raised IndexError. Now both Dec 10
        # replays skip, saying so; the newest-replayable ones run on another day.
        RealDataGaps.drop_closing_snapshot(tmp, REPLAY_DAY)
        return set(RealDataGaps.DEC10)

    def gap_every_history_cut_before_the_replay_day(tmp, spy):
        # Every history cut through Dec 9 (the state the nested fixtures reached): Dec 10 has no bars.
        cal = json.loads((tmp / "data" / "source" / "xnys-calendar.json").read_text())
        RealDataGaps.lag(tmp, list((tmp / "web" / "data" / "history").glob("*.json")), session_before(REPLAY_DAY, cal))
        return set(RealDataGaps.DEC10)

    CASES = {k[4:]: v for k, v in dict(locals()).items() if k.startswith("gap_")}
    AROUND_DEC10 = ("spy_history_cut_after_the_replay_day", "replay_day_closing_snapshot_missing",
                    "every_history_cut_before_the_replay_day")

    @classmethod
    def run_case(cls, name):
        tmp = cls.copy_repo()
        try:
            hist = tmp / "web" / "data" / "history"
            spy = sorted(c["date"] for c in json.loads((hist / "SPY.json").read_text())["closes"])
            base = data_skips(tmp / "data" / "source", hist)
            if name in cls.AROUND_DEC10 and cls.DEC10 & set(base):
                return {"skip": base[min(cls.DEC10 & set(base))] + " (a gap around Dec 10 has nothing to break)"}
            want = set(base) | cls.CASES[name](tmp, spy)
            env = {**no_ci_env(), cls.NESTED: "1", "CHROME_PATH": "none"}
            builds = [subprocess.run([sys.executable, "build.py", *args], cwd=tmp, capture_output=True, text=True, env=env)
                      for args in ([], ["--public", "--out", "web/data/portfolio.public.json"])]
            if any(b.returncode for b in builds):
                return {"builds": [(b.returncode, b.stderr[-2000:]) for b in builds]}
            runner = ("import json, sys, unittest\n"
                      "r = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.discover('test', pattern='test_*.py'))\n"
                      "json.dump({'ok': r.wasSuccessful(), 'run': r.testsRun, 'skipped': [[t.id(), m] for t, m in r.skipped]}, open(sys.argv[1], 'w'))\n")
            r = subprocess.run([sys.executable, "-c", runner, str(tmp / "suite.json")], cwd=tmp, capture_output=True, text=True, env=env)
            suite = json.loads((tmp / "suite.json").read_text()) if (tmp / "suite.json").exists() else {"ok": False, "skipped": []}
            return {"builds": [(0, "")] * 2, "suite": suite, "tail": r.stderr[-4000:], "want": want,
                    "data_skips": data_skips(tmp / "data" / "source", hist)}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @classmethod
    def setUpClass(cls):
        if os.environ.get(cls.NESTED) or RealDataGaps.runs is not None:
            return
        import concurrent.futures
        # Half the CPUs this process may use: the copies' suites include wall-clock checks (test_news deadlines)
        # that a fully loaded small runner could push past their limits.
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(len(cls.CASES), cpus // 2)))
        RealDataGaps.runs = {name: pool.submit(cls.run_case, name) for name in cls.CASES}
        pool.shutdown(wait=False)

    def setUp(self):
        if os.environ.get(self.NESTED):
            self.skipTest("already running inside a RealDataGaps copy")

    def skips(self, name):
        """{test id: reason} for the copy's skips other than data_skips."""
        res = self.runs[name].result()
        return {t: why for t, why in res.get("suite", {}).get("skipped", []) if t.rsplit(".", 1)[1] not in DATA_TESTS}

    def suite_passes(self, name):
        res = self.runs[name].result()
        if "skip" in res:
            self.skipTest(res["skip"])
        for code, err in res["builds"]:
            self.assertEqual(code, 0, err)
        suite, tail = res["suite"], res["tail"]
        self.assertTrue(suite["ok"], tail)
        self.assertGreater(suite["run"], 0, tail)
        # What the case removes must show as a skip (data_skips may name more: data that already lags, cut
        # further by the copy's own fixtures). replay_gaps itself is checked both ways on synthetic data
        # (test_replay_gaps_names_each_missing_input), so a skip here is a real gap.
        self.assertLessEqual(res["want"], set(res["data_skips"]), res["data_skips"])
        self.assertLessEqual(set(res["data_skips"]), DATA_TESTS)
        data = {t.rsplit(".", 1)[1]: why for t, why in suite["skipped"] if t.rsplit(".", 1)[1] in DATA_TESTS}
        self.assertEqual(data, res["data_skips"], "a test skipped while its inputs were there, or failed to skip")
        if name != "as_committed":
            self.assertLessEqual(self.skips(name).items(), self.skips("as_committed").items(),
                                 "a skip the unchanged copy does not make")
        return res

    def test_as_committed(self):
        self.suite_passes("as_committed")

    def test_one_closing_snapshot_missing(self):
        self.suite_passes("one_closing_snapshot_missing")

    def test_ex_date_closing_snapshot_missing(self):
        self.suite_passes("ex_date_closing_snapshot_missing")

    def test_one_symbol_lagging(self):
        self.suite_passes("one_symbol_lagging")

    def test_every_history_lagging(self):
        self.suite_passes("every_history_lagging")

    def test_spy_history_fetched_before_the_auction_settled(self):
        self.suite_passes("spy_history_fetched_before_the_auction_settled")

    def test_spy_history_cut_after_the_replay_day(self):
        self.suite_passes("spy_history_cut_after_the_replay_day")

    def test_replay_day_closing_snapshot_missing(self):
        self.suite_passes("replay_day_closing_snapshot_missing")

    def test_every_history_cut_before_the_replay_day(self):
        self.suite_passes("every_history_cut_before_the_replay_day")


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
