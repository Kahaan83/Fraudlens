"""Clause-level chunker for the regulatory corpus (Task 3.2).

`chunk_document(doc, text)` cuts one extracted source text into citable clauses. The
`clause_id` is `f"{doc_id}:{clause_no}"`, and the agent cites it verbatim. Each manifest
profile reads its document's own numbering:

| profile         | clause_no examples           | source layout                              |
| --------------- | ---------------------------- | ------------------------------------------ |
| `act_sections`  | `S12(1)`, `S2`               | `12. Title.—(1) text` (PMLA)               |
| `rules`         | `R8(2)`, `R9(1A)`            | `[8. Title.—(1) text` (PML Rules)          |
| `rbi_direction` | `P68(3)`, `P3.1.1`, `P67`    | `68. text`, `3.1.1 text`, `(3) text`       |
| `fatf`          | `R20`, `INR20.3`, `INR22_23` | `20. Title *`, then the interpretive notes |
| `generic`       | `H1`, `H2`                   | short heading lines                        |

A clause longer than `MAX_CHARS` is split at sub-clause boundaries (`(a)`, `(ii)`, `(B)`),
then at sentences, into `P5-a`, `P5-b`, and so on. Nothing is dropped except page furniture
(page numbers, running headers) and footnote lines.

Two rules keep ids stable across messy PDF/HTML text:
- A sub-section `(n)` starts a new clause only if it is the next one in sequence, so a
  quoted `(1)` inside an amendment's quoted text stays part of its paragraph.
- If a number appears more than once (a table of contents, or a cover letter before the
  annex), the occurrence with the longest text wins.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from itertools import count, product
from string import ascii_lowercase
from typing import Literal

from pydantic import BaseModel, ConfigDict

from fraudlens.corpus.manifest import SourceDoc

MAX_CHARS = 1500


class Clause(BaseModel):
    model_config = ConfigDict(frozen=True)

    clause_id: str
    doc_id: str
    section_path: list[str]
    clause_no: str
    text: str
    status: Literal["current", "withdrawn"]


@dataclass
class _Raw:
    no: str
    path: list[str]
    lines: list[str] = field(default_factory=list)

    @property
    def body(self) -> str:
        return "\n".join(self.lines).strip()


# ---------------------------------------------------------------------------------------
# Shared helpers

PAGE_FURNITURE = [
    re.compile(r"^\d{1,4}$"),  # bare page numbers
    re.compile(r"^P a g e\b.*$"),
    re.compile(r"^_{3,}$"),
]

SUBSECTION = re.compile(r"^(?:\d{1,2}(?=\[))?\[*\((\d{1,2})([A-Z]{0,2})\)\s*(.*)$")
SUBCLAUSE_LINE = re.compile(r"^\[*[\"“]?\((?:[a-z]{1,5}|[A-Z]{1,2}|\d{1,2}[A-Z]?)\)\s")
INLINE_SUBCLAUSE = re.compile(r"(?<=[;:])\s+(?=\((?:[a-z]{1,5}|[A-Z]{1,2})\)\s)")
SENTENCE = re.compile(r"(?<=[.;:])\s+(?=[A-Z(“\"])")


def _clean(text: str, extra: list[re.Pattern[str]] = ()) -> list[str]:
    patterns = [*PAGE_FURNITURE, *extra]
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if line and not any(p.match(line) for p in patterns):
            lines.append(line)
    return lines


def _split_subsections(base: str, path: list[str], lines: list[str]) -> list[_Raw]:
    """Cut a section/paragraph body at in-sequence `(1)`, `(2)`, `(2A)` ... lines."""
    intro: list[str] = []
    subs: list[_Raw] = []
    last = (0, "")
    for line in lines:
        m = SUBSECTION.match(line)
        if m:
            num, suffix = int(m.group(1)), m.group(2)
            in_sequence = num == last[0] + 1 or (num == last[0] and suffix > last[1] and subs)
            if in_sequence:
                last = (num, suffix)
                subs.append(_Raw(f"{base}({num}{suffix})", path, [line]))
                continue
        (subs[-1].lines if subs else intro).append(line)
    if not subs:
        return [_Raw(base, path, intro)]
    subs[0].lines[:0] = intro  # a lead-in ("68. Highly Suspicious ... SOP:") goes with (1)
    return subs


def _suffixes() -> Iterator[str]:
    for size in count(1):
        for letters in product(ascii_lowercase, repeat=size):
            yield "".join(letters)


def _pieces(body: str) -> list[tuple[str, str]]:
    """(separator, piece) pairs, finest boundary that brings each piece under MAX_CHARS."""
    pieces: list[tuple[str, str]] = []
    for line in body.split("\n"):
        if pieces and not SUBCLAUSE_LINE.match(line):
            sep, prev = pieces[-1]
            pieces[-1] = (sep, prev + "\n" + line)
        else:
            pieces.append(("\n", line))
    out: list[tuple[str, str]] = []
    for sep, piece in pieces:
        out.extend(_refine(sep, piece, [INLINE_SUBCLAUSE, SENTENCE]))
    return out


def _refine(sep: str, piece: str, splitters: list[re.Pattern[str]]) -> list[tuple[str, str]]:
    if len(piece) <= MAX_CHARS:
        return [(sep, piece)]
    if not splitters:  # hard wrap at whitespace as a last resort
        out, rest = [], piece
        while len(rest) > MAX_CHARS:
            cut = rest.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > 0 else MAX_CHARS
            out.append((sep if not out else " ", rest[:cut]))
            rest = rest[cut:].lstrip()
        return [*out, (" ", rest)] if rest else out
    parts = splitters[0].split(piece)
    out = []
    for i, part in enumerate(parts):
        out.extend(_refine(sep if i == 0 else " ", part, splitters[1:]))
    return out


def _split_long(body: str) -> list[str]:
    if len(body) <= MAX_CHARS:
        return [body]
    chunks: list[str] = []
    current = ""
    for sep, piece in _pieces(body):
        if current and len(current) + len(sep) + len(piece) > MAX_CHARS:
            chunks.append(current)
            current = piece
        else:
            current = current + sep + piece if current else piece
    if current:
        chunks.append(current)
    return [c.strip() for c in chunks if c.strip()]


# ---------------------------------------------------------------------------------------
# Profiles: each turns cleaned lines into raw clauses (number, path, lines).

# Amendment footnotes ("2. Subs. by Act 28 of 2016, s. 232, ...") never carry a title dash.
ACT_FOOTNOTE = re.compile(
    r"^\d{1,3}\.\s*(Subs|Ins|Omitted|Added|The|Clauses?|Sub-sections?|Sub-rules?|Rep|"
    r"Renumbered|Provisos?|Vide|Sections?|Rules?|Words|Inserted|Substituted|Amended|"
    r"Published|w\.e\.f|See|Brought|Came|Notification|G\.S\.R)\b(?!.*—)"
)
ACT_HEADER = re.compile(
    r"^(?:\d{1,2}(?=\[))?\[*(\d{1,3})([A-Z]{0,3})\.\s+"  # "1[12." / "[8." / "46."
    r"\[?([A-Z][^—]{1,200}?)\.?\]?\s*—\s*(.*)$"  # "Title.—(1) text"
)
ACT_HEADER_START = re.compile(r"^(?:\d{1,2}(?=\[))?\[*\d{1,3}[A-Z]{0,3}\.\s+[A-Z]")
CHAPTER = re.compile(r"^(?:CHAPTER|Chapter)\s+([IVXLC]+[A-Z]?)\b\s*[–-]?\s*(.*)$")
SCHEDULE = re.compile(r"^(?:THE\s+)?SCHEDULE\b")


def _join_wrapped_headers(lines: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if (ACT_HEADER_START.match(line) and "—" not in line and "—" in nxt[:100]
                and not ACT_HEADER_START.match(nxt) and len(line) + len(nxt) < 300):
            out.append(f"{line} {nxt}")
            i += 2
            continue
        out.append(line)
        i += 1
    return out


def _act_profile(prefix: str, label: str) -> Callable[[list[str]], list[_Raw]]:
    def parse(lines: list[str]) -> list[_Raw]:
        lines = _join_wrapped_headers([ln for ln in lines if not ACT_FOOTNOTE.match(ln)])
        sections: list[tuple[str, list[str], list[str]]] = []  # (number, path, body lines)
        chapter = ""
        last = (0, "")
        i = 0
        while i < len(lines):
            line = lines[i]
            ch = CHAPTER.match(line)
            if ch:
                title = ch.group(2) or (lines[i + 1] if i + 1 < len(lines) else "")
                chapter = f"Chapter {ch.group(1)} {title}".strip()
                i += 1 if ch.group(2) else 2
                continue
            if sections and SCHEDULE.match(line) and line.isupper():
                sections.append(("Sch", [line], []))
                last = (10**6, "")  # no section headers after the Schedule
                i += 1
                continue
            m = ACT_HEADER.match(line)
            if m and (int(m.group(1)), m.group(2)) > last:
                last = (int(m.group(1)), m.group(2))
                number = f"{m.group(1)}{m.group(2)}"
                path = [p for p in (chapter, f"{label} {number}. {m.group(3).strip()}") if p]
                sections.append((number, path, [m.group(4)] if m.group(4) else []))
            elif sections:
                sections[-1][2].append(line)
            i += 1
        raws: list[_Raw] = []
        for number, path, body in sections:
            if number == "Sch":
                raws.append(_Raw("Sch", path, body))
            else:
                raws.extend(_split_subsections(f"{prefix}{number}", path, body))
        return raws

    return parse


RBI_FOOTNOTE = re.compile(r"^\d{1,3}\s+[A-Z][a-z]")  # "6 Inserted with effect from ..."
RBI_HEADER = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){1,3}\.?|\d{1,3}\.)\s+(\S.*)$")
# "Annex – I", "Annex IV", or a bare "Appendix" (FRM's table of repealed circulars).
ANNEX = re.compile(
    r"^(Annex(?:ure)?\s*[–-]?\s*(?:[IVX]+|\d+)"
    r"|Appendix(?:\s*[–-]?\s*(?:[IVX]+|\d+))?)\s*$"
)
FOOTNOTE_REF = re.compile(r"^\d{1,3}(?=[A-Z])")


def _rbi_profile(lines: list[str]) -> list[_Raw]:
    lines = [ln for ln in lines if not RBI_FOOTNOTE.match(ln)]
    paras: list[tuple[str, str, list[str]]] = []  # (number, chapter, body lines)
    chapter, annex = "", ""
    i = 0
    while i < len(lines):
        line = lines[i]
        ch = CHAPTER.match(line)
        if ch:
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            title = ch.group(2) or ("" if RBI_HEADER.match(nxt) else nxt)
            chapter = f"Chapter {ch.group(1)} {title}".strip()
            i += 1 if (ch.group(2) or not title) else 2
            continue
        ax = ANNEX.match(line)
        if ax and paras:
            label = re.sub(r"[\s–-]+", "", ax.group(1))
            annex, chapter = f"{label}.", re.sub(r"\s*[–-]\s*", " ", ax.group(1))
            i += 1
            continue
        m = RBI_HEADER.match(line)
        if m:
            rest = FOOTNOTE_REF.sub("", m.group(2))
            paras.append((annex + m.group(1).rstrip("."), chapter, [rest]))
        elif paras:
            paras[-1][2].append(line)
        i += 1

    # Dedupe first (longest text wins), so a table of contents never shadows the body.
    best: dict[str, int] = {}
    for idx, (number, _, body) in enumerate(paras):
        size = len("\n".join(body))
        if number not in best or size > len("\n".join(paras[best[number]][2])):
            best[number] = idx
    paras = [p for idx, p in enumerate(paras) if best[p[0]] == idx]

    numbers = [number for number, _, _ in paras]
    headings: dict[str, str] = {}
    for number, _, body in paras:
        text = " ".join(body)
        has_child = any(other.startswith(number + ".") for other in numbers)
        if has_child and len(text) < 200 and not any(SUBSECTION.match(b) for b in body[1:]):
            headings[number] = f"{number} {text}"

    raws: list[_Raw] = []
    for number, chap, body in paras:
        if number in headings:
            continue
        parts = number.split(".")
        ancestors = [".".join(parts[:k]) for k in range(1, len(parts))]
        path = [p for p in [chap, *(headings[a] for a in ancestors if a in headings)] if p]
        raws.extend(_split_subsections(f"P{number}", path, body))
    return _dedupe(raws)


FATF_FURNITURE = [
    re.compile(r"^THE FATF RECOMMENDATIONS$"),
    re.compile(r"^INTERNATIONAL STANDARDS ON COMBATING MONEY LAUNDERING"),
    re.compile(r"^[©\s]*\d{4}-\d{4}\s+\d{1,3}$"),
    re.compile(r"^©"),
]
FATF_REC = re.compile(r"^(\d{1,2})\.\s+([A-Z][^.]{2,120}?)(?:\s*\*)?$")
FATF_NOTE = re.compile(r"^INTERPRETIVE NOTE TO RECOMMENDATIONS?\s+(\d{1,2})(?:\s+AND\s+(\d{1,2}))?")
FATF_PARA = re.compile(r"^(\d{1,2})\.\s+\S")
CAPS_HEADING = re.compile(r"^(?:[A-Z]\.\s+)?[A-Z][A-Z ,&/()\-–’']{4,100}$")
GLOSSARY = re.compile(r"^GENERAL GLOSSARY$")


def _fatf_profile(lines: list[str]) -> list[_Raw]:
    lines = [ln for ln in lines if not any(p.match(ln) for p in FATF_FURNITURE)]
    raws: list[_Raw] = []
    group = ""
    phase = "recs"
    note_no, note_title, last_para = "", "", 0
    for i, line in enumerate(lines):
        if GLOSSARY.match(line):
            phase = "glossary"
            raws.append(_Raw("Glossary", ["GENERAL GLOSSARY"]))
            continue
        note = FATF_NOTE.match(line)
        if note and phase != "glossary":
            phase = "notes"
            note_no = note.group(1) + (f"_{note.group(2)}" if note.group(2) else "")
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            note_title = nxt if nxt.startswith("(") else ""
            last_para = 0
            raws.append(_Raw(f"INR{note_no}", [p for p in (line, note_title) if p]))
            continue
        if phase == "recs":
            m = FATF_REC.match(line)
            if m and 1 <= int(m.group(1)) <= 40:
                raws.append(_Raw(f"R{m.group(1)}", [p for p in (group, line) if p]))
            elif CAPS_HEADING.match(line):
                group = line
            elif raws:
                raws[-1].lines.append(line)
        elif phase == "notes":
            if line == note_title:
                continue
            m = FATF_PARA.match(line)
            if m and int(m.group(1)) == last_para + 1:
                last_para += 1
                path = raws[-1].path if not raws[-1].no.startswith("INR") else None
                base = f"INR{note_no}"
                head = next(r for r in reversed(raws) if r.no == base)
                raws.append(_Raw(f"{base}.{last_para}", path or head.path, [line]))
            else:
                raws[-1].lines.append(line)
        else:
            raws[-1].lines.append(line)
    return _dedupe(raws)


def _generic_profile(lines: list[str]) -> list[_Raw]:
    raws: list[_Raw] = []
    for line in lines:
        is_heading = (len(line) <= 100 and not line.endswith((".", ";", ",", ":"))
                      and (line.isupper() or line.istitle()))
        if is_heading or not raws:
            raws.append(_Raw(f"H{len(raws) + 1}", [line] if is_heading else []))
            if is_heading:
                continue
        raws[-1].lines.append(line)
    return raws


def _dedupe(raws: list[_Raw]) -> list[_Raw]:
    best: dict[str, _Raw] = {}
    for raw in raws:
        if raw.no not in best or len(raw.body) > len(best[raw.no].body):
            best[raw.no] = raw
    return [raw for raw in raws if best[raw.no] is raw]


PROFILES: dict[str, Callable[[list[str]], list[_Raw]]] = {
    "act_sections": _act_profile("S", "Section"),
    "rules": _act_profile("R", "Rule"),
    "rbi_direction": _rbi_profile,
    "fatf": _fatf_profile,
    "generic": _generic_profile,
}


def chunk_document(doc: SourceDoc, text: str) -> list[Clause]:
    raws = _dedupe(PROFILES[doc.profile](_clean(text)))
    clauses: list[Clause] = []
    for raw in raws:
        body = raw.body
        if not body:
            continue
        parts = _split_long(body)
        numbered = ([(raw.no, parts[0])] if len(parts) == 1
                    else [(f"{raw.no}-{s}", p) for s, p in zip(_suffixes(), parts, strict=False)])
        for clause_no, part in numbered:
            clauses.append(Clause(
                clause_id=f"{doc.doc_id}:{clause_no}", doc_id=doc.doc_id,
                section_path=list(raw.path), clause_no=clause_no, text=part, status=doc.status,
            ))
    return clauses
