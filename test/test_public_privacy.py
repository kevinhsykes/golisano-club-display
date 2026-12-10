"""Attacks on the public payload (python3 build.py --public): can anyone recover the share counts or
the cost basis from it and public prices? Each attack must fail on the payload build.py writes, and
must succeed on the old format (relative "units" = shares / total cost), so the attacks are real.

Run with the other tests: python3 -m unittest discover -s test -p 'test_*.py'
Or attack a payload file:  python3 test/test_public_privacy.py web/data/portfolio.public.json
Run the tests against another payload file (e.g. the old format; they must fail there):
  CLUB_PUBLIC_PAYLOAD=old.json python3 -m unittest discover -s test -p 'test_public_privacy.py'
"""
import json
import os
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from holdings import holdings_at  # noqa: E402

TOL = 1e-6          # the integer-scale search from the bug report
MAX_K = 400


def truth():
    """Share counts and cost held now, statement cost, from data/source (the test knows; an attacker does not)."""
    positions = json.loads((ROOT / "data" / "source" / "positions.json").read_text())
    shares, cost = holdings_at(positions)
    statement = sum(Decimal(p["cost_basis"]) for p in positions["opening_positions"])
    return ({s: int(n) for s, n in shares.items()},
            {"cost now": float(sum(cost.values())), "statement cost": float(statement)})


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def prices_now(payload):
    return {q["symbol"]: float(q["price"]) for q in payload["quotes"]["items"]}


# ---------- attack 1: integer-scale search (the bug report) ----------
def integer_scale_attack(payload):
    """For every per-holding number (and that number over the holding's price): is there a scale that
    makes every holding a whole number? Returns {(field, scale): {symbol: count}} for each hit."""
    hs = payload["holdings"]
    px = prices_now(payload)
    hits = {}
    fields = {k for h in hs for k in h if all(num(x.get(k)) for x in hs)}
    for f in sorted(fields):
        for label, vals in ((f, {h["symbol"]: num(h[f]) for h in hs}),
                            (f"{f}/price", {h["symbol"]: num(h[f]) / px[h["symbol"]] for h in hs})):
            for anchor, av in vals.items():
                for k in range(1, MAX_K):
                    scale = k / av
                    if all(abs(v * scale - round(v * scale)) < TOL for v in vals.values()):
                        hits[(label, round(scale, 2))] = {s: round(v * scale) for s, v in vals.items()}
                        break
                else:
                    continue
                break
    return hits


# ---------- attack 2: share-ratio search within the published rounding ----------
def weights_view(payload):
    """(weights, reference prices, half-band) as an attacker reads them from either format."""
    if payload.get("approx"):
        ref = {s: float(p) for s, p in payload["approx"]["ref"]["prices"].items()}
        step = float(payload["approx"]["weight_step"])
        return {h["symbol"]: float(h["weight"]) for h in payload["holdings"]}, ref, step / 2
    px = prices_now(payload)
    v = {h["symbol"]: float(h["units"]) * px[h["symbol"]] for h in payload["holdings"]}
    total = sum(v.values())
    return {s: x / total for s, x in v.items()}, px, 1e-9


def true_value(payload, shares):
    """The true portfolio value at the prices the payload's weights are read at (attack 2)."""
    _, p, _ = weights_view(payload)
    return sum(shares[s] * p[s] for s in shares)


