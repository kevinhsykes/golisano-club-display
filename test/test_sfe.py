"""Checks for tools/sfe.py (Speaking from Experience recap): python3 -m unittest discover -s test -p 'test_*.py'"""
import copy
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
sys.path.insert(0, str(ROOT / "tools"))
import sfe  # noqa: E402
from holdings import holdings_at, transactions  # noqa: E402

SRC = ROOT / "data" / "source"
ET = ZoneInfo("America/New_York")
D = datetime.date.fromisoformat
# The rule, window and run-out tests use a frozen copy of the 2026-27 calendar, never the live file,
# so the quarterly calendar edit (a new quarter, an add/remove override) can never turn CI red and
# stop the price deploys. The live file gets only the light LiveCalendar check below.
FIXTURE = ROOT / "test" / "fixtures" / "sfe-calendar-2026-27.json"
LIVE_CAL = SRC / "sfe-calendar.json"
CAL_DOC = json.loads(FIXTURE.read_text())
CAL_DOC["add"], CAL_DOC["remove"] = [], []
NYSE = json.loads((SRC / "xnys-calendar.json").read_text())


def et(s):
    """'2027-01-12 22:00' in New York time -> aware datetime."""
    return datetime.datetime.fromisoformat(s).replace(tzinfo=ET)


def z(s):
    """ET wall time -> the history's ISO UTC form."""
    return et(s).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pt(when, twr, spy, kind="close"):
    return {"as_of_utc": z(when), "date": z(when)[:10], "twr": str(twr), "spy": str(spy), "kind": kind}


def cal(**changes):
    doc = copy.deepcopy(CAL_DOC)
    doc.update(changes)
    return sfe.parse_calendar(doc)


def dates(c, name):
    return [d.isoformat() for d in sfe.quarter_dates(c)[name]]


# A small club: AAA and SPY on the statement; BBB bought inside the Jan 6 -> Jan 13 window.
POSITIONS = {
    "opening_positions": [{"symbol": "AAA", "shares": "10", "cost_basis": "1000"},
                          {"symbol": "CCC", "shares": "5", "cost_basis": "1000"},
                          {"symbol": "SPY", "shares": "4", "cost_basis": "2400"}],
    "transactions": [
        {"id": "edge-start", "type": "buy", "symbol": "AAA", "trade_date": "2027-01-05", "executed_at_utc": z("2027-01-05 16:05"),
         "shares": "1", "price": "100", "fees": None, "status": "confirmed"},
        {"id": "bbb", "type": "buy", "symbol": "BBB", "trade_date": "2027-01-07", "executed_at_utc": z("2027-01-07 11:00"),
         "shares": "3", "price": "50", "fees": None, "status": "confirmed"},
        {"id": "aaa-sell", "type": "sell", "symbol": "AAA", "trade_date": "2027-01-08", "executed_at_utc": z("2027-01-08 12:00"),
         "shares": "2", "price": "105", "fees": None, "status": "confirmed", "estimated": True},
        {"id": "edge-end", "type": "buy", "symbol": "CCC", "trade_date": "2027-01-12", "executed_at_utc": z("2027-01-12 16:05"),
         "shares": "1", "price": "190", "fees": None, "status": "confirmed"},
        {"id": "after", "type": "buy", "symbol": "CCC", "trade_date": "2027-01-13", "executed_at_utc": z("2027-01-13 10:00"),
         "shares": "1", "price": "191", "fees": None, "status": "confirmed"},
    ],
}


def history():
    return [
        pt("2026-09-22 09:45", 0, 600, "statement"),
        pt("2026-09-22 16:05", 0.01, 603),
        pt("2026-12-15 16:05", 0.04, 630),
        pt("2026-12-23 11:00", 0.05, 640, "intraday"),
        pt("2027-01-05 13:00", 0.045, 639, "intraday"),   # two points on Jan 5: the last one counts
        pt("2027-01-05 16:05", 0.05, 640),                 # edge-start trade has exactly this time
        pt("2027-01-07 16:03", 0.06, 642),
        pt("2027-01-12 13:30", 0.07, 646, "intraday"),
        pt("2027-01-12 16:05", 0.0815, 648),               # edge-end trade has exactly this time
        pt("2027-01-13 15:00", 0.09, 650, "intraday"),
    ]


