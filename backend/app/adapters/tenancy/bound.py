from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from app.domain.models import ChunkRecord, ScoredChunk, SearchFilters
from app.domain.tenancy import DataSourceUnavailable, IsolationError, TenantContext
from app.ports.file_storage import FileStorage
from app.ports.vector_store import VectorStore

T = TypeVar("T")


def _missing(e: Exception) -> bool:
    """A "collection not found" error from any store (Qdrant 404 / message, memory KeyError)."""
    text = str(e).lower()
    return (
        isinstance(e, KeyError)
        or getattr(e, "status_code", None) == 404
        or "doesn't exist" in text
        or "not found" in text
    )


class BoundVectors:
    """One tenant's view of a vector store collection."""

    def __init__(
        self,
        store: VectorStore,
        collection: str,
        tenant_id: UUID,
        *,
        external: bool,
        on_drop: Callable[[], None] | None = None,
        recover: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._store, self._collection, self._tenant = store, collection, tenant_id
        self._external = external  # tenant-owned store: any failure means "data source down"
        # set: the collection is ours and dedicated to this tenant on the platform store. Never set
        # on a tenant's own server: there only this tenant's points are deleted.
        self._on_drop = on_drop
        self._recover = recover  # re-creates the collection if another pod dropped it

    async def _run(self, call: Callable[[], Awaitable[T]], *, heal: bool = False) -> T:
        try:
            try:
                return await call()
            except Exception as e:
                if not (heal and self._recover and _missing(e)):
                    raise
                await self._recover()  # once; a second failure is a real one
                return await call()
        except IsolationError:
            raise
        except Exception as e:
            if self._external:
                raise DataSourceUnavailable("The data source is not reachable.") from e
            raise

    async def upsert(self, chunks: list[ChunkRecord]) -> None:
        if any(c.owner_id != self._tenant for c in chunks):
            raise IsolationError("chunk belongs to another tenant")
        await self._run(lambda: self._store.upsert(self._collection, chunks), heal=True)

    async def search(
        self,
        query_vector: list[float],
        *,
        group_id: UUID | None = None,
        document_id: UUID | None = None,
        group_ids: list[UUID] | None = None,
        limit: int,
    ) -> list[ScoredChunk]:
        if group_ids is not None and not group_ids:
            return []  # nothing is readable: never fall through to an unfiltered search
        hits = await self._run(
            lambda: self._store.search(
                self._collection,
                query_vector,
                filters=SearchFilters(
                    owner_id=self._tenant,
                    group_id=group_id,
                    document_id=document_id,
                    group_ids=group_ids,
                ),
                limit=limit,
            ),
            heal=True,
        )
        if any(h.chunk.owner_id != self._tenant for h in hits):
            raise IsolationError("search returned another tenant's data")
        return hits

    async def delete(
        self, *, group_id: UUID | None = None, document_id: UUID | None = None
    ) -> None:
        if group_id is None and document_id is None:
            raise ValueError("delete needs a group or document; use delete_all")
        await self._delete(group_id, document_id)

    async def delete_leftovers(self, document_id: UUID, count: int) -> None:
        f = SearchFilters(owner_id=self._tenant, document_id=document_id, min_chunk=count)
        await self._run(lambda: self._store.delete(self._collection, filters=f))

    async def delete_all(self) -> None:
        """Whole tenant. A dedicated platform collection is dropped; on a tenant's own server
        nothing is ever dropped: only this tenant's points are deleted (the collection stays)."""
        if self._on_drop is None:
            await self._delete(None, None)
            return
        await self._run(lambda: self._store.drop_collection(self._collection))
        self._on_drop()

    async def count(self, *, group_id: UUID | None = None, document_id: UUID | None = None) -> int:
        f = SearchFilters(owner_id=self._tenant, group_id=group_id, document_id=document_id)
        return await self._run(lambda: self._store.count(self._collection, filters=f))

    async def contains_ids(self, ids: list[UUID]) -> bool:
        return await self._run(lambda: self._store.contains_ids(self._collection, ids))

    async def _delete(self, group_id: UUID | None, document_id: UUID | None) -> None:
        f = SearchFilters(owner_id=self._tenant, group_id=group_id, document_id=document_id)
        await self._run(lambda: self._store.delete(self._collection, filters=f))


class BoundFiles:
    def __init__(self, storage: FileStorage, tenant_id: UUID) -> None:
        self._storage, self._tenant = storage, tenant_id

    def _check(self, path: str) -> str:
        parts = path.replace("\\", "/").split("/")
        if path.startswith(("/", "\\")) or ".." in parts or parts[0] != str(self._tenant):
            raise IsolationError("path is outside the tenant's prefix")
        return path

    async def put(self, path: str, data: bytes, content_type: str) -> None:
        await self._storage.put(self._check(path), data, content_type)

    async def get(self, path: str) -> bytes:
        return await self._storage.get(self._check(path))

    async def delete(self, path: str) -> None:
        await self._storage.delete(self._check(path))


class FilesFactory:
    def __init__(self, storage: FileStorage) -> None:
        self._storage = storage

    def for_tenant(self, ctx: TenantContext) -> BoundFiles:
        return BoundFiles(self._storage, ctx.tenant_id)
