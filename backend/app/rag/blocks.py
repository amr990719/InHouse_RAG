"""A document as typed blocks: headings, paragraphs, lists, tables, code and records.

Splitting works on these blocks, so a table row or a paragraph is never cut where a size limit
happens to fall, and every piece knows the headings it stands under. Reading a file is plain code:
the same file always gives the same blocks.
"""

import csv
import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree as ET

from app.rag.parse import Line, Page, ParseError, decode, read_pdf, strip_size_tags, with_text

Kind = Literal["heading", "text", "list", "table", "code", "record"]
MAX_ROWS = 50_000
MAX_DOCX_XML = 60 * 1024 * 1024  # unpacked size: a small file can unpack to gigabytes


@dataclass(frozen=True)
class Block:
    kind: Kind
    text: str
    page: int | None = None
    level: int = 0  # headings: 1 is the highest


@dataclass(frozen=True)
class Parsed:
    title: str  # the file name, readable
    ext: str
    blocks: list[Block]
    pages: list[Page]  # the plain text as read (PDF pages with [size N] tags)
    dropped: list[str] = field(default_factory=list)  # repeated page headers and footers


_BULLET = re.compile(r"^\s*(?:[-*+•▪◦‣–]|\d{1,3}[.)]|\(?[a-zA-Z][.)])\s+\S")
_NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+[^\W\d_]")
# "Section 4", "§ 3 Dauer", "Artikel 5", "المادة 7": openers of numbered legal or manual parts
_PART = re.compile(
    r"^(?:§+\s*\d+|(?:chapter|section|article|part|appendix|annex|kapitel|abschnitt|artikel|teil|"
    r"anhang|المادة|مادة|الباب|الفصل)\s+(?:[\dIVX٠-٩]+|[(].{1,30}[)]|[A-Z]\b))",
    re.I,
)
_SENTENCE_END = re.compile(r"[.!?؟:;,]$")


def readable_name(filename: str) -> str:
    return re.sub(r"[\s_\-]+", " ", Path(filename).stem).strip() or "Document"


def read_document(data: bytes, filename: str) -> Parsed:
    ext, title = Path(filename).suffix.lower(), readable_name(filename)
    if ext == ".pdf":
        pdf = read_pdf(data)
        pages = with_text(pdf.pages)
        blocks, dropped = _pdf_blocks(pdf.lines, pdf.body)
        return Parsed(title, ext, blocks, pages, dropped)
    if ext == ".docx":
        blocks = _docx_blocks(data)
    elif ext == ".csv":
        blocks = _csv_blocks(decode(data))
    elif ext == ".md":
        blocks = _markdown_blocks(decode(data))
    elif ext == ".txt":
        blocks = _text_blocks(decode(data))
    else:
        raise ParseError("Unsupported file type.")
    text = decode(data) if ext in (".csv", ".md", ".txt") else "\n\n".join(b.text for b in blocks)
    return Parsed(title, ext, blocks, with_text([Page(1, text.strip())]))


# --- Markdown and text ---------------------------------------------------------------------------


