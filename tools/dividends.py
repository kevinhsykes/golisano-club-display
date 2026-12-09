"""The club's dividends, built from public data because the club gets no statements.

For each holding, the shares held at the close of the day before each ex-dividend date, times
the per-share amount, is the dividend the club earned. data/source/dividends.json holds the
ex-dates, amounts and pay dates (tools/snapshot_dividends.py); this module turns them into
rows with a source and a pay date.

    from dividends import rows
    rows(positions, doc, today="2026-12-09")
"""
import datetime
from decimal import Decimal

from holdings import dec
from lots import held_on

SOURCE = "Stock Analysis dividend history (S&P Global data); shares held on the ex-date from the club's records"


def rows(positions, doc, today=None):
    """One row per symbol and ex-dividend date on which the club held shares.

    `status` is "paid" once the pay date has passed, "pending" between the ex-date and the pay
    date, and "upcoming" when the ex-date has not arrived. Only paid rows count in the total."""
    today = today or datetime.date.today().isoformat()
    out = []
    for sym, events in (doc.get("symbols") or {}).items():
        for ev in events:
            ex = ev.get("ex_date")
            if not ex or ex < "2026-09-22":
                continue
            shares = held_on(positions, ex).get(sym, Decimal(0))
            if shares <= 0:
                continue
            per = dec(ev["amount"])
            pay = ev.get("pay_date")
            out.append({
                "symbol": sym, "ex_date": ex, "pay_date": pay,
                "shares": shares, "per_share": per, "amount": shares * per,
                "status": ("paid" if pay and pay <= today else
                           "pending" if ex <= today else "upcoming"),
                "source": SOURCE,
            })
    out.sort(key=lambda r: (r["ex_date"], r["symbol"]))
    return out


def total(rows_):
    """Dividends actually paid so far."""
    return sum((r["amount"] for r in rows_ if r["status"] == "paid"), Decimal(0))


def declared(rows_):
    """Paid plus declared but not yet paid."""
    return sum((r["amount"] for r in rows_ if r["status"] != "upcoming"), Decimal(0))
