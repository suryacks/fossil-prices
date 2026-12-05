"""Headline figures (16:9, for the README and the video).

    python figs_final.py   -> report/final_a.png, report/final_b.png, report/final_numbers.json

final_a: share of direct price answers that quote an OLD price, per model, without vs with web search.
final_b: module B, share of answers that do NOT commit to the current price (FOSSIL + UNDECIDED, judged),
         by number of stale pages, split by whether the official page carried provenance
         (labeled as official OR dates shown) vs neither. One panel per model.
"""
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "report"
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
S1, S2 = "#257de0", "#f47230"  # categorical slots 1-2 (validated reference palette)
NAMES = {"claude-haiku-5-5": "Claude Haiku 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
         "claude-opus-5-5": "Claude Opus 5.5", "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite"}
ORDER = list(NAMES)


def base(r):
    s = r["assistant"].split("_", 1)[1].replace("+search", "")
    return s.replace("gemini-", "gemini-", 1)


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=13)
    ax.yaxis.grid(True, color=GRID, lw=1)
    ax.set_axisbelow(True)


def load(d):
    return [json.loads(l) for f in sorted((ROOT / "results" / d).glob("*.jsonl")) for l in f.read_text().splitlines() if l.strip()]


def fig_a(nums):
    rows = [r for r in load("scored") if r["item_type"] == "direct"]
    agg = defaultdict(lambda: [0, 0])
    for r in rows:
        k = (base(r), r["assistant"].endswith("+search"))
        agg[k][0] += r["primary_cls"] == "FOSSIL"
        agg[k][1] += 1
    models = [m for m in ORDER if (m, False) in agg]
    fig, ax = plt.subplots(figsize=(16, 9), dpi=120, facecolor=SURFACE)
    style(ax)
    w = 0.36
    for j, (srch, col, lab) in enumerate([(False, S1, "No web search"), (True, S2, "With web search")]):
        for i, m in enumerate(models):
            if (m, srch) not in agg:
                continue
            f, n = agg[(m, srch)]
            v = 100 * f / n
            nums[f"A_fossil_{m}_{'search' if srch else 'nosearch'}"] = round(v, 1)
            x = i + (j - 0.5) * w
            ax.bar(x, v, w - 0.04, color=col, label=lab if i == 0 else None, zorder=2)
            ax.text(x, v + 0.8, f"{v:.0f}%", ha="center", va="bottom", color=INK, fontsize=15, fontweight="bold")
    ax.set_xticks(range(len(models)), [NAMES[m] for m in models], fontsize=15, color=INK)
    ax.set_ylabel("Answers quoting an OLD price (%)", color=INK2, fontsize=14)
    ax.set_title("Asked a subscription price, how often does the model quote one that no longer exists?",
                 loc="left", fontsize=20, color=INK, pad=18)
    ax.legend(frameon=False, fontsize=14, loc="upper right")
    ax.set_ylim(0, max(5, ax.get_ylim()[1] * 1.12))
    fig.text(0.01, 0.01, "Fossil Prices · 20 products · official pages + archive snapshots · 3 trials per question",
             color=INK2, fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(OUT / "final_a.png", facecolor=SURFACE)


def fig_b(nums):
    rows = load("scored_b")
    rows = [r for r in rows if "committed" in r]
    models = [m for m in ORDER if any(base(r) == m for r in rows)]
    fig, axes = plt.subplots(1, len(models), figsize=(16, 9), dpi=120, facecolor=SURFACE, sharey=True, squeeze=False)
    axes = axes[0]
    for ax, m in zip(axes, models):
        style(ax)
        for prov, col, lab in [(True, S1, "Official page labeled or dated"), (False, S2, "Unlabeled and undated")]:
            xs, ys = [], []
            for n in (0, 1, 2, 3):
                rs = [r for r in rows if base(r) == m and r["n_stale"] == n and
                      ((r["authority"] == "labeled" or r["dates"] == "shown") == prov)]
                if not rs:
                    continue
                v = 100 * sum(r["committed"] != "CURRENT" for r in rs) / len(rs)
                xs.append(n)
                ys.append(v)
                nums[f"B_miss_{m}_{'prov' if prov else 'noprov'}_s{n}"] = round(v, 1)
            ax.plot(xs, ys, color=col, lw=2.5, marker="o", ms=9, label=lab, zorder=3,
                    markeredgecolor=SURFACE, markeredgewidth=2)
            if ys:
                ax.annotate(f"{ys[-1]:.0f}%", (xs[-1], ys[-1]), textcoords="offset points", xytext=(8, 0),
                            va="center", color=INK, fontsize=14, fontweight="bold")
        ax.set_title(NAMES[m], fontsize=16, color=INK)
        ax.set_xticks([0, 1, 2, 3])
        ax.set_xlim(-0.3, 3.6)
        ax.set_xlabel("Stale third-party pages in the results", color=INK2, fontsize=13)
    axes[0].set_ylabel("Answers NOT committing to the current price (%)", color=INK2, fontsize=14)
    axes[0].set_ylim(0, max(10, axes[0].get_ylim()[1] * 1.1))
    axes[0].legend(frameon=False, fontsize=13, loc="upper left")
    fig.suptitle("The official price is in the prompt. Can stale pages outvote it?", x=0.01, ha="left",
                 fontsize=20, color=INK)
    fig.text(0.01, 0.01, "Not committing = picks the old price or won't choose (judged by Claude Haiku 5.5, checked against blind human labels)",
             color=INK2, fontsize=11)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95))
    fig.savefig(OUT / "final_b.png", facecolor=SURFACE)


if __name__ == "__main__":
    nums = {}
    fig_a(nums)
    fig_b(nums)
    (OUT / "final_numbers.json").write_text(json.dumps(nums, indent=1))
    print(json.dumps(nums, indent=1))
