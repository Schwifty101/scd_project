# 0004 Trace storage: append-only JSONL per run

Status: accepted

## Context
M13 must store every agent step (tool/LLM/decision) so runs can be inspected, costed and replayed. Volume is course-scale (hundreds of runs, tens of steps each).

## Decision
`POST /trace` appends one JSON line to `TRACE_DIR/<run_id>.jsonl`. An in-memory index (rebuilt by scanning the directory at startup) serves `/runs`, `/runs/{id}/cost` and `/metrics`; metrics are derived from records on request, so there are no counters to keep in sync.

## Why
- Zero extra infrastructure, no DB schema or migrations; files are greppable and diffable.
- Replay reads the same file (`python -m src.replay <run_id>`), so a run is reproducible from one artifact; fixtures are just copied files.
- Emitters already print the same JSON to stdout, so logs and the store agree.

## Consequences
- Memory grows with total records and startup reloads everything. Fine below ~1e5 records; beyond that move the index to SQLite/Postgres (same record shape).
- Single replica only (file append + in-memory state); the k8s Deployment must keep `replicas: 1` and mount a PVC (or accept loss on restart; stdout copy remains).
- No retention policy; delete old files manually.
