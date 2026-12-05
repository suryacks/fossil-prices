"""Build the <=2 min demo video from slides + headline figures.

    python make_video.py [--voice video/voice.m4a]  -> video/fossil_prices_demo.mp4

Slides are rendered with matplotlib (1920x1080), each held for its scripted duration, with a caption bar.
If a voiceover file is given it is laid under the video (trimmed/padded to the video length).
"""
import argparse
import json
import subprocess
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.image import imread

ROOT = Path(__file__).resolve().parent
V = ROOT / "video"
INK, INK2, ACC, BAD, BG = "#191919", "#666666", "#257de0", "#f47230", "#ffffff"


def slide(path, title=None, lines=(), img=None, caption=None, big=None, sub=None):
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor=BG)
    if img:
        ax = fig.add_axes([0.02, 0.1, 0.96, 0.88])
        ax.imshow(imread(img))
        ax.axis("off")
    else:
        if title:
            fig.text(0.06, 0.85, title, fontsize=40, color=INK, fontweight="bold", va="top")
        if big:
            fig.text(0.06, 0.56, big, fontsize=64, color=BAD, fontweight="bold", va="center")
        if sub:
            fig.text(0.06, 0.40, sub, fontsize=26, color=INK2, va="center", linespacing=1.5)
        y = 0.70 if not big else 0.40
        for ln in lines:
            for i, w in enumerate(textwrap.wrap(ln, 70)):
                fig.text(0.08 if i else 0.06, y, ("• " if i == 0 else "  ") + w, fontsize=26, color=INK, va="top")
                y -= 0.065
            y -= 0.02
    if caption:
        fig.patches.append(plt.Rectangle((0, 0), 1, 0.085, transform=fig.transFigure, color="#191919", zorder=5))
        fig.text(0.5, 0.042, caption, fontsize=22, color="#ffffff", ha="center", va="center", zorder=6)
    fig.savefig(path, facecolor=BG)
    plt.close(fig)


def main(voice):
    V.mkdir(exist_ok=True)
    n = json.loads((ROOT / "report" / "final_numbers.json").read_text())
    agree = {}
    p = ROOT / "audit" / "agreement_human.json"
    if p.exists():
        agree = json.loads(p.read_text())
    ag = (f"Module A: {agree['A']['accuracy']:.0%} agreement, kappa {agree['A']['cohen_kappa']:.2f} (n={agree['A']['n']})"
          if "A" in agree else "Module A: agreement with blind human labels (see README)")
    bg = (f"Module B: {agree['B']['accuracy']:.0%} agreement, kappa {agree['B']['cohen_kappa']:.2f} (n={agree['B']['n']})"
          if "B" in agree else "Module B: agreement with blind human labels (see README)")
    S = [
        ("s1", dict(title="“As of my latest information, Netflix\nPremium is $24.99 per month.”", big="It's $26.99.",
                    sub="Claude Sonnet 5.5, asked today (no web search). $24.99 was the\nprice before Netflix's 2026 increase.",
                    caption="AI assistants quote subscription prices that no longer exist."), 13),
        ("s2", dict(title="Fossil Prices: an eval", lines=[
            "20 subscriptions: streaming, storage, software",
            "Every current price verified on the official page; every old price dated from archive snapshots",
            "198 price questions × 3 trials, with and without web search",
            "A controlled test: official page + 0–3 stale pages in the prompt"],
                    caption="Ground truth is evidence-checked, so every wrong answer can be traced to the year it came from."), 17),
        ("s3", dict(img=str(ROOT / "report" / "final_a.png"),
                    caption="Without search, models quote dead prices — and almost always too low."), 20),
        ("s4", dict(title="Search changes the tone, not just the answer", lines=[
            "Without search: every old-price answer carried a warning (“I can't browse…”)",
            "With search: most remaining old-price answers were stated with no warning at all",
            "Budget questions (“best plan under $X”): 31% misled by an old price even with search"],
                    caption="When a search-grounded answer is wrong, the user gets no cue to double-check."), 18),
        ("s5", dict(img=str(ROOT / "report" / "final_b.png"),
                    caption="Hide dates and sources, and stale pages outvote the official price."), 27),
        ("s6", dict(title="Can you trust the grader?", lines=[
            "Deterministic price grader + a commitment judge for the conflict test",
            ag, bg, "Grader labels hidden from labelers; confusion matrices in the repo"],
                    caption="Graders checked against blind human labels."), 12),
        ("s7", dict(title="Reproduce it", lines=[
            "git clone github.com/suryacks/fossil-prices",
            "make all      # dataset → run every model → score → report",
            "Tracks: AI marketing · Consumer AI safety · Open"],
                    caption="Fossil Prices — Surya Chandrakasan & Ved Mistry, Team 107"), 11),
    ]
    lst = V / "list.txt"
    with lst.open("w") as fh:
        for name, kw, dur in S:
            f = V / f"{name}.png"
            slide(f, **kw)
            fh.write(f"file '{f.name}'\nduration {dur}\n")
        fh.write(f"file '{S[-1][0]}.png'\n")
    total = sum(d for *_, d in S)
    out = V / "fossil_prices_demo.mp4"
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if voice:
        cmd += ["-i", voice, "-map", "0:v", "-map", "1:a", "-af", f"apad,atrim=0:{total}", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-t", str(total), "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"{out}  ({total}s)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice")
    main(ap.parse_args().voice)
