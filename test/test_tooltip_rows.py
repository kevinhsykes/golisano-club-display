"""Tooltip rows keep the swatch column, so the value never lands in the 14px swatch track.

Found by a local-model bug hunt (Dec 9): treemap tooltips printed "41.9%" over "weight" because
fillTip skipped the swatch cell for rows without a key while .ct-r always reserves the column.
"""
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"


class TooltipRows(unittest.TestCase):
    def test_every_row_gets_a_swatch_cell(self):
        js = (WEB / "charts.js").read_text(encoding="utf-8")
        body = js[js.index("export function fillTip"):js.index("export function placeTip")]
        self.assertNotRegex(body, r"if \(r\.key\)\s*\{[^}]*row\.append", "swatch cell must not depend on r.key")
        self.assertIn("'ct-k none'", body)

    def test_grid_still_reserves_three_columns(self):
        css = (WEB / "site.css").read_text(encoding="utf-8")
        m = re.search(r"\.ct-r \{[^}]*grid-template-columns:\s*([^;]+);", css)
        self.assertIsNotNone(m)
        self.assertEqual(len(re.sub(r"\([^)]*\)", "()", m.group(1)).split()), 3, "if the grid changes, revisit fillTip's cells")
        self.assertIn(".ct-k.none", css)


if __name__ == "__main__":
    unittest.main()
