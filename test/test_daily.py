"""Checks for tools/daily.py (daily series, flows, contributions): python3 -m unittest discover -s test -p 'test_*.py'"""
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from daily import daily_series, close_utc  # noqa: E402

CAL = {"early_closes": {"2026-11-27": "13:00"}, "weekday_holidays": []}


def positions(*trades):
    return {"opening_positions": [{"symbol": "SPY", "shares": "10", "cost_basis": "900"},
                                  {"symbol": "X", "shares": "100", "cost_basis": "1000"}],
            "transactions": list(trades)}


def trade(typ, sym, when, shares, price, tid=None):
    return {"id": tid or f"{when}-{typ}-{sym}", "type": typ, "symbol": sym, "trade_date": when[:10], "executed_at_utc": when,
            "shares": shares, "price": price, "fees": None, "status": "confirmed"}


CLOSES = {"SPY": {"2026-09-22": 100, "2026-09-23": 110, "2026-09-24": 99, "2026-09-25": 99},
          "X": {"2026-09-22": 10, "2026-09-23": 10, "2026-09-24": 12, "2026-09-25": 6},
          "Y": {"2026-09-22": 50, "2026-09-23": 50, "2026-09-24": 50, "2026-09-25": 55}}
STATEMENT = {"SPY": "1000", "X": "1000"}


class DailySeries(unittest.TestCase):
    def test_close_time_follows_early_closes_and_dst(self):
        self.assertEqual(close_utc("2026-09-23", CAL), "2026-09-23T20:00:00Z")   # EDT
        self.assertEqual(close_utc("2026-11-27", CAL), "2026-11-27T18:00:00Z")   # EST, 1 PM early close

    def test_starts_at_the_statement_and_values_each_close(self):
        d = daily_series(positions(), CLOSES, CAL, STATEMENT, [])
        self.assertEqual(d["dates"][:2], ["2026-09-22", "2026-09-22"])
        self.assertEqual(d["value"][0], Decimal(2000))
        self.assertEqual(d["value"][2], Decimal(10 * 110 + 100 * 10))
        self.assertAlmostEqual(float(d["twr"][2]), 2100 / 2000 - 1)

    def test_a_buy_is_a_flow_not_a_gain(self):
        # Buy 20 Y at 50 on Sept 24: 1,000 of new money. Y is flat that day, so the day's return is SPY and X only.
        p = positions(trade("buy", "Y", "2026-09-24T15:00:00Z", "20", "50"))
        d = daily_series(p, CLOSES, CAL, STATEMENT, [])
        i = d["dates"].index("2026-09-24")
        self.assertEqual(d["flow"][i], Decimal(1000))
        v_prev, v = 10 * 110 + 100 * 10, 10 * 99 + 100 * 12 + 20 * 50
        self.assertAlmostEqual(float(d["ret"][i]), v / (v_prev + 1000) - 1)
        self.assertAlmostEqual(float(d["contrib"]["Y"][i]), 0.0)

    def test_contributions_add_up_to_the_day_return_with_a_sale(self):
        p = positions(trade("sell", "X", "2026-09-24T15:00:00Z", "100", "11"), trade("buy", "Y", "2026-09-24T15:01:00Z", "22", "50"))
        d = daily_series(p, CLOSES, CAL, STATEMENT, [])
        for i in range(1, len(d["dates"])):
            total = sum(c[i] for c in d["contrib"].values())
            self.assertAlmostEqual(float(total), float(d["ret"][i]), places=12)
        i = d["dates"].index("2026-09-24")
        # X: held 100 at 10 yesterday, sold at 11 -> +100 of P&L, over the day's base
        base = (10 * 110 + 100 * 10) + d["flow"][i]
        self.assertAlmostEqual(float(d["contrib"]["X"][i]), float(Decimal(100) / base))
        self.assertEqual(d["weight"]["X"][i], 0)

    def test_dividend_counts_on_its_ex_date_in_total_only(self):
        divs = [{"symbol": "SPY", "ex_date": "2026-09-25", "amount": Decimal("20")}]
        d = daily_series(positions(), CLOSES, CAL, STATEMENT, divs)
        i = d["dates"].index("2026-09-25")
        self.assertAlmostEqual(float(d["div_contrib"]["SPY"][i]), 20 / (10 * 99 + 100 * 12))
        self.assertLess(d["twr"][i], d["twr_total"][i])
        self.assertEqual(d["div_contrib"]["SPY"][i - 1], 0)

    def test_missing_close_keeps_the_previous_and_is_listed(self):
        # Second case: SPY has no close on Sept 24, so the series skips that day, but X's close then (12) is still its newest.
        for gaps, day, value in (({"X": "2026-09-24"}, "2026-09-24", 10 * 99 + 100 * 10),
                                 ({"SPY": "2026-09-24", "X": "2026-09-25"}, "2026-09-25", 10 * 99 + 100 * 12)):
            with self.subTest(gaps=gaps):
                closes = {s: {k: v for k, v in c.items() if k != gaps.get(s)} for s, c in CLOSES.items()}
                d = daily_series(positions(), closes, CAL, STATEMENT, [])
                self.assertEqual(d["filled"], [(day, "X")])
                self.assertEqual(d["value"][d["dates"].index(day)], Decimal(value))

    def test_no_closes_at_all_for_a_held_symbol_gives_none(self):
        self.assertIsNone(daily_series(positions(), {"SPY": CLOSES["SPY"]}, CAL, STATEMENT, []))


class AgreesWithSavedHistory(unittest.TestCase):
    def test_daily_twr_matches_the_saved_history_chain(self):
        """The daily series and build.py's saved-snapshot chain are two samplings of the same holdings and
        prices, so they must end at the same time-weighted return (when the last points are the same close)."""
        p = ROOT / "web" / "data" / "portfolio.json"
        if not p.exists():
            self.skipTest("build.py has not been run")
        doc = json.loads(p.read_text())
        d, h = doc.get("daily"), doc["history"][-1]
        if not d or h["kind"] != "close" or h["date"] != d["dates"][-1]:
            self.skipTest("newest saved point is not the newest daily close")
        self.assertAlmostEqual(d["twr"][-1], float(h["twr"]), places=5)
        self.assertAlmostEqual(d["twr_total"][-1], float(h["twr_total"]), places=5)


if __name__ == "__main__":
    unittest.main()


class SameCloseSamePrice(unittest.TestCase):
    def test_daily_value_equals_saved_history_at_every_saved_close(self):
        """Review finding: the daily series and `history` once priced the same close from two sources. Every
        saved closing snapshot in `history` must now give the daily series the same value to the cent."""
        p = ROOT / "web" / "data" / "portfolio.json"
        if not p.exists():
            self.skipTest("build.py has not been run")
        doc = json.loads(p.read_text())
        d = doc.get("daily")
        if not d:
            self.skipTest("no daily series")
        by_date = {dt: v for dt, v in zip(d["dates"][1:], d["value"][1:])}
        # The session's close is its LAST saved snapshot at or after the close (closing prices settle a
        # few minutes after 4 PM); an earlier one the same session is superseded.
        last = {}
        for h in doc["history"]:
            if h["kind"] == "close":
                last[h["date"]] = h
        checked = 0
        for day, h in last.items():
            if day in by_date:
                self.assertAlmostEqual(float(by_date[day]), float(h["value"]), delta=0.011, msg=day)
                checked += 1
        self.assertGreater(checked, 10)
