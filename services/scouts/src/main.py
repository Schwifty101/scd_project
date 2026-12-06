from idea_common.svc import make_app
from pydantic import BaseModel

from .scout import scout

app = make_app("scouts")


class ScoutRequest(BaseModel):
    source: str
    query: str = ""
    limit: int = 50
    run_id: str = ""
    params: dict = {}


@app.post("/scout")
def scout_ep(req: ScoutRequest):
    return scout(req.source, req.query, req.limit, req.run_id, req.params)
