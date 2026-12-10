"""Build web/data/portfolio.json for the TV and Canvas views.

Inputs live in data/source/ (copied from the KPC personal-portfolio repo):
  positions.json, statement-20260922.csv, quotes-current.json,
  historical-quotes.json, instrument-profiles.json, xnys-calendar.json

positions.json keeps the Sept 22 statement in `opening_positions` (checked against the CSV)
and records every later trade in `transactions` (see tools/holdings.py). Each history point
is valued with the holdings held at that moment, so a new buy never changes past points, and
the return since the statement is time-weighted: the money a trade moves is not gain.

Run:  python build.py            -> web/data/portfolio.json, full (dollar amounts included)
      python build.py --public --out web/data/portfolio.public.json
                                 -> percent-only payload (no shares, basis or dollars)

The public payload omits the data itself; hiding numbers with CSS is not enough
for a page anyone can open.
"""
import csv, subprocess, datetime
import json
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


def daily_block(positions, statement, calendar, divs, public, open_total_basis, snaps=()):
    """The daily series (tools/daily.py) formatted for the payload. Public: index and units, no dollars.
    One price per close: where a saved closing snapshot exists for a day (every quote's session "closed",
    the same snapshots build.py values `history` with), its quotes replace that day's chart-API close, so
    the daily series and the history agree on that day to the cent."""
    closes = {}
    for sym in symbols_ever(positions):
        try:
            pts = risk.load_closes(HISTORY, sym, calendar)
        except Exception as e:
            print(f"daily {sym}: history unreadable ({type(e).__name__}: {e})", file=sys.stderr)
            pts = None
        closes[sym] = {d.isoformat(): c for d, c in (pts or [])}
    # One closing price per session, decided by the clock (never by the quotes' session flag): a saved
    # snapshot whose newest quote is at or after that session's close is the session's close, for this
    # series and for `history` alike. Later snapshots of the same session replace earlier ones.
    for snap in sorted((x for x in snaps if x["quotes"]), key=lambda x: max(q["provider_update_at_utc"] for q in x["quotes"])):
        newest = max(q["provider_update_at_utc"] for q in snap["quotes"])
        day = extras.et_date(newest)
        if newest >= daily_mod.close_utc(day, calendar):
            for q in snap["quotes"]:
                closes.setdefault(q["symbol"], {})[day] = float(q["price"])
    sv = {s: r["statement_market_value"] for s, r in statement.items()}
    d = daily_mod.daily_series(positions, closes, calendar, sv, divs)
    if d is None:
        print("daily series: a held symbol has no saved closes; the risk and attribution views are off", file=sys.stderr)
        return None
    for day, sym in d["filled"]:
        print(f"daily {sym}: no close on {day}; previous close used", file=sys.stderr)
    q = lambda x, n=8: float(round(x, n))
    v0 = d["value"][0]
    held_ever = [s for s in d["contrib"] if any(w for w in d["weight"][s]) or any(c for c in d["contrib"][s])]
    out = {"method": "Shares held at each day's close x that day's saved close (web/data/history). "
                     "Return r = value / (previous value + money moved by trades that day) - 1; "
                     "contributions split r by holding and add up to it exactly. Dividends count on their ex-date.",
           "dates": d["dates"], "ts": d["ts"],
           "twr": [q(x) for x in d["twr"]], "twr_total": [q(x) for x in d["twr_total"]],
           "ret": [q(x, 10) for x in d["ret"]],
           "contrib": {s: [q(x, 10) for x in d["contrib"][s]] for s in held_ever},
           "div_contrib": {s: [q(x, 10) for x in d["div_contrib"][s]] for s in held_ever if any(d["div_contrib"][s])},
           "weight": {s: [q(x, 6) for x in d["weight"][s]] for s in held_ever},
           "filled": [list(x) for x in d["filled"]]}
    if public:
        out["index"] = [q(x / v0 * 100, 6) for x in d["value"]]
        out["flow_units"] = [q(x / open_total_basis, 12) for x in d["flow"]]
    else:
        out["value"] = [money(x) for x in d["value"]]
        out["flow"] = [money(x) for x in d["flow"]]
    return out


HISTORY_DIR = ROOT / "web" / "data" / "history"


def spark(sym, n=66):
    """The last `n` daily closes (about three months) from web/data/history, for sparklines. Prices only."""
    p = HISTORY / f"{sym.replace('/', '-')}.json"
    try:
        return [c["close"] for c in json.loads(p.read_text(encoding="utf-8"))["closes"][-n:]]
    except Exception:
        return []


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


