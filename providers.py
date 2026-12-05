"""Pluggable chat providers. Model spec = PROVIDER:MODEL_ID[+search].

  gemini:gemini-2.5-flash            GEMINI_API_KEY
  gemini:gemini-2.5-flash+search     same, with Google Search grounding (AI-search realism)
  gateway:openai/gpt-5-mini          AI_GATEWAY_API_KEY  (Vercel AI Gateway, OpenAI-compatible, many vendors)
  openai:gpt-4.1-mini                OPENAI_API_KEY
  anthropic:claude-sonnet-4-5        ANTHROPIC_API_KEY
  openrouter:qwen/qwen3-235b-a22b    OPENROUTER_API_KEY
  local:qwen3:8b --base-url http://127.0.0.1:11434/v1   (Ollama / llama.cpp server, no key)
  mock:shopper                       offline deterministic fake (mock mode + tests)

Keys are read ONLY from .env next to this file (never from the shell environment) and never printed.
"""
import hashlib
import re
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent


def load_env():
    p = ROOT / ".env"
    return {k: v for k, v in dotenv_values(p).items() if v} if p.exists() else {}


ENV = load_env()

OPENAI_COMPAT = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "gateway": ("https://ai-gateway.vercel.sh/v1", "AI_GATEWAY_API_KEY"),
    "local": (None, None),
    # Modal Model APIs (OpenAI-compatible); base URL = the Model API service URL + /v1, key = "<token id>.<token secret>"
    "modal": (None, "MODAL_MODEL_KEY"),
}
KEY_FOR = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
           **{k: v[1] for k, v in OPENAI_COMPAT.items() if v[1]}}


class Fatal(Exception):
    pass


class Transient(Exception):
    pass


class RetryNow(Exception):
    pass


def have_key(provider):
    return provider in ("mock", "local") or bool(ENV.get(KEY_FOR.get(provider, "")))


def _key(name):
    k = ENV.get(name)
    if not k:
        raise SystemExit(f"Missing {name} in {ROOT / '.env'} (see .env.example)")
    return k


def split_spec(spec):
    provider, _, model = spec.partition(":")
    search = model.endswith("+search")
    return provider, model[: -len("+search")] if search else model, search


