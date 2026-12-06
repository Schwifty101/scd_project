import uuid

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

FIELDS = ["skills", "hours_per_week", "weeks_available", "team_size", "compute", "goal", "interests"]


def create(c, email, pw_hash):
    uid = uuid.uuid4().hex
    try:
        with c.transaction():
            c.execute("INSERT INTO users(id,email,hash) VALUES (%s,%s,%s)", (uid, email, pw_hash))
    except UniqueViolation:
        return None
    return uid


def by_email(c, email):
    return c.execute("SELECT * FROM users WHERE email=%s", (email,)).fetchone()


def get_profile(c, uid):
    return c.execute("SELECT * FROM profiles WHERE user_id=%s", (uid,)).fetchone()


def save_profile(c, uid, p: dict):
    vals = [Jsonb(p[f]) if f in ("skills", "interests") else p[f] for f in FIELDS]
    c.execute(
        f"INSERT INTO profiles(user_id,{','.join(FIELDS)}) VALUES (%s,{','.join(['%s'] * len(FIELDS))}) "
        f"ON CONFLICT (user_id) DO UPDATE SET {','.join(f'{f}=EXCLUDED.{f}' for f in FIELDS)}",
        [uid, *vals],
    )
