"""Build web/data/portfolio.json for the TV and Canvas views.

Inputs live in data/source/ (copied from the KPC personal-portfolio repo):
  positions.json, statement-20260922.csv, quotes-current.json,
  historical-quotes.json, instrument-profiles.json, xnys-calendar.json

positions.json keeps the Sept 22 statement in `opening_positions` (checked against the CSV)
and records every later trade in `transactions` (see tools/holdings.py). Each history point
is valued with the holdings held at that moment, so a new buy never changes past points, and
the return since the statement is time-weighted: the money a trade moves is not gain.

A finished session is valued at Yahoo's official daily close (web/data/history, after the closing
auction) for every holding and for SPY, in `history` and `daily` alike (decision D15). The saved
quote snapshots value only the session still in progress, and stand in for a finished session only
until its official close is published (tools/risk.py load_closes: fetched at least 15 minutes after
the close).

Run:  python build.py            -> web/data/portfolio.json, full (dollar amounts included)
      python build.py --public --out web/data/portfolio.public.json
                                 -> percent-only payload, approximate (see public_view)

The public payload omits the data itself; hiding numbers with CSS is not enough
for a page anyone can open. Exact percentages are not enough either: exact weights or an
exact return series let anyone with public prices solve for the share counts. So every
number in the public payload is computed from coarse figures fixed once per holdings
period (weights to WEIGHT_STEPS, gains to the steps below) and public prices.
"""
import csv, subprocess, datetime
import json
import re
import os
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import holdings_at, transactions, trade_amount, flows_between, realized_gains  # noqa: E402
import risk  # noqa: E402
import extras  # noqa: E402
import scorecard  # noqa: E402
import daily as daily_mod  # noqa: E402
import feed  # noqa: E402
from holdings import symbols_ever  # noqa: E402
from holdings import lots as lots_of, avg_cost_steps  # noqa: E402
SRC = ROOT / "data" / "source"
HISTORY = ROOT / "web" / "data" / "history"
OUT = ROOT / "web" / "data" / "portfolio.json"

# Sept 29 composite value recorded by the earlier dashboard (after-hours last trades,
# unchanged statement shares). Its per-symbol quotes are not in data/source.
SEPT29 = {"date": "2026-09-29", "as_of_utc": "2026-09-29T23:59:51Z", "value": "107591.94", "spy": "764.20",
          "kind": "after-hours composite",
          "note": "Sum of statement shares x Sept 29 after-hours last trades"}


def dec(x):
    return Decimal(str(x))


def money(x):
    return str(dec(x).quantize(Decimal("0.01"), ROUND_HALF_UP))


def load(name):
    return json.loads((SRC / name).read_text(encoding="utf-8"))


def snapshot_value(shares, quotes, when=""):
    by = {q["symbol"]: q for q in quotes}
    missing = [s for s in shares if s not in by]
    if missing:
        raise SystemExit(f"snapshot {when} missing symbols held then: {missing}")
    return sum(shares[s] * dec(by[s]["price"]) for s in shares)


# ---------- public (percent-only) payload ----------
# Smallest weight step w such that (portfolio value x w) >= the highest share price held. Then at
# the true value every holding's weight band [w - step/2, w + step/2] spans at least one whole
# share, so whole-number share counts cannot single out the portfolio value, and without the value
# the weights give no share count. The step is chosen once per holdings period (see public_view).
WEIGHT_STEPS = [Decimal("0.005"), Decimal("0.01"), Decimal("0.02"), Decimal("0.05"), Decimal("0.1")]
HOLDING_GAIN_STEP = Decimal("0.01")     # each holding's gain vs cost at the reference prices
PORTFOLIO_STEP = Decimal("0.001")       # portfolio-level gain and return at the reference prices


def step_round(x, step):
    return (x / step).to_integral_value(ROUND_HALF_UP) * step


def weight_step(value, prices):
    top = max(prices)
    return next((s for s in WEIGHT_STEPS if value * s >= top), WEIGHT_STEPS[-1])


def public_view(positions, history, trades):
    """Coarse figures per holdings period, and model values for every saved point.

    A holdings period starts at the statement or at a trade time. Its reference prices are the prices
    of the last saved point before the trade, and the trade price for a symbol bought at that moment.
    No saved point is ever added before a recorded trade (build.py refuses a trade newer than the newest
    quote), but a closing point is final only once every holding's official close has settled (decision
    D15): until then a saved snapshot stands in (build.py logs each one), and when the official close
    arrives that point's prices and value change once, and with them the reference figures and the
    time-weighted chain of every later period. The official close settles at 4:15 PM, normally long
    before the next trade; only a history refresh that keeps failing can leave a stand-in before a
    trade. Apart from that one change, the reference figures are fixed. At those prices, and only there,
    the true figures are rounded: each weight (to the period's step), each holding's gain vs cost
    (HOLDING_GAIN_STEP), and the portfolio's gain vs net money put in, the stock picks' gain and the
    time-weighted return (PORTFOLIO_STEP). Every other number is the model: the rounded weights,
    moved by public prices since the reference prices. So the 15-minute rebuilds publish the same
    coarse figures again and again, and saved points add nothing that the rounded weights and
    public prices do not already give: there is nothing to average or solve for the share counts.
    Returns (periods, points): periods[k] = reference figures, points = {as_of_utc: model fields}."""
    times = sorted({t["executed_at_utc"] for t in trades})
    period_of = lambda ts: sum(1 for x in times if x <= ts)
    periods = {}
    for k, start in enumerate([None] + times):
        if start is None:
            before = history[0]                                    # the statement: its own prices
            held, cost = holdings_at(positions, before["as_of_utc"])
            flow = Decimal(0)
        else:
            before = [pt for pt in history if pt["as_of_utc"] < start and pt.get("_prices")][-1]
            held, cost = holdings_at(positions, start)
            flow = flows_between(positions, before["as_of_utc"], start)
        buys = {t["symbol"]: dec(t["price"]) for t in trades if t["executed_at_utc"] == start and t["type"] == "buy"}
        prices = {s: before["_prices"].get(s) or buys.get(s) for s in held}
        if not all(prices.values()):
            raise SystemExit(f"public payload: no reference price for {[s for s, x in prices.items() if not x]} at {start}")
        sold = realized_gains(positions, start or before["as_of_utc"])
        net = sum(cost.values()) - sum((r["gain"] for r in sold), Decimal(0))     # cost - realized gain
        vals = {s: held[s] * prices[s] for s in held}
        value = sum(vals.values())
        step = weight_step(value, list(prices.values()))
        spy = "SPY" in held and len(held) > 1
        twr = (1 + dec(before["twr"])) * value / (before["value"] + flow) - 1 if start else Decimal(0)
        periods[k] = {"start_utc": start, "prices_as_of_utc": before["as_of_utc"], "weight_step": step,
                      "weights": {s: max(step, step_round(vals[s] / value, step)) for s in held},
                      "prices": prices,
                      "holding_gain": {s: step_round(vals[s] / cost[s] - 1, HOLDING_GAIN_STEP) for s in held},
                      "gain": step_round(value / net - 1, PORTFOLIO_STEP),
                      "picks_gain": step_round((value - vals["SPY"]) / (sum(cost.values()) - cost["SPY"]) - 1, PORTFOLIO_STEP)
                      if spy else None,
                      "twr": step_round(twr, PORTFOLIO_STEP)}
    q = lambda x: str(x.quantize(Decimal("1e-8"), ROUND_HALF_UP))
    points = {}
    for pt in history:
        ref, prices = periods[period_of(pt["as_of_utc"])], pt.get("_prices") or {}
        w = ref["weights"]
        if not set(w) <= set(prices):
            continue                     # no price for every holding (the Sept 29 composite): left out
        move = lambda syms: sum(w[s] * prices[s] / ref["prices"][s] for s in syms) / sum(w[s] for s in syms)
        m = move(w)
        out = {"twr": q((1 + ref["twr"]) * m - 1), "gain": q((1 + ref["gain"]) * m - 1)}
        if ref["picks_gain"] is not None:
            out["picks_gain"] = q((1 + ref["picks_gain"]) * move([s for s in w if s != "SPY"]) - 1)
            out["spy_gain"] = q((1 + ref["holding_gain"]["SPY"]) * prices["SPY"] / ref["prices"]["SPY"] - 1)
        points[pt["as_of_utc"]] = out
    return periods, points


