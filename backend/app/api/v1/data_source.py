from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.core.net_guard import UnsafeURLError
from app.domain.models import AuthenticatedUser
from app.domain.tenancy import DataSourceRecord
from app.services.access import NotFound
from app.services.data_sources import DataSourceUnhealthy

router = APIRouter(prefix="/orgs/{org_id}/data-source", tags=["data source"])


class DataSourceIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    api_key: str | None = Field(
        default=None, max_length=500
    )  # omitted on update: keep the stored key
    collection: str | None = Field(default=None, max_length=120)


class DataSourceOut(BaseModel):
    kind: Literal["platform_qdrant", "qdrant"]
    url: str
    collection: str
    embedding_dimensions: int
    key_last4: str
    status: Literal["pending", "healthy", "unhealthy", "disabled"]
    last_checked_at: datetime | None
    last_error: str | None

    @classmethod
    def of(cls, r: DataSourceRecord) -> "DataSourceOut":  # the encrypted key is never copied
        s = r.source
        return cls(
            kind=s.kind,  # type: ignore[arg-type]
            url=s.url,
            collection=s.collection,
            embedding_dimensions=s.embedding_dimensions,
            key_last4=r.key_last4,
            status=r.status,  # type: ignore[arg-type]
            last_checked_at=r.last_checked_at,
            last_error=r.last_error,
        )


async def _admin(c: Container, user: AuthenticatedUser, org_id: UUID) -> None:
    await c.access.org_role(user.id, org_id, admin=True)


@router.get("", response_model=DataSourceOut | None)
async def get_data_source(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DataSourceOut | None:
    await _admin(c, user, org_id)
    rec = await c.data_sources.get(org_id)
    return DataSourceOut.of(rec) if rec else None


@router.put("", response_model=DataSourceOut)
async def put_data_source(
    org_id: UUID,
    body: DataSourceIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DataSourceOut:
    """Attach or replace the organization's own Qdrant. Probed before it is saved."""
    await _admin(c, user, org_id)
    try:
        rec = await c.data_sources.attach(org_id, body.url, body.api_key, body.collection)
    except UnsafeURLError as e:
        raise HTTPException(400, str(e)) from None
    except DataSourceUnhealthy as e:
        detail = {
            "code": e.code,
            "reason": e.reason,
            "message": "The data source failed its check.",
        }
        raise HTTPException(409, detail) from None
    return DataSourceOut.of(rec)


@router.post("/test", response_model=DataSourceOut)
async def test_data_source(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DataSourceOut:
    await _admin(c, user, org_id)
    rec = await c.data_sources.test(org_id)
    if rec is None:
        raise NotFound
    return DataSourceOut.of(rec)


@router.delete("", status_code=204)
async def delete_data_source(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    await _admin(c, user, org_id)
    await c.data_sources.retire(org_id)
