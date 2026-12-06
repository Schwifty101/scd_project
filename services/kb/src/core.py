"""KB logic: ingest (chunk + dedupe), hybrid search, stats, niches. Plain functions over psycopg."""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit

from idea_common.embed import embed, tokens
from idea_common.schemas import Card, Evidence, SearchRequest, SearchResponse

from . import db

CHUNK = 300
POOL = 50      # candidates per retriever before fusion
RRF_K = 60
OVERLAP_W = 0.1
HEAD_W = 1.0   # extra credit for a query term found in the card's name/summary
W_VEC = 0.1     # hashing embeddings are lexical+noisy; measured: equal weight hurt recall (ADR 0001)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def vec(text: str) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in embed(text)) + "]"


# ---------- ingest ----------
def norm_url(u: str) -> str:
    p = urlsplit(u.strip())
    host = p.netloc.lower().removeprefix("www.")
    q = urlencode(sorted((k, v) for k, v in parse_qsl(p.query) if not k.startswith("utm_") and k != "ref"))
    return f"{host}{p.path.rstrip('/')}" + (f"?{q}" if q else "")


def content_hash(c: Card) -> str:
    s = re.sub(r"\W+", " ", f"{c.name} {c.summary} {c.text}".lower()).strip()
    return hashlib.sha1(s.encode()).hexdigest()


def chunk_text(text: str, size: int = CHUNK) -> list[str]:
    """Greedy word-boundary chunks of ~size chars."""
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > size:
            out.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        out.append(cur)
    return out


