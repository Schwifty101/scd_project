from fastapi import APIRouter

from ..schemas import InternalResult
from ..services import results

router = APIRouter()


# ponytail: no auth; reachable only inside the cluster (NetworkPolicy). Add a shared-secret header if exposed.
@router.post("/internal/results")
def internal_results(b: InternalResult):
    results.persist(b.run_id, b.idea_id, b.version, b.type, b.result)
    return {"ok": True}
