"""Single source of truth for every JSON shape that crosses a service boundary (Guide s2)."""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

DIMENSIONS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
Dimension = Literal["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
Goal = Literal["startup", "portfolio", "course_project"]
VerdictLabel = Literal["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]


class Profile(BaseModel):
    user_id: str = ""
    skills: list[str] = []
    hours_per_week: float = 10
    weeks_available: float = 12
    team_size: int = 1
    compute: Literal["laptop", "free_gpu", "paid"] = "laptop"
    goal: Goal = "portfolio"
    interests: list[str] = []

    @property
    def total_hours(self) -> float:
        return self.hours_per_week * self.weeks_available * max(1, self.team_size)


class Card(BaseModel):  # idea card stored in M6
    id: str
    name: str
    summary: str = ""
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = []
    stage: str = "unknown"
    funding_usd: Optional[float] = None
    source: str  # platform: hackernews | github | reddit | producthunt | yc
    url: str
    published_at: Optional[str] = None
    fetched_at: Optional[str] = None
    text: str = ""
    kind: Literal["product", "complaint", "discussion"] = "product"  # competitor vs pain signal


class Evidence(BaseModel):
    evidence_id: str  # "<card_id>#c<n>"
    card_id: str
    quote: str
    source: str
    url: str
    retrieved_at: str = ""
    kind: str = "product"
    published_at: Optional[str] = None


class SearchRequest(BaseModel):
    query: str
    k: int = 8
    source: Optional[list[str]] = None
    niche: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    kind: Optional[str] = None


class SearchResponse(BaseModel):
    items: list[Evidence]
    n_sources: int = 0
    n_platforms: int = 0


class DimensionScore(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = []
    features: dict[str, Any] = {}
    reason: str = ""
    rubric_version: str = ""
    model: str = ""
    abstained: bool = False


class Gates(BaseModel):
    """Inputs the engine needs to evaluate hard gates. Produced by validators from evidence + features."""
    n_sources: int = 0
    n_platforms: int = 0
    effort_hours: float = 0          # estimated build effort
    risk_blocker: Optional[str] = None  # named legal/safety blocker, else None
    duplicate_product: Optional[str] = None  # named same-core-features product, else None


class VerdictRequest(BaseModel):
    idea_id: str = ""
    version: int = 1
    run_id: str = ""
    profile: Profile
    scores: list[DimensionScore]
    gates: Gates
    objections: list[dict] = []  # critic-accepted: {"dimension": ..., "claim": ...}
    config: Optional[dict] = None  # override; default comes from ConfigMap file


class Verdict(BaseModel):
    idea_id: str = ""
    version: int = 1
    run_id: str = ""
    verdict: VerdictLabel
    stability: Literal["STABLE", "BORDERLINE"] = "STABLE"
    score: float = 0
    confidence: float = 0
    gates: dict[str, str] = {}  # evidence/feasibility/risk/duplicate -> pass|fail
    gate_reasons: dict[str, str] = {}
    weights: dict[str, float] = {}
    thresholds: dict[str, float] = {}
    scores: list[DimensionScore] = []
    weakest_dimension: Optional[str] = None
    what_would_make_go: list[dict] = []
    sensitivity: dict[str, Any] = {}  # {"runs": n, "flipped": n, "flips": [..]}
    missing: list[str] = []  # for INSUFFICIENT_EVIDENCE: what was missing
    versions: dict[str, str] = {}


class ScoreRequest(BaseModel):  # M10 POST /score
    rubric: dict | str
    dimension: Dimension
    idea: str
    evidence: list[Evidence]
    features: dict[str, Any] = {}
    profile: Optional[Profile] = None


class CheckClaim(BaseModel):
    claim: str
    evidence_ids: list[str] = []


class CheckRequest(BaseModel):  # M12 POST /check
    claims: list[CheckClaim]


class TraceRecord(BaseModel):
    run_id: str
    step_id: int = 0
    parent_step: Optional[int] = None
    agent: str
    kind: Literal["tool_call", "llm_call", "decision"] = "decision"
    tool: Optional[str] = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: Optional[str] = None
    cache_hit: bool = False
    error: Optional[str] = None
    ts: str = ""


class RunRequest(BaseModel):  # gateway POST /validate, /discover
    idea: str = ""           # validate
    niche: str = ""          # discover wish
    profile: Optional[Profile] = None
    idea_id: Optional[str] = None
    budget_usd: Optional[float] = None
