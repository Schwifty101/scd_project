from psycopg.types.json import Jsonb


def upsert_run(c, run_id, user_id, type_, idea_id):
    c.execute("INSERT INTO runs(run_id,user_id,type,idea_id) VALUES (%s,%s,%s,%s) ON CONFLICT (run_id) DO UPDATE "
              "SET user_id=EXCLUDED.user_id,type=EXCLUDED.type,idea_id=EXCLUDED.idea_id", (run_id, user_id, type_, idea_id))


def get_run(c, run_id):
    return c.execute("SELECT * FROM runs WHERE run_id=%s", (run_id,)).fetchone()


def finish_run(c, run_id, type_, idea_id, result):
    c.execute("INSERT INTO runs(run_id,type,idea_id,status,result) VALUES (%s,%s,%s,'done',%s) ON CONFLICT (run_id) DO UPDATE "
              "SET status='done',result=EXCLUDED.result,idea_id=coalesce(runs.idea_id,EXCLUDED.idea_id)", (run_id, type_, idea_id or None, Jsonb(result)))


def add_approval(c, run_id, action, decision):
    c.execute("INSERT INTO approvals(run_id,action,decision) VALUES (%s,%s,%s)", (run_id, action, decision))


def append_turn(c, idea_id, turn):
    c.execute("INSERT INTO conversations(idea_id,turns) VALUES (%s,%s) ON CONFLICT (idea_id) DO UPDATE "
              "SET turns=conversations.turns||EXCLUDED.turns", (idea_id, Jsonb([turn])))


def upsert_trace(c, run_id, cost, latency, status):
    c.execute("INSERT INTO traces_index VALUES (%s,%s,%s,%s) ON CONFLICT (run_id) DO UPDATE SET cost=EXCLUDED.cost,latency=EXCLUDED.latency,status=EXCLUDED.status",
              (run_id, cost, latency, status))
