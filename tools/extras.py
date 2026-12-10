"""Lots, dividends, trade-day "moves", sold-symbol watch and projections for build.py.

Every function returns plain dicts with Decimal values; build.py formats them and, for the public
payload, drops share counts, dollar amounts and exact ratios (build.py, "public payload").
"""
import datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from holdings import holdings_at, transactions, trade_amount, realized_gains, lots, watch_symbols, dec

ET = ZoneInfo("America/New_York")
CENT = Decimal("0.01")


def et_date(iso_utc):
    """The New York calendar date of an ISO UTC time."""
    return datetime.datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(ET).date().isoformat()


def et_open_utc(ymd):
    """09:30 ET on `ymd` as an ISO UTC string: holdings at this moment are the ones that own a dividend."""
    t = datetime.datetime.combine(datetime.date.fromisoformat(ymd), datetime.time(9, 30), ET)
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def short_date(ymd):
    """"Nov 16" (no platform-specific strftime flags, so it runs on Windows too)."""
    d = datetime.date.fromisoformat(ymd)
    return f"{d:%b} {d.day}"


# ---------- dividends ----------
def dividends_received(positions, events, today):
    """One row per dividend the club was owed: shares held at the start of the ex-date x amount per share,
    rounded to the cent per payment (how a brokerage credits it). `status` is "paid" when the pay date is
    on or before `today` (ET date), "owed" when it is later, "pay date unknown" when no source gave one."""
    out = []
    for e in events:
        if e["ex_date"] > today:
            continue      # not earned until the ex-date has passed
        held, _ = holdings_at(positions, et_open_utc(e["ex_date"]))
        n = held.get(e["symbol"], Decimal(0))
        if n <= 0:
            continue
        amt = (n * dec(e["amount_per_share"])).quantize(CENT, ROUND_HALF_UP)
        pay = e.get("pay_date")
        status = "pay date unknown" if not pay else "paid" if pay <= today else "owed"
        # D12: what the pages say. "Paid" is from public records, not a brokerage statement.
        status_text = (f"earned {short_date(e['ex_date'])}; " + (
            f"paid {short_date(pay)} per public records" if status == "paid" else
            f"pays {short_date(pay)} per public records" if status == "owed" else "pay date not found in public records"))
        out.append({"symbol": e["symbol"], "ex_date": e["ex_date"], "pay_date": pay,
                    "record_date": e.get("record_date"), "per_share": dec(e["amount_per_share"]),
                    "shares": n, "amount": amt, "status": status, "status_text": status_text, "source": e.get("source"),
                    "source_urls": e.get("source_urls", [])})
    return out


def dividends_through(divs, ts):
    """Dividends earned (ex-date passed) at or before ISO UTC `ts`."""
    return sum((d["amount"] for d in divs if et_open_utc(d["ex_date"]) <= ts), Decimal(0))


