from fastapi import Depends, HTTPException, Request

from app.container import Container
from app.domain.models import AuthenticatedUser
from app.ports.auth import AuthError


def get_container(request: Request) -> Container:
    container: Container | None = request.app.state.container
    if container is None:
        raise HTTPException(503, "The service is not configured yet.")
    return container


def bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Missing bearer token.")
    return token


async def current_user(
    request: Request, token: str = Depends(bearer_token), c: Container = Depends(get_container)
) -> AuthenticatedUser:
    try:
        user = await c.auth.verify_token(token)
    except AuthError:
        raise HTTPException(401, "Invalid or expired token.") from None
    await c.users.get_or_create(user.id, user.email)  # first verified request creates the row
    await c.orgs.ensure_personal(user.id, user.email)
    if not request.url.path.endswith("/me"):  # /me stays open so the app can say "suspended"
        await c.tenants.resolve(await c.access.workspace_id(user.id))  # raises TenantSuspended
    return user


async def current_operator(
    request: Request, c: Container = Depends(get_container)
) -> AuthenticatedUser:
    """Platform operators only. Everyone else gets 404 as if /admin did not exist."""
    try:
        user = await c.auth.verify_token(bearer_token(request))
    except (AuthError, HTTPException):
        raise HTTPException(404, "Not found.") from None
    if not await c.tenant_admin.is_operator(user.id):
        raise HTTPException(404, "Not found.")
    return user
