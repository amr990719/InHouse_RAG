from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.adapters.agents import models as agent_models
from app.adapters.agents.factory import build_provider
from app.agents.errors import (
    AgentAuthError,
    AgentRateLimitError,
    AgentUnavailableError,
    AgentValidationError,
    agent_errors,
    map_provider_error,
)
from app.agents.policy import CreditPolicy
from app.agents.usage import UsageCallback
from app.core.crypto import CryptoConfigError, FernetCipher, last4
from app.domain.models import AgentConfig, AgentKind, Capability


def _cfg(kind: AgentKind, provider: str, **kw) -> AgentConfig:  # type: ignore[no-untyped-def]
    return AgentConfig(
        id=uuid4(), owner_user_id=uuid4(), kind=kind, provider=provider, model="m", **kw
    )


# crypto
def test_cipher_roundtrip_and_ciphertext_hides_plaintext() -> None:
    c = FernetCipher(Fernet.generate_key().decode())
    token = c.encrypt("sk-secret-value-1234")
    assert b"secret" not in token and c.decrypt(token) == "sk-secret-value-1234"
    assert last4("sk-secret-value-1234") == "1234"


def test_cipher_without_master_key_fails_clearly() -> None:
    with pytest.raises(CryptoConfigError):
        FernetCipher("").encrypt("x")
    token = FernetCipher(Fernet.generate_key().decode()).encrypt("x")
    with pytest.raises(CryptoConfigError):
        FernetCipher(Fernet.generate_key().decode()).decrypt(token)


# error mapping
class _Status(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__("Incorrect API key provided: sk-leaky-1234567890")
        self.status_code = status_code


def test_provider_errors_map_to_ours_without_copying_text() -> None:
    assert isinstance(map_provider_error(_Status(401)), AgentAuthError)
    assert isinstance(map_provider_error(_Status(429)), AgentRateLimitError)
    assert isinstance(map_provider_error(_Status(503)), AgentUnavailableError)
    assert isinstance(map_provider_error(httpx.ConnectError("x")), AgentUnavailableError)
    assert "sk-leaky" not in str(map_provider_error(_Status(401)))
    with pytest.raises(AgentAuthError), agent_errors():
        raise _Status(401)


# factory / providers
@pytest.mark.parametrize(
    ("kind", "provider", "expected", "key"),
    [
        (AgentKind.BYOK, "openai", "ChatOpenAI", "k"),
        (AgentKind.BYOK, "anthropic", "ChatAnthropic", "k"),
        (AgentKind.BYOK, "google", "ChatGoogleGenerativeAI", "k"),
        (AgentKind.BYOK, "mistral", "ChatMistralAI", "k"),
        (AgentKind.BYOK, "openrouter", "ChatOpenAI", "k"),
        (AgentKind.MANAGED, "openai", "ChatOpenAI", "k"),
        (AgentKind.LOCAL, "ollama", "ChatOllama", None),
    ],
)
def test_each_provider_builds_the_right_langchain_model(kind, provider, expected, key) -> None:  # type: ignore[no-untyped-def]
    agent = build_provider(_cfg(kind, provider), key, ollama_base_url="http://localhost:11434")
    assert type(agent.chat_model(purpose="answer")).__name__ == expected


def test_openrouter_and_custom_endpoint_use_base_url() -> None:
    o = build_provider(_cfg(AgentKind.BYOK, "openrouter"), "k", ollama_base_url="")
    assert "openrouter.ai" in str(o.chat_model(purpose="answer").openai_api_base)  # type: ignore[attr-defined]
    c = build_provider(
        _cfg(AgentKind.CUSTOM_ENDPOINT, "custom", base_url="https://llm.example.org/v1"),
        "k",
        ollama_base_url="",
    )
    assert "llm.example.org" in str(c.chat_model(purpose="answer").openai_api_base)  # type: ignore[attr-defined]
    assert c.capabilities == {Capability.CHAT, Capability.STREAMING}


def test_invalid_combinations_are_rejected() -> None:
    for kind, provider, key in [
        (AgentKind.BYOK, "unknown", "k"),
        (AgentKind.BYOK, "openai", None),
        (AgentKind.CUSTOM_ENDPOINT, "custom", "k"),  # no base_url
        (AgentKind.LOCAL, "openai", None),
    ]:
        with pytest.raises(AgentValidationError):
            build_provider(_cfg(kind, provider), key, ollama_base_url="")


def test_cheaper_model_per_task(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        agent_models, "ChatOpenAI", lambda model, **kw: seen.append(model) or object()
    )
    cfg = _cfg(AgentKind.BYOK, "openai", params={"task_models": {"router": "small"}})
    agent = build_provider(cfg, "k", ollama_base_url="")
    agent.chat_model(purpose="router")
    agent.chat_model(purpose="answer")
    assert seen == ["small", "m"]


# usage + policy
class _UsageModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "usage-fake"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # type: ignore[no-untyped-def]
        msg = AIMessage(
            content="hi",
            usage_metadata={"input_tokens": 700, "output_tokens": 300, "total_tokens": 1000},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


def test_usage_callback_and_policy() -> None:
    cb = UsageCallback()
    _UsageModel().invoke("hello", config={"callbacks": [cb]})
    assert (cb.input_tokens, cb.output_tokens) == (700, 300)
    policy = CreditPolicy({AgentKind.MANAGED: 2.0})
    assert policy.credits_for(AgentKind.MANAGED, 700, 300) == 2.0
    for free in (AgentKind.LOCAL, AgentKind.BYOK, AgentKind.CUSTOM_ENDPOINT):
        assert policy.credits_for(free, 700, 300) == 0.0


@pytest.mark.parametrize(
    ("status", "text", "expected"),
    [
        (401, "invalid x-api-key", "AgentKeyInvalidError"),
        (400, "API key not valid. Please pass a valid API key.", "AgentKeyInvalidError"),
        (401, "Your API key was revoked", "AgentKeyRevokedError"),
        (400, "API key expired. Please renew the API key.", "AgentKeyRevokedError"),
        (403, "Forbidden", "AgentPermissionError"),
        (429, "insufficient_quota", "AgentQuotaError"),
        (400, "Your credit balance is too low to access the API", "AgentQuotaError"),
        (429, "Too many requests", "AgentRateLimitError"),
        (404, "model: grok-9", "AgentModelNotFoundError"),
        (503, "overloaded", "AgentUnavailableError"),
    ],
)
def test_provider_errors_are_classified(status, text, expected) -> None:  # type: ignore[no-untyped-def]
    class E(Exception):
        status_code = status

    mapped = map_provider_error(E(text + " sk-leaky-1234567890"))
    assert type(mapped).__name__ == expected
    assert "sk-leaky" not in str(mapped) and mapped.code


def test_xai_builds_an_openai_compatible_model_pointing_at_xai() -> None:
    agent = build_provider(_cfg(AgentKind.BYOK, "xai"), "k", ollama_base_url="")
    model = agent.chat_model(purpose="answer")
    assert type(model).__name__ == "ChatOpenAI" and "x.ai" in str(model.openai_api_base)  # type: ignore[attr-defined]


def test_message_kept_in_the_error_body_is_used_for_classification() -> None:
    class XaiStyle(Exception):  # str() says only "Error code: 400"; the wording is in .body
        status_code = 400
        body = "Incorrect API key provided. You can obtain an API key from https://console.x.ai."

    assert type(map_provider_error(XaiStyle("Error code: 400"))).__name__ == "AgentKeyInvalidError"
