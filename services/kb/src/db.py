"""Postgres access + tiny numbered-SQL migration runner. One short-lived connection per call."""
from __future__ import annotations

import os
import pathlib

import psycopg
from psycopg.rows import dict_row

MIGRATIONS = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=False)


def migrate() -> list[str]:
    """Apply migrations/NNN_*.sql not yet recorded in kb_migrations. Returns applied names."""
    applied = []
    with connect() as c:
        c.execute("SELECT pg_advisory_xact_lock(7106)")  # serialise concurrent replicas
        c.execute("CREATE TABLE IF NOT EXISTS kb_migrations (name TEXT PRIMARY KEY)")
        done = {r["name"] for r in c.execute("SELECT name FROM kb_migrations")}
        files = sorted(MIGRATIONS.glob("*.sql"))
        if not files:  # e.g. image built without the sql files: fail loudly, never "succeed" with an empty schema
            raise RuntimeError(f"no migrations found in {MIGRATIONS}")
        for f in files:
            if f.name not in done:
                c.execute(f.read_text())
                c.execute("INSERT INTO kb_migrations VALUES (%s)", (f.name,))
                applied.append(f.name)
    return applied


def ok() -> bool:
    try:
        with connect() as c:
            c.execute("SELECT 1 FROM kb_migrations LIMIT 1")
        return True
    except Exception:  # noqa: BLE001
        try:
            migrate()  # DB came up after the pod did
            return True
        except Exception:  # noqa: BLE001
            return False
