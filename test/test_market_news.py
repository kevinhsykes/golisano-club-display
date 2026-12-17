"""Checks for tools/snapshot_market_news.py (no network; fake feeds): python3 -m unittest discover -s test -p 'test_*.py'"""
import datetime
import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import snapshot_market_news as mn  # noqa: E402

NOW = datetime.datetime(2026, 12, 9, 22, 0, tzinfo=datetime.timezone.utc)
CFG = mn.load_config()


def feed(*items):
    """A small RSS document; each item is (title, link, pubDate)."""
    rows = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate></item>" for t, l, d in items)
    return f"<rss><channel>{rows}</channel></rss>".encode()


TODAY = "Wed, 09 Dec 2026 19:00:00 GMT"
YAHOO = feed(
    ("Treasury Yields Fall as Fed Signals More Rate Increases", "https://finance.yahoo.com/a", "Wed, 09 Dec 2026 21:00:00 +0000"),
    ("November CPI report is expected to show a 'problematic' inflation picture", "https://finance.yahoo.com/b", "Wed, 09 Dec 2026 20:00:00 +0000"),
    ("5 Stocks to Buy Before the Fed Meets", "https://finance.yahoo.com/tip", "Wed, 09 Dec 2026 20:30:00 +0000"),
    ("Billionaire Investor Is Selling These AI Stocks", "https://finance.yahoo.com/bil", "Wed, 09 Dec 2026 20:31:00 +0000"),
    ("Texas firm loses $1 million to a typo", "https://finance.yahoo.com/off", "Wed, 09 Dec 2026 20:32:00 +0000"),
    ("Global Bond Market Report 2026: Treasury yields", "https://finance.yahoo.com/pr", "Wed, 09 Dec 2026 20:33:00 +0000"),
    ("FedEx beats estimates", "https://finance.yahoo.com/fedex", "Wed, 09 Dec 2026 20:34:00 +0000"),
    ("Oil slides as OPEC talks stall", "http://finance.yahoo.com/http", "Wed, 09 Dec 2026 20:35:00 +0000"),
    ("Old recession worry", "https://finance.yahoo.com/old", "Wed, 02 Dec 2026 20:00:00 +0000"),
)
FED = feed(("Federal Reserve issues FOMC statement", "https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm", TODAY),
           ("Minutes of the Board's discount rate meetings", "https://www.federalreserve.gov/m.htm", TODAY))


