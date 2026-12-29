"""Scorecard, lots, dividends, trade-day moves and sold-symbol watch (tools/scorecard.py, tools/extras.py,
tools/holdings.py). Small hand-checkable cases plus checks on the built payloads."""
import json
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import scorecard  # noqa: E402
import extras  # noqa: E402
from holdings import lots, avg_cost_steps, watch_symbols  # noqa: E402


def positions(trades):
    return {"opening_positions": [{"symbol": "AAA", "shares": "10", "cost_basis": "1000"},
                                  {"symbol": "BBB", "shares": "4", "cost_basis": "400"}],
            "transactions": trades}


def t(id_, typ, sym, n, px, at):
    return {"id": id_, "type": typ, "symbol": sym, "shares": n, "price": px, "status": "confirmed",
            "executed_at_utc": at, "trade_date": at[:10]}


class Pace(unittest.TestCase):
    def test_full_year_is_the_annual_figure(self):
        self.assertAlmostEqual(scorecard.pace(0.10, 365), 0.10, places=12)

    def test_half_year_compounds(self):
        self.assertAlmostEqual(scorecard.pace(0.21, 182.5), 0.10, places=12)   # 1.1^2 = 1.21

    def test_zero_days_and_missing(self):
        self.assertEqual(scorecard.pace(0.5, 0), 0.0)
        self.assertIsNone(scorecard.pace(None, 10))


class Weighting(unittest.TestCase):
    def test_renormalises_over_covered_and_reports_coverage(self):
        r, cov = scorecard.period_return({"A": 0.5, "B": 0.25, "C": 0.25}, {"A": 0.10, "B": 0.20, "C": None}, 365)
        self.assertAlmostEqual(r, (0.5 * 0.10 + 0.25 * 0.20) / 0.75, places=12)
        self.assertAlmostEqual(cov, 0.75, places=12)

    def test_nothing_covered(self):
        self.assertEqual(scorecard.period_return({"A": 1.0}, {"A": None}, 30), (None, 0.0))

    def test_chain_compounds_periods_and_carries_gaps(self):
        out = scorecard.chain([(365, {"A": 1}, {"A": 0.10}), (365, {"B": 1}, {"B": None}), (365, {"A": 1}, {"A": 0.10})])
        self.assertAlmostEqual(out[0][0], 0.10, places=12)
        self.assertAlmostEqual(out[1][0], 0.10, places=12)      # no coverage: carried forward
        self.assertAlmostEqual(out[2][0], 0.21, places=12)

    def test_weights_change_with_holdings(self):
        # Half a year all in A (E=21%), then half a year all in B (E=0%): 10% in total.
        out = scorecard.chain([(182.5, {"A": 1}, {"A": 0.21, "B": 0.0}), (182.5, {"B": 1}, {"A": 0.21, "B": 0.0})])
        self.assertAlmostEqual(out[-1][0], 0.10, places=12)


class Lots(unittest.TestCase):
    def test_statement_lot_has_no_date_and_sale_is_pro_rata(self):
        # 10 at $100 (statement) + 5 bought at $120 = 15 shares, $1,600. Selling 12 (80%) leaves 20% of
        # every lot: 2 + 1 shares and $200 + $120 of cost, which is the average-cost basis $320.
        p = positions([t("b1", "buy", "AAA", "5", "120", "2026-10-01T15:00:00Z"),
                       t("s1", "sell", "AAA", "12", "130", "2026-11-01T15:00:00Z")])
        aaa = lots(p)["AAA"]
        self.assertIsNone(aaa[0]["date"])
        self.assertIn("not on record", aaa[0]["date_note"])
        self.assertEqual([l["remaining"] for l in aaa], [Decimal(2), Decimal(1)])
        self.assertEqual([l["cost_remaining"] for l in aaa], [Decimal(200), Decimal(120)])
        from holdings import holdings_at
        self.assertEqual(sum(l["cost_remaining"] for l in aaa), holdings_at(p)[1]["AAA"])

    def test_lots_add_up_to_the_basis_in_the_real_data(self):
        from holdings import holdings_at
        p = json.loads((ROOT / "data" / "source" / "positions.json").read_text())
        _, basis = holdings_at(p)
        for sym, ls in lots(p).items():
            if sym in basis:
                self.assertEqual(sum(l["cost_remaining"] for l in ls).quantize(Decimal("0.01")), basis[sym].quantize(Decimal("0.01")), sym)

    def test_average_cost_steps(self):
        p = positions([t("b1", "buy", "AAA", "10", "120", "2026-10-01T15:00:00Z")])
        steps = avg_cost_steps(p)["AAA"]
        self.assertEqual(steps[0][2], Decimal(100))
        self.assertEqual(steps[1][2], Decimal(110))