BARS = {
    "AAA": [("2027-01-05", 100.0), ("2027-01-07", 104.0), ("2027-01-12", 110.0), ("2027-01-13", 111.0)],
    "BBB": [("2027-01-05", 55.0), ("2027-01-07", 49.0), ("2027-01-12", 40.0), ("2027-01-13", 41.0)],
    "CCC": [("2027-01-05", 200.0), ("2027-01-07", 199.0), ("2027-01-12", 190.0), ("2027-01-13", 189.0)],
    "SPY": [("2027-01-05", 640.0), ("2027-01-12", 648.0), ("2027-01-13", 650.0)],
}


def series_for(as_of):
    return lambda sym: ({"bars": [(D(d), p) for d, p in BARS[sym]], "as_of_utc": as_of} if sym in BARS else None)


def run(now, hist=None, calendar=None, public=False, bars_as_of=z("2027-01-13 15:00")):
    return sfe.recap(calendar or cal(), now, history() if hist is None else hist, NYSE, POSITIONS,
                     series_for=series_for(bars_as_of), holdings_at=holdings_at, transactions=transactions,
                     names={"AAA": "Alpha"}, risk_block={"portfolio_beta": "1.2000", "window_start": "x", "window_end": "y"},
                     public=public)


class Rule(unittest.TestCase):
    def test_winter_matches_the_club_managers_list(self):
        self.assertEqual(dates(cal(), "Winter 2026-27"),
                         ["2026-12-16", "2027-01-06", "2027-01-13", "2027-01-20", "2027-01-27", "2027-02-03", "2027-02-10"])

    def test_skip_reasons(self):
        c = cal()
        self.assertEqual(sfe.status(c, D("2026-12-09"))[1], "first week of classes")   # Dec 9 < Dec 3 + 7
        self.assertEqual(sfe.status(c, D("2027-02-17"))[1], "finals week")             # last Wed on/before Feb 19
        self.assertEqual(sfe.status(c, D("2026-12-23"))[1], "holiday break")
        self.assertEqual(sfe.status(c, D("2026-12-30"))[1], "holiday break")
        self.assertEqual(sfe.status(c, D("2026-12-02"))[1], "quarter break")           # between Fall and Winter
        self.assertTrue(sfe.status(c, D("2027-01-20"))[0])                             # MLK celebration is not a closure

    def test_first_week_boundary_is_seven_days(self):
        # Classes starting on a Wednesday: that Wednesday is skipped, the next one (start + 7) is not.
        self.assertEqual(dates(cal(), "Fall 2026")[0], "2026-09-16")
        self.assertEqual(dates(cal(), "Summer 2027")[0], "2027-06-09")

    def test_finals_is_the_last_wednesday_on_or_before_classes_end(self):
        self.assertEqual(dates(cal(), "Fall 2026")[-1], "2026-11-04")       # ends Tue Nov 17: Nov 11 is finals
        self.assertEqual(dates(cal(), "Spring 2027")[-1], "2027-05-05")     # ends Fri May 14: May 12 is finals

    def test_closed_wednesday_is_skipped(self):
        doc = copy.deepcopy(CAL_DOC)
        doc["quarters"][1]["closed_days"].append({"date": "2027-01-27", "label": "snow day"})
        c = sfe.parse_calendar(doc)
        self.assertNotIn("2027-01-27", dates(c, "Winter 2026-27"))
        self.assertEqual(sfe.status(c, D("2027-01-27"))[1], "snow day")

    def test_overrides_remove_then_add(self):
        c = cal(remove=[{"date": "2027-01-20", "reason": "club moved it"}, "2027-02-03"],
                add=[{"date": "2027-02-17", "reason": "extra session"}, "2027-02-03"])
        self.assertEqual(dates(c, "Winter 2026-27"),
                         ["2026-12-16", "2027-01-06", "2027-01-13", "2027-01-27", "2027-02-03", "2027-02-10", "2027-02-17"])
        self.assertEqual(sfe.status(c, D("2027-01-20"))[1], "club moved it")

    def test_bad_calendar_names_the_problem(self):
        doc = copy.deepcopy(CAL_DOC)
        doc["quarters"][2]["classes_end"] = "2027-13-01"
        with self.assertRaisesRegex(ValueError, "Spring 2027.classes_end"):
            sfe.parse_calendar(doc)
        doc = copy.deepcopy(CAL_DOC)
        doc["quarters"][1]["classes_start"] = "2026-11-01"
        with self.assertRaisesRegex(ValueError, "overlap"):
            sfe.parse_calendar(doc)


