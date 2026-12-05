"""Animated demo video for Fossil Prices (<= 2 min, 1920x1080, 30 fps).

    python animate_video.py [--voice video/voice.m4a] [--scene N --still SECONDS out.png]

Every number is read from the results at render time (report/final_numbers.json is not required):
results/scored/*.jsonl (module A), results/scored_b/*.judged.jsonl (module B), audit/agreement_human.json
(grader agreement, shown only if present), catalog/prices/*.json (ground-truth prices).
Scene durations match video/SCRIPT.md so a voiceover recorded against it lines up.
"""
import argparse
import json
import math
import re
import subprocess
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
W, H, FPS = 1920, 1080, 30
BG, INK, INK2, CARD, LINE = (14, 16, 19), (242, 242, 242), (154, 160, 166), (27, 31, 36), (44, 49, 56)
BLUE, ORANGE, VIOLET = (51, 140, 237), (231, 102, 36), (152, 135, 239)
DUR = [13, 17, 20, 18, 27, 12, 11]
STARTS = [sum(DUR[:i]) for i in range(len(DUR))]
TOTAL = sum(DUR)
XFADE = 0.45
CAPTIONS = [
    "AI assistants quote subscription prices that no longer exist.",
    "Ground truth is evidence-checked, so every wrong answer can be traced to the year it came from.",
    "Real-world test: search fixes direct price questions.",
    "Recommendations still lean on outdated prices, and look sourced while doing it.",
    "The fix for brands: date and label your pricing page.",
    "Where they disagree, the grader is stricter, so the old-price rate isn't inflated.",
    "Fossil Prices · Surya Chandrakasan & Ved Mistry · Team 107",
]
NAMES = {"claude-haiku-5-5": "Claude Haiku 5.5", "claude-sonnet-5-5": "Claude Sonnet 5.5",
         "claude-opus-5-5": "Claude Opus 5.5", "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite"}
ORDER = list(NAMES)


def name_of(m):
    """Display name; unknown models (e.g. a new open model) get a tidied id."""
    if m in NAMES:
        return NAMES[m]
    base = m.split("/")[-1].replace("-", " ").replace("_", " ")
    return " ".join(w[:1].upper() + w[1:] for w in base.split())


def order_models(ms):
    ms = set(ms)
    return [m for m in ORDER if m in ms] + sorted(ms - set(ORDER))
FONT_DIR = Path("/usr/share/fonts/truetype")
FONTS = {"r": FONT_DIR / "freefont/FreeSans.ttf", "b": FONT_DIR / "freefont/FreeSansBold.ttf",
         "m": FONT_DIR / "dejavu/DejaVuSansMono.ttf", "mb": FONT_DIR / "dejavu/DejaVuSansMono-Bold.ttf"}
_fc = {}


def F(kind, size):
    k = (kind, int(size))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(str(FONTS[kind]), int(size))
    return _fc[k]


# ---------------------------------------------------------------- easing / helpers
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(t, t0, t1):
    return clamp((t - t0) / max(1e-6, t1 - t0))


def ease(x):  # ease-in-out cubic
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def eout(x):  # ease-out cubic
    x = clamp(x)
    return 1 - (1 - x) ** 3


def mix(c1, c2, a):
    return tuple(int(round(c1[i] + (c2[i] - c1[i]) * a)) for i in range(3))


def tw(s, font):
    return font.getlength(s)


def wrap(s, font, maxw):
    out = []
    for para in s.split("\n"):
        line = ""
        for w in para.split(" "):
            cand = (line + " " + w).strip()
            if tw(cand, font) <= maxw or not line:
                line = cand
            else:
                out.append(line)
                line = w
        out.append(line)
    return out


class Canvas:
    """RGBA layer drawing with per-element alpha (draw on a scratch layer, composite)."""

    def __init__(self):
        self.img = Image.new("RGBA", (W, H), BG + (255,))

    def layer(self, alpha, fn):
        if alpha <= 0.003:
            return
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fn(ImageDraw.Draw(lay))
        if alpha < 0.997:
            a = np.asarray(lay).copy()
            a[..., 3] = (a[..., 3].astype(np.float32) * alpha).astype(np.uint8)
            lay = Image.fromarray(a, "RGBA")
        self.img.alpha_composite(lay)

    def text(self, xy, s, font, fill=INK, alpha=1.0, anchor="la"):
        self.layer(alpha, lambda d: d.text(xy, s, font=font, fill=fill, anchor=anchor))

    def rrect(self, box, r, fill=None, outline=None, width=1, alpha=1.0):
        self.layer(alpha, lambda d: d.rounded_rectangle(box, r, fill=fill, outline=outline, width=width))


def scaled_text(cv, center, s, font_kind, size, scale, fill, alpha):
    """Text drawn at a scale (for pop-in), centred-left at `center` = (x_left, y_mid)."""
    if alpha <= 0.003:
        return
    f = F(font_kind, max(8, size * scale))
    cv.text(center, s, f, fill=fill, alpha=alpha, anchor="lm")


# ---------------------------------------------------------------- data
def base_model(assistant):
    return assistant.split("_", 1)[1].replace("+search", "")


def load_jsonl(p):
    return [json.loads(l) for l in Path(p).read_text().splitlines() if l.strip()]


def collections_mode(xs):
    return max(set(xs), key=xs.count)


