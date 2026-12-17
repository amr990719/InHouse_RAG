from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, Level
from app.services.group_embeddings import GroupEmbeddingError

router = APIRouter(prefix="/groups/{group_id}/embeddings", tags=["group-embeddings"])


class GroupModelOut(BaseModel):
    key: str
    model: str
    status: Literal["ready", "building", "failed"]
    indexed: int
    total: int
    error: str | None


class AvailableOut(BaseModel):
    key: str
    model: str
    dimensions: int
    source: Literal["platform", "company"]


class GroupEmbeddingsOut(BaseModel):
    models: list[GroupModelOut]  # what the group is indexed and searched with
    available: list[AvailableOut]  # models the company has that the group does not use yet
    can_chat: bool  # at least one model is searchable, or the group has no documents


class GroupModelIn(BaseModel):
    key: str = Field(max_length=160)


@router.get("", response_model=GroupEmbeddingsOut)
async def get_group_embeddings(
    group_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> GroupEmbeddingsOut:
    group, _ = await c.access.group(user.id, group_id, Level.READ)
    states = await c.group_embeddings.states(group)
    reg = await c.embedding_registry.for_tenant(group.owner_id)
    used = {s.key for s in states}
    return GroupEmbeddingsOut(
        models=[GroupModelOut(**vars(s)) for s in states],
        available=[
            AvailableOut(
                key=x.key,
                model=x.model,
                dimensions=x.dimensions,
                source="company" if x.key in reg.models else "platform",
            )
            for x in reg.specs
            if x.key not in used
        ],
        can_chat=any(s.indexed > 0 or s.total == 0 for s in states),
    )


@router.post("", status_code=202)
async def add_group_model(
    group_id: UUID,
    body: GroupModelIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> dict[str, int]:
    """Admin: also index this group with another model (existing documents get that copy)."""
    try:
        n = await c.group_embeddings.add(user.id, group_id, body.key)
    except GroupEmbeddingError as e:
        raise HTTPException(e.status, e.message) from None
    group, _ = await c.access.group(user.id, group_id, Level.WRITE)
    await c.audit.add(
        user.id, "group.embedding_added", group.owner_id, {"group": str(group_id), "key": body.key}
    )
    return {"queued": n}


@router.delete("/{key}", status_code=204)
async def remove_group_model(
    group_id: UUID,
    key: str,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> Response:
    """Admin: stop using a model for this group; its vectors of this group are deleted."""
    try:
        await c.group_embeddings.remove(user.id, group_id, key)
    except GroupEmbeddingError as e:
        raise HTTPException(e.status, e.message) from None
    group, _ = await c.access.group(user.id, group_id, Level.WRITE)
    await c.audit.add(
        user.id, "group.embedding_removed", group.owner_id, {"group": str(group_id), "key": key}
    )
    return Response(status_code=204)
