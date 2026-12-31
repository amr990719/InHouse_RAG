from typing import Any
from uuid import UUID

from langchain_core.embeddings import Embeddings
from langchain_ollama import OllamaEmbeddings
from pydantic import SecretStr

from app.agents.errors import AgentValidationError
from app.core.config import Settings
from app.core.crypto import KeyCipher
from app.core.net_guard import pinned_clients
from app.domain.models import EmbeddingModel, EmbeddingSpec
from app.ports.agents import EmbeddingProvider
from app.ports.repositories import EmbeddingModelRepo, OrgRepo
from app.ports.tenancy import TenantResolver


class LangChainEmbeddingProvider:
    def __init__(self, model: str, dimensions: int, embeddings: Embeddings) -> None:
        self.model, self.dimensions, self._embeddings = model, dimensions, embeddings

    def embeddings(self) -> Embeddings:
        return self._embeddings


def _build(s: Settings, spec: EmbeddingSpec) -> Embeddings:
    if spec.provider == "ollama":
        return OllamaEmbeddings(model=spec.model, base_url=s.ollama_base_url)
    if spec.provider == "openai":  # vLLM on our private network, OpenAI protocol
        from langchain_openai import OpenAIEmbeddings

        api_key = s.embedding_api_key or s.platform_gpu_api_key
        if not spec.base_url:
            raise AgentValidationError(
                "EMBEDDING_BASE_URL is required for EMBEDDING_PROVIDER=openai"
            )
        if not api_key:
            raise AgentValidationError("an embedding or platform GPU API key is required")
        return OpenAIEmbeddings(
            model=spec.model,
            base_url=spec.base_url,
            api_key=SecretStr(api_key),
            check_embedding_ctx_length=False,  # send text as is; vLLM has no tiktoken for its model
        )
    if spec.provider == "bedrock":  # e.g. amazon.titan-embed-text-v2:0 (256, 512 or 1024 dims)
        from langchain_aws import BedrockEmbeddings

        from app.adapters.agents.bedrock import runtime_client

        region = s.aws_region or None
        return BedrockEmbeddings(
            model_id=spec.model,
            region_name=region,
            client=runtime_client(region),  # credentials are checked per call, not at startup
            dimensions=spec.dimensions,  # sent to the model; must match the Qdrant collection
        )
    if spec.provider == "fake":
        from app.adapters.memory.agents import FakeEmbeddingProvider

        return FakeEmbeddingProvider(spec.dimensions).embeddings()
    raise AgentValidationError(f"Unknown EMBEDDING_PROVIDER: {spec.provider}")


def build_company_embeddings(
    provider: str,
    model: str,
    api_key: str | None,
    base_url: str | None,
    environment: str = "production",
) -> Embeddings:
    """A company's own embedding model. Text goes to that provider, so only the admin adds these."""
    if provider == "openai":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(model=model, api_key=SecretStr(api_key or ""))
    if provider == "google":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(model=model, api_key=SecretStr(api_key or ""))
    if provider == "custom":
        from langchain_openai import OpenAIEmbeddings

        if not base_url:
            raise AgentValidationError("A base URL is required for a custom endpoint.")
        extra: dict[str, Any] = {}
        # SSRF guard on every custom endpoint: each request re-resolves and connects only to a
        # public address (only a dev-local http host is exempt, decided by net_guard).
        extra["http_client"], extra["http_async_client"] = pinned_clients(environment)
        return OpenAIEmbeddings(
            model=model,
            base_url=base_url,
            api_key=SecretStr(api_key or "none"),
            check_embedding_ctx_length=False,
            **extra,
        )
    if provider == "fake":  # tests only: the service refuses it unless DATA_STORE=memory
        from app.adapters.memory.agents import FakeEmbeddingProvider

        tail = model.rsplit("-", 1)[-1]
        return FakeEmbeddingProvider(int(tail) if tail.isdigit() else 8).embeddings()
    raise AgentValidationError(f"Unsupported provider: {provider}")


class TenantCatalog:
    """Platform models plus one company's own; same shape as the registry."""

    def __init__(self, reg: "EmbeddingRegistry", models: list[EmbeddingModel]) -> None:
        self._reg = reg
        self.default = reg.default
        taken = {x.key for x in reg.specs}
        self.models: dict[str, EmbeddingModel] = {}  # spec key -> row; the platform wins a clash
        for m in models:
            spec = EmbeddingSpec(m.provider, m.model, m.dimensions, m.base_url or "")
            if spec.key not in taken:
                taken.add(spec.key)
                self.models[spec.key] = m
        self.specs = [*reg.specs, *(reg.company_spec(m) for m in self.models.values())]

    def spec(self, key: str) -> EmbeddingSpec | None:
        return next((x for x in self.specs if x.key == key), None)

    def embeddings(self, key: str | None) -> Embeddings:
        m = self.models.get(key) if key is not None else None
        if m is not None:
            return self._reg.company_embeddings(m)
        return self._reg.embeddings(key)


class EmbeddingRegistry:
    """The platform catalog of embedding models; models are built lazily and cached."""

    def __init__(
        self,
        s: Settings,
        specs: list[EmbeddingSpec] | None = None,
        *,
        models: EmbeddingModelRepo | None = None,
        cipher: KeyCipher | None = None,
        tenants: TenantResolver | None = None,
        orgs: OrgRepo | None = None,
    ) -> None:
        self._s = s
        self.specs = specs or s.embedding_specs()
        self.default = self.specs[0]
        self._built: dict[str, Embeddings] = {}
        self._models, self._cipher, self._tenants, self._orgs = models, cipher, tenants, orgs
        self._company_built: dict[UUID, Embeddings] = {}

    @staticmethod
    def company_spec(m: EmbeddingModel) -> EmbeddingSpec:
        return EmbeddingSpec(m.provider, m.model, m.dimensions, m.base_url or "")

    def company_embeddings(self, m: EmbeddingModel) -> Embeddings:
        if m.id not in self._company_built:
            assert self._cipher is not None  # models only exist when the cipher was wired
            key = self._cipher.decrypt(m.encrypted_api_key) if m.encrypted_api_key else None
            self._company_built[m.id] = build_company_embeddings(
                m.provider, m.model, key, m.base_url, self._s.environment
            )
        return self._company_built[m.id]

    def forget(self, model_id: UUID) -> None:
        self._company_built.pop(model_id, None)

    async def for_tenant(self, tenant_id: UUID) -> TenantCatalog:
        """Platform models plus the company's own, read from the database on every call (any pod).
        A company's own models exist because its admin added them and confirmed that the text may
        go to that provider, so the egress policy does not hide them."""
        if self._models is None:
            return TenantCatalog(self, [])
        return TenantCatalog(self, await self._models.list(tenant_id))

    def spec(self, key: str) -> EmbeddingSpec | None:
        return next((x for x in self.specs if x.key == key), None)

    def embeddings(self, key: str | None) -> Embeddings:
        spec = self.default if key is None else self.spec(key)
        if spec is None:
            raise KeyError(key)
        if spec.key not in self._built:
            self._built[spec.key] = _build(self._s, spec)
        return self._built[spec.key]


def build_embedding_provider(s: Settings) -> EmbeddingProvider:
    """The default spec from env. After a model change run `app.cli reindex`."""
    d = s.embedding_specs()[0]
    return LangChainEmbeddingProvider(d.model, d.dimensions, _build(s, d))
