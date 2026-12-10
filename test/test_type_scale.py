"""One type scale (issue #93): web pages set font sizes only through the --fs-* tokens in web/site.css.
python3 -m unittest discover -s test -p 'test_*.py'"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
CSS = (WEB / "site.css").read_text(encoding="utf-8")
TV = {"tv.html", "board.html"}   # fixed 1920x1080 screens with their own scale
TOKENS = ("display", "headline", "title", "stat", "section", "card", "lead", "body", "table", "small", "caption", "label", "tag")
# Sizes that are not text in the scale: the brand mark, treemap cells (sized to their box), icons and glyphs,
# the calendar's dense event chips, and the page links in the top bar.
EXCEPT = (".brand", ".tcell", ".tgroup em", "kbd", "button.info", "::before", "::after", ".caret", ".cal .ev", ".nav a", ".nav .nav-sub", ".mtbtn")
PX = re.compile(r"font(?:-size)?:\s*(?:\d{3}\s+)?\d+(?:\.\d+)?px")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def raw_sizes(css):
    out = []
    for m in RULE.finditer(css):
        sel = m.group(1).strip().split("\n")[-1].strip()
        if any(k in sel for k in EXCEPT) or sel.startswith("@"):
            continue
        out += [(sel, f) for f in PX.findall(m.group(2))]
    return out


class TypeScale(unittest.TestCase):
    def test_every_token_is_defined_once_in_root(self):
        root = CSS[CSS.index(":root {"):CSS.index("}", CSS.index(":root {"))]
        for t in TOKENS:
            with self.subTest(token=t):
                self.assertEqual(len(re.findall(rf"--fs-{t}:", root)), 1)

    def test_the_big_steps_grow_with_the_screen(self):
        for t in ("display", "headline", "title", "stat", "section", "card", "lead"):
            with self.subTest(token=t):
                self.assertRegex(CSS, rf"--fs-{t}: clamp\(")

    def test_site_css_uses_only_tokens(self):
        self.assertEqual(raw_sizes(CSS), [], "use a --fs-* token (site.css, top) instead of a pixel size")

    def test_pages_use_only_tokens(self):
        for page in sorted(WEB.glob("*.html")):
            if page.name in TV:
                continue
            html = page.read_text(encoding="utf-8")
            with self.subTest(page=page.name):
                styles = "".join(re.findall(r"<style>(.*?)</style>", html, re.S))
                self.assertEqual(raw_sizes(styles), [], "page <style> block")
                inline = re.findall(r"style=\"[^\"]*font(?:-size)?:\s*(?:\d{3}\s+)?\d+(?:\.\d+)?px", html)
                self.assertEqual(inline, [], "inline style")


if __name__ == "__main__":
    unittest.main()
