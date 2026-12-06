"""Budget caps helper. Orchestrator enforces; agentops reports. Caps: tokens, pages, steps, cost_usd."""
from __future__ import annotations

KEYS = ("tokens", "pages", "steps", "cost_usd")


def totals(records: list[dict]) -> dict:
    t = {"tokens": 0, "pages": 0, "steps": len(records), "cost_usd": 0.0}
    for r in records:
        t["tokens"] += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
        t["cost_usd"] += float(r.get("cost_usd") or 0)
        if r.get("kind") == "tool_call" and r.get("tool") in ("fetch", "fetch_page"):
            t["pages"] += 1
    t["cost_usd"] = round(t["cost_usd"], 6)
    return t


def check(run_totals: dict, cap: dict) -> dict:
    """-> {ok, exceeded:[key], remaining:{key: cap-used}}. Missing cap key = unlimited. Exceeded means used > cap."""
    exceeded, remaining = [], {}
    for k in KEYS:
        if cap.get(k) is None:
            continue
        remaining[k] = cap[k] - run_totals.get(k, 0)
        if remaining[k] < 0:
            exceeded.append(k)
    return {"ok": not exceeded, "exceeded": exceeded, "remaining": remaining}
