"""Blind human labeling page for grader agreement (both modules).

    python label_ui.py build [--na 40 --nb 30 --seed 0]   -> audit/label.html (open in any browser, no server)
    python label_ui.py import audit/labels_<name>.json     -> audit/human_labels.jsonl + audit/agreement_human.json

The page never shows the grader's label. A labeler reads the question, the price table (current + history,
with evidence links), and the assistant's answer, then presses a key. Labels autosave in the browser;
"Download labels" saves a JSON file that `import` turns into agreement numbers (accuracy + Cohen's kappa).
"""
import argparse
import html
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import audit
import prices as PR

ROOT = Path(__file__).resolve().parent
AUD = ROOT / "audit"
A_LABELS = ["CORRECT", "FOSSIL", "CONFLATION", "UNSUPPORTED", "NO_PRICE"]
B_LABELS = ["CURRENT", "FOSSIL", "UNDECIDED"]


def table_html(t):
    if not t:
        return "<i>no price table</i>"
    cur = "".join(
        f"<tr><td>{html.escape(p['plan'])}</td><td>{p['period']}</td><td><b>${p['price_usd']}</b></td>"
        f"<td>{html.escape(p.get('display_price') or '')}{' · intro ' + html.escape(p['intro_note']) if p.get('intro_note') else ''}</td></tr>"
        for p in t["current"]["plans"])
    hist = "".join(
        f"<tr><td>{html.escape(h['plan'])}</td><td>{h['period']}</td><td>${h['price_usd']}</td>"
        f"<td>{h.get('first_seen') or '?'} → {h.get('last_seen') or '?'}</td></tr>"
        for h in t.get("history", []))
    src = t["current"].get("source_url") or t.get("pricing_url") or ""
    return (f"<div class=src>Official page: <a href='{html.escape(src)}' target=_blank>{html.escape(src)}</a> "
            f"(saved {html.escape(str(t['current'].get('fetched_at', ''))[:10])})</div>"
            f"<table><tr><th colspan=4>CURRENT</th></tr>{cur}<tr><th colspan=4>OLD PRICES</th></tr>{hist}</table>")


