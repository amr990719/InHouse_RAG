import math
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.billing import (
    MAX_DOC_PACKS,
    MAX_SEATS,
    Plan,
    Quote,
    QuoteError,
    quote,
)
from app.domain.models import AuthenticatedUser
from app.services.billing import MAX_OPEN_REQUESTS, NoPlanOnSale, TooManyRequests

router = APIRouter(tags=["billing"])


class PlanOut(BaseModel):
    code: str
    name: str
    status: str  # active | past_due | canceled | incomplete | none
    writable: bool
    blocker: str | None
    current_period_end: datetime | None
    limits: dict[str, float | bool | None]
    used: dict[str, float]  # same keys as limits (credits = this period)
    seats: int | None  # bought quantities; None on free and old plans
    doc_packs: int | None
    monthly_total_cents: int  # estimate from the price list
    days_left: int | None  # until current_period_end, 0 once passed; None without a paid period


class PricingOut(BaseModel):
    currency: str
    price_per_seat_cents: int
    doc_pack_size: int
    price_per_doc_pack_cents: int
    min_seats: int
    min_doc_packs: int
    max_seats: int
    max_doc_packs: int
    storage_mb_per_doc_pack: int
    credits_per_seat_month: float
    features: dict[str, bool]


class QuoteOut(BaseModel):
    seats: int
    doc_packs: int
    currency: str
    seats_total_cents: int
    doc_packs_total_cents: int
    monthly_total_cents: int
    limits: dict[str, float]  # members, documents, storage_mb, credits


class Quantities(BaseModel):
    seats: int = Field(ge=1, le=MAX_SEATS)
    doc_packs: int = Field(ge=1, le=MAX_DOC_PACKS)


class PaymentOut(BaseModel):
    id: UUID
    amount_cents: int
    currency: str
    receipt_no: str
    method: str
    paid_at: datetime
    period_start: datetime
    period_end: datetime


class RequestIn(BaseModel):
    seats: int = Field(ge=1, le=MAX_SEATS)
    doc_packs: int = Field(ge=1, le=MAX_DOC_PACKS)
    message: str | None = Field(default=None, max_length=1000)


class RequestOut(BaseModel):
    id: UUID
    tenant_id: UUID
    requested_by: UUID
    seats: int
    doc_packs: int
    message: str | None
    status: str
    created_at: datetime
    handled_by: UUID | None
    handled_at: datetime | None


async def _plan_on_sale(c: Container) -> Plan:
    plan = await c.billing.plans.on_sale()
    if plan is None:
        raise HTTPException(404, "No plan is on sale.")
    return plan


@router.get("/plans", response_model=PricingOut)
async def get_pricing(c: Container = Depends(get_container)) -> PricingOut:
    """Public price list for the calculator (the one plan on sale)."""
    p = await _plan_on_sale(c)
    return PricingOut(
        currency=p.currency, price_per_seat_cents=p.price_per_seat_cents,
        doc_pack_size=p.doc_pack_size, price_per_doc_pack_cents=p.price_per_doc_pack_cents,
        min_seats=p.min_seats, min_doc_packs=p.min_doc_packs,
        max_seats=MAX_SEATS, max_doc_packs=MAX_DOC_PACKS,
        storage_mb_per_doc_pack=p.storage_mb_per_doc_pack,
        credits_per_seat_month=p.credits_per_seat_month,
        features={
            "allow_byo_vector_db": p.allow_byo_vector_db,
            "allow_custom_llm": p.allow_custom_llm,
        },
    )  # fmt: skip


@router.get("/quote", response_model=QuoteOut)
async def get_quote(seats: int, doc_packs: int, c: Container = Depends(get_container)) -> QuoteOut:
    return _quote_out(await _order(c, seats, doc_packs))


async def _order(c: Container, seats: int, doc_packs: int) -> Quote:
    try:
        return quote(await _plan_on_sale(c), seats, doc_packs)
    except QuoteError as e:
        raise HTTPException(422, str(e)) from None


