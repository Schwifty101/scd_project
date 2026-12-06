from src import core


def ingest(client, cards, **kw):
    r = client.post("/ingest", json={"cards": cards}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def test_health_ready(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/ready").status_code == 200


def test_ingest_idempotent_and_chunks(client, cards):
    assert ingest(client, cards)["added"] == len(cards)
    again = ingest(client, cards)
    assert again["added"] == 0 and again["dropped_dupes"] == len(cards)
    s = client.get("/stats").json()
    assert s["cards"] == len(cards) and s["chunks"] >= len(cards)
    assert set(s["by_source"]) >= {"hackernews", "github", "reddit"}
    assert s["freshness_days"] is not None and s["coverage_by_niche"]["meetings"] == 3
    assert max(len(t) for t in core.chunk_text("word " * 200)) <= 300


def test_dedupe_by_normalised_url_and_hash(client, cards):
    a = cards[0]
    ingest(client, [a])
    same_url = {**a, "id": "other1", "url": a["url"].replace("https://", "http://www.") + "/?utm_source=x", "name": "Zzz"}
    same_text = {**a, "id": "other2", "url": "https://elsewhere.example/post"}
    r = ingest(client, [same_url, same_text])
    assert r == {**r, "added": 0, "dropped_dupes": 2}
    with core.db.connect() as c:
        assert c.execute("SELECT count(*) AS n FROM kb_card_sources").fetchone()["n"] == 3
        assert c.execute("SELECT added,dropped FROM kb_ingestion_runs ORDER BY ts DESC LIMIT 1").fetchone() == {"added": 0, "dropped": 2}


def test_search_basic_and_evidence(client, cards):
    ingest(client, cards)
    r = client.post("/search", json={"query": "kubernetes cost right-sizing pod requests", "k": 5}).json()
    top = r["items"][0]
    assert top["card_id"] == "fx051" and top["evidence_id"].startswith("fx051#c")
    assert top["quote"] and top["url"] and top["source"] and top["published_at"]
    assert r["n_sources"] == len({i["card_id"] for i in r["items"]})
    assert r["n_platforms"] == len({i["source"] for i in r["items"]})


def test_exact_product_name_boost(client, cards):
    ingest(client, cards)
    r = client.post("/search", json={"query": "is StreakLoop any good", "k": 3}).json()
    assert r["items"][0]["card_id"] == "fx012"


def test_filters(client, cards):
    ingest(client, cards)
    q = {"query": "track tool app", "k": 20}
    assert {i["source"] for i in client.post("/search", json={**q, "source": ["github"]}).json()["items"]} == {"github"}
    assert {i["kind"] for i in client.post("/search", json={**q, "kind": "complaint"}).json()["items"]} == {"complaint"}
    items = client.post("/search", json={**q, "date_from": "2026-01-01", "date_to": "2026-02-28"}).json()["items"]
    assert items and all("2026-01-01" <= i["published_at"][:10] <= "2026-02-28" for i in items)
    items = client.post("/search", json={**q, "niche": "pets"}).json()["items"]
    assert items and {i["card_id"] for i in items} <= {"fx006", "fx007", "fx008"}


def test_cache_key_uses_index_version(client, cards, monkeypatch):
    ingest(client, cards[:30])
    calls = []
    real = core.search
    monkeypatch.setattr(core, "search", lambda req: calls.append(1) or real(req))
    body = {"query": "password vault", "k": 3}
    a = client.post("/search", json=body).json()
    b = client.post("/search", json=body).json()
    assert a == b and len(calls) == 1          # second served from cache
    ingest(client, cards[30:])                   # card count changes -> new key
    client.post("/search", json=body)
    assert len(calls) == 2


def test_cards_get_and_export(client, cards):
    ingest(client, cards)
    assert client.get("/cards/fx000").json()["name"] == "MeetScribe"
    assert client.get("/cards/nope").status_code == 404
    p1 = client.get("/cards/export", params={"offset": 0, "limit": 40}).json()
    p2 = client.get("/cards/export", params={"offset": 40, "limit": 40}).json()
    assert len(p1) == 40 and len(p1) + len(p2) == len(cards)
    assert p1[0]["id"] == "fx000" and p2[0]["id"] == "fx040"


def test_niches_replace(client):
    n = {"id": "n1", "name": "Meetings", "size": 3, "trend_slope": 0.2, "label": "rising", "top_terms": ["meeting"],
         "monthly": [{"month": "2026-01", "launches": 1, "mentions": 3}], "gaps": [{"gap": "x", "niche": "n1", "evidence_ids": ["a#c0"]}]}
    assert client.post("/niches/replace", json={"niches": [n]}).json() == {"replaced": 1}
    client.post("/niches/replace", json={"niches": [{**n, "id": "n2"}]})
    got = client.get("/niches").json()
    assert [x["id"] for x in got] == ["n2"] and got[0]["monthly"][0]["mentions"] == 3
