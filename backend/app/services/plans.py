"""What a tenant's plan allows. Counts are live; only credits use a counter.

With enforce=False every check only logs what it would have blocked."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.domain.billing import (
    SELLABLE_PLAN,
    DowngradeBlocked,
    Effective,
    Limit,
    LimitExceeded,
    Plan,
    PlanError,
    PlanRequired,
    Quote,
    Subscription,
    SubscriptionInactive,
    TenantReadOnly,
    effective_plan,
)
from app.domain.models import DocumentStatus
from app.ports.billing_repos import PlanRepo, SubscriptionRepo, UsageCounterRepo
from app.ports.repositories import DocumentRepo, GroupRepo, OrgRepo

log = logging.getLogger(__name__)
MB = 1024 * 1024
_GONE = (DocumentStatus.DELETING, DocumentStatus.DELETED)


@dataclass(frozen=True)
class Usage:
    projects: int
    documents: int
    storage_mb: float
    members: int
    credits: float


class PlanService:
    def __init__(
        self,
        plans: PlanRepo,
        subs: SubscriptionRepo,
        counters: UsageCounterRepo,
        groups: GroupRepo,
        documents: DocumentRepo,
        orgs: OrgRepo,
        *,
        enforce: bool,
        grace_days: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._plans, self._subs, self._counters = plans, subs, counters
        self._groups, self._documents, self._orgs = groups, documents, orgs
        self.enforce, self.grace_days, self._clock = enforce, grace_days, clock

    async def plan_table(self) -> dict[str, Plan]:
        return {p.code: p for p in await self._plans.list()}

    def now(self) -> datetime:
        return self._clock()

    async def on_sale(self) -> Plan | None:
        """The plan on sale, or None."""
        return next(
            (p for p in await self._plans.list() if p.code == SELLABLE_PLAN and p.active), None
        )

    async def start(self, tenant_id: UUID) -> Subscription:
        """Gives a workspace without a subscription (self sign-up) the free plan. Keeps existing."""
        if existing := await self._subs.get(tenant_id):
            return existing
        sub = Subscription(tenant_id, "free", "active")
        await self._subs.save(sub)
        return sub

    async def effective(self, tenant_id: UUID) -> Effective:
        sub = await self._subs.get(tenant_id)
        if sub is None:  # a workspace from before plans existed, or a new sign-up: free plan
            sub = await self.start(tenant_id)
        return effective_plan(sub, await self.plan_table(), self._clock(), self.grace_days)

    async def usage(self, tenant_id: UUID) -> Usage:
        groups = await self._groups.list_by_orgs([tenant_id])
        docs = [
            d
            for g in groups  # shortcut: one query per folder, fine for tens of folders
            for d in await self._documents.list_by_group(g.id)
            if d.status not in _GONE
        ]
        return Usage(
            projects=len(groups),
            documents=len(docs),
            storage_mb=sum(d.size_bytes for d in docs) / MB,
            members=len(await self._orgs.members(tenant_id)),
            credits=await self._counters.used(tenant_id),
        )

    def _block(self, tenant_id: UUID, err: PlanError) -> None:
        if self.enforce:
            raise err
        log.warning("plan check would block (not enforced)", extra={"tenant_id": str(tenant_id),
                    "code": err.detail["code"]})  # fmt: skip

    async def writable(self, tenant_id: UUID) -> Effective:
        eff = await self.effective(tenant_id)
        if eff.blocker == "tenant_read_only":
            self._block(
                tenant_id,
                TenantReadOnly("This account is read-only until the subscription is renewed."),
            )
        elif eff.blocker:
            self._block(tenant_id, SubscriptionInactive(
                "There is no active subscription.", plan=eff.plan.code, upgrade_to=eff.plan.code,
            ))  # fmt: skip
        return eff

    async def check_resize(self, tenant_id: UUID, q: Quote) -> None:
        """Never lets an order shrink the plan below what the tenant already uses (always enforced:
        the data exists whatever ENFORCE_PLANS says)."""
        u = await self.usage(tenant_id)
        if u.members > q.members or u.documents > q.documents or u.storage_mb > q.storage_mb:
            raise DowngradeBlocked(
                "Your account uses more than this plan includes. Remove users or documents first.",
                members=u.members, max_members=q.members,
                documents=u.documents, max_documents=q.documents,
                storage_mb=u.storage_mb, max_storage_mb=q.storage_mb,
            )  # fmt: skip

    async def check(self, tenant_id: UUID, limit: Limit, amount: float = 1) -> None:
        """When enforcing, raises if `amount` more would pass the limit, the plan lacks the feature,
        or the account is read-only. Call after the access check, before side effects."""
        eff = await self.writable(tenant_id)
        plan = eff.plan
        if limit in (Limit.BYO_VECTOR_DB, Limit.CUSTOM_LLM):
            allowed = (
                plan.allow_byo_vector_db if limit == Limit.BYO_VECTOR_DB else plan.allow_custom_llm
            )
            if not allowed:
                self._block(tenant_id, PlanRequired(
                    "This feature needs a higher plan.", limit=limit.value, plan=plan.code,
                    upgrade_to=_next_with(await self.plan_table(), limit),
                ))  # fmt: skip
            return
        maximum = plan.maximum(limit)
        if maximum is None:
            return
        used = getattr(await self.usage(tenant_id), limit.value)
        if used + amount > maximum:
            what = limit.value.replace("_", " ")
            hint = (  # an admin can fix a full team in Billing
                f"All {maximum:g} users of your plan are in use. "
                "An admin can ask for more users in Billing."
                if limit == Limit.MEMBERS
                else f"Your plan allows {maximum:g} {what}."
            )
            self._block(tenant_id, LimitExceeded(
                hint,
                limit=limit.value, used=used, max=maximum, plan=plan.code,
                upgrade_to=plan.upgrade_to(),
            ))  # fmt: skip


def _next_with(plans: dict[str, Plan], limit: Limit) -> str | None:
    attr = "allow_byo_vector_db" if limit == Limit.BYO_VECTOR_DB else "allow_custom_llm"
    return SELLABLE_PLAN if SELLABLE_PLAN in plans and getattr(plans[SELLABLE_PLAN], attr) else None
