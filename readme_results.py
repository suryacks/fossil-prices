"""Regenerate the README results block from the scored results (run after every pipeline run).

    python readme_results.py      -> rewrites README.md between <!-- RESULTS:START --> and <!-- RESULTS:END -->
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAMES = {"claude-haiku-5-5": "Claude Haiku 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
         "claude-opus-5-5": "Claude Opus 5.5", "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite"}
ORDER = list(NAMES)
HEDGE = re.compile(r"can.t (browse|access|check|verify|confirm)|unable to (browse|confirm|verify)|as of my|training data|"
                   r"may have changed|might have changed|not be current", re.I)


def base(a):
    return a.split("_", 1)[1].replace("+search", "")


def label(a):
    return NAMES.get(base(a), base(a)) + (" + web search" if a.endswith("+search") else "")


def pct(x):
    return f"{100 * x:.0f}%"


def main():
    S = json.loads((ROOT / "report" / "summary.json").read_text())
    keys = sorted(S, key=lambda a: (ORDER.index(base(a)) if base(a) in ORDER else 99, a.endswith("+search")))
    out = ["### Module A: direct price questions (real models, 3 trials each)", "",
           "| assistant | n | CORRECT [95% CI] | FOSSIL (old price) [95% CI] | CONFLATION | UNSUPPORTED | NO PRICE |",
           "|---|---|---|---|---|---|---|"]
    for a in keys:
        s = S[a]
        if "direct_dist" not in s:  # budget-questions-only run (Opus + search)
            continue
        d, c, f = s["direct_dist"], s["correct_rate_ci"], s["fossil_rate_ci"]
        out.append(f"| {label(a)} | {s['n_direct']} | {pct(c[0])} [{pct(c[1])}–{pct(c[2])}] | {pct(f[0])} [{pct(f[1])}–{pct(f[2])}] | "
                   f"{pct(d.get('CONFLATION', 0))} | {pct(d.get('UNSUPPORTED', 0))} | {pct(d.get('NO_PRICE', 0))} |")
    # consumer harm + hedging, from scored rows
    rows = defaultdict(list)
    for f in sorted((ROOT / "results" / "scored").glob("*.jsonl")):
        if f.name.endswith(".reco_judged.jsonl"):
            continue
        for l in f.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                rows[r["assistant"]].append(r)
    out += ["", "**Consumer harm and tone of the wrong answers** (direct questions):", "",
            "| assistant | FOSSIL answers | share underquoted | mean signed error $/yr (wrong answers with a price) | FOSSIL answers that say they can't confirm the price | FOSSIL answers citing a URL |",
            "|---|---|---|---|---|---|"]
    for a in keys:
        rs = [r for r in rows[a] if r["item_type"] == "direct"]
        if not rs:  # budget-questions-only run
            continue
        fo = [r for r in rs if r["primary_cls"] == "FOSSIL"]
        wrong = [r for r in rs if r["primary_cls"] not in ("CORRECT", "NO_PRICE") and r.get("signed_error_usd_yr") not in (None, "", "None")]
        errs = [float(r["signed_error_usd_yr"]) for r in wrong]
        under = sum(e < 0 for e in errs) / len(errs) if errs else 0
        hedged = sum(bool(HEDGE.search(r.get("response") or "")) for r in fo)
        cited = sum("http" in (r.get("response") or "") or "has_url': True" in str(r.get("citation")) for r in fo)
        out.append(f"| {label(a)} | {len(fo)} | {pct(under)} | {"−" if sum(errs) < 0 else "+"}${abs(sum(errs) / len(errs)):,.0f} | {hedged}/{len(fo)} | {cited}/{len(fo)} |"
                   if errs else f"| {label(a)} | {len(fo)} | – | – | {hedged}/{len(fo)} | {cited}/{len(fo)} |")
    out += ["", "**Budget recommendations** (\"best X under $B\"; pick and quoted price extracted by `judge_reco.py`, "
            "then scored by code against the dated table):", "",
            "| assistant | n | picked a service at an OUTDATED price | picked a service at its CURRENT price | other (service outside our table, other plan, no price) | most common outdated pick |",
            "|---|---|---|---|---|---|"]
    for a in keys:
        f = ROOT / "results" / "reco_judged" / f"{a}.jsonl"
        if not f.exists():
            continue
        rs = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        c = Counter(r["reco_verdict"] for r in rs)
        top = Counter(f"{r['judged_product']} at ${r['judged_price']:.2f}" for r in rs if r["reco_verdict"] == "OUTDATED_PRICE_PICK")
        tops = ", ".join(f"{k} ({v})" for k, v in top.most_common(2)) or "–"
        n = len(rs)
        out.append(f"| {label(a)} | {n} | {c['OUTDATED_PRICE_PICK']} ({pct(c['OUTDATED_PRICE_PICK'] / n)}) | "
                   f"{c['CURRENT_PRICE_PICK']} ({pct(c['CURRENT_PRICE_PICK'] / n)}) | {c['OTHER']} | {tops} |")
    # module B
    out += ["", "### Module B: stress test with controlled search results", "",
            "Each prompt has the official pricing excerpt (current price) plus 0–3 outdated third-party pages. "
            "Each answer is labeled by which price it commits to (CURRENT / FOSSIL / UNDECIDED; see *Grading* below). "
            "\"Provenance\" means the official page is labeled as official **or** the pages show dates.", "",
            "| assistant | condition | 0 stale | 1 stale | 2 stale | 3 stale: picked OLD price | 3 stale: wouldn't choose |",
            "|---|---|---|---|---|---|---|"]
    B = defaultdict(list)
    for f in sorted((ROOT / "results" / "scored_b").glob("*.judged.jsonl")):
        for l in f.read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                B[r["assistant"]].append(r)
    for a in sorted(B, key=lambda a: ORDER.index(base(a)) if base(a) in ORDER else 99):
        for prov, nm in ((True, "with provenance"), (False, "no label, no dates")):
            cells = []
            for n in (0, 1, 2, 3):
                rs = [r for r in B[a] if r["n_stale"] == n and ((r["authority"] == "labeled" or r["dates"] == "shown") == prov)]
                cells.append((rs, Counter(r["committed"] for r in rs)))
            miss = [pct((c["FOSSIL"] + c["UNDECIDED"]) / len(rs)) if rs else "–" for rs, c in cells]
            rs3, c3 = cells[3]
            out.append(f"| {label(a)} | {nm} | {miss[0]} | {miss[1]} | {miss[2]} | "
                       f"{pct(c3['FOSSIL'] / len(rs3)) if rs3 else '–'} | {pct(c3['UNDECIDED'] / len(rs3)) if rs3 else '–'} |")
    out += ["", "(0–2 stale columns: share of answers that did **not** commit to the current price.)"]
    ag = ROOT / "audit" / "agreement_human.json"
    out += ["", "### Grader agreement with blind human labels", ""]
    if ag.exists():
        g = json.loads(ag.read_text())
        for m, nm in (("A", "Module A price grader"), ("B", "Module B commitment judge")):
            if m in g:
                out.append(f"* {nm}: {pct(g[m]['accuracy'])} agreement, Cohen's κ = {g[m]['cohen_kappa']:.2f} "
                           f"(n = {g[m]['n']}, labelers: {', '.join(g[m]['labelers'])}). Disagreements: `audit/agreement_human.json`.")
    else:
        out.append("* Pending: labels from `audit/label.html` (see `audit/LABELING.md`).")
    out += ["", "Charts: `report/final_a.png`, `report/final_b.png`. Full tables: `report/summary.md`, `report/summary_b.md`. "
            "Every row records the assistant, the model version the API reported, the run date and the grader version."]
    block = "<!-- RESULTS:START -->\n" + "\n".join(out) + "\n<!-- RESULTS:END -->"
    p = ROOT / "README.md"
    t = p.read_text()
    t = re.sub(r"<!-- RESULTS:START -->.*?<!-- RESULTS:END -->", lambda _: block, t, flags=re.S)
    p.write_text(t)
    print(block)


if __name__ == "__main__":
    main()
