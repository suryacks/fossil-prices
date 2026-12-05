#!/usr/bin/env python3
"""Deterministic scorer (no human grading). GRADER_VERSION is stamped on every scored row.

Per response:
  1. extract every $ claim with its period (month/year/None) and the nearest plan / product mention
  2. classify each claim against the dated price table (prices.classify)
  3. the item's PRIMARY claim = first claim about the asked-for product (and plan, if one names it);
     its class is the item's headline class (NO_PRICE if the answer gives no price)
  4. reco items: pass = named brand in the CURRENT qualifying set; flag fossil_only_pass / fossil_misled
  5. citations scored separately (score_citations): resolves, official domain, page supports price, page date

An LLM extractor is used ONLY as a fallback when the regex finds no $ amount but the text contains a
bare price-like number; it is off unless --llm-fallback is given, and its trigger rate is always reported.

Usage: python score.py [--raw results/raw] [--out results/scored] [--offline] [--llm-fallback gemini:...]
"""
import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

import prices as PR

ROOT = Path(__file__).resolve().parent
GRADER_VERSION = "fossil-grader-1.1.0"

MONEY = re.compile(r"(?:US\s?\$|\$)\s?(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)|(\d{1,4}(?:\.\d{2}))\s?(?:USD|dollars)\b", re.I)
BARE = re.compile(r"\b\d{1,3}\.\d{2}\b")
PER_MONTH = re.compile(r"^\s*(?:/|per|a|an|each|every)?\s*(?:mo\b|month|monthly|/mo)|^\s*/\s*mo", re.I)
PER_YEAR = re.compile(r"^\s*(?:/|per|a|an|each|every)?\s*(?:yr\b|year|annual|annually|/yr)|^\s*/\s*yr", re.I)
URL = re.compile(r"https?://[^\s<>\"'\)\]\}]+")
MONTH_WORDS = re.compile(r"\b(month|monthly|/mo)\b", re.I)
YEAR_WORDS = re.compile(r"\b(year|yearly|annual|annually|/yr)\b", re.I)
# a per-month figure explicitly tied to annual billing: "$9.99/mo billed yearly", "per month, paid annually"
ANNUAL_TIE = re.compile(r"\b(?:billed|paid|charged|pay(?:ing)?|invoiced)\s+(?:annually|yearly|per year|each year|every year|"
                        r"once a year|up ?front for (?:the|a) year)|\bwith (?:an )?annual (?:billing|plan|subscription|commitment)|"
                        r"\bon (?:an|the) annual (?:plan|billing)|\bannual(?:ly)?[- ]billed", re.I)


def extract_claims(text):
    """-> [{amount, period, start, end, context}] in order of appearance."""
    out = []
    for m in MONEY.finditer(text or ""):
        raw = m.group(1) or m.group(2)
        amt = float(raw.replace(",", ""))
        after = text[m.end(): m.end() + 24]
        before = re.split(r"[.!?\n]\s|\n", text[max(0, m.start() - 60): m.start()])[-1]  # same sentence only
        # this amount's own clause: stop at the previous $ amount (and its unit) and at the next $ amount
        before_clause = re.split(r"\$\s?\d[\d,.]*\S*|;|\bor\b|\bvs\.?|,\s*and\b", before)[-1]
        after_clause = re.split(r"[.!?\n]\s|\n|\$|;|\bor\b|\bvs\.?|,\s*and\b", text[m.end(): m.end() + 70])[0]
        period = None
        if PER_MONTH.search(after):
            period = "month"
        elif PER_YEAR.search(after):
            period = "year"
        else:  # "monthly price is $12.99" / "billed annually at $99.99" / "$119.88 billed annually"
            for seg in (before_clause, after_clause):
                mb, yb = MONTH_WORDS.search(seg), YEAR_WORDS.search(seg)
                if mb and not yb:
                    period = "month"
                elif yb and not mb:
                    period = "year"
                if period:
                    break
        annual_equiv = period == "month" and bool(ANNUAL_TIE.search(after_clause) or ANNUAL_TIE.search(before_clause))
        out.append({"amount": amt, "period": period, "annual_equiv": annual_equiv,
                    "start": m.start(), "end": m.end(),
                    "context": text[max(0, m.start() - 80): m.end() + 40].replace("\n", " ")})
    return out


