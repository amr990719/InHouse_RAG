"""In-memory fakes of the repository ports. For unit tests and keyless local runs."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from app.domain.models import (
    AgentConfig,
    Chat,
    ChatMessage,
    Department,
    Document,
    DocumentEmbedding,
    DocumentStatus,
    DuplicateDepartment,
    DuplicateEmbeddingModel,
    EmbeddingModel,
    FolderGrant,
    Group,
    Membership,
    Organization,
    OrgKind,
    OutboxEvent,
    OutboxEventType,
    Role,
    UsageRecord,
    User,
    Visibility,
    utcnow,
)


@dataclass
class MemoryDB:
    """Shared state so multi-row operations (document + event) behave like one transaction."""

    users: dict[UUID, User] = field(default_factory=dict)
    groups: dict[UUID, Group] = field(default_factory=dict)
    documents: dict[UUID, Document] = field(default_factory=dict)
    agents: dict[UUID, AgentConfig] = field(default_factory=dict)
    embedding_models: dict[UUID, EmbeddingModel] = field(default_factory=dict)
    usage: list[UsageRecord] = field(default_factory=list)
    outbox: dict[UUID, OutboxEvent] = field(default_factory=dict)
    chats: dict[UUID, Chat] = field(default_factory=dict)
    messages: list[ChatMessage] = field(default_factory=list)
    orgs: dict[UUID, Organization] = field(default_factory=dict)
    members: dict[tuple[UUID, UUID], Role] = field(default_factory=dict)  # (org, user) -> role
    doc_embeddings: dict[tuple[UUID, str], DocumentEmbedding] = field(default_factory=dict)
    departments: dict[UUID, Department] = field(default_factory=dict)
    grants: dict[UUID, FolderGrant] = field(default_factory=dict)

    def add_event(self, type_: OutboxEventType, payload: dict[str, Any]) -> None:
        event = OutboxEvent(id=uuid4(), type=type_, payload=payload)
        self.outbox[event.id] = event


class MemoryUserRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def get_or_create(self, user_id: UUID, email: str) -> User:
        return self.db.users.setdefault(user_id, User(id=user_id, email=email))

    async def get_by_email(self, email: str) -> User | None:
        return next((u for u in self.db.users.values() if u.email.lower() == email.lower()), None)


class MemoryOrgRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def ensure_personal(self, user_id: UUID, email: str) -> None:
        if user_id not in self.db.orgs:
            self.db.orgs[user_id] = Organization(id=user_id, name=email, kind=OrgKind.PERSONAL)
            self.db.members[(user_id, user_id)] = Role.ADMIN

    async def create_company(self, owner_id: UUID, name: str) -> Organization:
        org = Organization(id=uuid4(), name=name, kind=OrgKind.COMPANY)
        self.db.orgs[org.id] = org
        self.db.members[(org.id, owner_id)] = Role.ADMIN
        return org

    async def get(self, org_id: UUID) -> Organization | None:
        return self.db.orgs.get(org_id)

    async def list_for_user(self, user_id: UUID) -> list[tuple[Organization, Role]]:
        return [(self.db.orgs[o], r) for (o, u), r in self.db.members.items() if u == user_id]

    async def role(self, org_id: UUID, user_id: UUID) -> Role | None:
        return self.db.members.get((org_id, user_id))

    async def members(self, org_id: UUID) -> list[Membership]:
        return [
            Membership(
                org_id=o,
                user_id=u,
                role=r,
                email=self.db.users[u].email if u in self.db.users else "",
            )
            for (o, u), r in self.db.members.items()
            if o == org_id
        ]

    async def set_member(self, org_id: UUID, user_id: UUID, role: Role) -> None:
        self.db.members[(org_id, user_id)] = role

    async def remove_member(self, org_id: UUID, user_id: UUID) -> None:
        self.db.members.pop((org_id, user_id), None)
        for d in self.db.departments.values():  # like ON DELETE CASCADE in Postgres
            if d.org_id == org_id and user_id in d.member_ids:
                d.member_ids.remove(user_id)
        self.db.grants = {
            k: g
            for k, g in self.db.grants.items()
            if not (g.org_id == org_id and g.user_id == user_id)
        }


class MemoryGroupRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def create(
        self,
        org_id: UUID,
        name: str,
        description: str,
        embedding_models: list[str] | None = None,
        *,
        visibility: Visibility = Visibility.COMPANY,
        private_to: UUID | None = None,
    ) -> Group:
        group = Group(
            id=uuid4(),
            owner_id=org_id,
            name=name,
            description=description,
            embedding_models=embedding_models,
            visibility=visibility,
            private_to=private_to,
        )
        self.db.groups[group.id] = group
        return group

    async def set_visibility(self, group_id: UUID, visibility: Visibility) -> Group | None:
        g = self.db.groups.get(group_id)
        if g is None or g.visibility == Visibility.PRIVATE:
            return None
        self.db.groups[group_id] = g = g.model_copy(update={"visibility": visibility})
        return g

    async def set_embedding_models(self, group_id: UUID, keys: list[str]) -> Group | None:
        g = self.db.groups.get(group_id)
        if g is None:
            return None
        self.db.groups[group_id] = g = g.model_copy(update={"embedding_models": keys})
        return g

    async def get(self, group_id: UUID) -> Group | None:
        return self.db.groups.get(group_id)

    async def list_by_orgs(self, org_ids: list[UUID]) -> list[Group]:
        return [g for g in self.db.groups.values() if g.owner_id in org_ids]

    async def update(
        self, group_id: UUID, *, name: str | None, description: str | None
    ) -> Group | None:
        g = self.db.groups.get(group_id)
        if g is None:
            return None
        updated = g.model_copy(
            update={
                "name": name if name is not None else g.name,
                "description": description if description is not None else g.description,
            }
        )
        self.db.groups[group_id] = updated
        return updated

    async def delete(self, group_id: UUID) -> bool:
        if group_id not in self.db.groups:
            return False
        for d in list(self.db.documents.values()):
            if d.group_id == group_id and d.status != DocumentStatus.DELETING:
                self.db.documents[d.id] = d.model_copy(update={"status": DocumentStatus.DELETING})
                self.db.add_event(
                    OutboxEventType.DOCUMENT_DELETING,
                    {"document_id": str(d.id), "tenant_id": str(d.owner_id)},
                )
        for c in [c for c in self.db.chats.values() if c.group_id == group_id]:
            self.db.chats.pop(c.id)
            self.db.messages = [m for m in self.db.messages if m.chat_id != c.id]
        self.db.grants = {k: g for k, g in self.db.grants.items() if g.group_id != group_id}
        del self.db.groups[group_id]
        return True


class MemoryAccessRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    def _department(self, org_id: UUID, department_id: UUID | None) -> Department | None:
        d = self.db.departments.get(department_id) if department_id else None
        return d if d and d.org_id == org_id else None

    def _free(self, org_id: UUID, name: str, but: UUID | None = None) -> None:
        for d in self.db.departments.values():
            if d.org_id == org_id and d.id != but and d.name.lower() == name.lower():
                raise DuplicateDepartment

    async def departments(self, org_id: UUID) -> list[Department]:
        mine = [d for d in self.db.departments.values() if d.org_id == org_id]
        return sorted((d.model_copy(deep=True) for d in mine), key=lambda d: d.name.lower())

    async def create_department(self, org_id: UUID, name: str) -> Department:
        self._free(org_id, name)
        d = Department(id=uuid4(), org_id=org_id, name=name)
        self.db.departments[d.id] = d
        return d.model_copy(deep=True)

    async def rename_department(self, org_id: UUID, department_id: UUID, name: str) -> bool:
        d = self._department(org_id, department_id)
        if d is None:
            return False
        self._free(org_id, name, department_id)
        d.name = name
        return True

    async def delete_department(self, org_id: UUID, department_id: UUID) -> bool:
        if self._department(org_id, department_id) is None:
            return False
        del self.db.departments[department_id]
        self.db.grants = {
            k: g for k, g in self.db.grants.items() if g.department_id != department_id
        }
        return True

    async def set_department_member(
        self, org_id: UUID, department_id: UUID, user_id: UUID, member: bool
    ) -> None:
        d = self._department(org_id, department_id)
        if d is None or (member and (org_id, user_id) not in self.db.members):
            raise ValueError("unknown department or member")
        if member and user_id not in d.member_ids:
            d.member_ids.append(user_id)
        elif not member and user_id in d.member_ids:
            d.member_ids.remove(user_id)

    async def departments_of(self, org_id: UUID, user_id: UUID) -> set[UUID]:
        return {
            d.id
            for d in self.db.departments.values()
            if d.org_id == org_id and user_id in d.member_ids
        }

    async def grants(self, org_id: UUID) -> list[FolderGrant]:
        return [g for g in self.db.grants.values() if g.org_id == org_id]

    async def add_grant(self, grant: FolderGrant) -> None:
        group = self.db.groups.get(grant.group_id)
        if group is None or group.owner_id != grant.org_id:
            raise ValueError("folder belongs to another organization")
        if grant.user_id and (grant.org_id, grant.user_id) not in self.db.members:
            raise ValueError("not a member of the organization")
        if grant.department_id and not self._department(grant.org_id, grant.department_id):
            raise ValueError("unknown department")
        same = (grant.group_id, grant.department_id, grant.user_id)
        if all((g.group_id, g.department_id, g.user_id) != same for g in self.db.grants.values()):
            self.db.grants[grant.id] = grant

    async def remove_grant(self, org_id: UUID, grant_id: UUID) -> None:
        g = self.db.grants.get(grant_id)
        if g and g.org_id == org_id:
            del self.db.grants[grant_id]


class MemoryDocumentRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def create_with_event(self, doc: Document) -> Document:
        self.db.documents[doc.id] = doc
        self.db.add_event(
            OutboxEventType.DOCUMENT_UPLOADED,
            {"document_id": str(doc.id), "tenant_id": str(doc.owner_id)},
        )
        return doc

    async def get(self, document_id: UUID) -> Document | None:
        return self.db.documents.get(document_id)

    async def list_by_group(self, group_id: UUID) -> list[Document]:
        return [d for d in self.db.documents.values() if d.group_id == group_id]

    async def list_by_groups(self, group_ids: list[UUID]) -> list[Document]:
        return [d for d in self.db.documents.values() if d.group_id in group_ids]

    async def mark_deleting_with_event(self, document_id: UUID) -> bool:
        d = self.db.documents.get(document_id)
        if d is None:
            return False
        self.db.documents[document_id] = d.model_copy(update={"status": DocumentStatus.DELETING})
        self.db.add_event(
            OutboxEventType.DOCUMENT_DELETING,
            {"document_id": str(document_id), "tenant_id": str(d.owner_id)},
        )
        return True

    async def requeue_all(self) -> int:
        return await self.requeue_tenant(None)

    async def requeue_group(self, group_id: UUID) -> int:
        return await self.requeue_tenant(None, group_id)

    async def requeue_tenant(self, tenant_id: UUID | None, group_id: UUID | None = None) -> int:
        todo = [
            d
            for d in self.db.documents.values()
            if d.status in (DocumentStatus.INDEXED, DocumentStatus.FAILED)
            and tenant_id in (None, d.owner_id)
            and group_id in (None, d.group_id)
        ]
        for d in todo:
            self.db.documents[d.id] = d.model_copy(
                update={"status": DocumentStatus.UPLOADED, "error": None}
            )
            self.db.add_event(
                OutboxEventType.DOCUMENT_UPLOADED,
                {"document_id": str(d.id), "tenant_id": str(d.owner_id)},
            )
        return len(todo)

    async def get_any(self, document_id: UUID) -> Document | None:
        return self.db.documents.get(document_id)

    async def set_status(
        self, document_id: UUID, status: DocumentStatus, error: str | None = None
    ) -> None:
        d = self.db.documents[document_id]
        self.db.documents[document_id] = d.model_copy(update={"status": status, "error": error})

    async def set_index_report(self, document_id: UUID, report: dict[str, Any]) -> None:
        if d := self.db.documents.get(document_id):
            self.db.documents[document_id] = d.model_copy(update={"index_report": report})

    async def purge(self, document_id: UUID) -> None:
        self.db.documents.pop(document_id, None)


class MemoryAgentConfigRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def create(self, config: AgentConfig) -> AgentConfig:
        self.db.agents[config.id] = config
        return config

    async def get(self, config_id: UUID) -> AgentConfig | None:
        return self.db.agents.get(config_id)

    async def list_for_user(self, user_id: UUID, org_ids: list[UUID]) -> list[AgentConfig]:
        return [
            a
            for a in self.db.agents.values()
            if a.owner_user_id == user_id or (a.org_id is not None and a.org_id in org_ids)
        ]

    async def save(self, config: AgentConfig) -> AgentConfig:
        self.db.agents[config.id] = config
        return config

    async def list_with_endpoints(self) -> list[AgentConfig]:
        return [a for a in self.db.agents.values() if a.base_url]

    async def delete(self, owner_id: UUID, config_id: UUID) -> bool:
        a = self.db.agents.get(config_id)
        if a is None or a.owner_user_id != owner_id:
            return False
        del self.db.agents[config_id]
        return True


class MemoryEmbeddingModelRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def get(self, org_id: UUID, model_id: UUID) -> EmbeddingModel | None:
        m = self.db.embedding_models.get(model_id)
        return m if m is not None and m.org_id == org_id else None

    async def add(self, model: EmbeddingModel) -> EmbeddingModel:
        if any(m.key == model.key for m in await self.list(model.org_id)):
            raise DuplicateEmbeddingModel
        self.db.embedding_models[model.id] = model
        return model

    async def delete(self, org_id: UUID, model_id: UUID) -> bool:
        if await self.get(org_id, model_id) is None:
            return False
        del self.db.embedding_models[model_id]
        return True

    async def list(self, org_id: UUID) -> list[EmbeddingModel]:
        return [m for m in self.db.embedding_models.values() if m.org_id == org_id]


class MemoryUsageRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def record(self, usage: UsageRecord) -> None:
        self.db.usage.append(usage)


class MemoryOutboxRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def claim(self, limit: int, types: Sequence[OutboxEventType]) -> list[OutboxEvent]:
        now = utcnow()
        due = [
            e
            for e in self.db.outbox.values()
            if e.processed_at is None and e.available_at <= now and e.type in types
        ][:limit]
        claimed = []
        for e in due:
            lease = now + timedelta(minutes=5)
            e = e.model_copy(update={"attempts": e.attempts + 1, "available_at": lease})
            self.db.outbox[e.id] = e
            claimed.append(e)
        return claimed

    async def enqueue(self, type_: OutboxEventType, payload: dict[str, Any]) -> None:
        self.db.add_event(type_, payload)

    async def complete(self, event_id: UUID) -> None:
        e = self.db.outbox[event_id]
        self.db.outbox[event_id] = e.model_copy(update={"processed_at": utcnow()})

    async def fail(self, event_id: UUID, error: str, retry_at: datetime | None) -> None:
        e = self.db.outbox[event_id]
        update: dict[str, object] = {"last_error": error}
        if retry_at is None:
            update["processed_at"] = utcnow()  # given up
        else:
            update["available_at"] = retry_at
        self.db.outbox[event_id] = e.model_copy(update=update)


class MemoryChatRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def create(
        self,
        owner_id: UUID,
        group_id: UUID | None,
        title: str,
        agent_config_id: UUID | None,
        org_id: UUID | None = None,
    ) -> Chat:
        chat = Chat(
            id=uuid4(),
            owner_id=owner_id,
            group_id=group_id,
            org_id=org_id,
            title=title,
            agent_config_id=agent_config_id,
        )
        self.db.chats[chat.id] = chat
        return chat

    async def get(self, owner_id: UUID, chat_id: UUID) -> Chat | None:
        c = self.db.chats.get(chat_id)
        return c if c and c.owner_id == owner_id else None

    async def list_by_group(self, owner_id: UUID, group_id: UUID) -> list[Chat]:
        chats = [
            c for c in self.db.chats.values() if c.owner_id == owner_id and c.group_id == group_id
        ]
        return sorted(chats, key=lambda c: c.updated_at, reverse=True)

    async def list_by_org(self, owner_id: UUID, org_id: UUID) -> list[Chat]:
        chats = [
            c
            for c in self.db.chats.values()
            if c.owner_id == owner_id and c.group_id is None and c.org_id == org_id
        ]
        return sorted(chats, key=lambda c: c.updated_at, reverse=True)

    async def add_used_groups(self, owner_id: UUID, chat_id: UUID, group_ids: list[UUID]) -> None:
        if c := await self.get(owner_id, chat_id):
            used = list(dict.fromkeys([*c.used_group_ids, *group_ids]))
            self.db.chats[chat_id] = c.model_copy(update={"used_group_ids": used})

    async def update(
        self, owner_id: UUID, chat_id: UUID, *, title: str | None, agent_config_id: UUID | None
    ) -> Chat | None:
        c = await self.get(owner_id, chat_id)
        if c is None:
            return None
        changes: dict[str, object] = {}
        if title is not None:
            changes["title"] = title
        if agent_config_id is not None:
            changes["agent_config_id"] = agent_config_id
        updated = c.model_copy(update=changes)
        self.db.chats[chat_id] = updated
        return updated

    async def delete(self, owner_id: UUID, chat_id: UUID) -> bool:
        if await self.get(owner_id, chat_id) is None:
            return False
        del self.db.chats[chat_id]
        self.db.messages = [m for m in self.db.messages if m.chat_id != chat_id]
        return True

    async def add_message(self, message: ChatMessage) -> ChatMessage:
        self.db.messages.append(message)
        chat = self.db.chats.get(message.chat_id)
        if chat:
            self.db.chats[chat.id] = chat.model_copy(update={"updated_at": utcnow()})
        return message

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
        given = {"content": content, "sources": sources, "error": error, "status": status}
        changes: dict[str, Any] = {k: v for k, v in given.items() if v is not None}
        for i, m in enumerate(self.db.messages):
            if m.id == message_id and m.owner_id == owner_id:
                self.db.messages[i] = m.model_copy(update={**changes, "updated_at": utcnow()})

    async def list_messages(self, owner_id: UUID, chat_id: UUID) -> list[ChatMessage]:
        if await self.get(owner_id, chat_id) is None:
            return []
        return [m for m in self.db.messages if m.chat_id == chat_id]


class MemoryDocumentEmbeddingRepo:
    def __init__(self, db: MemoryDB) -> None:
        self.db = db

    async def set(
        self,
        document_id: UUID,
        group_id: UUID,
        model_key: str,
        status: Literal["pending", "indexed", "failed"],
        error: str | None = None,
    ) -> None:
        self.db.doc_embeddings[(document_id, model_key)] = DocumentEmbedding(
            document_id=document_id, group_id=group_id, model_key=model_key, status=status,
            error=error,
        )  # fmt: skip

    async def list_for_group(self, group_id: UUID) -> list[DocumentEmbedding]:
        return [e for e in self.db.doc_embeddings.values() if e.group_id == group_id]

    async def delete_group_model(self, group_id: UUID, model_key: str) -> None:
        for k in [k for k, e in self.db.doc_embeddings.items() if e.group_id == group_id]:
            if k[1] == model_key:
                del self.db.doc_embeddings[k]
