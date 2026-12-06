import json
import time

from fastapi.testclient import TestClient

from src import main
from tests.conftest import mk


def wait(c, rid, status, t=3):
    for _ in range(int(t / 0.02)):
        s = c.get(f"/runs/{rid}").json()
        if s["status"] == status:
            return s
        time.sleep(0.02)
    raise AssertionError(s)


def test_run_events_sse_order_and_endpoints():
    main.engine, f = mk()
    with TestClient(main.app) as c:
        assert c.get("/health").status_code == 200 and c.get("/ready").status_code == 200
        rid = c.post("/runs", json={"type": "validate", "idea": "an app", "profile": {"goal": "startup"}}).json()["run_id"]
        s = wait(c, rid, "done")
        assert s["result"]["verdict"]["verdict"] == "GO"
        with c.stream("GET", f"/runs/{rid}/events") as r:  # replay from start
            evs = [json.loads(l[6:]) for l in r.iter_lines() if l.startswith("data: ")]
        assert [e["type"] for e in evs][0] == "state" and evs[-1]["type"] == "result"
        order = [e["detail"]["to"] for e in evs if e["type"] == "state"]
        assert order == ["INTAKE", "EVIDENCE", "SCORING", "VERDICT", "CHALLENGE", "STABILITY", "CARD", "DONE"]
        assert all({"type", "agent", "detail", "spend_usd", "ts"} <= set(e) for e in evs)
        assert c.get("/runs/nope").status_code == 404
        assert c.post(f"/runs/{rid}/answer", json={"answer": "x"}).status_code == 409
        assert c.post("/runs", json={"type": "validate"}).status_code == 422


def test_approve_and_answer_via_api():
    main.engine, f = mk(approval_timeout_s=3)
    f.missing = ["x"]
    with TestClient(main.app) as c:
        rid = c.post("/runs", json={"type": "validate", "idea": "an app"}).json()["run_id"]
        wait(c, rid, "waiting_approval")
        assert c.post(f"/runs/{rid}/approve", json={"decision": "approve"}).status_code == 200
        wait(c, rid, "done")
        assert "kb_search" in f.calls


def test_whatif_and_challenge_endpoints(monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "stub")
    main.engine, f = mk()
    with TestClient(main.app) as c:
        rid = c.post("/runs", json={"type": "validate", "idea": "an app", "idea_id": "i9"}).json()["run_id"]
        wait(c, rid, "done")
        w = c.post("/whatif", json={"idea_id": "i9", "version": 1, "run_id": rid, "change": {"dimension": "risk", "hint": "b2b only"}}).json()
        assert w["version"] == 2 and w["result"]["verdict"]
        ch = c.post("/challenge", json={"run_id": rid, "claim": "c", "evidence_ids": [], "dimension": "risk"}).json()
        assert ch["critic"]["verdict"] == "removed" and ch["verdict"]["score"] == 60
        assert c.post("/challenge", json={"run_id": "zz", "claim": "c", "dimension": "risk"}).status_code == 404