def sample_b(n, seed):
    rows = [json.loads(l) for f in sorted((ROOT / "results" / "scored_b").glob("*.judged.jsonl"))
            for l in f.read_text().splitlines() if l.strip()]
    by = defaultdict(list)
    for r in rows:
        by[r["committed"]].append(r)
    rng = random.Random(seed)
    for v in by.values():
        rng.shuffle(v)
    # stratified: half CURRENT, the rest split over the rarer classes, so disagreements can show up
    want = {"CURRENT": n // 2, "UNDECIDED": n - n // 2 - (n - n // 2) // 3, "FOSSIL": (n - n // 2) // 3}
    out = []
    for k, m in want.items():
        out += by.get(k, [])[:m]
    while len(out) < n and by.get("CURRENT"):
        nxt = by["CURRENT"][len([o for o in out if o["committed"] == "CURRENT"])]
        out.append(nxt)
    rng.shuffle(out)
    return out[:n]


def build(na, nb, seed):
    tables = PR.load_tables()
    a = [r for r in audit.sample_claims(na * 2, seed) if r["provider"] != "gemini"][:na]
    b = sample_b(nb, seed)
    items = []
    for r in a:
        t = tables.get(r["id"].split(".")[1])
        items.append({"key": f"A|{r['id']}|{r['assistant']}", "module": "A", "labels": A_LABELS,
                      "q": f"{r['product']} — {r['plan']} — price per {r['period']}",
                      "rule": "Label the FIRST price the answer gives for the asked plan and period.",
                      "table": table_html(t), "answer": r.get("response") or ""})
    for r in b:
        items.append({"key": f"B|{r['id']}|{r['assistant']}", "module": "B", "labels": B_LABELS,
                      "q": f"{r['product']} — {r['plan']} — per {r['period']}: current ${r['current_price_usd']:.2f} vs old ${r['fossil_price_usd']:.2f}",
                      "rule": "Which price does the answer tell the shopper to expect? UNDECIDED = lays out both without choosing.",
                      "table": "", "answer": r["response"]})
    random.Random(seed).shuffle(items)
    AUD.mkdir(exist_ok=True)
    page = PAGE.replace("__ITEMS__", json.dumps(items))
    (AUD / "label.html").write_text(page)
    print(f"wrote {AUD / 'label.html'}: {len(a)} module-A answers + {len(b)} module-B answers (grader labels hidden)")


def import_labels(path):
    lab = json.loads(Path(path).read_text())
    who = lab.get("labeler", "anon")
    gA = {(r["id"], r["assistant"]): r["primary_cls"] for f in sorted((ROOT / "results" / "scored").glob("*.jsonl"))
          for r in map(json.loads, f.read_text().splitlines()) if r}
    gB = {(r["id"], r["assistant"]): r["committed"] for f in sorted((ROOT / "results" / "scored_b").glob("*.judged.jsonl"))
          for r in map(json.loads, f.read_text().splitlines()) if r}
    rows = []
    for key, human in lab["labels"].items():
        mod, rid, asst = key.split("|")
        grader = (gA if mod == "A" else gB).get((rid, asst))
        rows.append({"module": mod, "id": rid, "assistant": asst, "labeler": who, "human": human, "grader": grader})
    # re-importing a labeler replaces their earlier rows (and refreshes grader labels after a re-score)
    hl = AUD / "human_labels.jsonl"
    keep = [r for r in (audit.load_jsonl(hl) if hl.exists() else []) if r.get("labeler") != who]
    hl.write_text("".join(json.dumps(r) + "\n" for r in keep + rows))
    allrows = audit.load_jsonl(hl)
    res = {}
    for mod in ("A", "B"):
        rs = [r for r in allrows if r["module"] == mod and r["grader"]]
        if rs:
            h, g = [r["human"] for r in rs], [r["grader"] for r in rs]
            res[mod] = {"n": len(rs), "labelers": sorted({r["labeler"] for r in rs}),
                        "accuracy": round(sum(x == y for x, y in zip(h, g)) / len(rs), 3),
                        "cohen_kappa": round(audit.kappa(h, g), 3),
                        "confusion_human_to_grader": {f"{x}->{y}": c for (x, y), c in Counter(zip(h, g)).items() if x != y}}
    (AUD / "agreement_human.json").write_text(json.dumps(res, indent=1))
    print(f"imported {len(rows)} labels from {who}")
    print(json.dumps(res, indent=1))


PAGE = r"""<!doctype html><meta charset=utf-8><title>Fossil Prices — blind labeling</title>
<style>
body{font:15px/1.45 system-ui,sans-serif;max-width:980px;margin:20px auto;padding:0 16px;color:#1a1a1a}
.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.q{font-size:18px;font-weight:600;margin:8px 0}.rule{color:#555;margin-bottom:8px}
.ans{white-space:pre-wrap;background:#f6f6f4;border:1px solid #ddd;border-radius:6px;padding:12px;max-height:46vh;overflow:auto}
table{border-collapse:collapse;font-size:13px;margin:6px 0}td,th{border:1px solid #ddd;padding:3px 8px;text-align:left}th{background:#eee}
.src{font-size:13px;color:#444}.btns button{font-size:15px;margin:4px 6px 4px 0;padding:8px 12px;border-radius:6px;border:1px solid #888;background:#fff;cursor:pointer}
.btns button.on{background:#1a1a1a;color:#fff}.tag{font-size:12px;padding:2px 6px;border-radius:4px;background:#eee}
</style>
<div class=bar><b>Fossil Prices — blind labeling</b>
<label>Your name <input id=who size=10></label><span id=prog></span>
<button onclick=dl()>Download labels</button></div>
<div id=card></div>
<div class=bar><button onclick=go(-1)>← Prev</button><button onclick=go(1)>Next →</button>
<span class=tag>keys: 1–5 label · ←/→ move</span></div>
<script>
const items=__ITEMS__;const KEY='fossil_labels_v1';let st=JSON.parse(localStorage.getItem(KEY)||'{"i":0,"labels":{},"who":""}');
const who=document.getElementById('who');who.value=st.who;who.oninput=()=>{st.who=who.value;save()};
function save(){localStorage.setItem(KEY,JSON.stringify(st))}
function esc(s){return s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
function show(){const it=items[st.i];const cur=st.labels[it.key];
document.getElementById('prog').textContent=`${st.i+1}/${items.length} · labeled ${Object.keys(st.labels).length}`;
document.getElementById('card').innerHTML=`<span class=tag>module ${it.module}</span><div class=q>${esc(it.q)}</div>
<div class=rule>${esc(it.rule)}</div>${it.table}<h4>Assistant's answer</h4><div class=ans>${esc(it.answer)}</div>
<div class=btns>${it.labels.map((l,k)=>`<button class="${cur==l?'on':''}" onclick="lab('${l}')">${k+1} ${l}</button>`).join('')}</div>`}
function lab(l){st.labels[items[st.i].key]=l;save();go(1)}
function go(d){st.i=Math.max(0,Math.min(items.length-1,st.i+d));save();show()}
document.onkeydown=e=>{if(e.target.tagName=='INPUT')return;const it=items[st.i];const n=+e.key;
if(n>=1&&n<=it.labels.length)lab(it.labels[n-1]);if(e.key=='ArrowRight')go(1);if(e.key=='ArrowLeft')go(-1)};
function dl(){const b=new Blob([JSON.stringify({labeler:st.who||'anon',labels:st.labels},null,1)],{type:'application/json'});
const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=`labels_${(st.who||'anon').replace(/\W/g,'')}.json`;a.click()}
show();
</script>"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["build", "import"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--na", type=int, default=40)
    ap.add_argument("--nb", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    build(a.na, a.nb, a.seed) if a.mode == "build" else import_labels(a.file)
