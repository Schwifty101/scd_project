"""psycopg connection per unit of work (ponytail: no pool; add psycopg_pool if connect time shows up) + numbered-SQL migration runner."""
import os
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


@contextmanager
def db():
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as c:  # commits on exit, rolls back on error
        yield c


def wait_for_db(tries: int = 60, delay: float = 2.0):
    """Postgres may start after the gateway in k8s; retry instead of crash-looping."""
    for i in range(tries):
        try:
            with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3):
                return
        except psycopg.OperationalError:
            if i == tries - 1:
                raise
            time.sleep(delay)


def migrate():
    wait_for_db()
    files = sorted((Path(__file__).parent / "migrations").glob("*.sql"))
    with db() as c:
        c.execute("SELECT pg_advisory_xact_lock(4242)")  # replicas starting together
        c.execute("CREATE TABLE IF NOT EXISTS schema_migrations(name text PRIMARY KEY)")
        done = {r["name"] for r in c.execute("SELECT name FROM schema_migrations")}
        for f in files:
            if f.name not in done:
                c.execute(f.read_text())
                c.execute("INSERT INTO schema_migrations VALUES (%s)", (f.name,))
