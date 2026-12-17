import pytest

from app.adapters.agents.embeddings import build_embedding_provider
from app.agents.errors import AgentValidationError
from app.core.config import Settings


def test_openai_embeddings_require_a_base_url() -> None:
    settings = Settings(
        embedding_provider="openai", embedding_base_url="", platform_gpu_api_key="key"
    )

    with pytest.raises(AgentValidationError, match="EMBEDDING_BASE_URL"):
        build_embedding_provider(settings)
