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
                                 -> percent-only payload, approximate (see public_view)

The public payload omits the data itself; hiding numbers with CSS is not enough
for a page anyone can open. Exact percentages are not enough either: exact weights or an
exact return series let anyone with public prices solve for the share counts. So every
number in the public payload is computed from coarse figures fixed once per holdings
period (weights to WEIGHT_STEPS, gains to the steps below) and public prices.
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

    A holdings period starts at the statement or at a trade time. Its reference prices are fixed for
    good when the period starts: the prices of the last saved point before the trade (saved points
    before a recorded trade never change, because build.py refuses a trade newer than the newest
    quote), and the trade price for a symbol bought at that moment. At those prices, and only there,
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
    base = "Holdings: the Sept 22, 2026 statement"
    if trades:
        last = max(t["trade_date"] for t in trades)
        d = datetime.date.fromisoformat(last)
        base += f" plus trades recorded through {d.strftime('%b')} {d.day}"
        est = [t for t in trades if t.get("estimated")]
        if any(t.get("fill_expected", True) for t in est):
            base += " (some at estimated prices until the brokerage fills are recorded)"
        elif est:
            base += " (some at estimated market prices)"
    if cash:
        d = datetime.date.fromisoformat(cash["as_of_utc"][:10])
        base += f". Cash is the balance reported on {d.strftime('%b')} {d.day}"
        not_counted = "Dividends and unrecorded fees are"
    else:
        not_counted = "Cash, dividends and unrecorded fees are"
    text = (base + f". {not_counted} not included. The all-saved-history "
            "return is time-weighted, so money moved by a trade is not counted as gain or loss. ")
    if approx:
        step = Decimal(approx["weight_step"]) * 100
        text += (f"Figures are approximate: weights are rounded to {step.normalize():f} point{'' if step == 1 else 's'} "
                 "and gains to 1% when the holdings change, so share counts and dollar amounts cannot be worked out. ")
    return text + "Educational display, not investment advice."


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
    if problems:
        raise SystemExit("data/source has problems; fix them and build again:\n  " + "\n  ".join(problems))

    statement_value = sum(dec(r["statement_market_value"]) for r in statement.values())
    # SPY on the statement date is implied from its statement value (value / shares).
    spy_statement = (dec(statement["SPY"]["statement_market_value"]) / open_shares["SPY"]).quantize(Decimal("0.01"))
    history = [{"date": "2026-09-22", "as_of_utc": "2026-09-22T13:45:00Z", "value": statement_value, "spy": str(spy_statement),
                "kind": "statement", "note": "Sept 22 statement market value (PDF as of 9:45 AM ET)",
                "_prices": {s: dec(r["statement_market_value"]) / open_shares[s] for s, r in statement.items()}}]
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
        history.append({"date": latest[:10], "as_of_utc": latest,
                        "value": snapshot_value(held, snap["quotes"], latest),
                        "kind": "close" if closed else "intraday",
                        "spy": next((q["price"] for q in snap["quotes"] if q["symbol"] == "SPY"), None),
                        "note": "Shares held then x saved quotes",
                        "_prices": {q["symbol"]: dec(q["price"]) for q in snap["quotes"]}})
    # Per point: cost held then, SPY position then, the outside flow since the previous point,
    # and the time-weighted return since the statement (flows count at the start of a period).
    twr, prev = Decimal(0), None
    for pt in history:
        held, cost = holdings_at(positions, pt["as_of_utc"])
        pt["cost"] = sum(cost.values())
        pt["spy_shares"] = held.get("SPY", Decimal(0))
        pt["spy_cost"] = cost.get("SPY", Decimal(0))
        pt["flow"] = flows_between(positions, prev["as_of_utc"], pt["as_of_utc"]) if prev else Decimal(0)
        sold = realized_gains(positions, pt["as_of_utc"])
        pt["realized"] = sum((r["gain"] for r in sold), Decimal(0))      # gain locked in by sales so far
        pt["sold_cost"] = sum((r["cost"] for r in sold), Decimal(0))     # cost basis those sales removed
        if prev:
            twr = (1 + twr) * pt["value"] / (prev["value"] + pt["flow"]) - 1
        pt["twr"] = str(twr.quantize(Decimal("1e-8"), ROUND_HALF_UP))
        prev = pt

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
    holdings = []
    for sym in shares:
        prof = profiles.get(sym, {})
        h = {"symbol": sym, "name": names.get(sym, sym),
             "industry": prof.get("industry"), "type": prof.get("type"),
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
        if not public:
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
            for k in ("value", "cost", "spy_cost", "flow", "realized", "sold_cost"):
                pt[k] = money(pt[k])
            pt["spy_shares"] = str(pt["spy_shares"])
        flows = [{"effective_utc": f["effective_utc"], "amount": money(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain": money(r["gain"]), "cost": money(r["cost"]), "proceeds": money(r["proceeds"])} for r in realized]

    calendar = load("xnys-calendar.json")
    price_history, history_warning = price_history_status(calendar)
    if history_warning:
        report_stale_history(history_warning)

    quotes = [{k: q[k] for k in ("symbol", "price", "previous_close", "provider_update_at_utc",
                                 "retrieved_at_utc", "session", "provider", "source_url")}
              for q in current["quotes"]]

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
