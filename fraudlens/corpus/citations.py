"""Citation checker (Task 3.4): every citation in a report must quote a current clause verbatim.

`check_citations(conn, citations)` returns one `CitationError` per bad citation, in order:
- `unknown_clause`: no clause has that id (and it is not the base id of a split clause);
- `withdrawn`: the clause belongs to a withdrawn document (the KYC Master Direction 2016);
- `quote_not_found`: the quote is not a substring of the clause text.

Quote and clause text are compared after normalisation only: runs of whitespace become one
space, curly quotes and apostrophes become straight ones, en/em dashes become "-", and a
hyphen at a line break joins the word ("Money-\\nlaundering"), and a footnote marker stuck to
the end of a lower-case word ("the bank7 may") is dropped. Case, wording and punctuation must
match, so a paraphrase fails.

A long clause is stored in parts (`P5-a`, `P5-b`). Citing a part checks that part; citing the
base id (`P5`) checks the parts joined in order.
"""

from __future__ import annotations

import re
from typing import Literal

import psycopg
from pydantic import BaseModel, Field, field_validator

QUOTE_MAX = 300
# Shorter quotes ("the", "shall") are in almost every clause and prove nothing.
QUOTE_MIN = 15

_CHAR_MAP = str.maketrans({
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"', "«": '"', "»": '"',
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "`": "'",
    "–": "-", "—": "-", "‐": "-", "‑": "-", "−": "-",
    "\xa0": " ", "​": "",
})


# 1-2 digits glued to a lower-case word and followed by a space or punctuation: a PDF footnote
# marker. Only after 3+ letters, so ids such as "s12" or "P68" are untouched.
_FOOTNOTE = re.compile(r"(?<=[a-z]{3})\d{1,2}(?=[\s,.;:)]|$)")


def normalise_quote(text: str) -> str:
    text = text.translate(_CHAR_MAP)
    text = re.sub(r"-[ \t]*\n\s*", "-", text)  # "Money-\nlaundering" -> "Money-laundering"
    text = _FOOTNOTE.sub("", text)  # "the bank7 may" -> "the bank may" (PDF footnote markers)
    return re.sub(r"\s+", " ", text).strip()


class Citation(BaseModel):
    clause_id: str
    quote: str = Field(min_length=QUOTE_MIN, max_length=QUOTE_MAX)
    supports: str

    @field_validator("quote")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("quote must not be blank")
        return value


class CitationError(BaseModel):
    index: int
    clause_id: str
    kind: Literal["unknown_clause", "withdrawn", "quote_not_found"]


def _clauses(conn: psycopg.Connection, ids: list[str]) -> dict[str, tuple[str, str]]:
    """clause_id -> (status, text) for exact ids and for base ids of split clauses."""
    rows = conn.execute(
        "SELECT clause_id, status, text FROM regulation_chunks "
        "WHERE clause_id = ANY(%(ids)s) "
        "OR substring(clause_id FROM '^(.*)-[a-z]+$') = ANY(%(ids)s) "
        "ORDER BY length(clause_id), clause_id",  # parts run a..z, aa, ab: not alphabetical
        {"ids": ids},
    ).fetchall()
    found: dict[str, tuple[str, str]] = {}
    parts: dict[str, list[tuple[str, str]]] = {}
    for clause_id, status, text in rows:
        if clause_id in ids:
            found[clause_id] = (status, text)
        base = re.sub(r"-[a-z]+$", "", clause_id)
        if base != clause_id and base in ids:
            parts.setdefault(base, []).append((status, text))
    for base, items in parts.items():
        if base not in found:  # a real clause with the base id wins over its namesakes' parts
            status = "withdrawn" if any(s == "withdrawn" for s, _ in items) else "current"
            found[base] = (status, "\n".join(t for _, t in items))
    return found


def check_citations(conn: psycopg.Connection, citations: list[Citation]) -> list[CitationError]:
    if not citations:
        return []
    clauses = _clauses(conn, sorted({c.clause_id for c in citations}))
    errors: list[CitationError] = []
    for index, citation in enumerate(citations):
        clause = clauses.get(citation.clause_id)
        kind = None
        if clause is None:
            kind = "unknown_clause"
        elif clause[0] == "withdrawn":
            kind = "withdrawn"
        elif normalise_quote(citation.quote) not in normalise_quote(clause[1]):
            kind = "quote_not_found"
        if kind:
            errors.append(CitationError(index=index, clause_id=citation.clause_id, kind=kind))
    return errors
