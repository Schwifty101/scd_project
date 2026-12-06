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