class Dividends(unittest.TestCase):
    ev = [{"symbol": "AAA", "ex_date": "2026-10-15", "amount_per_share": "0.333", "pay_date": "2026-10-30", "source": "x"},
          {"symbol": "AAA", "ex_date": "2026-12-20", "amount_per_share": "1", "pay_date": "2027-01-05", "source": "x"}]

    def test_shares_at_start_of_ex_date_and_cent_rounding(self):
        # A buy ON the ex-date does not qualify; the 10 statement shares do.
        p = positions([t("b1", "buy", "AAA", "5", "120", "2026-10-15T15:00:00Z")])
        rows = extras.dividends_received(p, self.ev, "2026-12-09")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["shares"], Decimal(10))
        self.assertEqual(rows[0]["amount"], Decimal("3.33"))
        self.assertEqual(rows[0]["status"], "paid")

    def test_never_before_the_ex_date(self):
        rows = extras.dividends_received(positions([]), self.ev, "2026-12-19")
        self.assertEqual([r["ex_date"] for r in rows], ["2026-10-15"])

    def test_sold_before_ex_date_does_not_count(self):
        p = positions([t("s1", "sell", "AAA", "10", "120", "2026-10-14T15:00:00Z")])
        self.assertEqual(extras.dividends_received(p, self.ev, "2026-12-09"), [])


class MovesAndWatch(unittest.TestCase):
    def test_switch_day(self):
        p = positions([t("s1", "sell", "BBB", "4", "150", "2026-12-01T15:00:00Z"),
                       t("b1", "buy", "AAA", "5", "130", "2026-12-01T15:00:00Z")])
        m = extras.moves_by_day(p, {}, [])[0]
        kinds = {l["symbol"]: l["kind"] for l in m["legs"]}
        self.assertEqual(kinds, {"BBB": "exit", "AAA": "add"})
        self.assertEqual(m["proceeds"], Decimal(600))
        self.assertEqual(m["bought"], Decimal(650))
        self.assertEqual(m["from_cash"], Decimal(50))
        self.assertEqual(m["realized"], Decimal(200))
        aaa = next(l for l in m["legs"] if l["symbol"] == "AAA")
        self.assertEqual((aaa["avg_before"], aaa["avg_after"]), (Decimal("100.0000"), Decimal("110.0000")))

    def test_cash_story_uses_only_reported_figures(self):
        rep = {"balance": "406.00", "as_of_utc": "2026-12-09T17:35:00Z", "spent_from_cash": "400"}
        c = extras.cash_story(rep, Decimal("3737.82"), Decimal("3312.34"))
        self.assertEqual((c["after"], c["spent"], c["before"]), (Decimal("406.00"), Decimal("400"), Decimal("806.00")))
        self.assertEqual(c["spent_est"], Decimal("425.48"))        # from estimated sale prices, shown beside
        no_spend = extras.cash_story({"balance": "406.00", "as_of_utc": "x"}, Decimal(1), Decimal(0))
        self.assertNotIn("before", no_spend)                       # never filled in from the estimate
        self.assertIsNone(extras.cash_story(None, Decimal(1), Decimal(0)))

    def test_watch_for_90_days_after_exit(self):
        p = positions([t("s1", "sell", "BBB", "4", "150", "2026-12-01T15:00:00Z")])
        self.assertEqual(watch_symbols(p, "2027-02-28T00:00:00Z"), ["BBB"])
        self.assertEqual(watch_symbols(p, "2027-03-02T00:00:00Z"), [])


