"""Tax lots: every buy is its own lot, the way Fidelity and Schwab show a position.

data/source/positions.json records the Sept 22 statement positions without purchase dates and
every later fill. A lot is therefore one of two things and nothing else:

  statement lot  one per opening position. `date_known` is False: the brokerage export did not
                 show purchase dates, so no date is invented. Shares and cost come from the
                 statement.
  buy lot        one per recorded buy: trade date, shares, price, fees.

A sell removes shares pro rata from the open lots of that symbol, which is the average-cost
method tools/holdings.py already uses, so the lot table and the portfolio math can never
disagree. With the club's books the two usual lot-selection rules (pro rata and FIFO) give the
same answer: the only partial sale (SPY on Nov 11) came out of a single statement lot.

Nothing here changes `opening_positions`, `transactions` or the aggregate figures in build.py.
"""
from decimal import Decimal, ROUND_HALF_UP

from holdings import STATEMENT_DATE, transactions, trade_amount, dec


def _q(x, places="0.000001"):
    return str(dec(x).quantize(Decimal(places), ROUND_HALF_UP))


def lots_at(positions, ts=None):
    """Open lots per symbol at `ts` (ISO UTC; None = now), oldest first.

    Returns {symbol: [lot, ...]} where a lot is
      {id, symbol, kind: "statement"|"buy", trade_date, date_known, acquired_at_utc,
       shares, price, fees, cost, source, trade_id}
    `cost` is what is left of the original cost after any pro-rata sale.
    """
    lots = {}
    for p in positions["opening_positions"]:
        s = p["symbol"]
        lots[s] = [{
            "id": f"{STATEMENT_DATE}-statement-{s}", "symbol": s, "kind": "statement",
            "trade_date": None, "date_known": False, "acquired_at_utc": f"{STATEMENT_DATE}T00:00:00Z",
            "shares": dec(p["shares"]), "price": dec(p["cost_basis"]) / dec(p["shares"]),
            "fees": None, "cost": dec(p["cost_basis"]),
            "source": "Sept 22, 2026 brokerage statement; purchase date not on record",
            "trade_id": None,
        }]
    for t in transactions(positions):
        if ts is not None and t["executed_at_utc"] > ts:
            break
        s, n = t["symbol"], dec(t["shares"])
        if t["type"] == "buy":
            amount = trade_amount(t)          # price x shares + fees
            lots.setdefault(s, []).append({
                "id": t.get("id") or f"{t['trade_date']}-buy-{s}", "symbol": s, "kind": "buy",
                "trade_date": t["trade_date"], "date_known": True, "acquired_at_utc": t["executed_at_utc"],
                "shares": n, "price": dec(t["price"]),
                "fees": dec(t["fees"]) if t.get("fees") is not None else None,
                "cost": amount, "source": t.get("source"), "trade_id": t.get("id"),
            })
            continue
        open_lots = [l for l in lots.get(s, []) if l["shares"] > 0]
        held = sum((l["shares"] for l in open_lots), Decimal(0))
        if n > held:
            raise ValueError(f"transaction {t.get('id')}: sells {n} {s} but only {held} are held")
        for l in open_lots:                    # pro rata, so the sum is the average-cost removal
            part = n * l["shares"] / held
            l["cost"] -= l["cost"] * part / l["shares"]
            l["shares"] -= part
    out = {}
    for s, ls in lots.items():
        keep = [l for l in ls if l["shares"] > 0]
        if keep:
            out[s] = keep
    return out


def sold_lots(positions, ts=None):
    """Every lot a sale closed or reduced, with the shares and original cost that sale removed.

    Returns a list of {sale_id, symbol, executed_at_utc, trade_date, shares_sold, cost_removed,
    proceeds, gain, estimated, lot_id, lot_kind, lot_trade_date, lot_date_known}.
    """
    events = []
    lots = {}
    for p in positions["opening_positions"]:
        s = p["symbol"]
        lots[s] = [{"id": f"{STATEMENT_DATE}-statement-{s}", "kind": "statement", "trade_date": None,
                    "date_known": False, "shares": dec(p["shares"]), "cost": dec(p["cost_basis"])}]
    for t in transactions(positions):
        if ts is not None and t["executed_at_utc"] > ts:
            break
        s, n = t["symbol"], dec(t["shares"])
        if t["type"] == "buy":
            lots.setdefault(s, []).append({"id": t.get("id") or f"{t['trade_date']}-buy-{s}", "kind": "buy",
                                           "trade_date": t["trade_date"], "date_known": True,
                                           "shares": n, "cost": trade_amount(t)})
            continue
        open_lots = [l for l in lots.get(s, []) if l["shares"] > 0]
        held = sum((l["shares"] for l in open_lots), Decimal(0))
        if n > held:
            raise ValueError(f"transaction {t.get('id')}: sells {n} {s} but only {held} are held")
        proceeds = -trade_amount(t)
        for l in open_lots:
            part = n * l["shares"] / held
            removed = l["cost"] * part / l["shares"]
            l["shares"] -= part
            l["cost"] -= removed
            events.append({"sale_id": t.get("id"), "symbol": s, "executed_at_utc": t["executed_at_utc"],
                           "trade_date": t["trade_date"], "shares_sold": part, "cost_removed": removed,
                           "proceeds": proceeds * part / n, "gain": proceeds * part / n - removed,
                           "estimated": bool(t.get("estimated")), "lot_id": l["id"], "lot_kind": l["kind"],
                           "lot_trade_date": l["trade_date"], "lot_date_known": l["date_known"]})
    return events


def position_before_after(positions, symbol, ts):
    """(shares, cost, avg_cost) for `symbol` just before `ts` and at `ts`, as strings.

    `ts` is a trade's executed_at_utc. The "before" figures are what the position looked like
    when that order was placed; "after" includes every trade at that instant.
    """
    def snap(at):
        shares, cost = _shares_cost(positions, symbol, at)
        if shares <= 0:
            return {"shares": "0", "cost": "0.00", "avg_cost": None}
        return {"shares": _q(shares), "cost": _q(cost, "0.01"),
                "avg_cost": _q(cost / shares)}
    return snap(ts_exclusive(ts)), snap(ts)


def ts_exclusive(ts):
    """One microsecond before `ts`, so `before` excludes trades at that instant."""
    import datetime
    d = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")) - datetime.timedelta(microseconds=1)
    return d.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _shares_cost(positions, symbol, ts):
    shares, cost = Decimal(0), Decimal(0)
    for p in positions["opening_positions"]:
        if p["symbol"] == symbol:
            shares, cost = dec(p["shares"]), dec(p["cost_basis"])
    for t in transactions(positions):
        if t["executed_at_utc"] > ts:
            break
        if t["symbol"] != symbol:
            continue
        n = dec(t["shares"])
        if t["type"] == "buy":
            shares += n
            cost += trade_amount(t)
        elif shares > 0:
            cost -= cost * n / shares
            shares -= n
    return shares, cost
