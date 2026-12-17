from typing import Protocol

from app.domain.models import AuthenticatedUser, AuthSession


class AuthProvider(Protocol):
    async def sign_up(self, email: str, password: str) -> AuthSession: ...
    async def sign_in(self, email: str, password: str) -> AuthSession: ...
    async def refresh(self, refresh_token: str) -> AuthSession: ...
    async def sign_out(self, access_token: str) -> None: ...
    async def invite(self, email: str) -> AuthenticatedUser:
        """Creates the account and emails an invite so the person sets a password."""
        ...

    async def verify_token(self, token: str) -> AuthenticatedUser:
        """Raises AuthError if the token is invalid or expired."""
        ...


class AuthError(Exception):
    pass
