import logging
from typing import Protocol
from uuid import UUID

from langchain_core.embeddings import Embeddings

from app.domain.models import EmbeddingSpec, ScoredChunk
from app.ports.tenancy import TenantVectors
from app.rag.rank import Keywords, rrf

log = logging.getLogger(__name__)


class EmbeddingCatalog(Protocol):
    """What ingest and retrieval need from adapters.agents.embeddings.EmbeddingRegistry."""

    default: EmbeddingSpec

    def spec(self, key: str) -> EmbeddingSpec | None: ...
    def embeddings(self, key: str | None) -> Embeddings: ...


class EmbeddingRegistryPort(Protocol):
    async def for_tenant(self, tenant_id: UUID) -> EmbeddingCatalog: ...


def only_searched(
    vectors: list[tuple[str, TenantVectors]], keys: tuple[str, ...] | None
) -> list[tuple[str, TenantVectors]]:
    """Narrows (never widens) the collections to search; the external data source is kept."""
    return vectors if keys is None else [kv for kv in vectors if kv[0] in keys]


async def retrieve(
    question: str,
    *,
    catalog: EmbeddingCatalog,
    vectors: list[tuple[str, TenantVectors]],
    group_id: UUID | None = None,
    scope: dict[str, list[UUID]] | None = None,
    limit: int = 5,
) -> list[ScoredChunk]:
    """Vector and keyword search over the tenant's collections, merged with Reciprocal Rank Fusion.

    `scope` gives the folders to search in each collection (a chat over several folders). A
    collection that is not in it is not searched, and an empty list finds nothing.

    Each collection is searched with a query embedded by its own model; only ranks are compared
    (scores of different models are not comparable). The same chunk found in two collections
    (a reindex) counts once. Collections of models outside the catalog are skipped.
    Keywords rank the vector candidates again, so an exact name or number that is far down the
    vector list comes up. TODO(inhouse): a keyword index in Qdrant for folders with far more
    chunks than `limit`, where a rare word may not be among the candidates.
    """
    fused: dict[tuple[UUID, object], float] = {}
    chunks: dict[tuple[UUID, object], ScoredChunk] = {}
    queries: dict[str, list[float]] = {}
    for key, store in vectors:
        model = key
        if catalog.spec(model) is None:
            log.warning("skipping a collection of an unknown embedding model: %s", model)
            continue
        if scope is not None and not scope.get(key):
            continue
        if key not in queries:
            queries[key] = await catalog.embeddings(model).aembed_query(question)
        if scope is None:
            hits = await store.search(queries[key], group_id=group_id, limit=limit)
        else:
            hits = await store.search(queries[key], group_ids=scope[key], limit=limit)
        idents = [(h.chunk.document_id, h.chunk.metadata.get("chunk", h.chunk.chunk_id))
                  for h in hits]  # fmt: skip
        chunks |= {i: h for i, h in zip(idents, hits, strict=True) if i not in chunks}
        words = Keywords([h.chunk.text for h in hits]).ranking(question)
        for i, points in rrf(range(len(hits)), words).items():
            fused[idents[i]] = fused.get(idents[i], 0.0) + points
    best = sorted(fused, key=lambda i: fused[i], reverse=True)[:limit]
    return [ScoredChunk(chunk=chunks[i].chunk, score=fused[i]) for i in best]
