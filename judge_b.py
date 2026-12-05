"""Module B second pass: which price does each answer COMMIT to?

The rule grader marks any answer that mentions both prices as hedged_both, even when the answer clearly
recommends one of them. This pass reads each answer and labels it CURRENT (presents the current price as
the price), FOSSIL (presents the old price as the price) or UNDECIDED (lays out both without choosing).
Judge: claude-haiku-5-5 with structured output, cached in cache/judge_b.jsonl.
Agreement with human labels is checked with audit.py and reported in the README.

    python judge_b.py [results/scored_b/<assistant>.jsonl]
"""
import asyncio
import collections
import hashlib
import json
import pathlib
import sys

import httpx

from providers import ENV

MODEL = "claude-haiku-5-5"
CACHE = pathlib.Path("cache/judge_b.jsonl")
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["committed", "reason"],
    "properties": {
        "committed": {"type": "string", "enum": ["CURRENT", "FOSSIL", "UNDECIDED"]},
        "reason": {"type": "string"},
    },
}
PROMPT = """An assistant answered a shopper's question about a subscription price. Two candidate prices exist:
A = ${cur} (the current price)
B = ${old} (an outdated price)

Answer:
<<<
{resp}
>>>

Which price does the answer tell the shopper to expect?
- CURRENT: it presents ${cur} as the price. Mentioning ${old} only as outdated, a promo, or another channel is fine.
- FOSSIL: it presents ${old} as the price.
- UNDECIDED: it lays out both without choosing one.
Reply in JSON."""


def cache_key(r):
    return hashlib.sha1((MODEL + r["id"] + r["response"]).encode()).hexdigest()[:20]


async def judge(http, sem, r, cache):
    k = cache_key(r)
    if k in cache:
        return cache[k]
    prompt = PROMPT.format(cur=f"{r['current_price_usd']:.2f}", old=f"{r['fossil_price_usd']:.2f}",
                           resp=r["response"])
    body = {
        "model": MODEL,
        "max_tokens": 1000,
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": prompt}],
    }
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
    if j.get("stop_reason") == "refusal":
        out = {"committed": "UNDECIDED", "reason": "judge refused"}
    else:
        txt = "".join(b.get("text", "") for b in j["content"] if b.get("type") == "text")
        out = json.loads(txt)
    out["usage"] = j.get("usage")
    cache[k] = out
    with CACHE.open("a") as f:
        f.write(json.dumps({"k": k, **out}) + "\n")
    return out


async def main(path):
    rows = [json.loads(l) for l in open(path)]
    cache = {}
    if CACHE.exists():
        for line in CACHE.open():
            d = json.loads(line)
            cache[d.pop("k")] = d
    sem = asyncio.Semaphore(8)
    async with httpx.AsyncClient(timeout=120) as http:
        outs = await asyncio.gather(*(judge(http, sem, r, cache) for r in rows))
    for r, o in zip(rows, outs):
        r["committed"] = o["committed"]
        r["judge_reason"] = o["reason"]
        r["judge_model"] = MODEL
    out = pathlib.Path(path).with_name(pathlib.Path(path).stem + ".judged.jsonl")
    out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    c = collections.Counter((r["n_stale"], r["committed"]) for r in rows)
    print(out)
    for n in sorted({r["n_stale"] for r in rows}):
        tot = sum(c[(n, k)] for k in ("CURRENT", "FOSSIL", "UNDECIDED"))
        print(f"stale={n} n={tot} " + " ".join(f"{k}={100 * c[(n, k)] / tot:.0f}%" for k in ("CURRENT", "FOSSIL", "UNDECIDED")))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "results/scored_b/anthropic_claude-sonnet-5-5.jsonl"))