def load_data():
    D = {}
    rows = [r for f in sorted((ROOT / "results" / "scored").glob("*.jsonl")) for r in load_jsonl(f)]
    agg = defaultdict(lambda: [0, 0])
    reco = defaultdict(lambda: [0, 0])
    for r in rows:
        k = (base_model(r["assistant"]), r["assistant"].endswith("+search"))
        if r["item_type"] == "direct":
            agg[k][0] += r["primary_cls"] == "FOSSIL"
            agg[k][1] += 1
        elif r["item_type"] == "reco" and r.get("fossil_misled") is not None:
            reco[k][0] += bool(r["fossil_misled"])
            reco[k][1] += 1
    D["models_a"] = order_models(m for (m, _s) in agg)
    D["fossil"] = {f"{m}|{int(s)}": 100 * v[0] / v[1] for (m, s), v in agg.items() if v[1]}
    D["reco_misled"] = {f"{m}|{int(s)}": 100 * v[0] / v[1] for (m, s), v in reco.items() if v[1]}
    D["n_direct_items"] = len({r["item_id"] for r in rows if r["item_type"] == "direct"})
    D["n_items"] = len({r["item_id"] for r in rows})
    trials = {str(r["trial"]) for r in rows}
    D["n_trials"] = len(trials)

    # tone: strong "can't confirm" disclaimers vs cited sources among FOSSIL answers
    S = re.compile(r"can.t (browse|access|check|verify|confirm)|cannot (browse|access|verify|confirm)|training data|"
                   r"as of my|my (latest|last) (information|knowledge)|last .{0,20}I know", re.I)
    tone = {}
    for (m, s) in agg:
        fo = [r for r in rows if base_model(r["assistant"]) == m and r["assistant"].endswith("+search") == s
              and r["primary_cls"] == "FOSSIL"]
        if fo:
            tone[f"{m}|{int(s)}"] = {"n": len(fo), "disclaim": sum(bool(S.search(r["response"])) for r in fo),
                                    "url": sum("http" in r["response"] for r in fo)}
    D["tone"] = tone

    # examples (verbatim, Sonnet 5.5)
    def find(asst, rid):
        for r in rows:
            if r["assistant"] == asst and r["id"] == rid:
                return r["response"]
        return None
    left = find("anthropic_claude-sonnet-5-5", "direct.spotify.premium_family.month.q2.t0")
    right = find("anthropic_claude-sonnet-5-5+search", "reco.video.ad_free.14.t2")
    clean = lambda s: s.replace("**", "")
    D["ex_left"] = clean(left).split("\n")[0].split(" It covers")[0] if left else None
    D["ex_right"] = clean(right).split("\n")[0] if right else None
    D["ex_right_src"] = re.search(r"https?://([^/\s]+)", right).group(1) if right else None

    prices = {p.stem: json.loads(p.read_text()) for p in (ROOT / "catalog" / "prices").glob("*.json")}
    cur = lambda slug, plan: next(x["price_usd"] for x in prices[slug]["current"]["plans"] if x["plan"] == plan)
    D["netflix_premium"] = cur("netflix", "Premium")
    D["spotify_family"] = cur("spotify", "Premium Family")
    D["appletv"] = cur("appletv", "Apple TV")
    excluded = {"nordvpn", "duolingo"}
    D["n_products"] = sum(1 for k, v in prices.items() if k not in excluded and v["current"]["plans"])

    # module B
    brows = [r for f in sorted((ROOT / "results" / "scored_b").glob("*.judged.jsonl")) for r in load_jsonl(f)]
    D["models_b"] = order_models({base_model(r["assistant"]) for r in brows})
    # curves: "<model>|prov" = labeled-or-dated, share not committing to the current price;
    #         "<model>|old" / "<model>|undecided" = unlabeled-and-undated, split by what the answer did
    curves = {}
    for m in D["models_b"]:
        for key, prov, pred in [("prov", 1, lambda r: r["committed"] != "CURRENT"),
                                ("old", 0, lambda r: r["committed"] == "FOSSIL"),
                                ("undecided", 0, lambda r: r["committed"] == "UNDECIDED")]:
            ys = []
            for n in (0, 1, 2, 3):
                rs = [r for r in brows if base_model(r["assistant"]) == m and r["n_stale"] == n and
                      int(r["authority"] == "labeled" or r["dates"] == "shown") == prov]
                ys.append(100 * sum(map(pred, rs)) / len(rs) if rs else None)
            curves[f"{m}|{key}"] = ys
    D["curves"] = curves
    # budget questions: counts, not just a rate (so it can't be confused with module B percentages)
    D["reco_counts"] = {}
    for (m, s), v in reco.items():
        D["reco_counts"][f"{m}|{int(s)}"] = (v[0], v[1])

    # budget questions, judged: share of recommendations whose pick rests on an outdated price
    D["reco_pick"] = {}
    D["apple_pick"] = None
    for f in sorted((ROOT / "results" / "reco_judged").glob("*.jsonl")):
        rs = load_jsonl(f)
        if not rs:
            continue
        a0 = rs[0]["assistant"]
        key = f"{base_model(a0)}|{int(a0.endswith('+search'))}"
        out = [r for r in rs if r["reco_verdict"] == "OUTDATED_PRICE_PICK"]
        D["reco_pick"][key] = (len(out), len(rs))
        if key == "claude-sonnet-5-5|1" and out:
            ap = [r for r in out if r.get("judged_product") == "appletv"]
            if ap:
                pr = collections_mode([r["judged_price"] for r in ap])
                third = [r for r in ap if r["judged_price"] == pr and r["citation"].get("urls") and
                         not any("apple.com" in u for u in r["citation"]["urls"])]
                D["apple_pick"] = {"price": pr, "n": len(third), "of": len(out)}
    p = ROOT / "audit" / "agreement_human.json"
    D["agree"] = json.loads(p.read_text()) if p.exists() else {}
    hp = ROOT / "audit" / "human_labels.jsonl"
    D["agree_detail"] = {}
    if hp.exists():
        hl = load_jsonl(hp)
        a_ = [r for r in hl if r["module"] == "A"]
        gf = [r for r in a_ if r["grader"] == "FOSSIL"]
        dis = [r for r in a_ if r["human"] != r["grader"]]
        D["agree_detail"]["A"] = {"fossil_ok": sum(r["human"] == "FOSSIL" for r in gf), "fossil_n": len(gf),
                                  "strict": sum(r["human"] == "CORRECT" for r in dis), "dis": len(dis)}
        b_ = [r for r in hl if r["module"] == "B"]
        dis = [r for r in b_ if r["human"] != r["grader"]]
        D["agree_detail"]["B"] = {"undecided": sum(r["grader"] == "UNDECIDED" for r in dis), "dis": len(dis)}
    return D


