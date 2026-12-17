from typing import Any
from uuid import UUID

from supabase import AsyncClient, AuthApiError

from app.adapters.supabase.client import create_anon_client
from app.core.config import Settings
from app.domain.models import AuthenticatedUser, AuthSession
from app.ports.auth import AuthError


def _session(resp: Any) -> AuthSession:
    s, u = resp.session, resp.user
    if s is None or u is None:
        # Dev projects must disable "Confirm email" in Supabase Auth settings.
        raise AuthError("no session returned (is email confirmation enabled?)")
    return AuthSession(
        access_token=s.access_token,
        refresh_token=s.refresh_token,
        expires_in=s.expires_in,
        user=AuthenticatedUser(id=UUID(u.id), email=u.email or ""),
    )


class SupabaseAuthProvider:
    def __init__(self, settings: Settings, service_client: AsyncClient) -> None:
        self._settings = settings
        flag = settings.auto_confirm_signups
        self._auto_confirm = flag if flag is not None else settings.environment == "development"
        self._service = service_client

    async def sign_up(self, email: str, password: str) -> AuthSession:
        if self._auto_confirm:
            # Dev convenience: the admin API creates a confirmed user, so no email is sent.
            # TODO(inhouse): production should confirm by email (set AUTO_CONFIRM_SIGNUPS=false).
            try:
                await self._service.auth.admin.create_user(
                    {"email": email, "password": password, "email_confirm": True}
                )
            except AuthApiError as e:
                raise AuthError(e.message) from e
            return await self.sign_in(email, password)
        client = await create_anon_client(self._settings)
        try:
            return _session(await client.auth.sign_up({"email": email, "password": password}))
        except AuthApiError as e:
            raise AuthError(e.message) from e

    async def sign_in(self, email: str, password: str) -> AuthSession:
        client = await create_anon_client(self._settings)
        try:
            resp = await client.auth.sign_in_with_password({"email": email, "password": password})
            return _session(resp)
        except AuthApiError as e:
            raise AuthError(e.message) from e

    async def refresh(self, refresh_token: str) -> AuthSession:
        client = await create_anon_client(self._settings)
        try:
            return _session(await client.auth.refresh_session(refresh_token))
        except AuthApiError as e:
            raise AuthError(e.message) from e

    async def sign_out(self, access_token: str) -> None:
        try:
            await self._service.auth.admin.sign_out(access_token)
        except AuthApiError as e:
            raise AuthError(e.message) from e

    async def invite(self, email: str) -> AuthenticatedUser:
        try:
            resp = await self._service.auth.admin.invite_user_by_email(email)
        except AuthApiError as e:
            raise AuthError(e.message) from e
        if resp is None or resp.user is None:
            raise AuthError("invite failed")
        return AuthenticatedUser(id=UUID(resp.user.id), email=resp.user.email or email)

    async def verify_token(self, token: str) -> AuthenticatedUser:
        try:
            resp = await self._service.auth.get_user(token)
        except AuthApiError as e:
            raise AuthError(e.message) from e
        if resp is None or resp.user is None:
            raise AuthError("invalid token")
        return AuthenticatedUser(id=UUID(resp.user.id), email=resp.user.email or "")
