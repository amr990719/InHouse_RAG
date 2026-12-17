"""Manual billing: companies pay offline, an operator records the payment and activates the
subscription. Also the subscription requests companies send to start or resize a plan."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.domain.billing import (
    DuplicateReceipt,
    Payment,
    Subscription,
    SubscriptionRequest,
    quote,
)
from app.ports.billing_repos import PaymentRepo, RequestRepo, SubscriptionRepo
from app.ports.repositories import OrgRepo
from app.ports.tenancy import AuditRepo
from app.services.access import NotFound
from app.services.plans import PlanService

MAX_OPEN_REQUESTS = 5


class NoPlanOnSale(Exception):
    pass


class TooManyRequests(Exception):
    pass


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)


class LedgerService:
    def __init__(
        self,
        payments: PaymentRepo,
        requests: RequestRepo,
        subs: SubscriptionRepo,
        plans: PlanService,
        orgs: OrgRepo,
        audit: AuditRepo,
    ) -> None:
        self._payments, self._requests, self._subs = payments, requests, subs
        self._plans, self._orgs, self._audit = plans, orgs, audit

    async def record_payment(
        self,
        actor: UUID,
        tenant_id: UUID,
        amount_cents: int,
        receipt_no: str,
        period_start: datetime,
        period_end: datetime,
        note: str | None = None,
        seats: int | None = None,
        doc_packs: int | None = None,
    ) -> Payment:
        """Records the payment and makes the subscription active until `period_end`. Raises
        NotFound, NoPlanOnSale, QuoteError, DuplicateReceipt, ValueError (bad period)."""
        if await self._orgs.get(tenant_id) is None:
            raise NotFound
        period_start, period_end = _utc(period_start), _utc(period_end)
        if period_end <= period_start:
            raise ValueError("period_end must be after period_start.")
        plan = await self._plans.on_sale()
        if plan is None:
            raise NoPlanOnSale
        receipt_no = receipt_no.strip()
        if any(p.receipt_no == receipt_no for p in await self._payments.list(tenant_id)):
            raise DuplicateReceipt
        sub = await self._subs.get(tenant_id)
        seats = seats or (sub.seats if sub and sub.plan_code == plan.code else None)
        doc_packs = doc_packs or (sub.doc_packs if sub and sub.plan_code == plan.code else None)
        seats, doc_packs = seats or plan.min_seats, doc_packs or plan.min_doc_packs
        quote(plan, seats, doc_packs)  # QuoteError when out of range
        now = self._plans.now()
        payment = Payment(
            uuid4(), tenant_id, amount_cents, plan.currency, receipt_no, "bank_transfer", now,
            period_start, period_end, note, actor, now,
        )  # fmt: skip
        await self._payments.add(payment)
        base = sub or Subscription(tenant_id, plan.code, "active")
        await self._subs.save(base.but(
            plan_code=plan.code, status="active", provider="manual", seats=seats,
            doc_packs=doc_packs, current_period_start=period_start, current_period_end=period_end,
            past_due_since=None,
        ))  # fmt: skip
        await self._audit.add(actor, "payment.record", tenant_id, {
            "payment_id": str(payment.id), "amount_cents": amount_cents, "receipt_no": receipt_no,
            "period_end": period_end.isoformat(), "seats": seats, "doc_packs": doc_packs,
        })  # fmt: skip
        return payment

    async def payments(self, tenant_id: UUID) -> list[Payment]:
        return await self._payments.list(tenant_id)

    async def request(
        self, user: UUID, tenant_id: UUID, seats: int, doc_packs: int, message: str | None
    ) -> SubscriptionRequest:
        """Raises NoPlanOnSale, QuoteError, TooManyRequests."""
        plan = await self._plans.on_sale()
        if plan is None:
            raise NoPlanOnSale
        quote(plan, seats, doc_packs)
        if len(await self._requests.list(tenant_id, "new")) >= MAX_OPEN_REQUESTS:
            raise TooManyRequests
        req = SubscriptionRequest(
            uuid4(), tenant_id, user, seats, doc_packs, (message or "").strip() or None, "new",
            self._plans.now(),
        )  # fmt: skip
        await self._requests.add(req)
        return req

    async def requests(
        self, tenant_id: UUID | None = None, status: str | None = None
    ) -> list[SubscriptionRequest]:
        return await self._requests.list(tenant_id, status)

    async def handle(self, actor: UUID, request_id: UUID) -> SubscriptionRequest:
        req = await self._requests.get(request_id)
        if req is None:
            raise NotFound
        if req.status == "handled":
            return req
        req = replace(req, status="handled", handled_by=actor, handled_at=self._plans.now())
        await self._requests.save(req)
        await self._audit.add(actor, "request.handle", req.tenant_id, {"request_id": str(req.id)})
        return req
