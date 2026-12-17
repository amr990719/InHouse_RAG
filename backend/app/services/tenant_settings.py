from uuid import UUID

from app.agents.errors import AgentNotFoundError
from app.agents.registry import AgentRegistry
from app.ports.repositories import AgentConfigRepo
from app.services.tenancy import TenantService

EGRESS_POLICIES = ("platform_only", "any")


class TenantSettingsService:
    """Admin settings of a tenant. Callers check the role first (AccessService)."""

    def __init__(self, tenants: TenantService, agents: AgentConfigRepo, registry: AgentRegistry):
        self._tenants, self._agents, self._registry = tenants, agents, registry

    async def set_default_agent(self, org_id: UUID, agent_id: UUID | None) -> None:
        """Only a platform agent or an agent of this same organization; anything else is 404."""
        if agent_id is not None and agent_id not in {
            c.id for c in self._registry.platform_configs()
        }:
            config = await self._agents.get(agent_id)
            if config is None or config.org_id != org_id:
                raise AgentNotFoundError("Agent not found.")
        await self._tenants.set_default_agent(org_id, agent_id)

    async def set_egress_policy(self, org_id: UUID, policy: str) -> None:
        if policy not in EGRESS_POLICIES:
            raise ValueError(policy)
        await self._tenants.set_egress_policy(org_id, policy)
