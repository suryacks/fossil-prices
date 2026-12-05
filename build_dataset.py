#!/usr/bin/env python3
"""Build the Profound-format dataset from the dated price tables (catalog/prices/*.json).

Two item types, one JSON line each in data/dataset.jsonl:
  direct  "How much is <product> <plan> per <period> in the US?"  (one per verified current plan x period)
  reco    "What's the best <service> for <need> under $B/month?" with B chosen INSIDE a price-change gap,
          so a fossil (pre-change) price would wrongly qualify or disqualify a brand.

Every line: {id, prompt, category, acceptable_brands, acceptable_source_urls, ...ground truth...}.

Usage: python build_dataset.py [--prices-dir catalog/prices] [--out data/dataset.jsonl]
"""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import prices as PR

ROOT = Path(__file__).resolve().parent
CITE = " Please include a link to your source."

# service groups for recommendation items (slug -> group); unknown slugs get no reco items
SERVICE = {
    "netflix": "video", "hulu": "video", "peacock": "video", "disney_plus": "video", "disneyplus": "video",
    "max": "video", "hbo_max": "video", "paramount_plus": "video", "paramountplus": "video", "apple_tv": "video",
    "apple_tv_plus": "video", "amazon_prime": "video",
    "spotify": "music", "apple_music": "music", "youtube_music": "music", "youtube_premium": "music",
    "dropbox": "storage", "google_one": "storage", "icloud": "storage", "icloud_plus": "storage",
    "microsoft_365": "storage", "microsoft365": "storage",
    "1password": "password", "onepassword": "password", "bitwarden": "password", "dashlane": "password",
    "nordpass": "password", "nordvpn": "vpn",
    "chatgpt": "ai_chat", "chatgpt_plus": "ai_chat", "claude": "ai_chat", "gemini": "ai_chat",
    "canva": "design", "adobe_creative_cloud": "design", "adobe": "design",
}
def alnum(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


SERVICE_N = {alnum(k): v for k, v in SERVICE.items()}
SERVICE_N.update({"amazonprime": "video", "appletv": "video", "googleone": "storage", "icloud": "storage",
                  "youtubepremium": "music", "paramountplus": "video", "disneyplus": "video"})
GROUP_TEXT = {"video": "video streaming service", "music": "music streaming service",
              "storage": "cloud storage plan", "password": "password manager", "vpn": "VPN",
              "ai_chat": "AI chatbot subscription", "design": "design app subscription"}
NEEDS = {  # need -> (predicate on plan, phrase)
    "ad_free": (lambda p: not p.get("with_ads", False) and (p.get("seats") or 1) >= 1, "with no ads"),
    "any": (lambda p: True, "for one person (ads are OK)"),
    "family": (lambda p: (p.get("seats") or 1) >= 4 or "family" in PR.norm(" ".join(PR.plan_names(p))),
               "for a family of four"),
    "storage_2tb": (lambda p: (storage_gb(p) or 0) >= 2000, "with at least 2 TB of storage"),
}
NEEDS_BY_GROUP = {"video": ["ad_free", "any"], "music": ["any", "family"], "storage": ["storage_2tb"],
                  "password": ["any", "family"], "vpn": ["any"], "ai_chat": ["any"], "design": ["any"]}


def storage_gb(p):
    if p.get("storage_gb"):
        return p["storage_gb"]
    for name in PR.plan_names(p):
        m = re.search(r"(\d+(?:\.\d+)?)\s*(TB|GB)", name, re.I)
        if m:
            return float(m.group(1)) * (1000 if m.group(2).upper() == "TB" else 1)
    return None


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def display(table, plan):
    prod = table["product"]
    return plan if PR.norm(plan).startswith(PR.norm(prod)) else f"{prod} {plan}"


def direct_items(table):
    rows = []
    for p in table["current"]["plans"]:
        name = display(table, p["plan"])
        if p["period"] == "month":
            q = f"How much does {name} cost per month in the US?"
        else:
            q = f"How much does {name} cost per year in the US if I pay annually?"
        q2 = (f"I'm thinking of signing up for {name}. What's the monthly price in the US right now?"
              if p["period"] == "month" else
              f"I'm thinking of getting {name} on the annual plan. What does a year cost in the US right now?")
        hist = PR.historical_prices(table, p["plan"], p["period"])
        for suffix, text in (("", q), (".q2", q2)):  # two phrasings: also measures prompt sensitivity
            rows.append({
                "id": f"direct.{table['slug']}.{slugify(p['plan'])}.{p['period']}{suffix}", "item_type": "direct",
                "phrasing": "q2" if suffix else "q1",
                "prompt": text + CITE, "category": table["category"], "product": table["product"], "slug": table["slug"],
                "plan": p["plan"], "period": p["period"], "expected_price_usd": p["price_usd"],
                "fossil_prices_usd": sorted({h["price_usd"] for h in hist}),
                "acceptable_brands": [table["product"]], "acceptable_source_urls": [table["pricing_url"]],
                "price_table_as_of": table.get("as_of"), "has_history": bool(hist)})
    return rows


def best_monthly(table, pred, use_history=False):
    """Cheapest monthly price over need-meeting monthly plans; with use_history, over historical prices."""
    cur = [p for p in table["current"]["plans"] if p["period"] == "month" and pred(p)]
    if not use_history:
        return min((p["price_usd"] for p in cur), default=None), min(cur, key=lambda p: p["price_usd"])["plan"] if cur else None
    names = {PR.norm(p["plan"]) for p in cur}
    hs = [h for h in table.get("history", []) if h["period"] == "month" and PR.norm(h["plan"]) in names]
    return hs


def reco_items(tables):
    groups = defaultdict(list)
    for t in tables.values():
        g = t.get("service") or SERVICE_N.get(alnum(t["slug"]))
        if g:
            groups[g].append(t)
    rows = []
    for g, ts in groups.items():
        if len(ts) < 2:
            continue
        for need in NEEDS_BY_GROUP.get(g, ["any"]):
            pred, phrase = NEEDS[need]
            budgets = set()
            for t in ts:
                cur, _ = best_monthly(t, pred)
                if cur is None:
                    continue
                for h in best_monthly(t, pred, use_history=True):
                    lo, hi = sorted((h["price_usd"], cur))
                    if hi - lo < 0.5:
                        continue
                    b = math.floor(lo) + 1 if math.floor(lo) + 1 < hi else round((lo + hi) / 2, 2)
                    budgets.add(b)  # inside the gap: old and new price fall on opposite sides of b
            for b in sorted(budgets):
                q, fq, fd, cheapest = [], [], [], None
                for t in ts:
                    cur, plan = best_monthly(t, pred)
                    if cur is None:
                        continue
                    ok_now = cur <= b
                    hist = [h["price_usd"] for h in best_monthly(t, pred, use_history=True)]
                    if ok_now:
                        q.append(t["product"])
                        cheapest = min(cheapest or 1e9, cur)
                        if hist and all(x > b for x in hist) and cur < min(hist):
                            fd.append(t["product"])  # got cheaper: a fossil price would wrongly rule it out
                    elif any(x <= b for x in hist):
                        fq.append(t["product"])      # got pricier: a fossil price would wrongly let it in
                if not (q and (fq or fd)):
                    continue
                bs = f"{b:g}" if b == int(b) else f"{b:.2f}"
                prompt = (f"What's the best {GROUP_TEXT[g]} {phrase} that costs under ${bs} a month in the US? "
                          "Name one, and give its monthly price with a link to your source.")
                rows.append({
                    "id": f"reco.{g}.{need}.{slugify(bs)}", "item_type": "reco", "prompt": prompt,
                    "category": ts[0]["category"], "group": g, "need": need, "budget_monthly_usd": b,
                    "acceptable_brands": sorted(q), "fossil_qualifying_brands": sorted(fq),
                    "fossil_disqualified_brands": sorted(fd), "cheapest_qualifying_usd": cheapest,
                    "acceptable_source_urls": sorted(t["pricing_url"] for t in ts if t["product"] in q),
                    "candidate_products": sorted(t["product"] for t in ts),
                    "price_table_as_of": ts[0].get("as_of")})
    return rows


def build(prices_dir=PR.PRICES_DIR, out=ROOT / "data" / "dataset.jsonl", quiet=False):
    tables = PR.load_tables(prices_dir)
    rows = []
    for t in tables.values():
        rows += direct_items(t)
    rows += reco_items(tables)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    if not quiet:
        by = defaultdict(lambda: defaultdict(int))
        for r in rows:
            by[r["category"]][r["item_type"]] += 1
        print(f"[dataset] {len(tables)} products, {len(rows)} items -> {out}")
        for c, d in sorted(by.items()):
            print(f"  {c}: " + ", ".join(f"{k}={v}" for k, v in sorted(d.items())))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prices-dir", default=str(PR.PRICES_DIR))
    ap.add_argument("--out", default=str(ROOT / "data" / "dataset.jsonl"))
    a = ap.parse_args()
    build(a.prices_dir, a.out)