def share_ratio_attack(payload, v_lo=1e4, v_hi=1e6, steps=60):
    """Whole share counts n with n_i x p_i / V inside every weight band, for portfolio values V
    reached from each whole count of the highest-priced holding. Returns the set of distinct
    primitive count vectors found (an exact attack finds one) and the per-V ambiguity at the true V."""
    w, p, half = weights_view(payload)
    syms = sorted(w)
    top = max(syms, key=lambda s: p[s])
    found = set()
    for n_top in range(1, MAX_K):
        lo_w, hi_w = max(w[top] - half, 1e-12), w[top] + half
        v_a, v_b = n_top * p[top] / hi_w, n_top * p[top] / lo_w
        if v_b < v_lo or v_a > v_hi:
            continue
        for j in range(steps + 1):
            V = v_a + (v_b - v_a) * j / steps
            # The attacker's best guess at this value: the nearest whole count to each weight's centre.
            n = {s: max(1, round(V * w[s] / p[s])) for s in syms}
            if all(V * (w[s] - half) / p[s] - 1e-9 <= n[s] <= V * (w[s] + half) / p[s] + 1e-9 for s in syms):
                g = 0
                for x in n.values():
                    g = math.gcd(g, x)
                found.add(tuple(n[s] // g for s in syms))
    return syms, found


def ambiguity_at(payload, V):
    """log10 of the number of share-count vectors inside every weight band at portfolio value V."""
    w, p, half = weights_view(payload)
    total = 0.0
    for s in w:
        lo, hi = max(V * (w[s] - half) / p[s], 0.5), V * (w[s] + half) / p[s]
        c = math.floor(hi + 1e-9) - math.ceil(lo - 1e-9) + 1
        if c < 1:
            return None
        total += math.log10(c)
    return total


# ---------- attack 3: cost basis ----------
def cost_basis_attack(payload):
    """Every total cost the payload is consistent with: from a units scale (old format), or share
    counts from attack 2 times each holding's average cost (published or implied by its gain)."""
    out = set()
    for (label, scale), _ in integer_scale_attack(payload).items():
        if label == "units":
            out.add(scale)
    hs = {h["symbol"]: h for h in payload["holdings"]}
    if payload.get("approx"):
        ref = payload["approx"]["ref"]["prices"]
        avg = {s: float(ref[s]) / (1 + float(h["gain_at_ref"])) for s, h in hs.items()}
    else:
        avg = {s: float(h["avg_cost"]) for s, h in hs.items()}
    syms, found = share_ratio_attack(payload)
    for vec in found:
        out.add(round(sum(n * avg[s] for s, n in zip(syms, vec)), 2))
    return out


# ---------- attack 4: regression on a saved return series ----------
def solve_least_squares(rows, ys):
    """Exact least squares (normal equations in fractions); rows: list of price lists."""
    k = len(rows[0])
    a = [[Fraction(0)] * (k + 1) for _ in range(k)]
    for r, y in zip(rows, ys):
        for i in range(k):
            for j in range(k):
                a[i][j] += r[i] * r[j]
            a[i][k] += r[i] * y
    for c in range(k):
        piv = max(range(c, k), key=lambda i: abs(a[i][c]))
        a[c], a[piv] = a[piv], a[c]
        if a[c][c] == 0:
            return None
        for i in range(k):
            if i != c and a[i][c]:
                f = a[i][c] / a[c][c]
                a[i] = [x - f * y for x, y in zip(a[i], a[c])]
    return [float(a[i][k] / a[i][i]) for i in range(k)]


def daily_closes(symbols, days):
    closes = {}
    for s in symbols:
        f = ROOT / "web" / "data" / "history" / (s.replace("/", "-") + ".json")
        closes[s] = {c["date"]: Fraction(str(c["close"])) for c in json.loads(f.read_text())["closes"]}
    dates = sorted(set.intersection(*(set(c) for c in closes.values())))[-days:]
    return [[closes[s][d] for s in symbols] for d in dates]


def regression_attack(series, rows, symbols):
    """Fit series(t) = sum x_i p_i(t), then search a scale that makes every x_i a whole number."""
    x = solve_least_squares(rows, series)
    if x is None:
        return None
    for anchor in range(len(x)):
        for k in range(1, MAX_K):
            scale = k / x[anchor]
            if scale > 0 and all(abs(v * scale - round(v * scale)) < 0.05 for v in x):
                return {s: round(v * scale) for s, v in zip(symbols, x)}
    return None


def old_format(payload, shares, statement_cost):
    """The pre-fix public format, rebuilt from the true counts (for the positive controls)."""
    p = json.loads(json.dumps(payload))
    p.pop("approx", None)
    ref = payload["approx"]["ref"]["prices"]
    for h in p["holdings"]:
        s = h["symbol"]
        h["units"] = str(Decimal(shares[s]) / Decimal(str(statement_cost)))[:16]
        h["avg_cost"] = f"{float(ref[s]) / (1 + float(h['gain_at_ref'])):.6f}"
        for k in ("weight", "gain_at_ref"):
            h.pop(k)
    return p


class PublicPayloadAttacks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp(prefix="club-privacy-"))
        try:
            for d in ("tools", "data"):
                shutil.copytree(ROOT / d, tmp / d, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "web" / "data" / "history", tmp / "web" / "data" / "history")
            shutil.copy(ROOT / "build.py", tmp)
            r = subprocess.run([sys.executable, "build.py", "--public", "--out", str(tmp / "pub.json")], cwd=tmp,
                               capture_output=True, text=True)
            if r.returncode:
                raise AssertionError(r.stderr)
            cls.pub = json.loads((tmp / "pub.json").read_text())
        finally:
            shutil.rmtree(tmp)
        cls.shares, cls.costs = truth()
        cls.old = old_format(cls.pub, cls.shares, cls.costs["statement cost"])
        if os.environ.get("CLUB_PUBLIC_PAYLOAD"):
            cls.pub = json.loads(Path(os.environ["CLUB_PUBLIC_PAYLOAD"]).read_text())

    def is_truth(self, counts):
        return counts == self.shares

    # 1. integer-scale search
    def test_integer_scale_search_recovers_counts_from_the_old_format(self):
        hits = integer_scale_attack(self.old)
        self.assertTrue(any(self.is_truth(c) for c in hits.values()), "positive control: the attack must work")

    def test_integer_scale_search_fails_on_the_public_payload(self):
        hits = integer_scale_attack(self.pub)
        self.assertFalse(any(self.is_truth(c) for c in hits.values()), hits)

    # 2. share-ratio search
    def test_share_ratio_search_recovers_counts_from_the_old_format(self):
        syms, found = share_ratio_attack(self.old)
        self.assertEqual(found, {tuple(self.shares[s] for s in syms)}, "exact weights: one answer, the true counts")

    def test_share_ratio_search_fails_on_the_public_payload(self):
        syms, found = share_ratio_attack(self.pub)
        true = tuple(self.shares[s] for s in syms)
        # Many share-count vectors fit the 1-point weight bands, at many portfolio values.
        self.assertGreater(len(found), 1000, "the rounded weights must not narrow the counts down")
        # Even told the true portfolio value, the attacker has millions of count vectors to choose from.
        v_true = true_value(self.pub, self.shares)
        self.assertGreater(ambiguity_at(self.pub, v_true), 6)
        # Every portfolio value from the true one up to three times it fits, so the value is not pinned either
        # (any V with V x step >= the highest price fits: each band then spans at least one whole share).
        for f in [1 + i / 100 for i in range(201)]:
            self.assertIsNotNone(ambiguity_at(self.pub, v_true * f), f"V = {f:.2f} x true does not fit")
        self.assertNotEqual(found, {true})

    def test_the_weight_step_covers_a_whole_share_of_the_highest_price(self):
        # The reason the share-ratio search fails: value x step >= the highest share price (build.py WEIGHT_STEPS).
        _, p, half = weights_view(self.pub)
        self.assertGreaterEqual(true_value(self.pub, self.shares) * 2 * half, max(p.values()))

    # 3. cost basis
    def test_cost_basis_recovered_from_the_old_format(self):
        got = cost_basis_attack(self.old)
        self.assertTrue(any(abs(c - self.costs["statement cost"]) < 0.01 for c in got), got)

    def test_cost_basis_not_recovered_from_the_public_payload(self):
        got = cost_basis_attack(self.pub)
        self.assertGreater(max(got) / min(got), 2, "the candidates must span a wide range")
        # Some candidate lands near the truth by chance; what matters is that nothing singles it out.
        near = [c for c in got if any(abs(c - t) < 1 for t in self.costs.values())]
        self.assertLess(len(near) / len(got), 0.01)

    # 4. regression on a year of saved closes
    def test_exact_return_series_gives_counts_after_a_year_but_the_model_series_does_not(self):
        syms = sorted(self.shares)
        rows = daily_closes(syms, 250)
        n = [self.shares[s] for s in syms]
        v0 = sum(x * y for x, y in zip(n, rows[0]))
        exact = [Fraction(str(round(float(sum(x * y for x, y in zip(n, r)) / v0), 8))) for r in rows]   # twr, 8 places
        self.assertTrue(self.is_truth(regression_attack(exact, rows, syms)), "positive control: an exact series leaks")
        # What the public payload's history is: its published weights moved by prices (build.py public_view).
        w, ref, _ = weights_view(self.pub)
        model = [Fraction(str(round(sum(w[s] * float(r[i]) / ref[s] for i, s in enumerate(syms)) / sum(w.values()), 8)))
                 for r in rows]
        self.assertFalse(self.is_truth(regression_attack(model, rows, syms)))

    def test_rebuilds_publish_the_same_rounded_figures(self):
        # Re-rounding at every 15-minute refresh would leak: each boundary crossing is an equation.
        a = self.pub.get("approx")
        self.assertIsNotNone(a, "no fixed reference prices: every rebuild rounds again")
        self.assertLess(a["ref"]["prices_as_of_utc"], a["ref"]["start_utc"])
        self.assertLessEqual(a["ref"]["prices_as_of_utc"], max(q["provider_update_at_utc"] for q in self.pub["quotes"]["items"]))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].endswith(".json"):
        payload = json.loads(Path(sys.argv[1]).read_text())
        shares, costs = truth()
        hits = integer_scale_attack(payload)
        print(f"1. integer-scale search: {len(hits)} scale(s) give whole numbers; true counts recovered: "
              f"{any(c == shares for c in hits.values())}")
        for (label, scale), c in list(hits.items())[:3]:
            print(f"   {label} x {scale}: {c}")
        syms, found = share_ratio_attack(payload)
        print(f"2. share-ratio search: {len(found)} distinct count vector(s) fit; "
              f"unique and true: {found == {tuple(shares[s] for s in syms)}}")
        got = cost_basis_attack(payload)
        print(f"3. cost basis: {len(got)} candidate(s), from ${min(got):,.2f} to ${max(got):,.2f}; "
              f"every candidate is a true cost ({', '.join(f'{k} ${v:,.2f}' for k, v in costs.items())}): "
              f"{all(any(abs(c - v) < 0.01 for v in costs.values()) for c in got)}")
        sys.exit(0)
    unittest.main()
