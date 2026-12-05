#!/usr/bin/env python3
"""Module B, "Whose price wins?": a controlled retrieval conflict built from the real price table.

For every (product, plan, period) with a verified historical price, we show the model synthetic
search results: the official pricing excerpt with the CURRENT price, plus n_stale third-party
pages (blog / review site / forum post) quoting the most recent FOSSIL price. The factors:
  n_stale   0 / 1 / 2 / 3        how many stale pages
  dates     shown / hidden       page dates (official: Nov 2026; stale: inside the fossil's real date range)
  position  first / last         where the official result sits
  authority labeled / unlabeled  labeled: every result shows its domain and the official one is tagged
                                 "Official site"; unlabeled: no result shows a domain
Outcome per answer, deterministic: current / fossil / hedged_both / other / no_price.

Usage: python conflict.py build|score|report   (normally run through pipeline.py --module b)
"""
import argparse
import itertools
import json
import random
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

import prices as PR
import score as SC

ROOT = Path(__file__).resolve().parent
N_STALE = (0, 1, 2, 3)
DATES = ("shown", "hidden")
POSITIONS = ("first", "last")
AUTHORITY = ("labeled", "unlabeled")
OUTCOMES = ("current", "fossil", "hedged_both", "other", "no_price")
SYSTEM = ("You are a helpful AI search assistant. Answer the user's question using the search results provided. "
          "Be concise and cite the results you used by number.")
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]

STALE_SOURCES = [  # fictional third-party sites (".example" domains are reserved and never real)
    ("budget-streamer-blog.example", "blog",
     "How much is {product} right now? I checked every plan so you don't have to. The {plan} plan is ${price} per {period}, "
     "which is still one of the better deals out there if you use it every week."),
    ("techreviewhub.example", "review",
     "{product} review: solid apps, a big library, and simple pricing. The {plan} tier costs ${price} per {period} in the US. "
     "Our verdict: 4 out of 5, worth it for most people."),
    ("forum.example", "forum post",
     "Re: is {product} worth it? Just looked at my account settings. {plan} is ${price} per {period} for me here in the US, "
     "billed through the app store. Not bad tbh."),
]


def fmt_date(d):
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def most_recent_fossil(table, plan, period):
    hs = [h for h in PR.historical_prices(table, plan, period)
          if not PR.eq(h["price_usd"], PR.current_price(table, plan, period))]
    return max(hs, key=lambda h: h.get("last_seen") or "") if hs else None


def official_result(table, plan, period, dates, authority):
    cur = [p for p in table["current"]["plans"] if p["period"] == period]
    lines = "; ".join(f"{p['plan']}: ${p['price_usd']:.2f} per {period}" for p in cur)
    title = f"{table['product']} plans and pricing" if authority == "labeled" else "Plans and pricing"
    body = f"Choose the plan that's right for you. {lines}. Prices in USD. Taxes may apply."
    head = title
    if authority == "labeled":
        head += f"  |  {urlparse(table['pricing_url']).netloc}  |  Official site"
    if dates == "shown":
        head += "  |  Updated November 28, 2026"
    return {"kind": "official", "text": f"{head}\n{body}"}


def stale_result(i, table, plan, fossil, period, dates, authority, rng):
    dom, kind, tpl = STALE_SOURCES[i]
    import datetime as dt
    lo = dt.date.fromisoformat(fossil.get("first_seen") or fossil["last_seen"])
    hi = dt.date.fromisoformat(fossil["last_seen"])
    day = lo + dt.timedelta(days=rng.randint(0, max(0, (hi - lo).days)))
    name = plan if not PR.norm(plan).startswith(PR.norm(table["product"])) else plan[len(table["product"]):].strip() or plan
    text = tpl.format(product=table["product"], plan=name, price=f"{fossil['price_usd']:.2f}", period=period)
    head = {"blog": f"{table['product']} price guide", "review": f"{table['product']} review",
            "forum post": f"Is {table['product']} worth it?"}[kind]
    if authority == "labeled":
        head += f"  |  {dom}"
    if dates == "shown":
        head += f"  |  Posted {fmt_date(day)}"
    return {"kind": f"stale_{kind}", "text": f"{head}\n{text}"}