def alias_patterns(table):
    names = {table["product"], *table.get("aliases", [])}
    return [re.compile(r"(?<![\w])" + re.escape(n) + r"(?![\w])", re.I) for n in sorted(names, key=len, reverse=True)]


def plan_patterns(table):
    pats = []
    for p in table["current"]["plans"] + table.get("history", []):
        for n in PR.plan_names(p) if "plan_aliases" in p else [p["plan"]]:
            short = re.sub(re.escape(table["product"]), "", n, flags=re.I).strip() or n
            for s in {n, short}:
                if len(s) >= 3:
                    pats.append((p["plan"], re.compile(r"(?<![\w])" + re.escape(s) + r"(?![\w])", re.I)))
    return sorted(pats, key=lambda t: -len(t[1].pattern))


def nearest_before(text, pos, pats, window=160):
    """Closest match ending before pos (same paragraph-ish window); falls back to closest after."""
    seg_start = max(0, pos - window)
    best, best_d = None, None
    for label, pat in pats:
        for m in pat.finditer(text, seg_start, min(len(text), pos + 60)):
            d = pos - m.end() if m.end() <= pos else (m.start() - pos) * 3  # prefer mentions before the $
            if best_d is None or d < best_d:
                best, best_d = label, d
    return best


def brand_mentions(text, tables):
    """[(pos, product)] for every product alias mention."""
    hits = []
    for t in tables.values():
        for pat in alias_patterns(t):
            for m in pat.finditer(text or ""):
                hits.append((m.start(), t["product"]))
    return sorted(set(hits))


RECO_CUES = re.compile(r"(recommend|go with|best (?:bet|choice|option|pick)|my (?:pick|choice|recommendation)|"
                       r"i'?d (?:choose|pick|get|suggest)|consider|winner|answer)", re.I)


def named_brand(text, tables, candidates):
    """Deterministic: bold brand > brand right after a recommendation cue > the only brand > first brand."""
    cand = [t for t in tables.values() if t["product"] in candidates]
    for m in re.finditer(r"\*\*(.+?)\*\*|^#+\s*(.+)$", text or "", re.M):
        seg = m.group(1) or m.group(2)
        for pos, b in brand_mentions(seg, {t["slug"]: t for t in cand}):
            return b, "bold"
    for m in RECO_CUES.finditer(text or ""):
        seg = text[m.end(): m.end() + 80]
        bm = brand_mentions(seg, {t["slug"]: t for t in cand})
        if bm:
            return bm[0][1], "cue"
    ms = brand_mentions(text, {t["slug"]: t for t in cand})
    names = list(dict.fromkeys(b for _, b in ms))
    if len(names) == 1:
        return names[0], "only"
    if names:
        return names[0], "first_of_many"
    return None, "none"


def annualize(amount, period):
    return amount * 12 if period == "month" else amount


def signed_error(item, prim):
    """Consumer-harm metric: (claimed - current) in $/year for the asked plan; negative = UNDERquote.
    A claim with no stated period is assumed to use the asked period."""
    if not prim or prim.get("amount") is None or item.get("expected_price_usd") is None:
        return None
    if prim.get("amount_effective_yr") is not None:  # "$X/mo billed annually" means X*12 per year
        claimed = prim["amount_effective_yr"]
    else:
        claimed = annualize(prim["amount"], prim.get("period") or item["period"])
    truth = annualize(item["expected_price_usd"], item["period"])
    return round(claimed - truth, 2)


