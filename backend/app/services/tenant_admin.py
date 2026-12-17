"""Operator (platform admin) actions on tenants. Every action is audited. Never reads documents or
chats: only tenant rows, status, plan and audit."""

from dataclasses import dataclass
from uuid import UUID

from app.domain.billing import SELLABLE_PLAN, Subscription, quote
from app.domain.models import OrgKind, OutboxEventType, Role, User
from app.domain.tenancy import AuditEntry, TenantContext
from app.ports.auth import AuthProvider
from app.ports.billing_repos import SubscriptionRepo
from app.ports.repositories import OrgRepo, OutboxRepo, UserRepo
from app.ports.tenancy import AuditRepo, OperatorRepo, VectorStoreFactory
from app.services.access import NotFound
from app.services.plans import PlanService
from app.services.tenancy import TenantService

CLI_ACTOR = UUID(int=0)  # audit actor for commands run on the server


@dataclass(frozen=True)
class TenantSummary:
    id: UUID
    name: str
    kind: OrgKind
    status: str
    egress_policy: str
    data_source_kind: str | None
    admin_emails: tuple[str, ...] = ()
    plan_code: str = ""
    subscription_status: str = "none"
    seats: int | None = None
    doc_packs: int | None = None
    member_count: int = 0
    document_count: int = 0
    data_source_status: str | None = None
    admin_ids: tuple[UUID, ...] = ()


class UnknownPlan(Exception):
    pass


class LastAdmin(Exception):
    """A company must keep at least one admin."""