class Window(unittest.TestCase):
    def w(self, block, name="since_last_sfe"):
        return block["windows"][name]

    def check_jan13(self, b):
        self.assertEqual(b["target"]["date"], "2027-01-13")
        self.assertEqual(b["previous"]["date"], "2027-01-06")
        w = self.w(b)
        self.assertEqual((w["start"]["as_of_utc"], w["start"]["label"]), (z("2027-01-05 16:05"), "Jan 5 close"))
        self.assertEqual((w["end"]["as_of_utc"], w["end"]["label"], w["end"]["so_far"]), (z("2027-01-12 16:05"), "Jan 12 close", False))
        self.assertAlmostEqual(w["club"], 1.0815 / 1.05 - 1, places=6)
        self.assertAlmostEqual(w["spy"], 648 / 640 - 1, places=6)

    def test_tuesday_night_before_an_sfe(self):
        self.check_jan13(run(et("2027-01-12 22:00")))

    def test_sfe_wednesday_morning(self):
        b = run(et("2027-01-13 08:45"))
        self.check_jan13(b)
        self.assertTrue(b["target"]["is_today"])

    def test_wednesday_afternoon_still_targets_today(self):
        # A point saved that afternoon must not move the window: the end is Tuesday's close.
        self.check_jan13(run(et("2027-01-13 16:30")))

    def test_before_the_close_is_so_far(self):
        b = run(et("2027-01-12 14:00"))
        w = self.w(b)
        self.assertTrue(w["end"]["so_far"])
        self.assertEqual((w["end"]["as_of_utc"], w["end"]["label"]), (z("2027-01-12 13:30"), "Jan 12, 1:30 PM ET"))
        self.assertEqual(w["end"]["nominal_date"], "2027-01-12")

    def test_holiday_break(self):
        b = run(et("2026-12-23 12:00"))
        self.assertEqual((b["target"]["date"], b["previous"]["date"]), ("2027-01-06", "2026-12-16"))
        self.assertEqual(b["next_note"], "holiday break until then")
        w = self.w(b)
        self.assertEqual(w["start"]["label"], "Dec 15 close")
        self.assertTrue(w["end"]["so_far"])
        self.assertEqual(w["end"]["as_of_utc"], z("2026-12-23 11:00"))
        self.assertAlmostEqual(w["club"], 1.05 / 1.04 - 1, places=6)

    def test_mixed_gap_reasons_are_listed(self):
        b = run(et("2026-12-01 12:00"))
        self.assertEqual(b["target"]["date"], "2026-12-16")
        self.assertEqual(b["next_note"], "no SFE Dec 2: quarter break; Dec 9: first week of classes")

    def test_clamped_to_the_first_history_point(self):
        b = run(et("2026-09-22 20:00"))   # target Sept 23, previous Sept 16 (before the club's first point)
        w = self.w(b)
        self.assertEqual((b["target"]["date"], b["previous"]["date"]), ("2026-09-23", "2026-09-16"))
        self.assertTrue(w["clamped"])
        self.assertEqual(w["start"]["label"], "Sept 22 statement")
        self.assertEqual(w["end"]["label"], "Sept 22 close")
        self.assertAlmostEqual(w["club"], 0.01, places=6)
        self.assertEqual([p["club"] for p in b["series"]], [0.0, 0.01])   # the chart starts at the statement

    def test_before_the_club_started_has_no_numbers(self):
        b = run(et("2026-09-10 12:00"))
        self.assertIsNone(b["previous"])
        for name in ("since_last_sfe", "since_club_start", "quarter_to_date"):
            self.assertIsNone(self.w(b, name)["club"], name)
        self.assertEqual(b["trades"], [])
        self.assertEqual(b["series"], [])

    def test_after_the_calendar_ends(self):
        b = run(et("2027-09-01 12:00"))
        self.assertIsNone(b["target"])
        self.assertEqual(b["previous"]["date"], "2027-07-28")
        self.assertTrue(self.w(b)["end"]["so_far"])
        self.assertTrue(b["show_calendar_note"])
        self.assertIn("0 future SFE", b["calendar_warning"])
        self.assertIn("last quarter ended 2027-08-10", b["calendar_warning"])   # no negative day count
        self.assertNotIn("days)", b["calendar_warning"])

    def test_calendar_warning_window(self):
        self.assertIsNone(run(et("2027-01-12 22:00"))["calendar_warning"])
        b = run(et("2027-07-01 12:00"))   # 4 SFEs left (Jul 7-28), calendar ends Aug 10 in 40 days
        self.assertTrue(b["show_calendar_note"])
        self.assertNotIn("future SFE", b["calendar_warning"])
        self.assertIn("2027-08-10", b["calendar_warning"])
        self.assertIn("only 3", run(et("2027-07-08 12:00"))["calendar_warning"])

    def test_dedupe_and_gap_fallback(self):
        hist = [p for p in history() if not p["as_of_utc"].startswith(z("2027-01-12 13:30")[:10])]
        b = run(et("2027-01-12 22:00"), hist=hist)
        w = self.w(b)
        self.assertEqual(w["start"]["as_of_utc"], z("2027-01-05 16:05"))          # last of two points on Jan 5
        self.assertEqual((w["end"]["date"], w["end"]["nominal_date"], w["end"]["exact"]), ("2027-01-07", "2027-01-12", False))
        self.assertEqual(w["end"]["label"], "Jan 7 close")
        self.assertEqual([p["date"] for p in b["series"]], ["2027-01-05", "2027-01-07"])

    def test_since_start_and_quarter_to_date(self):
        b = run(et("2027-01-12 22:00"))
        since, qtd = self.w(b, "since_club_start"), self.w(b, "quarter_to_date")
        self.assertEqual(since["start"]["label"], "Sept 22 statement")
        self.assertAlmostEqual(since["club"], 0.0815, places=6)
        self.assertAlmostEqual(since["spy"], 648 / 600 - 1, places=6)
        self.assertEqual(qtd["quarter"], "Winter 2026-27")
        # Winter starts Thu Dec 3: from the Dec 2 close; no point then, so the latest before it (Sept 22 close).
        self.assertEqual((qtd["start"]["nominal_date"], qtd["start"]["label"]), ("2026-12-02", "Sept 22 close"))