def ingest(cards: list[Card], source: str = "", run_id: str = "") -> dict:
    added = dropped = 0
    with db.connect() as c:
        for card in cards:
            nu, ch = norm_url(card.url), content_hash(card)
            row = c.execute(
                """INSERT INTO kb_cards (id,name,summary,problem,customer,niche_tags,stage,funding_usd,source,url,
                   norm_url,content_hash,published_at,fetched_at,text,kind)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT DO NOTHING RETURNING id""",
                (card.id, card.name, card.summary, card.problem, card.customer, card.niche_tags, card.stage,
                 card.funding_usd, card.source, card.url, nu, ch, card.published_at, card.fetched_at or now(),
                 card.text, card.kind)).fetchone()
            if row is None:  # dupe by id, url or content: remember the extra source/url on the survivor
                dropped += 1
                keep = c.execute("SELECT id FROM kb_cards WHERE id=%s OR norm_url=%s OR content_hash=%s LIMIT 1",
                                 (card.id, nu, ch)).fetchone()
                c.execute("INSERT INTO kb_card_sources VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                          (keep["id"], card.source, card.url))
                continue
            added += 1
            c.execute("INSERT INTO kb_card_sources VALUES (%s,%s,%s)", (card.id, card.source, card.url))
            body = " ".join(x for x in (card.name + ".", card.summary, card.problem, card.text) if x)
            for n, t in enumerate(chunk_text(body)):
                c.execute("INSERT INTO kb_chunks (chunk_id,card_id,text,embedding,date) VALUES (%s,%s,%s,%s::vector,%s)",
                          (f"{card.id}#c{n}", card.id, t, vec(t), card.published_at))
        rid = run_id or uuid.uuid4().hex[:12]
        c.execute("INSERT INTO kb_ingestion_runs (run_id,source,added,dropped) VALUES (%s,%s,%s,%s) "
                  "ON CONFLICT (run_id) DO UPDATE SET added=kb_ingestion_runs.added+%s, dropped=kb_ingestion_runs.dropped+%s",
                  (rid, source or (cards[0].source if cards else ""), added, dropped, added, dropped))
    return {"added": added, "dropped_dupes": dropped, "run_id": rid}


# ---------- search ----------
def _where(req: SearchRequest) -> tuple[str, list]:
    w, p = ["TRUE"], []
    if req.source:
        w.append("k.source = ANY(%s)"); p.append(req.source)
    if req.niche:
        w.append("%s = ANY(k.niche_tags)"); p.append(req.niche)
    if req.date_from:
        w.append("substr(k.published_at,1,10) >= %s"); p.append(req.date_from[:10])
    if req.date_to:
        w.append("substr(k.published_at,1,10) <= %s"); p.append(req.date_to[:10])
    if req.kind:
        w.append("k.kind = %s"); p.append(req.kind)
    return " AND ".join(w), p


_COLS = "ch.chunk_id, ch.card_id, ch.text, k.name, k.summary, k.source, k.url, k.kind, k.published_at, k.fetched_at"


def _keyword(c, req: SearchRequest, words: list[str]) -> list[dict]:
    """OR-match candidates, ranked by IDF-weighted term coverage (head = name+summary counts extra).
    ponytail: one extra seq-scan count per search for the IDFs; cache df if the KB grows past ~1e5 chunks."""
    if not words:
        return []
    n = c.execute("SELECT count(*) AS n FROM kb_chunks").fetchone()["n"]
    dfs = c.execute("SELECT " + ",".join(f"count(*) FILTER (WHERE tsv @@ to_tsquery('english', %s)) AS d{i}"
                                          for i in range(len(words))) + " FROM kb_chunks", words).fetchone()
    live = [(w, math.log(1 + (n - d + 0.5) / (d + 0.5))) for i, w in enumerate(words) if (d := dfs[f"d{i}"])]
    if not live:
        return []
    w, p = _where(req)
    score = " + ".join("%s * ((ch.tsv @@ to_tsquery('english', %s))::int + HEAD_W * "
                       "(to_tsvector('english', k.name || ' ' || k.summary) @@ to_tsquery('english', %s))::int)"
                       for _ in live).replace("HEAD_W", str(HEAD_W))
    sp = [x for t, idf in live for x in (idf, t, t)]
    return c.execute(
        f"""SELECT {_COLS}, ({score}) AS kscore FROM kb_chunks ch JOIN kb_cards k ON k.id=ch.card_id
            WHERE ch.tsv @@ to_tsquery('english', %s) AND {w}
            ORDER BY kscore DESC, ch.chunk_id LIMIT {POOL}""",
        sp + [" | ".join(t for t, _ in live)] + p).fetchall()


def _vector(c, req: SearchRequest) -> list[dict]:
    w, p = _where(req)
    return c.execute(
        f"""SELECT {_COLS} FROM kb_chunks ch JOIN kb_cards k ON k.id=ch.card_id WHERE {w}
            ORDER BY ch.embedding <=> %s::vector, ch.chunk_id LIMIT {POOL}""", p + [vec(req.query)]).fetchall()


def _age_days(date: str | None) -> float | None:
    try:
        d = datetime.fromisoformat((date or "").replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))).days
    except ValueError:
        return None


def rerank(req: SearchRequest, fused: list[tuple[dict, float]]) -> list[tuple[dict, float]]:
    """rrf (normalised to 0..1) + query-term overlap in name/summary + recency + exact product-name match."""
    q = set(tokens(req.query))
    top = max((s for _, s in fused), default=1.0) or 1.0
    out = []
    for r, s in fused:
        head = set(tokens(r["name"] + " " + r["summary"]))
        overlap = len(q & head) / len(q) if q else 0.0
        age = _age_days(r["published_at"])
        recency = 0.05 * max(0.0, 1 - age / 730) if age is not None else 0.0
        name = r["name"].lower()
        exact = 0.5 if len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", req.query.lower()) else 0.0
        out.append((r, s / top + OVERLAP_W * overlap + recency + exact))
    return sorted(out, key=lambda x: -x[1])


