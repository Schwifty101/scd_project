CREATE TABLE users(id text PRIMARY KEY, email text UNIQUE NOT NULL, hash text NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE profiles(user_id text PRIMARY KEY REFERENCES users(id), skills jsonb NOT NULL DEFAULT '[]', hours_per_week real NOT NULL DEFAULT 10,
  weeks_available real NOT NULL DEFAULT 12, team_size int NOT NULL DEFAULT 1, compute text NOT NULL DEFAULT 'laptop',
  goal text NOT NULL DEFAULT 'portfolio', interests jsonb NOT NULL DEFAULT '[]');
CREATE TABLE ideas(id text PRIMARY KEY, user_id text NOT NULL REFERENCES users(id), title text NOT NULL,
  source text NOT NULL CHECK (source IN ('own','generated')), created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE idea_versions(idea_id text NOT NULL REFERENCES ideas(id) ON DELETE CASCADE, version int NOT NULL, text text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(idea_id, version));
-- version_id = '<idea_id>:<version>'
CREATE TABLE verdicts(id text PRIMARY KEY, version_id text NOT NULL, run_id text NOT NULL, verdict text NOT NULL, score real, confidence real,
  stability text, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(version_id, run_id));
CREATE TABLE dimension_scores(verdict_id text NOT NULL REFERENCES verdicts(id) ON DELETE CASCADE, dimension text NOT NULL, score real,
  conf real, evidence jsonb, PRIMARY KEY(verdict_id, dimension));
CREATE TABLE approvals(run_id text NOT NULL, action text, decision text NOT NULL, ts timestamptz NOT NULL DEFAULT now());
CREATE TABLE traces_index(run_id text PRIMARY KEY, cost real, latency real, status text);
CREATE TABLE conversations(idea_id text PRIMARY KEY, turns jsonb NOT NULL DEFAULT '[]');
CREATE TABLE runs(run_id text PRIMARY KEY, user_id text, type text, status text NOT NULL DEFAULT 'running', idea_id text,
  created_at timestamptz NOT NULL DEFAULT now(), result jsonb);
CREATE INDEX ON ideas(user_id);
