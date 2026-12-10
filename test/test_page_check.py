"""Pages in headless Chromium (tools/page_check.py): what a reader sees when a payload field is missing.

Each test opens a real page, often with a changed copy of the payload, and checks what is on screen:
no "NaN", "undefined" or "Infinity", no section left blank by a script error, and numbers that agree.
The cases come from the local-model UI audit of Dec 10, 2026 (each test names the report and finding).

Needs Chromium or Chrome (CHROME_PATH or the PATH) and the built payloads; skipped without a browser.
"""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import page_check  # noqa: E402
import screens  # noqa: E402

FULL = ROOT / "web" / "data" / "portfolio.json"
PUBLIC_Q = "data=data/portfolio.public.json"
HAVE = screens.find_chromium() is not None and FULL.exists()


def full_payload() -> dict:
    return json.loads(FULL.read_text(encoding="utf-8"))


class PageCheckTool(unittest.TestCase):
    """The page list and the three data modes (no browser needed)."""

    def test_every_page_in_three_modes(self):
        urls = page_check.page_urls("index")
        self.assertEqual(urls, ["index.html", "index.html?amounts=hide", f"index.html?{PUBLIC_Q}"])

    def test_tv_is_checked_per_panel(self):
        urls = page_check.page_urls("tv")
        self.assertIn("tv.html?panel=overview", urls)
        self.assertIn(f"tv.html?panel=moves&{PUBLIC_Q}", urls)

    def test_scan_matches_the_bad_words_only(self):
        self.assertIn("NaN", page_check.SCAN)
        self.assertIn("undefined", page_check.SCAN)
        self.assertIn("Infinity", page_check.SCAN)


