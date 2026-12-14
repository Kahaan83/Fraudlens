import json
import os
from pathlib import Path

import numpy as np
import pytest

from fraudlens.corpus.index import index_corpus
from fraudlens.corpus.search import FakeEmbedder, clause_refs, get_embedder, search

FIXTURE_MANIFEST = Path(__file__).parent / "fixtures" / "corpus" / "manifest.yaml"


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def indexed(conn, embedder):
    index_corpus(conn, FIXTURE_MANIFEST, embedder)
    return conn


# --- no database -------------------------------------------------------------------------

def test_fake_embedder_deterministic(embedder):
    a = embedder.embed(["promptly to the Director", "debit hold"])
    b = FakeEmbedder().embed(["promptly to the Director", "debit hold"])
    assert a.shape == (2, 384) and a.dtype == np.float32
    assert np.array_equal(a, b)
    assert np.allclose(np.linalg.norm(a, axis=1), 1.0, atol=1e-5)
    assert not np.allclose(a[0], a[1])


def test_get_embedder_by_setting(fixture_settings):
    fake = get_embedder(fixture_settings.model_copy(update={"embedder": "fake"}))
    assert isinstance(fake, FakeEmbedder)
    real = get_embedder(fixture_settings.model_copy(update={"embedder": "fastembed"}))
    assert real.dim == 384  # constructing it downloads nothing: the model loads on first use


def test_clause_refs_parse_common_forms():
    import re

    def matches(query: str, heading: str) -> bool:
        # Postgres ARE \\m (word start) is \\b in Python; the rest of the pattern is shared.
        return any(re.search(p.replace("\\m", "\\b"), heading) for p in clause_refs(query))

    assert matches("Rule 8(2) STR timing", "PMLR2005 Rule 8(2) Furnishing of information")
    assert not matches("Rule 8(2) STR timing", "PMLR2005 Rule 8(5) Furnishing of information")
    assert matches("rule 8", "PMLR2005 Rule 8(5) Furnishing")
    assert not matches("rule 8", "PMLR2005 Rule 80(1) x")
    assert matches("para 68 (3) debit hold", "RBI-KYC-CB-2025 Paragraph 68(3) Chapter X")
    assert matches("Recommendation 20", "FATF-RECS Recommendation 20 REPORTING")
    assert matches("section 12aa", "PMLA2002 Section 12AA(1) Chapter IV")
    assert clause_refs("suspicious transaction timing") == []


# --- database ----------------------------------------------------------------------------

def test_exact_rule_query_ranks_clause_first(indexed, embedder):
    hits = search(indexed, "Rule 8(2) STR timing", embedder=embedder)
    assert hits[0].clause_id == "PMLR2005:R8(2)"
    assert "promptly" in hits[0].text
    rule8 = search(indexed, "rule 8", k=8, embedder=embedder)
    assert [h.clause_id for h in rule8[:6]] == [f"PMLR2005:R8({i})" for i in range(1, 7)]
    assert hits[0].title.startswith("The Prevention of Money-laundering")
    assert hits[0].status == "current" and hits[0].score > 0


def test_withdrawn_excluded_by_default(indexed, embedder):
    query = "editable electronic utilities to file CTR STR reporting format guide"
    hits = search(indexed, query, k=8, embedder=embedder)
    assert hits and all(h.status == "current" for h in hits)
    assert not any(h.doc_id == "RBI-KYC-MD-2016" for h in hits)
    with_old = search(indexed, query, k=8, include_withdrawn=True, embedder=embedder)
    old = [h for h in with_old if h.doc_id == "RBI-KYC-MD-2016"]
    assert old and all(h.status == "withdrawn" for h in old)


def test_k_clamped_to_8(indexed, embedder):
    assert len(search(indexed, "suspicious transaction", k=50, embedder=embedder)) == 8
    assert len(search(indexed, "suspicious transaction", k=0, embedder=embedder)) == 1


def test_doc_filter(indexed, embedder):
    hits = search(indexed, "suspicious transaction", k=8, doc_filter=["FATF-RECS"],
                  embedder=embedder)
    assert hits and {h.doc_id for h in hits} == {"FATF-RECS"}


def test_index_is_idempotent(conn, embedder):
    first = index_corpus(conn, FIXTURE_MANIFEST, embedder)
    rows = conn.execute("SELECT clause_id, text, embedding::text FROM regulation_chunks "
                        "ORDER BY clause_id").fetchall()
    second = index_corpus(conn, FIXTURE_MANIFEST, embedder)
    assert first == second == len(rows) > 10
    assert conn.execute("SELECT clause_id, text, embedding::text FROM regulation_chunks "
                        "ORDER BY clause_id").fetchall() == rows
    assert conn.execute("SELECT count(*) FROM regulation_docs").fetchone()[0] == 4


def test_reindex_drops_clauses_no_longer_produced(conn, embedder, tmp_path):
    index_corpus(conn, FIXTURE_MANIFEST, embedder)
    conn.execute("INSERT INTO regulation_chunks (clause_id, doc_id, section_path, clause_no, "
                 "heading, text, status, embedding) SELECT 'PMLR2005:R99', doc_id, '{}', 'R99', "
                 "'', 'stale', status, embedding FROM regulation_chunks LIMIT 1")
    index_corpus(conn, FIXTURE_MANIFEST, embedder)
    assert conn.execute("SELECT count(*) FROM regulation_chunks WHERE clause_id = "
                        "'PMLR2005:R99'").fetchone()[0] == 0


def test_search_regulations_tool(fixture_settings, database_url, conn, embedder):
    from fraudlens.tools.server import build_server
    from tests.test_tool_server import call, list_tools

    index_corpus(conn, FIXTURE_MANIFEST, embedder)
    settings = fixture_settings.model_copy(update={"pseudonym_secret": "x" * 32,
                                                   "database_url": database_url})
    server = build_server(settings, embedder=embedder)
    tool = next(t for t in list_tools(server) if t.name == "search_regulations")
    assert list(tool.input_schema["properties"])[0] == "case_id"
    assert "include_withdrawn" not in tool.input_schema["properties"]
    result = call(server, "search_regulations",
                  {"case_id": 1, "query": "Rule 8(2) STR timing", "k": 3})
    hits = json.loads(result.content[0].text)
    assert len(hits) == 3 and hits[0]["clause_id"] == "PMLR2005:R8(2)"
    assert {"clause_id", "doc_id", "title", "clause_no", "text", "date", "status",
            "score"} <= hits[0].keys()


@pytest.mark.skipif(os.environ.get("RUN_FASTEMBED") != "1",
                    reason="real fastembed model: set RUN_FASTEMBED=1 (CI does; ~130 MB cached)")
def test_fastembed_ranks_by_meaning(tmp_path):
    from fraudlens.config import get_settings

    embedder = get_embedder(get_settings().model_copy(update={"embedder": "fastembed"}))
    passages = embedder.embed([
        "The principal officer shall, on being satisfied that the transaction is suspicious, "
        "furnish the information promptly to the Director.",
        "The bank shall not make payment of cheques presented beyond three months.",
    ])
    query = embedder.embed_query("when must a suspicious transaction report be filed")
    assert passages.shape == (2, 384)
    assert np.allclose(np.linalg.norm(passages, axis=1), 1.0, atol=1e-3)
    assert float(passages[0] @ query) > float(passages[1] @ query)
