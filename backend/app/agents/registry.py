from uuid import NAMESPACE_URL, UUID, uuid5

from app.agents.errors import (
    AgentCapabilityError,
    AgentEgressBlockedError,
    AgentNotFoundError,
    AgentUnavailableError,
)
from app.core.config import Settings
from app.core.crypto import KeyCipher
from app.domain.models import (
    KEYLESS_PROVIDERS,
    MANAGED_PROVIDERS,
    AgentConfig,
    AgentKind,
    AgentTask,
    Capability,
    OrgKind,
)
from app.ports.agents import AgentProvider, ProviderFactory
from app.ports.repositories import AgentConfigRepo, GroupRepo, OrgRepo
from app.ports.tenancy import TenantResolver

TASK_CAPABILITIES: dict[AgentTask, set[Capability]] = {
    AgentTask.ROUTER: {Capability.CHAT},
    AgentTask.GUARDRAIL: {Capability.CHAT},
    AgentTask.ANSWER: {Capability.CHAT, Capability.STREAMING},
    AgentTask.GENERATION: {Capability.CHAT, Capability.STRUCTURED_OUTPUT},
}

_LOCAL_ID = uuid5(NAMESPACE_URL, "inhouse:platform:local")
_MANAGED_ID = uuid5(NAMESPACE_URL, "inhouse:platform:managed")
_GPU_ID = uuid5(NAMESPACE_URL, "inhouse:platform:gpu")
# Platform agents that send text to a third party; blocked by egress_policy platform_only. A
# company's own agents are not: its admin added them and confirmed the data flow.
THIRD_PARTY_KINDS = {AgentKind.BYOK, AgentKind.MANAGED}
_EGRESS_MSG = (
    "This model sends text to a third party, which the company policy (platform models only) "
    "blocks. An admin can allow it in the company's egress policy."
)


def platform_agents(s: Settings) -> list[tuple[AgentConfig, str | None]]:
    """Platform agents come from env, so they need no database rows. The default is listed first."""
    agents: list[tuple[AgentConfig, str | None]] = []
    gpu_url, gpu_model = (
        getattr(s, "platform_gpu_base_url", ""),
        getattr(s, "platform_gpu_model", ""),
    )
    if gpu_url and gpu_model:  # our own vLLM node, OpenAI-compatible: the default when present
        gpu = AgentConfig(
            id=_GPU_ID,
            owner_user_id=None,
            kind=AgentKind.PLATFORM_GPU,
            provider="vllm",
            model=gpu_model,
            base_url=gpu_url,
            is_default=True,
        )
        agents.append((gpu, getattr(s, "platform_gpu_api_key", "") or None))
    keyless = s.managed_provider in KEYLESS_PROVIDERS  # Bedrock: the server's AWS credentials
    if (
        s.managed_provider in MANAGED_PROVIDERS
        and s.managed_model
        and (s.managed_api_key or keyless)
    ):
        params: dict[str, object] = {}
        if s.managed_provider == "bedrock":
            params = {
                "region": getattr(s, "aws_region", "") or None,
                "max_tokens": getattr(s, "bedrock_max_tokens", 4096),
            }
        managed = AgentConfig(
            id=_MANAGED_ID,
            owner_user_id=None,
            kind=AgentKind.MANAGED,
            provider=s.managed_provider,
            model=s.managed_model,
            params=params,
            is_default=not agents,
        )
        agents.append((managed, s.managed_api_key or None))
    local = AgentConfig(
        id=_LOCAL_ID,
        owner_user_id=None,
        kind=AgentKind.LOCAL,
        provider="ollama",
        model=s.platform_local_model,
        is_default=not agents,
    )
    agents.append((local, None))
    extras = [m.strip() for m in getattr(s, "platform_local_extra_models", "").split(",")]
    for model in dict.fromkeys(m for m in extras if m and m != s.platform_local_model):
        extra = local.model_copy(
            update={
                "id": uuid5(NAMESPACE_URL, f"inhouse:platform:local:{model}"),
                "model": model,
                "is_default": False,
            }
        )
        agents.append((extra, None))
    return agents


