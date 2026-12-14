"""Turn downloaded regulation sources into the committed `.txt` files (Task 3.1).

Two inputs:
- PDFs, read with pypdf page by page;
- RBI web pages (Master Direction / notification pages), whose full text sits in the first
  `table.tablebg`. rbidocs.rbi.org.in rejects scripted PDF downloads, and the HTML text is
  the same document without PDF line-wrap artefacts.

Output keeps one paragraph per line where the source allows, collapses runs of spaces and
drops blank-line runs, so the chunker sees stable clause starts.

    python -m fraudlens.corpus.extract <input.pdf|.html> <output.txt>
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

BLOCK_TAGS = {"p", "br", "tr", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ol",
              "ul", "blockquote"}


class _RbiContent(HTMLParser):
    """Collect text inside the first <table class="tablebg">."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0  # table nesting inside the content table; 0 = outside
        self.done = False
        self.skip = 0  # inside <script>/<style>
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if tag in ("script", "style"):
            self.skip += 1
        if tag == "table":
            if self.depth:
                self.depth += 1
            elif "tablebg" in (dict(attrs).get("class") or "").split():
                self.depth = 1
        if self.depth and tag in BLOCK_TAGS:
            self.parts.append("\n")
        if self.depth and tag == "td":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.done:
            return
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        if self.depth and tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                self.done = True

    def handle_data(self, data):
        if self.depth and not self.skip and not self.done:
            self.parts.append(data)


def normalise(text: str) -> str:
    text = text.replace("\r", "\n").replace("\xa0", " ").replace("​", "")
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in text.split("\n")]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip() + "\n"


def html_to_text(html: str) -> str:
    parser = _RbiContent()
    parser.feed(html)
    text = "".join(parser.parts)
    if not text.strip():
        raise ValueError("no table.tablebg content found")
    return normalise(text)


def pdf_to_text(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return normalise("\n".join(pages))


def extract(src: Path) -> str:
    if src.suffix.lower() == ".pdf":
        return pdf_to_text(src)
    return html_to_text(src.read_text(encoding="utf-8", errors="replace"))


def main(argv: list[str]) -> None:
    src, dst = Path(argv[0]), Path(argv[1])
    text = extract(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8", newline="\n")
    print(f"{dst}: {len(text):,} chars")


if __name__ == "__main__":
    main(sys.argv[1:])
