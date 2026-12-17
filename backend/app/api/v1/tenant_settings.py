from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser

router = APIRouter(prefix="/orgs/{org_id}", tags=["tenant settings"])


class TenantSettingsOut(BaseModel):
    status: str
    default_agent_id: UUID | None
    egress_policy: Literal["platform_only", "any"]


class DefaultAgentIn(BaseModel):
    agent_id: UUID | None


class EgressPolicyIn(BaseModel):
    policy: Literal["platform_only", "any"]


async def _out(c: Container, org_id: UUID) -> TenantSettingsOut:
    t = await c.tenants.resolve(org_id, allow_suspended=True, fresh=True)
    return TenantSettingsOut(
        status=t.status,
        default_agent_id=t.default_agent_id,
        egress_policy=t.egress_policy,  # type: ignore[arg-type]
    )


@router.get("/settings", response_model=TenantSettingsOut)
async def get_settings(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> TenantSettingsOut:
    await c.access.org_role(user.id, org_id, admin=True)
    return await _out(c, org_id)


@router.put("/default-agent", response_model=TenantSettingsOut)
async def put_default_agent(
    org_id: UUID,
    body: DefaultAgentIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> TenantSettingsOut:
    """A platform agent or an agent of this organization; null clears it."""
    await c.access.org_role(user.id, org_id, admin=True)
    await c.tenant_settings.set_default_agent(org_id, body.agent_id)
    return await _out(c, org_id)


@router.put("/egress-policy", response_model=TenantSettingsOut)
async def put_egress_policy(
    org_id: UUID,
    body: EgressPolicyIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> TenantSettingsOut:
    await c.access.org_role(user.id, org_id, admin=True)
    await c.tenant_settings.set_egress_policy(org_id, body.policy)
    return await _out(c, org_id)