def ranked(req: SearchRequest, mode: str = "hybrid") -> list[tuple[dict, float]]:
    """mode: vector | keyword | hybrid (rrf + rerank). One best chunk per card."""
    words = [w for w in dict.fromkeys(re.findall(r"[a-z0-9]+", " ".join(tokens(req.query))))]
    with db.connect() as c:
        kw = _keyword(c, req, words) if mode in ("keyword", "hybrid") else []
        vc = _vector(c, req) if mode in ("vector", "hybrid") else []
    if mode == "keyword":
        res = [(r, 1.0 / (i + 1)) for i, r in enumerate(kw)]
    elif mode == "vector":
        res = [(r, 1.0 / (i + 1)) for i, r in enumerate(vc)]
    else:
        score: dict[str, float] = {}
        rows: dict[str, dict] = {}
        for lst, w8 in ((kw, 1.0), (vc, W_VEC)):
            for i, r in enumerate(lst):
                score[r["chunk_id"]] = score.get(r["chunk_id"], 0) + w8 / (RRF_K + i + 1)
                rows[r["chunk_id"]] = r
        res = rerank(req, sorted(((rows[k], s) for k, s in score.items()), key=lambda x: -x[1]))
    seen, out = set(), []
    for r, s in res:
        if r["card_id"] not in seen:
            seen.add(r["card_id"])
            out.append((r, s))
    return out[: req.k]


def search(req: SearchRequest) -> SearchResponse:
    items = [Evidence(evidence_id=r["chunk_id"], card_id=r["card_id"], quote=r["text"], source=r["source"],
                      url=r["url"], retrieved_at=r["fetched_at"], kind=r["kind"], published_at=r["published_at"])
             for r, _ in ranked(req)]
    return SearchResponse(items=items, n_sources=len({i.card_id for i in items}),
                          n_platforms=len({i.source for i in items}))


# ---------- cards / stats ----------
_CARD = "id,name,summary,problem,customer,niche_tags,stage,funding_usd,source,url,published_at,fetched_at,text,kind"


def get_card(card_id: str) -> Card | None:
    with db.connect() as c:
        r = c.execute(f"SELECT {_CARD} FROM kb_cards WHERE id=%s", (card_id,)).fetchone()
    return Card(**r) if r else None


def export(offset: int, limit: int) -> list[Card]:
    with db.connect() as c:
        rows = c.execute(f"SELECT {_CARD} FROM kb_cards ORDER BY seq OFFSET %s LIMIT %s", (offset, limit)).fetchall()
    return [Card(**r) for r in rows]


def count() -> int:
    with db.connect() as c:
        return c.execute("SELECT count(*) AS n FROM kb_cards").fetchone()["n"]


def stats() -> dict:
    with db.connect() as c:
        cards = c.execute("SELECT count(*) AS n, max(fetched_at) AS f FROM kb_cards").fetchone()
        chunks = c.execute("SELECT count(*) AS n FROM kb_chunks").fetchone()["n"]
        by_source = {r["source"]: r["n"] for r in c.execute("SELECT source, count(*) AS n FROM kb_cards GROUP BY 1")}
        cov = {r["t"]: r["n"] for r in c.execute("SELECT unnest(niche_tags) AS t, count(*) AS n FROM kb_cards GROUP BY 1")}
    age = _age_days(cards["f"])
    return {"cards": cards["n"], "chunks": chunks, "by_source": by_source,
            "freshness_days": age, "coverage_by_niche": cov}


# ---------- niches ----------
def replace_niches(niches: list[dict]) -> int:
    with db.connect() as c:
        c.execute("DELETE FROM kb_niches")  # cascades kb_niche_stats
        for n in niches:
            c.execute("INSERT INTO kb_niches (id,name,size,trend_slope,label,top_terms,monthly,gaps) "
                      "VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)",
                      (n["id"], n["name"], n.get("size", 0), n.get("trend_slope", 0), n.get("label", "flat"),
                       _j(n.get("top_terms", [])), _j(n.get("monthly", [])), _j(n.get("gaps", []))))
            for m in n.get("monthly", []):
                c.execute("INSERT INTO kb_niche_stats VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                          (n["id"], m["month"], m.get("launches", 0), m.get("mentions", 0)))
    return len(niches)


def _j(x) -> str:
    import json
    return json.dumps(x)


def list_niches() -> list[dict]:
    with db.connect() as c:
        return c.execute("SELECT id,name,size,trend_slope,label,top_terms,monthly,gaps FROM kb_niches "
                         "ORDER BY size DESC, id").fetchall()