def _quote_out(q: Quote) -> QuoteOut:
    return QuoteOut(
        seats=q.seats, doc_packs=q.doc_packs, currency=q.currency,
        seats_total_cents=q.seats_total_cents, doc_packs_total_cents=q.doc_packs_total_cents,
        monthly_total_cents=q.monthly_total_cents,
        limits={"members": q.members, "documents": q.documents,
                "storage_mb": q.storage_mb, "credits": q.credits},
    )  # fmt: skip


async def _plan_out(c: Container, org_id: UUID) -> PlanOut:
    eff, usage = await c.billing.plans.effective(org_id), await c.billing.plans.usage(org_id)
    sub = await c.billing.subs.get(org_id)
    p = eff.plan
    seats = (sub.seats or p.min_seats) if p.sized and sub else None
    packs = (sub.doc_packs or p.min_doc_packs) if p.sized and sub else None
    total = (
        quote(p, seats, packs).monthly_total_cents
        if seats is not None and packs is not None
        else p.price_monthly_cents
    )
    end = sub.current_period_end if sub else None
    days_left = (
        max(0, math.ceil((end - c.billing.plans.now()).total_seconds() / 86400)) if end else None
    )
    return PlanOut(
        code=p.code,
        name=p.name,
        status=eff.status,
        writable=eff.writable,
        blocker=eff.blocker,
        current_period_end=end,
        limits={
            "projects": p.max_projects,
            "documents": p.max_documents,
            "storage_mb": p.max_storage_mb,
            "members": p.max_members,
            "credits": p.monthly_credits,
            "byo_vector_db": p.allow_byo_vector_db,
            "custom_llm": p.allow_custom_llm,
        },
        used={
            "projects": usage.projects,
            "documents": usage.documents,
            "storage_mb": usage.storage_mb,
            "members": usage.members,
            "credits": usage.credits,
        },
        seats=seats,
        doc_packs=packs,
        monthly_total_cents=total,
        days_left=days_left,
    )


@router.get("/orgs/{org_id}/plan", response_model=PlanOut)
async def get_plan(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> PlanOut:
    await c.access.org_role(user.id, org_id, admin=True)
    return await _plan_out(c, org_id)


@router.get("/orgs/{org_id}/payments", response_model=list[PaymentOut])
async def payments(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[PaymentOut]:
    """The workspace's own payment history (no internal notes)."""
    await c.access.org_role(user.id, org_id, admin=True)
    return [PaymentOut(**{k: getattr(p, k) for k in PaymentOut.model_fields})
            for p in await c.billing.ledger.payments(org_id)]  # fmt: skip


def request_out(r: object) -> RequestOut:
    return RequestOut(**{k: getattr(r, k) for k in RequestOut.model_fields})


@router.post("/orgs/{org_id}/subscription-requests", response_model=RequestOut, status_code=201)
async def create_request(
    org_id: UUID,
    body: RequestIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> RequestOut:
    """Asks the operators to start or resize a subscription. We contact you; nothing is charged."""
    await c.access.org_role(user.id, org_id, admin=True)
    try:
        req = await c.billing.ledger.request(
            user.id, org_id, body.seats, body.doc_packs, body.message
        )
    except QuoteError as e:
        raise HTTPException(422, str(e)) from None
    except NoPlanOnSale:
        raise HTTPException(404, "No plan is on sale.") from None
    except TooManyRequests:
        raise HTTPException(
            429, f"You already have {MAX_OPEN_REQUESTS} open requests. We will get back to you."
        ) from None
    return request_out(req)


@router.get("/orgs/{org_id}/subscription-requests", response_model=list[RequestOut])
async def list_requests(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[RequestOut]:
    await c.access.org_role(user.id, org_id, admin=True)
    return [request_out(r) for r in await c.billing.ledger.requests(org_id)]
