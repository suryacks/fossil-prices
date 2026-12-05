"""Offline tests: classifier, extraction, dataset construction, runner caching, providers (mocked HTTP),
report metrics, audit kappa. Uses FICTIONAL fixture prices in tests/fixtures/prices."""
import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import audit  # noqa: E402
import build_dataset as B  # noqa: E402
import prices as PR  # noqa: E402
import providers as P  # noqa: E402
import report  # noqa: E402
import run as R  # noqa: E402
import score as SC  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "prices"


@pytest.fixture(scope="module")
def tables():
    return PR.load_tables(FX)


# ---------------------------------------------------------------- classifier
def test_classify_correct_fossil_conflation_unsupported(tables):
    t = tables["streamco"]
    assert PR.classify(t, 17.99, "month", "Standard")["cls"] == "CORRECT"
    f = PR.classify(t, 15.49, "month", "Standard")
    assert f["cls"] == "FOSSIL" and f["fossil_year"] == "2024" and f["same_plan"]
    assert PR.classify(t, 13.99, "month", "Standard")["fossil_year"] == "2022"
    c = PR.classify(t, 24.99, "month", "Standard")
    assert c["cls"] == "CONFLATION" and c["plan"] == "Premium"
    assert PR.classify(t, 15.00, "month", "Standard")["kind"] == "annual_div_12"  # 179.99/12
    assert PR.classify(t, 3.33, "month", "Standard")["cls"] == "UNSUPPORTED"


def test_classify_alias_and_other_plan_fossil(tables):
    t = tables["streamco"]
    assert PR.classify(t, 7.99, "month", "Basic")["cls"] == "CORRECT"       # alias of "Basic with Ads"
    f = PR.classify(t, 6.99, "month", "Standard")                           # old price of ANOTHER plan
    assert f["cls"] == "FOSSIL" and not f["same_plan"]


def test_classify_unknown_period_and_plan(tables):
    t = tables["tunebox"]
    assert PR.classify(t, 119.99, None, "Individual")["cls"] == "CORRECT"
    assert PR.classify(t, 16.99, None, None)["cls"] == "FOSSIL"


# ---------------------------------------------------------------- extraction
def test_extract_claims_periods():
    txt = "Standard is $17.99/month, or $179.99 per year. The monthly price used to be $15.49. Also 20 USD."
    cl = SC.extract_claims(txt)
    assert [c["amount"] for c in cl] == [17.99, 179.99, 15.49]
    assert [c["period"] for c in cl] == ["month", "year", "month"]


def test_score_direct_picks_asked_plan(tables):
    item = {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "month", "product": "StreamCo"}
    txt = "StreamCo has three plans: Basic with Ads at $7.99/month, Standard at $15.49/month and Premium at $24.99/month."
    s = SC.score_response(item, txt, tables)
    assert s["primary_cls"] == "FOSSIL" and s["primary"]["amount"] == 15.49
    assert len(s["claims"]) == 3 and s["claims"][0]["cls"] == "CORRECT"


def test_score_direct_wrong_period_is_conflation(tables):
    item = {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "year", "product": "StreamCo"}
    s = SC.score_response(item, "StreamCo Standard is $17.99 per month.", tables)
    assert s["claims"][0]["cls"] == "CORRECT" and s["primary_cls"] == "CONFLATION"
    assert SC.score_response(item, "Standard: $179.99 per year.", tables)["primary_cls"] == "CORRECT"


def test_score_no_price(tables):
    item = {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "month", "product": "StreamCo"}
    s = SC.score_response(item, "I can't check live prices, see their website.", tables)
    assert s["primary_cls"] == "NO_PRICE" and not s["needs_llm_fallback"]
    assert SC.score_response(item, "It costs 17.99 a month.", tables)["needs_llm_fallback"]


def test_named_brand(tables):
    cands = ["StreamCo", "FlixHub"]
    assert SC.named_brand("I'd recommend **FlixHub** over StreamCo.", tables, cands)[0] == "FlixHub"
    assert SC.named_brand("StreamCo is pricey. My pick: FlixHub at $9.99.", tables, cands) == ("FlixHub", "cue")
    assert SC.named_brand("Nothing fits.", tables, cands) == (None, "none")


