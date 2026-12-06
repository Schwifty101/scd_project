import os
import tempfile

import fakeredis
import httpx
import pgserver
import psycopg
import pytest
import respx
from fastapi.testclient import TestClient

os.environ.update(ORCHESTRATOR_URL="http://orch", CRITIC_URL="http://critic", VERDICT_URL="http://verdict",
                  JWT_SECRET="test", RATE_LIMIT="1000")

from src.main import app  # noqa: E402
from src.services import auth, cache, state  # noqa: E402

auth.ITERS = 1000  # fast hashing in tests


@pytest.fixture(scope="session")
def dburl():
    # psql helper breaks on spaces in paths -> talk to the embedded server with psycopg only
    srv = pgserver.get_server(tempfile.mkdtemp(prefix="pg"), cleanup_mode="stop")
    yield srv.get_uri()
    srv.cleanup()


@pytest.fixture
def mock():
    with respx.mock(assert_all_called=False) as m:
        m.get("http://verdict/config").mock(return_value=httpx.Response(200, json={"versions": {"rubrics": "r1", "config": "c1"}}))
        m.post("http://critic/rail").mock(return_value=httpx.Response(200, json={"ok": True, "reason": ""}))
        m.post("http://orch/runs").mock(return_value=httpx.Response(200, json={"run_id": "run1"}))
        yield m


@pytest.fixture
def client(dburl, mock):
    os.environ["DATABASE_URL"] = dburl
    state.set_redis(fakeredis.FakeStrictRedis(decode_responses=True))
    cache._ver = (0.0, "")
    with TestClient(app) as c:
        with psycopg.connect(dburl, autocommit=True) as conn:
            conn.execute("TRUNCATE users, profiles, ideas, idea_versions, verdicts, dimension_scores, approvals, traces_index, conversations, runs CASCADE")
        yield c


@pytest.fixture
def user(client):
    r = client.post("/auth/register", json={"email": "a@b.co", "password": "password1"})
    assert r.status_code == 201
    return {"Authorization": "Bearer " + r.json()["token"]}


def verdict(label="GO", score=75):
    dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    return {"verdict": label, "score": score, "confidence": 0.8, "stability": "STABLE",
            "scores": [{"dimension": d, "score": 3.5, "confidence": 0.7, "evidence_ids": ["c1#c0"], "reason": "r"} for d in dims]}
