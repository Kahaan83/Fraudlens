import pytest

from fraudlens.corpus.manifest import DEFAULT_MANIFEST, REQUIRED_DOC_IDS, load_manifest


@pytest.fixture(scope="module")
def docs():
    return load_manifest(DEFAULT_MANIFEST)


def test_manifest_has_required_docs(docs):
    missing = REQUIRED_DOC_IDS - {d.doc_id for d in docs}
    assert not missing, f"manifest is missing {sorted(missing)}"


def test_every_file_exists_and_nonempty(docs):
    for doc in docs:
        assert doc.file.is_file(), f"{doc.doc_id}: {doc.file} missing"
        assert doc.file.suffix == ".txt", f"{doc.doc_id}: point the manifest at extracted text"
        assert len(doc.file.read_text(encoding="utf-8").strip()) > 1000, f"{doc.doc_id}: empty"


def test_kyc_md_2016_is_withdrawn(docs):
    by_id = {d.doc_id: d for d in docs}
    assert by_id["RBI-KYC-MD-2016"].status == "withdrawn"
    withdrawn = {d.doc_id for d in docs if d.status == "withdrawn"}
    assert withdrawn == {"RBI-KYC-MD-2016"}


def test_duplicate_doc_id_rejected(tmp_path):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    entry = (
        "  - {doc_id: X, title: t, issuer: i, number: n, date: 2025-01-01, version_note: v,\n"
        "     url: 'https://example.org', status: current, file: a.txt, profile: generic}\n"
    )
    path = tmp_path / "manifest.yaml"
    path.write_text("documents:\n" + entry + entry, encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_manifest(path)