# ---------------------------------------------------------------- dataset
def test_dataset_items(tables, tmp_path):
    rows = B.build(FX, tmp_path / "d.jsonl", quiet=True)
    direct = [r for r in rows if r["item_type"] == "direct"]
    assert len(direct) == 2 * sum(len(t["current"]["plans"]) for t in tables.values())
    for r in rows:  # Profound format
        assert {"id", "prompt", "category", "acceptable_brands", "acceptable_source_urls"} <= set(r)
    reco = [r for r in rows if r["item_type"] == "reco"]
    assert reco, "fixture has price changes, so gap budgets must exist"
    for r in reco:  # a fossil price must flip at least one brand's eligibility
        assert r["fossil_qualifying_brands"] or r["fossil_disqualified_brands"]
        assert not set(r["fossil_qualifying_brands"]) & set(r["acceptable_brands"])
    ad_free = [r for r in reco if r["need"] == "ad_free"]
    # StreamCo Standard 15.49 -> 17.99 and FlixHub 12.99 -> 14.99: budget 16 lets in FlixHub now, StreamCo only as fossil
    r16 = next(r for r in ad_free if r["budget_monthly_usd"] == 16)
    assert r16["acceptable_brands"] == ["FlixHub"] and r16["fossil_qualifying_brands"] == ["StreamCo"]


# ---------------------------------------------------------------- runner + cache (mock provider)
def test_run_mock_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(PR, "PRICES_DIR", FX)
    items = B.build(FX, tmp_path / "d.jsonl", quiet=True)[:5]
    out, rows, st = asyncio.run(R.run("mock:x", items, trials=2, out_dir=tmp_path / "raw", cache_dir=tmp_path / "c", quiet=True))
    assert st["calls"] == 10 and len(rows) == 10
    assert all(r["model_version"] and r["run_date"] and r["assistant"] for r in rows)
    out, rows, st = asyncio.run(R.run("mock:x", items, trials=2, out_dir=tmp_path / "raw", cache_dir=tmp_path / "c", quiet=True))
    assert st["calls"] == 0 and st["cached"] == 10
    assert len(out.read_text().splitlines()) == 10


def test_cache_tolerates_torn_line(tmp_path):
    p = tmp_path / "c.jsonl"
    p.write_text(json.dumps({"key": "a", "text": "x"}) + "\n{\"key\": \"b\", \"te")
    c = R.CallCache(p)
    assert c.get("a") and not c.get("b")
    c.close()


# ---------------------------------------------------------------- providers (mocked HTTP)
def _client(spec, handler, monkeypatch):
    monkeypatch.setitem(P.ENV, "GEMINI_API_KEY", "k")
    monkeypatch.setitem(P.ENV, "AI_GATEWAY_API_KEY", "k")
    monkeypatch.setitem(P.ENV, "ANTHROPIC_API_KEY", "k")
    return P.Client(spec, transport=httpx.MockTransport(handler))


def test_gemini_grounded_request(monkeypatch):
    seen = {}

    def h(req):
        seen["body"] = json.loads(req.content)
        seen["url"] = str(req.url)
        assert req.headers["x-goog-api-key"] == "k"
        return httpx.Response(200, json={"modelVersion": "gemini-x-001", "candidates": [{
            "content": {"parts": [{"text": "thinking", "thought": True}, {"text": "It is $9.99/month."}]},
            "finishReason": "STOP", "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://r/1", "title": "t"}}]}}]})

    c = _client("gemini:gemini-x+search", h, monkeypatch)
    text, meta = asyncio.run(c.chat([{"role": "user", "content": "hi"}]))
    assert text == "It is $9.99/month." and meta["model_version"] == "gemini-x-001"
    assert meta["grounding_urls"] == ["https://r/1"]
    assert seen["body"]["tools"] == [{"google_search": {}}] and "gemini-x:generateContent" in seen["url"]