class AgentRegistry:
    def __init__(
        self,
        configs: AgentConfigRepo,
        groups: GroupRepo,
        orgs: OrgRepo,
        cipher: KeyCipher,
        factory: ProviderFactory,
        settings: Settings,
        tenants: TenantResolver | None = None,
    ) -> None:
        self._configs, self._groups, self._orgs, self._cipher = configs, groups, orgs, cipher
        self._factory, self._tenants = factory, tenants
        self._platform = platform_agents(settings)

    def platform_configs(self) -> list[AgentConfig]:
        return [c for c, _ in self._platform]

    async def _own(self, user_id: UUID) -> list[AgentConfig]:
        """The workspace's agents. In a company that is only its org agents (no personal ones); a
        self-signup user's workspace is their own, so their personal agents count."""
        orgs = await self._orgs.list_for_user(user_id)
        company = next((o.id for o, _ in orgs if o.kind == OrgKind.COMPANY), None)
        if company is None:
            return await self._configs.list_for_user(user_id, [user_id])
        return [
            c for c in await self._configs.list_for_user(user_id, [company]) if c.org_id == company
        ]

    async def list_for_user(self, user_id: UUID) -> list[AgentConfig]:
        return self.platform_configs() + await self._own(user_id)

    def provider_for(self, config: AgentConfig) -> AgentProvider:
        key: str | None = None
        if config.owner_user_id is None:
            key = next((k for c, k in self._platform if c.id == config.id), None)
        elif config.encrypted_api_key:
            key = self._cipher.decrypt(config.encrypted_api_key)
        return self._factory(config, key)

    async def resolve(
        self,
        user_id: UUID,
        group_id: UUID | None,
        task: AgentTask,
        *,
        preferred: UUID | None = None,
        org_id: UUID | None = None,
    ) -> AgentProvider:
        """Requested agent, else the group's, else the user's default, else the platform default.
        A chat over several folders has no group; org_id then says whose policy applies."""
        config = await self._pick(user_id, group_id, preferred, org_id)
        provider = self.provider_for(config)
        missing = TASK_CAPABILITIES[task] - provider.capabilities
        if missing:
            names = ", ".join(sorted(m.value for m in missing))
            raise AgentCapabilityError(
                f"The selected agent ({provider.model}) does not support: {names}."
            )
        return provider

    async def blocked_ids(self, user_id: UUID) -> set[UUID]:
        """Agents the user's company policy (platform_only) keeps chat from using."""
        company = next(
            (o.id for o, _ in await self._orgs.list_for_user(user_id) if o.kind == OrgKind.COMPANY),
            None,
        )
        if company is None or self._tenants is None:
            return set()
        tenant = await self._tenants.resolve(company, allow_suspended=True)
        if tenant.egress_policy != "platform_only":
            return set()
        return {c.id for c in self.platform_configs() if c.kind in THIRD_PARTY_KINDS}

    async def _is_company(self, org_id: UUID) -> bool:
        # Personal accounts are one person's own BYOK space; the policy is for companies.
        org = await self._orgs.get(org_id)
        return org is not None and org.kind == OrgKind.COMPANY

    async def _pick(
        self,
        user_id: UUID,
        group_id: UUID | None,
        preferred: UUID | None,
        org_id: UUID | None = None,
    ) -> AgentConfig:
        own = await self._own(user_id)
        group = await self._groups.get(group_id) if group_id is not None else None
        owner = group.owner_id if group else org_id
        if owner:  # only that org's agents and the user's personal ones; never another org's
            own = [c for c in own if c.org_id == owner or c.org_id is None]
        platform = self.platform_configs()
        before = {c.id for c in platform + own}
        tenant = None
        if owner and self._tenants:
            tenant = await self._tenants.resolve(owner, allow_suspended=True)
            if tenant.egress_policy == "platform_only" and await self._is_company(owner):
                platform = [c for c in platform if c.kind not in THIRD_PARTY_KINDS]
                # the company's own agents stay: its admin added them and confirmed the data flow
        allowed = {c.id: c for c in platform + own}
        blocked = before - allowed.keys()  # hidden by egress_policy, not missing
        if preferred is not None:
            if preferred not in allowed:
                if preferred in blocked:
                    raise AgentEgressBlockedError(_EGRESS_MSG)
                raise AgentNotFoundError("Agent not found.")
            return allowed[preferred]
        if group and group.agent_config_id:
            chosen = allowed.get(group.agent_config_id)
            if chosen:
                return chosen
            if group.agent_config_id in blocked:
                raise AgentEgressBlockedError(_EGRESS_MSG)
            if await self._configs.get(group.agent_config_id):  # exists but not usable here
                raise AgentNotFoundError("Agent not found.")
        if tenant and tenant.default_agent_id in allowed:
            return allowed[tenant.default_agent_id]
        default = next((c for c in own if c.is_default), None)
        if default:
            return default
        if platform:
            return next((c for c in platform if c.is_default), platform[0])
        raise AgentUnavailableError("No agent is available.")
