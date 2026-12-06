"""POST data/cards_snapshot.jsonl into KB /ingest (KB_URL). Usage: python jobs/ingestion/load_snapshot.py [path]"""
import sys
from pathlib import Path

from idea_common import svc
from idea_common.schemas import Card

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "data" / "cards_snapshot.jsonl"
cards = [Card.model_validate_json(l).model_dump() for l in path.read_text().splitlines() if l.strip()]
added = dupes = 0
for i in range(0, len(cards), 200):
    r = svc.post("KB_URL", "/ingest", {"cards": cards[i:i + 200]}, timeout=120)
    added += r.get("added", 0); dupes += r.get("dropped_dupes", 0)
print(f"loaded {len(cards)} cards: added={added} dropped_dupes={dupes}")
