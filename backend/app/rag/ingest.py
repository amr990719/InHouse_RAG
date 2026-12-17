from collections.abc import Callable
from uuid import UUID, uuid5

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.domain.models import ChunkRecord, Document
from app.ports.tenancy import TenantFiles, TenantVectors
from app.rag.chunk import chunk_pages
from app.rag.parse import Page, extract_pages, strip_size_tags
from app.rag.structure import analyze_pages, structure_metadata

EMBED_BATCH = 32


def chunk_id(document_id: UUID, index: int) -> UUID:
    """Deterministic, so a retried job overwrites its own points instead of duplicating them."""
    return uuid5(document_id, str(index))


async def ingest_document(
    doc: Document,
    *,
    files: TenantFiles,
    vectors: TenantVectors,
    embeddings: Embeddings,
    structure: Callable[[], BaseChatModel] | None = None,
    shared: dict[str, dict[int, dict[str, object]]] | None = None,
) -> int:
    """Parse, chunk, embed and upsert one document. Returns the number of chunks.

    With a `structure` model, a multi-page document is read page by page for its sections first;
    `shared` keeps that result so the next embedding model of the same document does not redo it.
    """
    pages = extract_pages(await files.get(doc.storage_path), doc.filename)
    meta: dict[int, dict[str, object]] = {}
    if shared is not None and "meta" in shared:  # another model of this document already read it
        meta = shared["meta"]
    elif structure and len(pages) > 1:
        meta = structure_metadata(pages, await analyze_pages(structure(), pages))
        if shared is not None:
            shared["meta"] = meta
    pieces = chunk_pages([Page(p.number, strip_size_tags(p.text)) for p in pages])
    vecs: list[list[float]] = []
    for i in range(0, len(pieces), EMBED_BATCH):
        vecs += await embeddings.aembed_documents([t for _, t in pieces[i : i + EMBED_BATCH]])
    await vectors.upsert(
        [
            ChunkRecord(
                chunk_id=chunk_id(doc.id, i),
                document_id=doc.id,
                group_id=doc.group_id,
                owner_id=doc.owner_id,
                text=text,
                page=page,
                metadata={"filename": doc.filename, "chunk": i, **meta.get(page, {})},
                vector=vec,
            )
            for i, ((page, text), vec) in enumerate(zip(pieces, vecs, strict=True))
        ],
    )
    return len(pieces)
