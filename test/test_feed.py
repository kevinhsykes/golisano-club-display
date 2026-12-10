"""Checks for tools/feed.py (Atom feed of trade days): python3 -m unittest discover -s test -p 'test_*.py'"""
import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from extras import moves_by_day  # noqa: E402
import feed  # noqa: E402

POS = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))
NAMES = {i["symbol"]: i["name"] for i in POS["instruments"]}
A = "{http://www.w3.org/2005/Atom}"


class AtomFeed(unittest.TestCase):
    def setUp(self):
        self.moves = moves_by_day(POS, NAMES, None)
        self.xml = feed.atom(self.moves)
        self.root = ET.fromstring(self.xml)

    def test_valid_atom_with_one_entry_per_trade_day(self):
        self.assertEqual(self.root.tag, f"{A}feed")
        entries = self.root.findall(f"{A}entry")
        self.assertEqual(len(entries), len(self.moves))
        for e, m in zip(entries, self.moves):
            # Relative to the feed, so the feed survives the move to the club organization (O1, D11).
            self.assertEqual(e.find(f"{A}link").get("href"), f"moves.html?d={m['date']}")
            self.assertTrue(e.find(f"{A}id").text.startswith("tag:"))
            self.assertTrue(e.find(f"{A}updated").text.endswith("Z"))

    def test_no_shares_or_dollar_amounts(self):
        # Every number in an entry is a trade price (two decimals after a $) or part of the date.
        import re
        for m, e in zip(self.moves, self.root.findall(f"{A}entry")):
            text = e.find(f"{A}summary").text
            prices = {f"{float(t['price']):,.2f}" for leg in m["legs"] for t in leg["trades"]}
            for amount in re.findall(r"\$([\d,]+\.\d\d)", text):
                self.assertIn(amount, prices)
            for leg in m["legs"]:
                for t in leg["trades"]:
                    self.assertNotIn(f" {t['shares']} shares", text)
            self.assertNotIn("cash", text.lower())

    def test_estimated_prices_say_about(self):
        est = [m for m in self.moves if m["estimated"]]
        if not est:
            self.skipTest("no estimated trades on record")
        i = self.moves.index(est[0])
        text = self.root.findall(f"{A}entry")[i].find(f"{A}summary").text
        self.assertIn("about $", text)
        self.assertNotIn("fill", text, "D4: no exact fill is coming")

    def test_no_personal_site_address(self):
        self.assertNotIn("github.io", self.xml)


if __name__ == "__main__":
    unittest.main()
