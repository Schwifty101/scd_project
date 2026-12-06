CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE kb_cards (
    seq BIGSERIAL,
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    problem TEXT NOT NULL DEFAULT '',
    customer TEXT NOT NULL DEFAULT '',
    niche_tags TEXT[] NOT NULL DEFAULT '{}',
    stage TEXT NOT NULL DEFAULT 'unknown',
    funding_usd DOUBLE PRECISION,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    norm_url TEXT NOT NULL UNIQUE,
    content_hash TEXT NOT NULL UNIQUE,
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'product'
);
CREATE INDEX kb_cards_source ON kb_cards (source);
CREATE INDEX kb_cards_tags ON kb_cards USING GIN (niche_tags);

-- every (source,url) that pointed at a card, incl. duplicates folded into it
CREATE TABLE kb_card_sources (
    card_id TEXT NOT NULL REFERENCES kb_cards(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    url TEXT NOT NULL,
    PRIMARY KEY (card_id, source, url)
);

CREATE TABLE kb_chunks (
    chunk_id TEXT PRIMARY KEY,           -- "<card_id>#c<n>"
    card_id TEXT NOT NULL REFERENCES kb_cards(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    embedding vector(256) NOT NULL,
    date TEXT,
    tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', text)) STORED
);
CREATE INDEX kb_chunks_tsv ON kb_chunks USING GIN (tsv);
CREATE INDEX kb_chunks_card ON kb_chunks (card_id);
CREATE INDEX kb_chunks_emb ON kb_chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE kb_niches (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    size INT NOT NULL DEFAULT 0,
    trend_slope DOUBLE PRECISION NOT NULL DEFAULT 0,
    label TEXT NOT NULL DEFAULT 'flat',
    top_terms JSONB NOT NULL DEFAULT '[]',
    monthly JSONB NOT NULL DEFAULT '[]',
    gaps JSONB NOT NULL DEFAULT '[]'
);

CREATE TABLE kb_niche_stats (
    niche_id TEXT NOT NULL REFERENCES kb_niches(id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    launches INT NOT NULL DEFAULT 0,
    mentions INT NOT NULL DEFAULT 0,
    PRIMARY KEY (niche_id, month)
);

CREATE TABLE kb_ingestion_runs (
    run_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    added INT NOT NULL,
    dropped INT NOT NULL,
    ts TIMESTAMPTZ NOT NULL DEFAULT now()
);
