"""tools/ui_audit.py: the flag rules, the page list and the report (no browser needed)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import ui_audit as ua  # noqa: E402

WHITE, INK, FAINT = "rgb(255, 255, 255)", "rgb(10, 25, 45)", "rgb(138, 152, 170)"


def tip(text="AAPL · Apple\n5.7% weight", rect=None, **kw):
    t = {"kind": "dom", "text": text, "rect": rect or {"x": 100, "y": 100, "w": 200, "h": 80},
         "font_px": 12.5, "contrast": 12.0, "overlaps": [], "clippers": []}
    t.update(kw)
    return t


def rec(tooltip=None, n=1, size=(1440, 900), key="a.tcell|AAPL", label="AAPL 5.7%", **kw):
    r = {"n": n, "page_label": "allocation.html", "size": f"{size[0]}x{size[1]}", "width": size[0], "height": size[1],
         "input": "touch" if size[0] < 600 else "mouse", "selector": key.split("|")[0], "key": key, "label": label,
         "target_rect": {"x": 90, "y": 300, "w": 120, "h": 60}, "point": {"x": 150, "y": 330},
         "tooltip": tooltip, "sticky": False, "console_errors": []}
    r.update(kw)
    r["flags"] = ua.record_flags(r)
    return r


def kinds(r):
    return sorted(f["kind"] for f in r["flags"])


class TextRules(unittest.TestCase):
    def test_broken_values_are_caught(self):
        for text, want in (("NaN%", "NaN"), ("value undefined", "undefined"), ("price: null", "null"),
                           ("Infinity%", "Infinity"), ("[object Object]", "[object"), ("$-12.00", "$-"),
                           ("gain --", "--"), ("weight %", "dangling %"), ("value $", "dangling $"),
                           ("value $ per share", "dangling $")):
            self.assertIn(want, ua.text_problems(text), text)

    def test_good_text_is_quiet(self):
        for text in ("41.9% weight", "−$1,234 realized", "+3.7% · −0.50% today", "$41,311 value",
                     "contribution —", "12 % of the fund", "Nullable? no: annulled", "Sept 22 – Dec 9"):
            self.assertEqual(ua.text_problems(text), [], text)


class Colours(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(ua.parse_color("rgb(1, 2, 3)"), (1, 2, 3, 1.0))
        self.assertEqual(ua.parse_color("rgba(1, 2, 3, 0.5)"), (1, 2, 3, 0.5))
        self.assertEqual(ua.parse_color("rgb(1 2 3 / 50%)"), (1, 2, 3, 0.5))
        self.assertEqual(ua.parse_color("color(srgb 1 0 0)"), (255, 0, 0, 1.0))
        self.assertEqual(ua.parse_color("transparent")[3], 0)
        self.assertIsNone(ua.parse_color("oklab(0.5 0.1 0.1)"))

    def test_contrast_matches_wcag(self):
        self.assertEqual(ua.contrast("rgb(0, 0, 0)", [WHITE]), 21.0)
        self.assertEqual(ua.contrast(WHITE, [WHITE]), 1.0)
        self.assertAlmostEqual(ua.contrast(FAINT, [WHITE]), 2.94, places=2)

    def test_transparent_backgrounds_fall_through_to_the_first_solid_one(self):
        self.assertEqual(ua.contrast(WHITE, ["rgba(0, 0, 0, 0)", "rgb(0, 0, 0)"]), 21.0)
        half = ua.contrast("rgb(0, 0, 0)", ["rgba(0, 0, 0, 0.5)", WHITE])
        self.assertTrue(4 < half < 6, half)

    def test_unknown_colour_gives_no_number(self):
        self.assertIsNone(ua.contrast("oklch(0.5 0.1 200)", [WHITE]))


class Numbers(unittest.TestCase):
    def test_reads_percent_points_and_dollars_only(self):
        self.assertEqual(ua.numbers("AAPL 5.7% · −10.4% · +0.80 pts · $41,311 · Dec 9 · 18 holdings"),
                         [("%", 5.7, 1), ("%", 10.4, 1), ("pts", 0.8, 2), ("$", 41311.0, 0)])

    def test_label_matching_the_tooltip_after_rounding_is_quiet(self):
        self.assertEqual(ua.label_mismatches("AAPL 5.7% · +14.7%", "5.68% weight\n+14.7% gain\n−0.50% today"), [])

    def test_label_contradicting_the_tooltip_is_caught(self):
        out = ua.label_mismatches("AAPL 5.7% · +14.7%", "5.7% weight\n+12.0% gain")
        self.assertEqual(len(out), 1)
        self.assertIn("14.7%", out[0])

    def test_tooltip_without_that_kind_of_number_is_not_a_mismatch(self):
        self.assertEqual(ua.label_mismatches("AAPL 5.7%", "Apple Inc. · Consumer electronics"), [])

    def test_long_labels_are_not_compared(self):
        self.assertEqual(ua.label_mismatches("row " * 40 + "5.7%", "9.9%"), [])


class RecordFlags(unittest.TestCase):
    def test_well_behaved_tooltip_raises_nothing(self):
        self.assertEqual(kinds(rec(tip())), [])

    def test_no_tooltip_raises_nothing(self):
        self.assertEqual(kinds(rec(None)), [])

    def test_planted_broken_tooltip(self):
        r = rec(tip("AAPL NaN%", rect={"x": 1380, "y": 100, "w": 200, "h": 80}))
        self.assertEqual(kinds(r), ["bad-text", "offscreen"])
        self.assertIn("partly", next(f for f in r["flags"] if f["kind"] == "offscreen")["detail"])

    def test_fully_off_screen(self):
        r = rec(tip(rect={"x": -400, "y": 100, "w": 200, "h": 80}))
        self.assertIn("fully", r["flags"][0]["detail"])

    def test_empty(self):
        self.assertEqual(kinds(rec(tip("  "))), ["empty"])

    def test_clipped_by_an_overflow_container(self):
        box = {"selector": ".tmap", "rect": {"x": 0, "y": 0, "w": 250, "h": 400}, "overflow": "hidden hidden"}
        self.assertEqual(kinds(rec(tip(clippers=[box]))), ["clipped"])
        roomy = dict(box, rect={"x": 0, "y": 0, "w": 900, "h": 900})
        self.assertEqual(kinds(rec(tip(clippers=[roomy]))), [])

    def test_small_font_low_contrast_overlap_sticky(self):
        r = rec(tip(font_px=10, contrast=2.94, overlaps=["'41.9%' over 'weight'"]), sticky=True)
        self.assertEqual(kinds(r), ["low-contrast", "small-font", "sticky", "text-overlap"])
        self.assertEqual(kinds(rec(tip(font_px=11, contrast=4.5))), [])

    def test_covers_cursor_only_for_the_mouse(self):
        under = tip(rect={"x": 140, "y": 320, "w": 200, "h": 80})
        self.assertIn("covers-cursor", kinds(rec(under)))
        self.assertNotIn("covers-cursor", kinds(rec(under, size=(390, 844))))

    def test_label_mismatch(self):
        self.assertEqual(kinds(rec(tip("AAPL\n6.1% weight"), label="AAPL 5.7%")), ["label-mismatch"])

    def test_native_title_is_checked_for_text_only(self):
        far = {"kind": "title", "text": "Theme: undefined", "rect": None}
        self.assertEqual(kinds(rec(far)), ["bad-text"])

    def test_console_error_and_unreachable(self):
        self.assertEqual(kinds(rec(None, console_errors=["uncaught: TypeError"], unreachable=True, hit="div.cover")),
                         ["console-error", "unreachable"])


class TextOverlap(unittest.TestCase):
    def test_overlapping_text_boxes(self):
        pieces = [{"text": "41.9%", "boxes": [{"x": 10, "y": 10, "w": 40, "h": 16}]},
                  {"text": "weight", "boxes": [{"x": 24, "y": 10, "w": 44, "h": 16}]},
                  {"text": "$41,311", "boxes": [{"x": 10, "y": 30, "w": 50, "h": 16}]}]
        self.assertEqual(ua.text_overlaps(pieces), ["'41.9%' over 'weight'"])

    def test_touching_lines_are_not_overlap(self):
        pieces = [{"text": "a", "boxes": [{"x": 0, "y": 0, "w": 40, "h": 16}]},
                  {"text": "b", "boxes": [{"x": 0, "y": 15, "w": 40, "h": 16}]}]
        self.assertEqual(ua.text_overlaps(pieces), [])


class CrossFlags(unittest.TestCase):
    def test_same_text_for_different_targets_is_stale(self):
        a = rec(tip("AAPL 5.7%"), n=1, key="a.c1|AAPL", label="AAPL 5.7%")
        b = rec(tip("AAPL 5.7%"), n=2, key="a.c2|META", label="META 5.9%")
        c = rec(tip("AAPL 5.7%"), n=3, key="#tmap@0,0", label="AAPL 5.7%")  # a grid point over the same cell
        # a line chart: the chart itself, then a grid point over it showing the same day
        d = rec(tip("Thu, Nov 5"), n=4, key="svg.ichart|0% 25%", label="0% 25%", thing="svg.ichart")
        e = rec(tip("Thu, Nov 5"), n=5, key="#wchart@2,2", label="", thing="svg.ichart")
        ua.cross_flags([a, b, c, d, e])
        # b shows a's text: stale, and its numbers also contradict b's own label
        self.assertEqual((kinds(a), kinds(b), kinds(c)), ([], ["label-mismatch", "stale"], []))
        self.assertEqual((kinds(d), kinds(e)), ([], []))

    def test_a_blank_spot_of_a_chart_is_never_stale(self):
        bar = rec(tip("MKSI $1.50"), n=1, key="g.barrow|MKSI", label="MKSI $1.50", thing="g.barrow")
        blank = rec(tip("MKSI $1.50"), n=2, key="#byh@4,4", label="", thing="#byh > svg")
        ua.cross_flags([bar, blank])
        self.assertEqual(kinds(blank), [])

    def test_the_same_glossary_term_twice_on_a_page_is_not_stale(self):
        beta = "Beta: how much a holding tends to move when the market moves 1%."
        kpi = rec(tip(beta), n=1, key="span.term|Beta 1.12", label="Beta 1.12", term="beta")
        note = rec(tip(beta), n=2, key="#wi-note > span.term|Beta", label="Beta", term="beta")
        # a different term, or an element that is not a term, showing that text is still stale
        other = rec(tip(beta), n=3, key="span.term|Volatility", label="Volatility", term="vol")
        plain = rec(tip(beta), n=4, key="div.card|Return", label="Return")
        ua.cross_flags([kpi, note, other, plain])
        self.assertEqual((kinds(kpi), kinds(note)), ([], []))
        self.assertEqual((kinds(other), kinds(plain)), (["stale"], ["stale"]))
        self.assertTrue(ua.same_term(kpi, note))
        self.assertFalse(ua.same_term(kpi, dict(note, page_label="risk.html")))
        self.assertFalse(ua.same_term(dict(kpi, term=""), dict(note, term="")))

    def test_phone_without_the_desktop_tooltip(self):
        desk = rec(tip(), n=1, key="a.c1|AAPL")
        phone = rec(None, n=1, size=(390, 844), key="a.c1|AAPL")
        desk_title = rec({"kind": "title", "text": "Search", "rect": None}, n=2, key="#cmdk|")
        phone_title = rec({"kind": "title", "text": "Search", "rect": None}, n=2, size=(390, 844), key="#cmdk|")
        phone_ok = rec(tip(), n=3, size=(390, 844), key="a.c1|AAPL")
        ua.cross_flags([desk, phone, desk_title, phone_title, phone_ok])
        self.assertEqual(kinds(phone), ["no-tap-tooltip"])
        self.assertEqual(kinds(phone_title), ["phone-title-only"])
        self.assertEqual(kinds(phone_ok), [])

    def test_an_aria_description_shown_on_the_page_is_not_title_only(self):
        res = {"kind": "aria", "text": "−5.6%", "rect": None}
        desk = rec(dict(res, on_page=True), n=1, key="#wi|", label="S&P 500 move")
        shown = rec(dict(res, on_page=True), n=1, size=(390, 844), key="#wi|", label="S&P 500 move")
        hidden = rec(dict(res, on_page=False), n=2, size=(390, 844), key="#wi|", label="S&P 500 move")
        ua.cross_flags([desk, shown])
        ua.cross_flags([dict(desk, flags=[]), hidden])
        self.assertEqual((kinds(shown), kinds(hidden)), ([], ["phone-title-only"]))

    def test_a_grid_cell_over_something_else_on_the_phone_is_not_compared(self):
        # one grid cell of a chart card: the chart at 1440, the legend under the (shorter) chart at 390
        cell = dict(key="div.card@0,3", label="", source="grid")
        desk = rec(tip("Mon, Sep 28"), n=1, thing="#chart > svg.ichart", **cell)
        legend = rec(None, n=1, size=(390, 844), thing="div.card > div.legend", **cell)
        ua.cross_flags([desk, legend])
        self.assertEqual(kinds(legend), [])
        # a dot at 1440, blank plot around it at 390: different things
        dot = rec(tip("UPS · beta 0.71"), n=2, thing="#scat > svg.ichart > g.sdot", **cell)
        blank = rec(None, n=2, size=(390, 844), thing="#scat > svg.ichart", **cell)
        ua.cross_flags([dot, blank])
        self.assertEqual(kinds(blank), [])
        # the same cell on the chart at both sizes is still compared
        on_chart = rec(None, n=1, size=(390, 844), thing="#chart > svg.ichart", **cell)
        ua.cross_flags([dict(desk, flags=[]), on_chart])
        self.assertEqual(kinds(on_chart), ["no-tap-tooltip"])


class Pages(unittest.TestCase):
    def test_reads_the_web_pages_table(self):
        md = (ROOT / "docs" / "addresses.md").read_text(encoding="utf-8")
        pages = ua.pages_from_addresses(md)
        names = [p for p, _ in pages]
        for name in ("index.html", "tv.html", "allocation.html", "holding.html", "board.html"):
            self.assertIn(name, names)
        self.assertNotIn("feed.xml", names)
        self.assertIn(("holding.html", "?s=SYMBOL"), pages)

    def test_placeholders(self):
        self.assertEqual(ua.fill_query("?s=SYMBOL", "AAPL"), "?s=AAPL")
        self.assertEqual(ua.fill_query("?d=YYYY-MM-DD", "AAPL"), "")
        self.assertEqual(ua.fill_query("?m=YYYY-MM", "AAPL"), "")
        self.assertEqual(ua.fill_query("", "AAPL"), "")

    def test_plan_sizes(self):
        pages = [("index.html", ""), ("tv.html", ""), ("board.html", "")]
        runs = ua.plan_runs(pages, ["overview", "chart"], "AAPL", None, None)
        self.assertEqual([(r[2], r[3]) for r in runs], [("index.html", 1440), ("index.html", 390),
                                                         ("tv.html?panel=overview", 1920), ("tv.html?panel=chart", 1920),
                                                         ("board.html", 1920)])
        self.assertEqual([r[2] for r in ua.plan_runs(pages, [], "", "planted", 1440)], ["planted.html"])


class Report(unittest.TestCase):
    def test_worst_comes_first_and_markdown_lists_it(self):
        good = rec(tip(), n=1)
        bad = rec(tip("NaN"), n=2, key="a.c2|X", screenshot="/x/2.png")
        faint = rec(tip(contrast=3.0), n=3, key="a.c3|Y")
        w = ua.worst([good, faint, bad])
        self.assertEqual([f["kind"] for _, f in w], ["bad-text", "low-contrast"])
        md = ua.markdown([good, bad, faint], {"base": "http://x/", "started": "now"})
        self.assertIn("**bad-text** (high): 1", md)
        self.assertIn("/x/2.png", md)
        self.assertEqual(ua.summarize([good, bad])["allocation.html @ 1440x900"]["flags"], 1)

    def test_every_flag_kind_has_a_known_severity(self):
        for kind, (sev, what) in ua.FLAG_RULES.items():
            self.assertIn(sev, ua.SEVERITY_RANK, kind)
            self.assertTrue(what)


if __name__ == "__main__":
    unittest.main()
