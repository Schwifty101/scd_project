"""Evaluation harness. Online: ideas -> ORCHESTRATOR /runs. Offline: recorded scores -> VERDICT engine.
python jobs/evaluation/run_eval.py [--offline [--engine mod:fn]] [--record]"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import evalcore as ec  # noqa: E402
from behaviour import checks  # noqa: E402


def _url(name: str, default: str) -> str:
    return os.getenv(name, default).rstrip("/")


def run_one(client, orch: str, idea: dict, timeout: float = 300) -> dict:
    """Start a validate run, auto-approve, answer clarifying questions with defaults. Returns the run JSON.
    ponytail: assumes GET /runs/{id} -> {status, result}; status containing 'question'/'approv' = waiting."""
    rid = client.post(f"{orch}/runs", json={"type": "validate", "idea": idea["idea"], "profile": idea["profile"],
                                            "idea_id": idea["id"]}).json()["run_id"]
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"{orch}/runs/{rid}").json()
        st = str(r.get("status", "")).lower()
        if st in ("done", "complete", "completed", "error", "failed", "partial"):
            return {"run_id": rid, **r}
        if "question" in st or "answer" in st:
            client.post(f"{orch}/runs/{rid}/answer", json={"answer": "use defaults"})
        elif "approv" in st:
            client.post(f"{orch}/runs/{rid}/approve", json={"decision": "approve"})
        time.sleep(1)
    return {"run_id": rid, "status": "timeout"}


def label_of(run: dict) -> str:
    v = (run.get("result") or {}).get("verdict")
    v = v.get("verdict") if isinstance(v, dict) else v
    return v if v in ec.LABELS else "INSUFFICIENT_EVIDENCE"


def record(ideas, out: Path):
    import httpx
    val = _url("VALIDATORS_URL", "http://validators:8000")
    with open(out, "w") as f, httpx.Client(timeout=120) as c:
        for it in ideas:
            r = c.post(f"{val}/validate", json={"run_id": f"rec-{it['id']}", "idea": it["idea"], "profile": it["profile"]})
            r.raise_for_status()
            j = r.json()
            f.write(json.dumps({"id": it["id"], "scores": j["scores"], "gates": j["gates"]}) + "\n")
    print(f"recorded {len(ideas)} -> {out}")


def online(ideas, cap):
    import httpx
    orch, ops = _url("ORCHESTRATOR_URL", "http://orchestrator:8000"), os.getenv("AGENTOPS_URL")
    preds, fails, costs = {}, {}, []
    with httpx.Client(timeout=60) as c:
        for it in ideas:
            run = run_one(c, orch, it)
            preds[it["id"]] = label_of(run)
            recs, cost = [], 0.0
            if ops:
                try:
                    recs = c.get(f"{ops.rstrip('/')}/runs/{run['run_id']}/trace").json()
                    cost = c.get(f"{ops.rstrip('/')}/runs/{run['run_id']}/cost").json().get("cost_usd", 0.0)
                except Exception:  # noqa: BLE001
                    pass
            scores = ((run.get("result") or {}).get("verdict") or {}).get("scores", []) if isinstance(
                (run.get("result") or {}).get("verdict"), dict) else (run.get("result") or {}).get("scores", [])
            f = checks.run_checks(recs, scores, cap) if recs else ["no trace available from agentops"]
            if f:
                fails[it["id"]] = f
            costs.append(cost)
    return preds, fails, costs


def to_md(res: dict) -> str:
    return "\n".join([
        f"# Eval {res['ts']} ({res['mode']})", "",
        f"- n={res['n']}  agreement={res['agreement']:.1%}  false-GO (pred GO, human NO-GO)={res['false_go']} {res['false_go_ids']}",
        f"- cost per verdict: {res['cost_per_verdict']:.4f} USD", f"- behaviour failures: {len(res['behaviour_failures'])}",
        f"- gate: {'PASS' if res['passed'] else 'FAIL ' + '; '.join(res['reasons'])}", "",
        "## Confusion matrix", "", ec.matrix_md(res["confusion"]), "",
        "## Behaviour failures", ""] + ([f"- {k}: {v}" for k, v in res["behaviour_failures"].items()] or ["- none"]) + [""])


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--labelled", default=str(ROOT / "eval/labelled_ideas.jsonl"))
    p.add_argument("--baseline", default=str(ROOT / "eval/baseline.json"))
    p.add_argument("--recorded", default=str(ROOT / "eval/recorded_scores.jsonl"))
    p.add_argument("--out-dir", default=str(ROOT / "eval/results"))
    p.add_argument("--offline", action="store_true")
    p.add_argument("--record", action="store_true", help="record validators output to --recorded, then exit")
    p.add_argument("--engine", help="module:func verdict engine (offline); default HTTP VERDICT_URL")
    p.add_argument("--limit", type=int)
    a = p.parse_args(argv)
    ideas = ec.load_jsonl(a.labelled)[: a.limit]
    if a.record:
        return record(ideas, Path(a.recorded))
    base = json.loads(Path(a.baseline).read_text())
    cap = {"cost_usd": base.get("max_cost_per_verdict_usd", 0.5)}
    if a.offline:
        rec = {r["id"]: r for r in ec.load_jsonl(a.recorded)}
        fn = ec.make_engine_fn(_url("VERDICT_URL", "http://verdict:8000"), a.engine)
        pr = ec.offline_predict(ideas, rec, fn)
        preds, fails, costs = {k: v["verdict"] for k, v in pr.items()}, {}, [0.0]
    else:
        preds, fails, costs = online(ideas, cap)
    res = {"ts": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), "mode": "offline" if a.offline else "online",
           **ec.summarize(ideas, preds), "cost_per_verdict": sum(costs) / max(1, len(costs)),
           "behaviour_failures": fails, "predictions": preds}
    reasons = []
    if res["n"] == 0:
        reasons.append("no ideas evaluated")
    if res["agreement"] < base["min_agreement"]:
        reasons.append(f"agreement {res['agreement']:.2f} < {base['min_agreement']}")
    if res["false_go"] > base.get("max_false_go", 10**9):
        reasons.append(f"false-GO {res['false_go']} > {base['max_false_go']}")
    if fails:
        reasons.append("behaviour checks failed")
    res.update(passed=not reasons, reasons=reasons)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"eval_{res['ts']}.json").write_text(json.dumps(res, indent=2))
    (out / f"eval_{res['ts']}.md").write_text(to_md(res))
    print(to_md(res))
    sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
