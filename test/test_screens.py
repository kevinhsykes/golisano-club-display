"""tools/screens.py: the TV panel list and the screenshot list it builds (no browser needed)."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import screens  # noqa: E402

TV = """
<div class="panel" id="p-new" data-title="New"></div>
<div id="holding-pages"></div>
<section class="slide" id='s-story'></section>
<div id="panel-title"></div>  <!-- not a panel: "panel-", not "p-" -->
<div class="panel" id="p-chart"></div>
<script>// ?panel=months pins the chart with bars; ?panel=chart is the line
const ids = pages.map((_, i) => `p-h${i + 1}`);</script>
"""
PAGE_WITH_AMOUNTS = "<script>const hide = params.get('amounts') === 'hide';</script>"


class TvPanels(unittest.TestCase):
    def test_reads_p_and_s_ids_and_documented_panels(self):
        self.assertEqual(screens.tv_panels(TV), ["new", "story", "chart", "months"])

    def test_panels_the_page_builds_come_in_page_order(self):
        dom = ["p-new", "p-h1", "p-h2", "s-story", "p-chart", "panel-title", "holding-pages"]
        self.assertEqual(screens.tv_panels(TV, dom), ["new", "h1", "h2", "story", "chart", "months"])

    def test_real_tv_page(self):
        names = screens.tv_panels((ROOT / "web" / "tv.html").read_text(encoding="utf-8"))
        # movers and hundred are aliases of heat and overview (tv.html ALIAS; test_links checks them),
        # so their slides are photographed once, under the slide's own name.
        for name in ("overview", "moves", "new", "trades", "heat", "chart", "months"):
            self.assertIn(name, names)
        self.assertNotIn("title", names)


class Plan(unittest.TestCase):
    PAGES = {"tv.html": TV + PAGE_WITH_AMOUNTS, "board.html": "<p>board</p>",
             "index.html": PAGE_WITH_AMOUNTS, "screens.html": "<a>tv.html?amounts=hide</a>"}

    def shots(self, **kw):
        return screens.plan(self.PAGES, ["new", "h1", "months"], **kw)

    def test_tv_pages_only_at_1920x1080(self):
        tv = [s for s in self.shots() if s.page in ("tv.html", "board.html")]
        self.assertEqual({(s.width, s.height, s.full_page) for s in tv}, {(1920, 1080, False)})
        self.assertEqual([s.url_path for s in tv], [
            "tv.html?panel=new", "tv.html?panel=h1", "tv.html?panel=months",
            "tv.html?panel=new&amounts=hide", "tv.html?panel=h1&amounts=hide", "tv.html?panel=months&amounts=hide",
            "board.html"])
        self.assertEqual(tv[0].file, "tv-new.png")
        self.assertEqual(tv[3].file, "tv-new-amounts-hidden.png")

    def test_web_pages_at_two_sizes_light_and_dark(self):
        index = [s for s in self.shots() if s.page == "index.html"]
        self.assertEqual(len(index), 8)  # 2 sizes x 2 themes x 2 data modes
        self.assertEqual({(s.width, s.height) for s in index}, {(1440, 900), (390, 844)})
        self.assertEqual({s.theme for s in index}, {"light", "dark"})
        self.assertTrue(all(s.full_page for s in index))
        self.assertIn("index-390x844-dark-amounts-hidden.png", {s.file for s in index})

    def test_amounts_hidden_only_where_the_page_reads_it(self):
        self.assertEqual({s.query for s in self.shots(page="screens")}, {""})
        self.assertEqual({s.query for s in self.shots(page="board.html")}, {""})

    def test_only_and_page(self):
        self.assertEqual({s.page for s in self.shots(only="tv")}, {"tv.html", "board.html"})
        self.assertEqual({s.page for s in self.shots(only="web")}, {"index.html", "screens.html"})
        self.assertEqual({s.page for s in self.shots(page="index")}, {"index.html"})

    def test_file_names_are_unique(self):
        files = [s.file for s in self.shots()]
        self.assertEqual(len(files), len(set(files)))


class ConsoleErrors(unittest.TestCase):
    def test_kinds(self):
        err = {"method": "Runtime.consoleAPICalled", "params": {"type": "error", "args": [{"type": "string", "value": "boom"}]}}
        log = {"method": "Runtime.consoleAPICalled", "params": {"type": "log", "args": [{"value": "fine"}]}}
        exc = {"method": "Runtime.exceptionThrown", "params": {"exceptionDetails": {
            "exception": {"description": "ReferenceError: x is not defined\n    at y"}, "url": "http://127.0.0.1:1/tv.html"}}}
        net = {"method": "Log.entryAdded", "params": {"entry": {"level": "error", "source": "network",
               "text": "Failed to load resource", "url": "https://s3.tradingview.com/x.js"}}}
        self.assertEqual(screens._console_text(err)[0], "console.error: boom")
        self.assertEqual(screens._console_text(log), ("", ""))
        self.assertEqual(screens._console_text(exc), ("uncaught: ReferenceError: x is not defined", "http://127.0.0.1:1/tv.html"))
        self.assertEqual(screens._console_text(net)[1], "https://s3.tradingview.com/x.js")

    def test_no_browser_is_a_problem_not_a_console_error(self):
        with tempfile.TemporaryDirectory() as out, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = screens.main(["--chromium", str(Path(out) / "no-such-browser"), "--out", out])
        self.assertEqual(code, screens.EXIT_PROBLEM)


if __name__ == "__main__":
    unittest.main()