def _markdown_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    lines, i = text.replace("\r\n", "\n").split("\n"), 0
    para: list[str] = []

    def flush() -> None:
        body = "\n".join(para).strip()
        para.clear()
        if body:
            kind: Kind = "list" if _BULLET.match(body) else "text"
            blocks.append(Block(kind, body, 1))

    while i < len(lines):
        line = lines[i]
        fence = re.match(r"^\s*(```+|~~~+)", line)
        if fence:
            flush()
            end = next(
                (j for j in range(i + 1, len(lines)) if lines[j].strip().startswith(fence[1])),
                len(lines) - 1,
            )
            blocks.append(Block("code", "\n".join(lines[i : end + 1]), 1))
            i = end + 1
            continue
        if m := re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line):
            flush()
            blocks.append(Block("heading", _plain(m[2]), 1, len(m[1])))
        elif para and len(para) == 1 and re.match(r"^\s{0,3}(=+|-{3,})\s*$", line):
            title = _plain(para[0])
            para.clear()
            blocks.append(Block("heading", title, 1, 1 if "=" in line else 2))
        elif line.lstrip().startswith("|"):
            flush()
            end = i
            while end < len(lines) and lines[end].lstrip().startswith("|"):
                end += 1
            blocks.append(Block("table", "\n".join(x.strip() for x in lines[i:end]), 1))
            i = end
            continue
        elif not line.strip():
            flush()
        elif re.match(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$", line):
            flush()  # a horizontal rule carries no text
        else:
            para.append(line.rstrip())
        i += 1
    flush()
    return blocks


def _plain(heading: str) -> str:
    return re.sub(r"[*_`]+", "", heading).strip()


def _text_blocks(text: str) -> list[Block]:
    """Plain text: blank lines separate paragraphs; a short line on its own that is numbered or in
    capitals is a heading."""
    blocks: list[Block] = []
    marks: list[str] = []  # underline characters in the order they first appear: = above - above ~
    for part in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [x.rstrip() for x in part.split("\n") if x.strip()]
        if not lines:
            continue
        level = _text_heading(lines[0].strip())
        rule = re.fullmatch(r"([=\-~^*#+\"])\1{2,}", lines[1].strip()) if len(lines) > 1 else None
        if rule and len(lines[0]) <= 120:
            if rule[1] not in marks:
                marks.append(rule[1])
            level = min(marks.index(rule[1]) + 1, 6)
            del lines[1]
        if level:
            blocks.append(Block("heading", lines[0].strip(), 1, level))
            lines = lines[1:]
        if lines:
            kind: Kind = "list" if _BULLET.match(lines[0]) else "text"
            blocks.append(Block(kind, "\n".join(lines), 1))
    return blocks


def _text_heading(line: str) -> int:
    if not 2 < len(line) <= 100 or _SENTENCE_END.search(line):
        return 0
    if _PART.match(line):
        return 2
    if m := _NUMBERED.match(line):
        return min(m[1].count(".") + 1, 4)
    letters = [c for c in line if c.isalpha()]
    return 1 if len(letters) > 3 and line.isupper() else 0


# --- CSV -----------------------------------------------------------------------------------------


def _csv_blocks(text: str) -> list[Block]:
    """One record per row, every value with its column name, so a row still makes sense alone."""
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:20_000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(x.strip() for x in r)]
    except csv.Error as e:
        raise ParseError("This CSV file could not be read.") from e
    if len(rows) > MAX_ROWS:
        raise ParseError(f"This CSV file has more than {MAX_ROWS:,} rows.")
    if len(rows) < 2:
        return [Block("text", " ".join(x.strip() for x in r)) for r in rows]
    names = [(x.strip().replace("_", " ") or f"column {i}") for i, x in enumerate(rows[0], 1)]
    return [
        Block(
            "record",
            "; ".join(
                f"{names[i] if i < len(names) else f'column {i + 1}'}: {v.strip()}"
                for i, v in enumerate(row)
                if v.strip()
            ),
        )
        for row in rows[1:]
    ]


# --- Word ----------------------------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_xml(archive: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_DOCX_XML:
        raise ParseError("This Word file is too large.")
    raw = archive.read(info)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:  # never part of a Word file; entity attacks
        raise ParseError("This Word file could not be read.")
    return ET.fromstring(raw)


def _docx_text(p: ET.Element) -> str:
    out: list[str] = []
    for e in p.iter():
        if e.tag == _W + "t":
            out.append(e.text or "")
        elif e.tag in (_W + "tab", _W + "br"):
            out.append(" ")
    return "".join(out).strip()


def _docx_bold(p: ET.Element) -> bool:
    runs = [r for r in p.iter(_W + "r") if "".join(t.text or "" for t in r.iter(_W + "t")).strip()]
    marks = [r.find(f"{_W}rPr/{_W}b") for r in runs]
    return bool(runs) and all(
        b is not None and b.get(_W + "val") not in ("0", "false") for b in marks
    )


def _docx_blocks(data: bytes) -> list[Block]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            doc, styles = _docx_xml(z, "word/document.xml"), _docx_xml(z, "word/styles.xml")
    except (zipfile.BadZipFile, ET.ParseError, RuntimeError) as err:
        raise ParseError("This Word file could not be read.") from err
    body = doc.find(_W + "body") if doc is not None else None
    if body is None:
        raise ParseError("This Word file could not be read.")
    levels: dict[str, int] = {}  # style id -> heading level; names stay English in every language
    for st in styles.iter(_W + "style") if styles is not None else ():
        name = st.find(_W + "name")
        label = (name.get(_W + "val", "") if name is not None else "").lower()
        if m := re.fullmatch(r"heading (\d)", label):
            levels[st.get(_W + "styleId", "")] = int(m[1])
        elif label == "title":
            levels[st.get(_W + "styleId", "")] = 1
        elif (own := st.find(f"{_W}pPr/{_W}outlineLvl")) is not None:  # a company's own style
            depth = int(own.get(_W + "val", "9") or 9)
            if depth < 6:
                levels[st.get(_W + "styleId", "")] = depth + 1
    paragraphs = [p for p in body.findall(_W + "p") if _docx_text(p)]
    # Without heading styles, a short all-bold line is a heading, unless much of the text is bold.
    bold_ok = sum(map(_docx_bold, paragraphs)) < 0.35 * max(1, len(paragraphs))
    blocks: list[Block] = []
    for e in body:
        if e.tag == _W + "tbl":
            rows = [
                [
                    " ".join(filter(None, (_docx_text(p) for p in cell.iter(_W + "p"))))
                    for cell in row.findall(_W + "tc")
                ]
                for row in e.findall(_W + "tr")
            ]
            rows = [r for r in rows if any(r)]
            if rows:
                blocks.append(Block("table", "\n".join("| " + " | ".join(r) + " |" for r in rows)))
        elif e.tag == _W + "p" and (text := _docx_text(e)):
            style = e.find(f"{_W}pPr/{_W}pStyle")
            level = levels.get(style.get(_W + "val", ""), 0) if style is not None else 0
            is_list = e.find(f"{_W}pPr/{_W}numPr") is not None
            if not level and bold_ok and _docx_bold(e) and len(text) <= 110:
                level = 6
            if level:
                blocks.append(Block("heading", text, level=level))
            else:
                blocks.append(Block("list", f"- {text}") if is_list else Block("text", text))
    return blocks