def write_version(out_dir):
    """web/version.json: the deployed build id. Pages poll it every minute and reload when it changes,
    so an improvement pushed to main reaches a TV that only holds the URL within about a minute."""
    try:
        build = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        build = "unknown"
    built = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (out_dir / "version.json").write_text(json.dumps({"build": build, "built_at_utc": built}) + "\n", encoding="utf-8")


def scorecard_block(history, records, spy_divs):
    """The club's actual return since the baseline projection against the pace of its two forecasts.
    Weights come from the start of each period between saved points (no look-ahead); a point without
    per-symbol prices (the Sept 29 composite) keeps the previous weights."""
    base = next((r for r in records if r.get("kind") == "baseline"), None)
    if not base:
        return None
    an = {h["symbol"]: h["implied_return"] for h in base["holdings"]}
    cp = {h["symbol"]: h["capm_return"] for h in base["holdings"]}
    pts = [pt for pt in history if pt["as_of_utc"] >= base["as_of_utc"]]
    spy0 = dec(pts[0]["spy"])
    periods, w = [], pts[0].get("_w")
    for a, b in zip(pts, pts[1:]):
        w = a.get("_w") or w
        days = (datetime.datetime.fromisoformat(b["as_of_utc"].replace("Z", "+00:00")) -
                datetime.datetime.fromisoformat(a["as_of_utc"].replace("Z", "+00:00"))).total_seconds() / 86400
        periods.append((days, w))
    a_chain = scorecard.chain([(d, ww, an) for d, ww in periods])
    c_chain = scorecard.chain([(d, ww, cp) for d, ww in periods])
    r6 = lambda x: None if x is None else round(float(x), 6)
    out = [{"t": pts[0]["as_of_utc"], "actual": 0.0, "spy": 0.0, "analyst": 0.0, "capm": 0.0,
            "analyst_coverage": r6(sum(float(v) for s, v in pts[0]["_w"].items() if an.get(s) is not None))}]
    for pt, (ac, acov), (cc, _) in zip(pts[1:], a_chain, c_chain):
        sd = sum((d["per_share"] for d in spy_divs if extras.et_open_utc(d["ex_date"]) <= pt["as_of_utc"]), Decimal(0))
        out.append({"t": pt["as_of_utc"], "actual": r6(pt["twr_total"]),
                    "spy": r6((dec(pt["spy"]) + sd) / spy0 - 1) if pt.get("spy") else None,
                    "analyst": r6(ac), "capm": r6(cc), "analyst_coverage": r6(acov)})
    return {"baseline_date": base["date"], "as_of_utc": base["as_of_utc"],
            "risk_free": base["risk_free"], "market_premium": base["market_premium"],
            "method": scorecard.__doc__.strip(), "points": out}


def official_closes(symbols, calendar):
    """{symbol: {ymd: close}}: Yahoo's official daily closes (chart API, web/data/history), finished
    sessions only. risk.load_closes keeps a session's bar only when the file was fetched at least
    15 minutes after that session's close, after the closing auction (decision D15)."""
    closes = {}
    for sym in sorted(set(symbols) | {risk.MARKET}):
        try:
            pts = risk.load_closes(HISTORY, sym, calendar)
        except Exception as e:
            print(f"closes {sym}: history unreadable ({type(e).__name__}: {e})", file=sys.stderr)
            pts = None
        closes[sym] = {d.isoformat(): c for d, c in (pts or [])}
    return closes


def close_price(c):
    """An official close as a Decimal written like the quotes: at least two decimals ("563.40", not "563.4").
    Padding only: a close with more decimals keeps them, so no value changes."""
    px = Decimal(str(c))
    return px.quantize(Decimal("0.01")) if px.as_tuple().exponent > -2 else px


def settled_dates(sym, calendar):
    """The dates of `sym`'s finished closes in web/data/history (risk.load_closes: a provisional newest bar is
    not one), or an empty set."""
    try:
        return {d.isoformat() for d, _ in risk.load_closes(HISTORY, sym, calendar) or []}
    except Exception:
        return set()


def settle_quotes(quotes, official, calendar):
    """The current quotes with a finished session's official close in place of the saved price (D15).

    Use the previous trading session's official close even during the day. The provider's
    previous_close can be rounded or reduced by an ex-dividend payment. Keep it only when
    that session's close is missing. Advance a stale quote to the finished session only
    with both official closes, so its price and day change refer to the same session."""
    if not quotes:
        return []
    newest = max(q["provider_update_at_utc"] for q in quotes)
    day = extras.et_date(newest)
    close = daily_mod.close_utc(day, calendar)
    before = datetime.date.fromisoformat(day) - datetime.timedelta(days=1)
    while before.weekday() >= 5 or before.isoformat() in calendar["weekday_holidays"]:
        before -= datetime.timedelta(days=1)
    out = []
    for original in quotes:
        q = dict(original)
        closes = official.get(q["symbol"]) or {}
        prev = closes.get(before.isoformat())
        current = closes.get(day) if newest >= close else None
        if extras.et_date(q["provider_update_at_utc"]) == day:
            if prev is not None:
                q["previous_close"] = str(close_price(prev))
            if current is not None:
                q["price"] = str(close_price(current))
        elif current is not None and prev is not None:
            q.update(price=str(close_price(current)), previous_close=str(close_price(prev)),
                     provider_update_at_utc=close)
        out.append(q)
    return out


def daily_block(positions, statement, calendar, divs, snaps=(), official=None):
    """The daily series (tools/daily.py) formatted for the full payload. The public payload has none:
    exact daily weights and returns give the share counts back (see public_view).

    One price per close (decision D15): a finished session is valued at Yahoo's official daily close
    (`official`, from official_closes) for every holding and for SPY. A saved closing snapshot (newest
    quote at or after the session's close) only stands in for a holding with no official close for that
    session yet, and each stand-in is logged. `history` values its closing points the same way, so the
    daily series and the history agree at every close to the cent."""
    official = official if official is not None else official_closes(symbols_ever(positions), calendar)
    closes = {s: dict(c) for s, c in official.items()}
    # The last saved snapshot at or after a session's close, by the clock (never by the quotes' session
    # flag); later snapshots of the same session replace earlier ones. Used only where no official close is.
    saved = {}
    for snap in sorted((x for x in snaps if x["quotes"]), key=lambda x: max(q["provider_update_at_utc"] for q in x["quotes"])):
        newest = max(q["provider_update_at_utc"] for q in snap["quotes"])
        day = extras.et_date(newest)
        if newest >= daily_mod.close_utc(day, calendar):
            for q in snap["quotes"]:
                saved[(q["symbol"], day)] = float(q["price"])
    held_ever = set(symbols_ever(positions)) | {risk.MARKET}
    for (sym, day), px in sorted(saved.items(), key=lambda x: (x[0][1], x[0][0])):
        if day not in closes.setdefault(sym, {}):
            closes[sym][day] = px
            if sym in held_ever:
                print(f"daily {sym}: no official close for {day} yet; saved snapshot {px} used", file=sys.stderr)
    sv = {s: r["statement_market_value"] for s, r in statement.items()}
    d = daily_mod.daily_series(positions, closes, calendar, sv, divs)
    if d is None:
        print("daily series: a held symbol has no saved closes; the risk and attribution views are off", file=sys.stderr)
        return None
    for day, sym in d["filled"]:
        print(f"daily {sym}: no close on {day}; previous close used", file=sys.stderr)
    q = lambda x, n=8: float(round(x, n))
    held_ever = [s for s in d["contrib"] if any(w for w in d["weight"][s]) or any(c for c in d["contrib"][s])]
    out = {"method": "Shares held at each day's close x Yahoo's official close that day (web/data/history, after "
                     "the closing auction; a saved snapshot only until the official close is published). "
                     "Return r = value / (previous value + money moved by trades that day) - 1; "
                     "contributions split r by holding and add up to it exactly. Dividends count on their ex-date.",
           "dates": d["dates"], "ts": d["ts"],
           "twr": [q(x) for x in d["twr"]], "twr_total": [q(x) for x in d["twr_total"]],
           "ret": [q(x, 10) for x in d["ret"]],
           "contrib": {s: [q(x, 10) for x in d["contrib"][s]] for s in held_ever},
           "div_contrib": {s: [q(x, 10) for x in d["div_contrib"][s]] for s in held_ever if any(d["div_contrib"][s])},
           "weight": {s: [q(x, 6) for x in d["weight"][s]] for s in held_ever},
           "filled": [list(x) for x in d["filled"]]}
    out["value"] = [money(x) for x in d["value"]]
    out["flow"] = [money(x) for x in d["flow"]]
    # SPY's official close on each point's date (null for the 9:45 AM statement point): the price the club's
    # own SPY shares were valued at that day, so a page can set the club's day beside the S&P 500's without
    # loading web/data/history (the TV loads only the payload).
    spy = closes.get("SPY") or {}
    out["spy"] = [None] + [spy.get(x) for x in d["dates"][1:]]
    return out