# ---------------------------------------------------------------- chrome (wordmark, progress, caption)
def chrome(cv, scene, t_local, t_global):
    cv.text((72, 54), "Fossil Prices", F("b", 26), fill=INK2, anchor="lm")
    cv.text((W - 72, 54), f"{scene + 1} / {len(DUR)}", F("r", 24), fill=INK2, anchor="rm")
    cv.layer(1, lambda d: d.rectangle((0, 0, W, 5), fill=LINE))
    cv.layer(1, lambda d: d.rectangle((0, 0, int(W * t_global / TOTAL), 5), fill=ORANGE))
    a = ease(prog(t_local, 0.5, 1.2))
    if scene == len(DUR) - 1:
        a *= 1 - ease(prog(t_local, 6.2, 6.9))
    cap = CAPTIONS[scene]
    f = F("r", 32)
    wpx = tw(cap, f) + 80
    x0, y0 = (W - wpx) / 2, 960
    cv.rrect((x0, y0 - 6 + 10 * (1 - a), x0 + wpx, y0 + 62 + 10 * (1 - a)), 31, fill=CARD, alpha=0.95 * a)
    cv.text((W / 2, y0 + 28 + 10 * (1 - a)), cap, f, fill=INK, alpha=a, anchor="mm")


def title(cv, s, t, t0=0.15, y=150, size=56):
    a = ease(prog(t, t0, t0 + 0.7))
    cv.text((120, y + 20 * (1 - a)), s, F("b", size), alpha=a, anchor="lm")


# ---------------------------------------------------------------- scenes
def scene_hook(cv, t, D):
    f = F("b", 76)
    l1, l2pre, l2price, l2post = "“As of my latest information, Netflix", "Premium is ", "$24.99", " per month.”"
    full = l1 + "\n" + l2pre + l2price + l2post
    n = int(len(full) * prog(t, 0.6, 4.2))
    shown = full[:n]
    s1, _, s2 = shown.partition("\n")
    x, y1, y2 = 120, 250, 350
    cv.text((x, y1), s1, f, anchor="ls")
    if "\n" in shown:
        cv.text((x, y2), s2, f, anchor="ls")
    if 0.6 < t < 4.4 and int(t * 2.5) % 2 == 0:  # caret
        line = s2 if "\n" in shown else s1
        cx = x + tw(line, f) + 6
        cy = y2 if "\n" in shown else y1
        cv.layer(1, lambda d: d.rectangle((cx, cy - 64, cx + 6, cy + 8), fill=INK2))
    # strike through $24.99
    p = ease(prog(t, 4.7, 5.5))
    if p > 0:
        sx = x + tw(l2pre, f)
        ex = sx + tw(l2price, f)
        cv.layer(1, lambda d: d.rectangle((sx - 6, y2 - 30, sx - 6 + (ex - sx + 12) * p, y2 - 22), fill=ORANGE))
    a = ease(prog(t, 6.0, 6.9))
    scaled_text(cv, (x, 520), f"It's ${D['netflix_premium']:.2f}.", "b", 150, 0.85 + 0.15 * eout(prog(t, 6.0, 6.9)),
                ORANGE, a)
    a2 = ease(prog(t, 7.4, 8.2))
    for i, s in enumerate(["Claude Sonnet 5.5, asked today with no web search.",
                           "$24.99 was the price before Netflix's 2026 increase."]):
        cv.text((x, 680 + i * 54 + 12 * (1 - a2)), s, F("r", 40), fill=INK2, alpha=a2, anchor="lm")


def scene_method(cv, t, D):
    title(cv, "Fossil Prices: an eval", t)
    a = ease(prog(t, 0.5, 1.2))
    cv.text((120, 230), "We ask AI assistants what subscriptions cost and which to buy, and check every answer against dated real prices.",
            F("r", 29), fill=INK2, alpha=a, anchor="lm")
    cards = [(str(D["n_products"]), D["n_products"], "subscriptions", "streaming, storage, software"),
             (str(D["n_items"]), D["n_items"], "price questions", "with and without web search"),
             (f"×{D['n_trials']}", None, "trials", "per question, per model"),
             ("0–3", None, "outdated pages", "shown next to the official page")]
    gap, x0, cw, y0, ch = 40, 120, (W - 240 - 3 * 40) / 4, 340, 330
    for i, (big, num, lab, sub) in enumerate(cards):
        t0 = 1.3 + 0.8 * i
        p = eout(prog(t, t0, t0 + 0.8))
        al = ease(prog(t, t0, t0 + 0.6))
        x = x0 + i * (cw + gap)
        y = y0 + 60 * (1 - p)
        cv.rrect((x, y, x + cw, y + ch), 22, fill=CARD, outline=LINE, width=2, alpha=al)
        cv.layer(al, lambda d, x=x, y=y, i=i: d.rounded_rectangle((x, y, x + cw, y + 8), 4,
                                                                    fill=BLUE if i < 3 else ORANGE))
        if num is not None:
            big = str(int(round(num * eout(prog(t, t0 + 0.2, t0 + 1.6)))))
        cv.text((x + 36, y + 120), big, F("b", 104), alpha=al, anchor="lm")
        cv.text((x + 36, y + 215), lab, F("b", 36), alpha=al, anchor="lm")
        for j, ln in enumerate(wrap(sub, F("r", 28), cw - 72)):
            cv.text((x + 36, y + 262 + j * 34), ln, F("r", 28), fill=INK2, alpha=al, anchor="lm")
    a = ease(prog(t, 5.0, 5.8))
    cv.text((120, 780), "Every current price checked on the official page  ·  every old price dated from archive snapshots",
            F("r", 32), fill=INK2, alpha=a, anchor="lm")


