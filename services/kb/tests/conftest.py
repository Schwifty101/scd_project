import json
import os
import pathlib
import shutil
import tempfile

import pytest

FIX = pathlib.Path(__file__).resolve().parents[3] / "eval" / "retrieval" / "fixtures" / "cards.jsonl"


@pytest.fixture(scope="session")
def pg_url():
    """Embedded Postgres+pgvector via pgserver in a temp dir (psycopg only; its psql helper breaks on spaces)."""
    import pgserver
    d = tempfile.mkdtemp(prefix="pg", dir="/tmp" if os.path.isdir("/tmp") else None)
    srv = pgserver.get_server(d, cleanup_mode="delete")
    yield srv.get_uri()
    srv.cleanup()
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture()
def cards():
    return [json.loads(l) for l in FIX.read_text().splitlines()]


@pytest.fixture()
def client(pg_url, monkeypatch):
    import fakeredis
    from fastapi.testclient import TestClient

    from src import db, main
    monkeypatch.setenv("DATABASE_URL", pg_url)
    with db.connect() as c:  # clean slate per test
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    main.set_redis(fakeredis.FakeRedis())
    with TestClient(main.app) as cl:  # startup runs migrations
        yield cl
    main.set_redis(None)
