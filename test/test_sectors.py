"""Sectors (issue #41): every symbol has a sourced GICS sector, and both payloads carry it.
python3 -m unittest discover -s test -p 'test_*.py'"""
import datetime
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import current_symbols  # noqa: E402
from snapshot_benchmark import GICS  # noqa: E402

SRC = ROOT / "data" / "source"
POSITIONS = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
PROFILES = {p["symbol"]: p for p in json.loads((SRC / "instrument-profiles.json").read_text(encoding="utf-8"))["instruments"]}
ALLOWED = set(GICS) | {"Fund"}


class SourcedSectors(unittest.TestCase):
    def test_the_allowed_names_are_the_11_gics_sectors(self):
        self.assertEqual(len(GICS), 11)
        self.assertIn("Communication Services", GICS)

    def test_every_held_symbol_has_an_allowed_sector(self):
        for s in current_symbols(POSITIONS):
            with self.subTest(symbol=s):
                self.assertIn(PROFILES.get(s, {}).get("sector"), ALLOWED,
                              f"{s}: add a GICS sector to data/source/instrument-profiles.json (issue #41)")

    def test_every_instrument_ever_held_has_a_sector(self):
        # Sold symbols (RDDT, DOCN) keep theirs, so holding pages and history still group them.
        for i in POSITIONS["instruments"]:
            with self.subTest(symbol=i["symbol"]):
                self.assertIn(PROFILES.get(i["symbol"], {}).get("sector"), ALLOWED)

    def test_every_sector_has_a_source_and_a_date(self):
        for s, p in PROFILES.items():
            if "sector" not in p:
                continue
            with self.subTest(symbol=s):
                self.assertIn(p["sector"], ALLOWED)
                self.assertTrue(p.get("sectorSource", "").startswith("https://"), f"{s}: sectorSource must be a link")
                datetime.date.fromisoformat(p["sectorCheckedAt"])

    def test_only_funds_are_fund(self):
        for s, p in PROFILES.items():
            with self.subTest(symbol=s):
                self.assertEqual(p.get("sector") == "Fund", p["type"] == "etf")


class PayloadsCarrySector(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="club-sectors-"))
        shutil.copy(ROOT / "build.py", cls.tmp)
        shutil.copytree(ROOT / "tools", cls.tmp / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "data", cls.tmp / "data")
        (cls.tmp / "web").mkdir()
        cls.payloads = {}
        for name, extra in (("full", []), ("public", ["--public"])):
            out = cls.tmp / f"{name}.json"
            r = subprocess.run([sys.executable, "build.py", *extra, "--out", str(out)], cwd=cls.tmp,
                               capture_output=True, text=True)
            if r.returncode:
                raise AssertionError(r.stderr)
            cls.payloads[name] = json.loads(out.read_text())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_each_holding_has_its_profile_sector_in_both_payloads(self):
        for name, payload in self.payloads.items():
            for h in payload["holdings"]:
                with self.subTest(payload=name, symbol=h["symbol"]):
                    self.assertEqual(h.get("sector"), PROFILES[h["symbol"]]["sector"])


if __name__ == "__main__":
    unittest.main()


class SectorColours(unittest.TestCase):
    """Decision D13 (issue #92): a sector's colour follows its Morningstar super sector. Every GICS sector
    belongs to exactly one group in web/club.js, and site.css defines each group's colour in light and dark."""

    CLUB = (ROOT / "web" / "club.js").read_text(encoding="utf-8")
    CSS = (ROOT / "web" / "site.css").read_text(encoding="utf-8")

    def groups(self):
        import re
        block = re.search(r"export const SUPER_SECTORS = \{(.*?)\n\};", self.CLUB, re.S).group(1)
        return {k: re.findall(r"'([^']+)'", v) for k, v in re.findall(r"(\w+): \[([^\]]*)\]", block)}

    def test_every_gics_sector_is_in_exactly_one_group(self):
        g = self.groups()
        self.assertEqual(set(g), {"cyclical", "sensitive", "defensive"})
        names = [n for v in g.values() for n in v]
        self.assertEqual(sorted(names), sorted(GICS), "each of the 11 GICS sectors once")

    def test_morningstar_groups(self):
        # Morningstar's super sectors (https://www.morningstar.com/investing-terms/super-sector), on GICS names
        g = self.groups()
        self.assertEqual(sorted(g["defensive"]), ["Consumer Staples", "Health Care", "Utilities"])
        self.assertIn("Information Technology", g["sensitive"])
        self.assertIn("Financials", g["cyclical"])

    def test_each_colour_is_set_for_light_and_dark(self):
        import re
        for k in ("cyclical", "sensitive", "defensive", "fund"):
            with self.subTest(group=k):
                vals = re.findall(rf"--sec-{k}: (#[0-9a-f]{{6}})", self.CSS)
                self.assertGreaterEqual(len(vals), 3, "light, the dark media query, and the dark theme")
                self.assertEqual(len(set(vals[1:3])), 1, "both dark rules agree")
