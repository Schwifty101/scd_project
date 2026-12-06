"""Retrieval eval harness: embedded Postgres (pgserver) + KB core. Usage:
   PYTHONPATH=services/kb .venv/bin/python eval/retrieval/harness.py [--snapshot]"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "services" / "kb"))
FIXTURE = ROOT / "eval" / "retrieval" / "fixtures" / "cards.jsonl"
SNAPSHOT = ROOT / "data" / "cards_snapshot.jsonl"
QUERIES = ROOT / "eval" / "retrieval" / "queries_fixture.jsonl"   # CI gate, fixture corpus
SNAPSHOT_QUERIES = ROOT / "eval" / "retrieval_queries.jsonl"       # real snapshot; "split": train|heldout; optional filters
MODES = ("vector", "keyword", "hybrid")


def start_pg():
    """Start pgserver in a temp dir (short path: unix socket limit). Returns (server, uri)."""
    import pgserver
    d = tempfile.mkdtemp(prefix="pg", dir="/tmp" if os.path.isdir("/tmp") else None)
    srv = pgserver.get_server(d, cleanup_mode="delete")
    return srv, srv.get_uri(), d


def stop_pg(srv, d):
    srv.cleanup()
    shutil.rmtree(d, ignore_errors=True)


def load_jsonl(p) -> list[dict]:
    return [json.loads(l) for l in pathlib.Path(p).read_text().splitlines() if l.strip()]


def relevant_ids(q: dict, cards: list[dict]) -> set[str]:
    ids = set(q.get("relevant_card_ids", []))
    kws = [k.lower() for k in q.get("relevant_keywords", [])]
    for c in cards:
        hay = f"{c['name']} {c.get('summary','')} {c.get('text','')} {c['url']}".lower()
        if kws and all(k in hay for k in kws):
            ids.add(c["id"])
    return ids


def load_corpus(cards: list[dict]):
    from idea_common.schemas import Card
    from src import core, db
    db.migrate()
    return core.ingest([Card(**c) for c in cards], source="eval")


def evaluate(cards: list[dict], queries: list[dict]) -> dict:
    """{mode: {recall@5, mrr, n}} over queries that have >=1 relevant card in this corpus."""
    from idea_common.schemas import SearchRequest
    from src import core
    out = {}
    for mode in MODES:
        rec, rr, n = 0.0, 0.0, 0
        for q in queries:
            rel = relevant_ids(q, cards)
            if not rel:
                continue
            f = {k: q[k] for k in ("source", "niche", "date_from", "date_to", "kind") if k in q}
            got = [r["card_id"] for r, _ in core.ranked(SearchRequest(query=q["query"], k=10, **f), mode)]
            top5 = set(got[:5])
            rec += len(rel & top5) / min(len(rel), 5)
            rr += next((1 / (i + 1) for i, g in enumerate(got) if g in rel), 0.0)
            n += 1
        out[mode] = {"recall@5": round(rec / n, 3), "mrr": round(rr / n, 3), "n": n}
    return out


if __name__ == "__main__":
    srv, uri, d = start_pg()
    os.environ["DATABASE_URL"] = uri
    try:
        cards = load_jsonl(SNAPSHOT if "--snapshot" in sys.argv else FIXTURE)
        print("corpus", len(cards), load_corpus(cards))
        qs = load_jsonl(SNAPSHOT_QUERIES if "--snapshot" in sys.argv else QUERIES)
        for split in ("all", "train", "heldout"):
            sub = qs if split == "all" else [q for q in qs if q.get("split") == split]
            if sub:
                print(split, json.dumps(evaluate(cards, sub)))
    finally:
        stop_pg(srv, d)
