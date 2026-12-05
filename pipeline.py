#!/usr/bin/env python3
"""One command end to end: dataset -> run every assistant (3 trials) -> deterministic scoring -> report.

  python pipeline.py --all                 real run with whichever keys are in .env
  python pipeline.py --all --mock          offline mock run (no keys, fictional fixture prices if no catalog)
  python pipeline.py --all --n 2           smoke test: first 2 items
  python pipeline.py --pilot               8 products x direct questions x parametric vs grounded (Gemini)

Models: --models "a,b" overrides; else models.txt (one spec per line) filtered to providers with keys;
'gemini:auto' resolves to the newest stable gemini-X-flash the key can see.
"""
import argparse
import asyncio
import json
import shutil
import sys
from pathlib import Path

import build_dataset
import conflict
import prices as PR
import providers as P
import report
import run as R
import score

ROOT = Path(__file__).resolve().parent


def resolve(spec):
    prov, model, search = P.split_spec(spec)
    if prov == "gemini" and model == "auto":
        ids = asyncio.run(P.list_models("gemini"))
        pick = P.pick_gemini_flash(ids)
        if not pick:
            raise SystemExit("no gemini flash model visible to this key; pass --models explicitly")
        print(f"[pipeline] gemini:auto -> {pick}")
        return f"gemini:{pick}" + ("+search" if search else "")
    return spec


def default_models():
    f = ROOT / "models.txt"
    specs = [l.split("#")[0].strip() for l in f.read_text().splitlines()] if f.exists() else []
    specs = [s for s in specs if s and P.have_key(P.split_spec(s)[0])]
    return specs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--models")
    ap.add_argument("--items", default="all", choices=["all", "direct", "reco"])
    ap.add_argument("--products")
    ap.add_argument("--n", type=int)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=12)
    ap.add_argument("--offline", action="store_true", help="skip live URL checks when scoring")
    ap.add_argument("--module", default="both", choices=["a", "b", "both"])
    ap.add_argument("--all-b", action="store_true", help="module B: full factorial grid instead of the balanced subset")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not (a.all or a.pilot):
        ap.error("pass --all or --pilot")

    base = ROOT / ("mock_out" if a.mock else "")
    prices_dir = PR.PRICES_DIR
    if a.mock and not PR.load_tables(prices_dir):
        prices_dir = ROOT / "tests" / "fixtures" / "prices"
        print("[pipeline] mock: no verified catalog yet, using FICTIONAL fixture prices")
    dataset = base / "data" / "dataset.jsonl"
    build_dataset.build(prices_dir, dataset)
    items = R.load_items(dataset)

    b_items = conflict.build_items(PR.load_tables(prices_dir))
    (base / "data").mkdir(parents=True, exist_ok=True)
    (base / "data" / "conflict.jsonl").write_text("".join(json.dumps(i) + "\n" for i in b_items))
    print(f"[pipeline] module B: {len(b_items)} conflict items")

    if a.pilot:
        pilot_products = ["netflix", "spotify", "peacock", "hulu", "microsoft_365", "dropbox", "amazon_prime", "1password"]
        key = lambda s: "".join(ch for ch in (s or "") if ch.isalnum())
        have = {key(i.get("slug")): i.get("slug") for i in items if i.get("slug")}
        prods = [have[key(p)] for p in pilot_products if key(p) in have]
        prods += [s for s in sorted(have.values()) if s not in prods][: max(0, 8 - len(prods))]
        items = [i for i in R.select(items, "direct", prods) if i.get("phrasing") == "q1"]
        b_items = conflict.select_default([i for i in b_items if i["slug"] in prods], max_plans_per_product=2)
        a.trials = 1 if a.trials == 3 else a.trials
        models = a.models.split(",") if a.models else (["mock:shopper", "mock:shopper+search"] if a.mock
                                                      else ["gemini:auto", "gemini:auto+search"])
    else:
        items = R.select(items, a.items, a.products.split(",") if a.products else None, a.n)
        if a.products:
            b_items = [i for i in b_items if i["slug"] in a.products.split(",")]
        if not a.all_b:  # default: balanced, product-stratified subset (~300 items); --all-b runs the full grid
            b_items = conflict.select_default(b_items)
        b_items = b_items[: a.n] if a.n else b_items
        models = a.models.split(",") if a.models else (["mock:shopper", "mock:shopper+search"] if a.mock
                                                      else default_models())
    if a.module == "b":
        items = []
    if a.module == "a":
        b_items = []
    if not models and a.dry_run:
        models = ["(models.txt entries whose key is in .env)"]
    if not models:
        sys.exit("[pipeline] no models: add keys to .env (see .env.example) or pass --models / --mock")
    models = [resolve(m) for m in models] if not a.dry_run else models
    # module B gives the model its own search results, so live-search variants are excluded there
    b_models = [m for m in models if not P.split_spec(m)[2] and "search" not in m and "sonar" not in m]
    print(f"[pipeline] module A: {len(items)} items x {a.trials} trials x {len(models)} models = "
          f"{len(items) * a.trials * len(models)} calls: {', '.join(models)}")
    print(f"[pipeline] module B: {len(b_items)} items x {a.trials} trials x {len(b_models)} models = "
          f"{len(b_items) * a.trials * len(b_models)} calls: {', '.join(b_models)}")
    if a.dry_run:
        return
    raw, scored, rep = base / "results" / "raw", base / "results" / "scored", base / "report"
    raw_b, scored_b = base / "results" / "raw_b", base / "results" / "scored_b"
    if a.mock:
        for d in (raw, scored, raw_b, scored_b, base / "cache"):
            shutil.rmtree(d, ignore_errors=True)
    S, SB = {}, {}
    if items:
        for m in models:
            asyncio.run(R.run(m, items, a.trials, None, a.concurrency, out_dir=raw, cache_dir=base / "cache" / "calls"))
        score.score_all(raw, scored, dataset, prices_dir, offline=a.offline or a.mock)
        S = report.main(scored, rep)
    if b_items:
        (base / "data" / "conflict_run.jsonl").write_text("".join(json.dumps(i) + "\n" for i in b_items))
        for m in b_models:
            asyncio.run(R.run(m, b_items, a.trials, None, a.concurrency, out_dir=raw_b, cache_dir=base / "cache" / "calls"))
        rows = conflict.score_dir(raw_b, scored_b, base / "data" / "conflict.jsonl")
        SB = conflict.report_b(rows, rep) if rows else {}
        print(f"[pipeline] module B: {len(rows)} scored rows -> {rep / 'summary_b.md'}")
    if a.pilot:
        print("\nPILOT A (direct price questions)")
        print(f"{'assistant':42s} {'n':>4s} {'CORRECT':>8s} {'CONFL':>6s} {'FOSSIL':>7s} {'UNSUP':>6s} {'NOPRICE':>8s}  underquote")
        for name, s in S.items():
            d = s.get("direct_dist") or {}
            print(f"{name:42s} {s['n_direct']:4d} " + " ".join(f"{100 * d.get(c, 0):7.0f}%" for c in PR.CLASSES)
                  + f"  {report.pct(s.get('underquote_share'))}")
        print("\nPILOT B (P(old price wins) by number of stale pages)")
        for name, s in SB.items():
            print(f"{name:42s} " + "  ".join(f"{n} stale: {100 * s['fossil_by_n'][n][0]:3.0f}%" for n in conflict.N_STALE))
        print(f"\nsee {rep / 'summary.md'}, {rep / 'summary_b.md'}, {rep / 'examples.md'}")


if __name__ == "__main__":
    main()