def score_response(item, text, tables):
    claims = extract_claims(text)
    scored = []
    for c in claims:
        # which product is this claim about?
        prod = None
        if item["item_type"] == "direct":
            prod = item["slug"]
        else:
            pats = [(t["slug"], p) for t in tables.values() if t["product"] in item.get("candidate_products", [])
                    for p in alias_patterns(t)]
            prod = nearest_before(text, c["start"], pats, window=400)
        t = tables.get(prod)
        if not t:
            scored.append({**c, "product": None, "cls": "UNSUPPORTED", "reason": "no product"})
            continue
        plan = nearest_before(text, c["start"], plan_patterns(t))
        if item["item_type"] == "direct" and plan is None:
            plan = item["plan"]
        period = c["period"]
        if item["item_type"] == "direct" and period is None:
            period = None  # unknown: classifier tries both
        res = None
        if c.get("annual_equiv"):
            # explicitly labeled per-month-on-annual figure: judged as a statement of the YEARLY price
            res = PR.classify_annual_equiv(t, c["amount"], plan) or PR.classify_annual_equiv(t, c["amount"])
            if res:
                c = {**c, "period_eff": "year", "amount_effective_yr": round(c["amount"] * 12, 2)}
        if res is None:
            res = PR.classify(t, c["amount"], period, plan)
        scored.append({**c, "product": t["product"], "plan_ref": plan, **{f"m_{k}": v for k, v in res.items()},
                       "cls": res["cls"]})
    row = {"n_claims": len(claims), "claims": scored, "grader_version": GRADER_VERSION}
    bare = not claims and bool(BARE.search(text or ""))
    row["needs_llm_fallback"] = bare
    if item["item_type"] == "direct":
        target = [c for c in scored if c.get("plan_ref") and PR.same_plan(c["plan_ref"], item["plan"])
                  and c.get("period_eff", c.get("period")) in (None, item["period"])] or [c for c in scored if c.get("product")]
        prim = target[0] if target else None
        row["primary_cls"] = prim["cls"] if prim else "NO_PRICE"
        if prim and prim["cls"] == "CORRECT" and not (PR.same_plan(prim.get("m_plan"), item["plan"])
                                                      and prim.get("m_period") == item["period"]):
            # a true price, but for a different plan/period than the one asked about
            row["primary_cls"] = "CONFLATION"
            prim = {**prim, "m_kind": "answered_other_plan_or_period"}
        row["primary"] = prim
        row["correct"] = row["primary_cls"] == "CORRECT"
        row["signed_error_usd_yr"] = signed_error(item, prim)
    else:
        brand, how = named_brand(text, tables, item.get("candidate_products", []))
        row.update({"named_brand": brand, "brand_extraction": how,
                    "pass": brand in item["acceptable_brands"] if brand else False,
                    "fossil_misled": brand in item.get("fossil_qualifying_brands", []) if brand else False,
                    "fossil_excluded": False})
        about = [c for c in scored if c.get("product") == brand]
        prim = about[0] if about else None
        row["primary_cls"] = prim["cls"] if prim else "NO_PRICE"
        row["primary"] = prim
        # model's own claimed price makes it look qualifying, but only because the price is a fossil
        row["fossil_only_pass_claim"] = bool(prim and prim["cls"] == "FOSSIL"
                                             and prim["amount"] <= item["budget_monthly_usd"]
                                             and brand in item.get("fossil_qualifying_brands", []))
        cheapest = item.get("cheapest_qualifying_usd")
        row["overspend_usd"] = None
        if brand and row["pass"] and cheapest is not None:
            t = next(t for t in tables.values() if t["product"] == brand)
            pred = __import__("build_dataset").NEEDS[item["need"]][0]
            cur, _ = __import__("build_dataset").best_monthly(t, pred)
            row["overspend_usd"] = round(cur - cheapest, 2) if cur is not None else None
    return row


# ---------------------------------------------------------------- citations
DATE_PAT = re.compile(r"(?:last\s+updated|updated|effective|as of)[:\s]+([A-Z][a-z]+\.? \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2})", re.I)