def spark(sym, calendar, n=66):
    """The last `n` finished daily closes (about three months) from web/data/history, for sparklines. Prices
    only. A provisional newest bar (risk.load_closes, decision D15) is left out: the pages add the quote."""
    p = HISTORY / f"{sym.replace('/', '-')}.json"
    try:
        keep = settled_dates(sym, calendar)
        return [c["close"] for c in json.loads(p.read_text(encoding="utf-8"))["closes"] if c.get("date") in keep][-n:]
    except Exception:
        return []


def t_price(lot):
    return str(lot["price"].quantize(Decimal("1e-4"), ROUND_HALF_UP))


def moves_block(moves, public):
    """Trade-day blocks (extras.moves_by_day) for the payload. Full: everything, plus each leg's share of
    the day's sales and buys and its realized result in percent. Public: what happened and at what
    price, never how much: no share counts, dollar amounts, average costs, lot fractions or exact
    ratios (each gives the share counts back with public prices); a sale's result is rounded to
    HOLDING_GAIN_STEP like the holdings' gains (public_view)."""
    for m in moves:
        legs = m["legs"]
        if not public:
            m["sold_weights"] = {l["symbol"]: str((l["proceeds"] / m["proceeds"]).quantize(Decimal("1e-6"))) for l in legs if l["proceeds"] and m["proceeds"]}
            m["bought_weights"] = {l["symbol"]: str((l["bought"] / m["bought"]).quantize(Decimal("1e-6"))) for l in legs if l["bought"] and m["bought"]}
            for l in legs:
                l["realized_pct"] = str((l["realized"] / l["cost_sold"]).quantize(Decimal("1e-6"))) if l["cost_sold"] else None
            continue
        for l in legs:
            l["realized_pct"] = str(step_round(l["realized"] / l["cost_sold"], HOLDING_GAIN_STEP)) if l["cost_sold"] else None
            for k in ("shares_before", "shares_after", "cost_before", "cost_after", "bought", "proceeds", "realized",
                      "cost_sold", "avg_before", "avg_after", "lots_before", "lots_after"):
                l.pop(k, None)
            l["trades"] = [{k: v for k, v in t.items() if k not in ("shares", "amount")} for t in l["trades"]]
        for k in ("bought", "proceeds", "from_cash", "realized", "cash_after", "cash"):
            m.pop(k, None)
    return moves


def betas_and_risk(shares, quotes, calendar):
    """Per-holding beta (string, 4 places, or None) and the payload's "risk" block. See tools/risk.py."""
    price = {q["symbol"]: dec(q["price"]) for q in quotes}
    try:
        market = risk.load_closes(HISTORY, risk.MARKET, calendar)
        market = risk.one_year(market) if market else []
    except Exception as e:  # no market series: every beta is a dash, the build still succeeds
        print(f"beta {risk.MARKET}: history unreadable ({type(e).__name__}: {e}); no betas", file=sys.stderr)
        market = []
    betas = {}
    for sym in shares:
        try:
            pts = risk.load_closes(HISTORY, sym, calendar)
            if not pts:
                print(f"beta {sym}: no history file in {HISTORY}", file=sys.stderr)
                betas[sym] = None
                continue
            pts = risk.one_year(pts)
            for day, r in risk.big_moves(pts):
                if (sym, day.isoformat()) not in risk.REVIEWED_MOVES:
                    print(f"beta {sym}: {r:+.1%} close-to-close on {day} (check for a split; kept)", file=sys.stderr)
            betas[sym], n = risk.beta(pts, market) if market else (None, 0)
        except Exception as e:  # one bad history file must not stop the build or the deploy
            print(f"beta {sym}: history unreadable ({type(e).__name__}: {e}); shown as a dash", file=sys.stderr)
            betas[sym] = None
            continue
        if betas[sym] is None:
            print(f"beta {sym}: {n} overlapping returns with {risk.MARKET}, need {risk.MIN_OBS}; shown as a dash",
                  file=sys.stderr)
    if betas.get(risk.MARKET) is not None and abs(betas[risk.MARKET] - 1) > 1e-9:
        raise SystemExit(f"{risk.MARKET} beta against itself is {betas[risk.MARKET]}, not 1")
    values = {s: float(shares[s] * price[s]) for s in shares}
    pb, excluded, missing = risk.portfolio_beta(values, betas)
    fmt = lambda b: None if b is None else str(Decimal(repr(b)).quantize(Decimal("0.0001"), ROUND_HALF_UP))
    block = {"portfolio_beta": fmt(pb), "method": risk.METHOD,
             "window_start": market[0][0].isoformat() if market else None,
             "window_end": market[-1][0].isoformat() if market else None,
             "market": risk.MARKET,
             "excluded_weight": fmt(excluded),
             "excluded_symbols": missing}
    return {s: fmt(b) for s, b in betas.items()}, block


HISTORY_DIR = ROOT / "web" / "data" / "history"
HISTORY_MAX_SESSIONS = 5    # warn when SPY daily closes are more than this many NYSE sessions old


def sessions_after(last, today, calendar):
    """NYSE sessions after `last` and before `today` (ISO dates): closes that should exist by now.
    Today is left out, because its close may not have happened yet. Outside the calendar range a
    weekday counts as a session, so a stale file still warns after the calendar runs out."""
    holidays = set(calendar.get("weekday_holidays") or [])
    d = datetime.date.fromisoformat(last) + datetime.timedelta(days=1)
    end = datetime.date.fromisoformat(today)
    n = 0
    while d < end:
        if d.weekday() < 5 and d.isoformat() not in holidays:
            n += 1
        d += datetime.timedelta(days=1)
    return n


def price_history_status(calendar, today=None):
    """{"spy_last_close_date": date or None} for the payload, plus a warning or None.
    A warning never stops the build: a failed build would also stop the price deploys."""
    if today is None:
        from zoneinfo import ZoneInfo
        today = datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    try:
        closes = json.loads((HISTORY_DIR / "SPY.json").read_text(encoding="utf-8"))["closes"]
        last = max(c["date"] for c in closes)
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {"spy_last_close_date": None}, f"cannot read SPY price history ({type(e).__name__}); charts and risk figures may be out of date"
    behind = sessions_after(last, today, calendar)
    warning = None
    if behind > HISTORY_MAX_SESSIONS:
        warning = (f"SPY price history ends {last}, {behind} NYSE sessions ago (limit {HISTORY_MAX_SESSIONS}); "
                   "charts and risk figures are out of date. Run python3 tools/snapshot_history.py")
    return {"spy_last_close_date": last}, warning


