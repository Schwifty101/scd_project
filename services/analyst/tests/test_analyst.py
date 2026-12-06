import json
import pathlib

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from src import analysis
from src.main import app

FIX = pathlib.Path(__file__).resolve().parents[3] / "eval" / "retrieval" / "fixtures" / "cards.jsonl"
CARDS = [json.loads(l) for l in FIX.read_text().splitlines()]
KB = "http://kb:8000"


@pytest.fixture()
def kb(monkeypatch):
    """Mocked KB: serves paged /cards/export, records /niches/replace, serves it back on /niches."""
    monkeypatch.setenv("KB_URL", KB)
    store = {"niches": [], "pages": []}
    with respx.mock(assert_all_called=False) as m:
        def export(req):
            off, lim = int(req.url.params["offset"]), int(req.url.params["limit"])
            store["pages"].append(off)
            return httpx.Response(200, json=CARDS[off:off + lim])
        m.get(f"{KB}/cards/export").mock(side_effect=export)
        m.post(f"{KB}/niches/replace").mock(side_effect=lambda r: store.update(niches=json.loads(r.content)["niches"]) or httpx.Response(200, json={"replaced": 1}))
        m.get(f"{KB}/niches").mock(side_effect=lambda r: httpx.Response(200, json=store["niches"]))
        yield store


def test_analyze_end_to_end(kb, monkeypatch):
    monkeypatch.setattr("src.main.PAGE", 25)  # force paging
    r = TestClient(app).post("/analyze")
    assert r.status_code == 200 and r.json()["cards"] == len(CARDS)
    assert kb["pages"] == [0, 25, 50]
    ns = kb["niches"]
    assert 12 <= len(ns) <= 20 and sum(n["size"] for n in ns) == len(CARDS)
    for n in ns:
        assert n["label"] in ("rising", "flat", "saturated") and n["top_terms"] and n["name"]
        assert sum(m["mentions"] for m in n["monthly"]) == n["size"]
        assert sum(m["launches"] for m in n["monthly"]) <= n["size"]


def test_deterministic():
    assert analysis.analyze(CARDS) == analysis.analyze(CARDS)


def test_names_and_terms_reflect_content():
    ns = analysis.analyze(CARDS)
    rental = [n for n in ns if "landlords" in n["top_terms"]]
    assert rental, [n["name"] for n in ns]


def test_monthly_series():
    cs = [{"id": "a", "name": "A", "kind": "product", "published_at": "2025-11-03T00:00:00Z"},
          {"id": "b", "name": "B", "kind": "complaint", "published_at": "2026-01-20T00:00:00Z"}]
    assert analysis.monthly(cs, "2025-11", "2026-01") == [
        {"month": "2025-11", "launches": 1, "mentions": 1}, {"month": "2025-12", "launches": 0, "mentions": 0},
        {"month": "2026-01", "launches": 0, "mentions": 1}]


def test_slope_and_label_rules():
    series = lambda ys: [{"month": f"m{i}", "launches": 0, "mentions": y} for i, y in enumerate(ys)]
    up, down, flat = (analysis.trend_slope(series(s)) for s in ([1, 2, 3, 4, 5, 6], [6, 5, 4, 3, 2, 1], [3] * 6))
    assert up > analysis.FLAT_SLOPE and down < 0 and flat == 0
    assert analysis.label(up, 3) == "rising" and analysis.label(up, 40) == "rising"
    assert analysis.label(flat, 40) == "saturated" and analysis.label(down, 40) == "saturated"
    assert analysis.label(flat, 3) == "flat"


def test_gaps_only_for_complaints_without_product(kb):
    orphan = {"id": "orph", "name": "nobody builds telepathic umbrellas", "summary": "complaint about quantum umbrella lag",
              "text": "quantum umbrella latency problem unsolved everywhere", "source": "reddit", "url": "https://x.example/o",
              "kind": "complaint", "published_at": "2026-02-01T00:00:00Z", "niche_tags": ["weather"]}
    cards = CARDS + [orphan]
    ns = analysis.analyze(cards)
    gaps = [g for n in ns for g in n["gaps"]]
    assert {"gap": orphan["name"], "niche": next(n["name"] for n in ns if any(g["evidence_ids"] == ["orph#c0"] for g in n["gaps"])),
            "evidence_ids": ["orph#c0"]} in gaps
    assert all(g["evidence_ids"][0].endswith("#c0") for g in gaps)
    comp = {c["id"] for c in cards if c["kind"] == "complaint"}
    assert all(g["evidence_ids"][0].split("#")[0] in comp for g in gaps)


def test_get_niches_and_gaps_via_kb(kb):
    cl = TestClient(app)
    cl.post("/analyze")
    assert cl.get("/niches").json() == kb["niches"]
    some = next(n for n in kb["niches"] if n["gaps"]) if any(n["gaps"] for n in kb["niches"]) else None
    if some:
        got = cl.get("/gaps", params={"niche": some["id"]}).json()
        assert got == some["gaps"]
    assert len(cl.get("/gaps").json()) == sum(len(n["gaps"]) for n in kb["niches"])


def test_kb_down_is_502(monkeypatch):
    monkeypatch.setenv("KB_URL", KB)
    with respx.mock() as m:
        m.get(f"{KB}/cards/export").mock(side_effect=httpx.ConnectError("x"))
        assert TestClient(app).post("/analyze").status_code == 502
