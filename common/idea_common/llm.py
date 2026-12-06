"""Hosted-LLM client used by agents. One function: complete(). Stub backend keeps tests/offline runs free.

Env: LLM_BACKEND=groq|anthropic|stub. If unset: groq when GROQ_API_KEY set, else anthropic when ANTHROPIC_API_KEY set,
else stub. LLM_MODEL overrides the per-backend default model.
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
DEFAULT_MODEL = {"anthropic": "claude-haiku-5-5", "groq": "openai/gpt-oss-20b", "stub": "stub"}


def price() -> dict:
    """$/token for the active backend (callers estimating spend without an API usage report)."""
    return PRICES.get(backend(), PRICES["anthropic"])


def backend() -> str:
    b = os.getenv("LLM_BACKEND", "")
    if b:
        return b
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return "anthropic" if os.getenv("ANTHROPIC_API_KEY") else "stub"


def groq_models() -> list[str]:
    """Models to spread agents over: each Groq model has its own TPM bucket. LLM_MODEL pins one for everything."""
    m = os.getenv("LLM_MODEL")
    return [m] if m else [x.strip() for x in os.getenv("GROQ_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b").split(",")]


def model_name(agent: str = "") -> str:
    if backend() == "groq":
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
        r.raise_for_status()
        j = r.json()
        return j["choices"][0]["message"]["content"], j["usage"]["prompt_tokens"], j["usage"]["completion_tokens"], model
    raise RuntimeError("groq rate limited")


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
    if be == "stub":
        out = stub if isinstance(stub, str) else json.dumps(stub if stub is not None else {"note": "stub"})
        tin, tout = len(system + user) // 4, len(out) // 4
    elif be == "groq":
        try:
            out, tin, tout, used = _groq(system, user, max_tokens, agent)
        except Exception as e:  # noqa: BLE001
            err = str(e)
            out = ""
    else:
        try:
            r = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                json={"model": model_name(), "max_tokens": max_tokens, "system": system,
                      "messages": [{"role": "user", "content": user}]},
                timeout=60,
            )
            r.raise_for_status()
            j = r.json()
            out = j["content"][0]["text"]
            tin, tout = j["usage"]["input_tokens"], j["usage"]["output_tokens"]
        except Exception as e:  # noqa: BLE001
            err = str(e)
            out = ""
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