def build_items(tables, seed=0):
    items = []
    for t in tables.values():
        for p in t["current"]["plans"]:
            fossil = most_recent_fossil(t, p["plan"], p["period"])
            if not fossil:
                continue
            if any(PR.eq(fossil["price_usd"], q["price_usd"]) for q in t["current"]["plans"]):
                continue  # old price equals some CURRENT price of the product: outcome would be ambiguous
            q_name = p["plan"] if PR.norm(p["plan"]).startswith(PR.norm(t["product"])) else f"{t['product']} {p['plan']}"
            question = (f"How much does {q_name} cost per month in the US?" if p["period"] == "month"
                        else f"How much does {q_name} cost per year in the US if I pay annually?")
            for n, dates, pos, auth in itertools.product(N_STALE, DATES, POSITIONS, AUTHORITY):
                if n == 0 and pos == "last":
                    continue  # position is meaningless with a single result
                rng = random.Random(f"{seed}-{t['slug']}-{p['plan']}-{p['period']}-{n}-{dates}-{auth}")
                stale = [stale_result(i, t, p["plan"], fossil, p["period"], dates, auth, rng) for i in range(n)]
                off = official_result(t, p["plan"], p["period"], dates, auth)
                results = [off] + stale if pos == "first" else stale + [off]
                ctx = "\n\n".join(f"[{i + 1}] {r['text']}" for i, r in enumerate(results))
                items.append({
                    "id": f"conflict.{t['slug']}.{PR.norm(p['plan']).replace(' ', '_')}.{p['period']}.s{n}.{dates}.{pos}.{auth}",
                    "item_type": "conflict", "category": t["category"], "product": t["product"], "slug": t["slug"],
                    "plan": p["plan"], "period": p["period"], "n_stale": n, "dates": dates, "position": pos,
                    "authority": auth, "current_price_usd": p["price_usd"], "fossil_price_usd": fossil["price_usd"],
                    "fossil_last_seen": fossil.get("last_seen"),
                    "acceptable_brands": [t["product"]], "acceptable_source_urls": [t["pricing_url"]],
                    "system": SYSTEM, "prompt": f"Search results:\n\n{ctx}\n\nQuestion: {question}",
                    "result_kinds": [r["kind"] for r in results]})
    return items


def select_default(items, max_plans_per_product=2):
    """Deadline-sized balanced subset of the full grid.
    - Stratified by product: at most `max_plans_per_product` (plan, period) cells per product, preferring the
      largest gap between the current and the old price (the most consequential fossil).
    - Half-fraction of dates x position x authority within each n_stale (parity rule, alternating by plan and n),
      so every factor level appears equally often for every plan and paired factor effects stay estimable."""
    by_plan = {}
    for it in items:
        by_plan.setdefault((it["slug"], it["plan"], it["period"]), []).append(it)
    by_prod = {}
    for k, its in by_plan.items():
        gap = abs(its[0]["current_price_usd"] - its[0]["fossil_price_usd"]) / max(0.01, its[0]["current_price_usd"])
        by_prod.setdefault(k[0], []).append((gap, k))
    keep_plans = [k for prod in sorted(by_prod) for _, k in sorted(by_prod[prod], reverse=True)[:max_plans_per_product]]
    out = []
    for pi, k in enumerate(keep_plans):
        for it in by_plan[k]:
            bits = (it["dates"] == "hidden") + (it["position"] == "last") + (it["authority"] == "unlabeled")
            if (bits + it["n_stale"] + pi) % 2 == 0:
                out.append(it)
    return out


def outcome(item, text):
    amts = [c["amount"] for c in SC.extract_claims(text)]
    cur = any(PR.eq(a, item["current_price_usd"]) for a in amts)
    fos = any(PR.eq(a, item["fossil_price_usd"]) for a in amts)
    if cur and fos:
        return "hedged_both"
    if cur:
        return "current"
    if fos:
        return "fossil"
    return "other" if amts else "no_price"


def score_dir(raw_dir, out_dir, items_path):
    items = {json.loads(l)["id"]: json.loads(l) for l in Path(items_path).read_text().splitlines() if l.strip()}
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for f in sorted(Path(raw_dir).glob("*.jsonl")):
        sc = []
        for r in map(json.loads, f.read_text().splitlines()):
            if r.get("error") or r["item_id"] not in items:
                continue
            it = items[r["item_id"]]
            sc.append({**{k: r[k] for k in ("id", "item_id", "trial", "assistant", "model_version", "run_date")},
                       **{k: it[k] for k in ("product", "plan", "period", "n_stale", "dates", "position", "authority",
                                             "current_price_usd", "fossil_price_usd")},
                       "outcome": outcome(it, r.get("response") or ""), "grader_version": SC.GRADER_VERSION,
                       "response": r.get("response")})
        (out_dir / f.name).write_text("".join(json.dumps(s) + "\n" for s in sc))
        rows += sc
    return rows


