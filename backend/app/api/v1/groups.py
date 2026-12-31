from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.billing import Limit
from app.domain.models import AuthenticatedUser, Group, Level, OrgKind, Role, Visibility
from app.services.access import Forbidden, NotFound
from app.services.group_embeddings import GroupEmbeddingError

router = APIRouter(prefix="/groups", tags=["groups"])


class GroupOut(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    description: str
    my_access: Literal["read", "write"]  # what the caller may do in this folder
    visibility: Visibility  # company: all members; restricted: granted; private: the caller only
    created_at: datetime

    @classmethod
    def of(cls, g: Group, level: Level) -> "GroupOut":
        return cls(
            id=g.id,
            org_id=g.owner_id,
            name=g.name,
            description=g.description,
            my_access=level.name.lower(),  # type: ignore[arg-type]
            visibility=g.visibility,
            created_at=g.created_at,
        )


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    org_id: UUID | None = None  # default: the caller's workspace
    # models this group is indexed and searched with; null = the company default
    embedding_models: list[str] | None = Field(default=None, max_length=5)
    # Admins of a company: "restricted" (the default: nobody until access is given) or "company".
    # Members: always "private".
    visibility: Visibility | None = None


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


@router.get("", response_model=list[GroupOut])
async def list_groups(
    user: AuthenticatedUser = Depends(current_user), c: Container = Depends(get_container)
) -> list[GroupOut]:
    """Every folder the caller may read."""
    return [GroupOut.of(g, lvl) for g, lvl in await c.access.visible_groups(user.id)]


@router.post("", response_model=GroupOut, status_code=201)
async def create_group(
    body: GroupCreate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> GroupOut:
    """Admins create department folders; a member of a company creates folders only they can see."""
    org_id = await c.access.workspace_id(user.id)
    if body.org_id not in (None, org_id):  # e.g. the hidden personal workspace of a member
        raise NotFound
    role = await c.access.org_role(user.id, org_id)
    org = await c.orgs.get(org_id)
    models, private_to = body.embedding_models, None
    if role == Role.MEMBER:
        if body.visibility not in (None, Visibility.PRIVATE) or models:
            raise Forbidden
        visibility, private_to = Visibility.PRIVATE, user.id
    elif org is None or org.kind != OrgKind.COMPANY:  # a workspace of one: nothing to restrict
        visibility = Visibility.COMPANY
    else:
        visibility = body.visibility or Visibility.RESTRICTED
        if visibility == Visibility.PRIVATE:
            raise HTTPException(422, "Only members have private folders.")
    await c.billing.plans.check(org_id, Limit.PROJECTS)
    try:
        group = await c.group_embeddings.create_group(
            org_id,
            body.name.strip(),
            body.description,
            models,
            visibility=visibility,
            private_to=private_to,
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
