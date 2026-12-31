from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, Role

router = APIRouter(tags=["me"])


class MeOut(AuthenticatedUser):
    is_operator: bool
    default_org_id: UUID  # same as workspace_id (kept for older clients)
    workspace_id: UUID  # where their groups, documents and chats live
    role: Role  # in the workspace
    can_write: bool  # admin: manage folders and documents
    can_chat: bool  # false for a company's admins: they only set the workspace up


@router.get("/me", response_model=MeOut)
async def me(
    user: AuthenticatedUser = Depends(current_user), c: Container = Depends(get_container)
) -> MeOut:
    workspace = await c.access.workspace_id(user.id)
    role = await c.orgs.role(workspace, user.id) or Role.MEMBER
    return MeOut(
        id=user.id,
        email=user.email,
        is_operator=await c.tenant_admin.is_operator(user.id),
        default_org_id=workspace,
        workspace_id=workspace,
        role=role,
        can_write=role == Role.ADMIN,
        can_chat=await c.access.can_chat(user.id, workspace),
    )
