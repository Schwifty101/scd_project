"""Drift between the latest two snapshots: data freshness, niche coverage, verdict distribution.
CLI: python -m src.drift --kb-url http://kb:8000 [--results-dir eval/results]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .registry import results_dir, ts

LABELS = ["GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"]
TH = {"freshness_days": 30, "niche_change": 0.5, "tvd": 0.2}  # alert thresholds


def _norm(d: dict) -> dict:
    n = sum(d.get(k, 0) for k in LABELS)
    return {k: d.get(k, 0) / n for k in LABELS} if n else {}


def compare(prev: dict, cur: dict) -> dict:
    a, b = prev.get("kb_stats", {}), cur.get("kb_stats", {})
    alerts = []
    fresh = b.get("freshness_days")
    if fresh is not None and fresh > TH["freshness_days"]:
        alerts.append(f"data stale: freshness {fresh} days > {TH['freshness_days']}")
    ca, cb = a.get("coverage_by_niche", {}), b.get("coverage_by_niche", {})
    niche = {}
    for k in sorted(set(ca) | set(cb)):
        x, y = ca.get(k, 0), cb.get(k, 0)
        ch = (y - x) / x if x else (1.0 if y else 0.0)
        niche[k] = {"from": x, "to": y, "change": round(ch, 3)}
        if abs(ch) > TH["niche_change"]:
            alerts.append(f"niche '{k}' coverage changed {ch:+.0%} ({x} -> {y})")
    shift = None
    pa, pb = _norm(prev.get("verdict_distribution") or {}), _norm(cur.get("verdict_distribution") or {})
    if pa and pb:
        tvd = 0.5 * sum(abs(pa[k] - pb[k]) for k in LABELS)
        # chi-square-ish: current counts vs expected from previous proportions (smoothed)
        n = sum((cur["verdict_distribution"]).get(k, 0) for k in LABELS)
        chi = sum((pb[k] * n - max(pa[k], 0.01) * n) ** 2 / (max(pa[k], 0.01) * n) for k in LABELS)
        shift = {"tvd": round(tvd, 3), "chi2": round(chi, 2), "prev": pa, "cur": pb}
        if tvd > TH["tvd"]:
            alerts.append(f"verdict distribution shifted: TVD {tvd:.2f} > {TH['tvd']}")
    return {"ts": ts(), "freshness_days": {"from": a.get("freshness_days"), "to": fresh},
            "cards": {"from": a.get("cards"), "to": b.get("cards")}, "niche_coverage": niche,
            "verdict_shift": shift, "alerts": alerts, "thresholds": TH}


def markdown(rep: dict) -> str:
    o = ["# Drift report", "", f"- freshness days: {rep['freshness_days']['from']} -> {rep['freshness_days']['to']}",
         f"- cards: {rep['cards']['from']} -> {rep['cards']['to']}", ""]
    if rep["verdict_shift"]:
        o.append(f"- verdict shift: TVD {rep['verdict_shift']['tvd']}, chi2 {rep['verdict_shift']['chi2']}")
    o += ["", "## Niche coverage", "", "| niche | from | to | change |", "|---|---|---|---|"]
    o += [f"| {k} | {v['from']} | {v['to']} | {v['change']:+.0%} |" for k, v in rep["niche_coverage"].items()]
    o += ["", "## Alerts", ""] + ([f"- {a}" for a in rep["alerts"]] or ["- none"])
    return "\n".join(o) + "\n"


def _snaps() -> list[Path]:
    return sorted(results_dir().glob("drift_snapshot_*.json"))


def add_snapshot(kb_stats: dict, verdict_distribution: dict | None = None) -> dict:
    snap = {"ts": ts(), "kb_stats": kb_stats, "verdict_distribution": verdict_distribution}
    (results_dir() / f"drift_snapshot_{snap['ts']}.json").write_text(json.dumps(snap, indent=2))
    return snap


def report() -> dict:
    s = _snaps()
    if len(s) < 2:
        return {"error": "need at least two snapshots", "snapshots": len(s), "alerts": []}
    last = json.loads(s[-1].read_text())
    rep = compare(json.loads(s[-2].read_text()), last)
    rep["ts"] = last["ts"]  # one report per snapshot pair, so polling GET /drift doesn't spam files
    if not (results_dir() / f"drift_{rep['ts']}.json").exists():
        (results_dir() / f"drift_{rep['ts']}.json").write_text(json.dumps(rep, indent=2))
        (results_dir() / f"drift_{rep['ts']}.md").write_text(markdown(rep))
    return rep


def latest_eval_distribution() -> dict | None:
    f = sorted(results_dir().glob("eval_*.json"))
    return json.loads(f[-1].read_text()).get("predicted_distribution") if f else None


def main():
    import httpx
    p = argparse.ArgumentParser()
    p.add_argument("--kb-url", required=True)
    a = p.parse_args()
    stats = httpx.get(f"{a.kb_url.rstrip('/')}/stats", timeout=30).json()
    add_snapshot(stats, latest_eval_distribution())
    rep = report()
    print(markdown(rep) if "error" not in rep else rep["error"] + " (snapshot stored; run again later)")


if __name__ == "__main__":
    main()
