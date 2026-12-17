from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, SecretStr

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AgentConfig, AgentKind, AuthenticatedUser

router = APIRouter(prefix="/agents", tags=["agents"])


class AgentOut(BaseModel):
    """The only shape an agent leaves the API in. It has no key field, only the last 4 chars."""

    id: UUID
    kind: AgentKind
    provider: str
    model: str
    base_url: str | None
    key_last4: str | None
    is_default: bool
    is_platform: bool
    org_id: UUID | None  # set: shared with that organization
    last_verified_at: datetime | None
    egress_blocked: bool = False  # the company policy keeps chat from using it

    @classmethod
    def of(cls, c: AgentConfig, blocked: bool = False) -> "AgentOut":
        return cls(
            id=c.id,
            kind=c.kind,
            provider=c.provider,
            model=c.model,
            base_url=c.base_url,
            key_last4=c.key_last4,
            is_default=c.is_default,
            is_platform=c.owner_user_id is None,
            org_id=c.org_id,
            last_verified_at=c.last_verified_at,
            egress_blocked=blocked,
        )


class AgentCreate(BaseModel):
    kind: Literal["byok", "custom_endpoint"]
    provider: str = "custom"
    model: str
    api_key: SecretStr
    base_url: str | None = None
    is_default: bool = False
    org_id: UUID | None = None  # owners and admins can share an agent with their organization
    # company agents: the admin confirms that text may be sent to the provider
    consent: bool = False


class AgentUpdate(BaseModel):
    is_default: bool | None = None
    api_key: SecretStr | None = None


class TestResult(BaseModel):
    ok: bool
    detail: str
    agent: AgentOut


@router.get("", response_model=list[AgentOut])
async def list_agents(
    user: AuthenticatedUser = Depends(current_user), c: Container = Depends(get_container)
) -> list[AgentOut]:
    blocked = await c.registry.blocked_ids(user.id)
    return [AgentOut.of(a, a.id in blocked) for a in await c.agent_service.list(user.id)]


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(
    body: AgentCreate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> AgentOut:
    config = await c.agent_service.create(
        user.id,
        kind=AgentKind(body.kind),
        provider=body.provider,
        model=body.model,
        api_key=body.api_key.get_secret_value(),
        base_url=body.base_url,
        is_default=body.is_default,
        org_id=body.org_id,
        consent=body.consent,
    )
    return AgentOut.of(config)


@router.post("/{agent_id}/test", response_model=TestResult)
async def test_agent(
    agent_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> TestResult:
    ok, detail, config = await c.agent_service.test(user.id, agent_id)
    return TestResult(ok=ok, detail=detail, agent=AgentOut.of(config))


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(
    agent_id: UUID,
    body: AgentUpdate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> AgentOut:
    config = await c.agent_service.update(
        user.id,
        agent_id,
        is_default=body.is_default,
        api_key=body.api_key.get_secret_value() if body.api_key else None,
    )
    return AgentOut.of(config)


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(
    agent_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    await c.agent_service.delete(user.id, agent_id)
