"""Record what analysts and beta predict, then check it against what happened.

Each run of build.py records one projection: for every holding, the analysts' consensus
12-month target and its implied return, and a CAPM expected return (risk-free rate + beta x
market risk premium). The file is append-only, so a later run can compare the prediction with
the actual return since the day it was made.

    from projections import record, tracking
    doc = record(path, "2026-12-09", rates, rows)
    tracking(doc, history_dir, prices, "2026-12-09")
"""
import datetime
import json
from decimal import Decimal
from pathlib import Path

from risk import load_closes


def capm(beta, rf, mrp):
    """Expected return: rf + beta x mrp. None without a beta."""
    if beta is None:
        return None
    return float(rf) + float(beta) * float(mrp)


def record(path, today, rates, rows):
    """Append today's projection unless the file already has one for today. Returns the document.

    `rows` are dicts with symbol, price, weight, target (or None), beta (or None)."""
    path = Path(path)
    doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"schema": "club-projections.v1", "projections": []}
    if any(p["date"] == today for p in doc["projections"]):
        return doc
    rf = rates["risk_free"]["value"]
    mrp = rates["market_risk_premium"]["value"]
    holdings = {}
    for r in rows:
        target = r.get("target")
        b = r.get("beta")
        holdings[r["symbol"]] = {
            "price": f"{float(r['price']):.2f}",
            "weight": f"{float(r['weight']):.6f}",
            "target": target,
            "target_return": None if not target else f"{float(target) / float(r['price']) - 1:.6f}",
            "beta": b,
            "capm_return": None if b is None else f"{capm(b, rf, mrp):.6f}",
        }
    doc["projections"].append({
        "date": today,
        "risk_free": rf, "market_risk_premium": mrp,
        "inputs": {"risk_free": rates["risk_free"], "market_risk_premium": rates["market_risk_premium"]},
        "holdings": holdings,
    })
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


def _close_on(history_dir, symbol, ymd, calendar=None):
    """The last close on or before `ymd`, from the saved daily closes."""
    pts = load_closes(history_dir, symbol, calendar)
    if not pts:
        return None
    before = [p for p in pts if p[0].isoformat() <= ymd]
    return before[-1][1] if before else None


def tracking(doc, history_dir, prices, today, calendar=None):
    """How each recorded projection has done so far.

    For every projection, the weighted predicted return (analysts' target and CAPM) against the
    weighted actual price return since the projection date. Weights are the projection's own, so
    a later trade does not rewrite the test."""
    out = []
    for p in doc.get("projections") or []:
        days = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(p["date"])).days
        if days <= 0:
            continue
        actual = pred_t = pred_c = 0.0
        wt = wc = 0.0
        covered = 0
        for sym, h in p["holdings"].items():
            then = _close_on(history_dir, sym, p["date"], calendar)
            now = prices.get(sym)
            if not then or not now:
                continue
            covered += 1
            w = float(h["weight"])
            r = float(now) / then - 1
            actual += w * r
            if h.get("target_return") is not None:
                pred_t += w * float(h["target_return"])
                wt += w
            if h.get("capm_return") is not None:
                pred_c += w * float(h["capm_return"])
                wc += w
        if not covered:
            continue
        out.append({
            "date": p["date"], "days": days, "covered": covered,
            "actual": f"{actual:.6f}",
            "target": f"{pred_t / wt:.6f}" if wt else None,
            "capm": f"{pred_c / wc:.6f}" if wc else None,
            "vs_target": f"{actual - pred_t / wt:.6f}" if wt else None,
            "vs_capm": f"{actual - pred_c / wc:.6f}" if wc else None,
        })
    return out


def portfolio_expected(rows, rf, mrp):
    """Weighted target return and weighted CAPM return over the holdings that have each."""
    wt = wc = t = c = 0.0
    for r in rows:
        w = float(r["weight"])
        if r.get("target"):
            t += w * (float(r["target"]) / float(r["price"]) - 1)
            wt += w
        if r.get("beta") is not None:
            c += w * capm(r["beta"], rf, mrp)
            wc += w
    return (t / wt if wt else None), (c / wc if wc else None), wt, wc
