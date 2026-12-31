"""Text extraction: text-based PDFs, .txt, .md, .csv and .docx (the last two in rag/blocks.py).

The parser does not decide what is a heading. For PDFs it keeps the page text and tags every line
set in a different size than the document's body text with `[size N]`; the chat model reads that
as data and works out the structure (modules, headings, subheadings, content) itself.

TODO(inhouse): OCR for scanned PDFs, tables in PDFs, .xlsx and .pptx.
"""

import re
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfReader

ALLOWED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class ParseError(Exception):
    """The file cannot be indexed. The message is safe to show to the user."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


@dataclass(frozen=True)
class Line:
    """One line of a PDF page with how it was set."""

    text: str
    size: float
    bold: bool


@dataclass(frozen=True)
class Pdf:
    pages: list[Page]  # text with [size N] tags
    lines: dict[int, list[Line]]  # by page number
    body: float  # font size of most of the text


Fragments = list[tuple[str, float]]  # (text, font size) as drawn on one page


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _read_page(page: Any) -> tuple[str, Fragments, str]:
    frags: Fragments = []
    bold: list[str] = []

    def visit(text: str, cm: list[float], tm: list[float], font: Any, size: float) -> None:
        if text.strip():
            frags.append((text, round(abs(size * (tm[3] * cm[3] or 1)) * 2) / 2))
            if re.search(r"bold|black|heavy", str((font or {}).get("/BaseFont", "")), re.I):
                bold.append(_norm(text))

    return page.extract_text(visitor_text=visit) or "", frags, "".join(bold)


def _lines(text: str, frags: Fragments, bold: str, body: float) -> list[Line]:
    by_size: dict[float, str] = {}
    for t, size in frags:
        by_size[size] = by_size.get(size, "") + _norm(t)
    out: list[Line] = []
    for line in text.splitlines():
        n = _norm(line)
        found = [sz for sz, drawn in by_size.items() if len(n) > 2 and n in drawn]
        size = body if body in found or not found else max(found)
        out.append(Line(line.strip(), size, len(n) > 2 and n in bold))
    return out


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


def read_pdf(data: bytes) -> Pdf:
    try:
        raw = [_read_page(p) for p in PdfReader(BytesIO(data)).pages]
    except Exception as e:
        raise ParseError("This PDF could not be read.") from e
    chars: Counter[float] = Counter()
    for _, frags, _ in raw:
        for t, size in frags:
            chars[size] += len(t.strip())
    body = chars.most_common(1)[0][0] if chars else 0.0
    return Pdf(
        [Page(i, _tag_sizes(t, f, body).strip()) for i, (t, f, _) in enumerate(raw, 1)],
        {i: _lines(t, f, b, body) for i, (t, f, b) in enumerate(raw, 1)},
        body,
    )


def extract_pages(data: bytes, filename: str) -> list[Page]:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        pages = read_pdf(data).pages
    elif ext in (".txt", ".md"):
        pages = [Page(1, decode(data).strip())]
    else:
        raise ParseError("Unsupported file type.")
    return with_text(pages)


def with_text(pages: list[Page]) -> list[Page]:
    pages = [p for p in pages if p.text]
    if not pages:
        raise ParseError("No text was found in this file. Scanned documents are not supported yet.")
    return pages


def decode(data: bytes) -> str:
    """UTF-8, UTF-16 with a byte order mark, else the Windows code page Excel exports with."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")
