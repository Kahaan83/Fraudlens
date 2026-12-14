-- Regulatory corpus (Task 3.3). Plain Postgres 16 + pgvector (CI) and Supabase (demo).
-- Filled by `python -m fraudlens.corpus.index`; read by search_regulations and check_citations.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE regulation_docs (
    doc_id       text PRIMARY KEY,
    title        text NOT NULL,
    issuer       text NOT NULL,
    number       text NOT NULL,
    date         date NOT NULL,
    version_note text NOT NULL DEFAULT '',
    url          text NOT NULL,
    status       text NOT NULL CHECK (status IN ('current', 'withdrawn'))
);

CREATE TABLE regulation_chunks (
    clause_id    text PRIMARY KEY,
    doc_id       text NOT NULL REFERENCES regulation_docs (doc_id) ON DELETE CASCADE,
    section_path text[] NOT NULL DEFAULT '{}',
    clause_no    text NOT NULL,
    -- "PMLR2005 Rule 8(2) Furnishing of information to the Director": lets a query that names
    -- a clause ("Rule 8(2)") find it even though the clause text never says its own number.
    heading      text NOT NULL DEFAULT '',
    text         text NOT NULL,
    status       text NOT NULL CHECK (status IN ('current', 'withdrawn')),
    embedding    vector(384) NOT NULL,
    tsv          tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', heading), 'A') || to_tsvector('english', text)
    ) STORED
);

CREATE INDEX regulation_chunks_doc ON regulation_chunks (doc_id);
CREATE INDEX regulation_chunks_embedding ON regulation_chunks
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX regulation_chunks_tsv ON regulation_chunks USING gin (tsv);

-- Deny by default through Supabase's Data API, as in 0001.
ALTER TABLE regulation_docs   ENABLE ROW LEVEL SECURITY;
ALTER TABLE regulation_chunks ENABLE ROW LEVEL SECURITY;