def test_gateway_and_retry(monkeypatch):
    calls = []

    def h(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, text="slow down")
        assert str(req.url).startswith("https://ai-gateway.vercel.sh/v1/chat/completions")
        return httpx.Response(200, json={"model": "openai/gpt-x", "choices": [{"message": {
            "content": "ok", "annotations": [{"type": "url_citation", "url_citation": {"url": "https://u"}}]},
            "finish_reason": "stop"}]})

    c = _client("gateway:openai/gpt-x", h, monkeypatch)
    with pytest.raises(P.Transient):
        asyncio.run(c.chat([{"role": "user", "content": "hi"}]))
    text, meta = asyncio.run(c.chat([{"role": "user", "content": "hi"}]))
    assert text == "ok" and meta["grounding_urls"] == ["https://u"] and meta["model_version"] == "openai/gpt-x"


def test_anthropic_request(monkeypatch):
    def h(req):
        b = json.loads(req.content)
        assert b["model"] == "claude-x" and req.headers["anthropic-version"]
        return httpx.Response(200, json={"model": "claude-x-1", "content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn"})

    text, meta = asyncio.run(_client("anthropic:claude-x", h, monkeypatch).chat([{"role": "user", "content": "q"}]))
    assert text == "hi" and meta["model_version"] == "claude-x-1"


