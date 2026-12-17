import asyncio
from uuid import UUID, uuid4

from app.agents.errors import AgentNotFoundError, AgentValidationError
from app.agents.registry import AgentRegistry
from app.core import net_guard
from app.core.crypto import KeyCipher, last4
from app.domain.billing import Limit
from app.domain.models import BYOK_PROVIDERS, AgentConfig, AgentKind, utcnow
from app.ports.agents import ProviderFactory
from app.ports.repositories import AgentConfigRepo
from app.services.access import AccessService, Forbidden, NotFound
from app.services.plans import PlanService


def validate_base_url(url: str, environment: str) -> None:
    """Blocking (DNS lookup): call through asyncio.to_thread."""
    try:
        net_guard.check_url(url, environment)
    except net_guard.UnsafeURLError as e:
        raise AgentValidationError(str(e)) from None


class AgentService:
    def __init__(
        self,
        configs: AgentConfigRepo,
        registry: AgentRegistry,
        access: AccessService,
        cipher: KeyCipher,
        factory: ProviderFactory,
        environment: str,
        plans: PlanService | None = None,
    ) -> None:
        self._configs, self._registry, self._access, self._cipher = (
            configs,
            registry,
            access,
            cipher,
        )
        self._factory, self._environment = factory, environment
        self._plans = plans

    async def list(self, user_id: UUID) -> list[AgentConfig]:
        return await self._registry.list_for_user(user_id)

    async def create(
        self,
        user_id: UUID,
        *,
        kind: AgentKind,
        provider: str,
        model: str,
        api_key: str,
        base_url: str | None,
        is_default: bool,
        org_id: UUID | None = None,
        consent: bool = False,
    ) -> AgentConfig:
        if org_id is not None:  # the workspace's own model: its admins only
            await self._access.org_role(user_id, org_id, admin=True)
            if kind == AgentKind.BYOK and not consent:  # the admin confirms the data flow
                raise AgentValidationError(
                    "Confirm that document excerpts and questions may be sent to this provider."
                )
            is_default = False
        elif await self._access.workspace_id(user_id) != user_id:
            raise Forbidden  # company users have no personal agents; self-signup users do
        if kind == AgentKind.BYOK:
            if provider not in BYOK_PROVIDERS:
                raise AgentValidationError(f"Unsupported provider: {provider}")
            base_url = None
        elif kind == AgentKind.CUSTOM_ENDPOINT:
            if not base_url:
                raise AgentValidationError("A base URL is required for a custom endpoint.")
            if self._plans:  # a personal account's tenant id is the user id
                await self._plans.check(org_id or user_id, Limit.CUSTOM_LLM)
            await asyncio.to_thread(validate_base_url, base_url, self._environment)
            provider = "custom"
        else:
            raise AgentValidationError("Only BYOK and custom endpoint agents can be added.")

        config = AgentConfig(
            id=uuid4(),
            owner_user_id=user_id,
            org_id=org_id,
            kind=kind,
            provider=provider,
            model=model,
            base_url=base_url,
        )
        config = config.model_copy(
            update={
                "encrypted_api_key": self._cipher.encrypt(api_key),
                "key_last4": last4(api_key),
            }
        )
        if is_default:
            await self._clear_defaults(user_id)
            config = config.model_copy(update={"is_default": True})
        return await self._configs.create(config)

    async def _own(self, user_id: UUID, agent_id: UUID) -> AgentConfig:
        config = await self._configs.get(agent_id)
        if config is None or config.owner_user_id is None:
            raise AgentNotFoundError("Agent not found.")
        if config.org_id is not None:  # the workspace's agent: its admins only, whoever created it
            try:
                await self._access.org_role(user_id, config.org_id, admin=True)
            except NotFound:
                raise AgentNotFoundError("Agent not found.") from None
        elif config.owner_user_id != user_id:
            raise AgentNotFoundError("Agent not found.")
        return config

    async def _clear_defaults(self, user_id: UUID) -> None:
        for c in await self._configs.list_for_user(user_id, []):
            if c.is_default:
                await self._configs.save(c.model_copy(update={"is_default": False}))

    async def test(self, user_id: UUID, agent_id: UUID) -> tuple[bool, str, AgentConfig]:
        platform = {c.id: c for c in self._registry.platform_configs()}
        config = platform.get(agent_id) or await self._own(user_id, agent_id)
        status = await self._registry.provider_for(config).health_check()
        if status.ok and config.owner_user_id is not None:
            config = await self._configs.save(
                config.model_copy(update={"last_verified_at": utcnow()})
            )
        return status.ok, status.detail, config

    async def update(
        self, user_id: UUID, agent_id: UUID, *, is_default: bool | None, api_key: str | None
    ) -> AgentConfig:
        config = await self._own(user_id, agent_id)
        changes: dict[str, object] = {}
        if api_key:
            changes.update(
                encrypted_api_key=self._cipher.encrypt(api_key),
                key_last4=last4(api_key),
            )
        if is_default is not None:
            if is_default:
                await self._clear_defaults(user_id)
            changes["is_default"] = is_default
        return await self._configs.save(config.model_copy(update=changes))

    async def delete(self, user_id: UUID, agent_id: UUID) -> None:
        config = await self._own(user_id, agent_id)
        if config.owner_user_id is None or not await self._configs.delete(
            config.owner_user_id, agent_id
        ):
            raise AgentNotFoundError("Agent not found.")
