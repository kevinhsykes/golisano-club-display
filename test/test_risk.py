"""Checks for tools/risk.py (beta vs SPY): python3 -m unittest discover -s test -p 'test_*.py'"""
import datetime
import inspect
import json
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import risk  # noqa: E402

D0 = datetime.date(2025, 12, 1)


def series(returns, start=100.0):
    """[(date, close)] on consecutive days from a list of daily returns."""
    pts, p = [(D0, start)], start
    for i, r in enumerate(returns, 1):
        p *= 1 + r
        pts.append((D0 + datetime.timedelta(days=i), p))
    return pts


def market_and_asset(true_beta, n=250, seed=7):
    """Market returns plus an asset with exactly `true_beta`: alpha + beta * r_m + noise, where the
    noise is made orthogonal to the market in the sample so the sample beta is exact."""
    rnd = random.Random(seed)
    rm = [rnd.gauss(0.0005, 0.01) for _ in range(n)]
    e = [rnd.gauss(0, 0.012) for _ in range(n)]
    mm, me = sum(rm) / n, sum(e) / n
    k = sum((a - mm) * (b - me) for a, b in zip(rm, e)) / sum((a - mm) ** 2 for a in rm)
    e = [b - k * a for a, b in zip(rm, e)]
    ra = [0.0002 + true_beta * a + b for a, b in zip(rm, e)]
    return series(rm), series(ra)


class Beta(unittest.TestCase):
    def test_recovers_known_betas(self):
        for true in (2.0, 0.5):
            m, a = market_and_asset(true)
            b, n = risk.beta(a, m)
            self.assertEqual(n, 250)
            self.assertAlmostEqual(b, true, delta=1e-6)

    def test_market_against_itself_is_one(self):
        m, _ = market_and_asset(1.0)
        self.assertAlmostEqual(risk.beta(m, m)[0], 1.0, delta=1e-12)

    def test_null_below_120_overlapping_returns(self):
        m, a = market_and_asset(2.0)
        self.assertEqual(risk.beta(a[:120], m), (None, 119))   # 120 closes -> 119 returns
        b, n = risk.beta(a[:121], m)
        self.assertEqual(n, 120)
        self.assertIsNotNone(b)

    def test_only_dates_where_both_have_a_close(self):
        # The asset misses every 10th day: the market's return then spans the same two dates as the asset's.
        m, a = market_and_asset(2.0)
        gappy = [x for i, x in enumerate(a) if i % 10 != 5]
        ra, rm, days = risk.paired_returns(gappy, m)
        self.assertEqual(len(days), len(gappy))
        self.assertEqual(len(ra), len(gappy) - 1)
        # Each paired return is over the same two dates for both series.
        dm = dict(m)
        self.assertAlmostEqual(rm[4], dm[days[5]] / dm[days[4]] - 1, places=15)

    def test_flat_market_gives_none(self):
        flat = [(D0 + datetime.timedelta(days=i), 100.0) for i in range(200)]
        self.assertEqual(risk.beta(flat, flat)[0], None)