class TenantAdminService:
    def __init__(
        self,
        tenants: TenantService,
        orgs: OrgRepo,
        users: UserRepo,
        outbox: OutboxRepo,
        audit: AuditRepo,
        operators: OperatorRepo,
        subs: SubscriptionRepo,
        plans: PlanService,
        auth: AuthProvider,
        vectors: VectorStoreFactory,
    ) -> None:
        self._vectors = vectors
        self._subs, self._plans, self._auth = subs, plans, auth
        self._tenants, self._orgs, self._users = tenants, orgs, users
        self._outbox, self._audit, self._operators = outbox, audit, operators
        self._repo = tenants.repo

    async def is_operator(self, user_id: UUID) -> bool:
        return await self._operators.is_operator(user_id)

    async def grant_operator(self, actor: UUID, email: str) -> bool:
        ok = await self._operators.grant(email)
        if ok:
            await self._audit.add(actor, "operator.grant", None, {"email": email})
        return ok

    async def _summary(self, ctx: TenantContext) -> TenantSummary | None:
        org = await self._orgs.get(ctx.tenant_id)
        if org is None:
            return None
        ds = await self._repo.get_source(ctx.tenant_id)
        sub = await self._subs.get(ctx.tenant_id)
        members = await self._orgs.members(ctx.tenant_id)
        admins = tuple(m.email for m in members if m.role == Role.ADMIN)
        docs = (await self._plans.usage(ctx.tenant_id)).documents
        return TenantSummary(
            ctx.tenant_id, org.name, org.kind, ctx.status, ctx.egress_policy,
            ds.source.kind if ds else None, admins, sub.plan_code if sub else "",
            sub.status if sub else "none", sub.seats if sub else None,
            sub.doc_packs if sub else None, len(members), docs, ds.status if ds else None,
            tuple(m.user_id for m in members if m.role == Role.ADMIN),
        )  # fmt: skip

    async def _account(self, email: str) -> tuple[User, bool]:
        """The account for an email, invited (they set a password from the mail) if none exists."""
        user = await self._users.get_by_email(email)
        invited = user is None
        if user is None:
            account = await self._auth.invite(email)
            user = await self._users.get_or_create(account.id, account.email)
        await self._orgs.ensure_personal(user.id, user.email)
        return user, invited

    async def _company(self, tenant_id: UUID) -> None:
        org = await self._orgs.get(tenant_id)
        if org is None or org.kind != OrgKind.COMPANY:
            raise NotFound

    async def add_admin(self, actor: UUID, tenant_id: UUID, email: str) -> User:
        """Admins exist only because an operator made them. Idempotent."""
        await self._company(tenant_id)
        user, invited = await self._account(email)
        await self._orgs.set_member(tenant_id, user.id, Role.ADMIN)
        await self._audit.add(
            actor, "tenant.admin_add", tenant_id, {"email": email, "invited": invited}
        )
        return user

    async def remove_admin(self, actor: UUID, tenant_id: UUID, user_id: UUID) -> None:
        await self._company(tenant_id)
        members = await self._orgs.members(tenant_id)
        admins = [m for m in members if m.role == Role.ADMIN]
        if all(m.user_id != user_id for m in admins):
            raise NotFound
        if len(admins) < 2:
            raise LastAdmin
        await self._orgs.remove_member(tenant_id, user_id)
        await self._audit.add(actor, "tenant.admin_remove", tenant_id, {"user_id": str(user_id)})

    async def create(
        self, actor: UUID, name: str, owner_email: str, seats: int,
        doc_packs: int, activate: bool = False, member_emails: tuple[str, ...] = (),
    ) -> TenantSummary:  # fmt: skip
        """Provisions a company. Safe to retry: the same name and owner gives the same company."""
        plan = (await self._plans.plan_table()).get(SELLABLE_PLAN)
        if plan is None or not plan.active:
            raise UnknownPlan
        quote(plan, seats, doc_packs)  # QuoteError when out of range
        owner, invited = await self._account(owner_email)
        org = next(
            (
                o for o, r in await self._orgs.list_for_user(owner.id)
                if r == Role.ADMIN and o.kind == OrgKind.COMPANY and o.name == name
            ),
            None,
        )  # fmt: skip
        created = org is None
        org = org or await self._orgs.create_company(owner.id, name)
        await self._tenants.ensure(org.id)
        if created or await self._subs.get(org.id) is None:
            await self._subs.save(
                Subscription(
                    org.id, plan.code, "active", "manual", seats=seats, doc_packs=doc_packs
                )
                if activate
                else Subscription(org.id, plan.code, "incomplete", seats=seats, doc_packs=doc_packs)
            )
        for email in member_emails:  # normal users; an existing admin keeps the admin role
            user, _ = await self._account(email)
            if user.id != owner.id:
                await self._orgs.set_member(org.id, user.id, Role.MEMBER)
        # the company's own vector collection now, not on its first upload
        await self._vectors.for_tenant(await self._tenants.resolve(org.id, fresh=True))
        await self._audit.add(
            actor, "tenant.create", org.id,
            {"owner": owner_email, "seats": seats, "doc_packs": doc_packs,
             "activate": activate, "invited": invited, "members": list(member_emails)},
        )  # fmt: skip
        return await self.detail(org.id)  # type: ignore[return-value]

    async def list_tenants(self, limit: int = 200) -> list[TenantSummary]:
        found = [await self._summary(c) for c in await self._repo.list_all(limit)]
        return [s for s in found if s]

    async def detail(self, tenant_id: UUID) -> TenantSummary | None:
        ctx = await self._tenants.resolve(tenant_id, allow_suspended=True, fresh=True)
        return await self._summary(ctx)

    async def _require(self, tenant_id: UUID) -> None:
        if await self._orgs.get(tenant_id) is None:
            raise NotFound

    async def suspend(self, actor: UUID, tenant_id: UUID, reason: str | None = None) -> None:
        await self._require(tenant_id)
        await self._tenants.set_status(tenant_id, "suspended", reason)
        await self._audit.add(actor, "tenant.suspend", tenant_id, {"reason": reason})

    async def resume(self, actor: UUID, tenant_id: UUID) -> None:
        await self._require(tenant_id)
        await self._tenants.set_status(tenant_id, "active")
        await self._audit.add(actor, "tenant.resume", tenant_id, {})

    async def offboard(self, actor: UUID, tenant_id: UUID) -> None:
        """Marks the tenant `deleting` (blocks everything) and queues the deletion work."""
        await self._require(tenant_id)
        await self._tenants.set_status(tenant_id, "deleting", "offboarding")
        await self._outbox.enqueue(
            OutboxEventType.TENANT_OFFBOARDING, {"tenant_id": str(tenant_id)}
        )
        await self._audit.add(actor, "tenant.offboard", tenant_id, {})

    async def set_plan(
        self, actor: UUID, tenant_id: UUID, seats: int | None = None,
        doc_packs: int | None = None, status: str | None = None,
    ) -> None:  # fmt: skip
        """Manual billing: operator sets users, document packs and/or the status
        (active|incomplete|canceled). Raises QuoteError when out of range."""
        await self._require(tenant_id)
        plan = (await self._plans.plan_table()).get(SELLABLE_PLAN)
        if plan is None or not plan.active:
            raise UnknownPlan
        sub = await self._subs.get(tenant_id) or Subscription(tenant_id, plan.code, "incomplete")
        if seats is not None or doc_packs is not None:
            seats = seats or sub.seats or plan.min_seats
            doc_packs = doc_packs or sub.doc_packs or plan.min_doc_packs
            quote(plan, seats, doc_packs)
            sub = sub.but(plan_code=plan.code, seats=seats, doc_packs=doc_packs)
        sub = sub.but(status=status or sub.status)
        if status == "active" and sub.provider is None:
            sub = sub.but(provider="manual")
        await self._subs.save(sub)
        await self._audit.add(
            actor, "tenant.plan", tenant_id,
            {"seats": sub.seats, "doc_packs": sub.doc_packs, "status": sub.status},
        )  # fmt: skip

    async def audit_cli(self, tenant_id: UUID, action: str, details: dict[str, object]) -> None:
        await self._audit.add(CLI_ACTOR, action, tenant_id, details)

    async def audit(self, tenant_id: UUID | None = None, limit: int = 100) -> list[AuditEntry]:
        return await self._audit.recent(tenant_id, limit)
