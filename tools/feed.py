"""web/feed.xml: an Atom feed with one entry per trade day, so members can follow trades in a feed reader.

Each entry says what was bought and sold and at what price, and links to the day's memo
(moves.html?d=YYYY-MM-DD). It never carries share counts, dollar amounts or cash, in either build:
a feed is copied and cached by readers, so it only holds what the public payload already shows.
"""
import datetime
from xml.sax.saxutils import escape

# Links are relative to the feed (Atom allows relative IRIs), so the feed keeps working when the site
# moves to the club organization (decisions O1, D11). Ids are tag URIs that never change with the address.
TAG = "tag:golisano-investment-club,2026:"
KIND = {"open": "Opened", "add": "Added to", "trim": "Trimmed", "exit": "Sold all of", "mixed": "Bought and sold"}


def entry_text(move):
    """One plain sentence per leg: "Sold all of RDDT at about $96.03." Prices only, never shares or dollars."""
    out = []
    for leg in move["legs"]:
        prices = ", ".join(("about " if t.get("estimated") else "") + f"${float(t['price']):,.2f}" for t in leg["trades"])
        out.append(f"{KIND.get(leg['kind'], leg['kind'])} {leg['symbol'].replace('/', '.')} ({leg['name']}) at {prices}.")
    return " ".join(out)


def title(move):
    sold = [l["symbol"].replace("/", ".") for l in move["legs"] if l["kind"] in ("exit", "trim")]
    bought = [l["symbol"].replace("/", ".") for l in move["legs"] if l["kind"] in ("open", "add")]
    d = datetime.date.fromisoformat(move["date"])
    parts = ([f"sold {', '.join(sold)}"] if sold else []) + ([f"bought {', '.join(bought)}"] if bought else [])
    return f"{d.strftime('%b')} {d.day}, {d.year}: " + ("; ".join(parts) or "trades")


def atom(moves, updated=None):
    """Atom 1.0 XML for `moves` (build.py's moves list, newest first)."""
    updated = updated or (max((m["last_utc"] for m in moves), default="2026-09-22T13:45:00Z"))
    items = []
    for m in moves:
        url = f"moves.html?d={m['date']}"
        # D4: the club gets no exact fills, so an estimate stays the record.
        est = " Some prices are market-price estimates at the time of the trade." if m.get("estimated") else ""
        items.append(f"""  <entry>
    <id>{TAG}trade-day/{escape(m['date'])}</id>
    <title>{escape(title(m))}</title>
    <link rel="alternate" type="text/html" href="{escape(url)}"/>
    <updated>{escape(m['last_utc'])}</updated>
    <published>{escape(m['first_utc'])}</published>
    <summary type="text">{escape(entry_text(m) + est)}</summary>
  </entry>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <id>{TAG}trade-days</id>
  <title>Golisano Investment Club: trade days</title>
  <subtitle>Every trade day of the club's portfolio, with a link to its memo. Educational display, not investment advice.</subtitle>
  <link rel="self" type="application/atom+xml" href="feed.xml"/>
  <link rel="alternate" type="text/html" href="trades.html"/>
  <updated>{escape(updated)}</updated>
  <author><name>Golisano Institute Investment Club</name></author>
{chr(10).join(items)}
</feed>
"""