class Portfolio(unittest.TestCase):
    def test_market_value_weighted(self):
        b, excl, missing = risk.portfolio_beta({"SPY": 600.0, "X": 300.0, "Y": 100.0}, {"SPY": 1.0, "X": 2.0, "Y": 0.5})
        self.assertAlmostEqual(b, 0.6 * 1.0 + 0.3 * 2.0 + 0.1 * 0.5, places=12)
        self.assertEqual((excl, missing), (0.0, []))

    def test_missing_beta_excluded_and_reported(self):
        b, excl, missing = risk.portfolio_beta({"SPY": 600.0, "X": 300.0, "NEW": 100.0}, {"SPY": 1.0, "X": 2.0, "NEW": None})
        self.assertAlmostEqual(excl, 0.1, places=12)
        self.assertEqual(missing, ["NEW"])
        self.assertAlmostEqual(b, (600 * 1.0 + 300 * 2.0) / 900, places=12)

    def test_nothing_left(self):
        self.assertEqual(risk.portfolio_beta({"X": 1.0}, {"X": None}), (None, 1.0, ["X"]))


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-risk-"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self, as_of, retrieved=None):
        doc = {"symbol": "X", "as_of_utc": as_of, "closes": [
            {"date": "2026-11-27", "close": 10}, {"date": "2026-11-30", "close": 11}, {"date": "2026-12-01", "close": 12}]}
        if retrieved:
            doc["retrieved_at_utc"] = retrieved
        (self.tmp / "X.json").write_text(json.dumps(doc))

    def last(self, cal=None):
        return risk.load_closes(self.tmp, "X", cal)[-1][0]

    def test_open_day_bar_dropped(self):
        self.write("2026-12-01T18:17:00Z", "2026-12-01T18:17:30Z")     # 1:17 PM ET: still trading
        self.assertEqual(self.last(), datetime.date(2026, 11, 30))

    def test_bar_fetched_before_the_auction_settles_is_provisional(self):
        # Fetched 4:05 PM ET: Yahoo's bar can still be the last trade before the closing auction
        # (Nov 30: $731.66 at 4:00 PM, official close $732.92). Not a close yet.
        self.write("2026-12-01T21:00:00Z", "2026-12-01T21:05:00Z")
        self.assertEqual(self.last(), datetime.date(2026, 11, 30))
        self.write("2026-12-01T21:00:00Z", "2026-12-01T21:14:59Z")     # one second short of 4:15 PM
        self.assertEqual(self.last(), datetime.date(2026, 11, 30))

    def test_bar_fetched_after_close_plus_15_minutes_is_a_close(self):
        self.write("2026-12-01T21:00:00Z", "2026-12-01T21:15:00Z")     # 4:15 PM ET exactly
        self.assertEqual(self.last(), datetime.date(2026, 12, 1))
        self.write("2026-12-01T21:00:00Z", "2026-12-02T05:00:00Z")     # overnight
        self.assertEqual(self.last(), datetime.date(2026, 12, 1))

    def test_fetch_time_not_last_trade_time_decides(self):
        # as_of_utc (Yahoo's last trade, 4:00 PM) says nothing about the auction; the fetch time does.
        self.write("2026-12-01T21:20:00Z", "2026-12-01T21:05:00Z")
        self.assertEqual(self.last(), datetime.date(2026, 11, 30))

    def test_without_fetch_time_last_trade_time_is_the_bound(self):
        # Older files have no retrieved_at_utc: as_of_utc is never later than the fetch, so it is a safe bound.
        self.write("2026-12-01T21:00:00Z")                              # 4:00 PM ET: provisional
        self.assertEqual(self.last(), datetime.date(2026, 11, 30))
        self.write("2026-12-01T21:15:00Z")
        self.assertEqual(self.last(), datetime.date(2026, 12, 1))

    def test_early_close_from_calendar(self):
        doc = {"symbol": "X", "as_of_utc": "2026-11-27T18:00:00Z", "retrieved_at_utc": "2026-11-27T18:30:00Z",
               "closes": [{"date": "2026-11-26", "close": 10}, {"date": "2026-11-27", "close": 11}]}
        (self.tmp / "X.json").write_text(json.dumps(doc))                 # 1:30 PM ET after a 1 PM close
        cal = {"early_closes": {"2026-11-27": "13:00"}}
        self.assertEqual(len(risk.load_closes(self.tmp, "X", cal)), 2)
        self.assertEqual(len(risk.load_closes(self.tmp, "X")), 1)        # a 4 PM close is hours away

    def test_early_close_settles_15_minutes_after_1_pm(self):
        cal = {"early_closes": {"2026-11-27": "13:00"}}
        doc = {"symbol": "X", "as_of_utc": "2026-11-27T18:00:00Z", "retrieved_at_utc": "2026-11-27T18:10:00Z",
               "closes": [{"date": "2026-11-26", "close": 10}, {"date": "2026-11-27", "close": 11}]}
        (self.tmp / "X.json").write_text(json.dumps(doc))                 # 1:10 PM ET: provisional
        self.assertEqual(len(risk.load_closes(self.tmp, "X", cal)), 1)
        self.assertTrue(risk.settled(datetime.date(2026, 11, 27),
                                     datetime.datetime(2026, 11, 27, 13, 15, tzinfo=risk.ET), cal))
        self.assertFalse(risk.settled(datetime.date(2026, 11, 27),
                                      datetime.datetime(2026, 11, 27, 13, 14, 59, tzinfo=risk.ET), cal))

    def write_doc(self, closes, **times):
        (self.tmp / "X.json").write_text(json.dumps({"symbol": "X", **times, "closes": [
            {"date": d, "close": c} for d, c in closes]}))

    SPY_ONE_DOLLAR = [("2026-12-15", 700.0), ("2026-12-16", 710.0), ("2026-12-17", 1.0)]

    def test_unverifiable_newest_bar_is_provisional(self):
        # A file with no fetch time and a $1 bar for Dec 17: nothing shows that bar settled, so it is not a
        # close. The older closes stay.
        self.write_doc(self.SPY_ONE_DOLLAR)
        self.assertEqual(risk.load_closes(self.tmp, "X")[-1], (datetime.date(2026, 12, 16), 710.0))

    def test_unverifiable_newest_bar_stays_provisional_after_midnight(self):
        # Council round 2 (R1): the old rule dropped the newest bar only while its date was the newest
        # session, so once the clock passed midnight the planted $1 bar became a close though nothing was
        # re-fetched. Here the $1 bar is dated a session that ended long before the clock (any run after
        # Nov 2026), the "next day" case; it is still not a close. load_closes takes no clock at all.
        self.write_doc([("2026-11-18", 590.0), ("2026-11-19", 595.0), ("2026-11-20", 1.0)])
        self.assertEqual(risk.load_closes(self.tmp, "X"),
                         [(datetime.date(2026, 11, 18), 590.0), (datetime.date(2026, 11, 19), 595.0)])
        self.assertNotIn("now", inspect.signature(risk.load_closes).parameters)

    def test_unverifiable_older_bars_stay(self):
        self.write_doc(self.SPY_ONE_DOLLAR[:2])                          # newest bar Dec 16: dropped
        self.assertEqual(risk.load_closes(self.tmp, "X"), [(datetime.date(2026, 12, 15), 700.0)])

    def test_unverifiable_newest_positive_bar_is_the_one_dropped(self):
        # A zero close is not a bar; the newest real bar behind it is still unverified.
        self.write_doc(self.SPY_ONE_DOLLAR + [("2026-12-18", 0)])
        self.assertEqual(risk.load_closes(self.tmp, "X")[-1][0], datetime.date(2026, 12, 16))

    def test_unverifiable_newest_date_drops_every_row_of_that_date(self):
        # Council round 3 (S1): two rows dated the newest date ($1 and $719) with no fetch time. Sorting put
        # $1 first, so dropping one row kept the $1 bar as the Dec 17 close. Neither is verifiable: both go.
        self.write_doc([("2026-12-16", 710.0), ("2026-12-17", 719.0), ("2026-12-17", 1.0)])
        self.assertEqual(risk.load_closes(self.tmp, "X"), [(datetime.date(2026, 12, 16), 710.0)])

    def test_provisional_newest_date_drops_every_row_of_that_date(self):
        # The same two rows in a file fetched at 4:05 PM ET (provisional by time): both rows go too.
        self.write_doc([("2026-12-16", 710.0), ("2026-12-17", 719.0), ("2026-12-17", 1.0)],
                       retrieved_at_utc="2026-12-17T21:05:00Z")
        self.assertEqual(risk.load_closes(self.tmp, "X"), [(datetime.date(2026, 12, 16), 710.0)])

    def test_naive_time_does_not_raise_and_is_unverifiable(self):
        # No zone: the moment is unknown. It must not raise (an aware/naive compare would) and must not
        # count as a fetch time; an aware as_of_utc is still a usable lower bound.
        self.assertIsNone(risk.fetched_at({"retrieved_at_utc": "2026-12-17T21:20:00"}))
        self.assertIsNone(risk.fetched_at({"retrieved_at_utc": "not a time"}))
        self.assertEqual(risk.fetched_at({"retrieved_at_utc": "2026-12-17T21:20:00", "as_of_utc": "2026-12-17T21:00:00Z"}),
                         datetime.datetime(2026, 12, 17, 21, 0, tzinfo=datetime.timezone.utc))
        self.write_doc(self.SPY_ONE_DOLLAR, retrieved_at_utc="2026-12-17T21:20:00")
        self.assertEqual(risk.load_closes(self.tmp, "X")[-1][0], datetime.date(2026, 12, 16))

    def test_fetch_time_format_matches_the_browser(self):
        # Council round 2 (R2): web/analytics.js zonedMs reads the same fixture; a time one side reads and
        # the other does not would make the site and the build keep different closes. Lowercase z is a zone.
        # Council round 4 (Astra): zoned-times-years.json adds year 0, which the browser read and the build did not.
        cases = [c for f in ("zoned-times.json", "zoned-times-years.json")
                 for c in json.loads((ROOT / "test" / "fixtures" / f).read_text())["cases"]]
        for c in cases:
            got = risk._aware(c["s"])
            want = c["utc"] and datetime.datetime.fromisoformat(c["utc"].replace("Z", "+00:00"))
            self.assertEqual(got, want, c["s"])
        self.assertEqual(risk.fetched_at({"retrieved_at_utc": "2026-12-17T21:20:00z"}),
                         datetime.datetime(2026, 12, 17, 21, 20, tzinfo=datetime.timezone.utc))

    def test_saved_history_files_carry_a_zoned_fetch_time(self):
        # The guard can check a saved file's newest bar only through retrieved_at_utc. Every file that
        # tools/snapshot_history.py wrote must carry it with a zone, so no real close takes the
        # unverifiable path.
        for p in sorted((ROOT / "web" / "data" / "history").glob("*.json")):
            doc = json.loads(p.read_text())
            self.assertIsNotNone(risk._aware(doc.get("retrieved_at_utc")), p.name)

    def test_missing_file(self):
        self.assertIsNone(risk.load_closes(self.tmp, "BRK/B"))

    def test_big_moves_flagged(self):
        pts = series([0.01, 0.41, -0.02, -0.45])
        self.assertEqual([d for d, _ in risk.big_moves(pts)], [pts[2][0], pts[4][0]])


