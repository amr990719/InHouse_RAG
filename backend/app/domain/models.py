"""Domain models shared by ports, adapters and business code. No vendor imports."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"
    DELETING = "deleting"
    DELETED = "deleted"


class OutboxEventType(StrEnum):
    DOCUMENT_UPLOADED = "document.uploaded"
    DOCUMENT_DELETING = "document.deleting"
    DOCUMENT_TUNE = "document.tune"  # the chunking agent looks for a better split
    TENANT_OFFBOARDING = "tenant.offboarding"


class AgentKind(StrEnum):
    LOCAL = "local"
    MANAGED = "managed"
    BYOK = "byok"
    CUSTOM_ENDPOINT = "custom_endpoint"
    PLATFORM_GPU = "platform_gpu"  # our own vLLM node; platform agent only, never a database row


class Capability(StrEnum):
    CHAT = "chat"
    STREAMING = "streaming"
    TOOL_CALLING = "tool_calling"
    STRUCTURED_OUTPUT = "structured_output"


# Providers a user may bring their own key for (OpenRouter included).
BYOK_PROVIDERS = frozenset({"openai", "anthropic", "google", "xai", "mistral", "openrouter"})
# Providers that sign in with the server's AWS credentials, not an API key.
KEYLESS_PROVIDERS = frozenset({"bedrock"})
# Providers the platform's managed agent may use (env MANAGED_PROVIDER); users cannot pick these.
MANAGED_PROVIDERS = BYOK_PROVIDERS | KEYLESS_PROVIDERS


class AgentTask(StrEnum):
    ROUTER = "router"
    GUARDRAIL = "guardrail"
    ANSWER = "answer"
    GENERATION = "generation"


class HealthStatus(BaseModel):
    ok: bool
    detail: str = ""


class User(BaseModel):
    id: UUID
    email: str
    created_at: datetime = Field(default_factory=utcnow)


class OrgKind(StrEnum):
    PERSONAL = "personal"
    COMPANY = "company"


class Role(StrEnum):
    """Workspace role. Admins (set only by platform operators) manage; members read and chat."""

    ADMIN = "admin"
    MEMBER = "member"


class Level(IntEnum):
    """What a user may do in a folder. Ordered, so `level >= Level.READ` works."""

    NONE = 0
    READ = 1  # list documents and, for everyone but company admins, chat with them
    WRITE = 2  # also rename, delete; upload and delete documents (admins, owner of a private one)


class Visibility(StrEnum):
    """Who may read a folder besides the admins."""

    COMPANY = "company"  # every member
    RESTRICTED = "restricted"  # only departments and people it was granted to
    PRIVATE = "private"  # only the member who made it; admins see a count, not the content


class Organization(BaseModel):
    """A personal account is an organization of one whose id equals the user id."""

    id: UUID
    name: str
    kind: OrgKind
    created_at: datetime = Field(default_factory=utcnow)


class Membership(BaseModel):
    org_id: UUID
    user_id: UUID
    role: Role
    email: str = ""


class Group(BaseModel):
    """A folder. owner_id is the tenant: the organization id (a personal user's own id)."""

    id: UUID
    owner_id: UUID
    name: str
    description: str = ""
    agent_config_id: UUID | None = None  # agent chosen for this group
    # Embedding model keys this group is indexed and searched with; None = the company's default
    embedding_models: list[str] | None = None
    visibility: Visibility = Visibility.COMPANY
    private_to: UUID | None = None  # the owner, set exactly when visibility is private
    created_at: datetime = Field(default_factory=utcnow)


class Department(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    member_ids: list[UUID] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)


class DuplicateDepartment(Exception):
    """The company already has a department with this name."""


class FolderGrant(BaseModel):
    """Lets one department or one person read a restricted folder. Grants only add access."""

    id: UUID
    org_id: UUID
    group_id: UUID
    department_id: UUID | None = None
    user_id: UUID | None = None
    granted_by: UUID | None = None
    created_at: datetime = Field(default_factory=utcnow)


class DocumentEmbedding(BaseModel):
    """One document indexed (or not yet) in one embedding model's collection."""

    document_id: UUID
    group_id: UUID
    model_key: str
    status: Literal["pending", "indexed", "failed"] = "pending"
    error: str | None = None


DEFAULT_CHAT_TITLE = "New chat"


class Chat(BaseModel):
    id: UUID
    owner_id: UUID
    group_id: UUID | None  # None: a chat with every folder its owner may read (org_id is set)
    org_id: UUID | None = None
    # Folders whose text was shown to the model. The chat is hidden when one is no longer readable.
    used_group_ids: list[UUID] = Field(default_factory=list)
    title: str = DEFAULT_CHAT_TITLE
    agent_config_id: UUID | None = None  # model last used in this chat
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ChatMessage(BaseModel):
    id: UUID
    chat_id: UUID
    owner_id: UUID
    role: Literal["user", "assistant"]
    content: str
    sources: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
    # "generating": an answer being written in the background; updated_at moves with it.
    status: Literal["generating", "done"] = "done"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Document(BaseModel):
    id: UUID
    owner_id: UUID
    group_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    storage_path: str
    status: DocumentStatus = DocumentStatus.UPLOADED
    error: str | None = None
    # How the document was split and why (rag/autopilot.py). Holds quotes: readers only.
    index_report: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=utcnow)