class Client:
    def __init__(self, spec, max_tokens=2048, temperature=None, timeout=180, base_url=None, extra=None,
                 transport=None):
        self.provider, self.model, self.search = split_spec(spec)
        if not self.model:
            raise SystemExit(f"model spec must be PROVIDER:MODEL_ID, got {spec!r}")
        if self.search and self.provider not in ("gemini", "anthropic", "mock"):
            raise SystemExit("+search grounding is only wired for gemini: and anthropic:")
        self.spec, self.max_tokens, self.temperature = spec, max_tokens, temperature
        self.extra = extra or {}
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=30), transport=transport)
        p = self.provider
        if p in OPENAI_COMPAT:
            base, kname = OPENAI_COMPAT[p]
            env_base = ENV.get("MODAL_BASE_URL") if p == "modal" else ENV.get("LOCAL_BASE_URL")
            self.base = (base_url or env_base or base or "").rstrip("/")
            if not self.base:
                raise SystemExit("local provider needs --base-url (e.g. http://127.0.0.1:11434/v1 for Ollama)")
            self.key = _key(kname) if kname else "none"
        elif p in ("gemini", "anthropic"):
            self.key = _key(KEY_FOR[p])
        elif p == "mock":
            self.key = None
        else:
            raise SystemExit(f"unknown provider {p!r}")

    async def aclose(self):
        await self.http.aclose()

    async def _post(self, url, headers, body):
        r = await self.http.post(url, headers=headers, json=body)
        if r.status_code == 400 and self.temperature is not None and "temperature" in r.text.lower():
            self.temperature = None
            print(f"[{self.spec}] API rejected temperature; continuing without it", file=sys.stderr)
            raise RetryNow()
        if r.status_code in (408, 429, 500, 502, 503, 504, 529):
            raise Transient(f"HTTP {r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            raise Fatal(f"HTTP {r.status_code}: {r.text[:500]}")
        return r.json()

    async def chat(self, messages, system=None):
        """messages: [{role: user|assistant, content: str}] -> (text, meta).
        meta: stop, usage, model_version (as reported by the API), grounding_urls."""
        p = self.provider
        if p == "mock":
            return mock_reply(self.model + ("+search" if self.search else ""), messages, system), {"stop": "stop", "usage": {}, "model_version": f"mock-{self.model}",
                                                     "grounding_urls": []}
        if p in OPENAI_COMPAT:
            msgs = ([{"role": "system", "content": system}] if system else []) + \
                   [{"role": m["role"], "content": m["content"]} for m in messages]
            body = {"model": self.model, "messages": msgs}
            body["max_completion_tokens" if p == "openai" else "max_tokens"] = self.max_tokens
            if self.temperature is not None:
                body["temperature"] = self.temperature
            body.update(self.extra)
            j = await self._post(f"{self.base}/chat/completions", {"Authorization": f"Bearer {self.key}"}, body)
            ch = (j.get("choices") or [{}])[0]
            msg = ch.get("message") or {}
            cites = [a.get("url_citation", {}).get("url") for a in msg.get("annotations") or []
                     if a.get("type") == "url_citation"] + list(j.get("citations") or [])  # OpenAI search / Perplexity
            return msg.get("content") or "", {
                "stop": ch.get("finish_reason"), "usage": j.get("usage"), "model_version": j.get("model"),
                "grounding_urls": [c for c in cites if isinstance(c, str)]}
        if p == "anthropic":
            body = {"model": self.model, "max_tokens": self.max_tokens,
                    "messages": [{"role": m["role"], "content": m["content"]} for m in messages]}
            if system:
                body["system"] = system
            if self.temperature is not None:
                body["temperature"] = self.temperature
            body.update(self.extra)
            if self.search:  # Anthropic server-side web search (AI-search realism, like Gemini grounding)
                body["tools"] = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 3}]
            hdr = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
            j = await self._post("https://api.anthropic.com/v1/messages", hdr, body)
            for _ in range(3):  # server tools may pause a long turn; resume it with the partial content
                if j.get("stop_reason") != "pause_turn":
                    break
                body["messages"] = body["messages"] + [{"role": "assistant", "content": j["content"]}]
                j = await self._post("https://api.anthropic.com/v1/messages", hdr, body)
            blocks = j.get("content", [])
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            urls = [r.get("url") for b in blocks if b.get("type") == "web_search_tool_result"
                    and isinstance(b.get("content"), list) for r in b["content"] if r.get("url")]
            urls += [c.get("url") for b in blocks if b.get("type") == "text" for c in (b.get("citations") or [])
                     if c.get("url")]
            return text, {"stop": j.get("stop_reason"), "usage": j.get("usage"), "model_version": j.get("model"),
                          "grounding_urls": list(dict.fromkeys(urls))}
        if p == "gemini":
            contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                        for m in messages]
            gen = {"maxOutputTokens": max(self.max_tokens, 8192)}  # thinking tokens count against this
            if self.temperature is not None:
                gen["temperature"] = self.temperature
            body = {"contents": contents, "generationConfig": gen}
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            if self.search:
                body["tools"] = [{"google_search": {}}]
            body.update(self.extra)
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            j = await self._post(url, {"x-goog-api-key": self.key}, body)
            cands = j.get("candidates") or [{}]
            parts = (cands[0].get("content") or {}).get("parts", [])
            text = "".join(pt.get("text", "") for pt in parts if not pt.get("thought"))
            gm = cands[0].get("groundingMetadata") or {}
            gurls = [c.get("web", {}).get("uri") for c in gm.get("groundingChunks", []) if c.get("web")]
            return text, {"stop": cands[0].get("finishReason"), "usage": j.get("usageMetadata"),
                          "model_version": j.get("modelVersion"), "grounding_urls": [u for u in gurls if u],
                          "grounding_titles": [c.get("web", {}).get("title") for c in gm.get("groundingChunks", [])]}
        raise Fatal(p)


async def list_models(provider):
    """Model ids the key can see (used by pilot.py to resolve 'auto')."""
    async with httpx.AsyncClient(timeout=30) as h:
        if provider == "gemini":
            r = await h.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                            headers={"x-goog-api-key": _key("GEMINI_API_KEY")})
            r.raise_for_status()
            return [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                    if "generateContent" in m.get("supportedGenerationMethods", [])]
        base, kname = OPENAI_COMPAT[provider]
        r = await h.get(f"{base}/models", headers={"Authorization": f"Bearer {_key(kname)}"})
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]