class ReviewedMoves(unittest.TestCase):
    """The big-move warning on a fixed file, so a live price refresh cannot fail an unrelated PR."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-moves-"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_reviewed_move_is_not_reported(self):
        # DOCN 2026-05-05: +40.4% (108.81 -> ~152.8), checked by hand, see risk.REVIEWED_MOVES.
        closes = [{"date": "2026-05-01", "close": 108.0}, {"date": "2026-05-04", "close": 108.81},
                  {"date": "2026-05-05", "close": 152.8}, {"date": "2026-05-06", "close": 151.0},
                  {"date": "2026-05-07", "close": 230.0}]
        (self.tmp / "DOCN.json").write_text(json.dumps({"symbol": "DOCN", "retrieved_at_utc": "2026-05-08T21:00:00Z",
                                                         "closes": closes}))
        pts = risk.load_closes(self.tmp, "DOCN")
        flagged = [d.isoformat() for d, _ in risk.big_moves(pts)]
        self.assertEqual(flagged, ["2026-05-05", "2026-05-07"])
        unreviewed = [d for d in flagged if ("DOCN", d) not in risk.REVIEWED_MOVES]
        self.assertEqual(unreviewed, ["2026-05-07"])

    def test_bad_closes_are_dropped(self):
        closes = [{"date": "2026-05-01", "close": 10.0}, {"date": "2026-05-04", "close": 0},
                  {"date": "2026-05-05", "close": -3}, {"date": "2026-05-06", "close": 11.0}]
        (self.tmp / "X.json").write_text(json.dumps({"symbol": "X", "retrieved_at_utc": "2026-05-07T21:00:00Z",
                                                      "closes": closes}))
        self.assertEqual([c for _, c in risk.load_closes(self.tmp, "X")], [10.0, 11.0])


class BuildPayload(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-build-beta-"))
        shutil.copy(ROOT / "build.py", self.tmp)
        shutil.copytree(ROOT / "tools", self.tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data", self.tmp / "data")
        shutil.copytree(ROOT / "web" / "data" / "history", self.tmp / "web" / "data" / "history")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, *args):
        out = self.tmp / "out.json"
        r = subprocess.run([sys.executable, "build.py", *args, "--out", str(out)], cwd=self.tmp, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(out.read_text())

    def test_full_and_public_carry_betas(self):
        for args in ((), ("--public",)):
            d = self.build(*args)
            spy = next(h for h in d["holdings"] if h["symbol"] == "SPY")
            self.assertEqual(spy["beta"], "1.0000")
            self.assertEqual(d["risk"]["market"], "SPY")
            self.assertIsNotNone(d["risk"]["portfolio_beta"])
            # A new listing with under MIN_OBS returns is a legitimate null, so only the shape is checked.
            self.assertTrue(all(h["beta"] is None or isinstance(h["beta"], str) for h in d["holdings"]))

    def test_corrupt_history_does_not_break_the_build(self):
        (self.tmp / "web" / "data" / "history" / "MU.json").write_text("{not json")
        d = self.build()
        mu = next(h for h in d["holdings"] if h["symbol"] == "MU")
        self.assertIsNone(mu["beta"])
        self.assertIsNotNone(d["risk"]["portfolio_beta"])

    def test_corrupt_market_history_gives_dashes(self):
        (self.tmp / "web" / "data" / "history" / "SPY.json").write_text("{not json")
        d = self.build()
        self.assertIsNone(d["risk"]["portfolio_beta"])
        self.assertTrue(all(h["beta"] is None for h in d["holdings"]))

    def test_missing_history_gives_null_and_excluded_weight(self):
        (self.tmp / "web" / "data" / "history" / "MU.json").unlink()
        d = self.build()
        mu = next(h for h in d["holdings"] if h["symbol"] == "MU")
        self.assertIsNone(mu["beta"])
        self.assertEqual(d["risk"]["excluded_symbols"], ["MU"])
        self.assertGreater(float(d["risk"]["excluded_weight"]), 0)


if __name__ == "__main__":
    unittest.main()
