"""CronJob entry: python -m src.cli --source hn|github|yc [--query ..] [--limit n]. Exit 0 unless every scout failed."""
import argparse
import json
import sys

from .scout import DEFAULT_QUERIES, scout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="hn|github|yc|reddit|producthunt, comma-separated")
    ap.add_argument("--query")
    ap.add_argument("--limit", type=int, default=50)
    a = ap.parse_args(argv)
    results = [scout(s, q, a.limit) for s in a.source.split(",")
               for q in ([a.query] if a.query is not None else DEFAULT_QUERIES[s])]
    for r in results:
        print(json.dumps(r))
    return 0 if any(r["error"] is None for r in results) else 1  # partial success = 0


if __name__ == "__main__":
    sys.exit(main())
