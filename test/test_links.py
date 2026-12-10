"""Links and addresses: every page link points at a file that exists, and every TV panel that
docs/addresses.md or a page links to exists in web/tv.html.

Why: on Dec 9 a redesign linked a missing moves.html from four places, and dropped documented TV
panels while an id-prefix change (p- to s-) let the old panel check pass on zero panels.
Run: python3 -m unittest discover -s test -p 'test_*.py'"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ADDRESSES = ROOT / "docs" / "addresses.md"

# Written by build.py, not committed (.gitignore): pages may load them.
GENERATED = {"data/portfolio.json": "OUT = ROOT / \"web\" / \"data\" / \"portfolio.json\"",
             "version.json": "(out_dir / \"version.json\")"}

ATTR = re.compile(r"""\b(?:href|src)\s*=\s*(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)
# A JavaScript string that is nothing but a local file name: 'trades.html', "screens/tv-new.png",
# 'tv.html?panel=h1', './core.js'. Scripts from other sites are full https:// addresses or bare
# names passed to a loader (TradingView's 'embed-widget-*.js'), so plain .js is only checked
# with a ./ in front.
LITERAL = re.compile(r"""(['"`])((?:\./)?[\w./-]+\.(?:html|png|jpe?g|svg|webp|gif|ico|css|json)"""
                     r"""(?:[?#][^'"`\s]*)?|\./[\w./-]+\.m?js)\1""")


def pages():
    return sorted(WEB.glob("*.html"))


def scripts():
    return sorted(WEB.glob("*.js"))


def is_local(ref):
    ref = ref.strip()
    return bool(ref) and not (ref.startswith(("#", "//", "/")) or "${" in ref
                              or re.match(r"^[a-z][a-z0-9+.-]*:", ref, re.IGNORECASE))


def local_refs(path):
    """(line, reference) for every local link in a page or script."""
    text = path.read_text(encoding="utf-8")
    found = []
    if path.suffix == ".html":
        found += [(m.start(2), m.group(2)) for m in ATTR.finditer(text)]
    found += [(m.start(2), m.group(2)) for m in LITERAL.finditer(text)]
    # href="a.html" matches both patterns at the same place: keep it once.
    return [(text.count("\n", 0, at) + 1, ref.strip()) for at, ref in sorted(set(found)) if is_local(ref)]


def target(ref):
    return re.split(r"[?#]", ref, maxsplit=1)[0]


def tv_panels():
    """Panel names the TV page can show, read from the page itself:
    - a slide with id="p-NAME" or id="s-NAME", or a data-panel="NAME" attribute;
    - holdings pages h1, h2, ... when tv.html builds ids like `p-h${i + 1}`;
    - names that core.js tvChartMode turns into a chart view (?panel=months);
    - an alias in tv.html's `const ALIAS = { name: 'slide' }` whose slide exists (?panel=movers).
    Returns (static slides, all names). A test must check the static set is not empty, so a
    rename can never make the check pass on zero panels."""
    tv = (WEB / "tv.html").read_text(encoding="utf-8")
    static = set(re.findall(r"""\bid\s*=\s*["'][ps]-([a-z0-9]+)["']""", tv))
    static |= set(re.findall(r"""\bdata-panel\s*=\s*["']([a-z0-9]+)["']""", tv))
    names = set(static)
    if re.search(r"`[ps]-h\$\{", tv):
        names |= {f"h{n}" for n in range(1, 10)}
    core = (WEB / "core.js").read_text(encoding="utf-8")
    mode = re.search(r"export function tvChartMode\((\w+).*?\n}", core, re.DOTALL)
    if mode and "tvChartMode(params.get('panel')" in tv:
        names |= set(re.findall(rf"{mode.group(1)} === '([a-z0-9]+)'", mode.group(0)))
    alias = re.search(r"const ALIAS = \{([^}]*)\}", tv)
    if alias:
        names |= {k for k, v in re.findall(r"(\w+): '(\w+)'", alias.group(1)) if v in names}
    return static, names


class NoSiteAddress(unittest.TestCase):
    def test_pages_never_name_the_personal_pages_address(self):
        # The site moves to the club organization (O1) and GitHub does not redirect Pages (D11), so pages,
        # scripts, the feed and share cards use relative addresses only.
        bad = []
        for f in sorted(WEB.rglob("*")):
            if f.suffix in (".html", ".js", ".xml", ".css") and "kevinhsykes.github.io" in f.read_text(encoding="utf-8", errors="replace"):
                bad.append(str(f.relative_to(WEB)))
        self.assertEqual(bad, [])


class Links(unittest.TestCase):
    def test_pages_and_scripts_were_found(self):
        self.assertGreaterEqual(len(pages()), 4)
        self.assertTrue(scripts())
        self.assertGreater(sum(len(local_refs(p)) for p in pages()), 10, "the link reader found almost nothing")

    def test_build_still_writes_the_generated_files(self):
        build = (ROOT / "build.py").read_text(encoding="utf-8")
        for name, code in GENERATED.items():
            self.assertIn(code, build, f"build.py no longer writes web/{name}; update GENERATED here")

    def test_every_local_link_points_at_a_file(self):
        missing = []
        for path in pages() + scripts():
            for line, ref in local_refs(path):
                file = target(ref)
                if file.startswith("./"):
                    file = file[2:]
                if not file or file in GENERATED:
                    continue
                if not (WEB / file).is_file():
                    missing.append(f"web/{path.name}:{line} links to {ref}, but web/{file} does not exist")
        self.assertEqual(missing, [])

    def test_every_tv_panel_link_has_a_panel(self):
        _, names = tv_panels()
        bad = []
        for path in pages() + scripts():
            for line, ref in local_refs(path):
                m = re.match(r"tv\.html\?(?:.*&)?panel=([^&#]+)", ref)
                if m and m.group(1) not in names:
                    bad.append(f"web/{path.name}:{line} links to {ref}, but web/tv.html has no panel {m.group(1)!r}")
        self.assertEqual(bad, [])


class AddressesMatchThePages(unittest.TestCase):
    def setUp(self):
        self.text = ADDRESSES.read_text(encoding="utf-8")

    def test_tv_panels_were_found(self):
        static, names = tv_panels()
        self.assertTrue(static, "no id=\"p-NAME\", id=\"s-NAME\" or data-panel slides found in web/tv.html")
        self.assertGreaterEqual(len(names), len(static))

    def test_every_documented_panel_exists(self):
        # Rows of the "TV panels" table; the sentence above it says `?panel=NAME` as a pattern.
        documented = re.findall(r"^\| `\?panel=([^`&]+)`", self.text, re.MULTILINE)
        self.assertTrue(documented, "docs/addresses.md lists no ?panel= addresses")
        _, names = tv_panels()
        missing = [p for p in documented if p not in names]
        self.assertEqual(missing, [], "docs/addresses.md documents these panels, but web/tv.html has none of them")

    def test_every_documented_page_exists(self):
        listed = re.findall(r"`SITE/([^`?#]+)", self.text)
        self.assertTrue(listed)
        missing = [p for p in listed if not ((WEB / p).exists() or p in GENERATED)]
        self.assertEqual(missing, [], "docs/addresses.md lists these, but they are not in web/")


if __name__ == "__main__":
    unittest.main()