class TradesAndMovers(unittest.TestCase):
    def test_trades_window_bounds(self):
        b = run(et("2027-01-12 22:00"))
        # after the start point (edge-start excluded), up to and including the end point (edge-end included)
        self.assertEqual([(t["date"], t["side"], t["symbol"]) for t in b["trades"]],
                         [("2027-01-07", "buy", "BBB"), ("2027-01-08", "sell", "AAA"), ("2027-01-12", "buy", "CCC")])
        self.assertEqual(b["trades"][0]["shares"], "3")
        self.assertTrue(b["trades"][1]["estimated"])

    def test_public_trades_have_no_share_counts(self):
        for t in run(et("2027-01-12 22:00"), public=True)["trades"]:
            self.assertNotIn("shares", t)

    def test_movers_with_a_mid_window_buy(self):
        m = run(et("2027-01-12 22:00"))["movers"]
        rows = {r["symbol"]: r for r in m["top"] + m["bottom"]}
        self.assertNotIn("SPY", rows)
        self.assertEqual([r["symbol"] for r in m["top"]], ["AAA", "CCC", "BBB"])
        self.assertEqual([r["symbol"] for r in m["bottom"]], [])     # three holdings: none left for the bottom list
        self.assertAlmostEqual(rows["AAA"]["change"], 0.10, places=6)
        self.assertAlmostEqual(rows["CCC"]["change"], -0.05, places=6)
        self.assertTrue(rows["BBB"]["bought_in_window"])
        self.assertEqual((rows["BBB"]["start_price"], rows["BBB"]["bought_date"]), (50.0, "2027-01-07"))
        self.assertAlmostEqual(rows["BBB"]["change"], -0.2, places=6)
        self.assertFalse(rows["AAA"]["bought_in_window"])

    def test_top_and_bottom_do_not_overlap(self):
        r = sfe.movers(POSITIONS, history()[4 + 1], history()[8], NYSE, series_for(z("2027-01-13 15:00")),
                       holdings_at, transactions, {}, so_far=False, n=1)
        self.assertEqual(([x["symbol"] for x in r["top"]], [x["symbol"] for x in r["bottom"]]), (["AAA"], ["BBB"]))

    def test_so_far_end_uses_the_open_bar(self):
        # History file saved at 1:30 PM on Jan 12: that bar is still open, used only for a "so far" end.
        s = series_for(z("2027-01-12 13:30"))("AAA")
        self.assertEqual(sfe.price_at(s, et("2027-01-12 13:30"), NYSE, allow_open=True)[:2], (D("2027-01-12"), 110.0))
        self.assertEqual(sfe.price_at(s, et("2027-01-12 17:00"), NYSE)[:2], (D("2027-01-07"), 104.0))


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="club-sfe-"))
        shutil.copy(ROOT / "build.py", self.tmp)
        shutil.copytree(ROOT / "tools", self.tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data", self.tmp / "data")
        shutil.copy(FIXTURE, self.tmp / "data" / "source" / "sfe-calendar.json")   # pinned, not the live file
        shutil.copytree(ROOT / "web" / "data" / "history", self.tmp / "web" / "data" / "history")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def build(self, *args):
        return subprocess.run([sys.executable, "build.py", "--out", str(self.tmp / "out.json"), *args], cwd=self.tmp,
                              capture_output=True, text=True)

    def test_payload_carries_the_block(self):
        r = self.build("--now", "2026-12-15T23:00:00Z")
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.loads((self.tmp / "out.json").read_text())["sfe"]
        self.assertEqual(s["target"]["date"], "2026-12-16")
        self.assertEqual(s["calendar_ends"], "2027-08-10")

    def test_a_broken_calendar_never_fails_the_build(self):
        (self.tmp / "data" / "source" / "sfe-calendar.json").write_text("{not json")
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING sfe", r.stderr)
        self.assertIn("error", json.loads((self.tmp / "out.json").read_text())["sfe"])

    def test_calendar_running_out_warns_but_builds(self):
        r = self.build("--now", "2027-07-20T15:00:00Z")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARNING SFE calendar", r.stderr)

    def test_public_build_has_no_share_counts_in_sfe(self):
        r = self.build("--public", "--now", "2026-11-12T23:00:00Z")   # window holds the Nov 11 trades
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.loads((self.tmp / "out.json").read_text())["sfe"]
        self.assertTrue(s["trades"])
        for t in s["trades"]:
            self.assertEqual(set(t), {"date", "side", "symbol", "name", "price", "estimated", "time_note"})
        text = json.dumps(s)
        for k in ('"shares"', '"value"', '"cost"', '"amount"'):
            self.assertNotIn(k, text)


class LiveCalendar(unittest.TestCase):
    """The file the club manager edits: it must parse and give every quarter at least one SFE.

    Adding a quarter or an override never changes this result. A broken file fails a pull request
    (the checks job), but on the price-deploy workflow (pages.yml: schedule/push/manual) it is only
    skipped with the reason, because build.py already survives a broken calendar and a red test there
    would stop the price refresh."""

    def test_live_calendar_parses_and_every_quarter_has_an_sfe(self):
        try:
            c = sfe.parse_calendar(json.loads(LIVE_CAL.read_text()))
            empty = [name for name, ds in sfe.quarter_dates(c).items() if not ds]
            if empty:
                raise ValueError(f"no SFE date in {', '.join(empty)}")
        except (OSError, ValueError) as e:   # json.JSONDecodeError is a ValueError
            event = os.environ.get("GITHUB_EVENT_NAME", "")
            if event and event != "pull_request":
                self.skipTest(f"WARNING data/source/sfe-calendar.json: {e} (not failing the price deploy)")
            self.fail(f"data/source/sfe-calendar.json: {e}")


if __name__ == "__main__":
    unittest.main()
