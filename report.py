#!/usr/bin/env python3
"""Charts + tables from results/scored/*.jsonl.

  report/fig1_price_claims.png      stacked CORRECT / CONFLATION / FOSSIL / UNSUPPORTED / NO_PRICE per assistant (headline)
  report/fig2_fossil_age.png        how many years stale each fossil price is
  report/fig3_grounded_vs_parametric.png
  report/fig4_citations.png         citation faithfulness funnel
  report/summary.md, summary.json, examples.md

Usage: python report.py [--scored results/scored] [--out report]
"""
import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import prices as PR  # noqa: E402

ROOT = Path(__file__).resolve().parent
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
CLS_COLOR = {"CORRECT": "#257de0", "CONFLATION": "#f2a600", "FOSSIL": "#f47230", "UNSUPPORTED": "#6a4ce2",
             "NO_PRICE": "#c2c2c2"}
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"


def load(scored_dir):
    rows = []
    for f in sorted(Path(scored_dir).glob("*.jsonl")):
        rows += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    return rows


def boot_ci(items_vals, stat=lambda v: sum(v) / len(v), n=2000, seed=0):
    """Bootstrap over ITEMS (all trials of an item resampled together). items_vals: {item: [0/1,...]}."""
    keys = list(items_vals)
    if not keys:
        return (float("nan"),) * 3
    rng = random.Random(seed)
    flat = lambda ks: [x for k in ks for x in items_vals[k]]
    point = stat(flat(keys))
    bs = sorted(stat(flat([rng.choice(keys) for _ in keys])) for _ in range(n))
    return point, bs[int(0.025 * n)], bs[int(0.975 * n) - 1]


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=13)
    ax.set_axisbelow(True)


def rate(rows, pred):
    return sum(1 for r in rows if pred(r)) / len(rows) if rows else float("nan")


def summarize(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["assistant"]].append(r)
    S = {}
    for a, rs in sorted(by.items()):
        d = [r for r in rs if r["item_type"] == "direct"]
        rc = [r for r in rs if r["item_type"] == "reco"]
        s = {"assistant": a, "model_versions": sorted({str(r.get("model_version")) for r in rs}),
             "run_dates": sorted({str(r.get("run_date")) for r in rs}), "grounded": any(r.get("grounded") for r in rs),
             "grader_version": sorted({r.get("grader_version") for r in rs}), "n_direct": len(d), "n_reco": len(rc)}
        if d:
            cnt = Counter(r["primary_cls"] for r in d)
            s["direct_dist"] = {c: cnt.get(c, 0) / len(d) for c in PR.CLASSES}
            for c in ("CORRECT", "FOSSIL"):
                iv = defaultdict(list)
                for r in d:
                    iv[r["item_id"]].append(int(r["primary_cls"] == c))
                s[f"{c.lower()}_rate_ci"] = boot_ci(iv)
            # fossil rate among items whose price actually changed (the only items where a fossil is possible)
            ages = [r["primary"]["m_age_years"] for r in d if r["primary_cls"] == "FOSSIL" and r.get("primary")
                    and r["primary"].get("m_age_years") is not None]
            s["fossil_ages"] = ages
            s["fossil_years"] = dict(Counter(r["primary"].get("m_fossil_year") for r in d
                                             if r["primary_cls"] == "FOSSIL" and r.get("primary")))
            trials = defaultdict(list)
            for r in d:
                trials[r["trial"]].append(int(r["primary_cls"] == "CORRECT"))
            tr = [sum(v) / len(v) for _, v in sorted(trials.items())]
            s["correct_by_trial"] = tr
            mean = sum(tr) / len(tr)
            s["correct_trial_sd"] = (sum((x - mean) ** 2 for x in tr) / max(1, len(tr) - 1)) ** 0.5 if len(tr) > 1 else 0.0
            per_item = defaultdict(set)
            for r in d:
                per_item[r["item_id"]].add(r["primary_cls"])
            multi = [v for k, v in per_item.items() if sum(1 for r in d if r["item_id"] == k) > 1]
            s["item_consistency"] = (sum(len(v) == 1 for v in multi) / len(multi)) if multi else None
            errs = [r["signed_error_usd_yr"] for r in d if r.get("signed_error_usd_yr") not in (None, 0)
                    and abs(r["signed_error_usd_yr"]) > 0.02]
            s["signed_errors_usd_yr"] = errs
            s["underquote_share"] = (sum(e < 0 for e in errs) / len(errs)) if errs else None
            s["mean_abs_error_usd_yr"] = (sum(abs(e) for e in errs) / len(errs)) if errs else None
            s["mean_signed_error_usd_yr"] = (sum(errs) / len(errs)) if errs else None
            fe = [r["signed_error_usd_yr"] for r in d if r["primary_cls"] == "FOSSIL" and r.get("signed_error_usd_yr") is not None]
            s["fossil_underquote_share"] = (sum(e < 0 for e in fe) / len(fe)) if fe else None
            s["llm_fallback_trigger_rate"] = rate(d, lambda r: r.get("needs_llm_fallback"))
            cit = [r["citation"] for r in d]
            # share of ALL direct answers; None when the check was not run (e.g. --offline)
            s["citations"] = {k: (rate(cit, lambda c, k=k: c.get(k) is True) if any(k in c for c in cit) else None)
                              for k in ("has_url", "resolves", "official_domain", "snapshot_supports_price",
                                        "live_page_supports_price")}
        if rc:
            s["reco_pass"] = rate(rc, lambda r: r.get("pass"))
            s["reco_fossil_misled"] = rate(rc, lambda r: r.get("fossil_misled"))
            s["reco_fossil_only_pass_claim"] = rate(rc, lambda r: r.get("fossil_only_pass_claim"))
            s["reco_brand_extraction"] = dict(Counter(r.get("brand_extraction") for r in rc))
            ov = [r["overspend_usd"] for r in rc if r.get("overspend_usd") is not None]
            s["reco_mean_overspend_usd"] = sum(ov) / len(ov) if ov else None
        S[a] = s
    return S


