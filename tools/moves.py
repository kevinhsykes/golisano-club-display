"""The "Latest moves" announcement: one trade day, in one sentence and one screen.

build.py calls this for the newest trade date. It answers, in order: what happened (headline),
what was added and what was sold (with the average cost before and after), what the sales
realized, and how the money moved. The "why" line is optional and comes from
data/source/moves-notes.json when the club writes one.
"""
import datetime
from decimal import Decimal

from holdings import dec, trade_amount
from lots import lots_at, summary

MAX_WORDS = 20


def _names(positions):
    return {i["symbol"]: i["name"] for i in positions["instruments"]}


def _short(name):
    """A name that reads well in a sentence: drop the class suffix and the corporate tail."""
    for tail in (" Class A", " Class B", " Class C", " Inc.", " Inc", " Corporation", " Corp.", " Platforms"):
        name = name.replace(tail, "")
    return name


def _join(items):
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def headline(ymd, adds, sells, names):
    """One sentence, at most MAX_WORDS words, that says what the club did that day."""
    d = datetime.date.fromisoformat(ymd)
    day = f"{d.strftime('%b')} {d.day}"
    added = [_short(names.get(a["symbol"], a["symbol"])) for a in adds]
    sold_all = [_short(names.get(s["symbol"], s["symbol"])) for s in sells if s["all"]]
    sold_part = [_short(names.get(s["symbol"], s["symbol"])) for s in sells if not s["all"]]
    parts = []
    if added:
        parts.append(f"added to {_join(added)}")
    if sold_all:
        parts.append(f"sold all of {_join(sold_all)}")
    if sold_part:
        parts.append(f"sold part of {_join(sold_part)}")
    if not parts:
        return f"{day}: no trades"
    sentence = f"{day}: we " + ", and ".join(parts)
    words = sentence.split()
    if len(words) > MAX_WORDS:                     # keep the sentence inside the 15-second read
        sentence = " ".join(words[:MAX_WORDS - 1]) + "…"
    return sentence


def build(positions, trades, quotes, exits, cash, site, notes=None):
    """The newest trade day as a payload block, or None when no trade is recorded."""
    if not trades:
        return None
    names = _names(positions)
    ymd = max(t["trade_date"] for t in trades)
    day = [t for t in trades if t["trade_date"] == ymd]
    price = {q["symbol"]: dec(q["price"]) for q in quotes}
    after = lots_at(positions)
    # Holdings just before the day's first trade: step back one second so that trade is not in it.
    first = min(t["executed_at_utc"] for t in day)
    before = lots_at(positions, (datetime.datetime.fromisoformat(first.replace("Z", "+00:00"))
                                 - datetime.timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    adds, sells = [], []
    for t in sorted(day, key=lambda t: (t["type"] != "buy", t["symbol"])):
        sym = t["symbol"]
        if t["type"] == "buy":
            b_sh, b_cost, b_avg = summary(before.get(sym, []))
            a_sh, a_cost, a_avg = summary(after.get(sym, []))
            adds.append({
                "symbol": sym, "name": names.get(sym, sym),
                "before": {"shares": str(b_sh), "avg_cost": str(b_avg.quantize(Decimal("0.01")))},
                "bought": {"shares": t["shares"], "price": t["price"], "estimated": bool(t.get("estimated"))},
                "after": {"shares": str(a_sh), "avg_cost": str(a_avg.quantize(Decimal("0.01")))},
                "since_buy": (str((price[sym] / dec(t["price"]) - 1).quantize(Decimal("1e-6")))
                              if sym in price else None),
            })
        else:
            b_sh, b_cost, b_avg = summary(before.get(sym, []))
            sold = dec(t["shares"])
            proceeds = -trade_amount(t)
            removed = b_cost * sold / b_sh if b_sh else Decimal(0)
            sells.append({
                "symbol": sym, "name": names.get(sym, sym),
                "shares": t["shares"], "price": t["price"], "estimated": bool(t.get("estimated")),
                "avg_cost": str(b_avg.quantize(Decimal("0.01"))),
                "realized": str((proceeds - removed).quantize(Decimal("0.01"))),
                "all": sold >= b_sh,
                "since_exit": next((e["since_exit"] for e in exits if e["symbol"] == sym), None),
            })

    from_sales = sum((-trade_amount(t) for t in day if t["type"] == "sell"), Decimal(0))
    into_buys = sum((trade_amount(t) for t in day if t["type"] == "buy"), Decimal(0))
    from_cash = into_buys - from_sales
    times = sorted({t.get("time_note") for t in day if t.get("time_note")})
    sub = f"{len(day)} trade{'s' if len(day) != 1 else ''}"
    if times:
        sub += f" at {times[0]}"
    if from_sales > 0 and into_buys > 0:
        sub += (f" · funded by the sale{'s' if len(sells) != 1 else ''} plus "
                f"${from_cash:,.2f} of cash" if from_cash > 0 else " · funded by the sales")
    memo = f"moves.html?d={ymd}"
    return {
        "date": ymd,
        "headline": headline(ymd, adds, sells, names),
        "sub": sub,
        "adds": adds,
        "sells": sells,
        "money": {
            "from_sales": str(from_sales.quantize(Decimal("0.01"))),
            "from_cash": str(from_cash.quantize(Decimal("0.01"))),
            "into_buys": str(into_buys.quantize(Decimal("0.01"))),
            "cash_after": cash["balance"] if cash else None,
            "cash_as_of": cash["as_of_utc"] if cash else None,
        },
        "why": (notes or {}).get(ymd, {}).get("why"),
        "memo": memo,
        "memo_url": site.rstrip("/") + "/" + memo,
        "qr": "data/qr-moves.svg",
        "trades": [{"id": t.get("id"), "type": t["type"], "symbol": t["symbol"],
                    "shares": t["shares"], "price": t["price"], "estimated": bool(t.get("estimated"))}
                   for t in day],
    }