# --- PDF -----------------------------------------------------------------------------------------


def _repeated(pages: dict[int, list[Line]]) -> set[str]:
    """Lines printed at the top or bottom of many pages (running titles, page numbers)."""
    seen: Counter[str] = Counter()
    for lines in pages.values():
        filled = [x.text for x in lines if x.text]
        seen.update({_shape(t) for t in filled[:3] + filled[-3:]})
    often = max(3, round(len(pages) * 0.4))
    return {t for t, n in seen.items() if n >= often}


def _shape(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", text)).strip().lower()


def _pdf_blocks(pages: dict[int, list[Line]], body: float) -> tuple[list[Block], list[str]]:
    repeated = _repeated(pages)
    dropped: list[str] = []
    kept: list[tuple[int, Line]] = []
    for number, lines in pages.items():
        last = len(lines) - 1
        for i, x in enumerate(lines):
            if x.text and (i < 5 or i > last - 5) and _shape(x.text) in repeated:
                dropped.append(x.text)
            else:
                kept.append((number, x))
    text = [x for _, x in kept if x.text]
    # Bold says "heading" only when it is rare; some documents are bold all over.
    bold_ok = sum(x.bold for x in text) < 0.25 * max(1, len(text))
    sizes = sorted({x.size for x in text if _is_big(x, body)}, reverse=True)

    def level(x: Line) -> int:
        """0: not a heading. Otherwise larger type is higher; bold at body size comes below."""
        t = x.text
        if not 2 < len(t) <= 150 or re.search(r"\.{4,}|(?:\s\.){4,}", t) or not _worded(t):
            return 0  # too short, too long, or a line of a table of contents
        if _is_big(x, body):
            return min(sizes.index(x.size) + 1, 5)
        if _SENTENCE_END.search(t) and not _PART.match(t):
            return 0
        if _PART.match(t) and len(t) <= 100 and (x.bold or not bold_ok or t.startswith("§")):
            return 5
        if x.bold and bold_ok and len(t) <= 110 and not _BULLET.match(t):
            return 5
        if x.bold and (m := _NUMBERED.match(t)) and len(t) <= 110:
            return min(4 + m[1].count("."), 6)
        return 0

    blocks: list[Block] = []
    para: list[str] = []
    page_of_para = 1

    def flush() -> None:
        if para:
            joined = _join(para)
            blocks.append(Block("list" if _BULLET.match(joined) else "text", joined, page_of_para))
            para.clear()

    previous: tuple[int, Line] | None = None  # the heading line just added, for wrapped titles
    for number, x in kept:
        if not x.text:
            flush()
            previous = None
            continue
        if para and number != page_of_para:
            flush()
        lv = level(x)
        if lv:
            flush()
            if previous and previous[0] == lv and previous[1].size == x.size and blocks:
                old = blocks[-1]
                if old.page == number and len(old.text) + len(x.text) <= 180:
                    blocks[-1] = Block("heading", f"{old.text} {x.text}", old.page, lv)
                    continue
            blocks.append(Block("heading", x.text, number, lv))
            previous = (lv, x)
            continue
        previous = None
        if para and (_BULLET.match(x.text) or (len(para[-1]) < 45 and para[-1].endswith("."))):
            flush()
        if not para:
            page_of_para = number
        para.append(x.text)
    flush()
    return blocks, dropped


def _is_big(x: Line, body: float) -> bool:
    return x.size >= body * 1.08 + 0.4


def _worded(text: str) -> bool:
    return sum(c.isalpha() for c in text) >= max(2, len(text) * 0.4)


def _join(lines: list[str]) -> str:
    """Printed lines back into running text, with words split at a line end put together."""
    out = lines[0]
    for x in lines[1:]:
        if re.search(r"[a-zäöüß]-$", out) and x[:1].islower():
            out = out[:-1] + x
        else:
            out += " " + x
    return re.sub(r"[ \t]+", " ", out).strip()


def source_text(doc: Parsed) -> str:
    return "\n".join(strip_size_tags(p.text) for p in doc.pages)
