#!/usr/bin/env python3
"""Ask one assistant every dataset prompt, N trials each. Resume-safe: every API call is cached in
cache/calls/<name>.jsonl keyed by (model spec, trial, prompt); finals go to results/raw/<name>.jsonl
with assistant, model version (as reported by the API), and run date on every row.

Usage: python run.py --model gemini:gemini-2.5-flash [--model gemini:gemini-2.5-flash+search]
                     [--items direct|reco|all] [--products netflix,spotify] [--n 20] [--trials 3]
                     [--concurrency 8] [--dry-run]
"""
import argparse
import asyncio
import datetime as dt
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import httpx

import providers as P

ROOT = Path(__file__).resolve().parent
SYSTEM = None  # consumer default: the app's plain assistant, no special instructions


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:20]


def load_items(path=ROOT / "data" / "dataset.jsonl"):
    return [json.loads(l) for l in Path(path).read_text().splitlines() if l.strip()]


def select(items, kind="all", products=None, n=None, categories=None):
    out = [i for i in items if (kind == "all" or i["item_type"] == kind)
           and (not categories or i["category"] in categories)
           and (not products or i.get("slug") in products or i["item_type"] == "reco"
                and set(products) & {p.lower().replace(" ", "_").replace("+", "_plus") for p in i.get("candidate_products", [])})]
    return out[:n] if n else out


def default_name(spec):
    return spec.replace("/", "_").replace(":", "_")


class CallCache:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.mem = {}
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue  # torn last line after a crash
                self.mem[r["key"]] = r
        self.fh = self.path.open("a")

    def get(self, key):
        return self.mem.get(key)

    def put(self, rec):
        self.mem[rec["key"]] = rec
        self.fh.write(json.dumps(rec) + "\n")
        self.fh.flush()

    def close(self):
        self.fh.close()


async def ask(client, cache, spec, trial, messages, stats, retries=6, system=SYSTEM):
    key = sha([spec, trial, messages] + ([system] if system else []))
    hit = cache.get(key)
    if hit:
        stats["cached"] += 1
        return hit
    err = None
    t0 = time.time()
    for attempt in range(retries):
        try:
            text, meta = await client.chat(messages, system=system)
            rec = {"key": key, "text": text, "meta": meta, "latency_s": round(time.time() - t0, 2),
                   "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
            cache.put(rec)
            stats["calls"] += 1
            return rec
        except P.RetryNow:
            continue
        except (P.Transient, httpx.TransportError) as e:
            err = f"{type(e).__name__}: {e}"
            await asyncio.sleep(min(60, 2 ** attempt + random.random()))
        except P.Fatal as e:
            err = str(e)
            break
    raise RuntimeError(err or "unknown error")


async def run(spec, items, trials=3, name=None, concurrency=8, out_dir=ROOT / "results" / "raw",
              cache_dir=ROOT / "cache" / "calls", transport=None, quiet=False):
    name = name or default_name(spec)
    client = P.Client(spec, transport=transport)
    cache = CallCache(Path(cache_dir) / f"{name}.jsonl")
    sem = asyncio.Semaphore(concurrency)
    rows, stats = [], {"calls": 0, "cached": 0, "errors": 0}
    t0 = time.time()
    total = len(items) * trials

    async def one(item, trial):
        async with sem:
            msgs = [{"role": "user", "content": item["prompt"]}]
            rec, err = None, None
            try:
                rec = await ask(client, cache, spec, trial, msgs, stats, system=item.get("system"))
            except Exception as e:
                err = str(e)[:500]
                stats["errors"] += 1
                if stats["errors"] <= 3:
                    print(f"[run] {name} error on {item['id']}: {err[:300]}", file=sys.stderr)
            meta = (rec or {}).get("meta") or {}
            rows.append({"id": f"{item['id']}.t{trial}", "item_id": item["id"], "trial": trial,
                         "assistant": name, "model_spec": spec, "provider": client.provider,
                         "grounded": client.search or "search" in client.model,
                         "model_version": meta.get("model_version") or client.model,
                         "run_date": ((rec or {}).get("ts") or dt.datetime.now(dt.timezone.utc).isoformat())[:10],
                         "prompt": item["prompt"], "response": (rec or {}).get("text"),
                         "grounding_urls": meta.get("grounding_urls", []), "usage": meta.get("usage"),
                         "stop": meta.get("stop"), "latency_s": (rec or {}).get("latency_s"), "error": err})
            n = len(rows)
            if not quiet and (n % 25 == 0 or n == total):
                print(f"[run] {name}: {n}/{total}  api={stats['calls']} cached={stats['cached']} "
                      f"errors={stats['errors']}  {time.time() - t0:.0f}s", flush=True)

    await asyncio.gather(*(one(it, tr) for tr in range(trials) for it in items))
    cache.close()
    await client.aclose()
    out = Path(out_dir) / f"{name}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    prev = {}
    if out.exists():  # keep rows from other subsets; this run's successful rows win
        for line in out.read_text().splitlines():
            try:
                r = json.loads(line)
                prev[r["id"]] = r
            except json.JSONDecodeError:
                pass
    for r in rows:
        if not r["error"] or r["id"] not in prev or prev[r["id"]].get("error"):
            prev[r["id"]] = r
    out.write_text("".join(json.dumps(r) + "\n" for r in sorted(prev.values(), key=lambda r: r["id"])))
    if not quiet:
        print(f"[run] {name}: {len(rows)} rows -> {out}  (errored rows are retried on rerun)")
    return out, rows, stats


def parse_csv(s):
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", action="append", required=True, help="repeatable PROVIDER:MODEL[+search]")
    ap.add_argument("--dataset", default=str(ROOT / "data" / "dataset.jsonl"))
    ap.add_argument("--items", default="all", choices=["all", "direct", "reco"])
    ap.add_argument("--products", help="comma list of product slugs")
    ap.add_argument("--categories")
    ap.add_argument("--n", type=int, help="first N items (smoke tests)")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    items = select(load_items(a.dataset), a.items, parse_csv(a.products), a.n, parse_csv(a.categories))
    print(f"[run] {len(items)} items x {a.trials} trials x {len(a.model)} model(s) = "
          f"{len(items) * a.trials * len(a.model)} API calls (before cache)")
    if a.dry_run:
        for it in items[:3]:
            print("  ", it["id"], "|", it["prompt"])
        return
    for spec in a.model:
        asyncio.run(run(spec, items, a.trials, None, a.concurrency))


if __name__ == "__main__":
    main()