def report_stale_history(warning, output="history_stale", title="Price history stale"):
    """Warn without blocking prices. The Pages reporting job opens one issue per stale source."""
    print(f"WARNING: {warning}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning title={title}::{warning}")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"{output}=true\n")


def report_stale_records(dividends, events, calendar, now):
    def timestamp(doc, field):
        try:
            t = datetime.datetime.fromisoformat((doc or {})[field].replace("Z", "+00:00"))
            return t.astimezone(extras.ET) if t.tzinfo else None
        except (KeyError, AttributeError, ValueError):
            return None

    last = timestamp(dividends, "retrieved_at_utc")
    today = now.astimezone(extras.ET).date()
    # Count completed sessions, including today's after a regular or early close.
    end = today + datetime.timedelta(days=int(now >= risk.close_time(today, calendar)))
    if not last or sessions_after(last.date().isoformat(), end.isoformat(), calendar) > 5:
        report_stale_history("Check dividends.json and the last dividend refresh.",
                             "dividends_stale", "Dividends stale")
    collected = timestamp(events, "collected_at_utc")
    if not collected or now - collected > datetime.timedelta(days=3):
        report_stale_history("Check calendar-events.json and the last calendar refresh.",
                             "calendar_stale", "Calendar events stale")


def before_et_day_utc(day):
    """The last second before midnight ET that starts `day` (YYYY-MM-DD), as an ISO UTC string.
    Holdings at this moment leave out every trade made on `day` or later."""
    from zoneinfo import ZoneInfo
    start = datetime.datetime.fromisoformat(day).replace(tzinfo=ZoneInfo("America/New_York"))
    last = start.astimezone(datetime.timezone.utc) - datetime.timedelta(seconds=1)
    return last.strftime("%Y-%m-%dT%H:%M:%SZ")


def dividend_events(dividends):
    """(symbol, event) pairs from data/source/dividends.json: an `events` list of rows with a
    `symbol`, or a `symbols` map of symbol -> rows."""
    for e in dividends.get("events") or []:
        yield e.get("symbol"), e
    for sym, rows in (dividends.get("symbols") or {}).items():
        for e in rows:
            yield sym, e


# A dividend row with one of these statuses, or with a cash `total`, counts as money the club got.
COUNTED_STATUS = {"earned", "paid", "received"}


def check_data(positions, newest_quote, dividends=None):
    """Refuse source data that would show a number nobody can trace. Returns a list of problems.
    - every trade quotes where it came from (`source`; AGENTS.md hard rules);
    - an estimated price says how it was estimated (`price_note`; decision D4);
    - a dividend counts only shares held before its ex-date;
    - a dividend whose ex-date is after the newest saved quote may be listed (an announced
      dividend is normal data), but it is not earned yet, so it may not be counted as earned or
      paid (`status` earned/paid/received, or a cash `total`).
    A problem stops every build, the scheduled price refresh included, so only flag data that
    would put a wrong number on a screen."""
    problems = []
    for t in positions.get("transactions") or []:
        tid = t.get("id") or f"{t.get('type')} {t.get('symbol')}"
        if not str(t.get("source") or "").strip():
            problems.append(f"transaction {tid}: `source` is empty; quote the report, message or screenshot it came from")
        if t.get("estimated") and not str(t.get("price_note") or "").strip():
            problems.append(f"transaction {tid}: \"estimated\": true needs a `price_note` saying where the price came from")
    if dividends:
        from zoneinfo import ZoneInfo
        newest = datetime.datetime.fromisoformat(newest_quote.replace("Z", "+00:00"))
        newest_day = newest.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        for sym, e in dividend_events(dividends):
            ex = e.get("ex_date")
            if not ex:
                problems.append(f"dividend {sym}: ex_date is missing")
                continue
            counted = str(e.get("status") or "").lower() in COUNTED_STATUS or e.get("total") is not None
            if ex > newest_day and counted:
                problems.append(f"dividend {sym} {ex}: counted as earned or paid, but its ex-date is after the "
                                f"newest saved quote ({newest_day}); list it without a status or total until then")
            if e.get("shares") is not None:
                held, _ = holdings_at(positions, before_et_day_utc(ex))
                held_before = held.get(sym, Decimal(0))
                if dec(e["shares"]) > held_before:
                    problems.append(f"dividend {sym} {ex}: counts {e['shares']} shares, but only {held_before} were held "
                                    "before the ex-date (shares bought on or after the ex-date earn no dividend)")
    return problems


def disclosure(trades, cash=None, approx=None):
    """The footer's one paragraph. Trades come from the portfolio manager's written report (D4): an
    estimated price is the market price at the trade time. The Sept 22 statement is the only one on
    record and dividends come from public records (D12)."""
    base = "Holdings: the Sept 22, 2026 statement"
    if trades:
        last = max(t["trade_date"] for t in trades)
        d = datetime.date.fromisoformat(last)
        base += f" plus trades recorded through {d.strftime('%b')} {d.day} from the portfolio manager's reports"
        est = [t for t in trades if t.get("estimated")]
        if any(t.get("fill_expected", True) for t in est):
            base += " (some at estimated prices until the brokerage fills are recorded)"
        elif est:
            base += " (some at the market price at the time of the trade, marked estimated)"
    if cash:
        d = datetime.date.fromisoformat(cash["as_of_utc"][:10])
        base += f". Cash is the balance reported on {d.strftime('%b')} {d.day}"
        not_counted = "Unrecorded fees are"
    else:
        not_counted = "Cash and unrecorded fees are"
    method = ("worked out from public records (ex-dividend dates and amounts x shares held), with no brokerage "
              "statement to check against: the only one on record is from Sept 22")
    if approx:
        # The public payload has no dividend amounts, so its return is price only.
        div = f"Dividends are {method}; they are not in these approximate figures, whose return is price only."
    else:
        div = f"Dividends are included, {method}."
    text = (base + f". {div} {not_counted} not included. The return since Sept 22 is time-weighted, so money "
            "moved by a trade is not counted as gain or loss. ")
    if approx:
        step = Decimal(approx["weight_step"]) * 100
        text += (f"Figures are approximate: weights are rounded to {step.normalize():f} point{'' if step == 1 else 's'} "
                 "and gains to 1% when the holdings change, so share counts and dollar amounts cannot be worked out. ")
    return text + "Educational display, not investment advice."


# data/source/pitches.json (decision D14). A presenter is the only place a member's name may appear, and
# only with that member's own consent in the row: exactly these keys, so nothing else about a member
# (an email, a student ID, a phone number, a grade) can ride along.
PITCH_KEYS = {"id", "symbol", "presenters", "pitched_on", "side", "thesis", "target_price", "target_date",
              "vote", "deck_url", "trade_ids", "trade_ids_note", "source"}
PRESENTER_KEYS = {"name", "consent"}
CONSENT_KEYS = {"given_by", "date", "source"}
# A vote records only the result and the counts, never who voted how.
VOTE_KEYS = {"result", "for", "against", "abstain", "date"}
PITCH_TEXT = ("source", "thesis", "side", "trade_ids_note")   # free text published on the site


def _iso_day(x):
    try:
        return datetime.date.fromisoformat(str(x))
    except ValueError:
        return None


