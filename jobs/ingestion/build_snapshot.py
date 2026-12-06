"""Build data/cards_snapshot.jsonl from the live internet, via a local services/tools instance (the only internet-facing code).
Idempotent: existing snapshot is loaded first; cards are deduped by id and content hash. Usage: python jobs/ingestion/build_snapshot.py"""
import collections
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "cards_snapshot.jsonl"
sys.path.insert(0, str(ROOT / "services" / "scouts"))

NICHE_WORDS = ["developer tools", "education", "health", "fintech", "productivity", "ai", "climate", "ecommerce", "security", "social", "legal", "hiring", "travel"]
HN_PLAIN = [("I wish there was", "story"), ("I wish there was", "comment"), ("frustrated with", "story"), ("frustrated with", "comment"),
            ("Ask HN: is there a tool", "story"), ("alternative to", "story"), ("alternative to", "comment"), ("Show HN", "story")]
HN_NICHE = [(f"{w} {p}", "story") for w in NICHE_WORDS for p in ("Show HN", "Ask HN")]
HN_PER_MONTH = 55
GH_QUERIES = [f"{w} stars:>15" for w in ["productivity", "developer-tools", "education", "health", "fintech", "climate", "ecommerce", "security", "social", "llm", "automation", "open-source alternative"]]


def start_tools():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {**os.environ, "PYTHONPATH": ".", "USER_AGENT": os.getenv("USER_AGENT", "IdeaValidatorBot/1.0 (+research prototype; public data only)")}
    env.pop("AGENTOPS_URL", None)
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.main:app", "--port", str(port), "--log-level", "warning"],
                         cwd=ROOT / "services" / "tools", env=env, stdout=subprocess.DEVNULL)
    for _ in range(50):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health", timeout=1).status_code == 200:
                return p, port
        except httpx.HTTPError:
            time.sleep(0.2)
    p.kill(); raise SystemExit("tools service did not start")


def main():
    proc, port = start_tools()
    os.environ["TOOLS_URL"] = f"http://127.0.0.1:{port}"
    from src.mapping import to_card
    from src.scout import fetch_items
    seen_id, seen_hash, cards = set(), set(), []
    errors = collections.Counter()

    def cands(source, items):
        out = []
        for it in items:
            c = to_card(source, it)
            if c and len(c.text) >= 25:
                out.append(c)
        return out

    def commit(group, cap):
        """Round-robin across query groups so every query/niche is represented; dedupe by id + content hash."""
        n = 0
        while n < cap and any(group):
            for g in group:
                while g:
                    c = g.pop(0)
                    h = hashlib.sha1(" ".join(c.text.lower().split()).encode()).hexdigest()
                    if c.id not in seen_id and h not in seen_hash:
                        seen_id.add(c.id); seen_hash.add(h); cards.append(c); n += 1
                        break
                if n >= cap:
                    break
        return n

    def call(source, query, limit, params=None):
        try:
            r = fetch_items(source, query, limit, params=params)
        except Exception as e:  # noqa: BLE001
            errors[f"{source}: {type(e).__name__}"] += 1
            return []
        if not r.get("ok"):
            errors[f"{source}: {r.get('blocked_reason') or r.get('error')}"] += 1
            return []
        return cands(source, r["items"])

    if OUT.exists():
        for line in OUT.read_text().splitlines():
            from idea_common.schemas import Card
            c = Card.model_validate_json(line)
            seen_id.add(c.id); seen_hash.add(hashlib.sha1(" ".join(c.text.lower().split()).encode()).hexdigest()); cards.append(c)
    before = len(cards)

    now = datetime.now(timezone.utc)
    print("yc +", commit([call("yc", "", 900, {})], 900), flush=True)
    # HN: 24 monthly windows so monthly trend series exist
    for m in range(24):
        hi, lo = now - timedelta(days=30 * m), now - timedelta(days=30 * (m + 1))
        nf = f"created_at_i>{int(lo.timestamp())},created_at_i<{int(hi.timestamp())}"
        group = [call("hn", q, 100, {"tags": tag, "numericFilters": nf}) for q, tag in HN_PLAIN]
        group += [call("hn", q, 25, {"tags": tag, "numericFilters": nf}) for q, tag in HN_NICHE[:20]]
        print(f"hn month -{m}: +{commit(group, HN_PER_MONTH)} (total {len(cards)})", flush=True)
    since = (now - timedelta(days=730)).strftime("%Y-%m-%d")
    for q in GH_QUERIES:
        for page in (1, 2):
            print(f"github {q!r} p{page}: +{commit([call('github', f'{q} created:>{since}', 100, {'page': page, 'sort': 'stars'})], 45)}", flush=True)
    proc.terminate()

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(c.model_dump_json() + "\n" for c in cards))
    by = collections.Counter(c.source for c in cards)
    print(json.dumps({"total": len(cards), "new_this_run": len(cards) - before, "by_source": by,
                      "by_kind": collections.Counter(c.kind for c in cards),
                      "months": len({(c.published_at or "")[:7] for c in cards if c.published_at}),
                      "niches": collections.Counter(t for c in cards for t in c.niche_tags).most_common(),
                      "errors": errors, "bytes": OUT.stat().st_size}, default=dict, indent=1))


if __name__ == "__main__":
    main()
