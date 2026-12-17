from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.billing import Limit
from app.domain.models import AuthenticatedUser, Group, Level
from app.services.access import NotFound
from app.services.group_embeddings import GroupEmbeddingError

router = APIRouter(prefix="/groups", tags=["groups"])


class GroupOut(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    description: str
    my_access: Literal["read", "write"]  # what the caller may do in this folder
    created_at: datetime

    @classmethod
    def of(cls, g: Group, level: Level) -> "GroupOut":
        return cls(
            id=g.id,
            org_id=g.owner_id,
            name=g.name,
            description=g.description,
            my_access=level.name.lower(),  # type: ignore[arg-type]
            created_at=g.created_at,
        )


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    org_id: UUID | None = None  # default: the caller's workspace
    # models this group is indexed and searched with; null = the company default
    embedding_models: list[str] | None = Field(default=None, max_length=5)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


@router.get("", response_model=list[GroupOut])
async def list_groups(
    user: AuthenticatedUser = Depends(current_user), c: Container = Depends(get_container)
) -> list[GroupOut]:
    """Every folder of the caller's workspaces (all members read all folders)."""
    return [GroupOut.of(g, lvl) for g, lvl in await c.access.visible_groups(user.id)]


@router.post("", response_model=GroupOut, status_code=201)
async def create_group(
    body: GroupCreate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> GroupOut:
    org_id = body.org_id or await c.access.workspace_id(user.id)
    await c.access.org_role(user.id, org_id, admin=True)
    await c.billing.plans.check(org_id, Limit.PROJECTS)
    try:
        group = await c.group_embeddings.create_group(
            org_id, body.name.strip(), body.description, body.embedding_models
        )
    except GroupEmbeddingError as e:
        raise HTTPException(e.status, e.message) from None
    return GroupOut.of(group, Level.WRITE)


@router.patch("/{group_id}", response_model=GroupOut)
async def update_group(
    group_id: UUID,
    body: GroupUpdate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> GroupOut:
    await c.access.group(user.id, group_id, Level.WRITE)
    group = await c.groups.update(group_id, name=body.name, description=body.description)
    if group is None:
        raise NotFound
    return GroupOut.of(group, Level.WRITE)


@router.delete("/{group_id}", status_code=204)
async def delete_group(
    group_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    """Also removes the group's documents (rows, vectors and files) in the background."""
    await c.access.group(user.id, group_id, Level.WRITE)
    await c.groups.delete(group_id)
