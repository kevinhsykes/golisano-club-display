"""Tax lots: every buy is its own lot, the way Fidelity and Schwab show a position.

The Sept 22 statement positions are one lot each with an unknown purchase date. The statement
says every position was held under a year on 2026-09-22, so each was bought after 2025-09-22,
but no exact date is on record and none is invented here.

A sale removes shares at average cost, so it reduces every remaining lot in the same
proportion. That keeps the lots' total cost equal to the average-cost basis build.py reports.

    from lots import lots_at
    lots_at(positions)            # {symbol: [lot, ...]} for what is held now
    lots_at(positions, ts)        # ... at an ISO UTC moment
"""
import datetime
from decimal import Decimal

from holdings import dec, holdings_at, transactions

STATEMENT_SOURCE = "Sept 22, 2026 statement; purchase date not on record"


def _statement_lots(positions):
    out = {}
    for p in positions["opening_positions"]:
        shares = dec(p["shares"])
        cost = dec(p["cost_basis"])
        out[p["symbol"]] = [{"date": None, "shares": shares, "cost": cost,
                             "price": (cost / shares) if shares else Decimal(0),
                             "kind": "statement", "id": None, "source": STATEMENT_SOURCE}]
    return out


def lots_at(positions, ts=None):
    """{symbol: [lot, ...]} for shares still held at `ts` (None = now), oldest lot first."""
    lots = _statement_lots(positions)
    for t in transactions(positions):
        if ts is not None and t["executed_at_utc"] > ts:
            break
        sym, n = t["symbol"], dec(t["shares"])
        if t["type"] == "buy":
            fees = dec(t["fees"]) if t.get("fees") is not None else Decimal(0)
            lots.setdefault(sym, []).append({
                "date": t["trade_date"], "shares": n, "cost": n * dec(t["price"]) + fees,
                "price": dec(t["price"]), "kind": "buy", "id": t.get("id"),
                "source": t.get("source") or "recorded trade",
                "estimated": bool(t.get("estimated")),
            })
            continue
        held = sum((lot["shares"] for lot in lots.get(sym, [])), Decimal(0))
        if held <= 0:
            continue
        keep = (held - n) / held
        for lot in lots.get(sym, []):
            lot["shares"] = lot["shares"] * keep
            lot["cost"] = lot["cost"] * keep
    return {s: [lot for lot in ls if lot["shares"] > 0] for s, ls in lots.items()
            if any(lot["shares"] > 0 for lot in ls)}


def summary(lots):
    """(shares, cost, average cost) for one symbol's lots."""
    shares = sum((lot["shares"] for lot in lots), Decimal(0))
    cost = sum((lot["cost"] for lot in lots), Decimal(0))
    return shares, cost, (cost / shares if shares else Decimal(0))


def first_buy(lots):
    """The oldest lot with a known date, or None when every lot is the statement's."""
    dated = [lot for lot in lots if lot["date"]]
    return min(dated, key=lambda lot: lot["date"]) if dated else None


def held_on(positions, ymd):
    """Shares held at the close of the day before `ymd`: who receives a dividend with that ex-date."""
    day = datetime.date.fromisoformat(ymd) - datetime.timedelta(days=1)
    shares, _ = holdings_at(positions, f"{day.isoformat()}T23:59:59Z")
    return shares
