"""The company admin's Access page: departments, folder access and "check access"."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, Department, Role, Visibility
from app.services.access_admin import AccessAdminError, FolderRules

router = APIRouter(prefix="/orgs/{org_id}", tags=["access"])


class DepartmentOut(BaseModel):
    id: UUID
    name: str
    member_ids: list[UUID]

    @classmethod
    def of(cls, d: Department) -> "DepartmentOut":
        return cls(id=d.id, name=d.name, member_ids=d.member_ids)


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"\S")


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"\S")
    member_ids: list[UUID] | None = Field(default=None, max_length=5000)  # replaces the list


class FolderAccessOut(BaseModel):
    group_id: UUID
    name: str
    visibility: Literal["company", "restricted"]
    department_ids: list[UUID]
    user_ids: list[UUID]
    documents: int

    @classmethod
    def of(cls, f: FolderRules) -> "FolderAccessOut":
        return cls(
            group_id=f.group.id,
            name=f.group.name,
            visibility=f.group.visibility.value,  # type: ignore[arg-type]
            department_ids=f.department_ids,
            user_ids=f.user_ids,
            documents=f.documents,
        )


class PrivateTotalsOut(BaseModel):
    folders: int
    documents: int
    size_bytes: int


class FoldersAccessOut(BaseModel):
    folders: list[FolderAccessOut]
    private: PrivateTotalsOut  # members' own folders: totals only, never names or content


class FolderAccessIn(BaseModel):
    visibility: Literal["company", "restricted"]
    department_ids: list[UUID] = Field(default_factory=list, max_length=500)
    user_ids: list[UUID] = Field(default_factory=list, max_length=5000)


class ReasonOut(BaseModel):
    kind: str  # admin | company | department | person | no_grant | not_member
    department_id: UUID | None


class CheckedFolderOut(BaseModel):
    group_id: UUID
    name: str
    level: Literal["none", "read", "write"]
    reasons: list[ReasonOut]


class CheckOut(BaseModel):
    role: Role
    can_chat: bool
    folders: list[CheckedFolderOut]


def _http(e: AccessAdminError) -> HTTPException:
    return HTTPException(e.status, e.message)


@router.get("/departments", response_model=list[DepartmentOut])
async def list_departments(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[DepartmentOut]:
    return [DepartmentOut.of(d) for d in await c.access_admin.departments(user.id, org_id)]


@router.post("/departments", response_model=DepartmentOut, status_code=201)
async def create_department(
    org_id: UUID,
    body: DepartmentIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DepartmentOut:
    try:
        d = await c.access_admin.create_department(user.id, org_id, body.name.strip())
    except AccessAdminError as e:
        raise _http(e) from None
    return DepartmentOut.of(d)


@router.patch("/departments/{department_id}", response_model=DepartmentOut)
async def update_department(
    org_id: UUID,
    department_id: UUID,
    body: DepartmentUpdate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DepartmentOut:
    """Renames it and/or replaces its list of people."""
    try:
        d = await c.access_admin.update_department(
            user.id,
            org_id,
            department_id,
            name=body.name and body.name.strip(),
            member_ids=body.member_ids,
        )
    except AccessAdminError as e:
        raise _http(e) from None
    return DepartmentOut.of(d)


@router.delete("/departments/{department_id}", status_code=204)
async def delete_department(
    org_id: UUID,
    department_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> Response:
    """Its people keep their accounts; they lose what only this department gave them."""
    await c.access_admin.delete_department(user.id, org_id, department_id)
    return Response(status_code=204)


@router.get("/folder-access", response_model=FoldersAccessOut)
async def list_folder_access(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> FoldersAccessOut:
    folders, private = await c.access_admin.folders(user.id, org_id)
    return FoldersAccessOut(
        folders=[FolderAccessOut.of(f) for f in folders],
        private=PrivateTotalsOut(**vars(private)),
    )


@router.put("/folder-access/{group_id}", response_model=FolderAccessOut)
async def set_folder_access(
    org_id: UUID,
    group_id: UUID,
    body: FolderAccessIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> FolderAccessOut:
    """Replaces who may read the folder. Applies to the next question, also in open chats."""
    try:
        f = await c.access_admin.set_folder(
            user.id, org_id, group_id, Visibility(body.visibility), body.department_ids,
            body.user_ids,
        )  # fmt: skip
    except AccessAdminError as e:
        raise _http(e) from None
    return FolderAccessOut.of(f)


@router.get("/access-check/{user_id}", response_model=CheckOut)
async def check_access(
    org_id: UUID,
    user_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> CheckOut:
    """What one person may read, and why."""
    role, found = await c.access_admin.check(user.id, org_id, user_id)
    return CheckOut(
        role=role,
        can_chat=await c.access.can_chat(user_id, org_id),
        folders=[
            CheckedFolderOut(
                group_id=g.id,
                name=g.name,
                level=d.level.name.lower(),  # type: ignore[arg-type]
                reasons=[ReasonOut(kind=r.kind, department_id=r.department_id) for r in d.reasons],
            )
            for g, d in found
        ],
    )
