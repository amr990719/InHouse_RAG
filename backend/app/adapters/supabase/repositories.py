"""Supabase (PostgREST) implementations of the repository ports. Service role only."""

import base64
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import AsyncClient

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
    OutboxEvent,
    OutboxEventType,
    Role,
    UsageRecord,
    User,
    Visibility,
)

LEASE = "5 minutes"


def _rows(resp: Any) -> list[dict[str, Any]]:
    return list(resp.data or [])


def _agent_row(c: AgentConfig) -> dict[str, Any]:
    row = c.model_dump(mode="json", exclude={"encrypted_api_key"})
    row["encrypted_api_key"] = (
        base64.b64encode(c.encrypted_api_key).decode() if c.encrypted_api_key else None
    )
    return row


def _agent(row: dict[str, Any]) -> AgentConfig:
    key = row.get("encrypted_api_key")
    return AgentConfig.model_validate(
        {**row, "encrypted_api_key": base64.b64decode(key) if key else None}
    )


class SupabaseUserRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    # UserRepo
    async def get_or_create(self, user_id: UUID, email: str) -> User:
        await (
            self.db.table("users")
            .upsert({"id": str(user_id), "email": email}, on_conflict="id", ignore_duplicates=True)
            .execute()
        )
        rows = _rows(await self.db.table("users").select("*").eq("id", str(user_id)).execute())
        return User.model_validate(rows[0])

    async def get_by_email(self, email: str) -> User | None:
        rows = _rows(await self.db.table("users").select("*").ilike("email", email).execute())
        return User.model_validate(rows[0]) if rows else None


class SupabaseOrgRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def ensure_personal(self, user_id: UUID, email: str) -> None:
        await (
            self.db.table("organizations")
            .upsert(
                {"id": str(user_id), "name": email, "kind": "personal"},
                on_conflict="id",
                ignore_duplicates=True,
            )
            .execute()
        )
        await self.set_member(user_id, user_id, Role.ADMIN)

    async def create_company(self, owner_id: UUID, name: str) -> Organization:
        resp = await (
            self.db.table("organizations").insert({"name": name, "kind": "company"}).execute()
        )
        org = Organization.model_validate(_rows(resp)[0])
        await self.set_member(org.id, owner_id, Role.ADMIN)
        return org

    async def get(self, org_id: UUID) -> Organization | None:
        resp = await self.db.table("organizations").select("*").eq("id", str(org_id)).execute()
        rows = _rows(resp)
        return Organization.model_validate(rows[0]) if rows else None

    async def list_for_user(self, user_id: UUID) -> list[tuple[Organization, Role]]:
        resp = await (
            self.db.table("memberships")
            .select("role, organizations(*)")
            .eq("user_id", str(user_id))
            .execute()
        )
        return [
            (Organization.model_validate(r["organizations"]), Role(r["role"])) for r in _rows(resp)
        ]

    async def role(self, org_id: UUID, user_id: UUID) -> Role | None:
        resp = await (
            self.db.table("memberships")
            .select("role")
            .eq("org_id", str(org_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = _rows(resp)
        return Role(rows[0]["role"]) if rows else None

    async def members(self, org_id: UUID) -> list[Membership]:
        resp = await (
            self.db.table("memberships")
            .select("org_id, user_id, role, users(email)")
            .eq("org_id", str(org_id))
            .execute()
        )
        return [
            Membership(
                org_id=r["org_id"],
                user_id=r["user_id"],
                role=r["role"],
                email=(r.get("users") or {}).get("email", ""),
            )
            for r in _rows(resp)
        ]

    async def set_member(self, org_id: UUID, user_id: UUID, role: Role) -> None:
        await (
            self.db.table("memberships")
            .upsert(
                {"org_id": str(org_id), "user_id": str(user_id), "role": role.value},
                on_conflict="org_id,user_id",
            )
            .execute()
        )

    async def remove_member(self, org_id: UUID, user_id: UUID) -> None:
        await (
            self.db.table("memberships")
            .delete()
            .eq("org_id", str(org_id))
            .eq("user_id", str(user_id))
            .execute()
        )


class SupabaseGroupRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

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
        row: dict[str, Any] = {
            "owner_id": str(org_id),
            "name": name,
            "description": description,
            "visibility": visibility.value,
            "private_to": str(private_to) if private_to else None,
        }
        if embedding_models is not None:
            row["embedding_models"] = embedding_models
        resp = await self.db.table("groups").insert(row).execute()
        return Group.model_validate(_rows(resp)[0])

    async def set_visibility(self, group_id: UUID, visibility: Visibility) -> Group | None:
        resp = await (
            self.db.table("groups")
            .update({"visibility": visibility.value})
            .eq("id", str(group_id))
            .neq("visibility", Visibility.PRIVATE.value)
            .execute()
        )
        rows = _rows(resp)
        return Group.model_validate(rows[0]) if rows else None

    async def set_embedding_models(self, group_id: UUID, keys: list[str]) -> Group | None:
        resp = await (
            self.db.table("groups")
            .update({"embedding_models": keys})
            .eq("id", str(group_id))
            .execute()
        )
        rows = _rows(resp)
        return Group.model_validate(rows[0]) if rows else None

    async def get(self, group_id: UUID) -> Group | None:
        resp = await self.db.table("groups").select("*").eq("id", str(group_id)).limit(1).execute()
        rows = _rows(resp)
        return Group.model_validate(rows[0]) if rows else None

    async def list_by_orgs(self, org_ids: list[UUID]) -> list[Group]:
        resp = await (
            self.db.table("groups")
            .select("*")
            .in_("owner_id", [str(o) for o in org_ids])
            .order("created_at")
            .execute()
        )
        return [Group.model_validate(r) for r in _rows(resp)]

    async def update(
        self, group_id: UUID, *, name: str | None, description: str | None
    ) -> Group | None:
        changes = {k: v for k, v in {"name": name, "description": description}.items() if v}
        if not changes:
            return await self.get(group_id)
        resp = await self.db.table("groups").update(changes).eq("id", str(group_id)).execute()
        rows = _rows(resp)
        return Group.model_validate(rows[0]) if rows else None

    async def delete(self, group_id: UUID) -> bool:
        resp = await self.db.rpc("delete_group_with_events", {"p_group": str(group_id)}).execute()
        return bool(resp.data)


def _duplicate(e: APIError) -> bool:
    return e.code == "23505"  # unique violation


class SupabaseAccessRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def departments(self, org_id: UUID) -> list[Department]:
        resp = await (
            self.db.table("departments")
            .select("id, org_id, name, created_at, department_members(user_id)")
            .eq("org_id", str(org_id))
            .order("name")
            .execute()
        )
        return [
            Department.model_validate(
                {**r, "member_ids": [m["user_id"] for m in r.get("department_members") or []]}
            )
            for r in _rows(resp)
        ]

    async def create_department(self, org_id: UUID, name: str) -> Department:
        row = {"org_id": str(org_id), "name": name}
        try:
            resp = await self.db.table("departments").insert(row).execute()
        except APIError as e:
            if _duplicate(e):
                raise DuplicateDepartment from None
            raise
        return Department.model_validate(_rows(resp)[0])

    async def rename_department(self, org_id: UUID, department_id: UUID, name: str) -> bool:
        try:
            resp = await (
                self.db.table("departments")
                .update({"name": name})
                .eq("id", str(department_id))
                .eq("org_id", str(org_id))
                .execute()
            )
        except APIError as e:
            if _duplicate(e):
                raise DuplicateDepartment from None
            raise
        return bool(_rows(resp))

    async def delete_department(self, org_id: UUID, department_id: UUID) -> bool:
        resp = await (
            self.db.table("departments")
            .delete()
            .eq("id", str(department_id))
            .eq("org_id", str(org_id))
            .execute()
        )
        return bool(_rows(resp))  # members and grants go with it (ON DELETE CASCADE)

    async def set_department_member(
        self, org_id: UUID, department_id: UUID, user_id: UUID, member: bool
    ) -> None:
        table = self.db.table("department_members")
        row = {
            "org_id": str(org_id),
            "department_id": str(department_id),
            "user_id": str(user_id),
        }
        if member:
            await table.upsert(
                row, on_conflict="department_id,user_id", ignore_duplicates=True
            ).execute()
        else:
            await table.delete().match(row).execute()

    async def departments_of(self, org_id: UUID, user_id: UUID) -> set[UUID]:
        resp = await (
            self.db.table("department_members")
            .select("department_id")
            .eq("org_id", str(org_id))
            .eq("user_id", str(user_id))
            .execute()
        )
        return {UUID(r["department_id"]) for r in _rows(resp)}

    async def grants(self, org_id: UUID) -> list[FolderGrant]:
        resp = await self.db.table("folder_grants").select("*").eq("org_id", str(org_id)).execute()
        return [FolderGrant.model_validate(r) for r in _rows(resp)]

    async def add_grant(self, grant: FolderGrant) -> None:
        try:
            await self.db.table("folder_grants").insert(grant.model_dump(mode="json")).execute()
        except APIError as e:
            if not _duplicate(e):  # already granted
                raise

    async def remove_grant(self, org_id: UUID, grant_id: UUID) -> None:
        await (
            self.db.table("folder_grants")
            .delete()
            .eq("id", str(grant_id))
            .eq("org_id", str(org_id))
            .execute()
        )


class SupabaseDocumentRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def create_with_event(self, doc: Document) -> Document:
        resp = await self.db.rpc(
            "create_document_with_event", {"p_doc": doc.model_dump(mode="json")}
        ).execute()
        return Document.model_validate(resp.data)

    async def get(self, document_id: UUID) -> Document | None:
        resp = await (
            self.db.table("documents").select("*").eq("id", str(document_id)).limit(1).execute()
        )
        rows = _rows(resp)
        return Document.model_validate(rows[0]) if rows else None

    async def list_by_group(self, group_id: UUID) -> list[Document]:
        resp = await (
            self.db.table("documents")
            .select("*")
            .eq("group_id", str(group_id))
            .order("created_at")
            .execute()
        )
        return [Document.model_validate(r) for r in _rows(resp)]

    async def list_by_groups(self, group_ids: list[UUID]) -> list[Document]:
        if not group_ids:
            return []
        resp = await (
            self.db.table("documents")
            .select("*")
            .in_("group_id", [str(g) for g in group_ids])
            .order("created_at")
            .execute()
        )
        return [Document.model_validate(r) for r in _rows(resp)]

    async def mark_deleting_with_event(self, document_id: UUID) -> bool:
        resp = await self.db.rpc(
            "mark_document_deleting_with_event", {"p_document": str(document_id)}
        ).execute()
        return bool(resp.data)

    async def requeue_all(self) -> int:
        resp = await self.db.rpc("requeue_documents").execute()
        return int(str(resp.data or 0))

    async def requeue_tenant(self, tenant_id: UUID) -> int:
        resp = await self.db.rpc("requeue_tenant_documents", {"p_owner": str(tenant_id)}).execute()
        return int(str(resp.data or 0))

    async def requeue_group(self, group_id: UUID) -> int:
        resp = await self.db.rpc("requeue_group_documents", {"p_group": str(group_id)}).execute()
        return int(str(resp.data or 0))

    async def get_any(self, document_id: UUID) -> Document | None:
        resp = await self.db.table("documents").select("*").eq("id", str(document_id)).execute()
        rows = _rows(resp)
        return Document.model_validate(rows[0]) if rows else None

    async def set_status(
        self, document_id: UUID, status: DocumentStatus, error: str | None = None
    ) -> None:
        await (
            self.db.table("documents")
            .update({"status": status.value, "error": error})
            .eq("id", str(document_id))
            .execute()
        )

    async def set_index_report(self, document_id: UUID, report: dict[str, Any]) -> None:
        await (
            self.db.table("documents")
            .update({"index_report": report})
            .eq("id", str(document_id))
            .execute()
        )

    async def purge(self, document_id: UUID) -> None:
        await self.db.table("documents").delete().eq("id", str(document_id)).execute()


class SupabaseAgentConfigRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def create(self, config: AgentConfig) -> AgentConfig:
        resp = await self.db.table("agent_configs").insert(_agent_row(config)).execute()
        return _agent(_rows(resp)[0])

    async def get(self, config_id: UUID) -> AgentConfig | None:
        resp = await self.db.table("agent_configs").select("*").eq("id", str(config_id)).execute()
        rows = _rows(resp)
        return _agent(rows[0]) if rows else None

    async def list_for_user(self, user_id: UUID, org_ids: list[UUID]) -> list[AgentConfig]:
        cond = f"owner_user_id.eq.{user_id}"
        if org_ids:
            cond += f",org_id.in.({','.join(str(o) for o in org_ids)})"
        resp = await self.db.table("agent_configs").select("*").or_(cond).execute()
        return [_agent(r) for r in _rows(resp)]

    async def save(self, config: AgentConfig) -> AgentConfig:
        resp = await self.db.table("agent_configs").upsert(_agent_row(config)).execute()
        return _agent(_rows(resp)[0])

    async def list_with_endpoints(self) -> list[AgentConfig]:
        resp = (
            await self.db.table("agent_configs").select("*").not_.is_("base_url", "null").execute()
        )
        return [_agent(r) for r in _rows(resp)]

    async def delete(self, owner_id: UUID, config_id: UUID) -> bool:
        resp = await (
            self.db.table("agent_configs")
            .delete()
            .eq("id", str(config_id))
            .eq("owner_user_id", str(owner_id))
            .execute()
        )
        return bool(_rows(resp))


def _emb_row(m: EmbeddingModel) -> dict[str, Any]:
    row = m.model_dump(mode="json", exclude={"encrypted_api_key"})
    row["encrypted_api_key"] = (
        base64.b64encode(m.encrypted_api_key).decode() if m.encrypted_api_key else None
    )
    return row


def _emb(row: dict[str, Any]) -> EmbeddingModel:
    key = row.get("encrypted_api_key")
    return EmbeddingModel.model_validate(
        {**row, "encrypted_api_key": base64.b64decode(key) if key else None}
    )


class SupabaseEmbeddingModelRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def get(self, org_id: UUID, model_id: UUID) -> EmbeddingModel | None:
        resp = await (
            self.db.table("embedding_models")
            .select("*")
            .eq("id", str(model_id))
            .eq("org_id", str(org_id))
            .execute()
        )
        rows = _rows(resp)
        return _emb(rows[0]) if rows else None

    async def add(self, model: EmbeddingModel) -> EmbeddingModel:
        try:
            resp = await self.db.table("embedding_models").insert(_emb_row(model)).execute()
        except APIError as e:
            if e.code == "23505":  # unique (org_id, key)
                raise DuplicateEmbeddingModel from None
            raise
        return _emb(_rows(resp)[0])

    async def delete(self, org_id: UUID, model_id: UUID) -> bool:
        resp = await (
            self.db.table("embedding_models")
            .delete()
            .eq("id", str(model_id))
            .eq("org_id", str(org_id))
            .execute()
        )
        return bool(_rows(resp))

    async def list(self, org_id: UUID) -> list[EmbeddingModel]:
        resp = (
            await self.db.table("embedding_models").select("*").eq("org_id", str(org_id)).execute()
        )
        return [_emb(r) for r in _rows(resp)]


class SupabaseUsageRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def record(self, usage: UsageRecord) -> None:
        await self.db.table("usage_records").insert(usage.model_dump(mode="json")).execute()


class SupabaseOutboxRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def claim(self, limit: int, types: Sequence[OutboxEventType]) -> list[OutboxEvent]:
        args = {"p_limit": limit, "p_lease": LEASE, "p_types": [t.value for t in types]}
        resp = await self.db.rpc("claim_outbox_events", args).execute()
        return [OutboxEvent.model_validate(r) for r in _rows(resp)]

    async def enqueue(self, type_: OutboxEventType, payload: dict[str, Any]) -> None:
        await (
            self.db.table("outbox_events")
            .insert({"type": type_.value, "payload": payload})
            .execute()
        )

    async def complete(self, event_id: UUID) -> None:
        await (
            self.db.table("outbox_events")
            .update({"processed_at": "now()"})
            .eq("id", str(event_id))
            .execute()
        )

    async def fail(self, event_id: UUID, error: str, retry_at: datetime | None) -> None:
        changes: dict[str, Any] = {"last_error": error}
        if retry_at is None:
            changes["processed_at"] = "now()"  # given up
        else:
            changes["available_at"] = retry_at.isoformat()
        await self.db.table("outbox_events").update(changes).eq("id", str(event_id)).execute()


class SupabaseChatRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def create(
        self,
        owner_id: UUID,
        group_id: UUID | None,
        title: str,
        agent_config_id: UUID | None,
        org_id: UUID | None = None,
    ) -> Chat:
        row = {
            "owner_id": str(owner_id),
            "group_id": str(group_id) if group_id else None,
            "org_id": str(org_id) if org_id else None,
            "title": title,
            "agent_config_id": str(agent_config_id) if agent_config_id else None,
        }
        return Chat.model_validate(_rows(await self.db.table("chats").insert(row).execute())[0])

    async def get(self, owner_id: UUID, chat_id: UUID) -> Chat | None:
        resp = await (
            self.db.table("chats")
            .select("*")
            .eq("id", str(chat_id))
            .eq("owner_id", str(owner_id))
            .limit(1)
            .execute()
        )
        rows = _rows(resp)
        return Chat.model_validate(rows[0]) if rows else None

    async def list_by_group(self, owner_id: UUID, group_id: UUID) -> list[Chat]:
        resp = await (
            self.db.table("chats")
            .select("*")
            .eq("owner_id", str(owner_id))
            .eq("group_id", str(group_id))
            .order("updated_at", desc=True)
            .execute()
        )
        return [Chat.model_validate(r) for r in _rows(resp)]

    async def list_by_org(self, owner_id: UUID, org_id: UUID) -> list[Chat]:
        resp = await (
            self.db.table("chats")
            .select("*")
            .eq("owner_id", str(owner_id))
            .eq("org_id", str(org_id))
            .is_("group_id", "null")
            .order("updated_at", desc=True)
            .execute()
        )
        return [Chat.model_validate(r) for r in _rows(resp)]

    async def add_used_groups(self, owner_id: UUID, chat_id: UUID, group_ids: list[UUID]) -> None:
        chat = await self.get(owner_id, chat_id)  # one answer at a time per chat: no race
        if chat is None or set(group_ids) <= set(chat.used_group_ids):
            return
        used = list(dict.fromkeys([*chat.used_group_ids, *group_ids]))
        await (
            self.db.table("chats")
            .update({"used_group_ids": [str(g) for g in used]})
            .eq("id", str(chat_id))
            .eq("owner_id", str(owner_id))
            .execute()
        )

    async def update(
        self, owner_id: UUID, chat_id: UUID, *, title: str | None, agent_config_id: UUID | None
    ) -> Chat | None:
        changes: dict[str, Any] = {}
        if title is not None:
            changes["title"] = title
        if agent_config_id is not None:
            changes["agent_config_id"] = str(agent_config_id)
        if not changes:
            return await self.get(owner_id, chat_id)
        resp = await (
            self.db.table("chats")
            .update(changes)
            .eq("id", str(chat_id))
            .eq("owner_id", str(owner_id))
            .execute()
        )
        rows = _rows(resp)
        return Chat.model_validate(rows[0]) if rows else None

    async def delete(self, owner_id: UUID, chat_id: UUID) -> bool:
        resp = await (
            self.db.table("chats")
            .delete()
            .eq("id", str(chat_id))
            .eq("owner_id", str(owner_id))
            .execute()
        )
        return bool(_rows(resp))  # messages go with it (ON DELETE CASCADE)

    async def add_message(self, message: ChatMessage) -> ChatMessage:
        resp = (
            await self.db.table("chat_messages").insert(message.model_dump(mode="json")).execute()
        )
        await (
            self.db.table("chats")
            .update({"updated_at": "now()"})
            .eq("id", str(message.chat_id))
            .execute()
        )
        return ChatMessage.model_validate(_rows(resp)[0])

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
        changes["updated_at"] = "now()"
        await (
            self.db.table("chat_messages")
            .update(changes)
            .eq("id", str(message_id))
            .eq("owner_id", str(owner_id))
            .execute()
        )

    async def list_messages(self, owner_id: UUID, chat_id: UUID) -> list[ChatMessage]:
        resp = await (
            self.db.table("chat_messages")
            .select("*")
            .eq("chat_id", str(chat_id))
            .eq("owner_id", str(owner_id))
            .order("created_at")
            .execute()
        )
        return [ChatMessage.model_validate(r) for r in _rows(resp)]


class SupabaseDocumentEmbeddingRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def set(
        self,
        document_id: UUID,
        group_id: UUID,
        model_key: str,
        status: Literal["pending", "indexed", "failed"],
        error: str | None = None,
    ) -> None:
        await (
            self.db.table("document_embeddings")
            .upsert(
                {
                    "document_id": str(document_id),
                    "group_id": str(group_id),
                    "model_key": model_key,
                    "status": status,
                    "error": error,
                },
                on_conflict="document_id,model_key",
            )
            .execute()
        )

    async def list_for_group(self, group_id: UUID) -> list[DocumentEmbedding]:
        resp = await (
            self.db.table("document_embeddings").select("*").eq("group_id", str(group_id)).execute()
        )
        return [DocumentEmbedding.model_validate(r) for r in _rows(resp)]

    async def delete_group_model(self, group_id: UUID, model_key: str) -> None:
        await (
            self.db.table("document_embeddings")
            .delete()
            .eq("group_id", str(group_id))
            .eq("model_key", model_key)
            .execute()
        )
