from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import bearer_token, get_container
from app.container import Container
from app.core.config import get_settings
from app.domain.models import AuthSession
from app.ports.auth import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


@router.get("/config")
async def auth_config() -> dict[str, bool]:
    return {"allow_signup": get_settings().allow_signup}


def _signup_open() -> None:
    if not get_settings().allow_signup:
        raise HTTPException(403, "Accounts are created by your administrator.")


@router.post("/sign-up", response_model=AuthSession, dependencies=[Depends(_signup_open)])
async def sign_up(body: Credentials, c: Container = Depends(get_container)) -> AuthSession:
    try:
        return await c.auth.sign_up(body.email, body.password)
    except AuthError as e:
        raise HTTPException(400, str(e)) from None


@router.post("/sign-in", response_model=AuthSession)
async def sign_in(body: Credentials, c: Container = Depends(get_container)) -> AuthSession:
    try:
        return await c.auth.sign_in(body.email, body.password)
    except AuthError:
        raise HTTPException(401, "Invalid email or password.") from None


@router.post("/refresh", response_model=AuthSession)
async def refresh(body: RefreshRequest, c: Container = Depends(get_container)) -> AuthSession:
    try:
        return await c.auth.refresh(body.refresh_token)
    except AuthError:
        raise HTTPException(401, "Invalid refresh token.") from None


@router.post("/sign-out", status_code=204)
async def sign_out(
    token: str = Depends(bearer_token), c: Container = Depends(get_container)
) -> None:
    try:
        await c.auth.sign_out(token)
    except AuthError:
        raise HTTPException(401, "Invalid token.") from None
