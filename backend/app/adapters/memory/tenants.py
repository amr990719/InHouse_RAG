from dataclasses import replace
from uuid import UUID, uuid4

from app.domain.models import utcnow
from app.domain.tenancy import AuditEntry, DataSourceRecord, TenantContext
from app.ports.repositories import UserRepo


class MemoryTenantRepo:
    """Every organization is an active tenant unless a test or admin says otherwise."""

    def __init__(self) -> None:
        self.tenants: dict[UUID, TenantContext] = {}
        self.sources: dict[UUID, DataSourceRecord] = {}  # by tenant: the linked source

    async def get(self, tenant_id: UUID) -> TenantContext | None:
        found = self.tenants.get(tenant_id)
        if found is None:
            return TenantContext(tenant_id=tenant_id)
        rec = self.sources.get(tenant_id)
        return replace(found, data_source=rec.source if rec else found.data_source)

    async def ensure(self, tenant_id: UUID) -> None:
        self.tenants.setdefault(tenant_id, TenantContext(tenant_id=tenant_id))

    async def list_all(self, limit: int = 200) -> list[TenantContext]:
        return list(self.tenants.values())[:limit]

    async def _update(self, tenant_id: UUID, **changes: object) -> None:
        await self.ensure(tenant_id)
        self.tenants[tenant_id] = replace(self.tenants[tenant_id], **changes)  # type: ignore[arg-type]

    async def set_status(self, tenant_id: UUID, status: str, reason: str | None = None) -> None:
        await self._update(tenant_id, status=status)

    async def set_default_agent(self, tenant_id: UUID, agent_id: UUID | None) -> None:
        await self._update(tenant_id, default_agent_id=agent_id)

    async def set_egress_policy(self, tenant_id: UUID, policy: str) -> None:
        await self._update(tenant_id, egress_policy=policy)

    async def set_embedding_model(self, tenant_id: UUID, key: str | None) -> None:
        await self._update(tenant_id, embedding_model=key)

    async def get_source(self, tenant_id: UUID) -> DataSourceRecord | None:
        return self.sources.get(tenant_id)

    async def save_source(self, record: DataSourceRecord) -> DataSourceRecord:
        current = self.sources.get(record.tenant_id)
        source = replace(
            record.source, id=current.source.id if current else record.source.id,
            updated_at=utcnow(),
        )  # fmt: skip
        saved = replace(record, source=source)
        self.sources[record.tenant_id] = saved
        await self.ensure(record.tenant_id)
        return saved

    async def retire_source(self, tenant_id: UUID) -> None:
        self.sources.pop(tenant_id, None)
        if tenant_id in self.tenants:
            self.tenants[tenant_id] = replace(self.tenants[tenant_id], data_source=None)

    async def mark_health(self, source_id: UUID, status: str, error: str | None) -> None:
        for t, rec in self.sources.items():
            if rec.source.id == source_id:
                self.sources[t] = replace(
                    rec, status=status, last_error=error, last_checked_at=utcnow()
                )

    async def list_sources(self) -> list[DataSourceRecord]:
        return list(self.sources.values())


class MemoryAuditRepo:
    def __init__(self) -> None:
        self.entries: list[AuditEntry] = []

    async def add(
        self, actor_id: UUID, action: str, tenant_id: UUID | None, details: dict[str, object]
    ) -> None:
        self.entries.append(AuditEntry(uuid4(), actor_id, action, tenant_id, details, utcnow()))

    async def recent(self, tenant_id: UUID | None = None, limit: int = 100) -> list[AuditEntry]:
        rows = [e for e in reversed(self.entries) if tenant_id in (None, e.tenant_id)]
        return rows[:limit]


class MemoryOperatorRepo:
    def __init__(self, users: UserRepo) -> None:
        self._users = users
        self.operators: set[UUID] = set()

    async def is_operator(self, user_id: UUID) -> bool:
        return user_id in self.operators

    async def grant(self, email: str) -> bool:
        user = await self._users.get_by_email(email)
        if user is None:
            return False
        self.operators.add(user.id)
        return True
