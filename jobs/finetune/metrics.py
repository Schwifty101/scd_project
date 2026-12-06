"""Metric functions for evaluate.py. Outputs are raw model strings; invalid ones are excluded from error metrics."""
from __future__ import annotations

import json
import re


def parse_output(text: str, allowed_ids: set[str] | None = None) -> dict | None:
    """Valid = JSON object with score in [0,5], confidence in [0,1], list evidence_ids. Else None."""
    try:
        m = re.search(r"\{.*\}", text or "", re.S)
        o = json.loads(m.group(0))
        assert 0 <= float(o["score"]) <= 5 and 0 <= float(o["confidence"]) <= 1 and isinstance(o.get("evidence_ids", []), list)
        return o
    except Exception:  # noqa: BLE001
        return None


def mae(pred: list[float], gold: list[float]) -> float | None:
    return sum(abs(p - g) for p, g in zip(pred, gold)) / len(pred) if pred else None


def within(pred: list[float], gold: list[float], k: float = 1.0) -> float | None:
    return sum(abs(p - g) <= k for p, g in zip(pred, gold)) / len(pred) if pred else None


def valid_json_rate(parsed: list[dict | None]) -> float | None:
    return sum(p is not None for p in parsed) / len(parsed) if parsed else None


def real_evidence_share(parsed: list[dict | None], allowed: list[set[str]]) -> float | None:
    """Share of cited ids that exist in the example's evidence (over valid outputs; 1.0 if nothing was cited)."""
    cited = real = 0
    for p, ok in zip(parsed, allowed):
        if p:
            ids = p.get("evidence_ids", [])
            cited += len(ids)
            real += sum(i in ok for i in ids)
    return real / cited if cited else (1.0 if any(parsed) else None)


def summarize(raw: list[str], gold: list[float], allowed: list[set[str]], latencies: list[float], cost_per_call: float) -> dict:
    parsed = [parse_output(r) for r in raw]
    pairs = [(float(p["score"]), g) for p, g in zip(parsed, gold) if p]
    preds, golds = [p for p, _ in pairs], [g for _, g in pairs]
    return {"n": len(raw), "n_valid": len(pairs), "mae": mae(preds, golds), "within_1": within(preds, golds, 1.0),
            "valid_json": valid_json_rate(parsed), "real_evidence_ids": real_evidence_share(parsed, allowed),
            "latency_s": sum(latencies) / len(latencies) if latencies else None, "cost_per_score_usd": cost_per_call}