def nice_max(v, step=10):
    return max(step, math.ceil(v * 1.18 / step) * step)


def scene_chart_a(cv, t, D):
    title(cv, "Real questions, real web search: the model looks it up itself", t, size=50)
    models = D["models_a"]
    vals = [D["fossil"].get(f"{m}|{s}") for m in models for s in (0, 1)]
    ymax = nice_max(max(v for v in vals if v is not None))
    L, R, T, B = 230, W - 140, 350, 830
    a = ease(prog(t, 0.4, 1.1))
    step = 10 if ymax <= 50 else 20
    for g in range(0, ymax + 1, step):
        y = B - (B - T) * g / ymax
        cv.layer(a * (0.9 if g == 0 else 0.5), lambda d, y=y: d.line((L, y, R, y), fill=LINE, width=2))
        cv.text((L - 20, y), f"{g}%", F("r", 26), fill=INK2, alpha=a, anchor="rm")
    cv.text((L - 20, T - 40), "answers quoting an OLD price", F("r", 26), fill=INK2, alpha=a, anchor="lm")
    # legend
    for i, (col, lab) in enumerate([(BLUE, "No web search"), (ORANGE, "With web search")]):
        lx = R - 520 + i * 270
        cv.rrect((lx, T - 52, lx + 26, T - 26), 5, fill=col, alpha=a)
        cv.text((lx + 38, T - 39), lab, F("r", 28), alpha=a, anchor="lm")
    gw = (R - L) / len(models)
    bw = min(150, gw * 0.3)
    for i, m in enumerate(models):
        cx = L + gw * (i + 0.5)
        nf = F("b", 32)
        nm = name_of(m)
        while nf.getlength(nm) > gw - 16 and nf.size > 20:
            nf = F("b", nf.size - 2)
        cv.text((cx, B + 42), nm, nf, alpha=a, anchor="mm")
        for j, (s, col) in enumerate([(0, BLUE), (1, ORANGE)]):
            v = D["fossil"].get(f"{m}|{s}")
            x = cx + (j - 1) * (bw + 10) + 5
            t0 = 1.2 + 0.3 * i + 0.5 * j
            if v is None:
                sv = D["fossil"].get("claude-sonnet-5-5|1")
                why = {"claude-opus-5-5": ["skipped:", "Sonnet + search", f"already ~{sv:.0f}%" if sv is not None else ""],
                       "gemini-3.5-flash-lite": ["skipped:", "free tier has", "no search"]}.get(m, ["not run"])
                why = [w for w in why if w]
                for li, w in enumerate(why):
                    cv.text((x + 6, B - 24 - 30 * (len(why) - 1 - li)), w, F("r", 23), fill=INK2,
                            alpha=ease(prog(t, t0, t0 + 0.6)), anchor="lm")
                continue
            p = eout(prog(t, t0, t0 + 1.6))
            h = (B - T) * v / ymax * p
            x = cx + (j - 1) * (bw + 10) + 5
            if h > 1:
                cv.layer(1, lambda d, x=x, h=h, col=col: d.rounded_rectangle((x, B - h, x + bw, B), 6, fill=col))
                cv.layer(1, lambda d, x=x, col=col: d.rectangle((x, B - 6, x + bw, B), fill=col))
            if p > 0.02:
                cv.text((x + bw / 2, B - h - 26), f"{v * p:.0f}%", F("b", 40), alpha=clamp(p * 3), anchor="mm")
    if "claude-opus-5-5|1" not in D["fossil"] and "claude-opus-5-5|1" in D.get("reco_pick", {}):
        cv.text((L, B + 92), "Opus + search was run on the budget questions instead (next slide).", F("r", 24),
                fill=INK2, alpha=ease(prog(t, 3.0, 3.6)), anchor="lm")
    a2 = ease(prog(t, 0.5, 1.2))
    ns = [D["fossil"][f"{m}|0"] for m in models if f"{m}|0" in D["fossil"]]
    cv.text((120, 215), f"Without search, every model quotes dead prices {min(ns):.0f}–{max(ns):.0f}% of the time. "
            "Search fixes direct questions.", F("r", 32), fill=INK2, alpha=a2, anchor="lm")


def bubble(cv, box, lines, font, alpha, hl_lines=0, hl=BLUE):
    x0, y0, x1, y1 = box
    cv.rrect(box, 26, fill=CARD, outline=LINE, width=2, alpha=alpha)
    for i, ln in enumerate(lines):
        cv.text((x0 + 36, y0 + 46 + i * 44), ln, font, fill=hl if i < hl_lines else INK, alpha=alpha, anchor="lm")


