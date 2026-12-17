import pytest

from app.rag.chunk import chunk_pages, chunk_text
from app.rag.parse import Page, ParseError, extract_pages


def make_pdf(text: str, stream: bytes | None = None) -> bytes:
    """A one-page PDF with a correct cross-reference table."""
    stream = stream or f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, xref)


def test_chunks_overlap_and_cover_the_text() -> None:
    words = " ".join(f"word{i}." for i in range(600))
    chunks = chunk_text(words, size=300, overlap=50)
    assert len(chunks) > 5 and all(len(c) <= 300 for c in chunks)
    assert chunks[0].startswith("word0.") and chunks[-1].endswith("word599.")
    assert chunks[0][-20:].split()[-1] in chunks[1]  # overlap carries context forward


def test_short_and_empty_text() -> None:
    assert chunk_text("hello") == ["hello"]
    assert chunk_text("   \n\n  ") == []


def test_parse_text_pdf_and_rejects() -> None:
    assert extract_pages(b"# Title\nbody", "n.md")[0].text.startswith("# Title")
    assert "Hello PDF world" in extract_pages(make_pdf("Hello PDF world"), "a.pdf")[0].text
    with pytest.raises(ParseError):
        extract_pages(b"%PDF garbage", "a.pdf")
    with pytest.raises(ParseError):
        extract_pages(b"   ", "a.txt")
    with pytest.raises(ParseError):
        extract_pages(b"x", "a.exe")


def test_whole_document_context_does_not_repeat_the_overlap() -> None:
    from uuid import uuid4

    from app.domain.models import ChunkRecord, ScoredChunk
    from app.workflows.chat import select_context

    doc, group, org = uuid4(), uuid4(), uuid4()

    def hit(i: int, text: str) -> ScoredChunk:
        c = ChunkRecord(chunk_id=uuid4(), document_id=doc, group_id=group, owner_id=org,
                        text=text, page=1, metadata={"filename": "a.pdf", "chunk": i})  # fmt: skip
        return ScoredChunk(chunk=c, score=1.0)

    hits = [hit(1, "2. Methods and then more text"), hit(0, "1. Intro text 2. Methods and")]
    chosen, whole = select_context(hits, limit=5, max_chars=1000)
    assert whole
    assert [h.chunk.text for h in chosen] == ["1. Intro text 2. Methods and", "then more text"]


def test_pdf_lines_in_another_size_are_tagged_and_body_text_is_not() -> None:
    stream = (
        b"BT /F1 24 Tf 20 160 Td (Report) Tj ET "
        b"BT /F1 12 Tf 20 130 Td (Intro text.) Tj ET "
        b"BT /F1 18 Tf 20 100 Td (Methods) Tj ET "
        b"BT /F1 12 Tf 20 70 Td (We asked people.) Tj ET"
    )
    (page,) = extract_pages(make_pdf("", stream), "a.pdf")
    assert page.text.splitlines() == [
        "[size 24] Report",
        "Intro text.",
        "[size 18] Methods",
        "We asked people.",
    ]


def test_chunks_keep_their_page_number() -> None:
    pages = [Page(1, "first page"), Page(2, "second page")]
    assert chunk_pages(pages) == [(1, "first page"), (2, "second page")]


def test_answer_prompt_describes_the_structure_and_sends_page_tagged_excerpts() -> None:
    from uuid import uuid4

    from app.domain.models import ChunkRecord, ScoredChunk
    from app.workflows.chat import _messages

    c = ChunkRecord(chunk_id=uuid4(), document_id=uuid4(), group_id=uuid4(), owner_id=uuid4(),
                    text="[size 18] Methods\nWe asked people.", page=7,
                    metadata={"filename": "a.pdf"})  # fmt: skip
    state = {"question": "what is the third module?", "hits": [ScoredChunk(chunk=c, score=1.0)]}
    system, human = _messages(state, show_sources=False)  # type: ignore[arg-type]
    assert "subheadings" in system.content
    assert "(page 7)" in human.content and "[size 18] Methods" in human.content
    assert "what is the third module?" in human.content


def test_document_names_are_sanitized_quoted_and_capped() -> None:
    from app.workflows.chat import _document_names

    names = ["bad\nname\x00"] + [f"file-{i}" for i in range(1, 51)]
    text = _document_names(names)

    assert '"bad name "' in text
    assert "\n" not in text and "\x00" not in text
    assert '"file-49"' in text and '"file-50"' not in text
    assert text.endswith("and 1 more")
