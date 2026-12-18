"""docs/decisions.md and docs/addresses.md: the register is well formed, and the decisions marked
"test" hold across the repository. A doc that brings back an overturned rule fails here, with the
decision that overturned it."""

import json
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
    (r"monthly: compare with the brokerage statement", "D12"),
    (r"once a month, or when a new statement arrives", "D12"),
    (r"who receives the (brokerage )?statements", "D12"),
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
                       "fresh session that did not write the spike", "never loosens the hard rules"):
            self.assertIn(phrase, body)

    def test_d7_the_saved_prices_notice_stays(self):
        self.assertIn("Saved prices, not a live feed", (ROOT / "web" / "core.js").read_text(encoding="utf-8"))

    def test_d14_member_names_only_as_consented_pitch_presenters(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        rule = next(line for line in agents.split("\n- ") if "personal details" in line)
        for phrase in ("D14", "pitch presenter's name", "own", "consent"):
            self.assertIn(phrase, rule)
        import sys
        sys.path.insert(0, str(ROOT))
        import build
        positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
        pitches = json.loads((ROOT / "data" / "source" / "pitches.json").read_text(encoding="utf-8"))
        self.assertEqual(build.check_pitches(positions, pitches, "2999-12-31"), [])
        bad = {"pitches": [{"id": "x", "symbol": "MU", "source": "t", "presenters": [{"name": "A Member"}]}]}
        self.assertTrue(build.check_pitches(positions, bad, "2999-12-31"), "a presenter without consent must fail (D14)")
        # Pages describe pitches per holding: a member ranking is not decided.
        for page in ("trades.html", "holding.html"):
            self.assertNotRegex((ROOT / "web" / page).read_text(encoding="utf-8").lower(), r"leaderboard|top pitcher|best pitcher")

    def test_d15_finished_sessions_at_the_official_close(self):
        # The row, the method in words and the README say it; the guards live in test_risk, test_build,
        # test_scorecard and analytics.test.mjs.
        rows = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
        row = next(line for line in rows.splitlines() if line.startswith("| D15 |"))
        for phrase in ("official daily close", "closing auction", "every benchmark", "session in progress",
                       "Kevin Sykes, Dec 17, 2026", "C 5, B 4, A 2"):
            self.assertIn(phrase, row)
        self.assertIn("D15", (ROOT / "web" / "methods.html").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("official daily close", readme.split("## Display rules", 1)[1].split("\n## ", 1)[0])
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import risk
        self.assertEqual(risk.SETTLE.total_seconds(), 15 * 60)

    def test_d10_claude_md_is_exactly_the_agents_import(self):
        self.assertEqual((ROOT / "CLAUDE.md").read_text(encoding="utf-8").strip(), "@AGENTS.md")

    def test_agents_md_stays_short(self):
        # Every AI session loads it in full (D10), so it must stay a page, not a manual.
        self.assertLessEqual(len((ROOT / "AGENTS.md").read_text(encoding="utf-8").split()), 700)


class Onboarding(unittest.TestCase):
    def test_start_here_is_short_and_linked(self):
        text = (ROOT / "START_HERE.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.split()), 450, "START_HERE.md is for a first visit: keep it one screen")
        for must in ("Code", "Local", "Open folder", "pull request", "docs/decisions.md"):
            self.assertIn(must, text)
        self.assertIn("START_HERE.md", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("START_HERE.md", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))

    def test_shared_claude_settings_never_allow_pushing_to_main(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        allow, deny = settings["permissions"]["allow"], settings["permissions"]["deny"]
        self.assertFalse([r for r in allow if "push" in r or "reset" in r or "rm " in r], allow)
        for rule in ("Bash(git push origin main)", "Bash(git push --force *)"):
            self.assertIn(rule, deny)

    def test_preview_config_has_no_personal_path(self):
        launch = (ROOT / ".claude" / "launch.json").read_text(encoding="utf-8")
        self.assertNotRegex(launch, r"[A-Za-z]:[/\\\\]Users|/home/", "launch.json must work on any laptop")


class Addresses(unittest.TestCase):
    def setUp(self):
        self.text = ADDRESSES.read_text(encoding="utf-8")

    def test_every_page_is_listed(self):
        for page in sorted((ROOT / "web").glob("*.html")):
            self.assertTrue(f"SITE/{page.name}" in self.text, f"add SITE/{page.name} to docs/addresses.md")

    def test_every_listed_page_exists(self):
        from test_links import GENERATED  # build.py creates these files on a fresh checkout
        for path in re.findall(r"`SITE/([^`?]+)`", self.text):
            if path in GENERATED and not (ROOT / "web" / path).exists():
                self.assertIn(GENERATED[path], (ROOT / "build.py").read_text(encoding="utf-8"))
                continue
            self.assertTrue((ROOT / "web" / path).exists(), f"docs/addresses.md lists SITE/{path}, which is not in web/")

    def test_every_tv_panel_is_listed(self):
        from test_links import tv_panels  # reads p-, s- and data-panel slides
        static, _ = tv_panels()
        self.assertTrue(static, "no panels found in web/tv.html")
        panels = static | {"h1", "h2", "months"}
        for name in sorted(panels):
            self.assertTrue(f"`?panel={name}`" in self.text, f"add ?panel={name} to docs/addresses.md")


if __name__ == "__main__":
    unittest.main()
