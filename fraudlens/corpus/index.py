"""Load the regulatory corpus into Postgres (Task 3.3).

    python -m fraudlens.corpus.index                 # corpus/sources/manifest.yaml -> database_url
    python -m fraudlens.corpus.index --manifest tests/fixtures/corpus/manifest.yaml

Idempotent: documents and clauses are upserted, clauses a document no longer produces are
deleted, and a clause is re-embedded only when its heading or text changed.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import psycopg

from fraudlens import db
from fraudlens.config import get_settings
from fraudlens.corpus.chunker import Clause, chunk_document
from fraudlens.corpus.manifest import DEFAULT_MANIFEST, SourceDoc, load_manifest
from fraudlens.corpus.search import Embedder, get_embedder, to_pgvector

BATCH = 64
LABELS = {"S": "Section", "R": "Rule", "P": "Paragraph", "INR": "Interpretive Note"}


def heading(clause: Clause) -> str:
    """Search label: doc id, the clause number in words people type, and its section path.

    `R8(2)` -> "Rule 8(2)"; `INR20.3` -> "Interpretive Note 20.3 Recommendation 20";
    FATF `R20` -> "Recommendation 20".
    """
    no = clause.clause_no.split("-")[0]
    m = re.match(r"^(INR|S|R|P)(.+)$", no)
    words = no
    if m:
        prefix, rest = m.groups()
        label = LABELS[prefix]
        if clause.doc_id.startswith("FATF") and prefix == "R":
            label = "Recommendation"
        words = f"{label} {rest}"
        if prefix == "INR":
            words += f" Recommendation {rest.split('.')[0].replace('_', ' ')}"
    return " ".join([clause.doc_id, words, *clause.section_path])


def _upsert_doc(conn: psycopg.Connection, doc: SourceDoc) -> None:
    conn.execute(
        "INSERT INTO regulation_docs (doc_id, title, issuer, number, date, version_note, url,"
        " status) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (doc_id) DO UPDATE SET"
        " title = EXCLUDED.title, issuer = EXCLUDED.issuer, number = EXCLUDED.number,"
        " date = EXCLUDED.date, version_note = EXCLUDED.version_note, url = EXCLUDED.url,"
        " status = EXCLUDED.status",
        [doc.doc_id, doc.title, doc.issuer, doc.number, doc.date, doc.version_note, doc.url,
         doc.status],
    )


def index_corpus(conn: psycopg.Connection, manifest_path: Path | str, embedder: Embedder) -> int:
    """Index every manifest document; returns the number of clauses now in those documents."""
    docs = load_manifest(manifest_path)
    total = 0
    with conn.transaction():
        for doc in docs:
            _upsert_doc(conn, doc)
            clauses = chunk_document(doc, doc.file.read_text(encoding="utf-8"))
            existing = dict(conn.execute(
                "SELECT clause_id, heading || E'\\n' || text FROM regulation_chunks"
                " WHERE doc_id = %s", [doc.doc_id],
            ).fetchall())
            rows = [(c, heading(c)) for c in clauses]
            changed = [(c, h) for c, h in rows if existing.get(c.clause_id) != f"{h}\n{c.text}"]
            for start in range(0, len(changed), BATCH):
                batch = changed[start:start + BATCH]
                vectors = embedder.embed([f"{h}\n{c.text}" for c, h in batch])
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO regulation_chunks (clause_id, doc_id, section_path,"
                        " clause_no, heading, text, status, embedding)"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)"
                        " ON CONFLICT (clause_id) DO UPDATE SET doc_id = EXCLUDED.doc_id,"
                        " section_path = EXCLUDED.section_path, clause_no = EXCLUDED.clause_no,"
                        " heading = EXCLUDED.heading, text = EXCLUDED.text,"
                        " status = EXCLUDED.status, embedding = EXCLUDED.embedding",
                        [(c.clause_id, c.doc_id, c.section_path, c.clause_no, h, c.text,
                          c.status, to_pgvector(v)) for (c, h), v in zip(batch, vectors,
                                                                          strict=True)],
                    )
            # Status can change without text changing (a document gets withdrawn).
            conn.execute("UPDATE regulation_chunks SET status = %s WHERE doc_id = %s",
                         [doc.status, doc.doc_id])
            conn.execute(
                "DELETE FROM regulation_chunks WHERE doc_id = %s AND NOT clause_id = ANY(%s)",
                [doc.doc_id, [c.clause_id for c in clauses]],
            )
            total += len(clauses)
            print(f"{doc.doc_id}: {len(clauses)} clauses ({len(changed)} embedded)")
    return total


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m fraudlens.corpus.index")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    settings = get_settings()
    with db.connect(settings.database_url, autocommit=True) as conn:
        total = index_corpus(conn, args.manifest, get_embedder(settings))
    print(f"indexed {total} clauses")


if __name__ == "__main__":
    main()