class AgentConfig(BaseModel):
    """owner_id is None for platform agents. The encrypted key never leaves the backend."""

    id: UUID
    owner_user_id: UUID | None
    org_id: UUID | None = None  # set: shared with every member of this organization
    kind: AgentKind
    provider: str
    model: str
    base_url: str | None = None
    encrypted_api_key: bytes | None = None
    key_last4: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    is_default: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    last_verified_at: datetime | None = None


class EmbeddingModel(BaseModel):
    """A company's own embedding model. The encrypted key never leaves the backend."""

    id: UUID
    org_id: UUID
    provider: str  # openai | google | custom
    model: str
    dimensions: int
    key: str  # "{slug}__{dims}", unique per org
    base_url: str | None = None
    encrypted_api_key: bytes | None = Field(default=None, repr=False)
    key_last4: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class DuplicateEmbeddingModel(Exception):
    """The company already has this model (same key)."""


class UsageRecord(BaseModel):
    id: UUID
    user_id: UUID
    agent_config_id: UUID | None
    task: AgentTask
    input_tokens: int
    output_tokens: int
    credits: float
    created_at: datetime = Field(default_factory=utcnow)


class OutboxEvent(BaseModel):
    id: UUID
    type: OutboxEventType
    payload: dict[str, Any]
    attempts: int = 0
    available_at: datetime = Field(default_factory=utcnow)
    processed_at: datetime | None = None
    last_error: str | None = None


class AuthenticatedUser(BaseModel):
    id: UUID
    email: str


class AuthSession(BaseModel):
    access_token: str
    refresh_token: str
    expires_in: int
    user: AuthenticatedUser


class ChunkRecord(BaseModel):
    chunk_id: UUID
    document_id: UUID
    group_id: UUID
    owner_id: UUID
    text: str
    page: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    vector: list[float] = Field(default_factory=list)  # empty in search results


class ScoredChunk(BaseModel):
    chunk: ChunkRecord
    score: float


class SearchFilters(BaseModel):
    """owner_id (the organization) is required by type: no search without a tenant."""

    owner_id: UUID
    group_id: UUID | None = None
    document_id: UUID | None = None
    group_ids: list[UUID] | None = None  # any of these; an empty list matches nothing
    min_chunk: int | None = None  # chunks numbered from here on (leftovers of a longer split)


def document_path(owner_id: UUID, group_id: UUID, document_id: UUID, ext: str) -> str:
    return f"{owner_id}/{group_id}/{document_id}/original.{ext.lstrip('.')}"


def _legacy_slug(model: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in model)


def _slug(model: str) -> str:
    """ASCII lowercase letters and digits joined by single underscores ('' if none)."""
    return re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")


# One shape for "{slug}__{dims}" on every path (platform collections, external ones, spec keys).
KEY_PATTERN = r"[a-z0-9]+(?:_[a-z0-9]+)*__\d+"


def parse_key(text: str) -> str | None:
    return text if re.fullmatch(KEY_PATTERN, text) else None


def collection_name(model: str, dimensions: int) -> str:
    """The legacy shared collection (read-only: migration tool and health check)."""
    return f"chunks__{_legacy_slug(model)}__{dimensions}"


@dataclass(frozen=True)
class EmbeddingSpec:
    provider: str
    model: str
    dimensions: int
    base_url: str = ""

    @property
    def key(self) -> str:
        return f"{_slug(self.model)}__{self.dimensions}"


def parse_tenant_collection(name: str) -> tuple[str, str] | None:
    """`t_{hex}__{slug}__{dims}` -> (tenant_hex, "{slug}__{dims}"); anything else -> None."""
    m = re.fullmatch(rf"t_([0-9a-f]{{32}})__({KEY_PATTERN})", name)
    return (m.group(1), m.group(2)) if m else None


def tenant_collection(tenant_id: UUID, model: str, dimensions: int) -> str:
    """A tenant's own collection on the platform Qdrant. Derived, no database row needed."""
    return f"t_{tenant_id.hex}__{_slug(model)}__{dimensions}"
