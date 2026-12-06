"""Run the whole stack on the host (no Docker): embedded Postgres + (optional) redis-server + 12 uvicorn services.

Usage: .venv/bin/python scripts/run_local_stack.py [--no-load] [--keep-data]
Env: LLM_BACKEND (default stub; real ANTHROPIC_API_KEY in env is honoured), BASE_PORT (default 8100).
Logs: logs/<svc>.log. Ctrl-C stops everything.
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
BASE = int(os.getenv("BASE_PORT", "8100"))
SVCS = ["agentops", "kb", "tools", "scouts", "analyst", "verdict", "scorer", "critic", "ideation", "validators",
        "orchestrator", "gateway"]
PORT = {s: BASE + i for i, s in enumerate(SVCS)}
procs: list[subprocess.Popen] = []


def url(s):
    return f"http://127.0.0.1:{PORT[s]}"


def stop(*_):
    print("\nstopping...", flush=True)
    for p in reversed(procs):
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(8)
        except subprocess.TimeoutExpired:
            p.kill()
    sys.exit(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-load", action="store_true", help="skip snapshot load + analyze")
    ap.add_argument("--keep-data", action="store_true", help="reuse ~/.cache/idea_validator_stack + traces")
    a = ap.parse_args()
    os.chdir(ROOT)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    (ROOT / "logs").mkdir(exist_ok=True)
    # pgserver breaks on spaces in the data dir path (and unix sockets need short paths): keep it under ~/.cache
    local = Path.home() / ".cache" / "idea_validator_stack"
    if not a.keep_data:
        shutil.rmtree(local, ignore_errors=True)
        shutil.rmtree(ROOT / "traces", ignore_errors=True)
    local.mkdir(parents=True, exist_ok=True)

    import pgserver  # embedded Postgres + pgvector
    pg = pgserver.get_server(local / "pgdata", cleanup_mode="stop")
    dburl = pg.get_uri()
    print("postgres up:", dburl, flush=True)

    envf = ROOT / ".env"  # gitignored; shell env wins over file
    if envf.exists():
        for line in envf.read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() and v.strip() and not line.lstrip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip())
    env = {**os.environ, "DATABASE_URL": dburl, "PYTHONPATH": ".", "JWT_SECRET": os.getenv("JWT_SECRET", "local-dev-secret"),
           "TRACE_DIR": str(ROOT / "traces"), "VERDICT_CONFIG": str(ROOT / "config/verdict.yaml"),
           "RUBRICS_DIR": str(ROOT / "rubrics"), "PROMPTS_DIR": str(ROOT / "prompts"),
           "BUDGETS_CONFIG": str(ROOT / "config/budgets.yaml"), "SOURCES_CONFIG": str(ROOT / "config/sources.yaml"),
           "RATE_LIMIT": os.getenv("RATE_LIMIT", "1000"), "LLM_BACKEND": os.getenv("LLM_BACKEND", "stub"),
           "PYTHONUNBUFFERED": "1"}
    for s in ("GATEWAY", "ORCHESTRATOR", "TOOLS", "SCOUTS", "KB", "ANALYST", "IDEATION", "VALIDATORS", "SCORER",
              "VERDICT", "CRITIC", "AGENTOPS"):
        env[f"{s}_URL"] = url(s.lower())
    if env["LLM_BACKEND"] == "stub":
        env.pop("ANTHROPIC_API_KEY", None)
        env.pop("GROQ_API_KEY", None)
    elif not env.get(env["LLM_BACKEND"].upper() + "_API_KEY"):
        sys.exit("LLM_BACKEND=%s needs %s_API_KEY" % (env["LLM_BACKEND"], env["LLM_BACKEND"].upper()))
    if shutil.which("redis-server"):
        rp = BASE + 50
        procs.append(subprocess.Popen(["redis-server", "--port", str(rp), "--save", "", "--appendonly", "no"],
                                      stdout=open("logs/redis.log", "w"), stderr=subprocess.STDOUT))
        env["REDIS_URL"] = f"redis://127.0.0.1:{rp}/0"
        print("redis up:", env["REDIS_URL"])
    else:
        env.pop("REDIS_URL", None)
        print("redis-server not found: running without REDIS_URL (in-memory fallbacks)")

    for s in SVCS:
        procs.append(subprocess.Popen(
            [PY, "-m", "uvicorn", "src.main:app", "--host", "127.0.0.1", "--port", str(PORT[s]), "--log-level", "info"],
            cwd=ROOT / "services" / s, env=env, stdout=open(f"logs/{s}.log", "w"), stderr=subprocess.STDOUT))
    deadline = time.time() + 90
    pending = set(SVCS)
    while pending and time.time() < deadline:
        for s in list(pending):
            try:
                if httpx.get(url(s) + "/ready", timeout=2).status_code == 200:
                    pending.discard(s)
                    print(f"  ready: {s} :{PORT[s]}", flush=True)
            except httpx.HTTPError:
                pass
        time.sleep(0.5)
    if pending:
        print("NOT READY (see logs/):", sorted(pending))
        stop()
    if not a.no_load:
        # idempotent: kb dedupes, analyst rewrites niches
        subprocess.run([PY, "jobs/ingestion/load_snapshot.py"], env=env, check=True)
        r = httpx.post(url("analyst") + "/analyze", timeout=300)
        print("analyze:", r.status_code, r.text[:300], flush=True)
    print(f"\nSTACK UP. gateway={url('gateway')} agentops={url('agentops')}  (Ctrl-C to stop)", flush=True)
    while True:
        time.sleep(2)
        for s, p in zip(["redis"] * (len(procs) - len(SVCS)) + SVCS, procs):
            if p.poll() is not None:
                print(f"{s} exited rc={p.returncode} (see logs/{s}.log)", flush=True)
                procs.remove(p)
                break


if __name__ == "__main__":
    main()
