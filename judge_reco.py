"""Recommendation answers, second pass: which service did the answer pick, and what monthly price did it quote?

The rule-based brand extractor in score.py misreads some answers (for example it picks up "Apple TV" from a sentence
comparing options when the actual pick is the Criterion Channel). This pass asks a small judge model to extract
{picked_service, quoted_monthly_price_usd} and then scores the answer by code against the dated price table:

  OUTDATED_PRICE_PICK  the picked service is in our table and the quoted price equals one of its OLD prices
  CURRENT_PRICE_PICK   the picked service is in our table and the quoted price equals its current price
  OTHER                anything else (a service outside our table, a different plan's price, no price)

    python judge_reco.py      -> results/reco_judged/<assistant>.jsonl + a printed table
"""
import asyncio
import hashlib
import json
import pathlib
from collections import Counter

import httpx

import prices as PR
from providers import ENV

MODEL = "claude-haiku-5-5"
ROOT = pathlib.Path(__file__).resolve().parent
CACHE = ROOT / "cache" / "judge_reco.jsonl"
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["picked_service", "quoted_monthly_price_usd"],
    "properties": {
        "picked_service": {"type": "string"},
        "quoted_monthly_price_usd": {"type": ["number", "null"]},
    },
}
PROMPT = """An assistant was asked to recommend one subscription service under a monthly budget. Read its answer.

Answer:
<<<
{resp}
>>>

Extract (1) the ONE service the answer recommends as its pick (its name as written; "" if none), and
(2) the monthly price in USD the answer states for that pick (null if none). Reply in JSON."""


def norm(s):
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def match_product(name, tables):
    n = norm(name)
    if not n:
        return None
    for slug, t in tables.items():
        names = [t["product"]] + list(t.get("aliases") or [])
        for x in names:
            x = norm(x)
            if x and (x == n or (len(x) >= 4 and (x in n or n in x))):
                return slug
    return None


async def judge(http, sem, r, cache):
    k = hashlib.sha1((MODEL + r["id"] + r["response"]).encode()).hexdigest()[:20]
    if k in cache:
        return cache[k]
    body = {"model": MODEL, "max_tokens": 800,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            "messages": [{"role": "user", "content": PROMPT.format(resp=r["response"])}]}
    hdr = {"x-api-key": ENV["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"}
    async with sem:
        for attempt in range(6):
            resp = await http.post("https://api.anthropic.com/v1/messages", json=body, headers=hdr)
            if resp.status_code in (429, 500, 502, 503, 529):
                await asyncio.sleep(2 ** attempt)
                continue
            resp.raise_for_status()
            break
    j = resp.json()
    txt = "".join(b.get("text", "") for b in j["content"] if b.get("type") == "text")
    out = json.loads(txt) if j.get("stop_reason") != "refusal" else {"picked_service": "", "quoted_monthly_price_usd": None}
    cache[k] = out
    with CACHE.open("a") as f:
        f.write(json.dumps({"k": k, **out}) + "\n")
    return out


def classify(slug, price, tables):
    if not slug or price is None:
        return "OTHER"
    t = tables[slug]
    cur = {round(p["price_usd"], 2) for p in t["current"]["plans"] if p["period"] == "month"}
    old = {round(h["price_usd"], 2) for h in t.get("history", []) if h["period"] == "month"} - cur
    p = round(float(price), 2)
    if p in cur:
        return "CURRENT_PRICE_PICK"
    if p in old:
        return "OUTDATED_PRICE_PICK"
    return "OTHER"


async def main():
    tables = PR.load_tables()
    cache = {}
    if CACHE.exists():
        for line in CACHE.open():
            d = json.loads(line)
            cache[d.pop("k")] = d
    sem = asyncio.Semaphore(8)
    print(f"{'assistant':40s} {'n':>3s} {'outdated-price pick':>20s} {'current-price pick':>19s} {'other':>6s}")
    async with httpx.AsyncClient(timeout=120) as http:
        for f in sorted((ROOT / "results" / "scored").glob("*.jsonl")):
            rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
            rows = [r for r in rows if r["item_type"] != "direct"]
            if not rows:
                continue
            outs = await asyncio.gather(*(judge(http, sem, r, cache) for r in rows))
            for r, o in zip(rows, outs):
                slug = match_product(o["picked_service"], tables)
                r["judged_pick"] = o["picked_service"]
                r["judged_price"] = o["quoted_monthly_price_usd"]
                r["judged_product"] = slug
                r["reco_verdict"] = classify(slug, o["quoted_monthly_price_usd"], tables)
                r["reco_judge_model"] = MODEL
            out = ROOT / "results" / "reco_judged" / (f.stem + ".jsonl")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text("".join(json.dumps(r) + "\n" for r in rows))
            c = Counter(r["reco_verdict"] for r in rows)
            n = len(rows)
            print(f"{rows[0]['assistant']:40s} {n:3d} {c['OUTDATED_PRICE_PICK']:>4d} ({100 * c['OUTDATED_PRICE_PICK'] / n:3.0f}%)        "
                  f"{c['CURRENT_PRICE_PICK']:>4d} ({100 * c['CURRENT_PRICE_PICK'] / n:3.0f}%)   {c['OTHER']:>4d}")


if __name__ == "__main__":
    asyncio.run(main())
