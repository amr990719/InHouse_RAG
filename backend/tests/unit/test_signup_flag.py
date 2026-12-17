from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from tests.unit.test_library_chat import ctx  # noqa: F401

BODY = {"email": "x@acme.test", "password": "password123"}


def test_sign_up_closed_returns_403(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        assert client.get("/api/v1/auth/config").json() == {"allow_signup": False}
        assert client.post("/api/v1/auth/sign-up", json=BODY).status_code == 403
    finally:
        get_settings.cache_clear()


def test_sign_up_open_works(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client = ctx[0]
    monkeypatch.setenv("ALLOW_SIGNUP", "true")
    get_settings.cache_clear()
    try:
        assert client.post("/api/v1/auth/sign-up", json=BODY).status_code == 200
        assert client.get("/api/v1/auth/config").json() == {"allow_signup": True}
    finally:
        get_settings.cache_clear()
