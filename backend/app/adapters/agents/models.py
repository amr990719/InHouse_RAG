"""The one place that builds LangChain chat models from a provider name."""

from typing import Any

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_mistralai import ChatMistralAI
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from app.agents.errors import AgentValidationError
from app.core.net_guard import pinned_clients

OPENROUTER_URL = "https://openrouter.ai/api/v1"
XAI_URL = "https://api.x.ai/v1"  # Grok speaks the OpenAI protocol


def make_chat_model(
    provider: str,
    model: str,
    *,
    api_key: str | None,
    base_url: str | None,
    params: dict[str, Any],
) -> BaseChatModel:
    extra: dict[str, Any] = {}
    if "temperature" in params:
        extra["temperature"] = params["temperature"]
    key = api_key or ""

    match provider:
        case "openai":
            return ChatOpenAI(model=model, api_key=key, **extra)  # type: ignore[arg-type]
        case "openrouter":
            return ChatOpenAI(model=model, api_key=key, base_url=OPENROUTER_URL, **extra)  # type: ignore[arg-type]
        case "xai":
            return ChatOpenAI(model=model, api_key=key, base_url=XAI_URL, **extra)  # type: ignore[arg-type]
        case "custom" | "openai_compatible":
            if not base_url:
                raise AgentValidationError("A base URL is required for this agent.")
            # Local OpenAI-compatible servers often need no key; the client still wants a value.
            # shortcut: plain http (dev localhost only) is not pinned, upgrade if dev rules change.
            if base_url.startswith("https://"):
                extra["http_client"], extra["http_async_client"] = pinned_clients()
            return ChatOpenAI(model=model, api_key=key or "none", base_url=base_url, **extra)  # type: ignore[arg-type]
        case "vllm":  # our own GPU node on a private network: trusted, so not net_guard-pinned
            return ChatOpenAI(model=model, api_key=key or "none", base_url=base_url, **extra)  # type: ignore[arg-type]
        case "anthropic":
            return ChatAnthropic(model=model, api_key=key, **extra)  # type: ignore[call-arg,arg-type]
        case "google":
            return ChatGoogleGenerativeAI(model=model, google_api_key=key, **extra)
        case "mistral":
            return ChatMistralAI(model=model, api_key=key, **extra)  # type: ignore[arg-type,call-arg]
        case "bedrock":
            # Amazon Bedrock, Converse API. Signs in with the server's AWS credential chain, so
            # no api_key. Always cap the output: unset, Bedrock reserves the model's maximum quota.
            from langchain_aws import ChatBedrockConverse

            from app.adapters.agents.bedrock import control_client, runtime_client

            region = params.get("region") or None
            return ChatBedrockConverse(
                model=model,
                region_name=region,
                client=runtime_client(region),
                bedrock_client=control_client(region),
                max_tokens=int(params.get("max_tokens", 4096)),
                **extra,
            )
        case "ollama":
            num_ctx = params.get("num_ctx", 8192)  # Ollama defaults to a much smaller window
            # Greedy by default: Ollama's sampling (0.8) makes small models misquote text.
            extra.setdefault("temperature", 0)
            # A small model can repeat itself without end; Ollama sets no limit of its own.
            extra.setdefault("num_predict", 2048)
            return ChatOllama(model=model, base_url=base_url, num_ctx=num_ctx, **extra)
        case _:
            raise AgentValidationError(f"Unsupported provider: {provider}")
