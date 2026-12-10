"""A daily portfolio series since the Sept 22 statement, rebuilt from saved daily closes.

The saved snapshots in historical-quotes.json are irregular (a few intraday points, a gap in early
October). Risk numbers (drawdown, volatility) and per-holding attribution need one point per trading
day, so this module values the holdings held at each day's close with that day's close from
web/data/history/<SYMBOL>.json:

    value_d   = sum over symbols of shares held at the close of d x close_d
    flow_d    = net money moved by trades after the previous point, up to the close of d
    r_d       = value_d / (value_{d-1} + flow_d) - 1          (flows count at the start of the day,
                                                                the same rule build.py uses)
    pnl_s,d   = held_s,d x close_s,d - held_s,d-1 x close_s,d-1 - flow_s,d
    contrib_s,d = pnl_s,d / (value_{d-1} + flow_d)             (sums to r_d over symbols, exactly)

Dividends count on their ex-date (the shares held at the start of that day earned them), as in
build.py's twr_total. The first point is the statement itself (9:45 AM ET, Sept 22) valued at the
statement's market values, so every later day is a return on something on record.

Nothing here is a new fact: shares come from positions.json (statement + recorded trades), prices
from the saved closes, dividends from dividends.json. A held symbol with no close on a trading day
keeps its previous close for that day and the day is listed in `filled`.
"""
import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from holdings import holdings_at, transactions, trade_amount, symbols_ever, dec

ET = ZoneInfo("America/New_York")


def close_utc(ymd, calendar):
    """The regular close of `ymd` (16:00 ET, or the early close) as an ISO UTC string."""
    hhmm = ((calendar or {}).get("early_closes") or {}).get(ymd, "16:00")
    t = datetime.datetime.combine(datetime.date.fromisoformat(ymd), datetime.time.fromisoformat(hhmm), ET)
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def daily_series(positions, closes, calendar, statement_values, divs, start="2026-09-22", start_utc="2026-09-22T13:45:00Z"):
    """closes: {symbol: {ymd: close}}; statement_values: {symbol: market value at the statement};
    divs: rows from extras.dividends_received (symbol, ex_date, amount).
    Returns {dates, ts, value, flow, ret, twr, twr_total, contrib: {sym: [...]}, div_contrib: {sym: [...]},
    weight: {sym: [...]}, held: {sym: [...]}, filled: [(ymd, sym)]} with Decimal values; index 0 is the
    statement. None when a symbol held on some day has no saved closes at all."""
    syms = symbols_ever(positions)
    market = closes.get("SPY") or {}
    days = sorted(d for d in market if d >= start)
    trades = transactions(positions)
    ts = [start_utc] + [close_utc(d, calendar) for d in days]
    dates = [start] + days
    held0, _ = holdings_at(positions, start_utc)
    out = {s: [] for s in syms}
    value, flow, ret, twr, twr_t = [], [], [], [], []
    contrib = {s: [] for s in syms}
    dcontrib = {s: [] for s in syms}
    weight = {s: [] for s in syms}
    filled = []
    last_px = {}
    prev_pos = {s: Decimal(0) for s in syms}
    chain, chain_t = Decimal(1), Decimal(1)
    for i, (d, t) in enumerate(zip(dates, ts)):
        held, _ = holdings_at(positions, t)
        pos = {}
        for s in syms:
            n = held.get(s, Decimal(0))
            if i == 0:
                pos[s] = dec(statement_values[s]) if s in held0 else Decimal(0)
                continue
            c = (closes.get(s) or {}).get(d)
            if c is not None:
                last_px[s] = dec(c)
            elif n > 0:
                if s not in last_px:
                    # fall back to the newest close before d, if the file has one
                    before = sorted(k for k in (closes.get(s) or {}) if k < d)
                    if not before:
                        return None
                    last_px[s] = dec(closes[s][before[-1]])
                filled.append((d, s))
            pos[s] = n * last_px[s] if n > 0 else Decimal(0)
        v = sum(pos.values(), Decimal(0))
        t_prev = ts[i - 1] if i else None
        sym_flow = {s: Decimal(0) for s in syms}
        if i:
            for tr in trades:
                if t_prev < tr["executed_at_utc"] <= t:
                    sym_flow[tr["symbol"]] += trade_amount(tr)
        f = sum(sym_flow.values(), Decimal(0))
        day_div = {s: Decimal(0) for s in syms}
        if i:
            from extras import et_open_utc
            for x in divs:
                if t_prev < et_open_utc(x["ex_date"]) <= t:
                    day_div[x["symbol"]] += dec(x["amount"])
        base = (value[-1] + f) if i else None
        r = (v / base - 1) if i else Decimal(0)
        rt = ((v + sum(day_div.values(), Decimal(0))) / base - 1) if i else Decimal(0)
        chain *= 1 + r
        chain_t *= 1 + rt
        for s in syms:
            contrib[s].append((pos[s] - prev_pos[s] - sym_flow[s]) / base if i else Decimal(0))
            dcontrib[s].append(day_div[s] / base if i else Decimal(0))
            weight[s].append(pos[s] / v if v else Decimal(0))
            out[s].append(held.get(s, Decimal(0)))
        value.append(v)
        flow.append(f)
        ret.append(r)
        twr.append(chain - 1)
        twr_t.append(chain_t - 1)
        prev_pos = pos
    return {"dates": dates, "ts": ts, "value": value, "flow": flow, "ret": ret, "twr": twr, "twr_total": twr_t,
            "contrib": contrib, "div_contrib": dcontrib, "weight": weight, "held": out, "filled": filled}