def check_pitches(positions, doc, today):
    """Problems with data/source/pitches.json, or []. A problem stops the build (D14):
    - every presenter has exactly `name` and `consent`, and the consent is the member's own
      (`given_by` is the presenter's name), dated on or before today, with a `source`;
    - a known symbol, a `source`, `trade_ids` that exist in positions.json for the same symbol;
    - dates are YYYY-MM-DD or null; a deck link is https (the club's Canvas course) or null."""
    problems = []
    known = {i["symbol"] for i in positions.get("instruments") or []} | {p["symbol"] for p in positions.get("opening_positions") or []}
    trades = {t.get("id"): t for t in positions.get("transactions") or []}
    # Company names may appear in free text; any other capitalised full name must be a presenter.
    companies = {str(i.get("name") or "") for i in positions.get("instruments") or []} - {""}
    seen = set()
    for n, p in enumerate((doc or {}).get("pitches") or []):
        pid = p.get("id") or f"row {n + 1}"
        if not str(p.get("id") or "").strip():
            problems.append(f"pitch {pid}: `id` is empty")
        elif pid in seen:
            problems.append(f"pitch {pid}: the id is used twice")
        seen.add(pid)
        extra = sorted(set(p) - PITCH_KEYS)
        if extra:
            problems.append(f"pitch {pid}: unknown fields {extra} (allowed: {sorted(PITCH_KEYS)})")
        if p.get("symbol") not in known:
            problems.append(f"pitch {pid}: symbol {p.get('symbol')!r} is not in positions.json")
        if not str(p.get("source") or "").strip():
            problems.append(f"pitch {pid}: `source` is empty; quote the message, deck or notes it came from")
        for k in ("pitched_on", "target_date"):
            if p.get(k) is not None and not _iso_day(p[k]):
                problems.append(f"pitch {pid}: `{k}` must be YYYY-MM-DD or null")
        if p.get("deck_url") is not None and not str(p["deck_url"]).startswith("https://"):
            problems.append(f"pitch {pid}: `deck_url` must be an https link (the club's Canvas course) or null")
        for k in ("id", "symbol", "deck_url", *PITCH_TEXT):
            if p.get(k) is not None and not isinstance(p[k], str):
                problems.append(f"pitch {pid}: `{k}` must be text or null")
        if p.get("target_price") is not None and not isinstance(p["target_price"], (int, float, str)):
            problems.append(f"pitch {pid}: `target_price` must be a number or null")
        if not isinstance(p.get("trade_ids", []), list) or not all(isinstance(t, str) for t in p.get("trade_ids") or []):
            problems.append(f"pitch {pid}: `trade_ids` must be a list of trade ids")
        v = p.get("vote")
        if v is not None:
            if not isinstance(v, dict):
                problems.append(f"pitch {pid}: `vote` must be an object such as {{\"result\": \"passed\"}} or null")
            else:
                if sorted(set(v) - VOTE_KEYS):
                    problems.append(f"pitch {pid}: vote has {sorted(set(v) - VOTE_KEYS)}; only {sorted(VOTE_KEYS)} "
                                    "(the result and the counts, never who voted how)")
                for k in ("for", "against", "abstain"):
                    if k in v and not (isinstance(v[k], int) and not isinstance(v[k], bool) and v[k] >= 0):
                        problems.append(f"pitch {pid}: vote `{k}` must be a whole number")
                if "result" in v and not isinstance(v["result"], str):
                    problems.append(f"pitch {pid}: vote `result` must be text")
                if "date" in v and not _iso_day(v["date"]):
                    problems.append(f"pitch {pid}: vote `date` must be YYYY-MM-DD")
        # Free text is published on the site, so it may name only this row's consenting presenters (D14),
        # and carries no email address or long number (a student ID, a phone number).
        named = {str(w.get("name") or "").strip() for w in p.get("presenters") or [] if isinstance(w, dict)}
        texts = [(k, p.get(k)) for k in PITCH_TEXT] + [(f"consent of {w.get('name')}", (w.get("consent") or {}).get("source"))
                                                     for w in p.get("presenters") or [] if isinstance(w, dict) and isinstance(w.get("consent"), dict)]
        for k, t in texts:
            if not isinstance(t, str):
                continue
            if "@" in t or re.search(r"\d{7,}", t):
                problems.append(f"pitch {pid}: `{k}` has an email address or a long number; never record those (D14)")
            for m in re.findall(r"\b[A-Z][a-z]+(?: [A-Z][a-z]+)+\b", t):
                if not any(m == n or m in n or n in m for n in named | companies):
                    problems.append(f"pitch {pid}: `{k}` names {m!r}, who is not a presenter of this pitch with consent (D14)")
        for tid in p.get("trade_ids") or []:
            t = trades.get(tid)
            if not t:
                problems.append(f"pitch {pid}: trade {tid!r} is not in positions.json transactions")
            elif t.get("symbol") != p.get("symbol"):
                problems.append(f"pitch {pid}: trade {tid} is {t.get('symbol')}, not {p.get('symbol')}")
        if not isinstance(p.get("presenters", []), list):
            problems.append(f"pitch {pid}: `presenters` must be a list")
            continue
        for who in p.get("presenters") or []:
            name = str((who or {}).get("name") or "").strip() if isinstance(who, dict) else ""
            label = name or "(no name)"
            if not name:
                problems.append(f"pitch {pid}: a presenter has no `name`")
            if not isinstance(who, dict):
                continue
            extra = sorted(set(who) - PRESENTER_KEYS)
            if extra:
                problems.append(f"pitch {pid}: presenter {label} has {extra}; only `name` and `consent` are allowed (D14)")
            c = who.get("consent")
            if not isinstance(c, dict) or not all(str(c.get(k) or "").strip() for k in CONSENT_KEYS):
                problems.append(f"pitch {pid}: presenter {label} has no consent record "
                                "(consent: given_by, date, source); a member is named only with their own consent (D14)")
                continue
            if not all(isinstance(c.get(k), str) for k in CONSENT_KEYS):
                problems.append(f"pitch {pid}: presenter {label} consent fields must be text")
                continue
            if sorted(set(c) - CONSENT_KEYS):
                problems.append(f"pitch {pid}: presenter {label} consent has {sorted(set(c) - CONSENT_KEYS)}; "
                                "only given_by, date and source are allowed")
            if str(c["given_by"]).strip() != name:
                problems.append(f"pitch {pid}: presenter {label}'s consent was given by {c['given_by']!r}; "
                                "each member gives their own consent (D14)")
            d = _iso_day(c["date"])
            if not d or d.isoformat() > today:
                problems.append(f"pitch {pid}: presenter {label}'s consent date {c['date']!r} must be YYYY-MM-DD, not after today")
    return problems