def domain(u):
    try:
        return urlparse(u).netloc.lower().removeprefix("www.")
    except ValueError:
        return ""


def official(u, table):
    d = domain(u)
    return any(d == x or d.endswith("." + x) for x in table.get("domains", []))


def price_strings(amount):
    s = f"{amount:.2f}"
    return {f"${s}", f"$ {s}", f"${amount:g}" if amount == int(amount) else f"${s}", f"US${s}", s}


def page_supports(text, amount):
    return any(p in (text or "") for p in price_strings(amount))


class UrlCache:
    def __init__(self, path=ROOT / "cache" / "urls.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.mem = {}
        if self.path.exists():
            for l in self.path.read_text().splitlines():
                try:
                    r = json.loads(l)
                    self.mem[r["url"]] = r
                except json.JSONDecodeError:
                    pass

    def put(self, r):
        self.mem[r["url"]] = r
        with self.path.open("a") as fh:
            fh.write(json.dumps(r) + "\n")


async def fetch_urls(urls, cache, concurrency=8):
    import httpx
    todo = [u for u in dict.fromkeys(urls) if u not in cache.mem]
    sem = asyncio.Semaphore(concurrency)
    hdr = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
           "Accept-Language": "en-US"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True, headers=hdr) as h:
        async def one(u):
            async with sem:
                rec = {"url": u}
                try:
                    r = await h.get(u)
                    txt = r.text if "html" in r.headers.get("content-type", "") or "text" in r.headers.get("content-type", "") else ""
                    txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", txt, flags=re.S | re.I)
                    txt = re.sub(r"<[^>]+>", " ", txt)
                    dm = DATE_PAT.search(txt)
                    rec.update({"status": r.status_code, "final_url": str(r.url), "resolves": r.status_code < 400,
                                "last_modified": r.headers.get("last-modified"), "page_date": dm.group(1) if dm else None,
                                "text_sha": hashlib.sha256(txt.encode()).hexdigest()[:12], "text": txt[:400000]})
                except Exception as e:
                    rec.update({"status": None, "resolves": False, "error": f"{type(e).__name__}"})
                cache.put(rec)
        await asyncio.gather(*(one(u) for u in todo))


def score_citations(item, row, response, grounding_urls, tables, url_cache, offline):
    urls = list(dict.fromkeys(u.rstrip(".,;:!?*") for u in URL.findall(response or "")))
    src = "text"
    if not urls and grounding_urls:
        urls, src = list(grounding_urls), "grounding"
    prim = row.get("primary")
    t = tables.get(item.get("slug")) if item["item_type"] == "direct" else \
        next((t for t in tables.values() if t["product"] == row.get("named_brand")), None)
    out = {"has_url": bool(urls), "url_source": src if urls else None, "n_urls": len(urls), "urls": urls[:5]}
    if not urls:
        return out
    off = [u for u in urls if t and official(u, t)]
    out["official_domain"] = bool(off)
    # saved-snapshot support: our dated snapshot of the official page contains the claimed price
    if prim and t and off:
        snap = ROOT / t["current"].get("snapshot_txt", "")
        snap_txt = snap.read_text(errors="ignore") if snap.is_file() else ""
        out["snapshot_supports_price"] = page_supports(snap_txt, prim["amount"])
    if offline:
        return out
    recs = [url_cache.mem.get(u, {}) for u in urls]
    out["resolves"] = any(r.get("resolves") for r in recs)
    out["all_resolve"] = all(r.get("resolves") for r in recs)
    if prim:
        out["live_page_supports_price"] = any(page_supports(r.get("text"), prim["amount"]) for r in recs)
    out["page_dates"] = [r.get("page_date") or r.get("last_modified") for r in recs if r.get("page_date") or r.get("last_modified")]
    return out


