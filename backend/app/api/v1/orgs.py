from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.billing import Limit
from app.domain.models import AuthenticatedUser, OrgKind, Role
from app.ports.auth import AuthError

router = APIRouter(prefix="/orgs", tags=["organizations"])


class OrgOut(BaseModel):
    id: UUID
    name: str
    role: Role
    can_write: bool
    plan_id: str
    subscription_status: str
    read_only: bool
    is_workspace: bool  # the one the user works in


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    role: Role


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    # Company admins only add normal users. Admins are set by platform operators, so any other
    # value is refused (admin_role_operator_only).
    role: Literal["member", "admin"] | None = None


@router.get("", response_model=list[OrgOut])
async def list_orgs(
    user: AuthenticatedUser = Depends(current_user), c: Container = Depends(get_container)
) -> list[OrgOut]:
    out = []
    workspace = await c.access.workspace_id(user.id)
    for o, r in await c.orgs.list_for_user(user.id):
        eff = await c.billing.plans.effective(o.id)
        out.append(OrgOut(
            id=o.id, name=o.name, role=r, can_write=r == Role.ADMIN, plan_id=eff.plan.code,
            subscription_status=eff.status, read_only=not eff.writable,
            is_workspace=o.id == workspace,
        ))  # fmt: skip
    return out


@router.get("/{org_id}/members", response_model=list[MemberOut])
async def list_members(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[MemberOut]:
    await c.access.org_role(user.id, org_id, admin=True)
    return [
        MemberOut(user_id=m.user_id, email=m.email, role=m.role)
        for m in await c.orgs.members(org_id)
    ]


async def _company(c: Container, user: AuthenticatedUser, org_id: UUID) -> None:
    await c.access.org_role(user.id, org_id, admin=True)
    if all(
        o.id != org_id or o.kind != OrgKind.COMPANY for o, _ in await c.orgs.list_for_user(user.id)
    ):
        raise HTTPException(400, "A personal account has no other members.")


OPERATOR_ONLY = {
    "code": "admin_role_operator_only",
    "message": "Only platform operators can add or remove administrators.",
}


@router.post("/{org_id}/members", response_model=MemberOut, status_code=201)
async def add_member(
    org_id: UUID,
    body: MemberIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> MemberOut:
    """Adds a normal user (role member) by email, creating and inviting the account if none
    exists. Uses one seat. What they may read comes from their departments and folder access."""
    await _company(c, user, org_id)
    if body.role not in (None, "member"):
        raise HTTPException(403, OPERATOR_ONLY)
    email = body.email.strip()
    invited = await c.users.get_by_email(email)
    if invited and (existing := await c.orgs.role(org_id, invited.id)) is not None:
        return MemberOut(
            user_id=invited.id, email=invited.email, role=existing
        )  # never changes a role
    await c.billing.plans.check(org_id, Limit.MEMBERS)  # before any account is created
    if invited is None:
        try:
            account = await c.auth.invite(email)
        except AuthError:
            raise HTTPException(400, "The invitation could not be sent.") from None
        invited = await c.users.get_or_create(account.id, account.email)
        await c.orgs.ensure_personal(invited.id, invited.email)
    await c.orgs.set_member(org_id, invited.id, Role.MEMBER)
    await c.audit.add(user.id, "member.add", org_id, {"user_id": str(invited.id)})
    return MemberOut(user_id=invited.id, email=invited.email, role=Role.MEMBER)


@router.delete("/{org_id}/members/{member_id}", status_code=204)
async def remove_member(
    org_id: UUID,
    member_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    await _company(c, user, org_id)
    role = await c.orgs.role(org_id, member_id)
    if role is None:
        raise HTTPException(404, "Member not found.")
    if role == Role.ADMIN:
        raise HTTPException(403, OPERATOR_ONLY)
    await c.orgs.remove_member(org_id, member_id)
    await c.audit.add(user.id, "member.remove", org_id, {"user_id": str(member_id)})
