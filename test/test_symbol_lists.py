"""The two hand-kept symbol lists match the holdings: python3 -m unittest discover -s test -p 'test_*.py'

web/board.html (TradingView board) and worker/index.js (licensed-feed Worker) each keep their own
SYMBOLS list. A trade that adds or closes a position must change both lists, or the board and the
Worker show the wrong stocks. Holdings come from data/source/positions.json through tools/holdings.py,
the same way build.py reads them.
"""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import current_symbols  # noqa: E402

POSITIONS = json.loads((ROOT / "data" / "source" / "positions.json").read_text(encoding="utf-8"))


def js_array(path, start):
    """The text between `start` and the closing `];` of that array."""
    text = path.read_text(encoding="utf-8")
    m = re.search(re.escape(start) + r"(.*?)\];", text, re.S)
    if not m:
        raise AssertionError(f"{path.relative_to(ROOT)}: cannot find '{start}'")
    return m.group(1)


def difference(name, listed, expected, how_to_fix):
    missing, extra = sorted(expected - listed), sorted(listed - expected)
    parts = []
    if missing:
        parts.append(f"{name} is missing current holdings {missing}")
    if extra:
        parts.append(f"{name} lists symbols the club no longer holds {extra}")
    return "; ".join(parts) + (f". {how_to_fix}" if parts else "")


class SymbolLists(unittest.TestCase):
    def setUp(self):
        self.held = set(current_symbols(POSITIONS))
        tv = {i["symbol"]: i.get("tv_symbol") for i in POSITIONS["instruments"]}
        self.tv_held = {tv.get(s) or f"(no tv_symbol for {s})" for s in self.held}

    def test_worker_symbols_match_holdings(self):
        listed = set(re.findall(r"'([^']+)'", js_array(ROOT / "worker" / "index.js", "export const SYMBOLS = [")))
        msg = difference("worker/index.js SYMBOLS", listed, self.held,
                         "Use the symbol exactly as in data/source/positions.json (for example 'BRK/B').")
        self.assertEqual(listed, self.held, msg)

    def test_board_symbols_match_holdings(self):
        # Each entry is ['EXCHANGE:TICKER', 'Display name']; compare the TradingView names (tv_symbol).
        entries = re.findall(r"\[\s*'([^']+)'\s*,\s*'[^']*'\s*\]", js_array(ROOT / "web" / "board.html", "const SYMBOLS = ["))
        listed = set(entries)
        msg = difference("web/board.html SYMBOLS", listed, self.tv_held,
                         "Use the instrument's tv_symbol from data/source/positions.json (for example 'NYSE:BRK.B').")
        self.assertEqual(listed, self.tv_held, msg)
        self.assertEqual(len(entries), len(listed), "web/board.html SYMBOLS lists a symbol twice")


if __name__ == "__main__":
    unittest.main()