class Config(unittest.TestCase):
    def test_every_topic_names_known_feeds_and_has_a_label(self):
        ids = [t["id"] for t in CFG["topics"]]
        self.assertEqual(len(ids), len(set(ids)))
        for t in CFG["topics"]:
            self.assertTrue(t["label"].strip())
            self.assertTrue(set(t["feeds"]) <= set(CFG["feeds"]))

    def test_feeds_are_https_and_need_no_key(self):
        for f in CFG["feeds"].values():
            self.assertTrue(f["url"].startswith("https://"))
            self.assertNotRegex(f["url"], r"(?i)(api_?key|token|apikey)=")
            self.assertIn(f["source"], {"Yahoo Finance", "Federal Reserve"})

    def test_unknown_feed_is_refused(self):
        bad = {"feeds": {}, "topics": [{"id": "x", "label": "X", "feeds": ["nope"], "keywords": ["x"]}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.json"
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                mn.load_config(p)


class Topics(unittest.TestCase):
    def topic(self, title, feed_id="yahoo-gspc"):
        t = mn.topic_for(title, feed_id, CFG)
        return t and t["id"]

    def test_keywords_pick_the_first_matching_topic(self):
        self.assertEqual(self.topic("Fed hikes rates"), "fed")
        self.assertEqual(self.topic("Treasury yields climb"), "yields")
        self.assertEqual(self.topic("Inflation cools in November"), "inflation")
        self.assertEqual(self.topic("Jobless claims rise"), "jobs")
        self.assertEqual(self.topic("Crude jumps", "yahoo-oil"), "energy")
        self.assertEqual(self.topic("Dollar slips", "yahoo-dollar"), "dollar")
        self.assertEqual(self.topic("Recession fears grow"), "recession")
        self.assertEqual(self.topic("New tariffs announced on imports"), "geopolitics")
        self.assertEqual(self.topic("Wall Street's fear gauge spikes", "yahoo-vix"), "volatility")

    def test_a_topic_only_searches_its_own_feeds(self):
        self.assertIsNone(self.topic("Crude jumps", "yahoo-vix"))      # oil is searched in the oil feed only

    def test_whole_words_and_case_exact_keywords(self):
        self.assertIsNone(self.topic("FedEx raises prices"))
        self.assertIsNone(self.topic("Shoppers fed by discounts"))      # "Fed" is case-exact
        self.assertIsNone(self.topic("Warner Bros. slides"))

    def test_fed_counts_only_when_the_fed_is_the_subject(self):
        # Seen on the TV on Dec 9: a stock-picks recap that mentions the Fed in passing was tagged "Fed & rates".
        self.assertIsNone(self.topic("Dow Jones Futures: Nvidia Files 10-Q, Broadcom Earnings Strong After Stocks Erase Fed Losses"))
        self.assertIsNone(self.topic("Stocks shrug off Fed worries as Nvidia rallies"))
        for title in ("U.S. stock futures rise after Nvidia files delayed 10-Q, Fed hikes rates",
                      "Treasury Yields Fall as Fed Signals Additional 2027 Rate Increases",
                      "Fed's Waller says more cuts are possible", "Fed Chair speaks after the meeting",
                      "What the Federal Reserve decided today", "Markets wait for the FOMC"):
            with self.subTest(title=title):
                self.assertEqual(self.topic(title), "fed")

    def test_tips_listicles_and_press_releases_are_dropped(self):
        for title in ("5 Stocks to Buy Before the Fed Meets", "Should You Buy the Dip After the Fed?",
                      "Billionaire Is Selling These AI Stocks", "Global Bond Market Report 2026: Treasury yields",
                      "Best ETFs for Rising Rates", "Analyst picks oil winners",
                      "Prediction: The Fed Will Cut Rates and These Stocks Will Soar"):
            with self.subTest(title=title):
                self.assertIsNone(self.topic(title))

    def test_official_feed_items_all_belong_to_their_topic(self):
        self.assertEqual(self.topic("Minutes of the Board's discount rate meetings", "fed-monetary"), "fed")


class Parse(unittest.TestCase):
    def test_kept_rows_are_verbatim_https_recent_and_labelled(self):
        rows = mn.parse_feed(YAHOO, "yahoo-gspc", CFG, NOW)
        self.assertEqual([r["link"][-1] for r in rows], ["a", "b"])
        r = rows[0]
        self.assertEqual(r["title"], "Treasury Yields Fall as Fed Signals More Rate Increases")
        self.assertEqual((r["topic"], r["label"], r["source"], r["feed"]), ("fed", "Fed & rates", "Yahoo Finance", "yahoo-gspc"))
        self.assertEqual(r["published_utc"], "2026-12-09T21:00:00Z")

    def test_fed_items_carry_the_fed_as_source(self):
        rows = mn.parse_feed(FED, "fed-monetary", CFG, NOW)
        self.assertEqual({r["source"] for r in rows}, {"Federal Reserve"})
        self.assertEqual(len(rows), 2)

    def test_not_a_feed_raises(self):
        with self.assertRaises(ET.ParseError):
            mn.parse_feed(b"<html>blocked", "yahoo-gspc", CFG, NOW)

    def test_cap_is_per_topic_and_source_so_the_fed_is_never_crowded_out(self):
        many = [{"topic": "fed", "source": "Yahoo Finance", "title": f"Fed story {n}", "link": f"https://x/{n}",
                 "published_utc": f"2026-12-09T2{n}:00:00Z"} for n in range(5)]
        fed = [{"topic": "fed", "source": "Federal Reserve", "title": "Federal Reserve issues FOMC statement",
                "link": "https://www.federalreserve.gov/s", "published_utc": "2026-12-09T19:00:00Z"}]
        out = mn.cap(many + fed, 3)
        self.assertEqual(len([r for r in out if r["source"] == "Yahoo Finance"]), 3)
        self.assertIn("Federal Reserve issues FOMC statement", [r["title"] for r in out])
        self.assertEqual([r["published_utc"] for r in out], sorted((r["published_utc"] for r in out), reverse=True))


class Main(unittest.TestCase):
    def run_main(self, fetch, previous=None):
        d = tempfile.mkdtemp()
        out = Path(d) / "market-news.json"
        if previous is not None:
            out.write_text(json.dumps(previous))
        with mock.patch.object(mn, "OUT", out), mock.patch.object(mn.datetime, "datetime", wraps=datetime.datetime) as dt:
            dt.now.return_value = NOW
            try:
                mn.main(fetch=fetch, pause=0)
                code = None
            except SystemExit as e:
                code = e.code
        return out, code

    def test_writes_both_kinds_deduplicated_newest_first(self):
        def fetch(url):
            return FED if "federalreserve.gov" in url else YAHOO
        out, code = self.run_main(fetch)
        self.assertIsNone(code)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "market-news.v1")
        self.assertEqual(doc["checked_at_utc"], "2026-12-09T22:00:00Z")
        self.assertEqual(doc["feeds_failed"], [])
        self.assertEqual(sorted(doc["sources"]), ["Federal Reserve", "Yahoo Finance"])
        links = [i["link"] for i in doc["items"]]
        self.assertEqual(len(links), len(set(links)))       # the same Yahoo item from several feeds counts once
        self.assertIn("Federal Reserve issues FOMC statement", [i["title"] for i in doc["items"]])
        self.assertEqual([i["published_utc"] for i in doc["items"]], sorted((i["published_utc"] for i in doc["items"]), reverse=True))
        self.assertFalse(any(re.search(r"to Buy|Billionaire|typo", i["title"]) for i in doc["items"]))

    def test_a_failed_feed_keeps_its_recent_previous_items(self):
        old = {"items": [
            {"topic": "energy", "label": "Oil & energy", "title": "Oil earlier", "link": "https://x/oil", "published_utc": "2026-12-08T10:00:00Z", "source": "Yahoo Finance", "feed": "yahoo-oil"},
            {"topic": "energy", "label": "Oil & energy", "title": "Oil long ago", "link": "https://x/old", "published_utc": "2026-11-20T10:00:00Z", "source": "Yahoo Finance", "feed": "yahoo-oil"}]}

        def fetch(url):
            if "CL%3DF" in url:
                raise OSError("boom")
            return FED if "federalreserve.gov" in url else YAHOO
        out, code = self.run_main(fetch, old)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(doc["feeds_failed"], ["yahoo-oil"])
        titles = [i["title"] for i in doc["items"]]
        self.assertIn("Oil earlier", titles)
        self.assertNotIn("Oil long ago", titles)

    def test_every_feed_failing_leaves_the_previous_file_untouched(self):
        old = {"checked_at_utc": "2026-12-08T00:00:00Z", "items": []}

        def fetch(url):
            raise OSError("offline")
        out, code = self.run_main(fetch, old)
        self.assertTrue(code)
        self.assertEqual(json.loads(out.read_text()), old)

    def test_blocked_feed_page_counts_as_failed_not_as_no_news(self):
        def fetch(url):
            return b"<html>403 Forbidden</html>" if "federalreserve.gov" in url else YAHOO
        out, _ = self.run_main(fetch)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["feeds_failed"], ["fed-monetary"])


