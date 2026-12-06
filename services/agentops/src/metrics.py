"""Derive Prometheus metrics from trace records (no counters to keep in sync)."""
from __future__ import annotations

from . import store

BUCKETS = (50, 200, 1000, 5000, 20000)


def is_fallback(r: dict) -> bool:
    o = r.get("output")
    return "fallback" in str(r.get("error") or "").lower() or r.get("tool") == "fallback" or (
        isinstance(o, dict) and bool(o.get("fallback")))


def is_approval(r: dict) -> bool:
    return r.get("tool") == "approval"


def approval_decision(r: dict) -> str:
    for part in (r.get("output"), r.get("input")):
        if isinstance(part, dict) and part.get("decision"):
            return str(part["decision"])
    return "unknown"


def is_blocked(r: dict) -> bool:
    return r.get("tool") == "rail_block"


def compute(runs: dict[str, list[dict]]) -> dict:
    recs = [r for rs in runs.values() for r in rs]
    verdicts = sum(1 for rs in runs.values() if store.verdict_of(rs))
    cost = sum(float(r.get("cost_usd") or 0) for r in recs)
    cached = [r for r in recs if r.get("kind") in ("tool_call", "llm_call")]
    lat: dict[str, list[int]] = {}
    steps: dict[tuple, int] = {}
    approvals: dict[str, int] = {}
    for r in recs:
        lat.setdefault(r.get("agent", "?"), []).append(int(r.get("latency_ms") or 0))
        k = (r.get("agent", "?"), r.get("kind", "?"))
        steps[k] = steps.get(k, 0) + 1
        if is_approval(r):
            d = approval_decision(r)
            approvals[d] = approvals.get(d, 0) + 1
    return {
        "runs": len(runs), "verdicts": verdicts, "cost_total": cost,
        "cost_per_verdict": cost / verdicts if verdicts else 0.0,
        "cache_hit_rate": sum(1 for r in cached if r.get("cache_hit")) / len(cached) if cached else 0.0,
        "fallbacks_total": sum(1 for r in recs if is_fallback(r)),
        "blocked_injections_total": sum(1 for r in recs if is_blocked(r)),
        "approvals": approvals, "steps": steps, "latency": lat,
    }


def prometheus(m: dict) -> str:
    o = ["# TYPE cost_per_verdict gauge", f"cost_per_verdict {m['cost_per_verdict']:.6f}",
         "# TYPE cost_usd_total counter", f"cost_usd_total {m['cost_total']:.6f}",
         "# TYPE cache_hit_rate gauge", f"cache_hit_rate {m['cache_hit_rate']:.4f}",
         "# TYPE fallbacks_total counter", f"fallbacks_total {m['fallbacks_total']}",
         "# TYPE blocked_injections_total counter", f"blocked_injections_total {m['blocked_injections_total']}",
         "# TYPE approvals_total counter"]
    o += [f'approvals_total{{decision="{d}"}} {n}' for d, n in sorted(m["approvals"].items())]
    o.append("# TYPE steps_total counter")
    o += [f'steps_total{{agent="{a}",kind="{k}"}} {n}' for (a, k), n in sorted(m["steps"].items())]
    o.append("# TYPE latency_ms histogram")
    for a, vals in sorted(m["latency"].items()):
        for b in BUCKETS:
            o.append(f'latency_ms_bucket{{agent="{a}",le="{b}"}} {sum(v <= b for v in vals)}')
        o.append(f'latency_ms_bucket{{agent="{a}",le="+Inf"}} {len(vals)}')
        o.append(f'latency_ms_sum{{agent="{a}"}} {sum(vals)}')
        o.append(f'latency_ms_count{{agent="{a}"}} {len(vals)}')
    return "\n".join(o) + "\n"