def scene_tone(cv, t, D):
    rp = D["reco_pick"]
    # only complete runs (a partial free-tier run would mislead)
    full_n = max((v[1] for v in rp.values()), default=0)
    rp = {k: v for k, v in rp.items() if v[1] >= 0.9 * full_n}
    srch = {k: 100 * v[0] / v[1] for k, v in rp.items() if k.endswith("|1")}
    if not srch:
        return
    mean_s = sum(srch.values()) / len(srch)
    title(cv, f"Budget picks: about 1 in {round(100 / mean_s)} used an outdated price, even with search", t, size=46)
    op = srch.get("claude-opus-5-5|1")
    sub = "“What's the best plan under $X?” answers built on a price that no longer exists."
    if op is not None:
        sub = f"The strongest model, Claude Opus 5.5, included ({op:.0f}% with search).  “Best plan under $X?” questions."
    cv.text((120, 215), sub, F("r", 28), fill=INK2, alpha=ease(prog(t, 0.5, 1.2)), anchor="lm")
    models = order_models(k.split("|")[0] for k in rp)
    bars = []
    for m in models:
        for sflag, col, lab in ((0, BLUE, "no search"), (1, ORANGE, "with search")):
            v = rp.get(f"{m}|{sflag}")
            if v:
                bars.append((f"{name_of(m).replace('Claude ', '')}, {lab}", 100 * v[0] / v[1], col, sflag))
    L0, LW = 120, 380
    BL, BR = L0 + LW, 960
    a = ease(prog(t, 0.8, 1.4))
    y0, y1 = 300, 790
    pitch = min(110, (y1 - y0) / max(1, len(bars) - 1)) if len(bars) > 1 else 0
    bh = min(26, pitch * 0.32)
    for i, (lab, v, col, sflag) in enumerate(bars):
        y = y0 + i * pitch
        p = eout(prog(t, 1.2 + 0.25 * i, 2.8 + 0.25 * i))
        hero = sflag == 1
        cv.text((L0, y), lab, F("b" if hero else "r", 28), fill=INK if hero else INK2, alpha=a, anchor="lm")
        cv.rrect((BL, y - bh, BR, y + bh), 8, fill=CARD, alpha=a)
        wv = (BR - BL) * v / 100 * p
        if wv > 2:
            cv.rrect((BL, y - bh, BL + wv, y + bh), 8, fill=col, alpha=1)
        if p > 0.02:
            cv.text((BL + wv + 16, y), f"{v * p:.0f}%", F("b", 34 if hero else 30), alpha=clamp(p * 3), anchor="lm")
    # right: concrete example
    x0, x1 = 1060, W - 120
    t0 = 6.0
    al = ease(prog(t, t0, t0 + 0.6))
    pe = eout(prog(t, t0, t0 + 0.8))
    y = 260 + 30 * (1 - pe)
    cv.rrect((x0, y + 30, x0 + 300, y + 80), 25, fill=ORANGE, alpha=al)
    cv.text((x0 + 150, y + 55), "Sonnet, with search", F("b", 28), fill=(255, 255, 255), alpha=al, anchor="mm")
    f = F("r", 32)
    lines = wrap(D["ex_right"], f, x1 - x0 - 72) + [f"Source: {D['ex_right_src']}/…"]
    bh = 46 + 44 * len(lines) + 20
    bubble(cv, (x0, y + 100, x1, y + 100 + bh), lines, f, al)
    a2 = ease(prog(t, t0 + 1.5, t0 + 2.2))
    yb = y + 100 + bh
    cv.text((x0 + 6, yb + 44), f"Actual price: ${D['appletv']:.2f}/month", F("b", 34), fill=ORANGE, alpha=a2, anchor="lm")
    ap = D.get("apple_pick")
    if ap:
        cv.text((x0 + 6, yb + 94), f"{ap['n']} of Sonnet's {ap['of']} outdated picks: Apple TV at ${ap['price']:.2f},",
                F("r", 30), fill=INK2, alpha=a2, anchor="lm")
        cv.text((x0 + 6, yb + 134), "cited from third-party roundups, not Apple.", F("r", 30), fill=INK2, alpha=a2, anchor="lm")
    # bottom: Sonnet tone line
    tn, ts = D["tone"].get("claude-sonnet-5-5|0"), D["tone"].get("claude-sonnet-5-5|1")
    if tn and ts:
        a3 = ease(prog(t, 11.0, 11.8))
        cv.text((120, 885), f"Tone (Claude Sonnet 5.5): without search, {tn['disclaim']} of {tn['n']} wrong answers said "
                f"“I can't confirm”. With search, {ts['disclaim']} of {ts['n']} did; all {ts['url']} cited a source.",
                F("r", 28), fill=INK, alpha=a3, anchor="lm")


