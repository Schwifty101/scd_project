import httpx
import respx

from src import cli
from src.main import app
from src.mapping import card_id, to_card
from fastapi.testclient import TestClient

TOOLS, KB = "http://tools:8000", "http://kb:8000"
HN_ITEMS = [
    {"title": "Ask HN: Is there a tool for tax filing?", "text": "", "url": "https://news.ycombinator.com/item?id=1", "published_at": "2025-03-01T10:00:00Z", "meta": {"type": "story"}},
    {"title": "Show HN: PayDog", "text": "payments api", "url": "https://paydog.io/?utm_source=x", "published_at": "2025-04-01T10:00:00Z", "meta": {}},
    {"title": "Some story", "text": "I wish there was a better CLI for docker", "url": "https://news.ycombinator.com/item?id=3", "published_at": "2025-05-01T00:00:00Z", "meta": {"type": "comment"}},
]


def test_mapping():
    a, b, c = (to_card("hn", i) for i in HN_ITEMS)
    assert a.kind == "complaint" and b.kind == "product" and c.kind == "complaint"
    assert a.source == "hackernews" and a.published_at == "2025-03-01" and a.id.startswith("card_") and len(a.id) == 15
    assert "fintech" in a.niche_tags and "devtools" in c.niche_tags
    assert card_id("https://www.paydog.io/") == card_id("http://paydog.io?utm_source=z")
    assert to_card("hn", {"title": "x", "url": ""}) is None


@respx.mock
def test_scout_endpoint_ingests():
    respx.post(f"{TOOLS}/fetch").respond(json={"ok": True, "items": HN_ITEMS})
    ing = respx.post(f"{KB}/ingest").respond(json={"added": 3, "dropped_dupes": 0})
    r = TestClient(app).post("/scout", json={"source": "hn", "query": "q", "limit": 10}).json()
    assert (r["fetched"], r["cards"], r["added"], r["error"]) == (3, 3, 3, None)
    assert len(ing.calls.last.request.content) > 10


@respx.mock
def test_empty_source():
    respx.post(f"{TOOLS}/fetch").respond(json={"ok": True, "items": []})
    kb = respx.post(f"{KB}/ingest").respond(json={"added": 0})
    r = TestClient(app).post("/scout", json={"source": "yc"}).json()
    assert r["fetched"] == 0 and r["added"] == 0 and r["error"] is None and not kb.called


@respx.mock
def test_tools_failure_recorded_not_raised():
    respx.post(f"{TOOLS}/fetch").respond(json={"ok": False, "blocked_reason": "no credentials", "items": []})
    r = TestClient(app).post("/scout", json={"source": "reddit"}).json()
    assert r["error"] == "no credentials" and r["added"] == 0


@respx.mock
def test_cli_partial_failure_exit_0(capsys):
    respx.post(f"{TOOLS}/fetch").mock(side_effect=[httpx.ConnectError("down"), httpx.Response(200, json={"ok": True, "items": HN_ITEMS})])
    respx.post(f"{KB}/ingest").respond(json={"added": 3})
    assert cli.main(["--source", "github,yc", "--query", "x"]) == 0
    out = capsys.readouterr().out
    assert "ConnectError" in out and '"added": 3' in out


@respx.mock
def test_cli_all_fail_exit_1():
    respx.post(f"{TOOLS}/fetch").mock(side_effect=httpx.ConnectError("down"))
    assert cli.main(["--source", "yc", "--query", ""]) == 1
