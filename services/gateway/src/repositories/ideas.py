import uuid

from psycopg.types.json import Jsonb


def create_idea(c, uid, title, source="own"):
    iid = uuid.uuid4().hex
    c.execute("INSERT INTO ideas(id,user_id,title,source) VALUES (%s,%s,%s,%s)", (iid, uid, title[:200], source))
    return iid


def delete_idea(c, iid):
    c.execute("DELETE FROM ideas WHERE id=%s", (iid,))


def get_idea(c, iid, uid):
    return c.execute("SELECT * FROM ideas WHERE id=%s AND user_id=%s", (iid, uid)).fetchone()


def add_version(c, iid, version, text):
    c.execute("INSERT INTO idea_versions(idea_id,version,text) VALUES (%s,%s,%s) ON CONFLICT (idea_id,version) DO UPDATE SET text=EXCLUDED.text",
              (iid, version, text))


def version_text(c, iid, version):
    r = c.execute("SELECT text FROM idea_versions WHERE idea_id=%s AND version=%s", (iid, version)).fetchone()
    return r["text"] if r else ""


def max_version(c, iid):
    return c.execute("SELECT coalesce(max(version),0) AS m FROM idea_versions WHERE idea_id=%s", (iid,)).fetchone()["m"]


def save_verdict(c, iid, version, run_id, v: dict):
    """Idempotent per (version, run). v = Verdict dict (+ optional evidence list)."""
    vid_ver = f"{iid}:{version}"
    row = c.execute(
        "INSERT INTO verdicts(id,version_id,run_id,verdict,score,confidence,stability,payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (version_id,run_id) DO UPDATE SET verdict=EXCLUDED.verdict,score=EXCLUDED.score,confidence=EXCLUDED.confidence,"
        "stability=EXCLUDED.stability,payload=EXCLUDED.payload RETURNING id",
        (uuid.uuid4().hex, vid_ver, run_id, v.get("verdict", "INSUFFICIENT_EVIDENCE"), v.get("score"), v.get("confidence"),
         v.get("stability"), Jsonb(v)),
    ).fetchone()
    vid = row["id"]
    c.execute("DELETE FROM dimension_scores WHERE verdict_id=%s", (vid,))
    for s in v.get("scores") or []:
        ev = {k: s.get(k) for k in ("evidence_ids", "reason", "features", "rubric_version", "abstained")}
        c.execute("INSERT INTO dimension_scores VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                  (vid, s.get("dimension"), s.get("score"), s.get("confidence"), Jsonb(ev)))
    return vid


def list_ideas(c, uid):
    return c.execute(
        "SELECT i.id,i.title,i.source,i.created_at,(SELECT max(version) FROM idea_versions v WHERE v.idea_id=i.id) AS versions,"
        " lv.verdict,lv.score,lv.confidence,lv.stability FROM ideas i LEFT JOIN LATERAL ("
        "  SELECT verdict,score,confidence,stability FROM verdicts WHERE version_id LIKE i.id||':%%' ORDER BY created_at DESC LIMIT 1) lv ON true "
        "WHERE i.user_id=%s ORDER BY i.created_at DESC", (uid,)).fetchall()


def versions(c, iid):
    return c.execute(
        "SELECT v.version,v.text,v.created_at,lv.verdict AS verdict_label,lv.payload AS verdict FROM idea_versions v LEFT JOIN LATERAL ("
        " SELECT verdict,payload FROM verdicts WHERE version_id=v.idea_id||':'||v.version ORDER BY created_at DESC LIMIT 1) lv ON true "
        "WHERE v.idea_id=%s ORDER BY v.version", (iid,)).fetchall()


def latest_verdict(c, iid):
    r = c.execute("SELECT payload,run_id FROM verdicts WHERE version_id LIKE %s ORDER BY created_at DESC LIMIT 1", (iid + ":%",)).fetchone()
    return r
