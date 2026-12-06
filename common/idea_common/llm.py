"""Hosted-LLM client used by agents. One function: complete(). Stub backend keeps tests/offline runs free.

LLM_BACKEND: groq | anthropic | stub | proxy.
  - unset: groq if GROQ_API_KEY, else anthropic if ANTHROPIC_API_KEY, else stub.
  - proxy (k8s): agents hold no API key and have no internet; they POST TOOLS_URL/llm and the tool layer (M5, the only
    pod with egress) makes the upstream call. If the tool layer has no key it answers {"backend": "stub"} and the
    caller falls back to its own deterministic `stub`.
LLM_MODEL pins one model for everything; GROQ_MODELS (comma list) are spread per agent (each Groq model has its own
tokens-per-minute AND tokens-per-day bucket: free tier = 8k TPM, 200k TPD each).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

import httpx

from .trace import emit

# rough $/token for budget accounting; ponytail: flat price table per backend, update if models change
PRICES = {"anthropic": {"in": 1e-6, "out": 5e-6}, "groq": {"in": 7.5e-8, "out": 3e-7}, "stub": {"in": 0, "out": 0}}
PRICES["proxy"] = PRICES["groq"]
DEFAULT_MODEL = {"anthropic": "claude-haiku-5-5", "stub": "stub", "proxy": "proxy"}


def real_backend() -> str:
    """The backend that actually talks upstream (what the tool layer runs). Ignores LLM_BACKEND=proxy."""
    b = os.getenv("LLM_UPSTREAM") or os.getenv("LLM_BACKEND", "")
    if b in ("groq", "anthropic", "stub"):
        return b
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return "anthropic" if os.getenv("ANTHROPIC_API_KEY") else "stub"


def backend() -> str:
    b = os.getenv("LLM_BACKEND", "")
    return b if b else real_backend()


def price() -> dict:
    """$/token for the active backend (callers estimating spend without an API usage report)."""
    return PRICES.get(backend(), PRICES["anthropic"])


def groq_models() -> list[str]:
    m = os.getenv("LLM_MODEL")
    return [m] if m else [x.strip() for x in os.getenv("GROQ_MODELS", "openai/gpt-oss-20b,qwen/qwen3.8-27b,openai/gpt-oss-120b").split(",")]


def model_name(agent: str = "") -> str:
    if backend() == "groq" or (backend() == "proxy" and real_backend() == "groq"):
        ms = groq_models()
        return ms[stable_hash(agent) % len(ms)] if agent else ms[0]
    return os.getenv("LLM_MODEL") or DEFAULT_MODEL.get(backend(), "stub")


def _groq(system: str, user: str, max_tokens: int, agent: str = "") -> tuple[str, int, int, str]:
    """OpenAI-compatible chat call. Agent-affine model; on 429 (free-tier TPM cap) try the next model first, sleep only
    after every model has been tried (honouring retry-after)."""
    ms = groq_models()
    base = stable_hash(agent) % len(ms) if agent else 0
    hdr = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    for attempt in range(len(ms) * 3):
        model = ms[(base + attempt) % len(ms)]
        body = {"model": model, "max_tokens": max_tokens, "temperature": 0,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"  # reasoning models otherwise burn max_tokens on thinking
            body["max_tokens"] = max_tokens + 512
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers=hdr, json=body, timeout=60)
        if r.status_code == 429 and attempt < len(ms) * 3 - 1:
            if (attempt + 1) % len(ms) == 0:
                time.sleep(min(float(r.headers.get("retry-after", 2 ** (attempt // len(ms) + 1))), 15))
            continue
        if r.status_code >= 400:  # keep Groq's own message (e.g. 413 request too large), it is the actionable part
            raise RuntimeError(f"groq {r.status_code} ({model}): {r.text[:240]}")
        j = r.json()
        return j["choices"][0]["message"]["content"], j["usage"]["prompt_tokens"], j["usage"]["completion_tokens"], model
    raise RuntimeError("groq rate limited")


def _anthropic(system: str, user: str, max_tokens: int) -> tuple[str, int, int, str]:
    model = os.getenv("LLM_MODEL") or DEFAULT_MODEL["anthropic"]
    r = httpx.post("https://api.anthropic.com/v1/messages",
                   headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                   json={"model": model, "max_tokens": max_tokens, "system": system,
                         "messages": [{"role": "user", "content": user}]}, timeout=60)
    r.raise_for_status()
    j = r.json()
    return j["content"][0]["text"], j["usage"]["input_tokens"], j["usage"]["output_tokens"], model


def upstream(be: str, system: str, user: str, max_tokens: int, agent: str = "") -> tuple[str, int, int, str]:
    """Direct upstream call. Used by complete() outside k8s and by the tool layer's /llm endpoint."""
    return _groq(system, user, max_tokens, agent) if be == "groq" else _anthropic(system, user, max_tokens)


def _proxy(system: str, user: str, max_tokens: int, agent: str) -> tuple[str | None, int, int, str]:
    """Ask the tool layer. Returns text None when the tool layer itself has no backend (caller uses its stub)."""
    base = os.getenv("TOOLS_URL", "http://tools:8000").rstrip("/")
    r = httpx.post(f"{base}/llm", json={"system": system, "user": user, "max_tokens": max_tokens, "agent": agent},
                   timeout=300)
    r.raise_for_status()
    j = r.json()
    if j.get("backend") == "stub":
        return None, 0, 0, "stub"
    return j["text"], j["tokens_in"], j["tokens_out"], j["model"]


def extract_json(text: str):
    """Pull first JSON object/array out of model text; raises ValueError if none."""
    m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if not m:
        raise ValueError("no json in model output")
    return json.loads(m.group(1))


def complete(system: str, user: str, *, run_id: str = "", agent: str = "llm", max_tokens: int = 800,
             stub: object = None) -> str:
    """Return model text. `stub` = deterministic fallback text/obj used when backend=stub (obj is json-dumped)."""
    t0 = time.time()
    err = None
    tin = tout = 0
    be = backend()
    used = model_name(agent)
    out: str | None = ""
    try:
        if be == "proxy":
            out, tin, tout, used = _proxy(system, user, max_tokens, agent)
            if out is None:
                be, out = "stub", ""
        elif be != "stub":
            out, tin, tout, used = upstream(be, system, user, max_tokens, agent)
    except Exception as e:  # noqa: BLE001
        err, out = str(e), ""
    if be == "stub" and not err:
        out = stub if isinstance(stub, str) else json.dumps(stub if stub is not None else {"note": "stub"})
        tin, tout = len(system + user) // 4, len(out) // 4
    pr = PRICES.get(be, PRICES["anthropic"])
    cost = tin * pr["in"] + tout * pr["out"]
    if run_id:
        emit(run_id=run_id, agent=agent, kind="llm_call", input=user[:300], output=out[:300], tokens_in=tin,
             tokens_out=tout, cost_usd=cost, latency_ms=int((time.time() - t0) * 1000), model=used, error=err)
    if err:
        raise RuntimeError(err)
    return out


def stable_hash(s: str) -> int:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16)
