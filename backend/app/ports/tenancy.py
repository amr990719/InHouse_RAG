from typing import Protocol
from uuid import UUID

from app.domain.models import ChunkRecord, EmbeddingSpec, ScoredChunk
from app.domain.tenancy import AuditEntry, DataSourceRecord, TenantContext


class TenantRepo(Protocol):
    async def get(self, tenant_id: UUID) -> TenantContext | None: ...
    async def ensure(self, tenant_id: UUID) -> None:
        """Idempotent insert of the tenant row with defaults."""
        ...

    async def list_all(self, limit: int = 200) -> list[TenantContext]: ...
    async def set_status(self, tenant_id: UUID, status: str, reason: str | None = None) -> None: ...
    async def set_default_agent(self, tenant_id: UUID, agent_id: UUID | None) -> None: ...
    async def set_egress_policy(self, tenant_id: UUID, policy: str) -> None: ...
    async def set_embedding_model(self, tenant_id: UUID, key: str | None) -> None: ...
    async def get_source(self, tenant_id: UUID) -> DataSourceRecord | None: ...
    async def save_source(self, record: DataSourceRecord) -> DataSourceRecord:
        """Creates the tenant's data source or replaces the current one (same id, new updated_at)
        and links it to the tenant."""
        ...

    async def retire_source(self, tenant_id: UUID) -> None:
        """Unlinks and disables the current source (back on the platform collection)."""
        ...

    async def mark_health(self, source_id: UUID, status: str, error: str | None) -> None: ...
    async def list_sources(self) -> list[DataSourceRecord]:
        """Current (linked) sources of every tenant."""
        ...


class AuditRepo(Protocol):
    async def add(
        self, actor_id: UUID, action: str, tenant_id: UUID | None, details: dict[str, object]
    ) -> None: ...
    async def recent(self, tenant_id: UUID | None = None, limit: int = 100) -> list[AuditEntry]: ...


class OperatorRepo(Protocol):
    async def is_operator(self, user_id: UUID) -> bool: ...
    async def grant(self, email: str) -> bool:
        """False when no user has this email."""
        ...


class TenantResolver(Protocol):
    async def resolve(
        self, tenant_id: UUID, *, allow_suspended: bool = False, fresh: bool = False
    ) -> TenantContext:
        """Raises TenantSuspended unless allow_suspended. `fresh` skips the short cache."""
        ...

    async def ensure(self, tenant_id: UUID) -> None:
        """Idempotent: creates the tenants row. Called when an organization is created."""
        ...


class TenantVectors(Protocol):
    """Bound to one tenant: there is no tenant or collection argument to get wrong."""

    async def upsert(self, chunks: list[ChunkRecord]) -> None: ...
    async def search(
        self,
        query_vector: list[float],
        *,
        group_id: UUID | None = None,
        document_id: UUID | None = None,
        group_ids: list[UUID] | None = None,
        limit: int,
    ) -> list[ScoredChunk]:
        """group_ids: only these folders; an empty list finds nothing."""
        ...

    async def delete(
        self, *, group_id: UUID | None = None, document_id: UUID | None = None
    ) -> None:
        """At least one of the two; use delete_all for the whole tenant."""
        ...

    async def delete_leftovers(self, document_id: UUID, count: int) -> None:
        """A document now has `count` chunks (0..count-1): removes the ones an earlier, longer
        split left behind."""
        ...

    async def delete_all(self) -> None: ...
    async def count(
        self, *, group_id: UUID | None = None, document_id: UUID | None = None
    ) -> int: ...
    async def contains_ids(self, ids: list[UUID]) -> bool: ...


class VectorStoreFactory(Protocol):
    async def for_tenant(
        self, ctx: TenantContext, spec: EmbeddingSpec | None = None
    ) -> TenantVectors:
        """The collection for spec (None = platform default). Created lazily.
        Raises DataSourceUnavailable when the tenant's own store is down."""
        ...

    async def for_tenant_all(self, ctx: TenantContext) -> list[tuple[str, TenantVectors]]:
        """(spec key, store) for every existing collection of the tenant; never creates.
        On a tenant's own server: the default key is the main collection, others are
        `{collection}__{key}`; nothing else on that server is listed. Sweeps (delete_all) on it only
        delete this tenant's points; no collection there is ever dropped."""
        ...


class TenantFiles(Protocol):
    """Paths follow domain.models.document_path and must start with the tenant id."""

    async def put(self, path: str, data: bytes, content_type: str) -> None: ...
    async def get(self, path: str) -> bytes: ...
    async def delete(self, path: str) -> None: ...


class FilesFactory(Protocol):
    def for_tenant(self, ctx: TenantContext) -> TenantFiles: ...
