"""Measure real CPU/memory per pod under load and derive requests/limits (Guide s9: from measurements, not guesses).

Load avoids the LLM (no token spend): kb /search, verdict /verdict, gateway reads, ui static.
Writes docs/resources.md (idle + peak table + proposed requests/limits). Needs: cluster up, metrics-server.
Usage: .venv/bin/python scripts/measure_load.py [--seconds 60] [--apply]   (--apply patches k8s/services/*.yaml)
"""
from __future__ import annotations

import argparse
import re
import subprocess
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
NS = "idea-validator"
PORTS = {"kb": 18101, "verdict": 18105}


def top() -> dict[str, tuple[int, int]]:
    out = subprocess.run(["kubectl", "-n", NS, "top", "pods", "--no-headers"], capture_output=True, text=True).stdout
    res = {}
    for line in out.splitlines():
        name, cpu, mem = line.split()[:3]
        svc = re.sub(r"-[a-z0-9]{8,10}-[a-z0-9]{5}$", "", name)
        res[svc] = (max(res.get(svc, (0, 0))[0], int(cpu.rstrip("m"))), max(res.get(svc, (0, 0))[1], int(mem.rstrip("Mi"))))
    return res


def verdict_payload() -> dict:
    dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    return {"profile": {"goal": "portfolio", "hours_per_week": 10, "weeks_available": 12, "team_size": 2},
            "scores": [{"dimension": d, "score": 3.5, "confidence": 0.7, "evidence_ids": ["c#c0"]} for d in dims],
            "gates": {"n_sources": 4, "n_platforms": 3, "effort_hours": 100}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    pfs = [subprocess.Popen(["kubectl", "-n", NS, "port-forward", f"svc/{s}", f"{p}:8000"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL) for s, p in PORTS.items()]
    time.sleep(50)  # cool-down: metrics-server lags ~15-30s, so a run right after another would count its load as idle
    idle = top()
    stop = threading.Event()
    counts = defaultdict(int)

    def worker(kind: str):
        c = httpx.Client(timeout=30)
        qs = ["developer tools for testing", "ai tutor for students", "invoice automation", "climate data dashboard",
              "open source alternative to notion", "kubernetes cost tool"]
        i = 0
        while not stop.is_set():
            i += 1
            try:
                if kind == "kb":
                    c.post(f"http://127.0.0.1:{PORTS['kb']}/search", json={"query": qs[i % len(qs)], "k": 8})
                elif kind == "verdict":
                    c.post(f"http://127.0.0.1:{PORTS['verdict']}/verdict", json=verdict_payload())
                elif kind == "gateway":
                    c.get("http://localhost:8080/api/health")
                else:
                    c.get("http://localhost:8080/")
                counts[kind] += 1
            except Exception:  # noqa: BLE001
                counts[kind + "_err"] += 1

    threads = [threading.Thread(target=worker, args=(k,), daemon=True) for k in ["kb"] * 4 + ["verdict"] * 3 + ["gateway"] * 3 + ["ui"] * 2]
    [t.start() for t in threads]
    peak: dict[str, tuple[int, int]] = {}
    t0 = time.time()
    while time.time() - t0 < a.seconds:
        time.sleep(8)  # metrics-server refreshes ~15s
        for s, (cpu, mem) in top().items():
            pc, pm = peak.get(s, (0, 0))
            peak[s] = (max(pc, cpu), max(pm, mem))
    stop.set()
    [p.terminate() for p in pfs]
    total = {k: v for k, v in counts.items()}

    def round_up(x: int, step: int) -> int:
        return ((x + step - 1) // step) * step

    rows, prop = [], {}
    for s in sorted(peak):
        ic, im = idle.get(s, (0, 0))
        pc, pm = peak[s]
        req_cpu, req_mem = max(10, round_up(int(max(ic * 2, pc * 0.25)), 10)), max(32, round_up(int(max(im, pm) * 1.25), 16))
        lim_cpu, lim_mem = max(100, round_up(pc * 2, 50)), max(128, round_up(int(pm * 2), 32))
        prop[s] = (req_cpu, req_mem, lim_cpu, lim_mem)
        rows.append(f"| {s} | {ic}m / {im}Mi | {pc}m / {pm}Mi | {req_cpu}m / {req_mem}Mi | {lim_cpu}m / {lim_mem}Mi |")
    md = [f"# Measured resources ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)", "",
          f"Method: `kubectl top pods` (metrics-server) sampled every 8s for {a.seconds}s under a synthetic LLM-free load: "
          "kb /search x4 threads, verdict /verdict x3, gateway /health x3, ui / x2 (counts below). Idle = before load.", "",
          f"Requests completed: {total}", "",
          "Rule: CPU request = max(2 x idle, 0.25 x peak) (steady-state, so the scheduler is not over-reserved by burst-only load); "
          "memory request = 1.25 x peak; CPU limit = 2 x peak (min 100m); memory limit = 2 x peak (min 128Mi). LLM-bound services (validators, scorer, ideation) wait on the network, so their CPU is low; memory "
          "limits keep headroom for large evidence prompts.", "",
          "| pod | idle (cpu/mem) | peak under load | proposed requests | proposed limits |", "|---|---|---|---|---|", *rows, ""]
    (ROOT / "docs" / "resources.md").write_text("\n".join(md))
    print("\n".join(md))
    if a.apply:
        for s, (rc, rm, lc, lm) in prop.items():
            name = s.removesuffix("-0")
            f = next((x for x in (ROOT / "k8s" / "services" / f"{name}.yaml", ROOT / "k8s" / f"{name}.yaml") if x.exists()), None)
            if f is None:
                continue
            t = f.read_text()
            t2 = re.sub(r"requests: \{cpu: [^,}]+, memory: [^}]+\}", f"requests: {{cpu: {rc}m, memory: {rm}Mi}}", t)
            t2 = re.sub(r"limits: \{cpu: [^,}]+, memory: [^}]+\}", f"limits: {{cpu: {lc}m, memory: {lm}Mi}}", t2)
            if t2 != t:
                f.write_text(t2)
                print("patched", f.name)


if __name__ == "__main__":
    main()
