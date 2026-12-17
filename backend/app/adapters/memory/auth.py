from uuid import UUID, uuid4

from app.domain.models import AuthenticatedUser, AuthSession
from app.ports.auth import AuthError


class MemoryAuthProvider:
    def __init__(self) -> None:
        self._passwords: dict[str, tuple[UUID, str]] = {}  # email -> (id, password)
        self._access: dict[str, AuthenticatedUser] = {}
        self._refresh: dict[str, AuthenticatedUser] = {}

    def _session(self, user: AuthenticatedUser) -> AuthSession:
        access, refresh = f"at-{uuid4()}", f"rt-{uuid4()}"
        self._access[access] = user
        self._refresh[refresh] = user
        return AuthSession(access_token=access, refresh_token=refresh, expires_in=3600, user=user)

    async def sign_up(self, email: str, password: str) -> AuthSession:
        if email in self._passwords:
            raise AuthError("email already registered")
        uid = uuid4()
        self._passwords[email] = (uid, password)
        return self._session(AuthenticatedUser(id=uid, email=email))

    async def sign_in(self, email: str, password: str) -> AuthSession:
        entry = self._passwords.get(email)
        if entry is None or entry[1] != password:
            raise AuthError("invalid credentials")
        return self._session(AuthenticatedUser(id=entry[0], email=email))

    async def invite(self, email: str) -> AuthenticatedUser:
        if email in self._passwords:
            raise AuthError("email already registered")
        uid = uuid4()
        self._passwords[email] = (uid, f"invited-{uuid4()}")  # unknown password: sign-in impossible
        return AuthenticatedUser(id=uid, email=email)

    async def refresh(self, refresh_token: str) -> AuthSession:
        user = self._refresh.pop(refresh_token, None)
        if user is None:
            raise AuthError("invalid refresh token")
        return self._session(user)

    async def sign_out(self, access_token: str) -> None:
        self._access.pop(access_token, None)

    async def verify_token(self, token: str) -> AuthenticatedUser:
        user = self._access.get(token)
        if user is None:
            raise AuthError("invalid token")
        return user
