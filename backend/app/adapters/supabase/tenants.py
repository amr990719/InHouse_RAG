import base64
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from supabase import AsyncClient

from app.domain.models import utcnow
from app.domain.tenancy import (
    AuditEntry,
    DataSource,
    DataSourceRecord,
    DataSourceUnavailable,
    TenantContext,
)


def _rows(resp: Any) -> list[dict[str, Any]]:
    return list(resp.data or [])


def _source(r: dict[str, Any]) -> DataSourceRecord:
    key = r.get("encrypted_api_key")
    checked = r.get("last_checked_at")
    return DataSourceRecord(
        tenant_id=UUID(r["tenant_id"]),
        source=DataSource(
            id=UUID(r["id"]),
            kind=r["kind"],
            collection=r.get("collection") or "",
            embedding_dimensions=r["embedding_dimensions"],
            updated_at=datetime.fromisoformat(r["updated_at"]),
            url=r.get("url") or "",
            encrypted_api_key=base64.b64decode(key) if key else None,
        ),
        key_last4=r.get("key_last4") or "",
        status=r["status"],
        last_checked_at=datetime.fromisoformat(checked) if checked else None,
        last_error=r.get("last_error"),
    )


def _context(t: dict[str, Any], ds: DataSource | None) -> TenantContext:
    return TenantContext(
        tenant_id=UUID(t["id"]),
        status=t["status"],
        data_source=ds,
        default_agent_id=UUID(t["default_agent_id"]) if t.get("default_agent_id") else None,
        allow_personal_agents=t["allow_personal_agents"],
        egress_policy=t["egress_policy"],
        embedding_model=t.get("embedding_model"),
    )


class SupabaseTenantRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def _rows(self, table: str, col: str, value: object) -> list[dict[str, Any]]:
        resp = await self.db.table(table).select("*").eq(col, str(value)).execute()
        return _rows(resp)

    async def get(self, tenant_id: UUID) -> TenantContext | None:
        rows = await self._rows("tenants", "id", tenant_id)
        if not rows:
            return None
        ds = None
        if rows[0].get("data_source_id"):
            r = await self._rows("tenant_data_sources", "id", rows[0]["data_source_id"])
            if not r:  # never fall back to the platform store
                raise DataSourceUnavailable("The data source is not configured.")
            ds = _source(r[0]).source
        return _context(rows[0], ds)

    async def ensure(self, tenant_id: UUID) -> None:
        await (
            self.db.table("tenants")
            .upsert({"id": str(tenant_id)}, on_conflict="id", ignore_duplicates=True)
            .execute()
        )

    async def list_all(self, limit: int = 200) -> list[TenantContext]:
        resp = await self.db.table("tenants").select("*").limit(limit).execute()
        return [_context(t, None) for t in _rows(resp)]

    async def _set(self, tenant_id: UUID, changes: dict[str, Any]) -> None:
        await self.ensure(tenant_id)
        await self.db.table("tenants").update(changes).eq("id", str(tenant_id)).execute()

    async def set_status(self, tenant_id: UUID, status: str, reason: str | None = None) -> None:
        await self._set(
            tenant_id,
            {
                "status": status,
                "suspended_at": utcnow().isoformat() if status != "active" else None,
                "suspended_reason": reason if status != "active" else None,
            },
        )

    async def set_default_agent(self, tenant_id: UUID, agent_id: UUID | None) -> None:
        await self._set(tenant_id, {"default_agent_id": str(agent_id) if agent_id else None})

    async def set_egress_policy(self, tenant_id: UUID, policy: str) -> None:
        await self._set(tenant_id, {"egress_policy": policy})

    async def set_embedding_model(self, tenant_id: UUID, key: str | None) -> None:
        await self._set(tenant_id, {"embedding_model": key})

    async def get_source(self, tenant_id: UUID) -> DataSourceRecord | None:
        t = await self._rows("tenants", "id", tenant_id)
        if not t or not t[0].get("data_source_id"):
            return None
        r = await self._rows("tenant_data_sources", "id", t[0]["data_source_id"])
        return _source(r[0]) if r else None

    async def save_source(self, record: DataSourceRecord) -> DataSourceRecord:
        s = record.source
        row: dict[str, Any] = {
            "tenant_id": str(record.tenant_id),
            "kind": s.kind,
            "url": s.url or None,
            "encrypted_api_key": (
                base64.b64encode(s.encrypted_api_key).decode() if s.encrypted_api_key else None
            ),
            "key_last4": record.key_last4 or None,
            "collection": s.collection or None,
            "embedding_dimensions": s.embedding_dimensions,
            "status": record.status,
            "last_checked_at": (
                record.last_checked_at.isoformat() if record.last_checked_at else None
            ),
            "last_error": record.last_error,
            "updated_at": utcnow().isoformat(),
        }  # fmt: skip
        current = await self.get_source(record.tenant_id)
        table = self.db.table("tenant_data_sources")
        if current:
            resp = await table.update(row).eq("id", str(current.source.id)).execute()
        else:
            resp = await table.insert(row).execute()
        saved = _source(_rows(resp)[0])
        await self._set(record.tenant_id, {"data_source_id": str(saved.source.id)})
        return saved

    async def retire_source(self, tenant_id: UUID) -> None:
        current = await self.get_source(tenant_id)
        await self._set(tenant_id, {"data_source_id": None})
        if current:
            await (
                self.db.table("tenant_data_sources")
                .update({"status": "disabled", "encrypted_api_key": None})
                .eq("id", str(current.source.id))
                .execute()
            )

    async def mark_health(self, source_id: UUID, status: str, error: str | None) -> None:
        await (
            self.db.table("tenant_data_sources")
            .update(
                {"status": status, "last_error": error, "last_checked_at": utcnow().isoformat()}
            )
            .eq("id", str(source_id))
            .execute()
        )

    async def list_sources(self) -> list[DataSourceRecord]:
        resp = (
            await self.db.table("tenants").select("tenant_data_sources!data_source_id(*)").execute()
        )
        return [
            _source(r["tenant_data_sources"]) for r in _rows(resp) if r.get("tenant_data_sources")
        ]


class SupabaseAuditRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def add(
        self, actor_id: UUID, action: str, tenant_id: UUID | None, details: dict[str, object]
    ) -> None:
        await (
            self.db.table("admin_audit")
            .insert(
                {
                    "actor_id": str(actor_id),
                    "action": action,
                    "tenant_id": str(tenant_id) if tenant_id else None,
                    "details": json.loads(json.dumps(details, default=str)),
                }
            )
            .execute()
        )

    async def recent(self, tenant_id: UUID | None = None, limit: int = 100) -> list[AuditEntry]:
        q = self.db.table("admin_audit").select("*")
        if tenant_id:
            q = q.eq("tenant_id", str(tenant_id))
        resp = await q.order("created_at", desc=True).limit(limit).execute()
        return [
            AuditEntry(
                id=UUID(r["id"]),
                actor_id=UUID(r["actor_id"]),
                action=r["action"],
                tenant_id=UUID(r["tenant_id"]) if r.get("tenant_id") else None,
                details=r.get("details") or {},
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in _rows(resp)
        ]


class SupabaseOperatorRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def is_operator(self, user_id: UUID) -> bool:
        resp = await self.db.table("users").select("is_operator").eq("id", str(user_id)).execute()
        rows = _rows(resp)
        return bool(rows and rows[0]["is_operator"])

    async def grant(self, email: str) -> bool:
        resp = await (
            self.db.table("users").update({"is_operator": True}).ilike("email", email).execute()
        )
        return bool(_rows(resp))
