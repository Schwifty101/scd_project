from __future__ import annotations

import httpx
from idea_common import svc

from .mapping import to_card

BATCH = 200
DEFAULT_QUERIES = {
    "hn": ["I wish there was", "frustrated with", "Ask HN: is there a tool", "alternative to", "Show HN"],
    "github": ["stars:>200 topic:productivity", "stars:>200 topic:developer-tools"],
    "yc": [""],
    "reddit": ["I wish there was"], "producthunt": [""],
}


def fetch_items(source: str, query: str, limit: int, run_id: str = "", params: dict | None = None) -> dict:
    r = httpx.post(f"{svc.url('TOOLS_URL')}/fetch", timeout=180, json={
        "source": source, "query": query, "limit": limit, "params": params or {}, "run_id": run_id})
    r.raise_for_status()
    return r.json()


def scout(source: str, query: str = "", limit: int = 50, run_id: str = "", params: dict | None = None) -> dict:
    """Fetch via tools -> cards -> KB /ingest. Never raises: errors go in the result."""
    out = {"source": source, "fetched": 0, "cards": 0, "added": 0, "error": None}
    try:
        resp = fetch_items(source, query, limit if source in ("yc",) else min(limit, 100), run_id, params)
        if not resp.get("ok"):
            out["error"] = resp.get("blocked_reason") or resp.get("error") or "fetch failed"
            return out
        items = resp.get("items", [])
        out["fetched"] = len(items)
        cards = [c for c in (to_card(source, i) for i in items) if c]
        out["cards"] = len(cards)
        for i in range(0, len(cards), BATCH):
            res = svc.post("KB_URL", "/ingest", {"cards": [c.model_dump() for c in cards[i:i + BATCH]]})
            out["added"] += res.get("added", 0)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {e}"[:300]
    return out
