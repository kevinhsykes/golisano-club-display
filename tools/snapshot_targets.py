"""Save the analysts' consensus 12-month price target for each holding.

build.py compares the implied return with a CAPM expected return and records the pair as a
projection. The numbers come from Stock Analysis's forecast page, which republishes the
S&P Global consensus (average target, low, high, rating). ETFs have no analyst target.

Run:  python3 tools/snapshot_targets.py
"""
import datetime
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "source"
OUT = SRC / "analyst-targets.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
SOURCE = ("Stock Analysis forecast page (stockanalysis.com/stocks/<symbol>/forecast/), "
          "republishing the S&P Global analyst consensus: average 12-month price target, low, high and rating")
PAT = re.compile(r'consensus rating of "(?P<rating>[^"]+)" and an average price target of \$(?P<target>[\d,.]+)'
                 r'.*?the lowest is \$(?P<low>[\d,.]+).*?the highest is \$(?P<high>[\d,.]+)', re.S)


def fetch(symbol):
    url = f"https://stockanalysis.com/stocks/{symbol.lower().replace('/', '-')}/forecast/"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def parse(html):
    m = PAT.search(html)
    if not m:
        return None
    clean = lambda v: v.replace(",", "").rstrip(".")
    return {"target": clean(m["target"]), "low": clean(m["low"]), "high": clean(m["high"]), "rating": m["rating"]}


def main():
    positions = json.loads((SRC / "positions.json").read_text(encoding="utf-8"))
    symbols = [i["symbol"] for i in positions["instruments"]]
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    out = {"schema": "club-targets.v1", "as_of_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": SOURCE, "targets": {}, "notes": {}}
    for s in symbols:
        if s == "SPY":
            out["notes"][s] = "an index fund: no analyst price target"
            continue
        try:
            row = parse(fetch(s))
        except Exception as e:
            sys.exit(f"{s}: target fetch failed ({e}); nothing written")
        if row:
            out["targets"][s] = row
            print(f"{s}: target ${row['target']} ({row['rating']})")
        else:
            out["notes"][s] = "no consensus target published"
            print(f"{s}: no target")
        time.sleep(0.5)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
