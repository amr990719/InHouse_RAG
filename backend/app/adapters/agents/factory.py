from functools import partial

from app.adapters.agents.provider import LangChainAgent
from app.agents.errors import AgentValidationError
from app.domain.models import (
    BYOK_PROVIDERS,
    KEYLESS_PROVIDERS,
    MANAGED_PROVIDERS,
    AgentConfig,
    AgentKind,
)
from app.ports.agents import AgentProvider, ProviderFactory


def build_provider(
    config: AgentConfig, api_key: str | None, *, ollama_base_url: str
) -> AgentProvider:
    """Validates the kind/provider combination, then builds the provider."""
    base_url = config.base_url
    match config.kind:
        case AgentKind.LOCAL:
            if config.provider not in ("ollama", "openai_compatible"):
                raise AgentValidationError(
                    "Local agents use Ollama or an OpenAI-compatible server."
                )
            if config.provider == "ollama":
                base_url = base_url or ollama_base_url
        case AgentKind.MANAGED | AgentKind.BYOK:
            # Users bring keys only for BYOK providers; Bedrock is a platform (managed) option.
            allowed = MANAGED_PROVIDERS if config.kind == AgentKind.MANAGED else BYOK_PROVIDERS
            if config.provider not in allowed:
                raise AgentValidationError(f"Unsupported provider: {config.provider}")
            if not api_key and config.provider not in KEYLESS_PROVIDERS:
                raise AgentValidationError("An API key is required.")
        case AgentKind.PLATFORM_GPU:
            if config.provider != "vllm" or not base_url:
                raise AgentValidationError("The platform GPU agent needs a base URL.")
        case AgentKind.CUSTOM_ENDPOINT:
            if config.provider != "custom" or not base_url:
                raise AgentValidationError("A custom endpoint needs a base URL.")
    return LangChainAgent(config, api_key, base_url)


def make_provider_factory(ollama_base_url: str) -> ProviderFactory:
    return partial(build_provider, ollama_base_url=ollama_base_url)
