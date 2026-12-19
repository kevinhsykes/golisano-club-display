"""Build web/data/portfolio.json for the TV and Canvas views.

Inputs live in data/source/ (copied from the KPC personal-portfolio repo):
  positions.json, statement-20260922.csv, quotes-current.json, exit-quotes.json,
  historical-quotes.json, instrument-profiles.json, xnys-calendar.json,
  dividends.json, projections.json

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
from holdings import holdings_at, transactions, trade_amount, flows_between, realized_gains, exited_symbols  # noqa: E402
import risk  # noqa: E402
import lots as lots_mod  # noqa: E402
import moves as moves_mod  # noqa: E402
import qr as qr_mod  # noqa: E402
SRC = ROOT / "data" / "source"
HISTORY = ROOT / "web" / "data" / "history"
OUT = ROOT / "web" / "data" / "portfolio.json"

# Where the site is served from. The QR code on the TV has to be an absolute address: a phone
# cannot resolve a relative path. Override with CLUB_SITE_URL when the site moves.
SITE_URL = os.environ.get("CLUB_SITE_URL", "https://kevinhsykes.github.io/golisano-club-display/").rstrip("/")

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


def lots_block(positions, scale, public):
    """Open lots per holding. The statement lot has no purchase date and says so."""
    out = {}
    for sym, rows in lots_mod.lots_at(positions).items():
        items = []
        for l in rows:
            row = {"id": l["id"], "kind": l["kind"], "trade_date": l["trade_date"], "date_known": l["date_known"],
                   "acquired_at_utc": l["acquired_at_utc"], "price": money6(l["price"]),
                   "source": l["source"], "trade_id": l["trade_id"],
                   "fees": None if l["fees"] is None else money(l["fees"])}
            if public:
                row["units"] = units(l["shares"], scale)
                row["cost_units"] = units(l["cost"], scale)
            else:
                row["shares"] = str(l["shares"].quantize(Decimal("0.000001"), ROUND_HALF_UP))
                row["cost"] = money(l["cost"])
            items.append(row)
        out[sym] = items
    return out


def money6(x):
    return str(dec(x).quantize(Decimal("0.000001"), ROUND_HALF_UP))


def units(x, scale):
    return str((dec(x) / scale).quantize(Decimal("1e-12"), ROUND_HALF_UP))


def dividends_block(positions, scale, public):
    """Dividends since the Sept 22 statement: shares held on each ex-date times the per-share amount.

    Shares held are read at the start of the ex-date, which is the close of the day before: a
    share must be owned before the ex-date to earn the dividend.
    """
    path = SRC / "dividends.json"
    if not path.exists():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    rows, not_counted, by_symbol, total = [], [], {}, Decimal(0)
    for r in doc["rows"]:
        held, _ = holdings_at(positions, f"{r['ex_date']}T00:00:00Z")
        shares = held.get(r["symbol"], Decimal(0))
        gross = shares * dec(r["amount_per_share"])
        base = {"symbol": r["symbol"], "ex_date": r["ex_date"], "pay_date": r.get("pay_date"),
                "record_date": r.get("record_date"), "amount_per_share": r["amount_per_share"],
                "source": r["source"], "source_url": r["source_url"],
                "pay_date_source": r.get("pay_date_source"), "pay_date_source_url": r.get("pay_date_source_url"),
                "note": r.get("note")}
        if shares <= 0:
            not_counted.append({**base, "reason": "the club held no shares on this ex-date"})
            continue
        if public:
            rows.append({**base, "units": units(shares, scale), "gross_units": units(gross, scale)})
        else:
            rows.append({**base, "shares_held": money6(shares), "gross": money(gross)})
        by_symbol[r["symbol"]] = by_symbol.get(r["symbol"], Decimal(0)) + gross
        total += gross
    block = {
        "since": doc["since"], "retrieved_at_utc": doc["retrieved_at_utc"], "method": doc["method"],
        "rows": rows, "not_counted": not_counted,
        "by_symbol": {s: (units(v, scale) if public else money(v)) for s, v in sorted(by_symbol.items())},
        "disagreements": doc.get("disagreements") or [],
    }
    if public:
        block["total_units"] = units(total, scale)
    else:
        block["total"] = money(total)
    return block


def exits_block(positions, names, current, scale, public):
    """Sold-out positions with what the stock did after the sale, and what the money went into."""
    path = SRC / "exit-quotes.json"
    quotes = {q["symbol"]: q for q in json.loads(path.read_text(encoding="utf-8"))["quotes"]} if path.exists() else {}
    wanted = set(exited_symbols(positions))
    days = moves_mod.trade_days(positions, names=names)
    by_day = {d["trade_date"]: d for d in days}
    gains = {r["id"]: r for r in realized_gains(positions)}
    out = []
    for t in transactions(positions):
        if t["type"] != "sell" or t["symbol"] not in wanted:
            continue
        sym = t["symbol"]
        g = gains.get(t.get("id"))
        q = quotes.get(sym)
        price_now = dec(q["price"]) if q else None
        day = by_day.get(t["trade_date"])
        into = []
        if day:
            for row in moves_mod.reallocation(day):
                if row["from_symbol"] != sym:
                    continue
                buy = next((b for b in day["buys"] if b["symbol"] == row["to_symbol"]), None)
                if not buy:
                    continue
                bp = dec(buy["price"])
                into.append({"symbol": row["to_symbol"],
                             "shares": None if public else buy["shares"],
                             "shares_units": units(buy["shares"], scale) if public else None,
                             "price": buy["price"],
                             "since_buy": str(((dec(current[buy["symbol"]]["price"]) / bp - 1).quantize(Decimal("0.0001"), ROUND_HALF_UP)))
                             if buy["symbol"] in current else None,
                             "amount": row["amount"] if not public else None,
                             "amount_units": units(row["amount"], scale) if public else None})
        row = {"symbol": sym, "name": names.get(sym, sym), "sale_id": t.get("id"),
               "exit_date": t["trade_date"], "executed_at_utc": t["executed_at_utc"],
               "exit_price": t["price"], "estimated": bool(t.get("estimated")),
               "price_note": t.get("price_note"),
               "price_now": None if price_now is None else str(price_now),
               "quote_time_utc": q["provider_update_at_utc"] if q else None,
               "since_exit": None if price_now is None else str(((price_now / dec(t["price"]) - 1).quantize(Decimal("0.0001"), ROUND_HALF_UP))),
               "days_since_exit": None if price_now is None else
               str((datetime.date.fromisoformat(q["provider_update_at_utc"][:10]) - datetime.date.fromisoformat(t["trade_date"])).days),
               "into": into,
               "source": t.get("source")}
        if public:
            row |= {"shares_sold_units": units(t["shares"], scale),
                    "proceeds_units": units(-trade_amount(t), scale),
                    "cost_removed_units": units(g["cost"], scale) if g else None,
                    "realized_gain_units": units(g["gain"], scale) if g else None}
        else:
            row |= {"shares_sold": t["shares"], "proceeds": money(-trade_amount(t)),
                    "cost_removed": money(g["cost"]) if g else None,
                    "realized_gain": money(g["gain"]) if g else None}
        out.append(row)
    return out


def projections_block(shares, quotes, betas, risk_block, dividends, public):
    """Analyst targets and CAPM expected returns, then how the actual result compares with each record.

    Every current holding gets a row. A holding with no published target (an ETF) keeps its beta
    and its CAPM expected return and says the target is not published; the portfolio figures report
    how much of the portfolio the analysts cover, so a weighted average is never read as covering
    everything.
    """
    path = SRC / "projections.json"
    if not path.exists():
        return None
    doc = json.loads(path.read_text(encoding="utf-8"))
    records = doc.get("records") or []
    if not records:
        return None
    price = {q["symbol"]: dec(q["price"]) for q in quotes}
    total_value = sum((shares[s] * price[s] for s in shares), Decimal(0))
    newest = max(q["provider_update_at_utc"] for q in quotes)
    div_rows = (dividends or {}).get("rows") or []

    def capm(inputs, beta):
        rf, mrp = dec(inputs["risk_free_rate"]["value"]), dec(inputs["market_risk_premium"]["value"])
        return None if beta is None else rf + dec(beta) * mrp

    def weight(sym):
        return shares[sym] * price[sym] / total_value

    latest = records[-1]
    targets = {t["symbol"]: t for t in latest["targets"]}
    holdings_rows, covered, capm_covered = [], Decimal(0), Decimal(0)
    for sym in shares:
        t = targets.get(sym)
        b = betas.get(sym)
        w = weight(sym)
        expected = capm(latest["inputs"], b)
        if expected is not None:
            capm_covered += w
        row = {"symbol": sym, "price": str(price[sym]), "weight": str(w.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
               "beta": b, "capm_expected": None if expected is None else str(capr(expected))}
        if t:
            covered += w
            row |= {"target_mean": str(dec(t["target_mean"])),
                    "target_low": t.get("target_low") and str(dec(t["target_low"])),
                    "target_median": t.get("target_median") and str(dec(t["target_median"])),
                    "target_high": t.get("target_high") and str(dec(t["target_high"])),
                    "analysts": t.get("analysts"), "consensus": t.get("consensus"), "polled_by": t.get("polled_by"),
                    "implied_return": str(capr(dec(t["target_mean"]) / price[sym] - 1)),
                    "source": t.get("source"), "source_url": t.get("source_url")}
        else:
            row |= {"target_mean": None, "implied_return": None, "analysts": None, "consensus": None,
                    "note": "no analyst target is published for this holding"}
        holdings_rows.append(row)
    port_beta = dec(risk_block["portfolio_beta"]) if risk_block.get("portfolio_beta") else None
    implied_weighted = (sum((dec(r["weight"]) * dec(r["implied_return"]) for r in holdings_rows if r["implied_return"]), Decimal(0)) / covered
                        if covered else None)
    capm_weighted = (sum((dec(r["weight"]) * dec(r["capm_expected"]) for r in holdings_rows if r["capm_expected"]), Decimal(0)) / capm_covered
                     if capm_covered else None)
    out = {
        "latest": {
            "record_date": latest["record_date"], "recorded_at_utc": latest["recorded_at_utc"],
            "inputs": latest["inputs"], "holdings": holdings_rows,
            "portfolio": {
                "beta": risk_block.get("portfolio_beta"),
                "capm_expected": None if port_beta is None else str(capr(capm(latest["inputs"], port_beta))),
                "capm_weighted": None if capm_weighted is None else str(capr(capm_weighted)),
                "capm_coverage_weight": str(capm_covered.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
                "analyst_implied": None if implied_weighted is None else str(capr(implied_weighted)),
                "analyst_coverage_weight": str(covered.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            },
        },
        "tracking": [],
        "method": doc.get("method"),
    }
    for rec in records:
        days = (datetime.date.fromisoformat(newest[:10]) - datetime.date.fromisoformat(rec["record_date"])).days
        rec_targets = {t["symbol"]: t for t in rec["targets"]}
        rows = []
        for sym in shares:
            start = dec(rec_targets[sym]["price_at_record"]) if sym in rec_targets else None
            now = price[sym]
            w = weight(sym)
            div_amt = Decimal(0) if public else sum(
                (dec(d["gross"]) for d in div_rows if d["symbol"] == sym and d["ex_date"] > rec["record_date"]), Decimal(0))
            rows.append({"symbol": sym, "weight": w,
                         "actual_price": (now / start - 1) if start else None,
                         "actual_total": ((now - start + div_amt) / start) if start else None,
                         "predicted_analyst": (dec(rec_targets[sym]["target_mean"]) / start - 1) if start else None,
                         "predicted_capm": capm(rec["inputs"], betas.get(sym))})
        if not rows:
            continue

        def agg(key):
            got = [r for r in rows if r[key] is not None]
            total_w = sum((r["weight"] for r in got), Decimal(0))
            if not got or total_w <= 0:
                return None, None
            return sum((r["weight"] * r[key] for r in got), Decimal(0)) / total_w, total_w

        pa, wa = agg("predicted_analyst")
        pc, wc = agg("predicted_capm")
        ap, wap = agg("actual_price")
        at, wat = agg("actual_total")
        out["tracking"].append({
            "record_date": rec["record_date"], "days": days,
            "predicted_analyst": None if pa is None else str(capr(pa)),
            "analyst_coverage_weight": None if wa is None else str(wa.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            "predicted_capm": None if pc is None else str(capr(pc)),
            "capm_coverage_weight": None if wc is None else str(wc.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            "actual_price_return": None if ap is None else str(capr(ap)),
            "actual_total_return": None if at is None else str(capr(at)),
            "note": ("Weighted by current market value. Dividends are counted in the total return, not in the price return."
                     if not public else "Weighted by current market value. Price return only in the public build."),
        })
    return out


def capr(x, places="0.0001"):
    """Quantize a return for the payload."""
    return dec(x).quantize(Decimal(places), ROUND_HALF_UP)


def moves_block(positions, names, kinds, scale, public, site_url):
    """One entry per trade date, newest first, with the QR code for the latest day."""
    days = moves_mod.trade_days(positions, names=names, kinds=kinds)
    out = []
    for d in days:
        row = {k: d[k] for k in ("trade_date", "executed_at_utc", "time_note", "headline", "why", "has_estimates")}
        row["reallocation"] = [{**r, "amount": None if public else r["amount"],
                                "amount_units": units(r["amount"], scale) if public else None}
                               for r in moves_mod.reallocation(d)]
        if public:
            row["proceeds_units"] = units(d["proceeds"], scale)
            row["purchases_units"] = units(d["purchases"], scale)
            row["cash_delta_units"] = units(d["cash_delta"], scale)
            row["realized_total_units"] = units(d["realized_total"], scale)
            row["cash_after"] = None
            strip = ("amount", "before", "after", "source", "price_note", "shares")
            row["buys"] = [{**{k: v for k, v in b.items() if k not in strip},
                            "shares_units": units(b["shares"], scale),
                            "amount_units": units(b["amount"], scale),
                            "before": _units_pos(b["before"], scale), "after": _units_pos(b["after"], scale)}
                           for b in d["buys"]]
            row["sells"] = [{**{k: v for k, v in s.items() if k not in strip + ("proceeds", "cost_removed", "realized_gain")},
                             "shares_units": units(s["shares"], scale),
                             "proceeds_units": units(s["proceeds"], scale),
                             "cost_removed_units": units(s["cost_removed"], scale) if s["cost_removed"] else None,
                             "realized_gain_units": units(s["realized_gain"], scale) if s["realized_gain"] else None,
                             "realized_pct": s["realized_pct"],
                             "before": _units_pos(s["before"], scale), "after": _units_pos(s["after"], scale)}
                            for s in d["sells"]]
        else:
            row["proceeds"] = d["proceeds"]
            row["purchases"] = d["purchases"]
            row["fees"] = d["fees"]
            row["cash_delta"] = d["cash_delta"]
            row["realized_total"] = d["realized_total"]
            row["cash_after"] = d["cash_after"]
            row["buys"] = d["buys"]
            row["sells"] = d["sells"]
        out.append(row)
    if not out:
        return {"days": [], "qr": None}
    latest = out[0]["trade_date"]
    url = f"{site_url}/moves.html?d={latest}"
    return {"days": out, "qr": {"latest_day": latest, "url": url, "svg": qr_mod.svg(url, title="Open the trade memo")}}


def _units_pos(pos, scale):
    """A before/after position in relative units for the public build."""
    if pos.get("avg_cost") is None:
        return {"units": "0", "avg_cost": None}
    return {"units": units(pos["shares"], scale), "avg_cost": pos["avg_cost"]}


def disclosure(trades, cash=None):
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
    return (base + f". {not_counted} not included. Return since Sept 22 is "
            "time-weighted, so money moved by a trade is not counted as gain or loss. "
            "Educational display, not investment advice.")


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
                "kind": "statement", "note": "Sept 22 statement market value (PDF as of 9:45 AM ET)"}]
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
                        "note": "Shares held then x saved quotes"})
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
    kinds = {s: p.get("type") for s, p in profiles.items()}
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
        history = [{k: v for k, v in pt.items() if k not in ("value", "cost", "spy_shares", "spy_cost", "flow", "realized", "sold_cost")} |
                   {"index": str((pt["value"] / first * 100).quantize(Decimal("0.000001"))),
                    "cost_units": u(pt["cost"]), "spy_units": u(pt["spy_shares"]), "spy_cost_units": u(pt["spy_cost"]),
                    "flow_units": u(pt["flow"]), "realized_units": u(pt["realized"]), "sold_cost_units": u(pt["sold_cost"])}
                   for pt in history]
        flows = [{"effective_utc": f["effective_utc"], "amount_units": u(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain_units": u(r["gain"]), "cost_units": u(r["cost"])} for r in realized]
    else:
        for pt in history:
            for k in ("value", "cost", "spy_cost", "flow", "realized", "sold_cost"):
                pt[k] = money(pt[k])
            pt["spy_shares"] = str(pt["spy_shares"])
        flows = [{"effective_utc": f["effective_utc"], "amount": money(f["amount"])} for f in flows]
        realized = [{"symbol": r["symbol"], "executed_at_utc": r["executed_at_utc"], "estimated": r["estimated"],
                     "gain": money(r["gain"]), "cost": money(r["cost"]), "proceeds": money(r["proceeds"])} for r in realized]

    quotes = [{k: q[k] for k in ("symbol", "price", "previous_close", "provider_update_at_utc",
                                 "retrieved_at_utc", "session", "provider", "source_url")}
              for q in current["quotes"]]

    # Everything below is derived from the same recorded rows as the figures above.
    quote_by_symbol = {q["symbol"]: q for q in current["quotes"]}
    dividends = dividends_block(positions, open_total_basis, public)
    extra = {
        "lots": lots_block(positions, open_total_basis, public),
        "dividends": dividends,
        "exits": exits_block(positions, names, quote_by_symbol, open_total_basis, public),
        "projections": projections_block(shares, current["quotes"], betas, risk_block, dividends, public),
        "moves": moves_block(positions, names, kinds, open_total_basis, public, SITE_URL),
        "site_url": SITE_URL,
    }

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
        # Lots, dividends, exits, projections and trade days, all derived from recorded rows.
        **extra,
        "calendar": load("xnys-calendar.json"),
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
