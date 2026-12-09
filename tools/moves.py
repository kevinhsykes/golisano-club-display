"""Trade days: one announcement per day the club traded, built only from recorded rows.

For each trade date this groups the recorded buys and sales and works out

  headline        one sentence, at most ~20 words, no invented reasons
  before / after  shares and average cost of each symbol before and after the orders
  the money       proceeds, purchases, and what that left for cash
  realized        the gain or loss the sales locked in

`why` is an optional field a club member fills in later (a sentence of reasoning). It is None
until someone writes it; nothing here infers a reason.

Nothing is invented: every number comes from positions.json or tools/holdings.py.
"""
from decimal import Decimal, ROUND_HALF_UP

from holdings import transactions, trade_amount, realized_gains, dec
from lots import position_before_after


def q(x, places="0.01"):
    return str(dec(x).quantize(Decimal(places), ROUND_HALF_UP))


def short_name(symbol, name, kind=None):
    """A name a headline can use. Company names carry share-class suffixes the club does not say aloud."""
    if kind == "etf" or symbol == "SPY":
        return "the S&P 500 fund"
    out = name or symbol
    for suffix in (" Class A", " Class B", " Class C", " Class H"):
        if out.endswith(suffix):
            out = out[: -len(suffix)]
            break
    return out


def _join(items):
    """'A', 'A and B', 'A, B and C'."""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def headline(buys, sells, cash_delta):
    """One sentence about the day. Only names and the direction of the cash are used."""
    b = _join([b["short_name"] for b in buys])
    s = _join([s["short_name"] for s in sells])
    if buys and sells:
        line = f"Sold {s} to buy {b}"
    elif buys:
        line = f"Bought {b}"
    else:
        line = f"Sold {s}"
    if cash_delta is not None and abs(cash_delta) >= Decimal("0.01"):
        line += f", drawing ${q(abs(cash_delta), '1')} from cash" if cash_delta < 0 else f", leaving ${q(abs(cash_delta), '1')} in cash"
    return line + "."


def trade_days(positions, names=None, kinds=None):
    """One entry per trade date, newest first. See the module docstring for the fields."""
    names = names or {i["symbol"]: i["name"] for i in positions["instruments"]}
    kinds = kinds or {}
    trades = transactions(positions)
    gains = {r["id"]: r for r in realized_gains(positions)}
    cash_reports = {c["as_of_utc"][:10]: c for c in (positions.get("cash_reports") or [])}
    by_day = {}
    for t in trades:
        by_day.setdefault(t["trade_date"], []).append(t)

    days = []
    for day, rows in by_day.items():
        ts = max(t["executed_at_utc"] for t in rows)
        buys, sells = [], []
        for t in rows:
            sym = t["symbol"]
            before, after = position_before_after(positions, sym, t["executed_at_utc"])
            amount = trade_amount(t)
            base = {"symbol": sym, "name": names.get(sym, sym), "short_name": short_name(sym, names.get(sym, sym), kinds.get(sym)),
                    "trade_id": t.get("id"), "trade_date": t["trade_date"], "executed_at_utc": t["executed_at_utc"],
                    "time_note": t.get("time_note"), "price": t["price"], "shares": t["shares"],
                    "estimated": bool(t.get("estimated")), "price_note": t.get("price_note"),
                    "source": t.get("source"), "before": before, "after": after}
            if t["type"] == "buy":
                buys.append({**base, "amount": q(amount)})
            else:
                g = gains.get(t.get("id"))
                sells.append({**base, "proceeds": q(-amount),
                              "cost_removed": q(g["cost"]) if g else None,
                              "realized_gain": q(g["gain"]) if g else None,
                              "realized_pct": q(g["gain"] / g["cost"], "0.0001") if g and g["cost"] else None})
        proceeds = sum((dec(t["shares"]) * dec(t["price"]) for t in rows if t["type"] == "sell"), Decimal(0))
        purchases = sum((dec(t["shares"]) * dec(t["price"]) for t in rows if t["type"] == "buy"), Decimal(0))
        fees = sum((dec(t["fees"]) for t in rows if t.get("fees") is not None), Decimal(0))
        cash_delta = proceeds - purchases - fees
        realized = sum((dec(s["realized_gain"]) for s in sells if s["realized_gain"] is not None), Decimal(0))
        report = cash_reports.get(day)
        days.append({
            "trade_date": day, "executed_at_utc": ts,
            "time_note": next((t.get("time_note") for t in rows if t.get("time_note")), None),
            "headline": headline(buys, sells, cash_delta),
            "why": None,          # optional: a club member's sentence, added to positions.json later
            "buys": buys, "sells": sells,
            "proceeds": q(proceeds), "purchases": q(purchases), "fees": q(fees),
            "cash_delta": q(cash_delta),
            "realized_total": q(realized),
            "has_estimates": any(t.get("estimated") for t in rows),
            "cash_after": ({"balance": q(report["balance"]), "as_of_utc": report["as_of_utc"],
                            "source": report.get("source")} if report else None),
            "sources": [t.get("source") for t in rows if t.get("source")],
        })
    return sorted(days, key=lambda d: d["trade_date"], reverse=True)


def reallocation(day):
    """Split a day's sale proceeds across that day's purchases, pro rata by purchase size.

    This is an allocation of the same-day money, not a claim about which dollars went where:
    the club did not record a link between a sale and a purchase.
    """
    if not day["buys"] or not day["sells"]:
        return []
    total_buy = sum((dec(b["amount"]) for b in day["buys"]), Decimal(0))
    total_sell = sum((dec(s["proceeds"]) for s in day["sells"]), Decimal(0))
    if total_buy <= 0 or total_sell <= 0:
        return []
    pool = min(total_buy, total_sell)        # the money that actually moved between holdings
    rows = []
    for s in day["sells"]:
        for b in day["buys"]:
            amount = pool * (dec(s["proceeds"]) / total_sell) * (dec(b["amount"]) / total_buy)
            if amount < Decimal("0.005"):
                continue
            rows.append({"from_symbol": s["symbol"], "to_symbol": b["symbol"], "amount": q(amount),
                         "share_of_sale": q(dec(s["proceeds"]) / total_sell, "0.0001"),
                         "share_of_purchase": q(dec(b["amount"]) / total_buy, "0.0001")})
    return rows