class StopLoss(unittest.TestCase):
    """Only a stop-loss the club ADOPTED reaches the holdings (TV and portfolio page). None is adopted
    today, so a fixture flips MU's recorded proposal to adopted in a scratch copy of data/source."""

    def build_with(self, status):
        import shutil, tempfile, importlib
        tmp = Path(tempfile.mkdtemp(prefix="club-stop-"))
        try:
            src = tmp / "source"
            shutil.copytree(ROOT / "data" / "source", src)
            pos = json.loads((src / "positions.json").read_text())
            for tr in pos["transactions"]:
                if tr["symbol"] == "MU" and tr.get("stop_loss"):
                    tr["stop_loss"]["status"] = status
            (src / "positions.json").write_text(json.dumps(pos))
            sys.path.insert(0, str(ROOT))
            build = importlib.import_module("build")
            old = build.SRC
            build.SRC = src
            try:
                out = tmp / "p.json"
                build.main(public=False, out=out)
                return json.loads(out.read_text())
            finally:
                build.SRC = old
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_adopted_stop_reaches_the_holdings(self):
        mu = next(h for h in self.build_with("adopted")["holdings"] if h["symbol"] == "MU")
        self.assertEqual(mu["stop"]["price"], "659.76")

    def test_proposed_stop_does_not(self):
        mu = next(h for h in self.build_with("proposed")["holdings"] if h["symbol"] == "MU")
        self.assertNotIn("stop", mu)


    def test_tv_draws_the_stop_on_holdings_and_new_positions(self):
        tv = (ROOT / "web" / "tv.html").read_text(encoding="utf-8")
        self.assertIn("stopLine(r)", tv)
        self.assertRegex(tv, r"stop-\$\{r\.stopLevel\}")
        self.assertIn("Stop-loss $${fmtPrice(r.stopPrice)}", tv)


class Wording(unittest.TestCase):
    def test_no_trade_waits_for_an_exact_fill(self):
        # D4: the club gets no exact brokerage fills, so no estimated trade may say one is coming.
        pos = json.loads((ROOT / "data" / "source" / "positions.json").read_text())
        for tr in pos["transactions"]:
            if tr.get("estimated"):
                self.assertIs(tr.get("fill_expected"), False, tr["id"])
                self.assertNotIn("replaced when", tr["price_note"], tr["id"])

    def test_dividend_status_says_public_records(self):
        # D12: "paid" is per public records, never a bare "paid" that suggests a statement confirmed it.
        out = extras.dividends_received(positions([]), [
            {"symbol": "AAA", "ex_date": "2026-10-01", "amount_per_share": "1", "pay_date": "2026-10-15"},
            {"symbol": "BBB", "ex_date": "2026-10-01", "amount_per_share": "1", "pay_date": "2026-12-15"},
            {"symbol": "BBB", "ex_date": "2026-11-01", "amount_per_share": "1"}], "2026-12-09")
        self.assertEqual([d["status_text"] for d in out], [
            "earned Oct 1; paid Oct 15 per public records", "earned Oct 1; pays Dec 15 per public records",
            "earned Nov 1; pay date not found in public records"])


class BuiltPayloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = ROOT / "test" / ".tmp-full.json"
        pub = ROOT / "test" / ".tmp-public.json"
        subprocess.run([sys.executable, str(ROOT / "build.py"), "--out", str(tmp)], check=True, capture_output=True)
        subprocess.run([sys.executable, str(ROOT / "build.py"), "--public", "--out", str(pub)], check=True, capture_output=True)
        cls.full, cls.pub = json.loads(tmp.read_text()), json.loads(pub.read_text())
        tmp.unlink(); pub.unlink()

    def test_scorecard_starts_at_zero_on_the_statement(self):
        sc = self.full["scorecard"]
        self.assertEqual(sc["baseline_date"], "2026-09-22")
        self.assertEqual(sc["points"][0]["t"], "2026-09-22T13:45:00Z")
        self.assertEqual((sc["points"][0]["analyst"], sc["points"][0]["capm"], sc["points"][0]["actual"]), (0.0, 0.0, 0.0))
        self.assertEqual(sc["points"][-1]["actual"], round(float(self.full["history"][-1]["twr_total"]), 6))

    def test_baseline_uses_only_sources_dated_by_sept_22(self):
        base = next(r for r in self.full["projections"] if r.get("kind") == "baseline")
        self.assertLessEqual(base["risk_free"]["date"], "2026-09-22")
        self.assertLessEqual(base["market_premium"]["date"], "2026-09-22")
        for h in base["holdings"]:
            if h["target"]:
                self.assertLessEqual(h["target"]["captured_utc"][:10], "2026-09-22", h["symbol"])
                self.assertTrue(h["target"]["source_url"].startswith("https://web.archive.org/web/2026"), h["symbol"])

    def test_daily_and_history_are_one_series_at_every_close(self):
        # Every saved point taken at or after a session's close must equal the daily series on that date:
        # same value to the cent and the same time-weighted returns. One series, never two answers.
        import datetime as dt
        from zoneinfo import ZoneInfo
        sys.path.insert(0, str(ROOT / "tools"))
        from daily import close_utc
        d, h = self.full["daily"], self.full["history"]
        at = {day: i for i, day in enumerate(d["dates"])}
        # The last saved snapshot at or after a session's close is that session's close (the Sept 29
        # after-hours composite from the earlier dashboard is not a snapshot and is left out).
        last = {}
        for pt in h[1:]:
            day = dt.datetime.fromisoformat(pt["as_of_utc"].replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date().isoformat()
            if pt["kind"] != "after-hours composite" and pt["as_of_utc"] >= close_utc(day, self.full["calendar"]):
                self.assertEqual(pt["kind"], "close", day)
                last[day] = pt
        # With no saved snapshot of an ex-date's close, that dividend joins `history` at the next point, so it misses
        # the moves in between. `slack` is that known difference: zero while every ex-date's close is saved.
        slack, total = {}, 0.0
        for prev, pt in zip(h, h[1:]):
            earned = float(pt["div"]) - float(prev["div"])
            lo, hi = prev["as_of_utc"], pt["as_of_utc"]
            skipped = [d["twr"][i] for i, t in enumerate(d["ts"]) if lo < t < hi]
            if earned and skipped:
                total += earned / float(prev["value"]) * max(abs((1 + float(pt["twr"])) / (1 + x) - 1) for x in skipped)
            slack[hi] = total
        checked = 0
        for day, pt in last.items():
            if day in at:
                i = at[day]
                self.assertAlmostEqual(float(pt["value"]), float(d["value"][i]), places=2, msg=day)
                self.assertAlmostEqual(float(pt["twr"]), d["twr"][i], places=7, msg=day)
                self.assertAlmostEqual(float(pt["twr_total"]), d["twr_total"][i], delta=5e-8 + slack[pt["as_of_utc"]], msg=day)
                checked += 1
        self.assertGreaterEqual(checked, 30)

    def test_history_closes_are_the_official_spy_close(self):
        # Decision D15: a closing history point is valued at Yahoo's official close (after the closing
        # auction), so the TV's race and month charts (history[].spy) give the S&P 500's published figures.
        sys.path.insert(0, str(ROOT / "tools"))
        import risk
        official = {d.isoformat(): c for d, c in risk.load_closes(ROOT / "web" / "data" / "history", "SPY", self.full["calendar"])}
        checked = 0
        for pt in self.full["history"]:
            if pt["kind"] == "close" and pt["date"] in official:
                self.assertEqual(float(pt["spy"]), official[pt["date"]], pt["as_of_utc"])
                self.assertIn("official close", pt["note"], pt["as_of_utc"])
                checked += 1
        self.assertGreaterEqual(checked, 30)
        nov30 = [pt for pt in self.full["history"] if pt["kind"] == "close" and pt["date"] == "2026-11-30"]
        self.assertEqual([pt["spy"] for pt in nov30], ["732.92"])      # the 4:00 PM save said 731.66

    def test_scorecard_actual_is_the_history_series(self):
        sc, h = self.full["scorecard"], self.full["history"]
        by = {pt["as_of_utc"]: pt for pt in h}
        for p in sc["points"][1:]:
            self.assertAlmostEqual(p["actual"], float(by[p["t"]]["twr_total"]), places=6)

    def test_trade_day_cash_does_not_publish_the_source_note(self):
        reports = [m["cash_after"] for m in self.full["moves"] if m["cash_after"]]
        self.assertTrue(reports)
        for report in reports:
            self.assertEqual(set(report), {"balance", "as_of_utc"})

    def test_public_payload_keeps_new_blocks_free_of_sizes_and_exact_ratios(self):
        # Share counts, dollar amounts, average costs, lot fractions and exact weights all give the share
        # counts back with public prices (test_public_privacy.py), so the new blocks carry none of them.
        p = self.pub
        self.assertIsNone(p["daily"])
        self.assertIsNone(p["scorecard"])
        for d in p["dividends"]:
            self.assertEqual(set(d) & {"amount", "shares"}, set(), d["symbol"])
        for h in p["holdings"]:
            self.assertNotIn("avg_cost_steps", h)
            for lot in h["lots"]:
                self.assertEqual(set(lot) & {"shares", "remaining", "remaining_frac", "cost", "cost_remaining"}, set())
                if lot["id"].startswith("statement-"):
                    self.assertNotIn("price", lot, "a statement lot's price is cost / shares")
        for m in p["moves"]:
            self.assertEqual(set(m) & {"bought", "proceeds", "from_cash", "realized", "cash_after", "cash",
                                       "sold_weights", "bought_weights", "funded_by_sales"}, set())
            for leg in m["legs"]:
                self.assertEqual(set(leg) & {"shares_before", "shares_after", "avg_before", "avg_after",
                                             "lots_before", "lots_after", "bought", "proceeds"}, set())
                if leg["realized_pct"] is not None:
                    self.assertEqual(Decimal(leg["realized_pct"]) % Decimal("0.01"), 0, "a sale's result is rounded to 1%")
                for tr in leg["trades"]:
                    self.assertNotIn("shares", tr); self.assertNotIn("amount", tr)
        for r in p["projections"]:
            for h in r["holdings"]:
                self.assertNotIn("weight", h)
        text = json.dumps(p)
        for k in ('"_w"', '"_prices"', '"twr_total"', '"div"'):
            self.assertNotIn(k, text)

    def test_dividends_match_the_public_records(self):
        # Cross-checked by hand on Dec 9 (recon): 8 payments earned since Sept 22, $79.20 in all, $63.36
        # paid by Dec 9. CAT and MU were bought after their ex-dates, so they earned nothing.
        divs = [d for d in self.full["dividends"] if d["ex_date"] <= "2026-12-09"]
        self.assertEqual(len(divs), 8)
        self.assertEqual(sum(Decimal(d["amount"]) for d in divs), Decimal("79.20"))
        # "Paid" grows as pay dates pass (MSFT's $4.90 on Dec 10), so check the hand count by date.
        self.assertEqual(sum(Decimal(d["amount"]) for d in divs if d["pay_date"] <= "2026-12-09"), Decimal("63.36"))
        self.assertNotIn("CAT", {d["symbol"] for d in divs})
        self.assertNotIn("MU", {d["symbol"] for d in divs})

    def test_december_dividends_after_the_dec_9_reconciliation(self):
        # Yahoo ex-dates and per-share amounts, StockAnalysis pay dates. Round each payment to cents.
        earned = {(d["symbol"], d["ex_date"]): (Decimal(d["amount"]), d["pay_date"])
                  for d in self.full["dividends"] if "2026-12-09" < d["ex_date"] <= "2026-12-24"}
        self.assertEqual(earned, {
            ("META", "2026-12-14"): (Decimal("4.73"), "2026-12-22"),  # 9 x 0.525
            ("SPY", "2026-12-18"): (Decimal("133.21"), "2027-01-29"),  # 57 x 2.337
        })

    def test_capm_inputs_are_the_recorded_ones(self):
        rec = {r["date"]: r for r in self.full["projections"]}
        self.assertEqual((rec["2026-09-22"]["risk_free"]["value"], rec["2026-09-22"]["market_premium"]["value"]), ("0.0443", "0.0414"))
        self.assertEqual((rec["2026-12-09"]["risk_free"]["value"], rec["2026-12-09"]["market_premium"]["value"]), ("0.047", "0.0462"))
        # One ERP series for every record (tools/erp.py): Damodaran's ERPbymonth.xlsx, the same column.
        self.assertEqual(rec["2026-09-22"]["market_premium"]["column"], rec["2026-12-09"]["market_premium"]["column"])


if __name__ == "__main__":
    unittest.main()