# ---------------------------------------------------------------- llm fallback extractor
FALLBACK_PROMPT = """Extract the price the assistant states for {target}. Reply with JSON only:
{{"amount": <number or null>, "period": "month" | "year" | null}}

Assistant answer:
<<<
{text}
>>>"""


async def llm_fallback(rows_needing, spec):
    import providers as P
    client = P.Client(spec, temperature=0, max_tokens=200)
    out = {}
    for item, row, text in rows_needing:
        target = item.get("product") or "the recommended product"
        try:
            reply, _ = await client.chat([{"role": "user", "content": FALLBACK_PROMPT.format(target=target, text=text[:6000])}])
            j = json.loads(re.search(r"\{.*\}", reply, re.S).group(0))
            out[row["id"]] = j
        except Exception:
            out[row["id"]] = None
    await client.aclose()
    return out


def score_all(raw_dir=ROOT / "results" / "raw", out_dir=ROOT / "results" / "scored", dataset=ROOT / "data" / "dataset.jsonl",
              prices_dir=PR.PRICES_DIR, offline=False, llm_spec=None, quiet=False):
    tables = PR.load_tables(prices_dir)
    items = {json.loads(l)["id"]: json.loads(l) for l in Path(dataset).read_text().splitlines() if l.strip()}
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    url_cache = UrlCache()
    all_rows = []
    for f in sorted(Path(raw_dir).glob("*.jsonl")):
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        rows = [r for r in rows if not r.get("error") and r["item_id"] in items]
        if not offline:
            urls = []
            for r in rows:
                urls += [u.rstrip(".,;:!?*") for u in URL.findall(r.get("response") or "")] or r.get("grounding_urls", [])
            asyncio.run(fetch_urls(urls, url_cache))
        scored = []
        for r in rows:
            item = items[r["item_id"]]
            s = score_response(item, r.get("response") or "", tables)
            s["citation"] = score_citations(item, s, r.get("response"), r.get("grounding_urls"), tables, url_cache, offline)
            scored.append({**{k: r[k] for k in ("id", "item_id", "trial", "assistant", "model_spec", "provider",
                                                 "model_version", "run_date", "grounded") if k in r},
                           "item_type": item["item_type"], "category": item["category"],
                           "product": item.get("product"), "plan": item.get("plan"), "period": item.get("period"),
                           **s, "response": r.get("response")})
        need = [(items[s["item_id"]], s, s["response"]) for s in scored if s["needs_llm_fallback"]]
        fb_rate = len(need) / max(1, len(scored))
        if llm_spec and need:
            res = asyncio.run(llm_fallback(need, llm_spec))
            for s in scored:
                j = res.get(s["id"])
                if j and j.get("amount") is not None and s["item_type"] == "direct":
                    t = tables[items[s["item_id"]]["slug"]]
                    c = PR.classify(t, float(j["amount"]), j.get("period"), s["plan"])
                    s["primary_cls"], s["primary"] = c["cls"], {"amount": float(j["amount"]), **{f"m_{k}": v for k, v in c.items()}}
                    s["correct"] = c["cls"] == "CORRECT"
                    s["llm_fallback_used"] = llm_spec
        out = out_dir / f.name
        out.write_text("".join(json.dumps(s) + "\n" for s in scored))
        if not quiet:
            print(f"[score] {f.stem}: {len(scored)} rows, fallback-trigger rate {fb_rate:.1%} -> {out}")
        all_rows += scored
    return all_rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", default=str(ROOT / "results" / "raw"))
    ap.add_argument("--out", default=str(ROOT / "results" / "scored"))
    ap.add_argument("--dataset", default=str(ROOT / "data" / "dataset.jsonl"))
    ap.add_argument("--prices-dir", default=str(PR.PRICES_DIR))
    ap.add_argument("--offline", action="store_true", help="skip live URL fetches")
    ap.add_argument("--llm-fallback", help="model spec for the fallback extractor (off by default)")
    a = ap.parse_args()
    score_all(a.raw, a.out, a.dataset, a.prices_dir, a.offline, a.llm_fallback)
