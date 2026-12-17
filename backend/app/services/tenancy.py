import time
from collections.abc import Callable
from uuid import UUID

from app.domain.tenancy import TenantContext, TenantSuspended
from app.ports.tenancy import TenantRepo


class TenantService:
    """Resolves a verified TenantContext from the database (tenant id comes from a folder or
    document owner, never from a request body). A short cache keeps hot paths cheap; chat passes
    fresh=True so a suspension takes effect on the next message."""

    def __init__(
        self, repo: TenantRepo, ttl: float = 5.0, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._repo, self._ttl, self._clock = repo, ttl, clock
        self.repo = repo  # for the services next to it (admin, data sources)
        self._cache: dict[UUID, tuple[float, TenantContext]] = {}

    async def resolve(
        self, tenant_id: UUID, *, allow_suspended: bool = False, fresh: bool = False
    ) -> TenantContext:
        hit = self._cache.get(tenant_id)
        if fresh or hit is None or hit[0] < self._clock():
            ctx = await self._repo.get(tenant_id) or TenantContext(tenant_id=tenant_id)
            self._cache[tenant_id] = (self._clock() + self._ttl, ctx)
        else:
            ctx = hit[1]
        if ctx.status != "active" and not allow_suspended:
            raise TenantSuspended
        return ctx

    def invalidate(self, tenant_id: UUID) -> None:
        self._cache.pop(tenant_id, None)

    async def ensure(self, tenant_id: UUID) -> None:
        """Idempotent. Called when an organization is created."""
        await self._repo.ensure(tenant_id)
        self.invalidate(tenant_id)

    async def set_status(self, tenant_id: UUID, status: str, reason: str | None = None) -> None:
        await self._repo.set_status(tenant_id, status, reason)
        self.invalidate(tenant_id)

    async def set_default_agent(self, tenant_id: UUID, agent_id: UUID | None) -> None:
        await self._repo.set_default_agent(tenant_id, agent_id)
        self.invalidate(tenant_id)

    async def set_egress_policy(self, tenant_id: UUID, policy: str) -> None:
        await self._repo.set_egress_policy(tenant_id, policy)
        self.invalidate(tenant_id)

    async def set_embedding_model(self, tenant_id: UUID, key: str | None) -> None:
        await self._repo.set_embedding_model(tenant_id, key)
        self.invalidate(tenant_id)

        self.invalidate(tenant_id)
