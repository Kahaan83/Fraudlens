"""Embedders and hybrid regulation search (Task 3.3).

`search()` merges two rankings of `regulation_chunks` by reciprocal rank fusion (k = 60):
- vector: cosine distance between the query embedding and each clause embedding (top 20);
- full text: the query's English lexemes OR-ed together and ranked with `ts_rank_cd` against
  the clause heading (weight A: doc id, "Rule 8(2)", section titles) and text (top 20).

OR, not AND, because analysts type "Rule 8(2) STR timing" and the clause says neither "STR"
nor "timing". Common AML acronyms are expanded first (STR -> suspicious transaction report).

A query that names a clause ("Rule 8(2)", "para 68(3)", "Recommendation 20", "section 12AA")
puts the clauses whose heading carries that reference first, ahead of the fused ranking: an
OR'd keyword leg otherwise favours long clauses that repeat "rule" (Rule 8(5) over 8(2)).
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from typing import Protocol

import numpy as np
import psycopg
from pydantic import BaseModel

from fraudlens.config import Settings, get_settings

EMBED_DIM = 384
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
LEG_SIZE = 20
RRF_K = 60
MAX_K = 8

ACRONYMS = {
    "str": "suspicious transaction report",
    "strs": "suspicious transaction reports",
    "ctr": "cash transaction report",
    "kyc": "know your customer",
    "cdd": "customer due diligence",
    "edd": "enhanced due diligence",
    "pep": "politically exposed person",
    "peps": "politically exposed persons",
    "fiu": "financial intelligence unit",
    "aml": "anti money laundering",
    "ml": "money laundering",
    "tf": "terrorist financing",
    "ncrp": "national cybercrime reporting portal",
    "pmla": "prevention of money-laundering act",
    "frm": "fraud risk management",
    "ews": "early warning signals",
}


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray:
        """Unit vectors, shape (len(texts), dim), float32."""
        ...


class FakeEmbedder:
    """Deterministic hash-seeded unit vectors: no model, no download. For tests only."""

    dim = EMBED_DIM

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.empty((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "little")
            vec = np.random.default_rng(seed).standard_normal(self.dim)
            out[i] = vec / np.linalg.norm(vec)
        return out

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([text])[0]


class FastEmbedder:
    """fastembed `BAAI/bge-small-en-v1.5`. The model loads (and downloads into
    `Settings.embed_cache_dir`, unless the Docker image baked it in) on first use."""

    dim = EMBED_DIM

    def __init__(self, cache_dir: str | None = None):
        self.cache_dir = cache_dir
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(EMBED_MODEL, cache_dir=self.cache_dir)
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        """Passage embeddings (what the index stores)."""
        return np.asarray(list(self.model.passage_embed(texts)), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        """Query embedding: BGE adds its retrieval instruction for queries."""
        return np.asarray(next(iter(self.model.query_embed(text))), dtype=np.float32)


def get_embedder(settings: Settings | None = None) -> Embedder:
    settings = settings or get_settings()
    if settings.embedder == "fake":
        return FakeEmbedder()
    return _fast_embedder(str(settings.embed_cache_dir))


@lru_cache
def _fast_embedder(cache_dir: str) -> FastEmbedder:
    return FastEmbedder(cache_dir)  # one loaded model per process


def to_pgvector(vec: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in vec.tolist()) + "]"


class ClauseHit(BaseModel):
    clause_id: str
    doc_id: str
    title: str
    clause_no: str
    text: str
    date: str
    status: str
    score: float


REF = re.compile(
    r"\b(rules?|r\.|sections?|sec\.?|s\.|paragraphs?|paras?|recommendations?|rec\.?)"
    r"\s*(\d{1,3}[A-Z]{0,3}(?:\.\d{1,3})*)\s*(\(\s*\d{1,2}[A-Z]{0,2}\s*\))?",
    re.IGNORECASE,
)
REF_LABEL = {"r": "Rule", "s": "Section", "p": "Paragraph", "rec": "Recommendation"}


def clause_refs(query: str) -> list[str]:
    """Heading regexes (Postgres ARE) for clause references in a query.

    "Rule 8(2) STR timing" -> one pattern matching headings with "Rule 8(2)" (and its -a/-b
    parts, which share the heading); "Rule 8" matches Rule 8(1) .. 8(6).
    """
    out = []
    for word, number, sub in REF.findall(query):
        word = word.lower()
        key = "rec" if word.startswith("rec") else word[0]
        label = REF_LABEL[key]
        ref = number.upper() + (re.sub(r"\s+", "", sub).upper() if sub else "")
        tail = r"(\s|$)" if sub else r"(\(|\s|$)"
        out.append(r"\m" + label + " " + re.escape(ref).replace("\\ ", " ") + tail)
    return out


def expand_query(query: str) -> str:
    words = re.findall(r"[A-Za-z]+", query)
    extra = [ACRONYMS[w.lower()] for w in words if w.lower() in ACRONYMS]
    return " ".join([query, *extra])


def _or_tsquery(conn: psycopg.Connection, query: str) -> str | None:
    (lexemes,) = conn.execute(
        "SELECT tsvector_to_array(to_tsvector('english', %s))", [expand_query(query)]
    ).fetchone()
    if not lexemes:
        return None
    return " | ".join("'" + lex.replace("'", "''") + "'" for lex in lexemes)


def search(
    conn: psycopg.Connection,
    query: str,
    k: int = 5,
    doc_filter: list[str] | None = None,
    include_withdrawn: bool = False,
    *,
    embedder: Embedder | None = None,
) -> list[ClauseHit]:
    """Top-k clauses for `query` (k clamped to 1..8), current documents only by default."""
    k = max(1, min(int(k), MAX_K))
    embedder = embedder or get_embedder()
    embed_query = getattr(embedder, "embed_query", None)
    qvec = embed_query(query) if embed_query else embedder.embed([query])[0]

    where = ["TRUE"]
    params: dict = {"qvec": to_pgvector(qvec), "leg": LEG_SIZE}
    if not include_withdrawn:
        where.append("c.status = 'current'")
    if doc_filter:
        where.append("c.doc_id = ANY(%(docs)s)")
        params["docs"] = list(doc_filter)
    cond = " AND ".join(where)

    vector_ids = [r[0] for r in conn.execute(
        f"SELECT c.clause_id FROM regulation_chunks c WHERE {cond} "
        "ORDER BY c.embedding <=> %(qvec)s::vector, c.clause_id LIMIT %(leg)s",
        params,
    ).fetchall()]

    text_ids: list[str] = []
    tsq = _or_tsquery(conn, query)
    if tsq:
        text_ids = [r[0] for r in conn.execute(
            f"SELECT c.clause_id FROM regulation_chunks c, to_tsquery('simple', %(tsq)s) q "
            f"WHERE {cond} AND c.tsv @@ q "
            "ORDER BY ts_rank_cd(c.tsv, q, 1) DESC, c.clause_id LIMIT %(leg)s",
            {**params, "tsq": tsq},
        ).fetchall()]

    exact_ids: list[str] = []
    for pattern in clause_refs(query):
        exact_ids += [r[0] for r in conn.execute(
            f"SELECT c.clause_id FROM regulation_chunks c WHERE {cond} AND c.heading ~ "
            "%(ref)s ORDER BY c.clause_id LIMIT %(leg)s",
            {**params, "ref": pattern},
        ).fetchall()]

    scores: dict[str, float] = {cid: 1.0 for cid in exact_ids}  # above any fused score
    for ranking in (vector_ids, text_ids):
        for rank, clause_id in enumerate(ranking, start=1):
            scores[clause_id] = scores.get(clause_id, 0.0) + 1.0 / (RRF_K + rank)
    exact = list(dict.fromkeys(exact_ids))  # named clauses first, in document order
    rest = sorted((c for c in scores if c not in exact), key=lambda c: (-scores[c], c))
    top = (exact + rest)[:k]
    if not top:
        return []

    rows = conn.execute(
        "SELECT c.clause_id, c.doc_id, d.title, c.clause_no, c.text, d.date, c.status "
        "FROM regulation_chunks c JOIN regulation_docs d USING (doc_id) "
        "WHERE c.clause_id = ANY(%s)",
        [top],
    ).fetchall()
    by_id = {r[0]: r for r in rows}
    return [
        ClauseHit(
            clause_id=cid, doc_id=by_id[cid][1], title=by_id[cid][2], clause_no=by_id[cid][3],
            text=by_id[cid][4], date=by_id[cid][5].isoformat(), status=by_id[cid][6],
            score=round(scores[cid], 6),
        )
        for cid in top
    ]
