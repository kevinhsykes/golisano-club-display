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


if __name__ == "__main__":
    unittest.main()
