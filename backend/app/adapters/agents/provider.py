from typing import Any

from langchain_core.language_models import BaseChatModel

from app.adapters.agents.models import make_chat_model
from app.agents.errors import AgentError, map_provider_error
from app.domain.models import (
    BYOK_PROVIDERS,
    AgentConfig,
    AgentKind,
    Capability,
    HealthStatus,
)

_ALL = {
    Capability.CHAT,
    Capability.STREAMING,
    Capability.TOOL_CALLING,
    Capability.STRUCTURED_OUTPUT,
}
_BASIC = {Capability.CHAT, Capability.STREAMING}


def default_capabilities(config: AgentConfig) -> set[Capability]:
    """Known hosted providers support everything. Unknown servers can declare more in params."""
    if config.provider in BYOK_PROVIDERS:
        return set(_ALL)
    declared = {Capability(c) for c in config.params.get("capabilities", [])}
    base = _BASIC | {Capability.TOOL_CALLING} if config.provider == "ollama" else set(_BASIC)
    return base | declared


class LangChainAgent:
    """AgentProvider for all four kinds: they differ only in config, not in behaviour."""

    def __init__(self, config: AgentConfig, api_key: str | None, base_url: str | None) -> None:
        self._config = config
        self._api_key = api_key
        self._base_url = base_url
        self.id = str(config.id)
        self.kind: AgentKind = config.kind
        self.provider = config.provider
        self.model = config.model
        self.capabilities = default_capabilities(config)

    def chat_model(self, *, purpose: str) -> BaseChatModel:
        # A cheaper model can be set per task: params = {"task_models": {"router": "..."}}
        task_models: dict[str, Any] = self._config.params.get("task_models", {})
        return make_chat_model(
            self.provider,
            task_models.get(purpose, self.model),
            api_key=self._api_key,
            base_url=self._base_url,
            params=self._config.params,
        )

    async def health_check(self) -> HealthStatus:
        try:
            await self.chat_model(purpose="health").ainvoke("Reply with OK.")
        except AgentError as e:
            return HealthStatus(ok=False, detail=str(e))
        except Exception as e:
            return HealthStatus(ok=False, detail=str(map_provider_error(e)))
        return HealthStatus(ok=True)
