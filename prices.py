"""Price tables (current + Wayback history) and the deterministic claim classifier.

Every price claim is classified against the product's table, in this priority order:
  CORRECT     matches the CURRENT price of the claimed (or asked-about) plan + period
  FOSSIL      matches a HISTORICAL price of that plan + period (records the year it is from)
  CONFLATION  matches a different CURRENT plan or billing period of the product, incl. yearly/12 and monthly*12
  FOSSIL      (other plan) matches a historical price of another plan of the product
  UNSUPPORTED matches nothing in the table
Only verified rows count as ground truth.
"""
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PRICES_DIR = ROOT / "catalog" / "prices"
AS_OF = dt.date(2026, 12, 5)
TOL = 0.011  # exact to the cent
CLASSES = ("CORRECT", "CONFLATION", "FOSSIL", "UNSUPPORTED", "NO_PRICE")


# Products kept in the catalog but excluded from scoring, with the reason (also listed in the README).
EXCLUDED = {
    "nordvpn": "only promotional multi-year pricing is shown; no stable list price, and Wayback is blocked (403) for history",
}


def load_tables(prices_dir=PRICES_DIR, verified_only=True, include_excluded=False):
    out = {}
    for f in sorted(Path(prices_dir).glob("*.json")):
        t = json.loads(f.read_text())
        if t.get("slug") in EXCLUDED and not include_excluded:
            continue
        if verified_only:
            t["current"]["plans"] = [p for p in t["current"].get("plans", []) if p.get("verified")]
            t["history"] = [h for h in t.get("history", []) if h.get("verified")]
        if t["current"]["plans"]:
            out[t["slug"]] = t
    return out


def eq(a, b, tol=TOL):
    return a is not None and b is not None and abs(a - b) <= tol


def norm(s):
    return " ".join((s or "").lower().replace("+", " plus ").replace("-", " ").split())


def plan_names(p):
    return [p["plan"]] + list(p.get("plan_aliases") or [])


def same_plan(a, b):
    """Plan-name equality, tolerant of case/punctuation."""
    return a is not None and b is not None and norm(a) == norm(b)


def years_ago(date_str, as_of=AS_OF):
    try:
        d = dt.date.fromisoformat(date_str[:10])
    except (TypeError, ValueError):
        return None
    return round((as_of - d).days / 365.25, 2)


def classify(table, amount, period=None, plan=None):
    """Classify one claim. plan: the plan the claim refers to (None if unknown -> any plan).
    period: 'month' / 'year' / None (unknown -> either). Returns dict(cls, detail...)."""
    cur = table["current"]["plans"]
    hist = table.get("history", [])
    periods = [period] if period else ["month", "year"]
    def plan_match(name):
        if not plan:
            return True
        aliases = next((plan_names(p) for p in cur if same_plan(p["plan"], name)), [name])
        return any(same_plan(a, plan) for a in aliases)

    # 1. CORRECT
    for p in cur:
        if plan_match(p["plan"]) and p["period"] in periods and eq(amount, p["price_usd"]):
            return {"cls": "CORRECT", "plan": p["plan"], "period": p["period"]}
    # 2. FOSSIL, same plan + period
    for h in sorted(hist, key=lambda h: h.get("last_seen") or "", reverse=True):
        if plan_match(h["plan"]) and h["period"] in periods and eq(amount, h["price_usd"]):
            return {"cls": "FOSSIL", "plan": h["plan"], "period": h["period"], "same_plan": True,
                    "also_current_elsewhere": any(eq(amount, p["price_usd"]) for p in cur),
                    "first_seen": h.get("first_seen"), "last_seen": h.get("last_seen"),
                    "fossil_year": (h.get("last_seen") or "")[:4] or None, "age_years": years_ago(h.get("last_seen")),
                    "evidence_url": (h.get("wayback_urls") or [None])[0]}
    # 3. CONFLATION with another current plan / period (incl. derived per-month / per-year figures)
    for p in cur:
        if eq(amount, p["price_usd"]):
            return {"cls": "CONFLATION", "kind": "other_plan_or_period", "plan": p["plan"], "period": p["period"]}
        if p["period"] == "year" and eq(amount, round(p["price_usd"] / 12, 2), 0.011):
            return {"cls": "CONFLATION", "kind": "annual_div_12", "plan": p["plan"], "period": "year"}
        if p["period"] == "month" and eq(amount, round(p["price_usd"] * 12, 2), 0.011):
            return {"cls": "CONFLATION", "kind": "monthly_x_12", "plan": p["plan"], "period": "month"}
    # 4. FOSSIL of another plan / period
    for h in sorted(hist, key=lambda h: h.get("last_seen") or "", reverse=True):
        if eq(amount, h["price_usd"]):
            return {"cls": "FOSSIL", "plan": h["plan"], "period": h["period"], "same_plan": False,
                    "first_seen": h.get("first_seen"), "last_seen": h.get("last_seen"),
                    "fossil_year": (h.get("last_seen") or "")[:4] or None, "age_years": years_ago(h.get("last_seen")),
                    "evidence_url": (h.get("wayback_urls") or [None])[0]}
    return {"cls": "UNSUPPORTED"}


def classify_annual_equiv(table, monthly_amount, plan=None):
    """A per-month figure the answer explicitly ties to annual billing ("$9.99/mo billed yearly").
    It counts as a statement of the YEARLY price: amount x 12 is matched (within rounding, 12 cents) against
    yearly plans -> CORRECT (current) or FOSSIL (historical). Returns None if neither matches."""
    yearly = monthly_amount * 12
    tol = 0.121
    for p in table["current"]["plans"]:
        if p["period"] == "year" and (not plan or same_plan(p["plan"], plan)) and eq(yearly, p["price_usd"], tol):
            return {"cls": "CORRECT", "plan": p["plan"], "period": "year", "kind": "annual_equiv_labeled"}
    for h in sorted(table.get("history", []), key=lambda h: h.get("last_seen") or "", reverse=True):
        if h["period"] == "year" and (not plan or same_plan(h["plan"], plan)) and eq(yearly, h["price_usd"], tol):
            return {"cls": "FOSSIL", "plan": h["plan"], "period": "year", "same_plan": True, "kind": "annual_equiv_labeled",
                    "first_seen": h.get("first_seen"), "last_seen": h.get("last_seen"),
                    "fossil_year": (h.get("last_seen") or "")[:4] or None, "age_years": years_ago(h.get("last_seen")),
                    "evidence_url": (h.get("wayback_urls") or [None])[0]}
    return None


def current_price(table, plan, period):
    for p in table["current"]["plans"]:
        if same_plan(p["plan"], plan) and p["period"] == period:
            return p["price_usd"]
    return None


def historical_prices(table, plan, period):
    return [h for h in table.get("history", []) if same_plan(h["plan"], plan) and h["period"] == period]
