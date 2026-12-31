"""Pages in headless Chromium (tools/page_check.py): what a reader sees when a payload field is missing.

Each test opens a real page, often with a changed copy of the payload, and checks what is on screen:
no "NaN", "undefined" or "Infinity", no section left blank by a script error, and numbers that agree.
The cases come from the local-model UI audit of Dec 10, 2026 (each test names the report and finding).

Needs Chromium or Chrome (CHROME_PATH or the PATH) and the built payloads; skipped without a browser.
"""
import copy
import datetime
import json
import sys
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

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

    def test_new_saved_build_can_correct_a_close_without_a_new_trade(self):
        # The closing auction can change a price without advancing the last trade timestamp.
        probe = """(async () => {
          const { loadPayload, refresh } = await import('./site.js');
          const p = await loadPayload(), q = p.quotes, original = q.items[0].price;
          const snap = { schema: 'portfolio-quotes.v1', collected_at_utc: q.collected_at_utc,
            quotes: structuredClone(q.items), meta: null };
          q.collected_at_utc = new Date(Date.parse(snap.collected_at_utc) - 60000).toISOString();
          q.items[0].price = String(Number(original) + 1);
          const fetchSaved = window.fetch;
          window.fetch = (url, opts) => url === p.live_quotes_url ? Promise.resolve(Response.json(snap)) : fetchSaved(url, opts);
          try {
            const changed = await refresh(p);
            return [changed, p.quotes.items[0].price === original, p.amounts, await refresh(p)];
          } finally { window.fetch = fetchSaved; }
        })()"""
        r = self.check("index.html?amounts=hide", probe=probe)
        self.assertClean(r)
        self.assertEqual(r.value, [True, True, "shown-hidden", False])

    def test_spy_legend_and_hint_follow_the_selected_dates_and_switch(self):
        p = full_payload()
        p["dividends"] = [d for d in p["dividends"] if d["symbol"] != "SPY"]
        probe = """[document.querySelector('#perf-legend').textContent,
                    document.querySelector('#c-bench button').dataset.tip]"""

        def check_label(query, label):
            fx = self.browser.fixture("benchmark-div.json", p)
            r = self.check(f"index.html?data={fx}&{query}", probe=probe)
            self.assertClean(r)
            legend, hint = r.value
            self.assertIn(f"S&P 500 ({label})", legend)
            self.assertIn(f"SPY, {label}", hint)

        check_label("div=1", "price only")
        # A synthetic event early in the series falls outside the last week.
        p["dividends"].append(dict(p["dividends"][0], symbol="SPY", ex_date=p["daily"]["dates"][2]))
        check_label("div=1", "with dividends")
        check_label("div=0", "price only")
        check_label("div=1&range=1w", "price only")

    def test_trade_and_dividend_markers_stay_inside_the_chosen_range(self):
        # Dec 17: with 1W, 1M or 3M chosen, markers for trade days and ex-dates before the range were
        # drawn left of the plot (outside the card, over "Biggest moves"). Only "Since Sept 22" worked.
        probe = """(() => {
          const line = document.querySelector('#perf path.sline.s-club').getBoundingClientRect();
          return [[...document.querySelectorAll('#perf .mk')].map(n => {
            const b = n.getBoundingClientRect(), x = b.left + b.width / 2;
            return [n.getAttribute('class'), Math.round(x - line.left), Math.round(line.right - x)];
          }), document.querySelector('#perf-legend').textContent];
        })()"""
        for size in ((1440, 900), (390, 844)):
            for rng in ("1w", "1m", "3m", "since"):
                with self.subTest(size=size, range=rng):
                    r = self.check(f"index.html?range={rng}&div=1&marks=1", size=size, probe=probe)
                    self.assertClean(r)
                    marks, legend = r.value
                    outside = [m for m in marks if m[1] < -1 or m[2] < -1]
                    self.assertEqual(outside, [], f"markers outside the plot: {outside}")
                    # the legend names a marker only when the chart draws one
                    self.assertEqual("trade day" in legend, any(m[0] == "mk trade" for m in marks), legend)
                    self.assertEqual("ex-dividend" in legend, any(m[0] == "mk div" for m in marks), legend)
                    if rng == "since":
                        self.assertGreater(len(marks), 0, "the full range shows trade and dividend markers")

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
          const since = document.querySelector('#hero .since b').textContent;
          return { sum: foot.at(-1), since };
        })()""")
        self.assertClean(r)
        num = lambda s: float(s.replace("−", "-").replace("+", "").replace("%", ""))  # noqa: E731
        self.assertAlmostEqual(num(r.value["sum"]), num(r.value["since"]), delta=0.06)

    def test_one_row_of_figures_that_repeats_neither_the_day_nor_the_return(self):
        # the value card and the row under it: each figure once, in every data mode
        for q in ("", "?amounts=hide", f"?{PUBLIC_Q}"):
            with self.subTest(query=q):
                r = self.check(f"index.html{q}", probe="""(() => {
                  const strips = [...document.querySelectorAll('main *')].filter(b => [...b.children].filter(c => c.querySelector(':scope > .lab') && c.querySelector(':scope > .v')).length > 2);
                  return { strips: strips.map(s => s.id), pill: document.querySelector('#hero .pill').textContent.trim(), row: document.getElementById('kpis').textContent, chart: document.getElementById('rangesum').textContent, since: document.querySelector('#hero .since').textContent,
                    day: document.querySelector('#hero .daychip a')?.getAttribute('href') || '' }; })()""")
                self.assertClean(r)
                self.assertEqual(r.value["strips"], ["kpis"])
                self.assertNotIn(r.value["pill"].split(" ")[1], r.value["row"], "the day's move is repeated")
                self.assertIn("S&P 500", r.value["since"])
                self.assertNotIn("Since Sept 22:", r.value["chart"], "the return is said twice")
                for kept in ("stock picks", "effective"):
                    self.assertIn(kept, r.value["row"])
        for q in ("range=1m", "div=0"):   # another range, or prices only: other figures than the card's, so the chart says them
            r = self.check(f"index.html?{q}", probe="document.getElementById('rangesum').textContent")
            self.assertRegex(r.value, r"(?s)Since .+: club .+S&P 500", q)

    def test_the_holdings_table_has_eight_columns_and_the_open_row_has_the_rest(self):
        r = self.check("index.html?open=GOOGL", probe="""({ head: [...document.querySelectorAll('#head th')].filter(t => t.offsetWidth).length,
          cells: [...new Set([...document.querySelectorAll('#rows tr.row, #foot tr')].map(t => t.cells.length))],
          open: document.querySelector('#rows tr.lots').innerText, sorts: [...document.querySelectorAll('#hsort option')].map(o => o.textContent) })""")
        self.assertClean(r)
        self.assertEqual(r.value["head"], 8)
        self.assertEqual(r.value["cells"], [8], "a row or the total has another number of cells than the header")
        for word in ("Average cost", "Beta", "Analyst target"):
            self.assertIn(word, r.value["open"])
        for word in ("Avg cost", "Beta", "Analysts"):   # the phone list still sorts by them
            self.assertIn(word, r.value["sorts"])

    def test_an_open_holding_on_a_phone_needs_no_sideways_scrolling(self):
        symbols = [h["symbol"] for h in full_payload()["holdings"]]
        r = self.check(f"index.html?open={','.join(symbols)}", size=(390, 844), probe="""({ page: document.documentElement.scrollWidth,
          rows: [...document.querySelectorAll('#hlist details[open]')].map(x => { const t = x.querySelector('.lots-grid > div'); return [x.dataset.s, t.scrollWidth - t.clientWidth]; }) })""")
        self.assertClean(r)
        self.assertEqual(len(r.value["rows"]), len(symbols))
        self.assertEqual([x for x in r.value["rows"] if x[1] > 0], [], "wider than the phone")
        self.assertLessEqual(r.value["page"], 390)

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


class ProvisionalBars(BrowserCase):
    """Council round 2 on decision D15: a history file whose newest bar is not a finished close (fetched at
    4:05 PM, before the closing auction settled) or a history that lags the daily series by a day must not
    change a figure. Each page is opened three times with test copies of data/history: `settled` (closes up
    to the newest finished day, fetched after it settled), `provisional` (the same, but that day's bar is a
    planted $1 fetched 5 minutes after that day's close: 4:05 PM ET, or 1:05 PM on an early close) and
    `lagging` (that day's bar missing). The real files are untouched."""

    ET = ZoneInfo("America/New_York")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        d = full_payload()["daily"]
        cls.day = d["dates"][len(d["dates"]) - 1 - (1 if d.get("live") else 0)]   # newest finished day

    def tearDown(self):
        self.browser.clear_history_fixtures()

    def at_et(self, ymd, hh, mm):
        t = datetime.datetime.combine(datetime.date.fromisoformat(ymd), datetime.time(hh, mm), self.ET)
        return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def provisional_at(self, ymd):
        """5 minutes after `ymd`'s close in the payload's exchange calendar (council round 3, S4): 4:05 PM ET,
        or 1:05 PM on an early close. A fixed 4:05 PM is long after a 1 PM close settled, so the planted $1
        bar would count as that day's close and the test would fail on the day after Thanksgiving."""
        hhmm = ((full_payload().get("calendar") or {}).get("early_closes") or {}).get(ymd, "16:00")
        close = datetime.datetime.combine(datetime.date.fromisoformat(ymd), datetime.time.fromisoformat(hhmm), self.ET)
        return (close + datetime.timedelta(minutes=5)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def plant(self, symbols, how):
        prev = None
        for s in symbols:
            doc = json.loads((ROOT / "web" / "data" / "history" / f"{s.replace('/', '-')}.json").read_text())
            closes = [c for c in doc["closes"] if c["date"] < self.day]
            prev = closes[-1]["date"]
            if how == "settled":
                closes.append(next((c for c in doc["closes"] if c["date"] == self.day), {"date": self.day, "close": closes[-1]["close"]}))
                fetched = self.at_et(self.day, 18, 0)
            elif how == "provisional":
                closes.append({"date": self.day, "close": 1.0})           # what a pre-auction bar must never become
                fetched = self.provisional_at(self.day)
            else:                                                          # lagging: that day's bar not saved yet
                fetched = self.at_et(prev, 18, 0)
            self.browser.history_fixture(s, {**doc, "closes": closes, "as_of_utc": fetched, "retrieved_at_utc": fetched})
        return prev

    def runs(self, symbols, url, probe, cases=("settled", "provisional", "lagging"), **kw):
        out = {}
        for how in cases:
            self.plant(symbols, how)
            r = self.check(url, probe=probe, **kw)
            self.assertClean(r)
            out[how] = r.value
            self.browser.clear_history_fixtures()
        return out

    RISK = """({ kpis: document.getElementById('kpis').innerText, say: document.querySelector('#dd + .say, #dd ~ .say')?.innerText
      || document.getElementById('dd').parentElement.innerText, series: document.querySelectorAll('#dd .endval').length })"""

    def test_risk_page_s_and_p_figures_ignore_a_provisional_or_lagging_spy_close(self):
        # R3 (Neon, Astra): spyRet read spyMap.get(d) after the settle rule dropped the newest SPY close:
        # "S&P 500 NaN%", no beta or correlation, a false "S&P 500 at a high". The club-period S&P series is
        # daily.spy, so all three runs show the same figures.
        v = self.runs(["SPY"], "risk.html", self.RISK)
        self.assertEqual(v["provisional"], v["settled"])
        self.assertEqual(v["lagging"], v["settled"])
        self.assertRegex(v["settled"]["kpis"], r"correlation -?\d\.\d\d")
        self.assertRegex(v["settled"]["kpis"], r"S&P 500 \d+\.\d%")
        self.assertEqual(v["settled"]["series"], 2, "the drawdown chart lost its S&P 500 line")

    def test_switch_check_ignores_a_provisional_bar(self):
        # R4 (Neon): the switch check read raw closes; a planted 4:05 PM $1 bar ended the charts at Sold -99.9%.
        P = full_payload()
        syms = sorted({l["symbol"] for m in P["moves"] for l in m["legs"]})
        probe = "[...document.querySelectorAll('#sw .endval')].map(t => t.textContent)"
        v = self.runs(syms, "performance.html", probe, cases=("settled", "provisional"), wait=1.5)
        self.assertTrue(v["provisional"], "no switch chart drew")
        self.assertFalse([x for x in v["provisional"] if x.startswith(("−9", "-9")) and len(x) >= 6], v["provisional"])
        # settled ends a day later than provisional (that day's close is in); the provisional run must match a
        # run whose files simply end the day before
        self.plant(syms, "lagging")
        lag = self.check("performance.html", probe=probe, wait=1.5)
        self.assertClean(lag)
        self.assertEqual(v["provisional"], lag.value)

    HOLDING = "[...document.querySelectorAll('#chart .endval')].map(t => t.textContent)"

    def test_holding_charts_ignore_a_provisional_bar(self):
        # R5 (Astra): holding.html's "vs the S&P 500" line and club.js priceChart read raw closes (-99.9%, "$1.00").
        for url in ("holding.html?s=MU", "holding.html?s=MU&vs=1"):
            v = self.runs(["MU", "SPY"], url, self.HOLDING, cases=("provisional", "lagging"))
            self.assertTrue(v["provisional"], url)
            self.assertEqual(v["provisional"], v["lagging"], url)
            self.assertNotIn("$1.00", v["provisional"], url)
            self.assertFalse([x for x in v["provisional"] if x.startswith(("−9", "-9")) and len(x) >= 6], (url, v["provisional"]))

    def test_a_provisional_bar_on_an_early_close_day(self):
        # Council round 3 (S4, Astra): with the newest finished day an early close (Nov 27, 1 PM), a bar fetched
        # at 1:05 PM is provisional; the fixture used 4:05 PM there, and the charts showed -99.9%.
        cal = (full_payload().get("calendar") or {}).get("early_closes") or {}
        days = [d for d in full_payload()["daily"]["dates"] if d in cal]
        if not days:
            self.skipTest("no early close in the daily series")
        self.day = days[-1]
        self.assertEqual(self.provisional_at("2026-11-27"), "2026-11-27T18:05:00Z")     # 1:05 PM ET
        self.assertEqual(self.provisional_at("2026-11-30"), "2026-11-30T21:05:00Z")     # 4:05 PM ET
        v = self.runs(["MU", "SPY"], "holding.html?s=MU&vs=1", self.HOLDING, cases=("provisional", "lagging"))
        self.assertTrue(v["provisional"])
        self.assertEqual(v["provisional"], v["lagging"])
        self.assertNotIn("$1.00", v["provisional"])

    def test_holding_whose_only_bar_is_provisional_says_so(self):
        # Council round 3 (S5, Astra): settle-filtering removed MU's only bar (fetched 4:05 PM) and the chart
        # threw on pc.pts[0]. It says there is no settled close yet instead.
        doc = json.loads((ROOT / "web" / "data" / "history" / "MU.json").read_text())
        self.browser.history_fixture("MU", {**doc, "closes": [{"date": self.day, "close": 1.0}],
                                            "as_of_utc": self.provisional_at(self.day), "retrieved_at_utc": self.provisional_at(self.day)})
        for url in ("holding.html?s=MU", "holding.html?s=MU&range=1y", "holding.html?s=MU&vs=1"):
            r = self.check(url, probe="document.getElementById('chart').innerText")
            self.assertClean(r)
            self.assertIn("No settled close yet", r.value, url)

    def test_volatility_sentence_follows_the_history_switch(self):
        # Council round 3 (S6, Neon): with no S&P 500 figure on the club's history, switching from look-through
        # to the club left the look-through sentence ("... than the S&P 500's ...%") in #vol-say. One SPY close
        # is removed from daily.spy and from SPY's history, so the club history has no S&P 500 return there;
        # look-through still has one (its dates come from the histories).
        P = full_payload()
        d = P["daily"]
        i = len(d["dates"]) - (3 if d.get("live") else 2)               # a recent finished day
        gone = d["dates"][i]
        d["spy"][i] = None
        url = self.browser.fixture("vol-no-spy.json", P)
        doc = json.loads((ROOT / "web" / "data" / "history" / "SPY.json").read_text())
        self.browser.history_fixture("SPY", {**doc, "closes": [c for c in doc["closes"] if c["date"] != gone]})
        say = "document.getElementById('vol-say').innerText"
        look = self.check(f"risk.html?basis=look&data={url}", probe=say)
        self.assertClean(look)
        self.assertIn("S&P 500's", look.value, "look-through should compare with the S&P 500")
        switched = self.check(f"risk.html?basis=look&data={url}", probe=say, settle=1.0,
                              act="document.querySelector('#c-basis button[data-v=\"club\"]').click()")
        fresh = self.check(f"risk.html?basis=club&data={url}", probe=say)
        self.assertClean(switched)
        self.assertNotIn("S&P 500", switched.value)
        self.assertEqual(switched.value, fresh.value)
        self.assertRegex(fresh.value, r"club swung at \d+% a year")

    def test_overview_price_chart_ignores_a_provisional_bar(self):
        # R5: the overview's open holding row draws priceChart too
        probe = """[...document.querySelectorAll('.lots-chart[data-s="MU"] .endval')].map(t => t.textContent)"""
        v = self.runs(["MU"], "index.html?open=MU", probe, cases=("provisional", "lagging"), wait=1.5)
        self.assertTrue(v["provisional"], "the open row drew no chart")
        self.assertEqual(v["provisional"], v["lagging"])
        self.assertNotIn("$1.00", v["provisional"])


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
        # On many days every saved dividend is paid (Dec 23, 2026 was one), so the test makes the newest one owed.
        p = full_payload()
        owed = max((x for x in p["dividends"] if x.get("pay_date")), key=lambda x: x["pay_date"])
        owed["status"] = "owed"
        fx = self.browser.fixture("one-owed-dividend.json", p)
        r = self.check(f"dividends.html?amounts=hide&m={owed['pay_date'][:7]}&data={fx}",
                       probe=f"[...document.querySelectorAll('#cal .ev.pay')].map(e => e.textContent).filter(t => t.startsWith('{owed['symbol'].replace('/', '.')} '))")
        self.assertClean(r)
        self.assertTrue(r.value)
        self.assertTrue(all(t.endswith("pays") for t in r.value), r.value)

    def test_calendar_intro_keeps_the_day_page_in_the_same_data_mode(self):
        fx = self.browser.fixture("calendar.json", full_payload())
        r = self.check(f"calendar.html?m=2026-11&data={fx}&amounts=hide",
                       probe="""(() => { const url = new URL(document.querySelector('.ph a').href);
                           return [url.pathname, url.searchParams.get('data'), url.searchParams.get('amounts')]; })()""")
        self.assertClean(r)
        self.assertEqual(r.value, ["/day.html", fx, "hide"])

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

    def test_calendar_day_figures_name_their_date_and_leave_out_the_live_day(self):
        # PR #134 council (Astra, Kimi): today's unfinished move is not a day's return, and a screen reader
        # hears which day each figure is. The live point exists only in the page (analytics.js), so make one.
        from datetime import date, datetime, timedelta
        p = full_payload()
        last = datetime.fromisoformat(p["daily"]["ts"][-1].replace("Z", "+00:00"))
        closed = set((p.get("calendar") or {}).get("weekday_holidays") or [])
        t = last + timedelta(days=1, hours=-3)   # 1 PM ET the next trading day
        while t.weekday() > 4 or t.strftime("%Y-%m-%d") in closed:
            t += timedelta(days=1)
        for q in p["quotes"]["items"]:   # the next day's quotes: the saved close, then 3% up
            q["provider_update_at_utc"] = t.strftime("%Y-%m-%dT%H:%M:%SZ")
            # SPY's previous close must be the saved one (analytics.js liveDayOk); an intraday quote can differ
            prev = p["daily"]["spy"][-1] if q["symbol"] == "SPY" else q["price"]
            q["previous_close"], q["price"] = str(prev), str(round(float(prev) * 1.03, 2))
        p["live_quotes_url"] = None   # else the page swaps in the saved quotes (live_feed above)
        fx = self.browser.fixture("calendar-live.json", p)
        fx += f"&now={(t + timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ')}"   # the clock just after the quotes
        # Days shows the live day as live: the fixture made one, and it says which date it is
        r = self.check(f"day.html?data={fx}", wait=1.5, probe="document.querySelector('.mg a.c.live')?.dataset.ymd || ''")
        self.assertClean(r)
        live, done = r.value, p["daily"]["dates"][-1]   # done: the newest saved close (maybe the month before)
        self.assertTrue(live, "the fixture made no live day on day.html")
        figs = "[...document.querySelectorAll('#cal .dret')].map(a => [new URL(a.href).searchParams.get('d'), a.getAttribute('aria-label')])"
        r = self.check(f"calendar.html?m={live[:7]}&data={fx}", wait=1.5, probe=figs)
        self.assertClean(r)
        self.assertNotIn(live, [d for d, _ in r.value], "the Calendar prints today's unfinished move as a day's return")
        if done[:7] != live[:7]:
            r = self.check(f"calendar.html?m={done[:7]}&data={fx}", wait=1.5, probe=figs)
            self.assertClean(r)
        self.assertIn(done, [d for d, _ in r.value], "the newest finished day has no figure on the Calendar")
        for d, label in r.value:
            when = date.fromisoformat(d)
            self.assertTrue(label.startswith(f"{when:%a}, {when:%b} {when.day}: the club "), label)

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


def live_feed(p: dict) -> dict:
    """The payload as a screen fed by the Worker sees it: quotes with a feed's delay notice."""
    p["quotes"]["meta"] = {"delay_minutes": 15, "market_scope": "partial", "attribution": "Data provided by Twelve Data"}
    # The page polls live_quotes_url (web/api/quotes: saved prices, no feed meta). During market hours that
    # file is newer than these quotes, replaced them and dropped the notice, so the test failed by the clock.
    # A feed-fed screen polls the feed itself: with no URL the page polls this fixture again.
    p["live_quotes_url"] = None
    return p


def mixed_day(p: dict) -> dict:
    """The newest trade day with its first buy leg turned into a buy and a sale of the same symbol."""
    leg = p["moves"][0]["legs"][0]
    buy = leg["trades"][0]
    leg["kind"] = "mixed"
    leg["trades"].append({**buy, "id": buy["id"] + "-sell", "type": "sell"})
    return p


class Tv(BrowserCase):
    """tv.html and moves.html (report 4)."""

    STAGE_RIGHT = 1920 - 72

    def test_delay_notice_and_clock_stay_on_screen_with_a_live_feed(self):
        # report 4, finding 1 (README "Display rules", D7): a long title pushed the notice and clock off
        fx = self.browser.fixture("live-feed.json", live_feed(full_payload()))
        probe = """(() => { const r = id => document.getElementById(id).getBoundingClientRect(), n = document.getElementById('notice'),
            t = document.getElementById('title'), hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
          return { notice: Math.round(r('notice').right), clock: Math.round(r('clock').right), fine: Math.round(r('fine-r').right),
                   cut: n.scrollWidth > n.clientWidth + 1, text: n.textContent,
                   title: t.textContent, titleCut: t.scrollWidth > t.clientWidth + 1,
                   titleHits: ['notice', 'clock', 'pricenote', 'mkt'].filter(id => hit(r('title'), r(id))) }; })()"""
        for panel in ("overview", "trades", "chart", "moves"):
            r = self.check(f"tv.html?panel={panel}&data={fx}", size=(1920, 1080), probe=probe)
            self.assertClean(r)
            v = r.value
            self.assertTrue(v["text"].startswith("Prices delayed 15 minutes"), v)
            self.assertLessEqual(v["notice"], self.STAGE_RIGHT, f"{panel}: notice past the edge {v}")
            self.assertLessEqual(v["clock"], self.STAGE_RIGHT, f"{panel}: clock past the edge {v}")
            self.assertLessEqual(v["fine"], self.STAGE_RIGHT, f"{panel}: quotes' age past the edge {v}")
            self.assertFalse(v["cut"], f"{panel}: notice text cut")
            # issue #88: the notice has its own row, so the slide title keeps its full width
            self.assertFalse(v["titleCut"], f"{panel}: title cut beside a long feed notice {v}")
            self.assertEqual(v["titleHits"], [], f"{panel}: title overlaps {v}")

    def test_a_bought_and_sold_leg_shows_on_the_tv_and_in_the_headline(self):
        # report 4, finding 2: kind "mixed" was in neither column; the headline could say "no trades"
        p = mixed_day(full_payload())
        sym = p["moves"][0]["legs"][0]["symbol"].replace("/", ".")
        fx = self.browser.fixture("mixed.json", p)
        r = self.check(f"tv.html?panel=moves&data={fx}", size=(1920, 1080),
                       probe=f"[[...document.querySelectorAll('#s-moves .mv-card .who b')].map(b => b.textContent), document.querySelector('#s-moves .mv-head').textContent]")
        self.assertClean(r)
        self.assertIn(sym, r.value[0])
        self.assertIn("bought and sold", r.value[1])
        r2 = self.check(f"moves.html?data={fx}", probe=f"document.querySelectorAll('.legs .leg').length")
        self.assertClean(r2)
        self.assertEqual(r2.value, len(p["moves"][0]["legs"]), "the memo shows every leg once")

    def test_a_sale_without_a_result_does_not_say_plus_zero(self):
        # report 4, finding 3: realized_pct null printed "Result +0% on cost"
        p = full_payload()
        sale = next(l for l in p["moves"][0]["legs"] if l["kind"] in ("exit", "trim"))
        sale["realized_pct"] = None
        fx = self.browser.fixture("no-result.json", p)
        r = self.check(f"tv.html?panel=moves&amounts=hide&data={fx}", size=(1920, 1080),
                       probe=f"[...document.querySelectorAll('#s-moves .mv-card')].find(c => c.querySelector('.who b')?.textContent === '{sale['symbol']}').innerText")
        self.assertClean(r)
        self.assertNotIn("+0%", r.value)

    def test_a_mistyped_rotate_does_not_strobe(self):
        # report 4, finding 6: ?rotate=40s made the timer NaN, so every slide flashed by
        act = "(async () => { window.__a = document.querySelector('.slide.on')?.id; await new Promise(r => setTimeout(r, 600)); window.__b = document.querySelector('.slide.on')?.id; })()"
        r = self.check("tv.html?rotate=40s", size=(1920, 1080), act=act, probe="[window.__a, window.__b, document.querySelector('#progress i.on')?.getAttribute('style')]")
        self.assertClean(r)
        self.assertEqual(r.value[0], r.value[1], "the slide changed within 0.6 s")
        self.assertNotIn("NaN", r.value[2] or "")

    # The "Market news" slide (issue #55): a test headline file and a fixed time, so the real feeds never decide the result.
    NEWS_NOW = "2030-01-15T15:00:00Z"

    def news_fixture(self, name, fed=True):
        item = lambda title, link, h, source, topic="fed", label="Fed & rates": {
            "topic": topic, "label": label, "title": title, "link": f"https://example.test/{link}",
            "published_utc": f"2030-01-15T{14 - h:02d}:00:00Z", "source": source}
        items = [item("Treasury yields slip before the jobs report", "y1", 1, "Yahoo Finance", "yields", "Treasury yields"),
                 item("Oil steadies as supply worries ease", "y2", 2, "Yahoo Finance", "energy", "Oil & energy")]
        if fed:
            items += [item("Federal Reserve issues FOMC statement", "f1", 3, "Federal Reserve")]
        return self.browser.fixture(name, {"schema": "market-news.v1", "checked_at_utc": "2030-01-15T14:30:00Z", "items": items})

    NEWS_PROBE = """(() => { const s = document.getElementById('s-news');
      return { skip: s.dataset.skip || '', on: s.classList.contains('on'), slides: document.querySelectorAll('#progress i').length,
               titles: [...s.querySelectorAll('.nw-item .t')].map(t => t.textContent), credit: s.querySelector('.nw-credit')?.textContent || '',
               marks: [...s.querySelectorAll('.nw-item .m small')].map(t => t.textContent),
               ages: [...s.querySelectorAll('.nw-item .m')].map(m => m.lastChild.textContent),
               text: s.innerText, tape: document.getElementById('tape').textContent }; })()"""

    def test_news_slide_shows_fed_items_only_by_default(self):
        fx = self.news_fixture("news-mixed.json")
        r = self.check(f"tv.html?panel=news&marketnews={fx}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        self.assertClean(r)
        v = r.value
        self.assertTrue(v["on"], v)
        self.assertEqual(v["titles"], ["Federal Reserve issues FOMC statement"])
        self.assertEqual(v["credit"], "Headlines, not advice · via Federal Reserve")
        self.assertEqual(v["marks"], [], "one source: named in the credit only")
        self.assertEqual(v["ages"], ["4h"])   # published 11:00, now 15:00
        self.assertNotIn("Headlines", v["tape"], "the price tape stays prices only")
        r2 = self.check(f"tv.html?panel=news&news=all&marketnews={fx}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        self.assertClean(r2)
        self.assertEqual(len(r2.value["titles"]), 3, r2.value)
        self.assertIn("Yahoo Finance", r2.value["credit"])
        # Mixed sources: every row names its own.
        self.assertEqual(r2.value["marks"], ["Yahoo Finance", "Yahoo Finance", "Federal Reserve"])

    def test_stale_prices_turn_the_header_note_red_and_cover_no_slide(self):
        # Kevin, Dec 17: no red band over the slides. It hid the top of the heat map and the news slide, and the
        # "Saved prices" pill, the header note and the footer's quote times already say how old the prices are.
        # At NEWS_NOW (a 2030 market morning) the prices are stale, so the notice is in its alarm state.
        fx = self.news_fixture("news-stale.json")
        probe = """(() => { const r = id => document.getElementById(id).getBoundingClientRect(), p = document.getElementById('pricenote'),
            t = document.getElementById('title'), hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
          return { band: !!document.getElementById('alarm'), cls: p.className, text: p.textContent, right: Math.round(r('pricenote').right),
                   cut: p.scrollWidth > p.clientWidth + 1, titleCut: t.scrollWidth > t.clientWidth + 1,
                   hits: ['title', 'clock'].filter(id => hit(r('pricenote'), r(id))) }; })()"""
        for panel in ("overview", "trades", "chart", "moves", "news"):
            r = self.check(f"tv.html?panel={panel}&news=all&marketnews={fx}&now={self.NEWS_NOW}", size=(1920, 1080), probe=probe)
            self.assertClean(r)
            v = r.value
            self.assertFalse(v["band"], f"{panel}: no banner over the slides {v}")
            self.assertIn("alarm", v["cls"].split(), f"{panel}: the header note shows the alarm {v}")
            self.assertEqual(v["text"], "Prices are not updating", v)
            self.assertLessEqual(v["right"], self.STAGE_RIGHT, f"{panel}: note past the edge {v}")
            self.assertFalse(v["cut"], f"{panel}: note text cut {v}")
            self.assertFalse(v["titleCut"], f"{panel}: title cut {v}")
            self.assertEqual(v["hits"], [], f"{panel}: note overlaps {v}")

    def test_news_slide_leaves_the_rotation_when_there_is_nothing_fresh(self):
        with_fed, no_fed = self.news_fixture("news-fed.json"), self.news_fixture("news-nofed.json", fed=False)
        shown = self.check(f"tv.html?marketnews={with_fed}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        skipped = self.check(f"tv.html?marketnews={no_fed}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        off = self.check(f"tv.html?news=off&marketnews={with_fed}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        for r in (shown, skipped, off):
            self.assertClean(r)
        self.assertEqual(shown.value["skip"], "")
        self.assertEqual(skipped.value["skip"], "1")
        self.assertEqual(off.value["skip"], "1")
        self.assertEqual(skipped.value["slides"], shown.value["slides"] - 1, "one slide fewer in the progress bar")
        # Pinned with nothing fresh, it says why instead of showing an empty slide.
        pinned = self.check(f"tv.html?panel=news&marketnews={no_fed}&now={self.NEWS_NOW}", size=(1920, 1080), probe=self.NEWS_PROBE)
        self.assertClean(pinned)
        self.assertIn("No fresh market news", pinned.value["text"])

    def test_outlook_slide_draws_without_betas(self):
        # report 4, finding 9: port.beta.value.toFixed threw; the slide stayed blank in the rotation
        p = full_payload()
        for h in p["projections"][-1]["holdings"]:
            h["beta"] = None
        fx = self.browser.fixture("tv-no-betas.json", p)
        r = self.check(f"tv.html?panel=outlook&data={fx}", size=(1920, 1080), probe="document.getElementById('s-outlook').innerText.length")
        self.assertClean(r)
        self.assertGreater(r.value, 200)

    def test_overview_spy_line_ends_where_the_spy_figure_says(self):
        # report 4, finding 10: the stat added SPY's dividends, the chart and the "$100" verdict did not
        p = full_payload()
        last = p["history"][-1]["as_of_utc"]
        for q in p["quotes"]["items"]:
            q["provider_update_at_utc"] = last          # no live point: the lines end at the last saved point
        p["dividends"].append({"symbol": "SPY", "ex_date": "2026-10-01", "pay_date": "2026-10-31", "per_share": "20.00",
                               "status": "paid", "status_text": "test", "shares": "1", "amount": "20.00"})
        fx = self.browser.fixture("spy-div.json", p)
        r = self.check(f"tv.html?panel=overview&data={fx}", size=(1920, 1080), probe="""(() => {
          const stat = [...document.querySelectorAll('#s-overview .stat')].find(s => /Since Sept 22/.test(s.textContent)).querySelector('.s b').textContent;
          const lab = [...document.querySelectorAll('#ov-chart .endvalue.spy')].map(t => t.textContent)[0];
          return { stat, lab }; })()""")
        self.assertClean(r)
        spy = float(r.value["stat"].replace("−", "-").replace("+", "").replace("%", "")) / 100
        lab = float(r.value["lab"].replace("$", ""))
        self.assertAlmostEqual(lab, 100 * (1 + spy), delta=0.15)

    def test_memo_distinguishes_trims_from_exits_without_average_costs(self):
        public = json.loads((ROOT / "web/data/portfolio.public.json").read_text(encoding="utf-8"))
        day = next(m["date"] for m in public["moves"] if any(l["kind"] == "trim" for l in m["legs"]))
        for query in ("", PUBLIC_Q):
            r = self.check(f"moves.html?d={day}&{query}", probe="""(() => {
                const leg = document.querySelector('.leg .trim').closest('article');
                return [leg.querySelector('.ba').innerText, leg.querySelector('.since')?.innerText];
            })()""")
            self.assertClean(r)
            positions, change = r.value
            self.assertNotIn("not held", positions)
            self.assertNotIn("sold out", positions)
            self.assertNotIn("no longer hold", change or "")
            if query:
                self.assertEqual(positions.count("held"), 2)
                self.assertNotIn("avg cost", positions)

    def test_memo_on_the_percent_only_payload(self):
        # report 4, finding 4: a lot caption over an empty table; finding 13: "A price is missing"
        r = self.check(f"moves.html?{PUBLIC_Q}", probe="document.getElementById('memo').innerText")
        self.assertClean(r)
        self.assertIn("Not in this data", r.value)
        self.assertNotIn("A price is missing", r.value)
class WebNewsBar(BrowserCase):
    """The headline bar under the notice line on the web pages (site.js newsBar, issue #55)."""

    NOW = "2030-01-15T15:00:00Z"
    PROBE = """(() => { const b = document.getElementById('newsbar'); if (!b) return null;
      const live = [...b.querySelectorAll('.nb-list:not([aria-hidden]) a')], copy = [...b.querySelectorAll('.nb-list[aria-hidden="true"] a')];
      return { label: b.querySelector('.nb-lbl').textContent, links: live.map(a => [a.textContent, a.getAttribute('href'), a.target]),
               srcs: [...b.querySelectorAll('.nb-list:not([aria-hidden]) .nb-src')].map(s => s.textContent),
               copyTab: copy.map(a => a.tabIndex), anim: getComputedStyle(b.querySelector('.nb-track')).animationName,
               btn: getComputedStyle(b.querySelector('.nb-btn')).display, pageW: document.documentElement.scrollWidth, vw: innerWidth,
               afterNotice: document.getElementById('notice-line')?.nextElementSibling === b }; })()"""

    def fixture(self, name):
        item = lambda title, link, h, source: {"topic": "fed", "label": "Fed & rates", "title": title, "link": f"https://example.test/{link}",
                                              "published_utc": f"2030-01-15T{14 - h:02d}:00:00Z", "source": source}
        return self.browser.fixture(name, {"schema": "market-news.v1", "checked_at_utc": "2030-01-15T14:30:00Z", "items": [
            item("Treasury yields slip before the jobs report", "y1", 1, "Yahoo Finance"),
            item("5 Stocks to Buy Before the Fed Meets", "tip", 1, "Yahoo Finance"),
            item("Federal Reserve issues FOMC statement", "f1", 3, "Federal Reserve")]})

    def test_wide_screen_scrolls_with_linked_credited_headlines_and_no_tips(self):
        fx = self.fixture("bar.json")
        r = self.check(f"risk.html?marketnews={fx}&now={self.NOW}", size=(1440, 900), probe=self.PROBE)
        self.assertClean(r)
        v = r.value
        self.assertIsNotNone(v, "no headline bar")
        self.assertEqual(v["label"], "Headlines, not advice")
        self.assertEqual(v["links"], [["Treasury yields slip before the jobs report", "https://example.test/y1", "_blank"],
                                      ["Federal Reserve issues FOMC statement", "https://example.test/f1", "_blank"]])
        self.assertEqual(v["srcs"], ["Yahoo Finance · 2h", "Federal Reserve · 4h"])   # published 13:00 and 11:00, now 15:00
        self.assertEqual(v["copyTab"], [-1, -1], "the loop's copy is out of the tab order")
        self.assertEqual(v["anim"], "nb-scroll")
        self.assertTrue(v["afterNotice"])
        self.assertLessEqual(v["pageW"], v["vw"], "the bar must not make the page scroll sideways")

    def test_keyboard_focus_stops_it(self):
        fx = self.fixture("bar-key.json")
        act = "(async () => { document.querySelector('#newsbar a').focus(); await new Promise(r => setTimeout(r, 100)); })()"
        r = self.check(f"risk.html?marketnews={fx}&now={self.NOW}", size=(1440, 900), act=act,
                       probe="[document.activeElement.closest('#newsbar') !== null, getComputedStyle(document.querySelector('#newsbar .nb-track')).animationPlayState, getComputedStyle(document.querySelector('#newsbar .nb-track')).animationName]")
        self.assertClean(r)
        self.assertTrue(r.value[0])
        self.assertTrue(r.value[1] == "paused" or r.value[2] == "none", r.value)

    def test_phone_stands_still_and_fits(self):
        fx = self.fixture("bar-phone.json")
        r = self.check(f"risk.html?marketnews={fx}&now={self.NOW}", size=(390, 844), probe=self.PROBE)
        self.assertClean(r)
        v = r.value
        self.assertEqual(v["anim"], "none")
        self.assertEqual(v["btn"], "none")
        self.assertLessEqual(v["pageW"], v["vw"])

    def test_other_pages_share_it_and_a_missing_file_hides_it(self):
        fx = self.fixture("bar-trades.json")
        r = self.check(f"trades.html?marketnews={fx}&now={self.NOW}", size=(1440, 900), probe=self.PROBE)
        self.assertClean(r)
        self.assertEqual(len(r.value["links"]), 2)
        gone = self.check(f"trades.html?marketnews=__fixtures/none.json&now={self.NOW}", size=(1440, 900), probe="document.getElementById('newsbar')")
        self.assertIsNone(gone.value)

    def test_the_overview_opens_with_the_value_and_lists_headlines_below(self):
        # value, the day's move and the S&P 500 come before any headline, and no topic label runs into its headline
        for size in ((1440, 900), (390, 844)):
            with self.subTest(size=size):
                r = self.check("index.html", size=size, probe="""(() => {
                  const y = n => n.getBoundingClientRect(), hero = document.querySelector('#hero .daychip');
                  const links = [...document.querySelectorAll('main a[target="_blank"]')].filter(a => a.offsetHeight);
                  return { bar: !!document.getElementById('newsbar'), day: hero.textContent, dayBottom: y(hero).bottom,
                    first: links.length ? Math.min(...links.map(a => y(a).top)) : null,
                    over: [...document.querySelectorAll('.newsgrid .sym')].filter(n => n.scrollWidth > n.clientWidth + 1 && n.offsetHeight).map(n => n.textContent) }; })()""")
                self.assertClean(r)
                self.assertFalse(r.value["bar"], "the headline bar stands before the value")
                self.assertIn("S&P 500", r.value["day"])
                if r.value["first"] is not None:   # saved headlines older than a few days are not shown
                    self.assertLess(r.value["dayBottom"], r.value["first"])
                self.assertEqual(r.value["over"], [], "a label is wider than its column")


def center(sel: str, fx: float = 0.5, fy: float = 0.5) -> str:
    """JS: scroll the element into view and give the window point at (fx, fy) of its box."""
    return (f"(() => {{ const n = document.querySelector('{sel}'); n.scrollIntoView({{ block: 'center' }});"
            f" const b = n.getBoundingClientRect(); return [b.left + b.width * {fx}, b.top + b.height * {fy}]; }})()")


def shown(sel: str) -> str:
    return f"(() => {{ const t = document.querySelector('{sel}'); return !!t && !t.hidden && t.textContent.length > 0; }})()"



def _num(text):
    """'−3.1 pts' -> -3.1; '$2,811.30' -> 2811.3; '—' or '' -> None."""
    t = text.replace("−", "-").replace("+", "").replace("$", "").replace(",", "").replace("%", "").replace("pts", "").replace("▲", "").replace("▼", "").strip()
    try:
        return float(t.split()[0])
    except (ValueError, IndexError):
        return None


class Tables(BrowserCase):
    """Issue #94: the remaining long tables sort, headers stick, the phone list sorts, the toolbar says what it does."""

    COLUMN = """(([sel, i]) => ({ sorted: [...document.querySelectorAll(sel + ' thead th[aria-sort]')].map(th => th.innerText.trim() + '|' + th.getAttribute('aria-sort')),
      cells: [...document.querySelectorAll(sel + ' tbody tr')].map(r => r.cells[i]?.innerText.trim() ?? '') }))"""

    def column(self, url, sel, i, size=(1440, 900)):
        r = self.check(url, size=size, probe=f"{self.COLUMN}(['{sel}', {i}])")
        self.assertClean(r)
        return r.value

    def assertOrdered(self, values, ascending, what):
        nums = [_num(v) for v in values]
        filled = [n for n in nums if n is not None]
        self.assertTrue(filled, f"{what}: no numbers in {values}")
        self.assertEqual(filled, sorted(filled, reverse=not ascending), f"{what}: {values}")
        # blanks sort last, whichever way
        first_blank = next((k for k, n in enumerate(nums) if n is None), len(nums))
        self.assertTrue(all(n is None for n in nums[first_blank:]), f"{what}: a blank sits between numbers {values}")

    def test_each_long_table_sorts_from_the_address(self):
        cases = [
            ("allocation.html?csort=gap&cdir=1", "#cov", 6, True),
            ("allocation.html?csort=dir2", "#cov", 3, False),
            ("allocation.html?lsort=v&ldir=1", "#lt", 2, True),
            ("trades.html?ssort=since", "#since", 4, False),
            ("performance.html?bsort=since&bdir=1", "#rt", 4, True),
            ("holding.html?s=GOOGL&lotsort=price&lotdir=1", "#lots", 2, True),
        ]
        for url, sel, i, asc in cases:
            with self.subTest(url=url):
                v = self.column(url, sel, i)
                self.assertEqual(len(v["sorted"]), 1, f"one column says it is sorted: {v['sorted']}")
                self.assertTrue(v["sorted"][0].endswith("ascending" if asc else "descending"), v["sorted"])
                self.assertOrdered(v["cells"], asc, url)

    def test_text_columns_sort_a_to_z_on_the_first_click_and_the_address_keeps_it(self):
        act = "document.querySelector('#lt thead button[data-k=\"s\"]').click()"
        r = self.check("allocation.html", act=act, probe="""({ q: location.search,
          names: [...document.querySelectorAll('#lt tbody tr')].map(r => r.cells[0].innerText.split(' ')[0].trim()) })""")
        self.assertClean(r)
        self.assertIn("lsort=s", r.value["q"])
        self.assertIn("ldir=1", r.value["q"])
        self.assertEqual(r.value["names"], sorted(r.value["names"]))

    def test_headers_stick_under_the_top_bar(self):
        act = """(async () => { const t = document.querySelector('#cov'); scrollTo(0, t.getBoundingClientRect().top + scrollY + 250);
          await new Promise(r => setTimeout(r, 250)); })()"""
        r = self.check("allocation.html", act=act, probe="""({ th: Math.round(document.querySelector('#cov thead th').getBoundingClientRect().top),
          bar: Math.round(document.querySelector('.topbar').getBoundingClientRect().bottom), fits: document.querySelector('#cov').parentElement.classList.contains('fits') })""")
        self.assertClean(r)
        self.assertTrue(r.value["fits"], r.value)
        self.assertLessEqual(abs(r.value["th"] - r.value["bar"]), 2, f"header stays at the top bar's foot {r.value}")

    def test_phone_holdings_list_sorts_from_a_menu(self):
        act = """(async () => { const s = document.querySelector('#hsort select'); s.value = 'symbol'; s.dispatchEvent(new Event('change'));
          await new Promise(r => setTimeout(r, 150)); })()"""
        r = self.check("index.html", size=(390, 844), act=act, probe="""({ q: location.search, shown: getComputedStyle(document.getElementById('hsort')).display,
          syms: [...document.querySelectorAll('#hlist .hitem')].map(x => x.dataset.s), order: document.querySelector('#hsort .sortdir').innerText })""")
        self.assertClean(r)
        self.assertNotEqual(r.value["shown"], "none")
        self.assertIn("sort=symbol", r.value["q"])
        self.assertEqual(r.value["syms"], sorted(r.value["syms"]))
        self.assertIn("A to Z", r.value["order"])

    def test_toolbar_buttons_say_what_they_do_without_a_title(self):
        probe = """[...document.querySelectorAll('.tools button, .menu-tools button')].map(b => ({ id: b.id, title: b.getAttribute('title'),
          label: b.getAttribute('aria-label') || b.innerText.trim(), shown: getComputedStyle(b).display !== 'none' }))"""
        for size in ((1440, 900), (390, 844)):
            with self.subTest(size=size):
                r = self.check("index.html", size=size, act="document.getElementById('menu-btn').click()", probe=probe)
                self.assertClean(r)
                for b in r.value:
                    self.assertIsNone(b["title"], f"{b['id']}: phones never show a title")
                    self.assertTrue(b["label"], f"{b['id']}: no words")
                shown = {b["id"] for b in r.value if b["shown"]}
                if size[0] < 640:
                    self.assertTrue({"learn-btn-m", "theme-btn-m"} <= shown, shown)
                else:
                    self.assertTrue({"learn-btn", "theme-btn"} <= shown, shown)

class LeadSentences(BrowserCase):
    """Issue #93: cards lead with one sentence built from their figures; the sector legend shows only with sectors (#92)."""

    SAYS = "[...document.querySelectorAll('.say')].filter(p => !p.hidden && p.offsetHeight > 0).map(p => p.textContent.trim())"

    def test_cards_lead_with_a_sentence(self):
        for page, n in (("performance.html", 4), ("allocation.html", 3), ("risk.html", 4), ("outlook.html", 2), ("dividends.html", 3), ("calendar.html", 2)):
            with self.subTest(page=page):
                r = self.check(page, probe=self.SAYS)
                self.assertClean(r)
                self.assertGreaterEqual(len(r.value), n, r.value)
                for t in r.value:
                    self.assertGreater(len(t), 20, t)

    def test_the_sector_legend_shows_only_when_grouped_by_sector(self):
        probe = "getComputedStyle(document.getElementById('bars-legend')).display"
        r = self.check("performance.html", probe=probe)
        self.assertClean(r)
        self.assertEqual(r.value, "none")
        r = self.check("performance.html?group=sector", probe=probe)
        self.assertNotEqual(r.value, "none")


class Touch(BrowserCase):
    """A phone tap shows a chart's card and keeps it (report 1, finding 2; tools/ui_audit.py no-tap-tooltip)."""

    PHONE = (390, 844)

    def test_tap_on_a_line_chart_keeps_the_card_until_a_tap_elsewhere(self):
        r = self.check("index.html", size=self.PHONE, settle=0.5,
                       taps=[center("#perf svg", 0.5, 0.5), center("#perf svg", 0.3, 0.5), center("#kpis", 0.5, 0.5)],
                       tap_probe=shown("#perf .ctip"))
        self.assertClean(r)
        self.assertEqual(r.tap_values, [True, True, False])

    def test_tap_on_a_bar_keeps_its_card_and_escape_hides_it(self):
        r = self.check("performance.html", size=self.PHONE, settle=0.5,
                       taps=[center("#bars .barrow rect.hit", 0.5, 0.5)], tap_probe=shown("#bars .ctip"),
                       probe="(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); return document.querySelector('#bars .ctip').hidden; })()")
        self.assertClean(r)
        self.assertEqual(r.tap_values, [True])
        self.assertTrue(r.value, "Escape did not hide the card")

    def test_mouse_still_hides_the_card_when_it_leaves(self):
        act = """(() => { const svg = document.querySelector('#perf svg'), b = svg.getBoundingClientRect();
          svg.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse', clientX: b.left + b.width / 2, clientY: b.top + b.height / 2 }));
          window.__on = !document.querySelector('#perf .ctip').hidden;
          svg.dispatchEvent(new PointerEvent('pointerleave', { pointerType: 'mouse' })); })()"""
        r = self.check("index.html", act=act, probe="[window.__on, document.querySelector('#perf .ctip').hidden]")
        self.assertClean(r)
        self.assertEqual(r.value, [True, True])


if __name__ == "__main__":
    unittest.main()
