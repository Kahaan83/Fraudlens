"""Regulatory sources manifest (Task 3.1).

`corpus/sources/manifest.yaml` lists every document the agent may cite: where it came from,
which version it is, whether it is still in force, the extracted text file and the chunker
profile. Only the extracted `.txt` files are committed; the downloaded PDFs stay local and
are pinned by `pdf_sha256` so anyone can check they have the same download.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from fraudlens.config import REPO

DEFAULT_MANIFEST = REPO / "corpus" / "sources" / "manifest.yaml"

Profile = Literal["act_sections", "rules", "rbi_direction", "fatf", "generic"]

REQUIRED_DOC_IDS = frozenset({
    "PMLA2002",
    "PMLR2005",
    "RBI-KYC-CB-2025",
    "RBI-MULE-CB-2026",
    "RBI-MULE-PB-2026",
    "RBI-FRM-2024",  # withdrawn: kept so citations to it are rejected
    "RBI-FRM-CB-2026",
    # No FIU-STR-GUIDE: FIU-IND publishes no public STR guidance for banks (its FINnet
    # Reporting Format is a restricted XML spec). STR duties are cited from PMLR2005 Rules 3,
    # 7 and 8 (ruling 14 Dec 2026).
    "FATF-RECS",
    "RBI-KYC-MD-2016",
})


class SourceDoc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: str
    title: str
    issuer: str
    number: str
    date: dt.date
    version_note: str
    url: str
    status: Literal["current", "withdrawn"]
    file: Path  # resolved against the manifest's folder
    profile: Profile
    retrieved: dt.date | None = None
    pdf_sha256: str | None = None

    @field_validator("doc_id")
    @classmethod
    def _doc_id_shape(cls, value: str) -> str:
        if not value or ":" in value or value != value.strip():
            raise ValueError(f"bad doc_id {value!r} (no colons or spaces: clause ids use ':')")
        return value


def load_manifest(path: Path | str = DEFAULT_MANIFEST) -> list[SourceDoc]:
    """Read the manifest; `file` paths come back absolute. Duplicate doc_ids are an error."""
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = raw.get("documents", [])
    docs = []
    for entry in entries:
        entry = dict(entry)
        entry["file"] = (path.parent / entry["file"]).resolve()
        docs.append(SourceDoc.model_validate(entry))
    seen: set[str] = set()
    for doc in docs:
        if doc.doc_id in seen:
            raise ValueError(f"duplicate doc_id {doc.doc_id} in {path}")
        seen.add(doc.doc_id)
    return docs