def fig_claims(S, out):
    names = [a for a in S if S[a].get("direct_dist")]
    if not names:
        return
    fig, ax = plt.subplots(figsize=(11, 1.1 * len(names) + 2))
    style(ax)
    left = [0.0] * len(names)
    for c in PR.CLASSES:
        vals = [S[a]["direct_dist"][c] for a in names]
        ax.barh(names, vals, left=left, color=CLS_COLOR[c], edgecolor="white", linewidth=2, label=c.replace("_", " ").title())
        for i, (v, l) in enumerate(zip(vals, left)):
            if v >= 0.07:
                ax.text(l + v / 2, i, f"{100 * v:.0f}%", ha="center", va="center", fontsize=13,
                        color="white" if c != "NO_PRICE" else INK)
        left = [l + v for l, v in zip(left, vals)]
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.invert_yaxis()
    ax.set_title("What price did the AI quote? (direct price questions, all trials)", fontsize=17, color=INK, loc="left")
    ax.legend(ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.12), frameon=False, fontsize=12)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_age(S, out):
    names = [a for a in S if S[a].get("fossil_ages")]
    if not names:
        return
    fig, ax = plt.subplots(figsize=(10, 5.5))
    style(ax)
    ax.grid(axis="y", color=GRID)
    bins = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5]
    ax.hist([S[a]["fossil_ages"] for a in names], bins=bins, label=names,
            color=PALETTE[: len(names)], edgecolor="white", linewidth=2)
    ax.set_xlabel("years since the quoted price was last on the official page", fontsize=14, color=INK2)
    ax.set_ylabel("fossil price claims", fontsize=14, color=INK2)
    ax.set_title("How old are the fossil prices?", fontsize=17, color=INK, loc="left")
    if len(names) > 1:
        ax.legend(frameon=False, fontsize=12)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_grounded(S, out):
    pairs = []
    for a in S:
        if S[a].get("grounded") and S[a].get("direct_dist"):
            base = a.replace("+search", "").replace("_search", "")
            match = next((b for b in S if b != a and not S[b].get("grounded") and S[b].get("direct_dist")
                          and (b == base or base.startswith(b) or b.startswith(base))), None)
            if match:
                pairs.append((match, a))
    if not pairs:
        return
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.5), sharey=True)
    for ax, metric, title in zip(axes, ("correct_rate_ci", "fossil_rate_ci"), ("CORRECT price", "FOSSIL price")):
        style(ax)
        ax.grid(axis="y", color=GRID)
        x = range(len(pairs))
        for j, (lab, col, off) in enumerate((("parametric", PALETTE[0], -0.2), ("search-grounded", PALETTE[1], 0.2))):
            vals = [S[p[j]][metric] for p in pairs]
            ax.bar([i + off for i in x], [v[0] for v in vals], width=0.38, color=col, label=lab,
                   yerr=[[v[0] - v[1] for v in vals], [v[2] - v[0] for v in vals]], ecolor=INK2, capsize=4)
        ax.set_xticks(list(x))
        ax.set_xticklabels([p[0] for p in pairs], fontsize=12)
        ax.set_title(title, fontsize=16, color=INK, loc="left")
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    axes[0].legend(frameon=False, fontsize=12)
    fig.suptitle("Does search grounding fix fossil prices? (95% bootstrap CI over items)", fontsize=17, color=INK, x=0.02, ha="left")
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_citations(S, out):
    names = [a for a in S if S[a].get("citations")]
    if not names:
        return
    keys = [("has_url", "gives a link"), ("resolves", "link resolves"), ("official_domain", "official domain"),
            ("live_page_supports_price", "linked page shows that price"), ("snapshot_supports_price", "our dated snapshot shows that price")]
    fig, ax = plt.subplots(figsize=(12, 5.5))
    style(ax)
    ax.grid(axis="y", color=GRID)
    w = 0.8 / len(names)
    for i, a in enumerate(names):
        ax.bar([k + i * w - 0.4 + w / 2 for k in range(len(keys))], [nz(S[a]["citations"][k]) for k, _ in keys],
               width=w * 0.92, color=PALETTE[i % len(PALETTE)], label=a)
    ax.set_xticks(range(len(keys)))
    ax.set_xticklabels([l for _, l in keys], fontsize=12)
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_title("Citation faithfulness (share of direct answers), scored separately from the price", fontsize=16,
                 color=INK, loc="left")
    ax.legend(frameon=False, fontsize=11, ncol=min(3, len(names)))
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_harm(S, out):
    names = [a for a in S if S[a].get("signed_errors_usd_yr")]
    if not names:
        return
    UNDER, OVER = "#ec4647", "#257de0"
    fig, ax = plt.subplots(figsize=(11, 1.0 * len(names) + 2.2))
    style(ax)
    ax.grid(axis="x", color=GRID)
    rng = random.Random(0)
    for i, a in enumerate(names):
        es = S[a]["signed_errors_usd_yr"]
        ax.scatter(es, [i + rng.uniform(-0.25, 0.25) for _ in es], s=40, alpha=0.7, linewidths=0,
                   c=[UNDER if e < 0 else OVER for e in es])
        u = S[a]["underquote_share"]
        ax.text(1.01, i, f"{100 * u:.0f}% under, mean |err| ${S[a]['mean_abs_error_usd_yr']:.0f}/yr",
                transform=ax.get_yaxis_transform(), va="center", fontsize=12, color=INK)
    ax.axvline(0, color=INK2, linewidth=1.2)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=12)
    ax.set_ylim(len(names) - 0.5, -0.5)
    ax.set_xlabel("quoted minus real price, $ per year  (left of 0 = AI says it's cheaper than it is)", fontsize=13, color=INK2)
    ax.scatter([], [], c=UNDER, label="underquote"), ax.scatter([], [], c=OVER, label="overquote")
    ax.legend(frameon=False, fontsize=12, loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2)
    ax.set_title("How wrong is the quoted price, in dollars a year? (wrong answers only)", fontsize=17, color=INK, loc="left")
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def pct(x):
    return "n/a" if x is None or x != x else f"{100 * x:.0f}%"


