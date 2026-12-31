"""Amazon Bedrock as the managed chat provider and as an embedding provider (no AWS calls)."""

import os
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError, LoginRefreshRequired, NoCredentialsError
from langchain_aws import BedrockEmbeddings, ChatBedrockConverse

from app.adapters.agents.bedrock import runtime_client, use_api_key
from app.adapters.agents.embeddings import build_embedding_provider
from app.adapters.agents.factory import build_provider
from app.adapters.agents.models import make_chat_model
from app.agents.errors import (
    AgentKeyInvalidError,
    AgentKeyRevokedError,
    AgentModelNotFoundError,
    AgentPermissionError,
    AgentQuotaError,
    AgentRateLimitError,
    AgentUnavailableError,
    AgentValidationError,
    map_provider_error,
)
from app.agents.registry import platform_agents
from app.core.config import Settings
from app.domain.models import AgentConfig, AgentKind

QWEN = "qwen.qwen3-32b-v1:0"
TITAN = "amazon.titan-embed-text-v2:0"


def _settings(**kw: object) -> Settings:
    base: dict[str, object] = {
        "managed_provider": "bedrock",
        "managed_model": QWEN,
        "managed_api_key": "",
        "aws_region": "eu-north-1",
    }
    return Settings(**(base | kw))  # type: ignore[arg-type]


def test_managed_bedrock_agent_needs_no_api_key() -> None:
    managed = [c for c, _ in platform_agents(_settings()) if c.kind == AgentKind.MANAGED]
    assert len(managed) == 1
    agent = managed[0]
    assert (agent.provider, agent.model, agent.is_default) == ("bedrock", QWEN, True)
    assert agent.params == {"region": "eu-north-1", "max_tokens": 4096}


def test_other_managed_providers_still_need_a_key() -> None:
    s = _settings(managed_provider="openai", managed_model="gpt-4o-mini")
    assert not [c for c, _ in platform_agents(s) if c.kind == AgentKind.MANAGED]


def test_chat_model_uses_converse_with_region_and_output_cap() -> None:
    model = make_chat_model(
        "bedrock",
        QWEN,
        api_key=None,
        base_url=None,
        params={"region": "eu-north-1", "max_tokens": 1024, "temperature": 0},
    )
    assert isinstance(model, ChatBedrockConverse)
    assert model.model_id == QWEN
    assert model.region_name == "eu-north-1"
    assert model.max_tokens == 1024  # never left unset


def test_bedrock_is_managed_only() -> None:
    managed = AgentConfig(
        id=uuid4(), owner_user_id=None, kind=AgentKind.MANAGED, provider="bedrock", model=QWEN
    )
    assert build_provider(managed, None, ollama_base_url="http://x").provider == "bedrock"
    byok = managed.model_copy(update={"kind": AgentKind.BYOK, "owner_user_id": uuid4()})
    with pytest.raises(AgentValidationError):
        build_provider(byok, "key", ollama_base_url="http://x")


def test_titan_embeddings_send_the_configured_dimensions() -> None:
    s = Settings(
        embedding_provider="bedrock",
        embedding_model=TITAN,
        embedding_dimensions=1024,
        aws_region="eu-north-1",
    )
    provider = build_embedding_provider(s)
    emb = provider.embeddings()
    assert isinstance(emb, BedrockEmbeddings)
    assert (emb.model_id, emb.dimensions, emb.region_name) == (TITAN, 1024, "eu-north-1")
    assert provider.dimensions == 1024


def _client_error(code: str, message: str = "details") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": message}}, "Converse")


@pytest.mark.parametrize(
    ("code", "message", "expected"),
    [
        ("ThrottlingException", "Too many requests", AgentRateLimitError),
        ("ServiceQuotaExceededException", "quota", AgentQuotaError),
        ("AccessDeniedException", "not authorized", AgentPermissionError),
        ("ExpiredTokenException", "expired", AgentKeyRevokedError),
        ("UnrecognizedClientException", "bad token", AgentKeyInvalidError),
        (
            "ValidationException",
            "The provided model identifier is invalid.",
            AgentModelNotFoundError,
        ),
        ("ResourceNotFoundException", "not found", AgentModelNotFoundError),
        ("ModelTimeoutException", "timeout", AgentUnavailableError),
        # A too-long input is a validation problem, not a missing model.
        ("ValidationException", "Input is too long for requested model.", AgentUnavailableError),
    ],
)
def test_bedrock_errors_map_by_code(code: str, message: str, expected: type) -> None:
    mapped = map_provider_error(_client_error(code, message + " AKIA-secret-ish"))
    assert type(mapped) is expected
    assert "AKIA" not in str(mapped)


def test_missing_aws_credentials_are_reported_as_such() -> None:
    assert isinstance(map_provider_error(NoCredentialsError()), AgentKeyInvalidError)


def test_expired_aws_login_is_reported_as_expired() -> None:
    mapped = map_provider_error(LoginRefreshRequired())
    assert isinstance(mapped, AgentKeyRevokedError)
    assert "aws login" not in str(mapped)  # a fixed message, never the botocore text


def test_the_api_key_reaches_boto3_and_a_real_env_variable_wins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "AWS_BEARER_TOKEN_BEDROCK"
    monkeypatch.setenv(name, "from-env")  # also restores the variable after the test
    use_api_key("from-settings")
    assert os.environ[name] == "from-env"
    monkeypatch.delenv(name)
    use_api_key("")
    assert name not in os.environ
    use_api_key("from-settings")
    token = runtime_client.__wrapped__("eu-north-1")._request_signer._auth_token
    assert token.token == "from-settings"
