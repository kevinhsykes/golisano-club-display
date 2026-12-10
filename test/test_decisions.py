"""docs/decisions.md and docs/addresses.md: the register is well formed, and the decisions marked
"test" hold across the repository. A doc that brings back an overturned rule fails here, with the
decision that overturned it."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECISIONS = ROOT / "docs" / "decisions.md"
ADDRESSES = ROOT / "docs" / "addresses.md"

MONTH = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]* \d{1,2}, \d{4}"


def rows(prefix):
    """Table rows of the register whose first cell is an ID like D1 or O3."""
    out = []
    for line in DECISIONS.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and re.fullmatch(prefix + r"\d+", cells[0]):
            out.append(cells)
    return out


def text_files():
    """Docs, templates and pages that people and AI tools read. The register quotes overturned
    rules on purpose, and this test names them, so both are left out."""
    skip = {DECISIONS, Path(__file__).resolve()}
    globs = ["*.md", "docs/*.md", ".github/**/*.md", ".github/**/*.yml", "web/*.html", "canvas/*.html"]
    files = {p.resolve() for g in globs for p in ROOT.glob(g)}
    return sorted(p for p in files if p not in skip)


# (pattern, decision that overturned it). Case-insensitive, matched per file.
OVERTURNED = [
    (r"second member (reviews|approves|compares|reads)", "D3"),
    (r"second member'?s review (before|is required)", "D3"),
    (r"needs? a second member", "D3"),
    (r"trade reviewer", "D3"),
    (r"with 1 required approval", "D3"),
    (r"fill evidence", "D4"),
    (r"fill this in from the brokerage confirmation", "D4"),
    (r"compares? every number with the brokerage", "D4"),
    (r"excludes cash", "D5"),
]


class Register(unittest.TestCase):
    def test_ids_are_unique_and_numbered_in_order(self):
        for prefix in ("D", "O"):
            ids = [int(r[0][1:]) for r in rows(prefix)]
            self.assertTrue(ids, f"no {prefix} rows")
            self.assertEqual(ids, list(range(1, len(ids) + 1)), f"{prefix} IDs must run 1, 2, 3 ...")

    def test_every_confirmed_row_says_who_decided_when_and_how_it_is_enforced(self):
        for cells in rows("D"):
            self.assertEqual(len(cells), 4, cells[0])
            ident, decision, source, enforced = cells
            self.assertTrue(decision.startswith("**"), f"{ident}: start with the decision in bold")
            self.assertRegex(source, MONTH, f"{ident}: say when it was decided")
            self.assertTrue(enforced, f"{ident}: say what enforces it")

    def test_every_open_row_names_who_decides(self):
        for cells in rows("O"):
            self.assertEqual(len(cells), 4, cells[0])
            self.assertTrue(cells[2], f"{cells[0]}: name who decides")

    def test_agents_points_at_the_register_and_the_addresses(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("docs/decisions.md", agents)
        self.assertIn("docs/addresses.md", agents)
        self.assertIn("Confirmed is settled", agents)


class ConfirmedDecisionsHold(unittest.TestCase):
    def test_overturned_rules_do_not_come_back(self):
        found = []
        for path in text_files():
            text = path.read_text(encoding="utf-8")
            for pattern, decision in OVERTURNED:
                for m in re.finditer(pattern, text, re.IGNORECASE):
                    line = text.count("\n", 0, m.start()) + 1
                    found.append(f"{path.relative_to(ROOT)}:{line} says {m.group(0)!r}, overturned by {decision}")
        self.assertEqual(found, [], "see docs/decisions.md")

    def test_d1_d2_how_we_aim_is_in_agents(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        section = agents.split("## How we aim", 1)
        self.assertEqual(len(section), 2, "AGENTS.md needs a '## How we aim' section (D1, D2)")
        body = section[1].split("\n## ", 1)[0].lower()
        for phrase in ("best investment club site in the world", "10/10", "spike", "do not merge",
                       "different model family", "never loosens the hard rules"):
            self.assertIn(phrase, body)

    def test_d7_the_saved_prices_notice_stays(self):
        self.assertIn("Saved prices, not a live feed", (ROOT / "web" / "core.js").read_text(encoding="utf-8"))

    def test_d10_claude_md_is_exactly_the_agents_import(self):
        self.assertEqual((ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")

    def test_agents_md_stays_short(self):
        # Every AI session loads it in full (D10), so it must stay a page, not a manual.
        self.assertLessEqual(len((ROOT / "AGENTS.md").read_text(encoding="utf-8").split()), 700)


class Addresses(unittest.TestCase):
    def setUp(self):
        self.text = ADDRESSES.read_text(encoding="utf-8")

    def test_every_page_is_listed(self):
        for page in sorted((ROOT / "web").glob("*.html")):
            self.assertTrue(f"SITE/{page.name}" in self.text, f"add SITE/{page.name} to docs/addresses.md")

    def test_every_listed_page_exists(self):
        # An address may carry a query (`SITE/moves.html?d=...`): the page before the "?" must exist.
        for path in re.findall(r"`SITE/([^`?]+)(?:\?[^`]*)?`", self.text):
            self.assertTrue((ROOT / "web" / path).exists(), f"docs/addresses.md lists SITE/{path}, which is not in web/")

    def tv_panels(self):
        """(slides, aliases) in web/tv.html. Slides are <section id="s-NAME"> (or the older id="p-NAME");
        h1, h2 ... are built at run time; ALIAS maps a documented name to another slide."""
        tv = (ROOT / "web" / "tv.html").read_text(encoding="utf-8")
        slides = set(re.findall(r'id="[ps]-([a-z0-9]+)"', tv)) | {"h1", "h2"}
        m = re.search(r"const ALIAS = \{([^}]*)\}", tv)
        aliases = dict(re.findall(r"(\w+): '(\w+)'", m.group(1))) if m else {}
        return slides, aliases

    def test_every_tv_panel_is_listed(self):
        slides, aliases = self.tv_panels()
        self.assertGreaterEqual(len(slides), 5, "no TV slides found: the guard is reading the wrong ids")
        for name in sorted(slides | set(aliases)):
            self.assertTrue(f"`?panel={name}`" in self.text, f"add ?panel={name} to docs/addresses.md")

    def test_every_documented_panel_pins_a_slide(self):
        slides, aliases = self.tv_panels()
        documented = set(re.findall(r"`\?panel=([a-z0-9]+)`", self.text))
        self.assertTrue(documented, "docs/addresses.md lists no TV panels")
        for name in sorted(documented):
            target = aliases.get(name, name)
            self.assertIn(target, slides, f"docs/addresses.md lists ?panel={name}, but web/tv.html has no slide for it")

if __name__ == "__main__":
    unittest.main()