# ---------- moves: one block per trade day ----------
def moves_by_day(positions, names, cash_reports):
    """For each trade date: the trades, every symbol's position before and after (shares, average cost),
    realized results of sales, and where the money went. Newest day first."""
    trades = transactions(positions)
    days = sorted({t["trade_date"] for t in trades}, reverse=True)
    gains = {r["id"]: r for r in realized_gains(positions)}
    out = []
    for day in days:
        todays = [t for t in trades if t["trade_date"] == day]
        first, last = min(t["executed_at_utc"] for t in todays), max(t["executed_at_utc"] for t in todays)
        before_ts = (datetime.datetime.fromisoformat(first.replace("Z", "+00:00")) - datetime.timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        sh0, c0 = holdings_at(positions, before_ts)
        sh1, c1 = holdings_at(positions, last)
        L0, L1 = lots(positions, before_ts), lots(positions, last)
        lot_row = lambda l: {"id": l["id"], "date": l["date"], "price": l["price"].quantize(Decimal("1e-4"), ROUND_HALF_UP),
                       "shares": l["shares"], "remaining": l["remaining"], "cost_remaining": l["cost_remaining"].quantize(CENT, ROUND_HALF_UP),
                       "estimated": bool(l.get("estimated"))}
        legs = []
        for sym in dict.fromkeys(t["symbol"] for t in todays):
            ts = [t for t in todays if t["symbol"] == sym]
            b0, b1 = sh0.get(sym, Decimal(0)), sh1.get(sym, Decimal(0))
            buys = [t for t in ts if t["type"] == "buy"]
            sells = [t for t in ts if t["type"] == "sell"]
            kind = ("open" if b0 == 0 else "add") if buys and not sells else ("exit" if b1 == 0 else "trim") if sells and not buys else "mixed"
            leg = {"symbol": sym, "name": names.get(sym, sym), "kind": kind,
                   "shares_before": b0, "shares_after": b1,
                   "avg_before": (c0[sym] / b0).quantize(Decimal("1e-4"), ROUND_HALF_UP) if b0 else None,
                   "avg_after": (c1[sym] / b1).quantize(Decimal("1e-4"), ROUND_HALF_UP) if b1 else None,
                   "cost_before": c0.get(sym, Decimal(0)), "cost_after": c1.get(sym, Decimal(0)),
                   "trades": [{"id": t.get("id"), "type": t["type"], "shares": dec(t["shares"]), "price": dec(t["price"]),
                               "amount": abs(trade_amount(t)), "estimated": bool(t.get("estimated")),
                               "time_note": t.get("time_note"), "executed_at_utc": t["executed_at_utc"]} for t in ts],
                   "bought": sum((trade_amount(t) for t in buys), Decimal(0)),
                   "proceeds": sum((-trade_amount(t) for t in sells), Decimal(0)),
                   "realized": sum((gains[t["id"]]["gain"] for t in sells if t.get("id") in gains), Decimal(0)),
                   "cost_sold": sum((gains[t["id"]]["cost"] for t in sells if t.get("id") in gains), Decimal(0)),
                   "estimated": any(t.get("estimated") for t in ts),
                   # Each purchase (lot) before and after the day's trades: what the position was made of.
                   "lots_before": [lot_row(l) for l in L0.get(sym, []) if l["remaining"] > 0],
                   "lots_after": [lot_row(l) for l in L1.get(sym, []) if l["remaining"] > 0]}
            legs.append(leg)
        bought = sum((l["bought"] for l in legs), Decimal(0))
        proceeds = sum((l["proceeds"] for l in legs), Decimal(0))
        cash = [c for c in (cash_reports or []) if c["as_of_utc"][:10] == day]
        times = sorted({t.get("time_note") for t in todays if t.get("time_note")})
        out.append({"date": day, "first_utc": first, "last_utc": last, "time_note": times[0] if len(times) == 1 else None,
                    "legs": legs, "bought": bought, "proceeds": proceeds,
                    "from_cash": bought - proceeds,          # > 0: money that did not come from today's sales
                    "realized": sum((l["realized"] for l in legs), Decimal(0)),
                    "estimated": any(l["estimated"] for l in legs),
                    "cash_after": max(cash, key=lambda c: c["as_of_utc"]) if cash else None,
                    "cash": cash_story(max(cash, key=lambda c: c["as_of_utc"]) if cash else None, bought, sum((l["proceeds"] for l in legs), Decimal(0))),
                    "why": None})    # optional: a one-line reason the club may add later
    return out


def cash_story(report, bought, proceeds):
    """Cash before, spent and after a trade day, each marked as reported or worked out. Nothing is
    invented: `after` and `spent` come from the member's report; `before` is after + spent (reported
    figures only); `spent_est` is buys minus sale proceeds, which uses the estimated sale prices."""
    if not report:
        return None
    after = dec(report["balance"])
    out = {"after": after, "after_source": "reported", "spent_est": bought - proceeds,
           "as_of_utc": report["as_of_utc"], "time_note": report.get("time_note")}
    if report.get("spent_from_cash") is not None:
        out |= {"spent": dec(report["spent_from_cash"]), "spent_source": "reported",
                "spent_note": report.get("spent_note"), "before": after + dec(report["spent_from_cash"]),
                "before_source": "worked out: cash after + cash spent, both as reported"}
    return out


# ---------- sold symbols we keep pricing ----------
def watch_block(positions, names, quotes, now_utc):
    """Price after the exit for every symbol sold out in the last 90 days."""
    by = {q["symbol"]: q for q in quotes}
    out = []
    trades = transactions(positions)
    for sym in watch_symbols(positions, now_utc):
        sells = [t for t in trades if t["symbol"] == sym and t["type"] == "sell"]
        q = by.get(sym)
        out.append({"symbol": sym, "name": names.get(sym, sym), "exit_utc": sells[-1]["executed_at_utc"],
                    "exit_date": sells[-1]["trade_date"], "exit_price": dec(sells[-1]["price"]),
                    "estimated": bool(sells[-1].get("estimated")),
                    "price": dec(q["price"]) if q else None, "previous_close": dec(q["previous_close"]) if q else None,
                    "provider_update_at_utc": q["provider_update_at_utc"] if q else None})
    return out
