import asyncio
import logging
import socket
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app.adapters.agents import provider as provider_mod
from app.agents.errors import AgentCapabilityError
from app.container import Container, build_container
from app.core.config import Settings
from app.domain.models import AgentKind, AgentTask
from app.main import app

GOOD_KEY = "sk-good-key-abcdef1234"
BAD_KEY = "sk-bad-key-leaky98765"


class _Rejected(Exception):
    status_code = 401


class _RaisingModel(FakeListChatModel):
    key: str = ""

    def _call(self, *a, **kw):  # type: ignore[no-untyped-def]
        raise _Rejected(f"Incorrect API key provided: {self.key}")


def _fake_make_chat_model(provider, model, *, api_key, base_url, params):  # type: ignore[no-untyped-def]
    if (api_key or "").startswith("sk-bad"):
        return _RaisingModel(responses=["x"], key=api_key)
    return FakeListChatModel(responses=["OK"])


@pytest.fixture
def ctx(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(provider_mod, "make_chat_model", _fake_make_chat_model)
    monkeypatch.setattr(  # no network in tests: every name resolves to a public address
        socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))]
    )
    settings = Settings(
        data_store="memory",
        vector_store="memory",
        file_storage="memory",
        auth_provider="memory",
        inhouse_master_key=Fernet.generate_key().decode(),
        environment="development",
        managed_provider="",
    )
    container: Container = asyncio.run(build_container(settings))
    app.state.container = container
    client = TestClient(app)

    def login(email: str) -> dict[str, str]:
        r = client.post("/api/v1/auth/sign-up", json={"email": email, "password": "password123"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    yield client, container, login
    app.state.container = None


def test_byok_key_is_encrypted_never_returned_never_logged(ctx, caplog) -> None:  # type: ignore[no-untyped-def]
    client, container, login = ctx
    h = login("a@b.c")
    caplog.set_level(logging.DEBUG)

    r = client.post(
        "/api/v1/agents",
        headers=h,
        json={"kind": "byok", "provider": "openai", "model": "gpt-x", "api_key": GOOD_KEY},
    )
    assert r.status_code == 201, r.text
    assert r.json()["key_last4"] == "1234"
    listing = client.get("/api/v1/agents", headers=h)
    for resp in (r, listing):
        assert GOOD_KEY not in resp.text and "encrypted" not in resp.text

    # stored encrypted, decryptable only with the master key
    (stored,) = [a for a in container.agent_configs.db.agents.values()]  # type: ignore[attr-defined]
    assert stored.encrypted_api_key and GOOD_KEY.encode() not in stored.encrypted_api_key
    assert container.cipher.decrypt(stored.encrypted_api_key) == GOOD_KEY
    assert GOOD_KEY not in caplog.text and GOOD_KEY not in repr(stored)


def test_keys_are_saved_without_a_test_call_and_never_echoed(ctx, caplog) -> None:  # type: ignore[no-untyped-def]
    client, container, login = ctx
    h = login("a@b.c")
    caplog.set_level(logging.DEBUG)
    r = client.post(
        "/api/v1/agents",
        headers=h,
        json={"kind": "byok", "provider": "xai", "model": "grok-4", "api_key": BAD_KEY},
    )
    assert r.status_code == 201 and r.json()["last_verified_at"] is None
    assert BAD_KEY not in r.text and BAD_KEY not in caplog.text
    assert len(container.agent_configs.db.agents) == 1  # type: ignore[attr-defined]


def test_custom_endpoint_requires_https_except_localhost_in_dev(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, login = ctx
    h = login("a@b.c")

    def create(url: str) -> int:
        return client.post(
            "/api/v1/agents",
            headers=h,
            json={"kind": "custom_endpoint", "model": "m", "api_key": GOOD_KEY, "base_url": url},
        ).status_code

    assert create("http://example.org/v1") == 400
    assert create("https://llm.example.org/v1") == 201
    assert create("http://localhost:8080/v1") == 201  # development only


def test_default_test_rotate_delete_and_tenant_isolation(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, login = ctx
    alice, bob = login("alice@x.io"), login("bob@x.io")
    body = {"kind": "byok", "provider": "openai", "model": "m", "api_key": GOOD_KEY}
    first = client.post("/api/v1/agents", headers=alice, json={**body, "is_default": True}).json()
    second = client.post("/api/v1/agents", headers=alice, json={**body, "is_default": True}).json()
    defaults = {
        a["id"]: a["is_default"] for a in client.get("/api/v1/agents", headers=alice).json()
    }
    assert defaults[first["id"]] is False and defaults[second["id"]] is True

    assert client.post(f"/api/v1/agents/{first['id']}/test", headers=alice).json()["ok"] is True
    r = client.patch(
        f"/api/v1/agents/{first['id']}", headers=alice, json={"api_key": "sk-new-key-zzzz9999"}
    )
    assert r.json()["key_last4"] == "9999"

    # Bob sees platform agents only and cannot touch Alice's
    assert all(a["is_platform"] for a in client.get("/api/v1/agents", headers=bob).json())
    assert client.delete(f"/api/v1/agents/{first['id']}", headers=bob).status_code == 404
    assert client.post(f"/api/v1/agents/{first['id']}/test", headers=bob).status_code == 404
    assert client.delete(f"/api/v1/agents/{first['id']}", headers=alice).status_code == 204


def test_auth_required(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, _ = ctx
    assert client.get("/api/v1/agents").status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer nope"}).status_code == 401


async def test_registry_resolution_order_and_capability_error(ctx) -> None:  # type: ignore[no-untyped-def]
    client, container, login = ctx
    h = login("a@b.c")
    user_id = UUID(client.get("/api/v1/me", headers=h).json()["id"])

    # no own agent: platform default (local Ollama)
    p = await container.registry.resolve(user_id, None, AgentTask.ANSWER)
    assert p.kind == AgentKind.LOCAL

    # own default wins over platform default
    body = {"kind": "byok", "provider": "openai", "model": "mine", "api_key": GOOD_KEY}
    client.post("/api/v1/agents", headers=h, json={**body, "is_default": True})
    assert (await container.registry.resolve(user_id, None, AgentTask.ANSWER)).model == "mine"

    # a group's chosen agent wins over the user's default
    group = await container.groups.create(user_id, "g", "")
    local = container.registry.platform_configs()[0]
    container.groups.db.groups[group.id] = group.model_copy(  # type: ignore[attr-defined]
        update={"agent_config_id": local.id}
    )
    assert (
        await container.registry.resolve(user_id, group.id, AgentTask.ANSWER)
    ).kind == AgentKind.LOCAL

    # custom endpoints only claim chat+streaming, so structured generation fails clearly
    c = client.post(
        "/api/v1/agents",
        headers=h,
        json={
            "kind": "custom_endpoint", "model": "m", "api_key": GOOD_KEY,
            "base_url": "https://llm.example.org/v1", "is_default": True,
        },
    ).json()  # fmt: skip
    with pytest.raises(AgentCapabilityError, match="structured_output"):
        await container.registry.resolve(user_id, None, AgentTask.GENERATION)
    assert c["is_default"] is True
