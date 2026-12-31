import asyncio
from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid5

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.domain.models import ChunkRecord, Document
from app.ports.tenancy import TenantFiles, TenantVectors
from app.rag.autopilot import by_rule
from app.rag.blocks import read_document
from app.rag.recipes import Recipe, cut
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
    shared: dict[str, Any] | None = None,
    recipe: Recipe | None = None,
) -> int:
    """Parse, split, embed and upsert one document. Returns the number of chunks.

    `recipe` is how to split it; without one the document's own structure decides.

    With a `structure` model, a multi-page document is read page by page for its sections first;
    `shared` keeps that result so the next embedding model of the same document does not redo it.
    """
    if shared is not None and "parsed" in shared:
        parsed = shared["parsed"]
    else:  # in a thread: a long PDF takes seconds and answers are being streamed meanwhile
        data = await files.get(doc.storage_path)
        parsed = await asyncio.to_thread(read_document, data, doc.filename)
        if shared is not None:
            shared["parsed"] = parsed
    pages = parsed.pages
    meta: dict[int, dict[str, object]] = {}
    if shared is not None and "meta" in shared:  # another model of this document already read it
        meta = shared["meta"]
    elif structure and len(pages) > 1:
        meta = structure_metadata(pages, await analyze_pages(structure(), pages))
        if shared is not None:
            shared["meta"] = meta
    pieces = cut(parsed, recipe or by_rule(parsed).recipe)
    vecs: list[list[float]] = []
    for i in range(0, len(pieces), EMBED_BATCH):
        vecs += await embeddings.aembed_documents([p.text for p in pieces[i : i + EMBED_BATCH]])
    await vectors.upsert(
        [
            ChunkRecord(
                chunk_id=chunk_id(doc.id, i),
                document_id=doc.id,
                group_id=doc.group_id,
                owner_id=doc.owner_id,
                text=p.text,
                page=p.page,
                metadata={
                    "filename": doc.filename,
                    "chunk": i,
                    **({"heading": p.heading} if p.heading else {}),
                    **({"page_to": p.page_to} if p.page_to else {}),
                    **({"row": True} if p.row else {}),
                    **(meta.get(p.page, {}) if p.page else {}),
                },
                vector=vec,
            )
            for i, (p, vec) in enumerate(zip(pieces, vecs, strict=True))
        ],
    )
    # An earlier split may have had more pieces: those would still be found by the chat.
    await vectors.delete_leftovers(doc.id, len(pieces))
    return len(pieces)
