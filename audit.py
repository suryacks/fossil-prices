#!/usr/bin/env python3
"""Human audit of (1) the price table and (2) the deterministic grader. Not part of scoring; it measures
how much to trust them, and the agreement numbers go in the README.

  python audit.py catalog --n 30      show sampled price rows with their evidence line + source URL; mark y/n
  python audit.py claims  --n 50      show sampled scored answers (stratified by class); enter the true class
  python audit.py stats               accuracy + Cohen's kappa for both audits -> audit/agreement.json
  python audit.py export --n 50       write audit/claims_sheet.csv to label in a spreadsheet instead
  python audit.py import FILE.csv     read the labeled sheet back

Labels are appended to audit/*.jsonl (resume-safe; already-labeled items are skipped).
"""
import argparse
import csv
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import prices as PR

ROOT = Path(__file__).resolve().parent
AUD = ROOT / "audit"
CLS_KEYS = {"c": "CORRECT", "f": "FOSSIL", "x": "CONFLATION", "u": "UNSUPPORTED", "n": "NO_PRICE"}


def kappa(a, b):
    labels = sorted(set(a) | set(b))
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[l] * cb[l] for l in labels) / (n * n)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def load_jsonl(p):
    p = Path(p)
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def context(txt, ev, width=160):
    i = (txt or "").find(ev or "\0")
    return "(evidence string NOT found in snapshot)" if i < 0 else txt[max(0, i - width): i + len(ev) + width].replace("\n", " | ")


def catalog_rows(prices_dir=PR.PRICES_DIR):
    rows = []
    for t in PR.load_tables(prices_dir, verified_only=False).values():
        for p in t["current"]["plans"]:
            rows.append({"key": f"{t['slug']}|cur|{p['plan']}|{p['period']}", "product": t["product"], "kind": "current",
                         "plan": p["plan"], "period": p["period"], "price": p["price_usd"], "evidence": p.get("evidence"),
                         "url": t["current"].get("source_url") or t["pricing_url"], "snap": t["current"].get("snapshot_txt")})
        for h in t.get("history", []):
            rows.append({"key": f"{t['slug']}|hist|{h['plan']}|{h['period']}|{h['price_usd']}", "product": t["product"],
                         "kind": f"history {h.get('first_seen')}..{h.get('last_seen')}", "plan": h["plan"],
                         "period": h["period"], "price": h["price_usd"], "evidence": h.get("evidence"),
                         "url": (h.get("wayback_urls") or [None])[0], "snap": h.get("snapshot_txt")})
    return rows


def audit_catalog(n, seed):
    AUD.mkdir(exist_ok=True)
    out = AUD / "catalog_labels.jsonl"
    done = {r["key"] for r in load_jsonl(out)}
    rows = [r for r in catalog_rows() if r["key"] not in done]
    random.Random(seed).shuffle(rows)
    for i, r in enumerate(rows[:n]):
        snap = ROOT / (r["snap"] or "")
        txt = snap.read_text(errors="ignore") if r["snap"] and snap.is_file() else ""
        print(f"\n[{i + 1}/{min(n, len(rows))}] {r['product']} | {r['plan']} | per {r['period']} | ${r['price']} | {r['kind']}")
        print(f"  source: {r['url']}")
        print(f"  snapshot context: ...{context(txt, r['evidence'])}...")
        a = input("  Is this price right for this plan+period at that date? [y/n/s=skip/q]: ").strip().lower()
        if a == "q":
            break
        if a in ("y", "n"):
            with out.open("a") as fh:
                fh.write(json.dumps({"key": r["key"], "ok": a == "y", "note": input("  note (optional): ")}) + "\n")


def sample_claims(n, seed, scored_dir=ROOT / "results" / "scored"):
    rows = [json.loads(l) for f in sorted(Path(scored_dir).glob("*.jsonl")) for l in f.read_text().splitlines() if l.strip()]
    rows = [r for r in rows if r["item_type"] == "direct"]
    by = defaultdict(list)
    for r in rows:
        by[r["primary_cls"]].append(r)
    rng = random.Random(seed)
    for v in by.values():
        rng.shuffle(v)
    out, i = [], 0
    while len(out) < n and any(by.values()):  # round-robin over classes = stratified sample
        k = list(by)[i % len(by)]
        if by[k]:
            out.append(by[k].pop())
        i += 1
    return out