TV = (ROOT / "web" / "tv.html").read_text(encoding="utf-8")


def js_function(name):
    """The body of a top-level `function name()` in tv.html's script, up to the next unindented closing brace."""
    m = re.search(rf"^function {name}\(\) \{{\n(.*?)^\}}", TV, re.MULTILINE | re.DOTALL)
    if not m:
        raise AssertionError(f"function {name} not found in web/tv.html")
    return m.group(1)


class TvNewsSlide(unittest.TestCase):
    """The TV shows headlines on their own "Market news" slide; the price tape stays prices only (Liam, Dec 17).
    The slide's behaviour on screen is checked in test_page_check.py (Tv.test_news_slide_*, needs Chromium)."""

    def test_the_slide_is_in_the_rotation_and_documented(self):
        self.assertRegex(TV, r'<section class="slide s-news" id="s-news" data-title="Market news"')
        self.assertIn("'s-news'", js_function("setSlides"))
        self.assertIn("renderNews", js_function("render"))
        addresses = (ROOT / "docs" / "addresses.md").read_text(encoding="utf-8")
        for opt in ("`?panel=news`", "`?news=off`", "`?news=all`"):
            self.assertIn(opt, addresses)

    def test_the_price_tape_carries_no_headlines(self):
        lower = js_function("renderLower")
        for word in ("tickerNews", "slideNews", "news", "Headlines"):
            self.assertNotIn(word, lower, "headlines belong on the news slide, not the price tape")
        self.assertIn("--tape-duration', `${items.length * 5}s`", lower)   # Kevin's tape speed, unchanged

    def test_federal_reserve_only_unless_the_screen_asks_for_all(self):
        # Open row O5: Yahoo headlines stay off the public TV until the club decides.
        self.assertIn("['off', 'all'].includes(params.get('news')) ? params.get('news') : 'fed'", TV)
        self.assertIn("sources: CONFIG.news === 'all' ? null : new Set(['Federal Reserve'])", js_function("slideNews"))

    def test_no_fresh_headline_takes_the_slide_out_of_the_rotation(self):
        body = js_function("renderNews")
        empty = body[body.index("if (!n) {"):body.index("delete sl.dataset.skip;\n  const t")]
        # Out of the rotation unless pinned; pinned, it explains instead of going blank.
        self.assertIn("if (CONFIG.panel !== 'news') { sl.dataset.skip = '1'; return; }", empty)
        self.assertIn("No fresh market news", empty)
        self.assertIn("!$(id).dataset.skip", js_function("setSlides"))

    def test_the_stale_price_alarm_sits_above_the_tape_not_over_a_slide(self):
        # It used to lie over the top of every slide (heat-map tiles, headlines). Now it is a band above the tape and
        # the slides shrink to make room; test_page_check.py measures it on every slide.
        alarm = re.search(r"^\.alarm \{([^}]*)\}", TV, re.MULTILINE).group(1)
        self.assertIn("bottom: 128px", alarm)
        self.assertNotIn("top:", alarm)
        self.assertIn(".alarm:not([hidden]) ~ main { transform: scale(.915); transform-origin: 50% 0; }", TV)
        self.assertLess(TV.index('id="alarm"'), TV.index('<main id="slides">'), "the alarm must come before the slides")

    def test_the_slide_credits_its_sources_and_says_not_advice(self):
        body = js_function("renderNews")
        self.assertIn("Headlines, not advice · via ${esc(sources.join(' and '))}", body)
        self.assertIn("esc(h.title)", body)          # titles as published, escaped
        # Named once in the credit; per row too when sources are mixed, so every headline stays attributed.
        self.assertIn("mixed = sources.length > 1", body)
        self.assertIn("${mixed ? `<small>${esc(h.source)}</small>` : ''}", body)

    def test_five_headlines_with_a_short_age(self):
        # Liam, Dec 17: six rows with source and date lines looked cluttered.
        self.assertIn("const NEWS_MAX = 5;", TV)
        self.assertIn("agoShort(Date.parse(h.published_utc), t)", js_function("renderNews"))



