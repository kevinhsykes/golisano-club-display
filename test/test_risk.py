"""Checks for tools/risk.py (beta vs SPY): python3 -m unittest discover -s test -p 'test_*.py'"""
import datetime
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

    def write(self, as_of):
        doc = {"symbol": "X", "as_of_utc": as_of, "closes": [
            {"date": "2026-11-27", "close": 10}, {"date": "2026-11-30", "close": 11}, {"date": "2026-12-01", "close": 12}]}
        (self.tmp / "X.json").write_text(json.dumps(doc))

    def test_open_day_bar_dropped(self):
        self.write("2026-12-01T18:17:00Z")                    # 1:17 PM ET: still trading
        self.assertEqual(risk.load_closes(self.tmp, "X")[-1][0], datetime.date(2026, 11, 30))

    def test_closed_day_bar_kept(self):
        self.write("2026-12-01T21:00:00Z")                    # 4:00 PM ET
        self.assertEqual(risk.load_closes(self.tmp, "X")[-1][0], datetime.date(2026, 12, 1))

    def test_early_close_from_calendar(self):
        doc = {"symbol": "X", "as_of_utc": "2026-11-27T18:30:00Z", "closes": [   # 1:30 PM ET after a 1 PM close
            {"date": "2026-11-26", "close": 10}, {"date": "2026-11-27", "close": 11}]}
        (self.tmp / "X.json").write_text(json.dumps(doc))
        cal = {"early_closes": {"2026-11-27": "13:00"}}
        self.assertEqual(len(risk.load_closes(self.tmp, "X", cal)), 2)
        self.assertEqual(len(risk.load_closes(self.tmp, "X")), 1)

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
        (self.tmp / "DOCN.json").write_text(json.dumps({"symbol": "DOCN", "closes": closes}))
        pts = risk.load_closes(self.tmp, "DOCN")
        flagged = [d.isoformat() for d, _ in risk.big_moves(pts)]
        self.assertEqual(flagged, ["2026-05-05", "2026-05-07"])
        unreviewed = [d for d in flagged if ("DOCN", d) not in risk.REVIEWED_MOVES]
        self.assertEqual(unreviewed, ["2026-05-07"])

    def test_bad_closes_are_dropped(self):
        closes = [{"date": "2026-05-01", "close": 10.0}, {"date": "2026-05-04", "close": 0},
                  {"date": "2026-05-05", "close": -3}, {"date": "2026-05-06", "close": 11.0}]
        (self.tmp / "X.json").write_text(json.dumps({"symbol": "X", "closes": closes}))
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