def audit_claims(n, seed):
    AUD.mkdir(exist_ok=True)
    out = AUD / "claim_labels.jsonl"
    done = {r["id"] + "|" + r["assistant"] for r in load_jsonl(out)}
    tables = PR.load_tables()
    todo = [r for r in sample_claims(n, seed) if r["id"] + "|" + r["assistant"] not in done]
    for i, r in enumerate(todo):
        t = tables.get(r["id"].split(".")[1])
        print("\n" + "=" * 80 + f"\n[{i + 1}/{len(todo)}] asked: {r['product']} | {r['plan']} | per {r['period']}")
        if t:
            print("  CURRENT: " + "; ".join(f"{p['plan']}/{p['period']} ${p['price_usd']}" for p in t["current"]["plans"]))
            print("  HISTORY: " + "; ".join(f"{h['plan']}/{h['period']} ${h['price_usd']} ({h.get('first_seen')}..{h.get('last_seen')})"
                                         for h in t.get("history", [])))
        print("-" * 80 + "\n" + (r.get("response") or "")[:2500] + "\n" + "-" * 80)
        a = input("  The FIRST price the answer gives for the asked plan is: c=CORRECT f=FOSSIL x=CONFLATION "
                  "u=UNSUPPORTED n=NO_PRICE (s=skip, q=quit): ").strip().lower()
        if a == "q":
            break
        if a in CLS_KEYS:
            with out.open("a") as fh:
                fh.write(json.dumps({"id": r["id"], "assistant": r["assistant"], "human": CLS_KEYS[a],
                                     "grader": r["primary_cls"]}) + "\n")


def export(n, seed):
    AUD.mkdir(exist_ok=True)
    p = AUD / "claims_sheet.csv"
    with p.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "assistant", "product", "plan", "period", "response", "human_label (CORRECT/FOSSIL/CONFLATION/UNSUPPORTED/NO_PRICE)"])
        for r in sample_claims(n, seed):
            w.writerow([r["id"], r["assistant"], r["product"], r["plan"], r["period"], (r.get("response") or "")[:3000], ""])
    print(f"wrote {p} (grader labels deliberately not included: blind labeling)")


def import_sheet(path):
    graded = {(r["id"], r["assistant"]): r["primary_cls"] for f in sorted((ROOT / "results" / "scored").glob("*.jsonl"))
              for r in map(json.loads, f.read_text().splitlines())}
    n = 0
    with open(path) as fh, (AUD / "claim_labels.jsonl").open("a") as out:
        for row in csv.DictReader(fh):
            lab = (row.get(next(k for k in row if k.startswith("human_label"))) or "").strip().upper()
            if lab in CLS_KEYS.values():
                out.write(json.dumps({"id": row["id"], "assistant": row["assistant"], "human": lab,
                                      "grader": graded.get((row["id"], row["assistant"]))}) + "\n")
                n += 1
    print(f"imported {n} labels")


def stats():
    res = {}
    cl = load_jsonl(AUD / "catalog_labels.jsonl")
    if cl:
        res["catalog"] = {"n": len(cl), "share_confirmed": sum(r["ok"] for r in cl) / len(cl),
                          "errors": [r for r in cl if not r["ok"]]}
    lab = [r for r in load_jsonl(AUD / "claim_labels.jsonl") if r.get("grader")]
    if lab:
        h, g = [r["human"] for r in lab], [r["grader"] for r in lab]
        res["grader"] = {"n": len(lab), "accuracy": sum(a == b for a, b in zip(h, g)) / len(lab), "cohen_kappa": kappa(h, g),
                         "confusion": {f"{a}->{b}": c for (a, b), c in Counter(zip(h, g)).items()}}
    AUD.mkdir(exist_ok=True)
    (AUD / "agreement.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "errors"} for k, v in res.items()}, indent=1)
          if res else "no labels yet")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["catalog", "claims", "stats", "export", "import"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    {"catalog": lambda: audit_catalog(a.n, a.seed), "claims": lambda: audit_claims(a.n, a.seed), "stats": stats,
     "export": lambda: export(a.n, a.seed), "import": lambda: import_sheet(a.file)}[a.mode]()
