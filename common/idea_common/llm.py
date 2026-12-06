"""Hosted-LLM client used by agents. One function: complete(). Stub backend keeps tests/offline runs free.

Env: LLM_BACKEND=anthropic|stub (default stub unless ANTHROPIC_API_KEY set), ANTHROPIC_API_KEY, LLM_MODEL.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time

import httpx

from .trace import emit

PRICE = {"in": 1e-6, "out": 5e-6}  # rough $/token for budget accounting (haiku-class); ponytail: flat price table


def backend() -> str:
    b = os.getenv("LLM_BACKEND", "")
    if b:
        return b
    return "anthropic" if os.getenv("ANTHROPIC_API_KEY") else "stub"


def model_name() -> str:
    return os.getenv("LLM_MODEL", "claude-haiku-5-5")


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
    if backend() == "stub":
        out = stub if isinstance(stub, str) else json.dumps(stub if stub is not None else {"note": "stub"})
        tin, tout = len(system + user) // 4, len(out) // 4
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
    cost = tin * PRICE["in"] + tout * PRICE["out"]
    if run_id:
        emit(run_id=run_id, agent=agent, kind="llm_call", input=user[:300], output=out[:300], tokens_in=tin,
             tokens_out=tout, cost_usd=cost, latency_ms=int((time.time() - t0) * 1000), model=model_name(), error=err)
    if err:
        raise RuntimeError(err)
    return out


def stable_hash(s: str) -> int:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16)
