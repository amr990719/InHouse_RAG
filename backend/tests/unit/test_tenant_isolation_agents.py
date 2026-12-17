import asyncio
import socket
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet

from app.adapters.memory.repositories import (
    MemoryAgentConfigRepo,
    MemoryDB,
    MemoryGroupRepo,
    MemoryOrgRepo,
)
from app.agents.errors import AgentNotFoundError
from app.agents.registry import AgentRegistry
from app.core import net_guard
from app.core.config import Settings
from app.core.crypto import FernetCipher
from app.domain.models import AgentConfig, AgentKind, AgentTask


def _setup():  # type: ignore[no-untyped-def]
    db = MemoryDB()
    configs, groups, orgs = MemoryAgentConfigRepo(db), MemoryGroupRepo(db), MemoryOrgRepo(db)
    calls: list[AgentConfig] = []

    def factory(config, key):  # type: ignore[no-untyped-def]
        calls.append(config)
        raise AssertionError("provider must not be built")  # pragma: no cover

    s = Settings(data_store="memory", managed_provider="", environment="production")
    reg = AgentRegistry(
        configs, groups, orgs, FernetCipher(Fernet.generate_key().decode()), factory, s
    )
    return db, configs, groups, orgs, reg, calls


@pytest.mark.parametrize("via", ["preferred", "group"])
def test_foreign_org_agent_is_never_resolved(via: str) -> None:
    async def run() -> None:
        _, configs, groups, orgs, reg, calls = _setup()
        user = uuid4()
        org_a = (await orgs.create_company(user, "A")).id
        org_b = (await orgs.create_company(user, "B")).id
        agent_a = await configs.create(
            AgentConfig(
                id=uuid4(),
                owner_user_id=user,
                org_id=org_a,
                kind=AgentKind.CUSTOM_ENDPOINT,
                provider="custom",
                model="m",
                base_url="https://llm.example.org/v1",
            )
        )
        group_b = await groups.create(org_b, "g", "")
        if via == "group":
            group_b.agent_config_id = agent_a.id
        with pytest.raises(AgentNotFoundError):
            await reg.resolve(
                user,
                group_b.id,
                AgentTask.ANSWER,
                preferred=agent_a.id if via == "preferred" else None,
            )
        assert calls == []

    asyncio.run(run())


@pytest.mark.parametrize(
    "url",
    [
        "http://llm.example.org/v1",
        "https://127.0.0.1/v1",
        "https://10.1.2.3/v1",
        "https://192.168.1.5/v1",
        "https://169.254.169.254/latest",
        "https://100.64.0.1/v1",
        "https://[::1]/v1",
        "https://[::ffff:10.0.0.1]/v1",
        "https://localhost/v1",
        "https://user:pw@llm.example.org/v1",
        "https://llm.example.org:8080/v1",
    ],
)
def test_ssrf_urls_rejected(url: str) -> None:
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url(url, "production")


def _resolve_to(monkeypatch: pytest.MonkeyPatch, *ips: str) -> list[str]:
    queue = list(ips)

    def fake(host, port, *a, **kw):  # type: ignore[no-untyped-def]
        ip = queue.pop(0) if len(queue) > 1 else queue[0]
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    return queue


def test_hostname_resolving_to_private_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolve_to(monkeypatch, "10.0.0.8")
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url("https://evil.example.org/v1", "production")


def test_public_host_and_dev_localhost_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolve_to(monkeypatch, "93.184.216.34")
    net_guard.check_url("https://llm.example.org/v1", "production")
    net_guard.check_url("http://localhost:8080/v1", "development")
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url("http://localhost:8080/v1", "production")


def test_rebinding_blocked_at_connect_time(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolve_to(monkeypatch, "93.184.216.34", "10.0.0.8")  # public at validation, private later
    net_guard.check_url("https://rebind.example.org/v1", "production")
    client = httpx.Client(transport=net_guard.PinnedTransport())
    with pytest.raises(net_guard.UnsafeURLError):
        client.get("https://rebind.example.org/v1")


def test_redirect_to_private_ip_is_not_followed(monkeypatch: pytest.MonkeyPatch) -> None:
    _resolve_to(monkeypatch, "93.184.216.34")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://10.0.0.1/"})

    # Same pinning step the transport runs, then a mock network underneath.
    class T(httpx.MockTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            net_guard._pin(request, "production")
            return super().handle_request(request)

    sync, _ = net_guard.pinned_clients()
    assert sync.follow_redirects is False
    r = httpx.Client(transport=T(handler), follow_redirects=False).get("https://llm.example.org/v1")
    assert r.status_code == 302 and seen == ["https://93.184.216.34/v1"]  # pinned IP, no 2nd hop