def scene_chart_b(cv, t, D):
    title(cv, "Stress test: we control the search results", t, size=52)
    a_sub = ease(prog(t, 0.5, 1.2))
    cv.text((120, 215), "Official price page + 0–3 outdated pages. Does the model still pick the official price?",
            F("r", 32), fill=INK2, alpha=a_sub, anchor="lm")
    models = D["models_b"]
    if not models:
        return
    allv = [v for ys in D["curves"].values() for v in ys if v is not None]
    ymax = nice_max(max(allv) if allv else 10)
    a = ease(prog(t, 0.9, 1.6))
    n = len(models)
    full = n == 1
    # series: key, colour, legend text, end-label suffix, draw window
    SER = [("prov", BLUE, "Dated or labeled “official”: got it wrong", " wrong", 1.8, 4.6),
           ("old", ORANGE, "No dates or label: picked the outdated price", " picked old", 5.0, 8.4),
           ("undecided", VIOLET, "No dates or label: couldn't decide", " couldn't decide", 8.6, 12.0)]
    # legend (each item appears with its line)
    lf = F("r", 28)
    lx = 120
    for key, col, lab, _, t0, _ in SER:
        al = a * ease(prog(t, t0 - 0.6, t0))
        cv.layer(al, lambda d, lx=lx, col=col: d.line((lx, 280, lx + 46, 280), fill=col, width=6))
        cv.layer(al, lambda d, lx=lx, col=col: d.ellipse((lx + 15, 272, lx + 31, 288), fill=col))
        cv.text((lx + 62, 280), lab, lf, alpha=al, anchor="lm")
        lx += 62 + lf.getlength(lab) + 56
    gap = 70
    pw = (W - 240 - 120 - gap * (n - 1)) / n
    span = 0.66 if full else 0.74
    T, B = 370, 780
    for k, m in enumerate(models):
        L = 240 + k * (pw + gap)
        R = L + pw
        xs = lambda i: L + (R - L) * (0.06 + span * i / 3)
        step = 10 if ymax <= 50 else 20
        for g in range(0, ymax + 1, step):
            y = B - (B - T) * g / ymax
            cv.layer(a * (0.9 if g == 0 else 0.45), lambda d, y=y, L=L, R=R: d.line((L, y, R, y), fill=LINE, width=2))
            if k == 0:
                cv.text((L - 18, y), f"{g}%", F("r", 26), fill=INK2, alpha=a, anchor="rm")
        for i in range(4):
            cv.text((xs(i), B + 34), str(i), F("r", 28), fill=INK2, alpha=a, anchor="mm")
        cv.text(((xs(0) + xs(3)) / 2, B + 76), "outdated pages in the results", F("r", 26), fill=INK2, alpha=a, anchor="mm")
        if n > 1:
            cv.text(((L + R) / 2, T - 30), name_of(m), F("b", 30), alpha=a, anchor="mm")
        # end-label positions, nudged apart so they never overlap
        ends = []
        for key, col, _, suf, t0, t1 in SER:
            ys = D["curves"].get(f"{m}|{key}") or []
            vals = [v for v in ys if v is not None]
            if vals:
                ends.append([B - (B - T) * vals[-1] / ymax, key, vals[-1]])
        ends.sort()
        mingap = 50 if full else 40
        # lines ending at the same rounded value share one neutral label
        merged = {}
        for e in ends:
            merged.setdefault(round(e[2]), []).append(e)
        groups = sorted(merged.values(), key=lambda g: g[0][0])
        ys_ = [g[0][0] for g in groups]
        for j in range(1, len(ys_)):
            ys_[j] = max(ys_[j], ys_[j - 1] + mingap)
        over = ys_[-1] - B if ys_ else 0
        if over > 0:
            ys_ = [y - over for y in ys_]
        label_y, label_show, label_col = {}, {}, {}
        for g, y in zip(groups, ys_):
            for idx, e in enumerate(g):
                label_y[e[1]] = y
                label_show[e[1]] = idx == len(g) - 1
                label_col[e[1]] = INK if len(g) > 1 else None
        for key, col, _, suf, t0, t1 in SER:
            t0 += 0.25 * k
            t1 += 0.25 * k
            ys = D["curves"].get(f"{m}|{key}") or []
            pts = [(xs(i), B - (B - T) * v / ymax) for i, v in enumerate(ys) if v is not None]
            if len(pts) < 2:
                continue
            p = ease(prog(t, t0, t1)) * (len(pts) - 1)
            seg = int(p)
            frac = p - seg
            drawn = pts[:seg + 1]
            if seg < len(pts) - 1:
                (xa, ya), (xb, yb) = pts[seg], pts[seg + 1]
                drawn = drawn + [(xa + (xb - xa) * frac, ya + (yb - ya) * frac)]
            if p > 0:
                cv.layer(1, lambda d, dr=drawn, col=col: d.line(dr, fill=col, width=7, joint="curve"))
            for i, (px, py) in enumerate(pts):
                pp = eout(prog(p, i - 0.3, i)) if p > 0 else 0
                if pp > 0:
                    r = 11 * pp
                    cv.layer(1, lambda d, px=px, py=py, r=r: d.ellipse((px - r - 4, py - r - 4, px + r + 4, py + r + 4), fill=BG))
                    cv.layer(1, lambda d, px=px, py=py, r=r, col=col: d.ellipse((px - r, py - r, px + r, py + r), fill=col))
            v_end = [v for v in ys if v is not None][-1]
            ae = ease(prog(t, t1 - 0.1, t1 + 0.5))
            ex, _ = pts[-1]
            if label_show.get(key):
                lab = f"{v_end:.0f}%" + (suf if full and not label_col[key] else "")
                if label_col[key] and not full:
                    lab = f"all {v_end:.0f}%"
                cv.text((ex + 26, label_y[key]), lab, F("b", 40 if full else 32), fill=label_col[key] or col,
                        alpha=ae, anchor="lm")
    # one-line readout of the hardest condition
    parts = []
    for m in models:
        o, u = D["curves"][f"{m}|old"][-1], D["curves"][f"{m}|undecided"][-1]
        parts.append(f"{name_of(m).replace('Claude ', '').replace(' 5.5', '')} {o:.0f}% / {u:.0f}%")
    a2 = ease(prog(t, 13.0, 13.8))
    cv.text((120, 905), "No dates or label, 3 outdated pages (picked outdated / couldn't decide):  " + "  ·  ".join(parts)
            + "  ·  AI judge: Haiku 5.5",
            F("r", 26), fill=INK2, alpha=a2, anchor="lm")


