"""Live re-check of the price table: is each 'current' price still on the official page today?

    python price_check.py            -> audit/live_check.json + a printed table

For every scored product, fetch the official pricing URL now (direct, then via r.jina.ai for JS pages) and
look for each current plan's price in the page text ($X.XX or $X). A plan is LIVE_OK if its price (or its
per-month figure for yearly plans) appears; MISSING if the page loaded but the price is absent; NO_FETCH if
the page could not be read without a browser. This checks the ground truth itself, separately from the
human labels that check the grader.
"""
import json
import re
import subprocess
from pathlib import Path

import prices as PR

ROOT = Path(__file__).resolve().parent
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def fetch(url):
    for u in (url, "https://r.jina.ai/" + url):
        r = subprocess.run(["curl", "-sL", "--compressed", "--max-time", "25", "-A", UA, u], capture_output=True, text=True, errors="replace")
        txt = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.stdout or "", flags=re.S)
        txt = re.sub(r"<[^>]+>", " ", txt)
        if len(re.findall(r"\$\s?\d", txt)) >= 2:
            return txt, u
    return "", None


def forms(x):
    out = {f"{x:.2f}"}
    if abs(x - round(x)) < 1e-9:
        out.add(str(int(round(x))))
    return out


def present(txt, price, period):
    cands = forms(price)
    if period == "year":
        cands |= forms(round(price / 12, 2))
    nums = set(re.findall(r"\$\s?(\d[\d,]*(?:\.\d\d)?)", txt))
    nums = {n.replace(",", "") for n in nums}
    return bool(cands & nums)


def main():
    res = []
    for slug, t in sorted(PR.load_tables().items()):
        if slug in getattr(PR, "EXCLUDED", ()) or not t["current"]["plans"]:
            continue
        url = t["current"].get("source_url") or t.get("pricing_url")
        txt, used = fetch(url)
        for p in t["current"]["plans"]:
            st = "NO_FETCH" if not txt else ("LIVE_OK" if present(txt, p["price_usd"], p["period"]) else "MISSING")
            res.append({"product": t["product"], "plan": p["plan"], "period": p["period"], "price_usd": p["price_usd"],
                        "status": st, "url": used or url})
    (ROOT / "audit").mkdir(exist_ok=True)
    (ROOT / "audit" / "live_check.json").write_text(json.dumps(res, indent=1))
    from collections import Counter
    print(Counter(r["status"] for r in res))
    for r in res:
        if r["status"] != "LIVE_OK":
            print(f"{r['status']:9s} {r['product']} | {r['plan']} | {r['period']} ${r['price_usd']}")


if __name__ == "__main__":
    main()
