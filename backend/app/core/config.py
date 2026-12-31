import json
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.models import EmbeddingSpec


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    environment: str = "development"
    # Create accounts already confirmed (no email step). Default: on in development only.
    auto_confirm_signups: bool | None = None
    # Chat retrieval: how many chunks to fetch, and a cap on the excerpt text sent to the model.
    retrieval_limit: int = 12
    retrieval_max_chars: int = 16000
    answer_sources: bool = False  # show excerpt numbers, [n] citations and a sources list
    max_upload_bytes: int = 20 * 1024 * 1024
    # The chunking agent. Which model writes the test questions and grades answers for it:
    # "local" (our own models: document text stays here), "managed" (MANAGED_*, only for companies
    # whose policy allows third-party models) or "off" (documents are split by structure only).
    autopilot_model: str = "local"
    autopilot_questions: int = 24
    autopilot_max_seconds: int = 240  # per document; keep it below the outbox lease (5 minutes)
    # A model also reads every question before it is answered and refuses attempts to change the
    # assistant's behaviour. "off" (rules only), or a wording from guardrails/model.py: "short",
    # "examples". `uv run python -m app.cli guard-lab` measures which one is best with your model.
    guard_model_check: str = "off"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Adapter selection (see container.py from M2).
    vector_store: str = "qdrant"
    data_store: str = "supabase"
    file_storage: str = "supabase"
    auth_provider: str = "supabase"

    supabase_url: str = ""
    supabase_publishable_key: str = ""  # backend/tests only; never sent to clients
    supabase_secret_key: str = ""
    supabase_db_url: str = ""  # direct Postgres, used only to apply schema.sql

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    # Fixed per workspace; changing them needs `app.cli reindex`.
    embedding_provider: str = (
        "ollama"  # "ollama" | "openai" (vLLM, OpenAI protocol) | "bedrock" | "fake" (tests)
    )
    embedding_model: str = "qwen3-embedding:8b"
    embedding_dimensions: int = 4096
    embedding_catalog: str = ""  # JSON list of {provider, model, dimensions, base_url?}

    inhouse_master_key: str = ""  # encrypts BYOK keys at rest (M4)
    ollama_base_url: str = "http://localhost:11434"

    # Platform agents. Local (Ollama) is always offered; managed when MANAGED_PROVIDER and
    # MANAGED_MODEL are set, plus MANAGED_API_KEY for every provider but "bedrock".
    platform_local_model: str = "llama3.1:8b"
    # More Ollama models for the model picker (comma-separated); PLATFORM_LOCAL_MODEL stays default.
    platform_local_extra_models: str = ""
    managed_provider: str = ""  # one of MANAGED_PROVIDERS
    managed_model: str = ""
    managed_api_key: str = ""  # not used by "bedrock", see below
    # Amazon Bedrock (managed chat and/or embeddings). With a Bedrock API key every call uses it;
    # without one the standard AWS chain is used (env AWS_ACCESS_KEY_ID/..., AWS_PROFILE or an
    # `aws login` session, which expires within hours).
    aws_bearer_token_bedrock: str = ""
    aws_region: str = ""
    bedrock_max_tokens: int = 4096  # always sent: unset reserves the model's maximum quota
    managed_credits_per_1k_tokens: float = 1.0

    # RUN_WORKER=false on api replicas; `app.cli run-worker` drains the outbox.
    run_worker: bool = True
    log_format: str = "text"  # "text" | "json"

    # Platform GPU node (OpenAI-compatible vLLM); EMBEDDING_BASE_URL for embeddings.
    platform_gpu_base_url: str = ""
    platform_gpu_model: str = ""
    platform_gpu_api_key: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = (
        ""  # embedding_provider "openai" (vLLM): falls back to platform_gpu_api_key
    )
    # Docker alias suffix of per-tenant Qdrant servers on our private network ("tenant.internal").
    # Only an operator can attach such a source (CLI); the SSRF guard is skipped for these hosts.
    internal_data_domain: str = ""

    # Plans and billing (wave 2 reads these).
    enforce_plans: bool = False
    allow_signup: bool = False  # accounts normally come only from operator/admin invites
    tenant_grace_days: int = 7

    egress_proxy_url: str = ""  # outbound calls to tenant-supplied endpoints go through this proxy

    def embedding_specs(self) -> list[EmbeddingSpec]:
        """Index 0 is the platform default; the catalog adds the others (deduped by key)."""
        default = EmbeddingSpec(
            self.embedding_provider, self.embedding_model, self.embedding_dimensions,
            self.embedding_base_url,
        )  # fmt: skip
        extra = [EmbeddingSpec(**e) for e in json.loads(self.embedding_catalog or "[]")]
        return [default, *{s.key: s for s in extra if s.key != default.key}.values()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
