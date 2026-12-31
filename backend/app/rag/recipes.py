"""Ways to split a document. A recipe is data (kind, size, overlap, context), so the chunking agent
can compare several on the same document and store the one it chose next to the reason."""

import re
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from app.rag.blocks import Block, Parsed
from app.rag.chunk import CHUNK_OVERLAP, CHUNK_SIZE, chunk_pages, chunk_text
from app.rag.parse import Page, strip_size_tags

PACK_ROWS_FROM = 1500  # with more rows than this, several share a piece (one vector per piece)
CONTEXT_CHARS = 220


@dataclass(frozen=True)
class Recipe:
    kind: Literal["records", "sections", "pages", "window", "fixed"]
    size: int
    overlap: int = 0
    context: bool = True  # each piece starts with "document > heading > subheading"

    @property
    def label(self) -> str:
        what = {
            "records": "One piece per row",
            "sections": f"By heading, up to {self.size:,} characters",
            "pages": f"By page, up to {self.size:,} characters",
            "window": f"Running text, {self.size:,} characters",
            "fixed": f"Fixed {self.size:,} characters",
        }[self.kind]
        return what + (f" with {self.overlap} overlap" if self.overlap else "")

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "label": self.label}

    @classmethod
    def of(cls, d: dict[str, Any]) -> "Recipe":
        return cls(d["kind"], int(d["size"]), int(d["overlap"]), bool(d["context"]))


# What the app did for every file before the chunking agent. Kept as the yardstick.
FIXED = Recipe("fixed", CHUNK_SIZE, CHUNK_OVERLAP, context=False)


@dataclass(frozen=True)
class Piece:
    text: str
    page: int | None = None
    page_to: int | None = None
    heading: str = ""  # "Leave > Sick leave"
    row: bool = False  # exactly one row of a table


Item = tuple[str, int | None]  # text, page


def cut(doc: Parsed, recipe: Recipe) -> list[Piece]:
    if recipe.kind == "fixed":
        plain = [Page(p.number, strip_size_tags(p.text)) for p in doc.pages]
        return [Piece(t, n) for n, t in chunk_pages(plain, recipe.size, recipe.overlap)]
    if recipe.kind == "records":
        return _records(doc, recipe)
    if recipe.kind == "pages":
        return _pages(doc, recipe)
    if recipe.kind == "window":
        return _window(doc, recipe)
    return _sections(doc, recipe)


def _context(doc: Parsed, path: tuple[str, ...], recipe: Recipe) -> str:
    if not recipe.context:
        return path[-1] if path else ""
    parts = [doc.title, *(p for p in path if p.lower() != doc.title.lower())]
    line = " > ".join(parts)
    if len(line) > CONTEXT_CHARS and len(parts) > 2:
        line = f"{parts[0]} > … > {parts[-1]}"
    return line[:CONTEXT_CHARS]


def _pieces(doc: Parsed, path: tuple[str, ...], items: list[Item], recipe: Recipe) -> list[Piece]:
    """Packs whole items up to the size; only an item longer than a piece is split."""
    units: list[Item] = []
    for text, page in items:
        for part in _split(text, recipe):
            units.append((part, page))
    packed: list[list[Item]] = []
    used = 0
    for u in units:
        if packed and used + len(u[0]) + 2 <= recipe.size:
            packed[-1].append(u)
            used += len(u[0]) + 2
        else:
            packed.append([u])
            used = len(u[0])
    if len(packed) > 1:  # no crumbs: a very short last piece joins the one before
        tail, before = (sum(len(t) for t, _ in p) for p in (packed[-1], packed[-2]))
        if tail < recipe.size * 0.2 and tail + before <= recipe.size * 1.25:
            packed[-2:] = [packed[-2] + packed[-1]]
    head = _context(doc, path, recipe)
    out: list[Piece] = []
    for group in packed:
        pages = [p for _, p in group if p is not None]
        body = "\n\n".join(t for t, _ in group)
        out.append(
            Piece(
                f"{head}\n{body}" if head else body,
                pages[0] if pages else None,
                pages[-1] if pages and pages[-1] != pages[0] else None,
                " > ".join(path),
            )
        )
    return out


def _split(text: str, recipe: Recipe) -> list[str]:
    if len(text) <= recipe.size:
        return [text]
    lines = text.split("\n")
    if lines[0].lstrip().startswith("|"):  # a table: whole rows, the column names on every part
        ruled = len(lines) > 1 and re.fullmatch(r"\|[\s:|-]+\|?", lines[1].strip()) is not None
        head = "\n".join(lines[: 2 if ruled else 1])
        parts, rows = [], ""
        for row in lines[2 if ruled else 1 :]:
            if rows and len(head) + len(rows) + len(row) + 2 > recipe.size:
                parts.append(f"{head}\n{rows}")
                rows = ""
            rows = f"{rows}\n{row}" if rows else row
        return [*parts, f"{head}\n{rows}"] if rows else [text]
    return chunk_text(text, recipe.size, recipe.overlap)


