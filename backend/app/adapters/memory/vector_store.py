import math
from uuid import UUID

from app.domain.models import ChunkRecord, ScoredChunk, SearchFilters


def _cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / (na * nb) if na and nb else 0.0


def _matches(c: ChunkRecord, f: SearchFilters) -> bool:
    return (
        c.owner_id == f.owner_id
        and (f.group_id is None or c.group_id == f.group_id)
        and (f.group_ids is None or c.group_id in f.group_ids)
        and (f.min_chunk is None or int(c.metadata.get("chunk", -1)) >= f.min_chunk)
        and (f.document_id is None or c.document_id == f.document_id)
    )


class MemoryVectorStore:
    def __init__(self) -> None:
        self.dims: dict[str, int] = {}
        self.points: dict[str, dict[UUID, ChunkRecord]] = {}

    async def ensure_collection(self, name: str, dimensions: int) -> None:
        self.dims[name] = dimensions
        self.points.setdefault(name, {})

    async def upsert(self, collection: str, chunks: list[ChunkRecord]) -> None:
        for c in chunks:
            if len(c.vector) != self.dims[collection]:
                raise ValueError("vector dimension mismatch")
            self.points[collection][c.chunk_id] = c

    async def search(
        self, collection: str, query_vector: list[float], *, filters: SearchFilters, limit: int
    ) -> list[ScoredChunk]:
        hits = [
            ScoredChunk(chunk=c, score=_cosine(query_vector, c.vector))
            for c in self.points[collection].values()
            if _matches(c, filters)
        ]
        return sorted(hits, key=lambda h: h.score, reverse=True)[:limit]

    async def delete(self, collection: str, *, filters: SearchFilters) -> None:
        pts = self.points[collection]
        for cid in [cid for cid, c in pts.items() if _matches(c, filters)]:
            del pts[cid]

    async def ping(self) -> bool:
        return True

    async def dimensions(self, name: str) -> int | None:
        return self.dims.get(name)

    async def drop_collection(self, name: str) -> None:
        self.dims.pop(name, None)
        self.points.pop(name, None)

    async def list_collections(self, prefix: str = "") -> list[str]:
        return [n for n in self.points if n.startswith(prefix)]

    async def owner_counts(self, collection: str) -> dict[UUID, int]:
        out: dict[UUID, int] = {}
        for c in self.points.get(collection, {}).values():
            out[c.owner_id] = out.get(c.owner_id, 0) + 1
        return out

    async def count(self, collection: str, *, filters: SearchFilters) -> int:
        return sum(1 for c in self.points[collection].values() if _matches(c, filters))

    async def contains_ids(self, collection: str, ids: list[UUID]) -> bool:
        return all(point_id in self.points[collection] for point_id in ids)

    async def delete_ids(self, collection: str, ids: list[UUID]) -> None:
        points = self.points[collection]
        for point_id in ids:
            points.pop(point_id, None)

    async def scroll(
        self, collection: str, *, filters: SearchFilters, limit: int, offset: object | None = None
    ) -> tuple[list[ChunkRecord], object | None]:
        start = int(offset) if isinstance(offset, int) else 0
        rows = [c for c in self.points[collection].values() if _matches(c, filters)]
        page = rows[start : start + limit]
        return page, (start + limit if start + limit < len(rows) else None)