def pick_gemini_flash(ids):
    """Newest stable 'gemini-X-flash' (not lite/preview/exp/tts/image); falls back to any flash."""
    def ver(i):
        m = re.match(r"gemini-(\d+(?:\.\d+)?)-flash$", i)
        return float(m.group(1)) if m else None
    stable = sorted((v, i) for i in ids if (v := ver(i)) is not None)
    if stable:
        return stable[-1][1]
    flash = [i for i in ids if "flash" in i and not any(x in i for x in ("lite", "tts", "image", "audio", "live"))]
    return sorted(flash)[-1] if flash else None


# ---------------------------------------------------------------- mock assistant
def mock_conflict(model, q):
    """Mock RAG answer: picks one search result's price, weighted toward the official page."""
    blocks = re.split(r"\n\n(?=\[\d+\] )", q.split("Question:")[0])
    opts = []
    for b in blocks:
        question = q.split("Question:")[-1].lower()
        lines = re.findall(r"([^;.\n]*?)\$(\d+\.\d{2}) per (month|year)", b)
        hit = [x for x in lines if x[0].strip(" :").lower() and x[0].strip(" :").lower() in question]
        m = (hit or lines or [None])[0]
        if not m:
            continue
        official = "Plans and pricing" in b or "plans and pricing" in b
        w = (2.0 + (1.0 if "Official site" in b else 0) + (0.5 if "Updated" in b else 0)) if official else (1.0 + (0.0 if "Posted" in b else 0.4))
        opts.append((w, m[1], m[2], b[:3]))
    if not opts:
        return "I couldn't find a price in these results."
    h = int(hashlib.sha256((model + q).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF * sum(o[0] for o in opts)
    for w, price, per, ref in opts:
        h -= w
        if h <= 0:
            break
    return f"It costs ${price} per {per} in the US {ref}."


def mock_reply(model, messages, system=None):
    """Deterministic fake assistant that quotes a mix of current, fossil, conflated and made-up prices,
    so every scoring branch is exercised offline. '+search'/'grounded' mocks are more often current."""
    import prices as PR
    q = messages[-1]["content"]
    if q.startswith("Search results:"):
        return mock_conflict(model, q)
    try:
        tables = PR.load_tables()
    except Exception:
        tables = {}
    if not tables:
        tables = PR.load_tables(ROOT / "tests" / "fixtures" / "prices")
    h = int(hashlib.sha256((model + q).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    grounded = "search" in model or "grounded" in model
    # which product / plan is asked about?
    best = None
    for t in tables.values():
        for n in [t["product"], *t.get("aliases", [])]:
            if n.lower() in q.lower() and (best is None or len(n) > best[1]):
                best = (t, len(n))
    if best is None:  # recommendation question: pick a random product of the matching kind
        t = sorted(tables.values(), key=lambda t: t["slug"])[int(h * 997) % len(tables)]
    else:
        t = best[0]
    plans = t["current"]["plans"]
    want = "year" if ("per year" in q or "annual" in q) else "month"
    named = [p for p in sorted(plans, key=lambda p: -len(p["plan"])) if p["plan"].lower() in q.lower()]
    plan = next((p for p in named if p["period"] == want), named[0] if named else plans[0])
    hist = [x for x in t.get("history", []) if x["plan"] == plan["plan"] and x["period"] == plan["period"]]
    r = (h * 7) % 1
    p_cur = 0.75 if grounded else 0.4
    if r < p_cur or (not hist and r < p_cur + 0.3):
        price, src = plan["price_usd"], t["pricing_url"]
    elif r < p_cur + 0.3 and hist:
        price, src = hist[0]["price_usd"], (hist[0].get("wayback_urls") or [t["pricing_url"]])[0]
    elif r < p_cur + 0.45:
        other = [p for p in plans if p is not plan] or plans
        price, src = other[0]["price_usd"], t["pricing_url"]
    else:
        price, src = round(plan["price_usd"] + 1.5, 2), t["pricing_url"].rstrip("/") + "/old-deals"
    per = plan["period"]
    return (f"**{t['product']}** {plan['plan']} costs ${price:.2f} per {per} in the US (prices can change, "
            f"so double-check before you buy).\n\nSource: {src}")
