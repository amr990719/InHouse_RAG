"""Plans, subscriptions and the rules that turn a subscription into what a tenant may do."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID


class Limit(StrEnum):
    PROJECTS = "projects"
    DOCUMENTS = "documents"
    STORAGE_MB = "storage_mb"
    MEMBERS = "members"
    CREDITS = "credits"
    BYO_VECTOR_DB = "byo_vector_db"
    CUSTOM_LLM = "custom_llm"


SELLABLE_PLAN = "standard"
MAX_SEATS = 10_000  # sanity caps on what one order may ask for
MAX_DOC_PACKS = 10_000


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    max_projects: int | None = None  # None = unlimited
    max_documents: int | None = None
    max_storage_mb: int | None = None
    max_members: int | None = None
    monthly_credits: float | None = None
    allow_byo_vector_db: bool = False
    allow_custom_llm: bool = False
    price_monthly_cents: int = 0
    price_yearly_cents: int = 0
    currency: str = "eur"
    active: bool = True
    # Price list of a seat-priced plan (price_per_seat_cents > 0); operators edit the row.
    price_per_seat_cents: int = 0
    doc_pack_size: int = 500
    price_per_doc_pack_cents: int = 500
    min_seats: int = 1
    min_doc_packs: int = 1
    storage_mb_per_doc_pack: int = 5000
    credits_per_seat_month: float = 500

    @property
    def sized(self) -> bool:
        return self.price_per_seat_cents > 0

    def with_quantities(self, seats: int, doc_packs: int) -> "Plan":
        """The plan as bought: limits derived from seats and document packs."""
        return replace(
            self,
            max_projects=None,
            max_members=seats,
            max_documents=doc_packs * self.doc_pack_size,
            max_storage_mb=doc_packs * self.storage_mb_per_doc_pack,
            monthly_credits=seats * self.credits_per_seat_month,
        )

    def maximum(self, limit: Limit) -> float | None:
        return {
            Limit.PROJECTS: self.max_projects,
            Limit.DOCUMENTS: self.max_documents,
            Limit.STORAGE_MB: self.max_storage_mb,
            Limit.MEMBERS: self.max_members,
            Limit.CREDITS: self.monthly_credits,
        }.get(limit)

    def upgrade_to(self) -> str | None:
        return None if self.code == SELLABLE_PLAN else SELLABLE_PLAN


@dataclass(frozen=True)
class Subscription:
    tenant_id: UUID
    plan_code: str
    status: str  # active | past_due | canceled | incomplete
    provider: str | None = None  # "manual": paid offline, activated by an operator
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None  # paid until; passing it starts the grace period
    past_due_since: datetime | None = None
    seats: int | None = None  # bought quantities; None on free and legacy plans
    doc_packs: int | None = None

    def but(self, **changes: Any) -> "Subscription":
        return replace(self, **changes)


@dataclass(frozen=True)
class Payment:
    """One offline payment recorded by an operator against a receipt or invoice."""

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


@dataclass(frozen=True)
class SubscriptionRequest:
    id: UUID
    tenant_id: UUID
    requested_by: UUID
    seats: int
    doc_packs: int
    message: str | None
    status: str  # new | handled
    created_at: datetime
    handled_by: UUID | None = None
    handled_at: datetime | None = None


@dataclass(frozen=True)
class Effective:
    plan: Plan
    status: str
    blocker: str | None  # None | "tenant_read_only" | "subscription_inactive"

    @property
    def writable(self) -> bool:
        return self.blocker is None


def effective_plan(
    sub: Subscription | None,
    plans: dict[str, Plan],
    now: datetime,
    grace_days: int,
) -> Effective:
    """past_due: full access during the grace period, then read-only. canceled, incomplete or no
    subscription: inactive. An active subscription whose paid period has ended counts as past_due
    since that moment (computed here, no job needed)."""
    if sub is None:
        return Effective(plans["free"], "none", "subscription_inactive")
    plan = plans.get(sub.plan_code) or plans["free"]
    if plan.sized:
        plan = plan.with_quantities(
            sub.seats or plan.min_seats, sub.doc_packs or plan.min_doc_packs
        )
    status, since = sub.status, sub.past_due_since
    if status == "active" and sub.current_period_end and now >= sub.current_period_end:
        status, since = "past_due", sub.current_period_end
    if status == "active":
        return Effective(plan, "active", None)
    if status == "past_due":
        since = since or now
        if now < since + timedelta(days=grace_days):
            return Effective(plan, "past_due", None)
        return Effective(plan, "past_due", "tenant_read_only")
    return Effective(plan, sub.status, "subscription_inactive")


class QuoteError(ValueError):
    """The requested seats or document packs are outside what may be bought."""


@dataclass(frozen=True)
class Quote:
    seats: int
    doc_packs: int
    currency: str
    seats_total_cents: int
    doc_packs_total_cents: int
    monthly_total_cents: int
    members: int
    documents: int
    storage_mb: int
    credits: float


def quote(plan: Plan, seats: int, doc_packs: int) -> Quote:
    """Monthly price and resulting limits for an order. Raises QuoteError."""
    for name, v, lo, hi in (
        ("seats", seats, plan.min_seats, MAX_SEATS),
        ("doc_packs", doc_packs, plan.min_doc_packs, MAX_DOC_PACKS),
    ):
        if isinstance(v, bool) or not isinstance(v, int):
            raise QuoteError(f"{name} must be a whole number.")
        if not lo <= v <= hi:
            raise QuoteError(f"{name} must be between {lo} and {hi}.")
    s, d = seats * plan.price_per_seat_cents, doc_packs * plan.price_per_doc_pack_cents
    return Quote(
        seats, doc_packs, plan.currency, s, d, s + d, seats,
        doc_packs * plan.doc_pack_size, doc_packs * plan.storage_mb_per_doc_pack,
        seats * plan.credits_per_seat_month,
    )  # fmt: skip


class PlanError(Exception):
    """Base of the errors the API maps to 402/403. `detail` is the response's `detail`."""

    status = 402
    code = "plan_error"

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.detail = {"code": self.code, "message": message, **detail}


class LimitExceeded(PlanError):
    code = "limit_exceeded"


class PlanRequired(PlanError):
    code = "plan_required"


class SubscriptionInactive(PlanError):
    code = "subscription_inactive"


class DowngradeBlocked(PlanError):
    status = 409
    code = "downgrade_blocked"


class TenantReadOnly(PlanError):
    status = 403
    code = "tenant_read_only"


class DuplicateReceipt(Exception):
    """A payment with this receipt number is already recorded for the tenant."""
