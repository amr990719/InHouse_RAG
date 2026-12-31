"""Customer-data ports. AccessService decides folder and document access; chats are per user."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from app.domain.models import (
    AgentConfig,
    Chat,
    ChatMessage,
    Department,
    Document,
    DocumentEmbedding,
    DocumentStatus,
    EmbeddingModel,
    FolderGrant,
    Group,
    Membership,
    Organization,
    OutboxEvent,
    OutboxEventType,
    Role,
    UsageRecord,
    User,
    Visibility,
)


class UserRepo(Protocol):
    async def get_or_create(self, user_id: UUID, email: str) -> User: ...
    async def get_by_email(self, email: str) -> User | None: ...


class OrgRepo(Protocol):
    """Organizations and memberships. Decisions are made in AccessService."""

    async def ensure_personal(self, user_id: UUID, email: str) -> None:
        """Idempotent: the user's own one-person organization (id == user id)."""
        ...

    async def create_company(self, owner_id: UUID, name: str) -> Organization: ...
    async def get(self, org_id: UUID) -> Organization | None: ...
    async def list_for_user(self, user_id: UUID) -> list[tuple[Organization, Role]]: ...
    async def role(self, org_id: UUID, user_id: UUID) -> Role | None: ...
    async def members(self, org_id: UUID) -> list[Membership]: ...
    async def set_member(self, org_id: UUID, user_id: UUID, role: Role) -> None: ...
    async def remove_member(self, org_id: UUID, user_id: UUID) -> None: ...


class GroupRepo(Protocol):
    """Plain lookups by id. Who may see a folder is decided by AccessService, never here."""

    async def create(
        self,
        org_id: UUID,
        name: str,
        description: str,
        embedding_models: list[str] | None = None,
        *,
        visibility: Visibility = Visibility.COMPANY,
        private_to: UUID | None = None,
    ) -> Group: ...
    async def set_visibility(self, group_id: UUID, visibility: Visibility) -> Group | None:
        """Company or restricted; a private folder keeps its owner and is never changed here."""
        ...

    async def set_embedding_models(self, group_id: UUID, keys: list[str]) -> Group | None: ...
    async def get(self, group_id: UUID) -> Group | None: ...
    async def list_by_orgs(self, org_ids: list[UUID]) -> list[Group]: ...
    async def update(
        self, group_id: UUID, *, name: str | None, description: str | None
    ) -> Group | None: ...
    async def delete(self, group_id: UUID) -> bool: ...


class AccessRepo(Protocol):
    """Departments and folder grants. What they allow is decided in AccessService.decide()."""

    async def departments(self, org_id: UUID) -> list[Department]:
        """With their member ids, by name."""
        ...

    async def create_department(self, org_id: UUID, name: str) -> Department:
        """Raises DuplicateDepartment (names ignore case)."""
        ...

    async def rename_department(self, org_id: UUID, department_id: UUID, name: str) -> bool: ...
    async def delete_department(self, org_id: UUID, department_id: UUID) -> bool:
        """Its memberships and folder grants go with it."""
        ...

    async def set_department_member(
        self, org_id: UUID, department_id: UUID, user_id: UUID, member: bool
    ) -> None:
        """Only for members of the organization. Idempotent."""
        ...

    async def departments_of(self, org_id: UUID, user_id: UUID) -> set[UUID]: ...
    async def grants(self, org_id: UUID) -> list[FolderGrant]: ...
    async def add_grant(self, grant: FolderGrant) -> None:
        """Idempotent: the same folder and department (or person) is one grant."""
        ...

    async def remove_grant(self, org_id: UUID, grant_id: UUID) -> None: ...


class DocumentRepo(Protocol):
    async def create_with_event(self, doc: Document) -> Document:
        """Insert the document and a DOCUMENT_UPLOADED outbox event in one transaction."""
        ...

    async def get(self, document_id: UUID) -> Document | None: ...
    async def list_by_group(self, group_id: UUID) -> list[Document]: ...
    async def list_by_groups(self, group_ids: list[UUID]) -> list[Document]: ...

    async def mark_deleting_with_event(self, document_id: UUID) -> bool:
        """Set status to deleting and add a DOCUMENT_DELETING event in one transaction."""
        ...

    async def requeue_all(self) -> int:
        """Queue every indexed or failed document for indexing again (new embedding model).
        Returns how many were queued. Not tied to a user: used by the reindex command only."""
        ...

    async def requeue_tenant(self, tenant_id: UUID) -> int:
        """requeue_all for one tenant (documents.owner_id)."""
        ...

    async def requeue_group(self, group_id: UUID) -> int:
        """requeue_all for one note group."""
        ...

    # Worker-side (no access check; called only from outbox handlers).
    async def get_any(self, document_id: UUID) -> Document | None: ...
    async def set_status(
        self, document_id: UUID, status: DocumentStatus, error: str | None = None
    ) -> None: ...
    async def set_index_report(self, document_id: UUID, report: dict[str, Any]) -> None: ...
    async def purge(self, document_id: UUID) -> None:
        """Remove the row after Qdrant points and the stored file are gone."""
        ...


