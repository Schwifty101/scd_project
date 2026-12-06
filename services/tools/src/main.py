from idea_common.svc import repo_root
import os
from pathlib import Path

import yaml
from idea_common.svc import make_app

from .core import FetchRequest, FetchResponse, Tools

app = make_app("tools")
_cfg_path = os.getenv("SOURCES_CONFIG") or str(repo_root(__file__) / "config" / "sources.yaml")
tools = Tools(yaml.safe_load(open(_cfg_path)))  # tests replace main.tools


@app.post("/fetch", response_model=FetchResponse)
async def fetch(req: FetchRequest):
    return await tools.fetch(req)


@app.get("/stats")
def stats():
    return tools.get_stats()


# --- /llm: the only place a hosted-model call leaves the cluster (agents hold no key, have no egress) ---
import threading  # noqa: E402

from fastapi import HTTPException  # noqa: E402
from idea_common import llm  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

_llm_stats = {"calls": 0, "errors": 0, "tokens_in": 0, "tokens_out": 0}
_llm_lock = threading.Lock()


class LlmRequest(BaseModel):
    system: str = Field(max_length=60_000)
    user: str = Field(max_length=120_000)
    max_tokens: int = Field(default=800, ge=1, le=4000)
    agent: str = ""


@app.post("/llm")
def llm_proxy(req: LlmRequest):
    be = llm.real_backend()
    if be == "stub":  # no key here: tell the caller to use its own deterministic stub
        return {"backend": "stub"}
    try:
        text, tin, tout, model = llm.upstream(be, req.system, req.user, req.max_tokens, req.agent)
    except Exception as e:  # noqa: BLE001
        with _llm_lock:
            _llm_stats["errors"] += 1
        print(f"llm upstream failed agent={req.agent!r} chars={len(req.system) + len(req.user)}: {str(e)[:300]}", flush=True)
        raise HTTPException(502, f"llm upstream failed: {str(e)[:200]}")
    with _llm_lock:
        _llm_stats["calls"] += 1
        _llm_stats["tokens_in"] += tin
        _llm_stats["tokens_out"] += tout
    return {"backend": be, "text": text, "tokens_in": tin, "tokens_out": tout, "model": model}


@app.get("/llm/stats")
def llm_stats():
    return _llm_stats