def report_stale_history(warning):
    """Print the warning. In GitHub Actions, also add a run annotation and set the step output
    history_stale=true; the pages workflow then opens a "Price history stale" issue."""
    print(f"WARNING: {warning}", file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning title=Price history stale::{warning}")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write("history_stale=true\n")


def disclosure(trades, cash=None):
    """The footer's one paragraph. Per decision D4 the club gets no exact brokerage fills: an estimated
    price is the market price at the trade time and stays the record."""
    base = "Holdings: the Sept 22, 2026 statement"
    if trades:
        last = max(t["trade_date"] for t in trades)
        d = datetime.date.fromisoformat(last)
        base += f" plus trades recorded through {d.strftime('%b')} {d.day}"
        if any(t.get("estimated") for t in trades):
            base += " (some at the market price at the time of the trade, marked estimated)"
    if cash:
        d = datetime.date.fromisoformat(cash["as_of_utc"][:10])
        base += f". Cash is the balance reported on {d.strftime('%b')} {d.day}"
        not_counted = "Unrecorded fees are"
    else:
        not_counted = "Cash and unrecorded fees are"
    return (base + ". Dividends are included: they are worked out from public records (ex-dates and amounts x shares "
            "held). The only brokerage statement on record is from Sept 22, so they are not checked against a statement. "
            f"{not_counted} not included. The return since Sept 22 is time-weighted, "
            "so money moved by a trade is not counted as gain or loss. Educational display, not investment advice.")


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

    statement_value = sum(dec(r["statement_market_value"]) for r in statement.values())
    # SPY on the statement date is implied from its statement value (value / shares).
    spy_statement = (dec(statement["SPY"]["statement_market_value"]) / open_shares["SPY"]).quantize(Decimal("0.01"))
    history = [{"date": "2026-09-22", "as_of_utc": "2026-09-22T13:45:00Z", "value": statement_value, "spy": str(spy_statement),
                "kind": "statement", "note": "Sept 22 statement market value (PDF as of 9:45 AM ET)",
                # _w: value weight of each holding at this point (scorecard only; not in the payload)
                "_w": {s: dec(r["statement_market_value"]) / statement_value for s, r in statement.items()}}]
    history.append({**SEPT29, "value": dec(SEPT29["value"])})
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
        px = {q["symbol"]: dec(q["price"]) for q in snap["quotes"]}
        val = snapshot_value(held, snap["quotes"], latest)
        history.append({"date": latest[:10], "as_of_utc": latest, "_w": {s: held[s] * px[s] / val for s in held},
                        "value": val,
                        # A snapshot saved at or after the session's close is that session's close (by the clock).
                        "kind": "close" if closed or latest >= daily_mod.close_utc(extras.et_date(latest), load("xnys-calendar.json")) else "intraday",
                        "spy": next((q["price"] for q in snap["quotes"] if q["symbol"] == "SPY"), None),
                        "note": "Shares held then x saved quotes"})
    # Per point: cost held then, SPY position then, the outside flow since the previous point,
    # and the time-weighted return since the statement (flows count at the start of a period).
    today_et = max(q["provider_update_at_utc"] for q in current["quotes"])[:10]
    div_doc = load("dividends.json") if (SRC / "dividends.json").exists() else {"events": []}
    divs = extras.dividends_received(positions, div_doc["events"], today_et)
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
            twr_t = (1 + twr_t) * (pt["value"] + pt["div"] - prev["div"]) / (prev["value"] + pt["flow"]) - 1
        pt["twr"] = str(twr.quantize(Decimal("1e-8"), ROUND_HALF_UP))
        pt["twr_total"] = str(twr_t.quantize(Decimal("1e-8"), ROUND_HALF_UP))
        prev = pt
    score = scorecard_block(history, load("projections.json")["records"] if (SRC / "projections.json").exists() else [],
                            [d for d in divs if d["symbol"] == "SPY"])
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
    betas, risk_block = betas_and_risk(shares, current["quotes"], load("xnys-calendar.json"))
    all_lots, steps = lots_of(positions), avg_cost_steps(positions)
    holdings = []
    for sym in shares:
        prof = profiles.get(sym, {})
        h = {"symbol": sym, "name": names.get(sym, sym),
             "industry": prof.get("industry"), "type": prof.get("type"),
             "description": prof.get("description"), "ir_url": prof.get("investorRelationsUrl"),
             "tv_symbol": tv_symbols[sym],
             # Beta vs SPY over the past year of daily returns (tools/risk.py); not a dollar amount.
             "beta": betas[sym],
             # Six places so units x avg_cost reproduces total cost in the public build.
             "avg_cost": str((basis[sym] / shares[sym]).quantize(Decimal("1e-6"), ROUND_HALF_UP))}
        if sym in opened:
            h["opened"] = opened[sym]
        if stops.get(sym):
            st = stops[sym]
            h["stop"] = {"price": st["price"], "pct_below_buy": st.get("pct_below_buy"),
                         "rule": st.get("rule"), "kind": st.get("kind")}
        # Every buy is a lot; statement positions are one lot each with no date on record.
        h["lots"] = [{"id": l["id"], "date": l["date"], "date_note": l["date_note"], "executed_at_utc": l["executed_at_utc"],
                      "price": str(l["price"].quantize(Decimal("1e-4"), ROUND_HALF_UP)), "estimated": bool(l.get("estimated")),
                      "remaining_frac": str((l["remaining"] / l["shares"]).quantize(Decimal("1e-6"))),
                      **({} if public else {"shares": str(l["shares"]), "remaining": str(l["remaining"].normalize()),
                                            "cost": money(l["cost"]), "cost_remaining": money(l["cost_remaining"])})}
                     for l in all_lots.get(sym, []) if l["remaining"] > 0]
        h["spark"] = spark(sym)
        h["avg_cost_steps"] = [{"at_utc": at, "avg_cost": None if a is None else str(a.quantize(Decimal("1e-4"), ROUND_HALF_UP))}
                               for at, _, a in steps.get(sym, [])]
        if not public:
            h["shares"] = str(shares[sym])
            h["cost_basis"] = money(basis[sym])
        holdings.append(h)
    flows = [{"effective_utc": t["executed_at_utc"], "amount": trade_amount(t)} for t in trades]
    realized = realized_gains(positions)
    # Trade log for web/trades.html. The public build drops share counts and dollar amounts.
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
        if public:
            row["shares_units"] = str((dec(t["shares"]) / open_total_basis).quantize(Decimal("1e-12")))
        else:
            row |= {"shares": t["shares"], "fees": t.get("fees"), "amount": money(abs(trade_amount(t)))}
            if t.get("id") in gains:
                row |= {"realized_gain": money(gains[t["id"]]["gain"]), "cost_removed": money(gains[t["id"]]["cost"])}
        trade_log.append(row)

    if public:
        # Relative units let the page recompute weights from live prices without
        # revealing share counts or dollar size: units = shares / sum(shares * avg_cost).
        # The scale stays the statement's total cost, so units and the index do not move when
        # a trade is recorded; later trades show up as cost above 1.0 in these units.
        scale = open_total_basis
        u = lambda x: str((dec(x) / scale).quantize(Decimal("1e-12")))
        for h in holdings:
            h["units"] = u(shares[h["symbol"]])
        first = history[0]["value"]
        history = [{k: v for k, v in pt.items() if k not in ("value", "cost", "spy_shares", "spy_cost", "flow", "realized", "sold_cost", "div")} |
                   {"index": str((pt["value"] / first * 100).quantize(Decimal("0.000001"))),
                    "cost_units": u(pt["cost"]), "spy_units": u(pt["spy_shares"]), "spy_cost_units": u(pt["spy_cost"]),
                    "flow_units": u(pt["flow"]), "realized_units": u(pt["realized"]), "sold_cost_units": u(pt["sold_cost"]),
                    "div_units": u(pt["div"])}
                   for pt in history]
        flows = [{"effective_utc": f["effective_utc"], "amount_units": u(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain_units": u(r["gain"]), "cost_units": u(r["cost"])} for r in realized]
    else:
        for pt in history:
            for k in ("value", "cost", "spy_cost", "flow", "realized", "sold_cost", "div"):
                pt[k] = money(pt[k])
            pt["spy_shares"] = str(pt["spy_shares"])
        flows = [{"effective_utc": f["effective_utc"], "amount": money(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain": money(r["gain"]), "cost": money(r["cost"]), "proceeds": money(r["proceeds"])} for r in realized]

    # Sold symbols keep a quote for 90 days (tools/snapshot_quotes.py marks them "watch"); they are not holdings.
    calendar = load("xnys-calendar.json")
    price_history, history_warning = price_history_status(calendar)
    if history_warning:
        report_stale_history(history_warning)

    quotes = [{k: q[k] for k in ("symbol", "price", "previous_close", "provider_update_at_utc",
                                 "retrieved_at_utc", "session", "provider", "source_url")}
              for q in current["quotes"] if q["symbol"] in shares or (q["symbol"] == "SPY" and not q.get("watch"))]
    watch = extras.watch_block(positions, names, current["quotes"], current["collected_at_utc"])
    for w in watch:
        w["spark"] = spark(w["symbol"])
    moves = extras.moves_by_day(positions, names, None if public else positions.get("cash_reports"))
    dividends = divs
    projections = load("projections.json")["records"] if (SRC / "projections.json").exists() else []
    if public:
        u = lambda x: str((dec(x) / open_total_basis).quantize(Decimal("1e-12")))
        dividends = [{k: v for k, v in d.items() if k not in ("shares", "amount")} | {"amount_units": u(d["amount"])} for d in divs]
        for m in moves:
            m["sold_weights"] = {l["symbol"]: str((l["proceeds"] / m["proceeds"]).quantize(Decimal("1e-6"))) for l in m["legs"] if l["proceeds"] and m["proceeds"]}
            m["bought_weights"] = {l["symbol"]: str((l["bought"] / m["bought"]).quantize(Decimal("1e-6"))) for l in m["legs"] if l["bought"] and m["bought"]}
            m["funded_by_sales"] = str(min(Decimal(1), m["proceeds"] / m["bought"]).quantize(Decimal("1e-6"))) if m["bought"] else None
            for l in m["legs"]:
                l["realized_pct"] = str((l["realized"] / l["cost_sold"]).quantize(Decimal("1e-6"))) if l["cost_sold"] else None
                for k in ("shares_before", "shares_after", "cost_before", "cost_after", "bought", "proceeds", "realized", "cost_sold"):
                    l.pop(k)
                for k in ("lots_before", "lots_after"):
                    l[k] = [{"id": x["id"], "date": x["date"], "price": x["price"], "estimated": x["estimated"],
                             "remaining_frac": str((x["remaining"] / x["shares"]).quantize(Decimal("1e-6")))} for x in l[k]]
                l["trades"] = [{k: v for k, v in t.items() if k not in ("shares", "amount")} for t in l["trades"]]
            for k in ("bought", "proceeds", "from_cash", "realized", "cash_after", "cash"):
                m.pop(k)
    else:
        for m in moves:
            m["sold_weights"] = {l["symbol"]: str((l["proceeds"] / m["proceeds"]).quantize(Decimal("1e-6"))) for l in m["legs"] if l["proceeds"] and m["proceeds"]}
            m["bought_weights"] = {l["symbol"]: str((l["bought"] / m["bought"]).quantize(Decimal("1e-6"))) for l in m["legs"] if l["bought"] and m["bought"]}
            for l in m["legs"]:
                l["realized_pct"] = str((l["realized"] / l["cost_sold"]).quantize(Decimal("1e-6"))) if l["cost_sold"] else None

    cash = max(positions.get("cash_reports") or [], key=lambda c: c["as_of_utc"], default=None)
    payload = {
        "schema": "club-display.v1",
        "amounts": "hidden" if public else "shown",
        "club": {"name": "Investment Club", "org": "Golisano Institute"},
        "statement": {"date": "2026-09-22",
                      "value": None if public else money(statement_value),
                      "basis": None if public else money(open_total_basis),
                      "units_value": str((statement_value / open_total_basis).quantize(Decimal("1e-12")))
                      if public else None},
        "disclosure": disclosure(trades, None if public else cash),
        # Latest cash balance a member reported (full payload only). Not gain or loss.
        "cash": None if public or not cash else {"balance": money(cash["balance"]), "as_of_utc": cash["as_of_utc"]},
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
        # Lots, dividends, trade days, sold symbols and recorded projections (tools/extras.py).
        "dividends": dividends,
        "moves": moves,
        "watch": watch,
        "projections": projections,
        # Sept 22 baseline scorecard: actual vs the pace of analysts' targets and CAPM (tools/scorecard.py).
        "scorecard": score,
        # One point per trading day since the statement (tools/daily.py), valued from the same closing
        # prices as `history` wherever a saved closing snapshot exists (test_scorecard checks they agree).
        "daily": daily_block(positions, statement, load("xnys-calendar.json"), divs, public, open_total_basis, history_snaps + [current]),
        "calendar": calendar,
        # Newest daily close in web/data/history/SPY.json (the chart and risk figures use these files).
        "price_history": price_history,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, default=str), encoding="utf-8")
    write_version(ROOT / "web")
    print(f"wrote {out} ({'public' if public else 'full'}): "
          f"{len(holdings)} holdings, {len(history)} history points")


if __name__ == "__main__":
    args = sys.argv[1:]
    out = Path(args[args.index("--out") + 1]).resolve() if "--out" in args else OUT
    main(public="--public" in args, out=out)