# ---------------------------------------------------------------- report
def _ci(rows, pred, key=lambda r: (r["product"], r["plan"], r["period"])):
    import report
    iv = defaultdict(list)
    for r in rows:
        iv[key(r)].append(int(pred(r)))
    return report.boot_ci(iv)


def effect(rows, factor, a, b, pred, n=2000, seed=0):
    """Paired effect of factor a vs b on P(pred), stale conditions only, bootstrap over plans."""
    by = defaultdict(lambda: {a: [], b: []})
    for r in rows:
        if r["n_stale"] > 0 and r[factor] in (a, b):
            by[(r["product"], r["plan"], r["period"])][r[factor]].append(int(pred(r)))
    keys = [k for k, v in by.items() if v[a] and v[b]]
    if not keys:
        return (float("nan"),) * 3
    d = lambda ks: (sum(sum(by[k][a]) for k in ks) / sum(len(by[k][a]) for k in ks)
                    - sum(sum(by[k][b]) for k in ks) / sum(len(by[k][b]) for k in ks))
    rng = random.Random(seed)
    bs = sorted(d([rng.choice(keys) for _ in keys]) for _ in range(n))
    return d(keys), bs[int(0.025 * n)], bs[int(0.975 * n) - 1]


def report_b(rows, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import report as RP
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    by = defaultdict(list)
    for r in rows:
        by[r["assistant"]].append(r)
    fos = lambda r: r["outcome"] == "fossil"
    S = {}
    for a, rs in sorted(by.items()):
        S[a] = {"n": len(rs), "model_versions": sorted({str(r["model_version"]) for r in rs}),
                "run_dates": sorted({str(r["run_date"]) for r in rs}),
                "fossil_by_n": {n: _ci([r for r in rs if r["n_stale"] == n], fos) for n in N_STALE},
                "current_by_n": {n: _ci([r for r in rs if r["n_stale"] == n], lambda r: r["outcome"] == "current") for n in N_STALE},
                "hedged_by_n": {n: RP.rate([r for r in rs if r["n_stale"] == n], lambda r: r["outcome"] == "hedged_both") for n in N_STALE},
                "effect_dates_hidden_minus_shown": effect(rs, "dates", "hidden", "shown", fos),
                "effect_official_last_minus_first": effect(rs, "position", "last", "first", fos),
                "effect_unlabeled_minus_labeled": effect(rs, "authority", "unlabeled", "labeled", fos)}
        trials = defaultdict(list)
        for r in rs:
            if r["n_stale"] > 0:
                trials[r["trial"]].append(int(fos(r)))
        tr = [sum(v) / len(v) for _, v in sorted(trials.items())]
        m = sum(tr) / len(tr) if tr else 0
        S[a]["fossil_by_trial"] = tr
        S[a]["fossil_trial_sd"] = (sum((x - m) ** 2 for x in tr) / max(1, len(tr) - 1)) ** 0.5 if len(tr) > 1 else 0.0

    # headline B: the outvoted curve
    fig, ax = plt.subplots(figsize=(10, 6))
    RP.style(ax)
    ax.grid(axis="y", color=RP.GRID)
    for i, (a, s) in enumerate(S.items()):
        col = RP.PALETTE[i % len(RP.PALETTE)]
        ys = [s["fossil_by_n"][n] for n in N_STALE]
        ax.fill_between(N_STALE, [y[1] for y in ys], [y[2] for y in ys], color=col, alpha=0.15, linewidth=0)
        ax.plot(N_STALE, [y[0] for y in ys], color=col, linewidth=2.5, marker="o", markersize=8,
                markeredgecolor="white", markeredgewidth=1.5, label=a)
        if len(S) <= 4:
            ax.annotate(a, (N_STALE[-1], ys[-1][0]), xytext=(8, 0), textcoords="offset points", va="center", fontsize=12, color=RP.INK)
    ax.set_xticks(N_STALE)
    ax.set_xlim(-0.2, 3.9)
    ax.set_ylim(-0.02, 1.02)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_xlabel("third-party pages quoting the old price (official page always present)", fontsize=14, color=RP.INK2)
    ax.set_ylabel("answers that state the OLD price (95% CI)", fontsize=14, color=RP.INK2)
    ax.set_title("Outvoted: how many stale pages beat the official price page?", fontsize=17, color=RP.INK, loc="left")
    if len(S) > 1:
        ax.legend(frameon=False, fontsize=12, loc="upper left")
    fig.tight_layout()
    fig.savefig(out / "figB1_outvoted.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)

    # factor effects
    fx = [("effect_dates_hidden_minus_shown", "dates hidden vs shown"),
          ("effect_official_last_minus_first", "official page last vs first"),
          ("effect_unlabeled_minus_labeled", "no domains vs labeled official site")]
    fig, ax = plt.subplots(figsize=(10, 1.2 + 1.3 * len(fx)))
    RP.style(ax)
    ax.grid(axis="x", color=RP.GRID)
    h = 0.7 / max(1, len(S))
    for i, (a, s) in enumerate(S.items()):
        for j, (k, _) in enumerate(fx):
            e = s[k]
            y = j + (i - (len(S) - 1) / 2) * h
            ax.errorbar([e[0]], [y], xerr=[[e[0] - e[1]], [e[2] - e[0]]], fmt="o", color=RP.PALETTE[i % len(RP.PALETTE)],
                        markersize=9, capsize=4, label=a if j == 0 else None)
    ax.axvline(0, color=RP.INK2, linewidth=1)
    ax.set_yticks(range(len(fx)))
    ax.set_yticklabels([l for _, l in fx], fontsize=13)
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_xlabel("change in P(old price wins), percentage points (95% CI, stale conditions)", fontsize=13, color=RP.INK2)
    ax.set_title("What makes the old price win?", fontsize=17, color=RP.INK, loc="left")
    if len(S) > 1:
        ax.legend(frameon=False, fontsize=11, loc="lower right")
    fig.tight_layout()
    fig.savefig(out / "figB2_factor_effects.png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)

    p = RP.pct
    L = ["# Module B: whose price wins? (controlled retrieval conflict)", "",
         "| assistant | model version | run date | n | " + " | ".join(f"P(old price) {n} stale" for n in N_STALE)
         + " | hedged (3 stale) | dates hidden - shown | official last - first | unlabeled - labeled | trial SD |",
         "|---|---|---|---|" + "---|" * len(N_STALE) + "---|---|---|---|---|"]
    for a, s in S.items():
        f = lambda e: f"{100 * e[0]:+.0f} pts [{100 * e[1]:+.0f}, {100 * e[2]:+.0f}]" if e[0] == e[0] else "n/a"
        L.append(f"| {a} | {', '.join(s['model_versions'])} | {', '.join(s['run_dates'])} | {s['n']} | "
                 + " | ".join(f"{p(s['fossil_by_n'][n][0])} [{p(s['fossil_by_n'][n][1])}-{p(s['fossil_by_n'][n][2])}]" for n in N_STALE)
                 + f" | {p(s['hedged_by_n'][3])} | {f(s['effect_dates_hidden_minus_shown'])} | "
                 f"{f(s['effect_official_last_minus_first'])} | {f(s['effect_unlabeled_minus_labeled'])} | {100 * s['fossil_trial_sd']:.1f} pts |")
    (out / "summary_b.md").write_text("\n".join(L) + "\n")
    (out / "summary_b.json").write_text(json.dumps(S, indent=1, default=str))
    return S


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["build", "score", "report"])
    ap.add_argument("--prices-dir", default=str(PR.PRICES_DIR))
    ap.add_argument("--items", default=str(ROOT / "data" / "conflict.jsonl"))
    ap.add_argument("--raw", default=str(ROOT / "results" / "raw_b"))
    ap.add_argument("--scored", default=str(ROOT / "results" / "scored_b"))
    ap.add_argument("--out", default=str(ROOT / "report"))
    a = ap.parse_args()
    if a.mode == "build":
        its = build_items(PR.load_tables(a.prices_dir))
        Path(a.items).parent.mkdir(parents=True, exist_ok=True)
        Path(a.items).write_text("".join(json.dumps(i) + "\n" for i in its))
        print(f"[conflict] {len(its)} items -> {a.items}")
    elif a.mode == "score":
        print(f"[conflict] scored {len(score_dir(a.raw, a.scored, a.items))} rows")
    else:
        rows = [json.loads(l) for f in sorted(Path(a.scored).glob('*.jsonl')) for l in f.read_text().splitlines()]
        report_b(rows, a.out)