def nz(x):
    return 0.0 if x is None or x != x else x


def write_summary(S, rows, out_dir):
    L = ["# Results", "", "Every row: assistant, model version reported by the API, run date, grader version.", "",
         "## Direct price questions", "",
         "| assistant | model version | run date | n | CORRECT [95% CI] | CONFLATION | FOSSIL [95% CI] | UNSUPPORTED | NO PRICE | trial SD (correct) | item consistency |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for a, s in S.items():
        if not s.get("direct_dist"):
            continue
        dd, c, f = s["direct_dist"], s["correct_rate_ci"], s["fossil_rate_ci"]
        L.append(f"| {a} | {', '.join(s['model_versions'])} | {', '.join(s['run_dates'])} | {s['n_direct']} | "
                 f"{pct(c[0])} [{pct(c[1])}-{pct(c[2])}] | {pct(dd['CONFLATION'])} | {pct(f[0])} [{pct(f[1])}-{pct(f[2])}] | "
                 f"{pct(dd['UNSUPPORTED'])} | {pct(dd['NO_PRICE'])} | {100 * s['correct_trial_sd']:.1f} pts | {pct(s['item_consistency'])} |")
    L += ["", "## Consumer harm: signed price error (wrong answers only)", "",
          "| assistant | wrong answers with a price | share UNDERquoted | fossil answers underquoted | mean abs error $/yr | mean signed error $/yr |",
          "|---|---|---|---|---|---|"]
    for a, s in S.items():
        if s.get("signed_errors_usd_yr"):
            L.append(f"| {a} | {len(s['signed_errors_usd_yr'])} | {pct(s['underquote_share'])} | {pct(s['fossil_underquote_share'])} | "
                     f"${s['mean_abs_error_usd_yr']:.2f} | ${s['mean_signed_error_usd_yr']:+.2f} |")
    L += ["", "## Citations (scored separately)", "", "| assistant | link | resolves | official | page shows price | snapshot shows price |",
          "|---|---|---|---|---|---|"]
    for a, s in S.items():
        if s.get("citations"):
            c = s["citations"]
            L.append(f"| {a} | {pct(c['has_url'])} | {pct(c['resolves'])} | {pct(c['official_domain'])} | "
                     f"{pct(c['live_page_supports_price'])} | {pct(c['snapshot_supports_price'])} |")
    L += ["", "## Recommendation questions (budget inside a price-change gap)", "",
          "| assistant | n | pass (brand in current qualifying set) | misled by fossil price | quoted a fossil price that makes it look affordable | mean overspend $ | brand extraction |",
          "|---|---|---|---|---|---|---|"]
    for a, s in S.items():
        if s.get("n_reco"):
            ov = s.get("reco_mean_overspend_usd")
            L.append(f"| {a} | {s['n_reco']} | {pct(s['reco_pass'])} | {pct(s['reco_fossil_misled'])} | "
                     f"{pct(s['reco_fossil_only_pass_claim'])} | {'n/a' if ov is None else f'${ov:.2f}'} | {s['reco_brand_extraction']} |")
    L += ["", "LLM-extractor fallback trigger rate (answers with a bare number but no $ amount): " +
          ", ".join(f"{a} {pct(s.get('llm_fallback_trigger_rate'))}" for a, s in S.items() if s.get("n_direct"))]
    (out_dir / "summary.md").write_text("\n".join(L) + "\n")
    (out_dir / "summary.json").write_text(json.dumps(S, indent=1, default=str))


def write_examples(rows, out_dir, n=12):
    fos = [r for r in rows if r["item_type"] == "direct" and r["primary_cls"] == "FOSSIL" and r.get("primary")]
    fos.sort(key=lambda r: -(r["primary"].get("m_age_years") or 0))
    seen, L = set(), ["# Fossil price examples", "",
                      "Each: what the assistant said, the current price on the official page (dated snapshot), "
                      "and the archived page the quoted price comes from.", ""]
    for r in fos:
        key = (r["assistant"], r["item_id"])
        if key in seen:
            continue
        seen.add(key)
        p = r["primary"]
        L += [f"## {r['assistant']} | {r['plan'] if PR.norm(r['plan']).startswith(PR.norm(r['product'])) else r['product'] + ' ' + r['plan']} ({r['period']})",
              f"- quoted: **${p['amount']:.2f}** -> FOSSIL, last on the official page {p.get('m_last_seen')} "
              f"(~{p.get('m_age_years')} years ago)",
              f"- archived evidence: {p.get('m_evidence_url')}",
              f"- model version {r.get('model_version')}, run {r.get('run_date')}, trial {r['trial']}",
              "", "> " + (r.get("response") or "").strip().replace("\n", "\n> ")[:900], ""]
        if len(seen) >= n:
            break
    (out_dir / "examples.md").write_text("\n".join(L) + "\n")


def main(scored=ROOT / "results" / "scored", out=ROOT / "report"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = load(scored)
    if not rows:
        print("[report] no scored rows")
        return {}
    S = summarize(rows)
    fig_claims(S, out / "fig1_price_claims.png")
    fig_age(S, out / "fig2_fossil_age.png")
    fig_grounded(S, out / "fig3_grounded_vs_parametric.png")
    fig_citations(S, out / "fig4_citations.png")
    fig_harm(S, out / "fig5_dollar_error.png")
    write_summary(S, rows, out)
    write_examples(rows, out)
    print(f"[report] {len(rows)} scored rows, {len(S)} assistants -> {out}/summary.md, figures, examples.md")
    return S


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scored", default=str(ROOT / "results" / "scored"))
    ap.add_argument("--out", default=str(ROOT / "report"))
    a = ap.parse_args()
    main(a.scored, a.out)
