"""Text extraction. Text-based PDFs, .txt and .md.

The parser does not decide what is a heading. For PDFs it keeps the page text and tags every line
set in a different size than the document's body text with `[size N]`; the chat model reads that
as data and works out the structure (modules, headings, subheadings, content) itself.

TODO(inhouse): OCR for scanned PDFs, tables, other formats.
"""

import re
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfReader

ALLOWED_EXTENSIONS = {".pdf": "application/pdf", ".txt": "text/plain", ".md": "text/markdown"}


class ParseError(Exception):
    """The file cannot be indexed. The message is safe to show to the user."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


Fragments = list[tuple[str, float]]  # (text, font size) as drawn on one page


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _read_page(page: Any) -> tuple[str, Fragments]:
    frags: Fragments = []

    def visit(text: str, cm: list[float], tm: list[float], _font: Any, size: float) -> None:
        if text.strip():
            frags.append((text, round(abs(size * (tm[3] * cm[3] or 1)) * 2) / 2))

    return page.extract_text(visitor_text=visit) or "", frags


def _tag_sizes(text: str, frags: Fragments, body_size: float) -> str:
    """Prefix lines drawn in a size other than the body size with `[size N]`, largest first."""
    other: dict[float, str] = {}
    for t, size in frags:
        if size != body_size:
            other[size] = other.get(size, "") + _norm(t)
    out: list[str] = []
    for line in text.splitlines():
        n = _norm(line)
        tag = next((sz for sz in sorted(other, reverse=True) if n and n in other[sz]), None)
        out.append(f"[size {tag:g}] {line}" if tag is not None else line)
    return "\n".join(out)


_TAG = re.compile(r"^\[size [\d.]+\] ", re.M)


def strip_size_tags(text: str) -> str:
    return _TAG.sub("", text)


def _pdf_pages(reader: PdfReader) -> list[str]:
    raw = [_read_page(p) for p in reader.pages]
    chars: Counter[float] = Counter()
    for _, frags in raw:
        for t, size in frags:
            chars[size] += len(t.strip())
    body = chars.most_common(1)[0][0] if chars else 0.0
    return [_tag_sizes(t, f, body) for t, f in raw]


def extract_pages(data: bytes, filename: str) -> list[Page]:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        try:
            reader = PdfReader(BytesIO(data))
            pages = [Page(i, t.strip()) for i, t in enumerate(_pdf_pages(reader), 1)]
        except Exception as e:
            raise ParseError("This PDF could not be read.") from e
    elif ext in (".txt", ".md"):
        pages = [Page(1, data.decode("utf-8", errors="replace").strip())]
    else:
        raise ParseError("Unsupported file type.")
    pages = [p for p in pages if p.text]
    if not pages:
        raise ParseError("No text was found in this file. Scanned documents are not supported yet.")
    return pages
