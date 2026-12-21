import datetime as dt
from pathlib import Path

import pytest

from fraudlens.corpus.chunker import MAX_CHARS, chunk_document
from fraudlens.corpus.manifest import DEFAULT_MANIFEST, SourceDoc, load_manifest

FIXTURES = Path(__file__).parent / "fixtures" / "corpus"


def _doc(doc_id: str, profile: str, status: str = "current") -> SourceDoc:
    return SourceDoc(
        doc_id=doc_id, title=doc_id, issuer="test", number="1", date=dt.date(2025, 1, 1),
        version_note="fixture", url="https://example.org", status=status,
        file=FIXTURES / "unused.txt", profile=profile,
    )


def _chunk(doc_id: str, profile: str, fixture: str, status: str = "current"):
    text = (FIXTURES / fixture).read_text(encoding="utf-8")
    return {c.clause_id: c for c in chunk_document(_doc(doc_id, profile, status), text)}


def test_pml_rule_8_2_clause_id():
    clauses = _chunk("PMLR2005", "rules", "pmlr_rule8.txt")
    rule = clauses["PMLR2005:R8(2)"]
    assert "promptly" in rule.text
    assert rule.clause_no == "R8(2)"
    assert rule.doc_id == "PMLR2005"
    assert any("Furnishing of information" in part for part in rule.section_path)
    assert {"PMLR2005:R8(1)", "PMLR2005:R8(3)", "PMLR2005:R8(6)"} <= clauses.keys()
    # Rule 9 starts the next rule; it is not swallowed into 8(6).
    assert "Client Due Diligence" not in clauses["PMLR2005:R8(6)"].text


def test_rbi_direction_paragraph_ids():
    kyc = _chunk("RBI-KYC-CB-2025", "rbi_direction", "rbi_kyc_para67_69.txt")
    assert {"RBI-KYC-CB-2025:P67", "RBI-KYC-CB-2025:P68(3)", "RBI-KYC-CB-2025:P69"} <= kyc.keys()
    assert "seven calendar days" in kyc["RBI-KYC-CB-2025:P68(3)"].text
    # The inline footnote marker in "68. 6Highly ..." is not part of the paragraph number/text.
    assert "6Highly" not in kyc["RBI-KYC-CB-2025:P68(1)"].text

    frm = _chunk("RBI-FRM-2024", "rbi_direction", "rbi_frm_ch3.txt")
    p311 = frm["RBI-FRM-2024:P3.1.1"]
    assert p311.text.startswith("Banks shall have a framework for Early Warning Signals")
    # "3.1 Governance Structure" is a heading, not a clause; it lands in the section path.
    assert "RBI-FRM-2024:P3.1" not in frm
    assert any("Governance Structure" in part for part in p311.section_path)


def test_fatf_recommendation_20():
    clauses = _chunk("FATF-RECS", "fatf", "fatf_r19_r22.txt")
    r20 = clauses["FATF-RECS:R20"]
    assert "report promptly its suspicions" in r20.text
    assert "REPORTING OF SUSPICIOUS TRANSACTIONS" in r20.section_path
    note = clauses["FATF-RECS:INR20.3"]
    assert "attempted transactions" in note.text
    assert "THE FATF RECOMMENDATIONS" not in r20.text + note.text  # page headers dropped
    assert {"FATF-RECS:R19", "FATF-RECS:R21", "FATF-RECS:INR20.1"} <= clauses.keys()


def test_withdrawn_status_carried_to_clauses():
    clauses = _chunk("RBI-KYC-MD-2016", "rbi_direction", "rbi_kyc_para67_69.txt", "withdrawn")
    assert clauses and all(c.status == "withdrawn" for c in clauses.values())


def test_long_clause_split_with_suffixes():
    items = "\n".join(f"({chr(97 + i)}) " + "word " * 60 + ";" for i in range(12))
    text = f"5. Definitions:\n{items}\n6. Next paragraph.\n"
    clauses = chunk_document(_doc("X", "rbi_direction"), text)
    ids = [c.clause_id for c in clauses]
    assert ids[0] == "X:P5-a" and "X:P5-b" in ids and ids[-1] == "X:P6"
    assert all(len(c.text) <= MAX_CHARS for c in clauses)
    rejoined = " ".join(c.text for c in clauses if c.clause_no.startswith("P5"))
    assert rejoined.count("word") == 12 * 60  # nothing lost in the split


@pytest.fixture(scope="module")
def corpus():
    return {doc.doc_id: chunk_document(doc, doc.file.read_text(encoding="utf-8"))
            for doc in load_manifest(DEFAULT_MANIFEST)}


def test_no_empty_or_duplicate_clause_ids(corpus):
    for doc_id, clauses in corpus.items():
        assert len(clauses) >= 5, f"{doc_id}: only {len(clauses)} clauses"
        ids = [c.clause_id for c in clauses]
        assert len(ids) == len(set(ids)), f"{doc_id}: duplicate clause ids"
        for c in clauses:
            assert c.text.strip(), f"{c.clause_id} is empty"
            assert len(c.text) <= MAX_CHARS, f"{c.clause_id} is {len(c.text)} chars"
            assert c.clause_id == f"{doc_id}:{c.clause_no}"


def test_real_corpus_key_clauses(corpus):
    ids = {c.clause_id: c for clauses in corpus.values() for c in clauses}
    assert "promptly" in ids["PMLR2005:R8(2)"].text
    assert "PMLA2002:S12(1)" in ids
    assert "FATF-RECS:R20" in ids
    assert any(k.startswith("RBI-KYC-CB-2025:P68(") for k in ids)
    assert any(k.startswith("RBI-MULE-CB-2026:P4") for k in ids)
    # FRM's appendix (a numbered table of repealed circulars) must not shadow body paragraphs.
    assert "Early Warning Signals" in ids["RBI-FRM-2024:P3.1.1"].text
    body = [c for c in corpus["RBI-FRM-2024"] if not c.clause_no.startswith("PAppendix")]
    assert not any(c.text.startswith(("DBS.", "DOS.")) for c in body)
    # The 2026 fraud directions: the numbered footnotes at the end are not paragraphs.
    frm26 = {c.clause_no: c.text for c in corpus["RBI-FRM-CB-2026"]}
    assert "shall be called" in frm26["P1"]
    assert "stand repealed" in frm26["P67"]
    assert "Bharatiya Nagarik" not in frm26["P70"]
    assert not any("Refer to the judgement" in text for text in frm26.values())
    # Amended sections printed as "1[12. ..." and titles like "54. Certain officers ..." parse.
    expected = {"PMLA2002:S12AA(1)", "PMLA2002:S46(1)", "PMLA2002:S54-a", "PMLA2002:S75(1)"}
    assert expected <= ids.keys()
