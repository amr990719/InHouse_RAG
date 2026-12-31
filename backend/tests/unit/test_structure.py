from uuid import uuid4

import httpx
import pytest
from langchain_core.language_models import FakeListChatModel

from app.adapters.memory.file_storage import MemoryFileStorage
from app.adapters.memory.vector_store import MemoryVectorStore
from app.domain.models import ChunkRecord, Document, ScoredChunk, SearchFilters
from app.rag import ingest as ingest_mod
from app.rag.blocks import Block, Parsed
from app.rag.ingest import ingest_document
from app.rag.parse import Page, strip_size_tags
from app.rag.structure import PageRole, analyze_pages, parse_roles, structure_metadata
from app.workflows.chat import _context, _messages, _outline

PAGES = [
    Page(1, "[size 40] Cooking Basics"),
    Page(2, "Contents / Soups / Salads"),
    Page(3, "[size 30] Soups"),
    Page(4, "Tomato soup: boil tomatoes"),
    Page(5, "[size 30] Salads"),
    Page(6, "Caesar salad: toss romaine"),
]
REPLY = "p1 | cover | Cooking Basics\np2 | contents |\np3 | section | Soups\np4 | content |\n"


def test_roles_are_read_from_one_line_per_page() -> None:
    roles = parse_roles(
        REPLY + "P9 | section | Not asked\nnonsense\np5 | Chapter | Odd", set(range(1, 7))
    )
    assert roles[1] == PageRole("cover", "Cooking Basics")
    assert roles[3] == PageRole("section", "Soups")
    assert roles[5] == PageRole("content", "Odd")  # an unknown role is plain content
    assert 9 not in roles  # not a page of this group


async def test_pages_are_read_in_groups_and_a_failing_group_costs_only_its_structure() -> None:
    class Flaky(FakeListChatModel):
        calls: int = 0

        def _call(self, *a, **k):  # type: ignore[no-untyped-def]
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("model down")
            return super()._call(*a, **k)

    first = "\n".join(f"p{n} | content |" for n in range(1, 7)).replace(
        "p3 | content", "p3 | section | Soups"
    )
    roles = await analyze_pages(Flaky(responses=[first]), PAGES * 2)  # 12 pages = 2 groups
    assert roles[3].role == "section" and 7 not in roles  # the second group failed: no roles


def test_sections_are_numbered_from_the_pages_the_model_called_sections() -> None:
    roles = {
        1: PageRole("cover", "Cooking Basics"),
        2: PageRole("contents"),
        3: PageRole("section", "Soups"),
        5: PageRole("section", "Salads"),
    }
    meta = structure_metadata(PAGES, roles)
    assert [(m["role"], m["section_no"], m["section"]) for m in meta.values()] == [
        ("cover", 0, ""),
        ("contents", 0, ""),
        ("section", 1, "Soups"),
        ("content", 1, "Soups"),
        ("section", 2, "Salads"),
        ("content", 2, "Salads"),
    ]
    assert {m["sections_total"] for m in meta.values()} == {2}


def test_size_tags_are_removed_from_stored_text() -> None:
    assert strip_size_tags("[size 18.5] Title\nbody [size 3] stays") == "Title\nbody [size 3] stays"


async def test_indexing_stores_the_structure_with_every_chunk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parsed = Parsed("cook", ".pdf", [Block("text", strip_size_tags(p.text), p.number)
                                     for p in PAGES], PAGES)  # fmt: skip
    monkeypatch.setattr(ingest_mod, "read_document", lambda data, name: parsed)
    files, vectors = MemoryFileStorage(), MemoryVectorStore()
    await vectors.ensure_collection("c", 8)
    from langchain_core.embeddings import DeterministicFakeEmbedding

    org, grp = uuid4(), uuid4()
    await files.put(f"{org}/p", b"x", "application/pdf")
    doc = Document(id=uuid4(), owner_id=org, group_id=grp, filename="cook.pdf",
                   content_type="application/pdf", size_bytes=1,
                   storage_path=f"{org}/p")  # fmt: skip
    reply = (
        "p1 | cover | Cooking Basics\np2 | contents |\np3 | section | Soups\n"
        "p4 | content |\np5 | section | Salads\np6 | content |"
    )
    from app.adapters.tenancy.bound import BoundFiles, BoundVectors

    await ingest_document(
        doc,
        files=BoundFiles(files, org),
        vectors=BoundVectors(vectors, "c", org, external=False),
        embeddings=DeterministicFakeEmbedding(size=8),
        structure=lambda: FakeListChatModel(responses=[reply]),
    )
    hits = await vectors.search(
        "c", [1.0] * 8, filters=SearchFilters(owner_id=org, group_id=grp), limit=20
    )
    by_page = {h.chunk.page: h.chunk for h in hits}
    assert by_page[3].metadata["section_no"] == 1 and by_page[3].metadata["sections_total"] == 2
    assert by_page[6].metadata["section"] == "Salads"
    assert "[size" not in by_page[3].text  # tags were for the model reading the pages only


def _hit(
    page: int, text: str, role: str, no: int, title: str, name: str = "cook.pdf"
) -> ScoredChunk:
    meta = {"filename": name, "chunk": page, "role": role, "section_no": no,
            "section": title, "sections_total": 2}  # fmt: skip
    c = ChunkRecord(chunk_id=uuid4(), document_id=DOC, group_id=uuid4(), owner_id=uuid4(),
                    text=text, page=page, metadata=meta)  # fmt: skip
    return ScoredChunk(chunk=c, score=1.0)


DOC = uuid4()


def test_excerpts_are_grouped_under_numbered_section_headers_and_the_outline_lists_them() -> None:
    hits = [
        _hit(2, "Contents / Soups / Salads", "contents", 0, ""),
        _hit(3, "Soups", "section", 1, "Soups"),
        _hit(4, "Tomato soup", "content", 1, "Soups"),
        _hit(5, "Salads", "section", 2, "Salads"),
    ]
    text = _context(hits, show_sources=False)
    assert text.splitlines()[0] == "(page 2, contents)"
    assert text.count("=== Section 1 of 2: Soups ===") == 1  # once for its pages
    assert "=== Section 2 of 2: Salads ===\n\n(page 5)" in text
    assert _outline(hits) == "cook.pdf (2 sections in total):\n1. Soups\n2. Salads"
    system, human = _messages(
        {"question": "second section?", "hits": hits, "outline": _outline(hits)}, False
    )  # type: ignore[arg-type]
    assert "numbered list" in system.content and human.content.startswith("Sections, in order:")


async def test_an_unreachable_model_server_is_asked_once_not_once_per_group() -> None:
    calls = 0

    class Down(FakeListChatModel):
        async def ainvoke(self, *a: object, **k: object) -> object:  # type: ignore[override]
            nonlocal calls
            calls += 1
            raise httpx.ConnectError("All connection attempts failed")

    pages = [Page(n, "text") for n in range(1, 40)]
    assert await analyze_pages(Down(responses=[""]), pages) == {}
    assert calls == 1
