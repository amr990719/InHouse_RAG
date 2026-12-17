"""Tenant = organizations.id. A TenantContext is built by the resolver from the database, never
from a request body, and is the only thing code needs to get tenant-bound vectors and files."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


class TenantSuspended(Exception):
    """The tenant is suspended or being deleted."""

    code = "tenant_suspended"


class DataSourceUnavailable(Exception):
    """The tenant's own vector store cannot be reached. Never falls back to the platform store."""

    code = "data_source_unavailable"


class ModelUnavailable(Exception):
    """The workspace's embedding model is not known to this instance (maybe an older pod during a
    rolling deploy). Retried with a long backoff."""

    code = "embedding_model_unavailable"


class IsolationError(Exception):
    """Data of another tenant was about to be written or returned."""


@dataclass(frozen=True)
class DataSource:
    id: UUID
    kind: str  # platform_qdrant | qdrant
    collection: str
    embedding_dimensions: int
    updated_at: datetime
    url: str = ""
    encrypted_api_key: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class TenantContext:
    tenant_id: UUID
    status: str = "active"  # active | suspended | deleting
    data_source: DataSource | None = None  # None: the tenant's own collection on the platform store
    default_agent_id: UUID | None = None
    allow_personal_agents: bool = False
    egress_policy: str = "platform_only"
    embedding_model: str | None = None  # an EmbeddingSpec key; None = platform default


@dataclass(frozen=True)
class DataSourceRecord:
    """A tenant's data source with its health. The encrypted key stays inside `source`."""

    tenant_id: UUID
    source: DataSource
    key_last4: str = ""
    status: str = "pending"  # pending | healthy | unhealthy | disabled
    last_checked_at: datetime | None = None
    last_error: str | None = None  # a fixed code, never provider text


@dataclass(frozen=True)
class AuditEntry:
    id: UUID
    actor_id: UUID
    action: str
    tenant_id: UUID | None
    details: dict[str, object]
    created_at: datetime
