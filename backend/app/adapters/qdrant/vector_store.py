from typing import Any
from uuid import UUID

from qdrant_client import AsyncQdrantClient, models

from app.core.net_guard import PinnedAsyncTransport
from app.domain.models import ChunkRecord, ScoredChunk, SearchFilters


def _filter(f: SearchFilters) -> models.Filter:
    must = [models.FieldCondition(key="owner_id", match=models.MatchValue(value=str(f.owner_id)))]
    if f.group_id:
        must.append(
            models.FieldCondition(key="group_id", match=models.MatchValue(value=str(f.group_id)))
        )
    if f.document_id:
        must.append(
            models.FieldCondition(
                key="document_id", match=models.MatchValue(value=str(f.document_id))
            )
        )
    if f.group_ids is not None:  # an empty list matches nothing
        anyof = models.MatchAny(any=[str(g) for g in f.group_ids])
        must.append(models.FieldCondition(key="group_id", match=anyof))
    if f.min_chunk is not None:
        numbered = models.Range(gte=f.min_chunk)
        must.append(models.FieldCondition(key="metadata.chunk", range=numbered))
    return models.Filter(must=must)  # type: ignore[arg-type]


def create_qdrant_store(
    url: str, api_key: str, *, guard_env: str | None = None
) -> "QdrantVectorStore":
    """guard_env set: a tenant-supplied URL. Every request is checked and pinned (net_guard)."""
    extra: dict[str, Any] = {}
    if guard_env is not None:
        extra = {"transport": PinnedAsyncTransport(guard_env), "timeout": 10}
    return QdrantVectorStore(AsyncQdrantClient(url=url, api_key=api_key or None, **extra))


def _chunk(point_id: Any, pl: dict[str, Any], vector: Any = None) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=point_id,
        document_id=pl["document_id"],
        group_id=pl["group_id"],
        owner_id=pl["owner_id"],
        text=pl["text"],
        page=pl.get("page"),
        metadata=pl.get("metadata") or {},
        vector=list(vector) if isinstance(vector, list) else [],
    )


class QdrantVectorStore:
    def __init__(self, client: AsyncQdrantClient) -> None:
        self.client = client

    async def ensure_collection(self, name: str, dimensions: int) -> None:
        if await self.client.collection_exists(name):
            return
        try:
            await self.client.create_collection(
                name,
                vectors_config=models.VectorParams(
                    size=dimensions, distance=models.Distance.COSINE
                ),
            )
        except Exception:
            if not await self.client.collection_exists(name):  # lost a creation race: fine
                raise
        # owner_id is the tenant key: Qdrant co-locates each tenant's vectors.
        await self.client.create_payload_index(
            name,
            "owner_id",
            models.KeywordIndexParams(type=models.KeywordIndexType.KEYWORD, is_tenant=True),
        )
        for key in ("group_id", "document_id"):
            await self.client.create_payload_index(name, key, models.PayloadSchemaType.KEYWORD)

    async def upsert(self, collection: str, chunks: list[ChunkRecord]) -> None:
        points = [
            models.PointStruct(
                id=str(c.chunk_id),
                vector=c.vector,
                payload={
                    "owner_id": str(c.owner_id),
                    "group_id": str(c.group_id),
                    "document_id": str(c.document_id),
                    "text": c.text,
                    "page": c.page,
                    "metadata": c.metadata,
                },
            )
            for c in chunks
        ]
        await self.client.upsert(collection, points=points, wait=True)

    async def search(
        self, collection: str, query_vector: list[float], *, filters: SearchFilters, limit: int
    ) -> list[ScoredChunk]:
        res = await self.client.query_points(
            collection,
            query=query_vector,
            query_filter=_filter(filters),
            limit=limit,
            with_payload=True,
        )
        hits = []
        for p in res.points:
            hits.append(ScoredChunk(chunk=_chunk(p.id, p.payload or {}), score=p.score))
        return hits

    async def delete(self, collection: str, *, filters: SearchFilters) -> None:
        await self.client.delete(
            collection, points_selector=models.FilterSelector(filter=_filter(filters)), wait=True
        )

    async def ping(self) -> bool:
        try:
            await self.client.get_collections()
            return True
        except Exception:
            return False

    async def dimensions(self, name: str) -> int | None:
        if not await self.client.collection_exists(name):
            return None
        vectors = (await self.client.get_collection(name)).config.params.vectors
        return vectors.size if isinstance(vectors, models.VectorParams) else None

    async def drop_collection(self, name: str) -> None:
        await self.client.delete_collection(name)

    async def list_collections(self, prefix: str = "") -> list[str]:
        names = [c.name for c in (await self.client.get_collections()).collections]
        return [n for n in names if n.startswith(prefix)]

    async def owner_counts(self, collection: str) -> dict[UUID, int]:
        out: dict[UUID, int] = {}
        offset: Any = None
        while True:
            points, offset = await self.client.scroll(
                collection, limit=1000, offset=offset, with_payload=["owner_id"],
                with_vectors=False,
            )  # fmt: skip
            for p in points:
                owner = UUID(str((p.payload or {})["owner_id"]))
                out[owner] = out.get(owner, 0) + 1
            if offset is None:
                return out

    async def count(self, collection: str, *, filters: SearchFilters) -> int:
        res = await self.client.count(collection, count_filter=_filter(filters), exact=True)
        return res.count

    async def contains_ids(self, collection: str, ids: list[UUID]) -> bool:
        if not ids:
            return True
        res = await self.client.count(
            collection,
            count_filter=models.Filter(
                must=[models.HasIdCondition(has_id=[str(point_id) for point_id in ids])]
            ),
            exact=True,
        )
        return res.count == len(set(ids))

    async def delete_ids(self, collection: str, ids: list[UUID]) -> None:
        if ids:
            await self.client.delete(
                collection,
                points_selector=models.PointIdsList(points=[str(point_id) for point_id in ids]),
                wait=True,
            )

    async def scroll(
        self, collection: str, *, filters: SearchFilters, limit: int, offset: object | None = None
    ) -> tuple[list[ChunkRecord], object | None]:
        points, nxt = await self.client.scroll(
            collection,
            scroll_filter=_filter(filters),
            limit=limit,
            offset=offset,  # type: ignore[arg-type]
            with_payload=True,
            with_vectors=True,
        )
        return [_chunk(p.id, p.payload or {}, p.vector) for p in points], nxt

    async def aclose(self) -> None:
        await self.client.close()
