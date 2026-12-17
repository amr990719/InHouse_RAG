from typing import Protocol
from uuid import UUID

from app.domain.models import ChunkRecord, ScoredChunk, SearchFilters


class VectorStore(Protocol):
    async def ensure_collection(self, name: str, dimensions: int) -> None: ...
    async def upsert(self, collection: str, chunks: list[ChunkRecord]) -> None: ...
    async def search(
        self, collection: str, query_vector: list[float], *, filters: SearchFilters, limit: int
    ) -> list[ScoredChunk]: ...
    async def delete(self, collection: str, *, filters: SearchFilters) -> None: ...

    async def ping(self) -> bool: ...

    # Operations for data sources and migration.
    async def dimensions(self, name: str) -> int | None:
        """Vector size of an existing collection, None if it does not exist."""
        ...

    async def drop_collection(self, name: str) -> None:
        """No error when it does not exist."""
        ...

    async def list_collections(self, prefix: str = "") -> list[str]:
        """Names starting with prefix."""
        ...

    async def owner_counts(self, collection: str) -> dict[UUID, int]:
        """Points per owner_id (counts only, no payload text)."""
        ...

    async def count(self, collection: str, *, filters: SearchFilters) -> int: ...
    async def contains_ids(self, collection: str, ids: list[UUID]) -> bool:
        """Whether every supplied point id exists in the collection."""
        ...

    async def delete_ids(self, collection: str, ids: list[UUID]) -> None:
        """Delete exactly these point ids; no-op for an empty list."""
        ...

    async def scroll(
        self, collection: str, *, filters: SearchFilters, limit: int, offset: object | None = None
    ) -> tuple[list[ChunkRecord], object | None]:
        """Chunks with vectors; next offset is None at the end."""
        ...
