from pathlib import Path

import pytest
from pydantic import ValidationError

from fraudlens.corpus.citations import Citation, check_citations, normalise_quote
from fraudlens.corpus.index import index_corpus
from fraudlens.corpus.search import FakeEmbedder

FIXTURE_MANIFEST = Path(__file__).parent / "fixtures" / "corpus" / "manifest.yaml"
R8_2 = "PMLR2005:R8(2)"


def cite(clause_id: str, quote: str) -> Citation:
    return Citation(clause_id=clause_id, quote=quote, supports="test")


@pytest.fixture
def indexed(conn):
    index_corpus(conn, FIXTURE_MANIFEST, FakeEmbedder())
    return conn


# --- no database -------------------------------------------------------------------------

def test_normalise_quote():
    assert normalise_quote("  “promptly”\n in   writing ") == '"promptly" in writing'
    assert normalise_quote("Money-\nlaundering") == "Money-laundering"
    assert normalise_quote("the bank’s policy – ‘KYC’") == "the bank's policy - 'KYC'"
    # PDF footnote markers glued to a word are dropped on both sides
    assert normalise_quote("any other means the bank7 may place") == \
        "any other means the bank may place"
    assert normalise_quote("the account holder12, as the case") == "the account holder, as the case"
    # ids and short tokens keep their digits
    assert normalise_quote("under s12 and P68 of Rule 8(2)") == "under s12 and P68 of Rule 8(2)"
    assert normalise_quote("Form 10 within 7 days") == "Form 10 within 7 days"


def test_quote_limited_to_300_chars():
    with pytest.raises(ValidationError):
        cite(R8_2, "x" * 301)
    with pytest.raises(ValidationError):
        cite(R8_2, "  ")


def test_quote_too_short_to_prove_anything_rejected():
    """'the' is in almost every clause, so a quote must be long enough to mean something."""
    with pytest.raises(ValidationError):
        cite(R8_2, "the")
    cite(R8_2, "promptly to the Director")


# --- database ----------------------------------------------------------------------------

def test_valid_citation_passes(indexed):
    quote = ("on being satisfied that the transaction is suspicious, "
             "furnish the information promptly")
    assert check_citations(indexed, [cite(R8_2, quote)]) == []


def test_unknown_clause(indexed):
    errors = check_citations(indexed, [cite("PMLR2005:R99(1)", "furnish the information promptly"),
                                       cite("KYCDIR2025:S12", "ongoing due diligence")])
    assert [(e.index, e.clause_id, e.kind) for e in errors] == [
        (0, "PMLR2005:R99(1)", "unknown_clause"),
        (1, "KYCDIR2025:S12", "unknown_clause"),
    ]


def test_withdrawn_2016_md_rejected(indexed):
    quote = "REs shall not put any restriction on operations in the accounts"
    (clause_id,) = indexed.execute(
        "SELECT clause_id FROM regulation_chunks WHERE doc_id = 'RBI-KYC-MD-2016' "
        "AND text LIKE '%%restriction on operations%%'").fetchone()
    errors = check_citations(indexed, [cite(clause_id, quote)])
    assert [(e.index, e.clause_id, e.kind) for e in errors] == [(0, clause_id, "withdrawn")]


def test_paraphrased_quote_rejected(indexed):
    errors = check_citations(indexed, [
        cite(R8_2, "furnish the information promptly"),  # verbatim: fine
        cite(R8_2, "must report suspicious transactions within 7 working days"),
        cite(R8_2, "furnish the information quickly"),
    ])
    assert [(e.index, e.kind) for e in errors] == [(1, "quote_not_found"),
                                                   (2, "quote_not_found")]


def test_whitespace_differences_tolerated(indexed):
    # The clause text has a line break after "the"; the quote has extra spaces and curly quotes.
    quote = "on being satisfied that the\n   transaction is   suspicious"
    assert check_citations(indexed, [cite(R8_2, quote)]) == []


def test_quote_from_another_clause_rejected(indexed):
    # Real text, but from Rule 8(3), cited as 8(2).
    quote = "every quarter to the Director by the 15th day of the month succeeding the quarter"
    errors = check_citations(indexed, [cite(R8_2, quote)])
    assert [e.kind for e in errors] == ["quote_not_found"]


def test_split_clause_cited_by_base_id(indexed):
    indexed.execute("INSERT INTO regulation_chunks (clause_id, doc_id, section_path, clause_no,"
                    " heading, text, status, embedding) SELECT 'PMLR2005:R99(1)-' || s, doc_id,"
                    " '{}', 'R99(1)-' || s, '', t, status, embedding FROM regulation_chunks,"
                    " (VALUES ('a', 'first half of the rule'),"
                    " ('b', 'second half of the rule')) v(s, t)"
                    " WHERE clause_id = %s", [R8_2])
    ok = check_citations(indexed, [cite("PMLR2005:R99(1)", "second half of the rule"),
                                   cite("PMLR2005:R99(1)-a", "first half of the rule")])
    assert ok == []
    bad = check_citations(indexed, [cite("PMLR2005:R99(1)-a", "second half of the rule")])
    assert [e.kind for e in bad] == ["quote_not_found"]


def test_clause_with_more_than_26_parts_joins_in_order(indexed):
    """Parts run a..z, aa, ab: alphabetical order would put -aa before -b (FATF glossary: 39)."""
    parts = [chr(ord("a") + i) for i in range(26)] + ["aa"]
    rows = [(s, f"part {s} ends here.") for s in parts]
    rows[0] = ("a", "the first part runs on")
    rows[1] = ("b", "into the second part here.")
    for suffix, text in rows:
        indexed.execute(
            "INSERT INTO regulation_chunks (clause_id, doc_id, section_path, clause_no, heading,"
            " text, status, embedding) SELECT 'PMLR2005:R98-' || %s, doc_id, '{}', 'R98', '',"
            " %s, status, embedding FROM regulation_chunks WHERE clause_id = %s",
            [suffix, text, R8_2])
    quote = "the first part runs on into the second part"
    assert check_citations(indexed, [cite("PMLR2005:R98", quote)]) == []


def test_empty_list(indexed):
    assert check_citations(indexed, []) == []
