import json

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from idea_common import llm

from src import pipeline
from src.main import app

cl = TestClient(app)
GAPS = [
    {"gap": "freelancers cannot automate late invoice reminders", "niche": "invoicing", "evidence_ids": ["c1#c0", "c2#c0"]},
    {"gap": "no offline mode for field inspection checklists", "niche": "invoicing", "evidence_ids": ["c3#c0"]},
    {"gap": "podcast editors lack chapter marker export", "niche": "invoicing", "evidence_ids": ["c4#c0"]},
]
PROFILE = {"hours_per_week": 10, "weeks_available": 12, "team_size": 1, "interests": ["invoicing"]}


class World:
    """Mocked analyst/kb/critic. `product_quote(query)` decides what the product search returns."""
    def __init__(self, m):
        self.product_quote = lambda q: "Gardening app for tomatoes and watering schedules"
        self.supported = True
        self.gaps = GAPS
        m.get("http://analyst:8000/gaps").mock(side_effect=lambda r: httpx.Response(200, json=self.gaps))
        m.get("http://kb:8000/niches").mock(return_value=httpx.Response(200, json=[
            {"name": "invoicing", "label": "rising", "top_terms": ["invoicing"]},
            {"name": "crm", "label": "saturated", "top_terms": ["crm"]}]))
        m.post("http://kb:8000/search").mock(side_effect=self.search)
        m.post("http://critic:8000/check").mock(side_effect=self.check)
        self.checks = 0

    def search(self, req):
        b = json.loads(req.content)
        if b.get("kind") == "complaint":
            items = [{"evidence_id": "cm1#c0", "card_id": "cm1", "quote": "I hate missing invoice reminders.",
                      "source": "reddit", "url": "u", "kind": "complaint"}]
        else:
            items = [{"evidence_id": "p1#c0", "card_id": "p1", "quote": self.product_quote(b["query"]),
                      "source": "ph", "url": "u", "kind": "product"}]
        return httpx.Response(200, json={"items": items})

    def check(self, req):
        n = len(json.loads(req.content)["claims"])
        self.checks += n
        return httpx.Response(200, json={"results": [{"claim": "", "supported": self.supported, "reason": ""}] * n})


@pytest.fixture
def w(monkeypatch):
    for k, v in {"LLM_BACKEND": "stub", "RETRY_SLEEP": "0", "MAX_ROUNDS": "3", "STRENGTH_THRESHOLD": "0.7"}.items():
        monkeypatch.setenv(k, v)
    with respx.mock(assert_all_called=False) as m:
        yield World(m)


def ideas(**kw):
    r = cl.post("/ideas", json={"run_id": "", "profile": PROFILE, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_idea_cites_real_gap_ids(w):
    out = ideas()
    real = {i for g in GAPS for i in g["evidence_ids"]}
    assert out["ideas"] and all(set(i["gap_evidence_ids"]) <= real and i["gap_evidence_ids"] for i in out["ideas"])
    assert out["ideas"][0]["missing_features"] and out["ideas"][0]["dropped"] is False


def test_fake_id_idea_rejected(w, monkeypatch):
    bad = {"title": "Fake", "pitch": "x", "niche": "n", "gap": "g", "gap_evidence_ids": ["zzz#c9"], "est_hours": 1}
    monkeypatch.setattr(pipeline, "ideator", lambda *a: [bad])
    out = ideas(rounds=1)
    assert out["ideas"] == [] and "no real gap evidence" in out["dropped"][0]["reason"]


def test_near_duplicate_rejected(w):
    w.product_quote = lambda q: q  # existing product is a copy of the idea
    out = ideas(rounds=1)
    assert out["ideas"] == [] and all("near-duplicate" in d["reason"] for d in out["dropped"])


def test_unsupported_objection_survives(w, monkeypatch):
    monkeypatch.setenv("STRENGTH_THRESHOLD", "0.1")
    w.product_quote = lambda q: " ".join(q.split()[:4])  # partial overlap -> skeptic objects
    w.supported = False
    out = ideas(rounds=1)
    assert w.checks > 0 and out["ideas"] and not out["dropped"]


def test_supported_strong_objection_dropped(w, monkeypatch):
    monkeypatch.setenv("STRENGTH_THRESHOLD", "0.1")
    w.product_quote = lambda q: " ".join(q.split()[:4])
    out = ideas(rounds=1)
    assert w.checks > 0
    d = out["dropped"][0]
    assert d["objection_evidence_ids"] == ["p1#c0"] and "Existing product" in d["reason"]


def test_round_cap(w, monkeypatch):
    monkeypatch.setenv("STRENGTH_THRESHOLD", "0.1")
    w.product_quote = lambda q: " ".join(q.split()[:4])
    assert cl.post("/ideas", json={"profile": PROFILE, "rounds": 9}).status_code == 422
    assert ideas(rounds=3)["rounds_used"] <= 3
    monkeypatch.setenv("MAX_ROUNDS", "1")
    assert ideas(rounds=3)["rounds_used"] == 1


def test_hours_budget(w, monkeypatch):
    seen = []
    real = llm.complete
    monkeypatch.setattr(pipeline.llm, "complete", lambda s, u, **k: (seen.append(u), real(s, u, **k))[1])
    tiny = ideas(profile={**PROFILE, "hours_per_week": 2, "weeks_available": 2})
    big = ideas()
    assert any('"hours_budget": 4' in u for u in seen)
    assert tiny["ideas"][0]["est_hours"] < big["ideas"][0]["est_hours"] <= 120
    assert "CLI" in tiny["ideas"][0]["scope"]


def test_stub_determinism(w):
    assert ideas() == ideas()


def test_upstream_down_clear_error(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "stub")
    monkeypatch.setenv("RETRY_SLEEP", "0")
    with respx.mock(assert_all_called=False) as m:
        m.get("http://kb:8000/niches").mock(side_effect=httpx.ConnectError("down"))
        r = cl.post("/ideas", json={"profile": PROFILE})
    assert r.status_code == 502 and "kb" in r.json()["detail"]


def test_skeptic_endpoint(w):
    r = cl.post("/skeptic", json={"idea": {"title": "Invoice reminders", "pitch": "automate invoice reminders"},
                                  "evidence": [{"evidence_id": "p1#c0", "card_id": "p1", "kind": "product",
                                                "quote": "automate invoice reminders for freelancers", "source": "ph", "url": "u"}]})
    o = r.json()["objections"]
    assert o and o[0]["evidence_ids"] == ["p1#c0"]


def test_free_text_niche_falls_back_to_gap_overlap(w):
    """Regression: niche="invoice reminders" matched no analyst cluster name -> zero ideas."""
    w.gaps = GAPS
    import respx as _r  # re-route /gaps: named lookup empty, unfiltered returns everything
    with _r.mock(assert_all_called=False) as m2:
        m2.get("http://analyst:8000/gaps").mock(side_effect=lambda r: httpx.Response(
            200, json=[] if r.url.params.get("niche") else GAPS))
        m2.post("http://kb:8000/search").mock(side_effect=w.search)
        m2.post("http://critic:8000/check").mock(side_effect=w.check)
        out = ideas(niche="late invoice reminders")
    assert out["ideas"] and "invoice" in out["ideas"][0]["gap"]
