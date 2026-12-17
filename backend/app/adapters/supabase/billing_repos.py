"""Supabase (PostgREST) billing repositories. Service role only."""

from dataclasses import fields
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from supabase import AsyncClient

from app.domain.billing import Payment, Plan, Subscription, SubscriptionRequest


def _rows(resp: Any) -> list[dict[str, Any]]:
    return list(resp.data or [])


def _dt(v: Any) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def _sub(r: dict[str, Any]) -> Subscription:
    return Subscription(
        tenant_id=UUID(r["tenant_id"]),
        plan_code=r["plan_code"],
        status=r["status"],
        provider=r.get("provider"),
        current_period_start=_dt(r.get("current_period_start")),
        current_period_end=_dt(r.get("current_period_end")),
        past_due_since=_dt(r.get("past_due_since")),
        seats=r.get("seats"),
        doc_packs=r.get("doc_packs"),
    )


class SupabasePlanRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def list(self) -> list[Plan]:
        resp = (
            await self.db.table("plans").select("*").execute()
        )  # inactive rows still apply to old subscriptions
        names = {f.name for f in fields(Plan)}
        return [Plan(**{k: v for k, v in r.items() if k in names}) for r in _rows(resp)]


class SupabaseSubscriptionRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def get(self, tenant_id: UUID) -> Subscription | None:
        resp = (
            await self.db.table("subscriptions")
            .select("*")
            .eq("tenant_id", str(tenant_id))
            .execute()
        )
        return _sub(rows[0]) if (rows := _rows(resp)) else None

    async def save(self, sub: Subscription) -> None:
        row = {
            f.name: (v.isoformat() if isinstance(v := getattr(sub, f.name), datetime) else v)
            for f in fields(Subscription)
        } | {"tenant_id": str(sub.tenant_id), "updated_at": "now()"}
        await self.db.table("subscriptions").upsert(row, on_conflict="tenant_id").execute()


def _row(obj: Any) -> dict[str, Any]:
    return {
        f.name: str(v) if isinstance(v := getattr(obj, f.name), UUID) else
        v.isoformat() if isinstance(v, datetime) else v
        for f in fields(obj)
    }  # fmt: skip


class SupabasePaymentRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def add(self, payment: Payment) -> None:
        await self.db.table("payments").insert(_row(payment)).execute()

    async def list(self, tenant_id: UUID) -> list[Payment]:
        resp = (
            await self.db.table("payments")
            .select("*")
            .eq("tenant_id", str(tenant_id))
            .order("created_at", desc=True)
            .execute()
        )
        return [
            Payment(
                UUID(r["id"]), tenant_id, r["amount_cents"], r["currency"], r["receipt_no"],
                r["method"], _req(_dt(r["paid_at"])), _req(_dt(r["period_start"])),
                _req(_dt(r["period_end"])), r.get("note"), UUID(r["recorded_by"]),
                _req(_dt(r["created_at"])),
            )
            for r in _rows(resp)
        ]  # fmt: skip


def _req(v: datetime | None) -> datetime:
    assert v is not None
    return v


def _request(r: dict[str, Any]) -> SubscriptionRequest:
    return SubscriptionRequest(
        UUID(r["id"]), UUID(r["tenant_id"]), UUID(r["requested_by"]), r["seats"], r["doc_packs"],
        r.get("message"), r["status"], _req(_dt(r["created_at"])),
        UUID(r["handled_by"]) if r.get("handled_by") else None, _dt(r.get("handled_at")),
    )  # fmt: skip


class SupabaseRequestRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def add(self, req: SubscriptionRequest) -> None:
        await self.db.table("subscription_requests").insert(_row(req)).execute()

    async def get(self, request_id: UUID) -> SubscriptionRequest | None:
        resp = (
            await self.db.table("subscription_requests")
            .select("*")
            .eq("id", str(request_id))
            .execute()
        )
        return _request(rows[0]) if (rows := _rows(resp)) else None

    async def save(self, req: SubscriptionRequest) -> None:
        await self.db.table("subscription_requests").upsert(_row(req), on_conflict="id").execute()

    async def list(
        self, tenant_id: UUID | None = None, status: str | None = None
    ) -> list[SubscriptionRequest]:
        q = self.db.table("subscription_requests").select("*")
        if tenant_id:
            q = q.eq("tenant_id", str(tenant_id))
        if status:
            q = q.eq("status", status)
        return [_request(r) for r in _rows(await q.order("created_at", desc=True).execute())]


class SupabaseUsageCounterRepo:
    def __init__(self, client: AsyncClient) -> None:
        self.db = client

    async def consume(self, tenant_id: UUID, credits: float, limit: float | None) -> bool:
        resp = await self.db.rpc(
            "consume_credits",
            {"p_tenant": str(tenant_id), "p_credits": credits, "p_limit": limit},
        ).execute()
        return bool(resp.data)

    async def used(self, tenant_id: UUID) -> float:
        period = datetime.now(UTC).strftime("%Y-%m-01")
        resp = (
            await self.db.table("usage_counters")
            .select("credits")
            .eq("tenant_id", str(tenant_id))
            .eq("period", period)
            .execute()
        )
        return float(rows[0]["credits"]) if (rows := _rows(resp)) else 0.0