def _records(doc: Parsed, recipe: Recipe) -> list[Piece]:
    rows = [b.text for b in doc.blocks]
    if len(rows) <= PACK_ROWS_FROM:
        split = [_pieces(doc, (), [(r, None)], recipe) for r in rows]
        return [replace(p, row=len(ps) == 1) for ps in split for p in ps]
    packed = [""]
    for r in rows:
        if packed[-1] and len(packed[-1]) + len(r) + 1 > recipe.size:
            packed.append("")
        packed[-1] += ("\n" if packed[-1] else "") + r
    return [p for t in packed for p in _pieces(doc, (), [(t, None)], recipe)]


def _pages(doc: Parsed, recipe: Recipe) -> list[Piece]:
    out: list[Piece] = []
    path: tuple[str, ...] = ()
    pages: dict[int | None, list[Block]] = {}
    for b in doc.blocks:
        pages.setdefault(b.page, []).append(b)
    for blocks in pages.values():
        first = next((b.text for b in blocks if b.kind == "heading"), None)
        path = (first,) if first else path  # a page without a title continues the one before
        out += _pieces(doc, path, [(b.text, b.page) for b in blocks], recipe)
    return out


def _window(doc: Parsed, recipe: Recipe) -> list[Piece]:
    """Running text without regard to headings, cut at sentences, page by page."""
    texts: dict[int | None, list[str]] = {}
    for b in doc.blocks:
        texts.setdefault(b.page, []).append(b.text)
    out: list[Piece] = []
    head = _context(doc, (), recipe) if recipe.context else ""
    for page, parts in texts.items():
        for t in chunk_text("\n\n".join(parts), recipe.size, recipe.overlap):
            out.append(Piece(f"{head}\n{t}" if head else t, page))
    return out


@dataclass(frozen=True)
class _Section:
    path: tuple[str, ...]
    items: list[Item]

    @property
    def size(self) -> int:
        return sum(len(t) for t, _ in self.items)


def outline(doc: Parsed) -> list[_Section]:
    """The document as sections, each with the headings above it."""
    stack: list[tuple[int, str, int | None]] = []
    out: list[_Section] = [_Section((), [])]
    for b in doc.blocks:
        if b.kind == "heading":
            while stack and stack[-1][0] >= b.level:
                stack.pop()
            stack.append((b.level, b.text, b.page))
            out.append(_Section(tuple(t for _, t, _ in stack), []))
        else:
            out[-1].items.append((b.text, b.page))
    return out


def _sections(doc: Parsed, recipe: Recipe) -> list[Piece]:
    sections = outline(doc)
    # A heading without text of its own lives on in the path of what follows below it. If nothing
    # does (the last line of a page, a slide title), it is kept as text.
    kept: list[_Section] = []
    for i, s in enumerate(sections):
        if s.items:
            kept.append(s)
        elif s.path and not (
            i + 1 < len(sections) and sections[i + 1].path[: len(s.path)] == s.path
        ):
            kept.append(_Section(s.path[:-1], [(s.path[-1], None)]))
    out: list[Piece] = []
    i = 0
    while i < len(kept):
        group = [kept[i]]
        size = kept[i].size
        # Short neighbours under the same heading share a piece, each under its own subheading.
        while (
            i + len(group) < len(kept)
            and size < recipe.size * 0.45
            and size + (n := kept[i + len(group)]).size <= recipe.size * 0.9
            and _related(group[0].path, n.path)
        ):
            group.append(n)
            size += n.size
        i += len(group)
        if len(group) == 1:
            out += _pieces(doc, group[0].path, group[0].items, recipe)
            continue
        shared = _common([g.path for g in group])
        items: list[Item] = []
        for g in group:
            own = " > ".join(g.path[len(shared) :])
            first, page = g.items[0]
            items += [(f"{own}\n{first}" if own else first, page), *g.items[1:]]
        out += _pieces(doc, shared, items, recipe)
    return out


def _related(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Same parent, or one directly below the other. Top-level chapters stay apart."""
    shared = len(_common([a, b]))
    return shared >= 1 and shared >= min(len(a), len(b)) - 1


def _common(paths: list[tuple[str, ...]]) -> tuple[str, ...]:
    out: list[str] = []
    for level in zip(*paths, strict=False):
        if len(set(level)) > 1:
            break
        out.append(level[0])
    return tuple(out)