@unittest.skipUnless(HAVE, "needs Chromium and web/data/portfolio.json (python3 build.py)")
class BrowserCase(unittest.TestCase):
    browser: page_check.Browser

    @classmethod
    def setUpClass(cls):
        cls.browser = page_check.Browser(no_sandbox=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()

    def check(self, url, **kw):
        return self.browser.check(url, wait=kw.pop("wait", 0.8), **kw)

    def assertClean(self, r):
        self.assertFalse(r.problem, r.problem)
        self.assertEqual(r.errors, [], f"{r.url}: script errors")
        self.assertEqual(r.bad_text, [], f"{r.url}: NaN/undefined/Infinity on screen")


class Overview(BrowserCase):
    """index.html, site.js, charts.js (reports 1 and 2)."""

    def test_percent_only_payload_lots_and_moves_have_no_nan(self):
        # report 2, finding 10: lots table "NaN% left $NaN −NaN%"; the moves chip "avg $NaN"
        r = self.check(f"index.html?open=AAPL,GOOGL&{PUBLIC_Q}",
                       probe="document.querySelector('#rows tr.lots')?.innerText || ''")
        self.assertClean(r)
        self.assertIn("not in this data", r.value)

    def test_a_leg_without_trades_does_not_blank_the_holdings(self):
        # report 2, finding 1: renderMoves read l.trades[0].estimated and threw before the holdings
        p = full_payload()
        p["moves"][0]["legs"][0]["trades"] = []
        fx = self.browser.fixture("leg-no-trades.json", p)
        r = self.check(f"index.html?data={fx}", probe="[document.querySelectorAll('#rows tr.row').length, document.querySelectorAll('#moves .legchip').length]")
        self.assertClean(r)
        rows, chips = r.value
        self.assertGreater(rows, 5, "holdings table is empty")
        self.assertEqual(chips, len(p["moves"][0]["legs"]))

    def test_contribution_column_adds_up_to_the_return_with_dividends(self):
        # report 5, finding 10 (one contribution figure everywhere): the footer total equals the
        # "Since Sept 22" figure, which includes dividends
        r = self.check("index.html", probe="""(() => {
          const foot = [...document.querySelectorAll('#foot td')].map(td => td.textContent.trim());
          const since = [...document.querySelectorAll('#kpis > div')].find(d => /Since Sept 22/.test(d.textContent)).querySelector('.v').textContent;
          return { sum: foot[8], since };
        })()""")
        self.assertClean(r)
        num = lambda s: float(s.replace("−", "-").replace("+", "").replace("%", ""))  # noqa: E731
        self.assertAlmostEqual(num(r.value["sum"]), num(r.value["since"]), delta=0.06)

    def test_escape_closes_the_search_from_a_result_and_shortcuts_wait(self):
        # report 2, finding 8: Escape only worked in the input; "t" changed the theme behind the dialog
        act = """(async () => {
          const tick = () => new Promise(r => setTimeout(r, 80));
          const btn = document.querySelector('#theme-btn'); btn.focus();
          document.dispatchEvent(new KeyboardEvent('keydown', { key: '/', bubbles: true })); await tick();
          const item = document.querySelector('#cmdk .cmdk-item'); item.focus();
          window.__theme0 = document.documentElement.dataset.theme || 'system';
          item.dispatchEvent(new KeyboardEvent('keydown', { key: 't', bubbles: true })); await tick();
          window.__theme1 = document.documentElement.dataset.theme || 'system';
          item.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await tick();
        })()"""
        r = self.check("index.html", act=act, probe="""({ hidden: document.getElementById('cmdk').hidden,
          theme: window.__theme0 === window.__theme1, back: document.activeElement?.id || document.activeElement?.tagName })""")
        self.assertClean(r)
        self.assertEqual(r.value, {"hidden": True, "theme": True, "back": "theme-btn"})

    def test_enter_on_a_focused_chart_dot_follows_its_link(self):
        # report 1, finding 3: chart rows and dots with a link could be focused but not opened
        act = """(() => { const g = document.querySelector('#scat .sdot[role="link"]'); g.focus();
          setTimeout(() => g.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })), 0); })()"""
        r = self.check("risk.html", act=act, settle=1.5, probe="location.pathname + location.search")
        self.assertFalse(r.problem, r.problem)
        self.assertIn("holding.html?s=", r.value)


class Analytics(BrowserCase):
    """performance.html, risk.html, outlook.html (report 3)."""

    def test_clicking_a_bar_on_a_fresh_visit_charts_it(self):
        # report 3, finding 1: picked was null, so picked.filter threw
        act = """(() => { const g = document.querySelector('#bars .barrow'); g.dispatchEvent(new MouseEvent('click', { bubbles: true })); })()"""
        r = self.check("performance.html", act=act, probe="new URLSearchParams(location.search).get('show')")
        self.assertClean(r)
        self.assertTrue(r.value, "the click did not update the charted holdings")

    def test_enter_on_a_focused_bar_toggles_it(self):
        # report 3, finding 13: the bars were click-only
        act = """(() => { const g = document.querySelector('#bars .barrow'); g.focus(); g.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); })()"""
        r = self.check("performance.html", act=act, probe="new URLSearchParams(location.search).get('show')")
        self.assertClean(r)
        self.assertTrue(r.value)

    def test_benchmark_table_and_club_return_agree_with_a_live_point(self):
        # report 3, finding 3: the table ended at the live point, the summary at the last close
        from datetime import datetime, timedelta
        p = full_payload()
        last = p["daily"]["ts"][-1]
        t = (datetime.fromisoformat(last.replace("Z", "+00:00")) + timedelta(days=1, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for q in p["quotes"]["items"]:
            q["provider_update_at_utc"] = t
            q["price"] = str(round(float(q["price"]) * 1.03, 2))
        fx = self.browser.fixture("live-point.json", p)
        r = self.check(f"performance.html?data={fx}", wait=1.5, probe="""({ sum: document.querySelector('#sum3 .stat-big').textContent,
          table: [...document.querySelectorAll('#rt tr.club td')].at(-1).textContent })""")
        self.assertClean(r)
        self.assertEqual(r.value["sum"], r.value["table"])

    def test_share_of_the_total_never_flips_sign(self):
        # report 3, finding 7: with the club down, a gaining bar showed a negative "share"
        act = """(() => { const rows = [...document.querySelectorAll('#bars .barrow')];
          window.__tips = rows.map(g => { g.dispatchEvent(new PointerEvent('pointerenter', { bubbles: true })); return document.querySelector('#bars .ctip').textContent; }); })()"""
        r = self.check("performance.html", act=act, probe="window.__tips")
        self.assertClean(r)
        self.assertTrue(r.value)
        for tip in r.value:
            self.assertNotRegex(tip, r"-\d+%share")

    def test_drawdown_note_when_the_series_never_fell(self):
        # report 3, finding 6: troughI 0 read dates[-1]; ymdLabel(undefined) threw and blanked the page
        p = full_payload()
        p["daily"]["ret"] = [abs(float(x)) for x in p["daily"]["ret"]]
        fx = self.browser.fixture("never-fell.json", p)
        r = self.check(f"risk.html?data={fx}", probe="[document.getElementById('dd-note').textContent, document.querySelectorAll('#heat svg').length]")
        self.assertClean(r)
        self.assertIn("has not fallen", r.value[0])
        self.assertGreater(r.value[1], 0, "the sections after the drawdown did not draw")

    def test_outlook_with_no_betas_still_draws(self):
        # the outlook null beta (port.beta.value.toFixed threw); report 3, finding 15 (ratings)
        p = full_payload()
        for rec in p["projections"]:
            for h in rec["holdings"]:
                h["beta"] = None
                if h.get("target"):
                    h["target"] = {k: v for k, v in h["target"].items() if k not in ("buy", "hold", "sell")}
        fx = self.browser.fixture("no-betas.json", p)
        r = self.check(f"outlook.html?data={fx}", probe="[document.querySelectorAll('#kpis > div').length, document.querySelectorAll('#otbl tbody tr').length]")
        self.assertClean(r)
        self.assertEqual(r.value[0], 5)
        self.assertGreater(r.value[1], 5)


class HoldingTradesDividends(BrowserCase):
    """holding, trades, dividends, calendar, report (report 5)."""

    def test_holding_lots_on_the_percent_only_payload(self):
        # report 5, finding 1: "NaN% left", "$NaN", "−NaN%" in every statement lot
        r = self.check(f"holding.html?s=AAPL&{PUBLIC_Q}", probe="document.querySelector('.tbl tbody')?.innerText || ''")
        self.assertClean(r)
        self.assertIn("not in this data", r.value)

    def test_trade_markers_are_buy_and_sell_shapes(self):
        # report 5, finding 4: markers had `type`, charts.js reads `kind`, so every marker was a black rect
        r = self.check("holding.html?s=GOOGL", probe="[document.querySelectorAll('#chart .mk.buy, #chart .mk.sell').length, document.querySelectorAll('#chart .mk.undefined').length]")
        self.assertClean(r)
        self.assertGreater(r.value[0], 0)
        self.assertEqual(r.value[1], 0)

    def test_unknown_symbol_has_no_nan_price(self):
        # report 5, finding 5: holding.html?s=<not held> printed "$NaN"
        r = self.check("holding.html?s=ZZZZ", probe="document.querySelector('.h-px').innerText")
        # data/history/ZZZZ.json does not exist: that 404 is expected; nothing may throw
        r.errors = [e for e in r.errors if not e.startswith("network:")]
        self.assertClean(r)
        self.assertIn("no saved price", r.value)

    def test_watched_symbol_without_a_quote(self):
        # report 5, findings 5 and 6: watch price null read as $0 and "−100%" (a fall avoided)
        p = full_payload()
        w = p["watch"][0]
        w["price"] = None
        w["previous_close"] = None
        fx = self.browser.fixture("watch-no-quote.json", p)
        r = self.check(f"holding.html?s={w['symbol']}&data={fx}", probe="document.getElementById('page').innerText")
        self.assertClean(r)
        self.assertIn("no saved price for it", r.value)
        r = self.check(f"trades.html?data={fx}", probe="document.getElementById('since').innerText")
        self.assertClean(r)
        self.assertNotIn("100.0%", r.value)
        self.assertIn("no saved price", r.value)

    def test_dividend_charts_on_the_percent_only_payload(self):
        # report 5, finding 2: no amounts in that payload, so bars were "—" and tooltips "NaN bp"
        act = """(() => { const g = document.querySelector('#byh .barrow'); g.dispatchEvent(new PointerEvent('pointerenter', { bubbles: true }));
          window.__tip = document.querySelector('#byh .ctip').textContent; })()"""
        r = self.check(f"dividends.html?{PUBLIC_Q}", act=act, probe="""({ tip: window.__tip, bars: [...document.querySelectorAll('#byh .bval')].map(t => t.textContent),
          ret: [...document.querySelectorAll('#kpis > div')].at(-1).querySelector('.v').textContent })""")
        self.assertClean(r)
        self.assertIn("payment", r.value["tip"])
        self.assertNotIn("—", r.value["bars"])
        # report 5, finding 11: "Return from dividends +0.00 pts" was a fake zero
        self.assertEqual(r.value["ret"], "—")

    def test_owed_dividends_say_pays_not_paid(self):
        # report 5, finding 7: with amounts hidden, every pay date said "paid"
        p = full_payload()
        owed = next(x for x in p["dividends"] if x["status"] != "paid" and x.get("pay_date"))
        r = self.check(f"dividends.html?amounts=hide&m={owed['pay_date'][:7]}",
                       probe=f"[...document.querySelectorAll('#cal .ev.pay')].map(e => e.textContent).filter(t => t.startsWith('{owed['symbol'].replace('/', '.')} '))")
        self.assertClean(r)
        self.assertTrue(r.value)
        self.assertTrue(all(t.endswith("pays") for t in r.value), r.value)

    def test_calendars_open_on_new_yorks_month(self):
        # report 5, finding 14: 10 PM ET on Nov 30 is Dec 1 in UTC, and the calendars opened on December
        for page in ("calendar.html", "dividends.html"):
            r = self.check(f"{page}?now=2026-12-01T03:00:00Z", probe="document.getElementById('m-lab').textContent")
            self.assertClean(r)
            self.assertEqual(r.value, "November 2026", page)

    def test_calendar_chips_without_a_link_can_be_focused(self):
        # report 5, finding 12: "Market closed" and declared ex-dates were dead chips
        r = self.check("calendar.html?m=2026-11", probe="""[...document.querySelectorAll('#cal .ev')].filter(e => !e.hasAttribute('href')).map(e => { e.focus(); return document.activeElement === e; })""")
        self.assertClean(r)
        self.assertTrue(r.value, "no chip without a link in November")
        self.assertTrue(all(r.value), "a chip without a link cannot take focus")

    def test_report_on_a_month_whose_only_point_is_live(self):
        # report 5, finding 3: the first trading day of a month opened the report blank (RangeError)
        p = full_payload()
        for q in p["quotes"]["items"]:
            q["provider_update_at_utc"] = "2027-01-04T15:30:00Z"
        fx = self.browser.fixture("new-month.json", p)
        r = self.check(f"report.html?data={fx}", wait=1.5, probe="[document.querySelector('#rep h1')?.textContent || '', [...document.querySelectorAll('#c-month button')].map(b => b.textContent)]")
        self.assertClean(r)
        self.assertIn("December 2026", r.value[0])
        self.assertNotIn("Jan", r.value[1])


if __name__ == "__main__":
    unittest.main()
