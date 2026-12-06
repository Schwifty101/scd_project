import importlib.util
import pathlib

import pytest

from src.anchors import anchor_score

P = pathlib.Path(__file__).resolve().parents[2] / "scorer/src/heuristic.py"
FEATS = [dict(complaint_count=c, n_platforms=p, n_sources=9, trend_growth=t, competitor_count=c, effort_hours=h, available_hours=120,
              skill_match=0.6, n_risk_flags=r, high_severity_flags=0, feature_overlap_pct=o, n_unique_features=2,
              gap_evidence_count=2, n_new_skills=1, interest_match=0.4)
         for c in (0, 2, 7, 12, 25) for p in (1, 3) for t in (0, 0.6) for h in (30, 200) for r in (0, 2) for o in (10, 60, 95)]


@pytest.mark.skipif(not P.exists(), reason="scorer not present")
def test_copies_agree():
    spec = importlib.util.spec_from_file_location("h", P)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    for dim in ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"):
        assert all(anchor_score(dim, f) == m.anchor_score(dim, f) for f in FEATS)