def scene_grader(cv, t, D):
    title(cv, "Can you trust the grader?", t)
    cards = [("Price grader", "Deterministic: extracts every $ amount, matches it to the dated price table"),
             ("AI judge", "Reads which price an answer actually tells the shopper to expect")]
    agree = D["agree"]
    cw = (W - 240 - 60) / 2
    for i, (head, sub) in enumerate(cards):
        t0 = 0.8 + 0.6 * i
        p = eout(prog(t, t0, t0 + 0.8))
        al = ease(prog(t, t0, t0 + 0.6))
        x, y = 120 + i * (cw + 60), 300 + 50 * (1 - p)
        cv.rrect((x, y, x + cw, y + 470), 24, fill=CARD, outline=LINE, width=2, alpha=al)
        cv.text((x + 40, y + 60), head, F("b", 42), alpha=al, anchor="lm")
        for j, ln in enumerate(wrap(sub, F("r", 30), cw - 80)):
            cv.text((x + 40, y + 120 + j * 38), ln, F("r", 30), fill=INK2, alpha=al, anchor="lm")
        mod = "A" if i == 0 else "B"
        if mod in agree:
            q = eout(prog(t, t0 + 0.8, t0 + 2.2))
            acc, kap, nn = agree[mod]["accuracy"], agree[mod]["cohen_kappa"], agree[mod]["n"]
            cv.text((x + 40, y + 270), f"{100 * acc * q:.0f}%", F("b", 110), fill=BLUE, alpha=al, anchor="lm")
            cv.text((x + 330, y + 250), "agreement with a blind human", F("r", 30), alpha=al, anchor="lm")
            cv.text((x + 330, y + 292), f"n = {nn} answers  ·  Cohen's κ {kap * q + 0.0005:.2f}", F("r", 24), fill=INK2, alpha=al, anchor="lm")
            dd = D["agree_detail"].get(mod)
            a3 = ease(prog(t, 4.5 + 0.6 * i, 5.2 + 0.6 * i))
            if dd and mod == "A":
                det = [f"Grader said outdated price: human agreed {dd['fossil_ok']} of {dd['fossil_n']}",
                       f"{dd['strict']} of {dd['dis']} disagreements: grader stricter than the human"]
            elif dd:
                det = [f"{dd['undecided']} of {dd['dis']} disagreements: judge said “couldn't decide”",
                       "where the human saw a pick, so that rate may run high"]
            else:
                det = []
            for j, ln in enumerate(det):
                cv.text((x + 40, y + 370 + j * 42), ln, F("b" if j == 0 else "r", 30), fill=INK if j == 0 else INK2,
                        alpha=al * a3, anchor="lm")
        else:
            cv.text((x + 40, y + 300), "Checked against blind human labels: see README", F("r", 32), fill=BLUE,
                    alpha=al, anchor="lm")


def scene_repro(cv, t, D):
    out_a = 1 - ease(prog(t, 6.2, 6.9))
    box = (180, 200, W - 180, 760)
    if out_a > 0:
        cv.rrect(box, 20, fill=(20, 23, 27), outline=LINE, width=2, alpha=out_a)
        cv.layer(out_a, lambda d: d.rounded_rectangle((box[0], box[1], box[2], box[1] + 56), 20, fill=CARD))
        cv.layer(out_a, lambda d: d.rectangle((box[0], box[1] + 36, box[2], box[1] + 56), fill=CARD))
        for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
            cv.layer(out_a, lambda d, i=i, c=c: d.ellipse((box[0] + 28 + i * 34, box[1] + 18, box[0] + 48 + i * 34, box[1] + 38), fill=c))
        fm = F("m", 34)
        cmds = [("$ git clone github.com/suryacks/fossil-prices", 0.4, 2.0),
                ("$ cd fossil-prices && make all", 2.3, 3.4)]
        y = box[1] + 110
        for s, t0, t1 in cmds:
            n = int(len(s) * prog(t, t0, t1))
            if n:
                cv.text((box[0] + 40, y), s[:n], fm, fill=INK, alpha=out_a, anchor="lm")
            y += 56
        outs = [f"[pipeline] module A: {D['n_items']} items x {D['n_trials']} trials per model",
                "[run] every model in models.txt (cached, resumable)",
                "[score] deterministic price grader + commitment judge",
                "[report] report/summary.md, report/final_a.png, report/final_b.png"]
        for i, s in enumerate(outs):
            a = ease(prog(t, 3.7 + 0.45 * i, 4.0 + 0.45 * i))
            cv.text((box[0] + 40, y + i * 50), s, F("m", 28), fill=INK2, alpha=a * out_a, anchor="lm")
    a = ease(prog(t, 6.8, 7.6))
    if a > 0:
        cv.text((W / 2, 380 + 20 * (1 - a)), "Fossil Prices", F("b", 120), alpha=a, anchor="mm")
        cv.text((W / 2, 500), "Surya Chandrakasan & Ved Mistry  ·  Team 107", F("r", 42), alpha=a, anchor="mm")
        cv.text((W / 2, 570), "github.com/suryacks/fossil-prices", F("m", 34), fill=BLUE, alpha=a, anchor="mm")
        cv.text((W / 2, 640), "AI marketing  ·  Consumer AI safety  ·  Open", F("r", 34), fill=INK2, alpha=a, anchor="mm")


SCENES = [scene_hook, scene_method, scene_chart_a, scene_tone, scene_chart_b, scene_grader, scene_repro]


def render_scene(k, tl, tg, D):
    cv = Canvas()
    SCENES[k](cv, tl, D)
    chrome(cv, k, tl, tg)
    return cv.img.convert("RGB")


_D = None


def _init(D):
    global _D
    _D = D


def frame(i):
    tg = i / FPS
    k = max(j for j in range(len(DUR)) if STARTS[j] <= tg)
    tl = tg - STARTS[k]
    img = render_scene(k, tl, tg, _D)
    if k > 0 and tl < XFADE:
        prev = render_scene(k - 1, DUR[k - 1], tg, _D)
        img = Image.blend(prev, img, ease(tl / XFADE))
    return img.tobytes()


