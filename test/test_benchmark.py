"""Checks for tools/snapshot_benchmark.py parsers (no network): python3 -m unittest discover -s test -p 'test_*.py'"""
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from snapshot_benchmark import parse_sectors, parse_holdings, GICS  # noqa: E402


def page(attrs, as_of="Dec 08 2026"):
    doc = {"label": "Fund Sector Breakdown", "asOfDate": f"as of {as_of}", "asOfDateSimple": as_of,
           "attrArray": [{"name": {"label": "Sector", "value": n}, "weight": {"label": "Weight", "value": f"{w}%", "originalValue": w}} for n, w in attrs]}
    return '<input type="hidden" id="fund-sector-breakdown" value="' + json.dumps(doc).replace('"', "&#34;") + '"/>'


def xlsx(rows):
    """A minimal workbook with inline strings."""
    cells = []
    for i, r in enumerate(rows, 1):
        cs = "".join(f'<c r="{"ABCDEFGH"[j]}{i}" t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) else f'<c r="{"ABCDEFGH"[j]}{i}"><v>{v}</v></c>' for j, v in enumerate(r) if v is not None)
        cells.append(f'<row r="{i}">{cs}</row>')
    sheet = f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(cells)}</sheetData></worksheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


class Parsers(unittest.TestCase):
    def test_sector_breakdown(self):
        d = parse_sectors(page([("Information Technology", "34.43"), ("Financials", "12.68")]))
        self.assertEqual(d, {"as_of": "2026-12-08", "weights": {"Information Technology": "34.43", "Financials": "12.68"}})

    def test_non_gics_sector_refuses(self):
        with self.assertRaises(ValueError):
            parse_sectors(page([("Technology", "34.43")]))

    def test_missing_breakdown_refuses(self):
        with self.assertRaises(ValueError):
            parse_sectors("<html>no data</html>")

    def test_holdings_workbook(self):
        d = parse_holdings(xlsx([["Fund Name:", "SPY"], ["Holdings:", "As of 08-Dec-2026"], [],
                                 ["Name", "Ticker", "Identifier", "SEDOL", "Weight", "Sector"],
                                 ["APPLE INC", "AAPL", "x", "y", 8.238869, "-"], ["BERKSHIRE", "BRK.B", "x", "y", 1.5, "-"], ["CASH", "-", "x", "y", "-", "-"]]))
        self.assertEqual(d["as_of"], "2026-12-08")
        self.assertEqual(d["weights"], {"AAPL": 8.238869, "BRK.B": 1.5})

    def test_committed_file_is_gics_and_adds_up(self):
        p = ROOT / "data" / "source" / "benchmark-spy.json"
        if not p.exists():
            self.skipTest("no benchmark file")
        d = json.loads(p.read_text())
        self.assertLessEqual(set(d["sectors"]["weights"]), set(GICS))
        self.assertAlmostEqual(sum(float(v) for v in d["sectors"]["weights"].values()), 100, delta=1.0)


if __name__ == "__main__":
    unittest.main()