class EmbeddingModelRepo(Protocol):
    async def get(self, org_id: UUID, model_id: UUID) -> EmbeddingModel | None: ...
    async def add(self, model: EmbeddingModel) -> EmbeddingModel: ...
    async def delete(self, org_id: UUID, model_id: UUID) -> bool: ...
    async def list(self, org_id: UUID) -> list[EmbeddingModel]: ...  # last: shadows builtin


class AgentConfigRepo(Protocol):
    async def create(self, config: AgentConfig) -> AgentConfig: ...
    async def get(self, config_id: UUID) -> AgentConfig | None: ...
    async def list_for_user(self, user_id: UUID, org_ids: list[UUID]) -> list[AgentConfig]:
        """The user's own agents plus those shared with any of org_ids."""
        ...

    async def save(self, config: AgentConfig) -> AgentConfig: ...
    async def list_with_endpoints(self) -> list[AgentConfig]:
        """Every config that has a base_url (endpoint audit)."""
        ...

    async def delete(self, owner_id: UUID, config_id: UUID) -> bool: ...


class UsageRepo(Protocol):
    async def record(self, usage: UsageRecord) -> None: ...


class DocumentEmbeddingRepo(Protocol):
    """Which documents are indexed in which embedding model (one row per document and model)."""

    async def set(
        self,
        document_id: UUID,
        group_id: UUID,
        model_key: str,
        status: Literal["pending", "indexed", "failed"],
        error: str | None = None,
    ) -> None: ...
    async def list_for_group(self, group_id: UUID) -> list[DocumentEmbedding]: ...
    async def delete_group_model(self, group_id: UUID, model_key: str) -> None: ...


class OutboxRepo(Protocol):
    """Work list polled by the in-process worker. No external queue."""

    async def claim(self, limit: int, types: Sequence[OutboxEventType]) -> list[OutboxEvent]:
        """Lock due events of these types (SKIP LOCKED in Postgres) and bump attempts."""
        ...

    async def enqueue(self, type_: OutboxEventType, payload: dict[str, Any]) -> None: ...
    async def complete(self, event_id: UUID) -> None: ...
    async def fail(self, event_id: UUID, error: str, retry_at: datetime | None) -> None:
        """retry_at=None gives up on the event."""
        ...


class ChatRepo(Protocol):
    async def create(
        self,
        owner_id: UUID,
        group_id: UUID | None,
        title: str,
        agent_config_id: UUID | None,
        org_id: UUID | None = None,
    ) -> Chat:
        """With a folder, or (group_id None) with everything readable in org_id."""
        ...

    async def get(self, owner_id: UUID, chat_id: UUID) -> Chat | None: ...
    async def list_by_group(self, owner_id: UUID, group_id: UUID) -> list[Chat]:
        """Newest activity first."""
        ...

    async def list_by_org(self, owner_id: UUID, org_id: UUID) -> list[Chat]:
        """The owner's chats over the whole workspace, newest activity first."""
        ...

    async def add_used_groups(self, owner_id: UUID, chat_id: UUID, group_ids: list[UUID]) -> None:
        """Remembers folders whose text was shown to the model in this chat."""
        ...

    async def update(
        self, owner_id: UUID, chat_id: UUID, *, title: str | None, agent_config_id: UUID | None
    ) -> Chat | None:
        """Only the given fields change."""
        ...

    async def delete(self, owner_id: UUID, chat_id: UUID) -> bool:
        """Also removes the chat's messages."""
        ...

    async def add_message(self, message: ChatMessage) -> ChatMessage:
        """Also moves the chat to the top of the list."""
        ...

    async def update_message(
        self,
        owner_id: UUID,
        message_id: UUID,
        *,
        content: str | None = None,
        sources: list[dict[str, Any]] | None = None,
        error: str | None = None,
        status: Literal["generating", "done"] | None = None,
    ) -> None:
        """Only the given fields change. Always moves updated_at, so a bare call is a heartbeat."""
        ...

    async def list_messages(self, owner_id: UUID, chat_id: UUID) -> list[ChatMessage]: ...