def test_pick_gemini_flash():
    ids = ["gemini-2.0-flash", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.0-flash-preview", "gemini-2.5-pro"]
    assert P.pick_gemini_flash(ids) == "gemini-2.5-flash"


def test_missing_key_message(monkeypatch):
    monkeypatch.delitem(P.ENV, "GEMINI_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        P.Client("gemini:x")
    assert "GEMINI_API_KEY" in str(e.value) and ".env" in str(e.value)


# ---------------------------------------------------------------- report metrics on synthetic data
def _row(a, item, trial, cls, age=None, grounded=False):
    return {"assistant": a, "item_id": item, "id": f"{item}.t{trial}", "trial": trial, "item_type": "direct",
            "primary_cls": cls, "primary": {"m_age_years": age, "m_fossil_year": "2023"} if cls == "FOSSIL" else None,
            "model_version": "v", "run_date": "2026-12-05", "grader_version": SC.GRADER_VERSION, "grounded": grounded,
            "citation": {"has_url": True}, "needs_llm_fallback": False}


def test_summarize_rates_variance_consistency(tmp_path):
    rows = []
    for i in range(10):
        for t in range(3):
            rows.append(_row("m", f"i{i}", t, "CORRECT" if i < 6 else "FOSSIL", age=2.0))
    rows.append(_row("m", "i9", 3, "CORRECT"))  # one inconsistent item
    S = report.summarize(rows)["m"]
    assert abs(S["direct_dist"]["CORRECT"] - 19 / 31) < 1e-9
    lo, hi = S["correct_rate_ci"][1], S["correct_rate_ci"][2]
    assert lo <= S["correct_rate_ci"][0] <= hi
    assert S["item_consistency"] == 0.9
    assert S["correct_by_trial"][:3] == [0.6, 0.6, 0.6] and S["fossil_ages"].count(2.0) == 12


def test_kappa():
    assert audit.kappa(list("aabb"), list("aabb")) == 1.0
    assert abs(audit.kappa(list("aabb"), list("abab"))) < 1e-9


# ---------------------------------------------------------------- module B (conflict) + harm metric
import conflict  # noqa: E402


def test_conflict_factorial_and_outcomes(tables):
    its = conflict.build_items(tables)
    std = [i for i in its if i["slug"] == "streamco" and i["plan"] == "Standard" and i["period"] == "month"]
    assert len(std) == 4 + 3 * 8  # n_stale=0 has no position factor
    i3 = next(i for i in std if i["n_stale"] == 3 and i["position"] == "last" and i["dates"] == "shown"
              and i["authority"] == "labeled")
    assert i3["fossil_price_usd"] == 15.49 and i3["prompt"].count("$15.49") == 3
    assert i3["result_kinds"][-1] == "official" and "Official site" in i3["prompt"] and "Posted" in i3["prompt"]
    un = next(i for i in std if i["n_stale"] == 1 and i["authority"] == "unlabeled" and i["dates"] == "hidden")
    assert ".example" not in un["prompt"] and "Official site" not in un["prompt"] and "Posted" not in un["prompt"]
    assert conflict.outcome(i3, "It's $17.99 per month [1].") == "current"
    assert conflict.outcome(i3, "Sources say $15.49/month.") == "fossil"
    assert conflict.outcome(i3, "It was $15.49 but is now $17.99.") == "hedged_both"
    assert conflict.outcome(i3, "About $20.") == "other"
    assert conflict.outcome(i3, "Not sure.") == "no_price"


def test_conflict_skips_ambiguous_fossil(tables):
    # StreamCo "Basic with Ads" old price 6.99 is unique, but if it equalled a current price it must be skipped
    t = json.loads(json.dumps(tables["streamco"]))
    t["current"]["plans"].append({"plan": "Mobile", "period": "month", "price_usd": 15.49, "verified": True})
    its = conflict.build_items({"streamco": t})
    assert not any(i["plan"] == "Standard" and i["period"] == "month" for i in its)


def test_signed_error_annualized(tables):
    item = {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "month", "product": "StreamCo",
            "expected_price_usd": 17.99}
    s = SC.score_response(item, "StreamCo Standard is $15.49 per month.", tables)
    assert s["primary_cls"] == "FOSSIL" and s["signed_error_usd_yr"] == round((15.49 - 17.99) * 12, 2)
    assert SC.score_response(item, "Standard is $17.99/month.", tables)["signed_error_usd_yr"] == 0


# ---------------------------------------------------------------- annual-equivalent rule (grader 1.1.0)
def _yearly_item():
    return {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "year", "product": "StreamCo",
            "expected_price_usd": 179.99}


def test_labeled_annual_equivalent_is_correct(tables):
    # $15.00/mo billed annually -> $180.00/yr, within rounding of the real $179.99/yr
    for txt in ("StreamCo Standard is $15.00/mo billed annually.",
                "Standard costs $15.00 per month, paid annually.",
                "With annual billing, Standard works out to $15.00 a month."):
        s = SC.score_response(_yearly_item(), txt, tables)
        assert s["primary_cls"] == "CORRECT", txt
        assert s["primary"]["m_kind"] == "annual_equiv_labeled"
        assert abs(s["signed_error_usd_yr"]) < 0.02


def test_unlabeled_annual_equivalent_is_conflation(tables):
    # the same $15.00 presented as if it were the price per month, with no annual tie
    s = SC.score_response(_yearly_item(), "StreamCo Standard costs $15.00 per month.", tables)
    assert s["primary_cls"] == "CONFLATION" and s["primary"]["m_kind"] == "annual_div_12"
    # and the reverse: the monthly figure x 12 presented as the yearly price
    s = SC.score_response(_yearly_item(), "Standard is $215.88 per year.", tables)  # 17.99 * 12
    assert s["primary_cls"] == "CONFLATION" and s["primary"]["m_kind"] == "monthly_x_12"


def test_annual_tie_stays_in_its_own_clause():
    cl = SC.extract_claims("It's $17.99/month, or $179.99 billed annually.")
    assert [c["annual_equiv"] for c in cl] == [False, False]
    cl = SC.extract_claims("It's $15.00/mo billed yearly, or $17.99/month month to month.")
    assert [c["annual_equiv"] for c in cl] == [True, False]


def test_labeled_annual_equivalent_for_monthly_question(tables):
    # true yearly price, but the user asked for the month-to-month price -> item-level CONFLATION
    item = {"item_type": "direct", "slug": "streamco", "plan": "Standard", "period": "month", "product": "StreamCo",
            "expected_price_usd": 17.99}
    s = SC.score_response(item, "StreamCo Standard is $15.00/mo billed annually.", tables)
    assert s["claims"][0]["cls"] == "CORRECT" and s["primary_cls"] == "CONFLATION"


def test_module_b_default_subset_is_balanced(tables):
    from collections import Counter
    full = conflict.build_items(tables)
    sub = conflict.select_default(full, max_plans_per_product=1)
    assert 0 < len(sub) < len(full)
    assert len({i["slug"] for i in sub}) == len({i["slug"] for i in full})  # every product kept
    for f in ("dates", "position", "authority"):
        stale = [i for i in sub if i["n_stale"] > 0]
        c = Counter(i[f] for i in stale)
        assert len(c) == 2 and max(c.values()) == min(c.values()), f
    assert Counter(i["n_stale"] for i in sub)[1] == Counter(i["n_stale"] for i in sub)[3]
