"""M7 Niche & Trend Analyst."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from idea_common import svc, trace

from . import analysis

app = svc.make_app("analyst", ready=lambda: True)
PAGE = 500


def fetch_cards() -> list[dict]:
    cards, off = [], 0
    while True:
        page = svc.get("KB_URL", "/cards/export", timeout=60, offset=off, limit=PAGE)
        cards += page
        if len(page) < PAGE:
            return cards
        off += PAGE


@app.post("/analyze")
def analyze(run_id: str = ""):
    try:
        cards = fetch_cards()
        niches = analysis.analyze(cards)
        svc.post("KB_URL", "/niches/replace", {"niches": niches}, timeout=60)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"kb unavailable: {e}")
    out = {"cards": len(cards), "niches": len(niches), "gaps": sum(len(n["gaps"]) for n in niches),
           "labels": {lb: sum(n["label"] == lb for n in niches) for lb in ("rising", "flat", "saturated")}}
    if run_id:
        trace.emit(run_id, "analyst", "tool_call", tool="analyst.analyze", output=out)
    return out


def _niches() -> list[dict]:
    try:
        return svc.get("KB_URL", "/niches")
    except httpx.HTTPError as e:
        raise HTTPException(502, f"kb unavailable: {e}")


@app.get("/niches")
def niches():
    return _niches()


@app.get("/gaps")
def gaps(niche: str = ""):
    want = niche.lower()
    return [g for n in _niches() if not want or want in (n["id"].lower(), n["name"].lower()) or want in n["name"].lower()
            for g in n.get("gaps", [])]
