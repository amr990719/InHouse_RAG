from collections.abc import Callable
from typing import Protocol

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from app.domain.models import AgentConfig, AgentKind, Capability, HealthStatus


class AgentProvider(Protocol):
    id: str
    kind: AgentKind
    provider: str
    model: str
    capabilities: set[Capability]

    def chat_model(self, *, purpose: str) -> BaseChatModel: ...
    async def health_check(self) -> HealthStatus: ...


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int

    def embeddings(self) -> Embeddings: ...


# Builds a provider from a stored config and its plaintext key (None for keyless local agents).
ProviderFactory = Callable[[AgentConfig, str | None], AgentProvider]