SITE_JS = (ROOT / "web" / "site.js").read_text(encoding="utf-8")
SITE_CSS = (ROOT / "web" / "site.css").read_text(encoding="utf-8")


class WebNewsBar(unittest.TestCase):
    """The scrolling headline bar on every web page (site.js newsBar). On screen: test_page_check.py WebNewsBar."""

    def body(self):
        m = re.search(r"^export async function newsBar\(\) \{\n(.*?)^\}", SITE_JS, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(m, "newsBar not found in web/site.js")
        return m.group(1)

    def test_every_page_gets_it_from_the_shared_top_bar(self):
        top = re.search(r"^export function topbar\(current\) \{\n(.*?)^\}", SITE_JS, re.MULTILINE | re.DOTALL).group(1)
        self.assertIn("newsBar();", top)

    def test_market_headlines_linked_credited_and_not_advice(self):
        body = self.body()
        self.assertIn("tickerNews(null, d, now().getTime())", body)      # same rules as the list: fresh, no tips
        self.assertIn("el('a', { href: i.link, target: '_blank', rel: 'noopener'", body)
        self.assertIn("i.source", body)                                    # every headline names its source
        self.assertIn("'Headlines, not advice'", body)

    def test_the_copy_that_makes_the_loop_is_hidden_from_readers_and_the_keyboard(self):
        body = self.body()
        self.assertIn("'aria-hidden': live ? null : 'true'", body)
        self.assertIn("tabindex: live ? null : '-1'", body)

    def test_it_can_be_paused_and_stands_still_for_reduced_motion_and_phones(self):
        self.assertIn("'aria-pressed': 'false' }, 'Pause')", self.body())
        self.assertIn(".newsbar.nb-paused .nb-track, .nb-viewport:hover .nb-track, .nb-viewport:focus-within .nb-track { animation-play-state: paused; }", SITE_CSS)
        still = SITE_CSS[SITE_CSS.index("@media (max-width: 640px), (prefers-reduced-motion: reduce) {"):]
        still = still[:still.index("\n}")]
        self.assertIn(".nb-track { animation: none; }", still)
        self.assertIn("overflow-x: auto", still)
        self.assertIn('.nb-list[aria-hidden="true"], .nb-btn { display: none; }', still)


if __name__ == "__main__":
    unittest.main()