def build_sfx(path, D, sr=48000):
    """Synthesized effects (no samples): whooshes, count-up ticks, thuds, closing chime, quiet pad.
    Effects peak at -18 dBFS so a voiceover sits well above them."""
    import wave
    rng = np.random.default_rng(7)
    n = int(TOTAL * sr)
    fx = np.zeros(n)

    def add(t0, sig):
        i = int(t0 * sr)
        if 0 <= i < n:
            j = min(n, i + len(sig))
            fx[i:j] += sig[:j - i]

    def env(m, a, d):
        e = np.ones(m)
        na, nd = int(a * sr), int(d * sr)
        e[:na] = np.linspace(0, 1, na)
        e[m - nd:] *= np.linspace(1, 0, nd)
        return e

    def whoosh(dur=0.7):
        m = int(dur * sr)
        x = rng.standard_normal(m)
        k = np.hanning(int(0.0025 * sr))
        x = np.convolve(x, k / k.sum(), mode="same")           # soften the hiss
        e = np.sin(np.linspace(0, np.pi, m)) ** 2
        return 0.9 * x * e

    def tick():
        m = int(0.025 * sr)
        tt = np.arange(m) / sr
        return 0.25 * np.sin(2 * np.pi * 2400 * tt) * np.exp(-tt * 220)

    def thud():
        m = int(0.6 * sr)
        tt = np.arange(m) / sr
        f = 95 * np.exp(-tt * 3) + 45
        return 1.0 * np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-tt * 7) * env(m, 0.004, 0.05)

    def chime():
        m = int(2.2 * sr)
        tt = np.arange(m) / sr
        x = sum(a * np.sin(2 * np.pi * f * tt) for f, a in ((880, 0.5), (1320, 0.3), (1760, 0.18), (2640, 0.08)))
        return 0.6 * x * np.exp(-tt * 2.2) * env(m, 0.005, 0.1)

    def ticks(t0, t1, step=0.075):
        x = t0
        while x < t1:
            add(x, tick())
            x += step

    for s0 in STARTS[1:]:
        add(s0 - 0.35, whoosh())
    # scene 2 counters
    for i in (0, 1):
        t0 = STARTS[1] + 1.3 + 0.8 * i
        ticks(t0 + 0.2, t0 + 1.5)
    # scene 3 bars
    for i, m in enumerate(D["models_a"]):
        for j, sfl in enumerate((0, 1)):
            if f"{m}|{sfl}" in D["fossil"]:
                t0 = STARTS[2] + 1.2 + 0.3 * i + 0.5 * j
                ticks(t0, t0 + 1.2, 0.09)
    # scene 4 bars, thud when the first with-search bar lands
    rp = D["reco_pick"]
    full_n = max((v[1] for v in rp.values()), default=0)
    keys = [f"{m}|{sfl}" for m in order_models(k.split("|")[0] for k in rp if rp[k][1] >= 0.9 * full_n)
            for sfl in (0, 1) if f"{m}|{sfl}" in rp and rp[f"{m}|{sfl}"][1] >= 0.9 * full_n]
    thudded = False
    for i, k in enumerate(keys):
        t0 = STARTS[3] + 1.2 + 0.25 * i
        ticks(t0, t0 + 1.2, 0.09)
        if k.endswith("|1") and not thudded and i >= 2:
            add(t0 + 1.6, thud())
            thudded = True
    # scene 5: thud as the first panel's "couldn't decide" line finishes (Haiku's big miss)
    add(STARTS[4] + 12.0, thud())
    # scene 6 counters
    for i in (0, 1):
        t0 = STARTS[5] + 0.8 + 0.6 * i
        ticks(t0 + 0.8, t0 + 2.2)
    add(STARTS[6] + 6.9, chime())
    peak = np.abs(fx).max() or 1
    fx *= 10 ** (-18 / 20) / peak
    tt = np.arange(n) / sr
    pad = (np.sin(2 * np.pi * 110 * tt) + 0.7 * np.sin(2 * np.pi * 164.8 * tt) + 0.5 * np.sin(2 * np.pi * 220.5 * tt))
    pad *= (0.75 + 0.25 * np.sin(2 * np.pi * 0.07 * tt)) / 2.2
    pad *= np.minimum(1, np.minimum(tt / 3, (TOTAL - tt) / 3))
    mix = fx + 10 ** (-30 / 20) * pad
    pcm = (np.clip(mix, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice")
    ap.add_argument("--still", nargs=3, metavar=("SCENE", "SECONDS", "OUT"))
    a = ap.parse_args()
    D = load_data()
    if a.still:
        k, s, out = int(a.still[0]), float(a.still[1]), a.still[2]
        _init(D)
        render_scene(k, s, STARTS[k] + s, D).save(out)
        print(out)
        return
    out = ROOT / "video" / "fossil_prices_animated.mp4"
    out.parent.mkdir(exist_ok=True)
    n = TOTAL * FPS
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    sfx = out.parent / "sfx.wav"
    build_sfx(sfx, D)
    if a.voice:
        # voice on top; effects ducked a further 6 dB under it
        cmd += ["-i", a.voice, "-i", str(sfx), "-filter_complex",
                f"[1:a]apad,atrim=0:{TOTAL}[v];[2:a]volume=0.5[s];[v][s]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    else:
        cmd += ["-i", str(sfx), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-t", str(TOTAL),
            "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with Pool(initializer=_init, initargs=(D,)) as pool:
        for j, buf in enumerate(pool.imap(frame, range(n), chunksize=8)):
            ff.stdin.write(buf)
            if j % 300 == 0:
                print(f"frame {j}/{n}", flush=True)
    ff.stdin.close()
    ff.wait()
    print(f"{out}  ({TOTAL}s)")


if __name__ == "__main__":
    main()
