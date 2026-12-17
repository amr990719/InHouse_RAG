"""Operator console API. Tenant rows, status, plan and audit only: no documents, no chats."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_operator, get_container
from app.api.v1.billing import RequestOut, request_out
from app.container import Container
from app.domain.billing import MAX_DOC_PACKS, MAX_SEATS, DuplicateReceipt, QuoteError
from app.domain.models import AuthenticatedUser, OrgKind, Role
from app.domain.tenancy import AuditEntry
from app.ports.auth import AuthError
from app.services.access import NotFound
from app.services.billing import NoPlanOnSale
from app.services.tenant_admin import LastAdmin, TenantSummary, UnknownPlan

router = APIRouter(prefix="/admin", tags=["admin"])


class TenantOut(BaseModel):
    id: UUID
    name: str
    kind: OrgKind
    status: str
    egress_policy: str
    data_source_kind: str | None
    admin_emails: list[str]
    admin_ids: list[UUID]  # same order as admin_emails
    plan_code: str
    subscription_status: str
    seats: int | None
    doc_packs: int | None
    member_count: int
    document_count: int
    data_source_status: str | None

    @classmethod
    def of(cls, t: TenantSummary) -> "TenantOut":
        return cls(
            **{**t.__dict__, "admin_emails": list(t.admin_emails), "admin_ids": list(t.admin_ids)}
        )


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    owner_email: str = Field(min_length=3, max_length=255)
    seats: int = Field(ge=1, le=MAX_SEATS)
    doc_packs: int = Field(ge=1, le=MAX_DOC_PACKS)
    activate: bool = False  # true: active now, no payment; false: incomplete until a payment
    member_emails: list[str] = Field(default_factory=list, max_length=MAX_SEATS)


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class PlanIn(BaseModel):
    seats: int | None = Field(default=None, ge=1, le=MAX_SEATS)
    doc_packs: int | None = Field(default=None, ge=1, le=MAX_DOC_PACKS)
    status: Literal["active", "incomplete", "canceled"] | None = None


class PaymentIn(BaseModel):
    amount_cents: int = Field(ge=1, le=10**10)
    receipt_no: str = Field(min_length=1, max_length=100)
    period_start: datetime
    period_end: datetime
    note: str | None = Field(default=None, max_length=1000)
    seats: int | None = Field(default=None, ge=1, le=MAX_SEATS)
    doc_packs: int | None = Field(default=None, ge=1, le=MAX_DOC_PACKS)


class AdminPaymentOut(BaseModel):
    id: UUID
    tenant_id: UUID
    amount_cents: int
    currency: str
    receipt_no: str
    method: str
    paid_at: datetime
    period_start: datetime
    period_end: datetime
    note: str | None
    recorded_by: UUID
    created_at: datetime


def _payment_out(p: object) -> AdminPaymentOut:
    return AdminPaymentOut(**{k: getattr(p, k) for k in AdminPaymentOut.model_fields})


class AuditOut(BaseModel):
    id: UUID
    actor_id: UUID
    action: str
    tenant_id: UUID | None
    details: dict[str, object]
    created_at: datetime

    @classmethod
    def of(cls, e: AuditEntry) -> "AuditOut":
        return cls(**e.__dict__)


@router.post("/tenants", response_model=TenantOut, status_code=201)
async def create_tenant(
    body: TenantCreate,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> TenantOut:
    members = tuple(dict.fromkeys(e.strip() for e in body.member_emails if e.strip()))
    if 1 + len(members) > body.seats:
        raise HTTPException(422, "The admin and users need more seats than ordered.")
    try:
        created = await c.tenant_admin.create(
            op.id,
            body.name.strip(),
            body.owner_email.strip(),
            body.seats,
            body.doc_packs,
            body.activate,
            members,
        )
    except UnknownPlan:
        raise HTTPException(400, "No plan is on sale.") from None
    except QuoteError as e:
        raise HTTPException(422, str(e)) from None
    except AuthError:
        raise HTTPException(400, "The invitation could not be sent.") from None
    return TenantOut.of(created)


@router.get("/tenants", response_model=list[TenantOut])
async def list_tenants(
    _: AuthenticatedUser = Depends(current_operator), c: Container = Depends(get_container)
) -> list[TenantOut]:
    return [TenantOut.of(t) for t in await c.tenant_admin.list_tenants()]


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
async def get_tenant(
    tenant_id: UUID,
    _: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> TenantOut:
    found = await c.tenant_admin.detail(tenant_id)
    if found is None:
        raise NotFound
    return TenantOut.of(found)


class AdminIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class AdminOut(BaseModel):
    user_id: UUID
    email: str
    role: Role


@router.post("/tenants/{tenant_id}/admins", response_model=AdminOut, status_code=201)
async def add_admin(
    tenant_id: UUID,
    body: AdminIn,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> AdminOut:
    """Makes the person an admin of the company, inviting the account if none exists."""
    try:
        u = await c.tenant_admin.add_admin(op.id, tenant_id, body.email.strip())
    except AuthError:
        raise HTTPException(400, "The invitation could not be sent.") from None
    return AdminOut(user_id=u.id, email=u.email, role=Role.ADMIN)


@router.delete("/tenants/{tenant_id}/admins/{user_id}", status_code=204)
async def remove_admin(
    tenant_id: UUID,
    user_id: UUID,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> None:
    try:
        await c.tenant_admin.remove_admin(op.id, tenant_id, user_id)
    except LastAdmin:
        raise HTTPException(409, "A company must keep at least one admin.") from None


@router.put("/tenants/{tenant_id}/plan", status_code=204)
async def set_plan(
    tenant_id: UUID,
    body: PlanIn,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> None:
    if body.seats is None and body.doc_packs is None and body.status is None:
        raise HTTPException(400, "Give seats, doc_packs or a status.")
    try:
        await c.tenant_admin.set_plan(op.id, tenant_id, body.seats, body.doc_packs, body.status)
    except UnknownPlan:
        raise HTTPException(400, "No plan is on sale.") from None
    except QuoteError as e:
        raise HTTPException(422, str(e)) from None


@router.post("/tenants/{tenant_id}/suspend", status_code=204)
async def suspend(
    tenant_id: UUID,
    body: ReasonIn | None = None,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> None:
    await c.tenant_admin.suspend(op.id, tenant_id, body.reason if body else None)


@router.post("/tenants/{tenant_id}/resume", status_code=204)
async def resume(
    tenant_id: UUID,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> None:
    await c.tenant_admin.resume(op.id, tenant_id)


@router.post("/tenants/{tenant_id}/offboard", status_code=202)
async def offboard(
    tenant_id: UUID,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> None:
    await c.tenant_admin.offboard(op.id, tenant_id)


@router.get("/audit", response_model=list[AuditOut])
async def audit(
    tenant_id: UUID | None = None,
    limit: int = 100,
    _: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> list[AuditOut]:
    return [AuditOut.of(e) for e in await c.tenant_admin.audit(tenant_id, min(limit, 500))]


@router.post("/tenants/{tenant_id}/payments", response_model=AdminPaymentOut, status_code=201)
async def record_payment(
    tenant_id: UUID,
    body: PaymentIn,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> AdminPaymentOut:
    """An offline payment received: the subscription becomes active until `period_end`."""
    try:
        p = await c.billing.ledger.record_payment(
            op.id, tenant_id, body.amount_cents, body.receipt_no, body.period_start,
            body.period_end, body.note, body.seats, body.doc_packs,
        )  # fmt: skip
    except NoPlanOnSale:
        raise HTTPException(400, "No plan is on sale.") from None
    except (QuoteError, ValueError) as e:
        raise HTTPException(422, str(e)) from None
    except DuplicateReceipt:
        raise HTTPException(409, "This receipt number is already recorded.") from None
    return _payment_out(p)


@router.get("/tenants/{tenant_id}/payments", response_model=list[AdminPaymentOut])
async def list_payments(
    tenant_id: UUID,
    _: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> list[AdminPaymentOut]:
    return [_payment_out(p) for p in await c.billing.ledger.payments(tenant_id)]


@router.get("/subscription-requests", response_model=list[RequestOut])
async def admin_list_requests(
    status: Literal["new", "handled"] | None = None,
    _: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> list[RequestOut]:
    return [request_out(r) for r in await c.billing.ledger.requests(None, status)]


@router.post("/subscription-requests/{request_id}/handle", response_model=RequestOut)
async def admin_handle_request(
    request_id: UUID,
    op: AuthenticatedUser = Depends(current_operator),
    c: Container = Depends(get_container),
) -> RequestOut:
    return request_out(await c.billing.ledger.handle(op.id, request_id))
