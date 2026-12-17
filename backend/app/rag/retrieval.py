import logging
from typing import Protocol
from uuid import UUID

from langchain_core.embeddings import Embeddings

from app.domain.models import EmbeddingSpec, ScoredChunk
from app.ports.tenancy import TenantVectors

log = logging.getLogger(__name__)

RRF_K = 60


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
    limit: int = 5,
) -> list[ScoredChunk]:
    """Vector search over every collection of the tenant, merged with Reciprocal Rank Fusion.

    Each collection is searched with a query embedded by its own model; only ranks are compared
    (scores of different models are not comparable). The same chunk found in two collections
    (a reindex) counts once. Collections of models outside the catalog are skipped.
    TODO(inhouse): hybrid (keyword + vector) search.
    """
    fused: dict[tuple[UUID, object], float] = {}
    chunks: dict[tuple[UUID, object], ScoredChunk] = {}
    queries: dict[str, list[float]] = {}
    for key, store in vectors:
        model = key
        if catalog.spec(model) is None:
            log.warning("skipping a collection of an unknown embedding model: %s", model)
            continue
        if key not in queries:
            queries[key] = await catalog.embeddings(model).aembed_query(question)
        hits = await store.search(queries[key], group_id=group_id, limit=limit)
        for rank, h in enumerate(hits, 1):
            c = h.chunk
            ident = (c.document_id, c.metadata.get("chunk", c.chunk_id))
            fused[ident] = fused.get(ident, 0.0) + 1.0 / (RRF_K + rank)
            chunks.setdefault(ident, h)
    best = sorted(fused, key=lambda i: fused[i], reverse=True)[:limit]
    return [ScoredChunk(chunk=chunks[i].chunk, score=fused[i]) for i in best]