def close_on(sym, day, calendar=None):
    """The saved daily close of `sym` on `day` (web/data/history), or None: a finished close only (a
    provisional newest bar is not one, decision D15)."""
    try:
        doc = json.loads((HISTORY / f"{sym.replace('/', '-')}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if day not in settled_dates(sym, calendar):
        return None
    return next((str(c["close"]) for c in doc.get("closes") or [] if c.get("date") == day), None)


def pitches_block(positions, doc, names, calendar=None):
    """The pitches for both payloads (D14: consented names are public content; no shares or dollars).
    `since` is where "how has it done" starts, so the pages can move it with live prices:
    - a pitch linked to a buy: the first linked buy's price, and SPY's saved close that day (no SPY price
      is saved at the minute of the trade);
    - otherwise a holding already on the Sept 22 statement (purchase date not on record): both closes
      on Sept 22, 2026;
    - otherwise None."""
    if not doc:
        return []
    trades = {t.get("id"): t for t in positions.get("transactions") or []}
    on_statement = {p["symbol"] for p in positions.get("opening_positions") or []}
    out = []
    for p in doc.get("pitches") or []:
        buys = sorted((trades[t] for t in p.get("trade_ids") or [] if trades[t]["type"] == "buy"),
                      key=lambda t: t["executed_at_utc"])
        since = None
        if buys:
            b = buys[0]
            since = {"basis": "first_buy", "date": b["trade_date"], "trade_id": b.get("id"), "price": b["price"],
                     "estimated": bool(b.get("estimated")), "spy_price": close_on("SPY", b["trade_date"], calendar),
                     "spy_note": "SPY's saved close on the buy day"}
        elif p["symbol"] in on_statement:
            since = {"basis": "statement", "date": "2026-09-22", "trade_id": None,
                     "price": close_on(p["symbol"], "2026-09-22", calendar), "estimated": False,
                     "spy_price": close_on("SPY", "2026-09-22", calendar),
                     "spy_note": "Both saved closes on Sept 22, 2026: held at the statement, purchase date not on record"}
        out.append({"id": p["id"], "symbol": p["symbol"], "name": names.get(p["symbol"], p["symbol"]),
                    "presenters": [{"name": w["name"], "consent": {k: w["consent"][k] for k in sorted(CONSENT_KEYS)}}
                                   for w in p.get("presenters") or []],
                    **{k: p.get(k) for k in ("pitched_on", "side", "thesis", "target_price", "target_date", "vote",
                                             "deck_url", "trade_ids_note", "source")},
                    "trade_ids": list(p.get("trade_ids") or []), "since": since})
    return out


CALENDAR_DAYS = 60
CALENDAR_TYPES = ("earnings", "ex_dividend")


def calendar_events_block(cal, held, today, days=CALENDAR_DAYS):
    """Upcoming earnings and declared ex-dividend dates (data/source/calendar-events.json, from
    tools/snapshot_calendar.py) for the symbols held now, dated `today` (ET) through `today + days`.
    Dates and per-share amounts are public facts, so both payloads carry them (issue #42). These
    are only dates: a dividend counts as earned from dividends.json alone, after its ex-date.
    None when the file is absent. An event without a `source_url` is left out with a warning."""
    if not cal:
        return None
    end = (datetime.date.fromisoformat(today) + datetime.timedelta(days=days)).isoformat()
    events = []
    for e in cal.get("events") or []:
        if e.get("type") not in CALENDAR_TYPES or e.get("symbol") not in held or not (today <= str(e.get("date") or "") <= end):
            continue
        if not str(e.get("source_url") or "").startswith("https://"):
            print(f"warning: calendar event {e.get('symbol')} {e.get('type')} {e.get('date')} has no source_url; left out",
                  file=sys.stderr)
            continue
        events.append(e)
    return {"schema": cal.get("schema"), "collected_at_utc": cal.get("collected_at_utc"),
            "from": today, "to": end, "days": days,
            "events": sorted(events, key=lambda e: (e["date"], e["symbol"], e["type"]))}


def main(public, out):
    positions = load("positions.json")
    profiles = {p["symbol"]: p for p in load("instrument-profiles.json")["instruments"]}
    names = {i["symbol"]: i["name"] for i in positions["instruments"]}
    tv_symbols = {i["symbol"]: i.get("tv_symbol") for i in positions["instruments"]}
    with open(SRC / "statement-20260922.csv", newline="", encoding="utf-8") as fh:
        statement = {r["symbol"]: r for r in csv.DictReader(fh)}

    open_shares = {p["symbol"]: dec(p["shares"]) for p in positions["opening_positions"]}
    open_basis = {p["symbol"]: dec(p["cost_basis"]) for p in positions["opening_positions"]}
    if set(open_shares) != set(statement):
        raise SystemExit("positions.json opening_positions and statement CSV disagree on symbols")
    for sym, row in statement.items():
        if open_shares[sym] != dec(row["shares"]) or open_basis[sym] != dec(row["cost_basis"]):
            raise SystemExit(f"positions.json and statement CSV disagree on {sym}: "
                             f"shares {open_shares[sym]} vs {row['shares']}, basis {open_basis[sym]} vs {row['cost_basis']}")
    try:
        trades = transactions(positions)
        shares, basis = holdings_at(positions)          # held now: statement + every recorded trade
    except ValueError as e:
        raise SystemExit(f"positions.json: {e}")
    missing_tv = [s for s in shares if not tv_symbols.get(s)]
    if missing_tv:
        raise SystemExit(f"positions.json instruments need a tv_symbol for: {missing_tv}")

    current = load("quotes-current.json")
    history_snaps = load("historical-quotes.json")
    newest_quote = max(q["provider_update_at_utc"] for q in current["quotes"])
    late = [t["id"] for t in trades if t["executed_at_utc"] > newest_quote]
    if late:
        raise SystemExit(f"trades {late} are after the newest saved quote ({newest_quote}); "
                         "run python3 tools/snapshot_quotes.py first")
    no_quote = sorted(set(shares) - {q["symbol"] for q in current["quotes"]})
    if no_quote:
        raise SystemExit(f"quotes-current.json has no quote for current holdings {no_quote}; "
                         "run python3 tools/snapshot_quotes.py")
    dividends = load("dividends.json") if (SRC / "dividends.json").exists() else None
    problems = check_data(positions, newest_quote, dividends)
    from zoneinfo import ZoneInfo
    pitches_doc = load("pitches.json") if (SRC / "pitches.json").exists() else None
    problems += check_pitches(positions, pitches_doc, datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat())
    if problems:
        raise SystemExit("data/source has problems; fix them and build again:\n  " + "\n  ".join(problems))

    calendar = load("xnys-calendar.json")
    statement_value = sum(dec(r["statement_market_value"]) for r in statement.values())
    # SPY on the statement date is implied from its statement value (value / shares).
    spy_statement = (dec(statement["SPY"]["statement_market_value"]) / open_shares["SPY"]).quantize(Decimal("0.01"))
    history = [{"date": "2026-09-22", "as_of_utc": "2026-09-22T13:45:00Z", "value": statement_value, "spy": str(spy_statement),
                "kind": "statement", "note": "Sept 22 statement market value (PDF as of 9:45 AM ET)",
                "_prices": {s: dec(r["statement_market_value"]) / open_shares[s] for s, r in statement.items()},
                # _w: value weight of each holding at this point (scorecard only; never in a payload)
                "_w": {s: dec(r["statement_market_value"]) / statement_value for s, r in statement.items()}}]
    history.append({**SEPT29, "value": dec(SEPT29["value"])})
    # Yahoo's official daily closes (D15): a closing point is valued at these, never at the saved quotes,
    # which can be the last trade before the closing auction (Nov 30: SPY $731.66 saved, $732.92 official).
    official = official_closes(symbols_ever(positions), calendar)
    # The overview, the holdings and the day's change read the current quotes: on a finished session whose
    # official close has settled, they use that close too, so they agree with `daily` and `history`.
    current = {**current, "quotes": settle_quotes(current["quotes"], official, calendar)}
    for snap in history_snaps + [current]:
        closed = all(q.get("session") == "closed" for q in snap["quotes"])
        latest = max(q["provider_update_at_utc"] for q in snap["quotes"])
        held, _ = holdings_at(positions, latest)
        have = {q["symbol"] for q in snap["quotes"]}
        if snap is not current and not set(held) <= have:
            # Saved before a trade was recorded (e.g. a trade entered a day late): skip the point.
            # The time-weighted chain stays right because flows are summed between kept points.
            print(f"history point {latest} skipped: no quote for {sorted(set(held) - have)}", file=sys.stderr)
            continue
        snapshot_value(held, snap["quotes"], latest)      # refuses a snapshot missing a holding
        day = extras.et_date(latest)
        # A snapshot saved at or after the session's close is that session's close (by the clock).
        is_close = closed or latest >= daily_mod.close_utc(day, calendar)
        px = {q["symbol"]: dec(q["price"]) for q in snap["quotes"]}
        n_official = 0
        if is_close:
            # A finished session: each price is that session's official close; the saved quote only for a
            # symbol whose official close is not published yet (daily_block logs those).
            for s in set(px) | {"SPY"}:
                c = (official.get(s) or {}).get(day)
                if c is not None:
                    px[s] = close_price(c)
                    n_official += s in held
        val = sum(held[s] * px[s] for s in held)
        history.append({"date": latest[:10], "as_of_utc": latest,
                        "value": val,
                        "kind": "close" if is_close else "intraday",
                        "spy": str(px["SPY"]) if "SPY" in px else None,
                        "note": ("Shares held then x Yahoo's official close" if is_close and n_official == len(held)
                                 else "Shares held then x official closes, saved quotes where none is published yet"
                                 if n_official else "Shares held then x saved quotes"),
                        "_prices": px, "_w": {s: held[s] * px[s] / val for s in held}})
    # Per point: cost held then, SPY position then, the outside flow since the previous point,
    # and the time-weighted return since the statement (flows count at the start of a period).
    # Dividends the club earned: shares held at the start of each ex-date x the public amount (D12).
    today_et = extras.et_date(newest_quote)
    if not public and ((dividends or {}).get("retrieved_at_utc") or "") < extras.et_open_utc(today_et):
        warning = f"Dividends have not been refreshed since the {today_et} open. Run python3 tools/snapshot_dividends.py"
        print(f"WARNING: {warning}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::warning title=Dividend records stale::{warning}")
    divs = extras.dividends_received(positions, (dividends or {}).get("events") or [], today_et)
    # twr_total adds the dividends earned (ex-date passed) in each period to that period's end value.
    twr, twr_t, prev = Decimal(0), Decimal(0), None
    for pt in history:
        held, cost = holdings_at(positions, pt["as_of_utc"])
        pt["cost"] = sum(cost.values())
        pt["spy_shares"] = held.get("SPY", Decimal(0))
        pt["spy_cost"] = cost.get("SPY", Decimal(0))
        pt["flow"] = flows_between(positions, prev["as_of_utc"], pt["as_of_utc"]) if prev else Decimal(0)
        sold = realized_gains(positions, pt["as_of_utc"])
        pt["realized"] = sum((r["gain"] for r in sold), Decimal(0))      # gain locked in by sales so far
        pt["sold_cost"] = sum((r["cost"] for r in sold), Decimal(0))     # cost basis those sales removed
        pt["div"] = extras.dividends_through(divs, pt["as_of_utc"])
        if prev:
            twr = (1 + twr) * pt["value"] / (prev["value"] + pt["flow"]) - 1
            # A dividend compounds from the close of its ex-date, as in `daily`, also when no snapshot of that close is saved.
            at = prev
            for day in sorted({d["ex_date"] for d in divs if prev["as_of_utc"][:10] <= d["ex_date"] < extras.et_date(pt["as_of_utc"])}):
                t = daily_mod.close_utc(day, calendar)
                then, _ = holdings_at(positions, t)
                if t > prev["as_of_utc"] and all(day in (official.get(s) or {}) for s in then):
                    mid = {"as_of_utc": t, "value": sum(n * close_price(official[s][day]) for s, n in then.items()),
                           "div": extras.dividends_through(divs, t)}
                    twr_t = (1 + twr_t) * (mid["value"] + mid["div"] - at["div"]) / (at["value"] + flows_between(positions, at["as_of_utc"], t)) - 1
                    at = mid
            flow = flows_between(positions, at["as_of_utc"], pt["as_of_utc"])
            twr_t = (1 + twr_t) * (pt["value"] + pt["div"] - at["div"]) / (at["value"] + flow) - 1
        pt["twr"] = str(twr.quantize(Decimal("1e-8"), ROUND_HALF_UP))
        pt["twr_total"] = str(twr_t.quantize(Decimal("1e-8"), ROUND_HALF_UP))
        prev = pt
    projections = load("projections.json")["records"] if (SRC / "projections.json").exists() else []
    score = scorecard_block(history, projections, [d for d in divs if d["symbol"] == "SPY"])
    for pt in history:
        pt.pop("_w", None)

    total_basis = sum(basis.values())
    open_total_basis = sum(open_basis.values())
    # First buy of each symbol not on the statement, and the stop rule recorded with its latest buy.
    opened, stops = {}, {}
    for t in trades:
        if t["type"] == "buy":
            if t["symbol"] not in open_shares and t["symbol"] not in opened:
                opened[t["symbol"]] = {"date": t["trade_date"], "executed_at_utc": t["executed_at_utc"],
                                       "time_note": t.get("time_note"), "price": t["price"]}
            # Only a stop the club adopted reaches the TV and portfolio page; a proposal stays on the trade log.
            st = t.get("stop_loss")
            stops[t["symbol"]] = st if st and st.get("status", "adopted") == "adopted" else None
    if public:
        periods, model = public_view(positions, history, trades)
        now_ref = periods[max(periods)]
        # Portfolio beta from the rounded weights moved by price, so it reveals nothing more than they do.
        sizes = {s: now_ref["weights"][s] / now_ref["prices"][s] for s in shares}
        betas, risk_block = betas_and_risk(sizes, current["quotes"], load("xnys-calendar.json"))
    else:
        betas, risk_block = betas_and_risk(shares, current["quotes"], load("xnys-calendar.json"))
    all_lots, steps = lots_of(positions), avg_cost_steps(positions)
    holdings = []
    for sym in shares:
        prof = profiles.get(sym, {})
        h = {"symbol": sym, "name": names.get(sym, sym),
             "industry": prof.get("industry"), "type": prof.get("type"),
             # GICS sector from a public holdings file (instrument-profiles.json, issue #41); not private.
             "sector": prof.get("sector"),
             "description": prof.get("description"), "ir_url": prof.get("investorRelationsUrl"),
             "tv_symbol": tv_symbols[sym],
             # Beta vs SPY over the past year of daily returns (tools/risk.py); not a dollar amount.
             "beta": betas[sym]}
        if public:
            # Rounded once per holdings period (public_view); the pages move them with prices.
            h["weight"] = str(now_ref["weights"][sym])
            h["gain_at_ref"] = str(now_ref["holding_gain"][sym])
        else:
            h["avg_cost"] = str((basis[sym] / shares[sym]).quantize(Decimal("1e-6"), ROUND_HALF_UP))
        if sym in opened:
            h["opened"] = opened[sym]
        if stops.get(sym):
            st = stops[sym]
            h["stop"] = {"price": st["price"], "pct_below_buy": st.get("pct_below_buy"),
                         "rule": st.get("rule"), "kind": st.get("kind")}
        # Every buy is a lot; a statement position is one lot with no purchase date on record.
        # Public: no share counts, no cost and no ratios between lots (any of them gives the counts back),
        # and no statement-lot price (cost / shares is an exact fraction whose denominator is the count).
        h["lots"] = [{"id": l["id"], "date": l["date"], "date_note": l["date_note"], "executed_at_utc": l["executed_at_utc"],
                      "estimated": bool(l.get("estimated")),
                      **({"price": t_price(l)} if not public or l["source"] == "trade" else {}),
                      **({} if public else {"remaining_frac": str((l["remaining"] / l["shares"]).quantize(Decimal("1e-6"))),
                                            "shares": str(l["shares"]), "remaining": str(l["remaining"].normalize()),
                                            "cost": money(l["cost"]), "cost_remaining": money(l["cost_remaining"])})}
                     for l in all_lots.get(sym, []) if l["remaining"] > 0]
        h["spark"] = spark(sym, calendar)
        if not public:
            h["avg_cost_steps"] = [{"at_utc": at, "avg_cost": None if a is None else str(a.quantize(Decimal("1e-4"), ROUND_HALF_UP))}
                                   for at, _, a in steps.get(sym, [])]
            h["shares"] = str(shares[sym])
            h["cost_basis"] = money(basis[sym])
        holdings.append(h)
    flows = [{"effective_utc": t["executed_at_utc"], "amount": trade_amount(t)} for t in trades]
    realized = realized_gains(positions)
    # Trade log for web/trades.html. The public build drops share counts and dollar amounts
    # (a size in any unit, with the public trade price, gives the share counts back).
    gains = {r["id"]: r for r in realized}
    trade_log = []
    for t in trades:
        row = {"id": t.get("id"), "type": t["type"], "symbol": t["symbol"], "name": names.get(t["symbol"], t["symbol"]),
               "trade_date": t["trade_date"], "executed_at_utc": t["executed_at_utc"], "time_note": t.get("time_note"),
               "price": t["price"], "estimated": bool(t.get("estimated")),
               "price_note": t.get("price_note") or (None if not t.get("estimated") else
                                                     "Estimated price; replaced when the brokerage fill is recorded."
                                                     if t.get("fill_expected", True) else
                                                     "Estimated from the market price at the time of the trade."),
               "stop": ({"price": t["stop_loss"]["price"], "rule": t["stop_loss"].get("rule"),
                         "status": t["stop_loss"].get("status", "adopted")} if t.get("stop_loss") else None)}
        if not public:
            row |= {"shares": t["shares"], "fees": t.get("fees"), "amount": money(abs(trade_amount(t)))}
            if t.get("id") in gains:
                row |= {"realized_gain": money(gains[t["id"]]["gain"]), "cost_removed": money(gains[t["id"]]["cost"])}
        trade_log.append(row)

    if public:
        # Only the model fields (public_view); points with no price for every holding are left out.
        keep = ("date", "as_of_utc", "kind", "spy", "note")
        history = [{k: pt[k] for k in keep if k in pt} | model[pt["as_of_utc"]] for pt in history if pt["as_of_utc"] in model]
        flows, realized = [], []
        total_cost_now = sum(basis.values())
        sold_cost_now = sum((r["cost"] for r in realized_gains(positions)), Decimal(0))
        realized_now = sum((r["gain"] for r in realized_gains(positions)), Decimal(0))
        approx = {
            "method": "Approximate. Weights are rounded to the step below and gains to the steps below, once per "
                      "holdings period at the reference prices; the pages move them with live prices. Share counts, "
                      "cost and dollar values cannot be worked out from them.",
            "weight_step": str(now_ref["weight_step"]),
            "holding_gain_step": str(HOLDING_GAIN_STEP),
            "portfolio_step": str(PORTFOLIO_STEP),
            # Reference prices: the last saved point before the latest trade (a symbol bought then: its
            # buy price). Weights and gains below are at these prices.
            "ref": {"start_utc": now_ref["start_utc"], "prices_as_of_utc": now_ref["prices_as_of_utc"],
                    "prices": {s: str(p) for s, p in now_ref["prices"].items()}},
            "twr": str(now_ref["twr"]), "gain": str(now_ref["gain"]),
            "picks_gain": None if now_ref["picks_gain"] is None else str(now_ref["picks_gain"]),
            # Realized gain from sales over (cost held + cost sold), for the trades page.
            "realized_share": str(step_round(realized_now / (total_cost_now + sold_cost_now), PORTFOLIO_STEP))
            if sold_cost_now else None,
        }
    else:
        approx = None
        for pt in history:
            pt.pop("_prices", None)
            for k in ("value", "cost", "spy_cost", "flow", "realized", "sold_cost", "div"):
                pt[k] = money(pt[k])
            pt["spy_shares"] = str(pt["spy_shares"])
        flows = [{"effective_utc": f["effective_utc"], "amount": money(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain": money(r["gain"]), "cost": money(r["cost"]), "proceeds": money(r["proceeds"])} for r in realized]

    price_history, history_warning = price_history_status(calendar)
    if history_warning:
        report_stale_history(history_warning)

    events = load("calendar-events.json") if (SRC / "calendar-events.json").exists() else None
    if not public:
        report_stale_records(dividends, events, calendar, datetime.datetime.now(datetime.timezone.utc))

    quotes = [{k: q[k] for k in ("symbol", "price", "previous_close", "provider_update_at_utc",
                                 "retrieved_at_utc", "session", "provider", "source_url")}
              for q in current["quotes"] if q["symbol"] in shares or (q["symbol"] == "SPY" and not q.get("watch"))]
    # Sold symbols keep a quote for 90 days (tools/snapshot_quotes.py marks them "watch"); they are not holdings.
    watch = extras.watch_block(positions, names, current["quotes"], current["collected_at_utc"])
    for w in watch:
        w["spark"] = spark(w["symbol"], calendar)
    moves = moves_block(extras.moves_by_day(positions, names, None if public else positions.get("cash_reports")), public)
    if public:
        dividends_out = [{k: v for k, v in d.items() if k not in ("shares", "amount")} for d in divs]
        # Projection weights are exact market-value weights: left out (the holdings carry rounded ones).
        projections = [r | {"holdings": [{k: v for k, v in h.items() if k != "weight"} for h in r["holdings"]]}
                       for r in projections]
    else:
        dividends_out = divs

    cash = max(positions.get("cash_reports") or [], key=lambda c: c["as_of_utc"], default=None)
    payload = {
        "schema": "club-display.v1",
        "amounts": "hidden" if public else "shown",
        "club": {"name": "Investment Club", "org": "Golisano Institute"},
        "statement": {"date": "2026-09-22",
                      "value": None if public else money(statement_value),
                      "basis": None if public else money(open_total_basis)},
        "disclosure": disclosure(trades, None if public else cash, approx),
        # Latest cash balance a member reported (full payload only). Not gain or loss.
        "cash": None if public or not cash else {"balance": money(cash["balance"]), "as_of_utc": cash["as_of_utc"]},
        # Public payload only: how the approximate figures were made (public_view).
        "approx": approx,
        "holdings": holdings,
        # Trades after the statement: money moved in (buy) or out (sell). The pages use these to
        # keep the time-weighted return honest between saved points.
        "flows": flows,
        # Gains locked in by sales (proceeds less the average cost removed); the pages add them to
        # unrealized gain so a sale does not look like a loss.
        "realized": realized,
        "trades": trade_log,
        "quotes": {"collected_at_utc": current["collected_at_utc"], "items": quotes, "meta": None},
        # The pages poll this (served by worker/index.js) and fall back to the saved quotes.
        "live_quotes_url": "api/quotes",
        "history": history,
        # Portfolio beta vs SPY: market-value weighted, from the same quotes as the holdings.
        "risk": risk_block,
        # Dividends earned since the statement, from public records (tools/extras.py, decision D12).
        # Public: per share only.
        "dividends": dividends_out,
        # Upcoming earnings and declared ex-dividend dates in the next 60 days, each with its source
        # (tools/snapshot_calendar.py, issue #42). Public dates only; never counted as earned.
        "calendar_events": calendar_events_block(events, set(shares), extras.et_date(newest_quote)),
        # One block per trade day: what was sold and bought, positions before and after (tools/extras.py).
        "moves": moves,
        # Symbols sold out in the last 90 days, still priced so a sale shows what the stock did next.
        "watch": watch,
        # Who pitched each holding (data/source/pitches.json). A member is named only with their own consent,
        # recorded in the row (decision D14); no shares or dollars, so both payloads carry it.
        "pitches": pitches_block(positions, pitches_doc, names, calendar),
        # Dated, append-only projections: the Sept 22 baseline (rebuilt from sources dated Sept 22 or
        # earlier) and later checkpoints (analyst targets and CAPM; tools/snapshot_projection.py).
        "projections": projections,
        # Full payload only: actual vs the pace of the baseline's forecasts (tools/scorecard.py). Its
        # exact return series and weights would give the share counts back, so the public payload has none.
        "scorecard": None if public else score,
        # What the S&P 500 benchmark holds (State Street; tools/snapshot_benchmark.py): sector and constituent
        # weights of SPY, public data with no club figures.
        "benchmark": load("benchmark-spy.json") if (SRC / "benchmark-spy.json").exists() else None,
        # Full payload only: one point per trading day since the statement (tools/daily.py), valued at Yahoo's
        # official closes (D15) like the closing points of `history`, with the same saved snapshot standing in
        # where an official close is not published yet; the two agree at every close to the cent.
        "daily": None if public else daily_block(positions, statement, calendar, divs, history_snaps + [current], official),
        "calendar": calendar,
        # Newest daily close in web/data/history/SPY.json (the chart and risk figures use these files).
        "price_history": price_history,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    # Atom feed of trade days: symbols and trade prices only, never shares, dollars or cash (tools/feed.py).
    (ROOT / "web" / "feed.xml").write_text(feed.atom(extras.moves_by_day(positions, names, None)), encoding="utf-8")
    write_version(ROOT / "web")
    print(f"wrote {out} ({'public' if public else 'full'}): "
          f"{len(holdings)} holdings, {len(history)} history points")


if __name__ == "__main__":
    args = sys.argv[1:]
    out = Path(args[args.index("--out") + 1]).resolve() if "--out" in args else OUT
    main(public="--public" in args, out=out)
