import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.bound import BoundVectors
from app.agents.errors import AgentEgressBlockedError, AgentNotFoundError
from app.api.errors import register_error_handlers
from app.api.v1 import admin, auth, data_source, tenant_settings
from app.container import Container, build_container
from app.core.config import Settings
from app.domain.models import (
    AgentConfig,
    AgentKind,
    ChunkRecord,
    OutboxEventType,
    Role,
)
from app.services.data_sources import DataSourceService, DataSourceUnhealthy
from app.services.migration import migrate_tenant
from app.workers.run import build_worker

KEY = "qdrant-secret-key-WXYZ9876"
DIMS = 16


@pytest.fixture
def world() -> Iterator[tuple[TestClient, Container, Any]]:
    s = Settings(
        data_store="memory", vector_store="memory", file_storage="memory", auth_provider="memory",
        embedding_provider="fake", embedding_dimensions=DIMS, managed_provider="",
        inhouse_master_key=Fernet.generate_key().decode(), environment="development",
    )  # fmt: skip
    c = asyncio.run(build_container(s))
    app = FastAPI()
    register_error_handlers(app)
    app.state.container = c
    for r in (auth.router, data_source.router, tenant_settings.router, admin.router):
        app.include_router(r, prefix="/api/v1")
    client = TestClient(app)

    def login(email: str) -> dict[str, str]:
        r = client.post("/api/v1/auth/sign-up", json={"email": email, "password": "password123"})
        assert r.status_code == 200, r.text
        uid = UUID(r.json()["user"]["id"])
        asyncio.run(c.users.get_or_create(uid, email))  # normally the first request does this
        asyncio.run(c.orgs.ensure_personal(uid, email))
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    yield client, c, login


def _company(c: Container, owner_email: str) -> UUID:
    owner = asyncio.run(c.users.get_by_email(owner_email))
    assert owner
    org = asyncio.run(c.orgs.create_company(owner.id, "Acme"))
    asyncio.run(c.tenants.ensure(org.id))
    return org.id


def test_attach_rejects_private_urls_and_never_returns_the_key(world) -> None:  # type: ignore[no-untyped-def]
    client, c, login = world
    h = login("o@acme.io")
    org = _company(c, "o@acme.io")
    url = f"/api/v1/orgs/{org}/data-source"
    for bad in ("https://10.0.0.5:6333", "https://169.254.169.254", "http://example.org:6333"):
        r = client.put(url, headers=h, json={"url": bad, "api_key": KEY})
        assert r.status_code == 400 and KEY not in r.text, bad
    assert client.get(url, headers=h).json() is None

    ok = client.put(url, headers=h, json={"url": "http://localhost:6333", "api_key": KEY})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "healthy" and ok.json()["key_last4"] == "9876"
    for resp in (ok, client.get(url, headers=h), client.post(f"{url}/test", headers=h)):
        assert KEY not in resp.text and "encrypted" not in resp.text
    rec = asyncio.run(c.data_sources.get(org))
    assert rec and rec.source.encrypted_api_key and KEY.encode() not in rec.source.encrypted_api_key

    # key omitted on update keeps the stored one
    again = client.put(url, headers=h, json={"url": "http://localhost:6334"})
    assert again.json()["key_last4"] == "9876"
    assert client.delete(url, headers=h).status_code == 204
    assert client.get(url, headers=h).json() is None


def test_data_source_is_admin_only(world) -> None:  # type: ignore[no-untyped-def]
    client, c, login = world
    owner, member = login("o@acme.io"), login("m@acme.io")
    org = _company(c, "o@acme.io")
    asyncio.run(
        c.orgs.set_member(org, asyncio.run(c.users.get_by_email("m@acme.io")).id, Role.MEMBER)
    )  # type: ignore[union-attr]
    body = {"url": "http://localhost:6333"}
    assert (
        client.put(f"/api/v1/orgs/{org}/data-source", headers=member, json=body).status_code == 403
    )
    assert (
        client.put(f"/api/v1/orgs/{org}/data-source", headers=owner, json=body).status_code == 200
    )
    stranger = login("x@other.io")
    assert client.get(f"/api/v1/orgs/{org}/data-source", headers=stranger).status_code == 404


async def test_attach_rejects_wrong_dimension_and_honours_plan_gate() -> None:
    from app.adapters.memory.tenants import MemoryTenantRepo
    from app.core.crypto import FernetCipher
    from app.services.tenancy import TenantService

    store = MemoryVectorStore()
    tenant = uuid4()
    repo = MemoryTenantRepo()
    from app.domain.models import collection_name

    await store.ensure_collection(collection_name(f"t_{tenant}", DIMS), DIMS + 4)  # wrong size
    gated: list[UUID] = []

    async def gate(t: UUID) -> None:
        gated.append(t)

    svc = DataSourceService(
        repo, TenantService(repo), FernetCipher(Fernet.generate_key().decode()),
        lambda ds: store, DIMS, "development", gate,
    )  # fmt: skip
    with pytest.raises(DataSourceUnhealthy) as e:
        await svc.attach(tenant, "http://localhost:6333", KEY)
    assert e.value.reason == "dimension_mismatch" and gated == [tenant]
    assert await repo.get_source(tenant) is None  # nothing saved
    assert not [n for n in store.points if n.startswith("probe_")]  # scratch collection removed

    class Down(MemoryVectorStore):
        async def ensure_collection(self, name: str, dimensions: int) -> None:
            raise ConnectionError(KEY)

    svc._make = lambda ds: Down()  # noqa: SLF001
    with pytest.raises(DataSourceUnhealthy) as e2:
        await svc.attach(tenant, "http://localhost:6333", KEY)
    assert e2.value.reason == "unreachable" and KEY not in str(e2.value)


def test_non_operator_gets_404_and_operator_actions_are_audited(world) -> None:  # type: ignore[no-untyped-def]
    client, c, login = world
    user, op = login("u@x.io"), login("op@x.io")
    org = _company(c, "u@x.io")
    for method, path in (("get", "/admin/tenants"), ("get", "/admin/audit"),
                         ("post", f"/admin/tenants/{org}/suspend")):  # fmt: skip
        assert client.request(method, f"/api/v1{path}", headers=user).status_code == 404
        assert client.request(method, f"/api/v1{path}").status_code == 404  # no token either
    assert asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), "op@x.io"))

    assert (
        client.post(
            f"/api/v1/admin/tenants/{org}/suspend", headers=op, json={"reason": "abuse"}
        ).status_code
        == 204
    )
    assert (
        asyncio.run(c.tenants.resolve(org, allow_suspended=True, fresh=True)).status == "suspended"
    )
    assert client.post(f"/api/v1/admin/tenants/{org}/resume", headers=op).status_code == 204
    assert (
        client.put(f"/api/v1/admin/tenants/{org}/plan", headers=op, json={"seats": 2}).status_code
        == 204
    )
    assert (
        client.put(f"/api/v1/admin/tenants/{org}/plan", headers=op, json={"seats": 0}).status_code
        == 422
    )
    log = client.get(f"/api/v1/admin/audit?tenant_id={org}", headers=op).json()
    assert [e["action"] for e in log] == ["tenant.plan", "tenant.resume", "tenant.suspend"]
    assert log[-1]["details"] == {"reason": "abuse"}
    listed = client.get("/api/v1/admin/tenants", headers=op).json()
    assert any(t["id"] == str(org) and t["name"] == "Acme" for t in listed)
    created = client.post(
        "/api/v1/admin/tenants",
        headers=op,
        json={"name": "Beta", "owner_email": "u@x.io", "seats": 1, "doc_packs": 1},
    )
    assert created.status_code == 201 and created.json()["kind"] == "company"
    assert "documents" not in created.text


def test_suspend_blocks_everything_but_me(world) -> None:  # type: ignore[no-untyped-def]
    from app.api.v1 import chat, documents, groups

    client, c, login = world
    client.app.include_router(groups.router, prefix="/api/v1")  # type: ignore[attr-defined]
    client.app.include_router(documents.router, prefix="/api/v1")  # type: ignore[attr-defined]
    client.app.include_router(chat.router, prefix="/api/v1")  # type: ignore[attr-defined]
    h, op = login("a@b.c"), login("op@x.io")
    asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), "op@x.io"))
    gid = client.post("/api/v1/groups", headers=h, json={"name": "g"}).json()["id"]
    org = UUID(client.get("/api/v1/groups", headers=h).json()[0]["org_id"])
    up = lambda: client.post(  # noqa: E731
        f"/api/v1/groups/{gid}/documents", headers=h,
        files={"file": ("a.txt", b"hello world " * 10, "text/plain")},
    )  # fmt: skip
    doc = up().json()
    chat_id = client.post(f"/api/v1/groups/{gid}/chats", json={}, headers=h).json()["id"]
    client.post(f"/api/v1/admin/tenants/{org}/suspend", headers=op)
    assert up().status_code == 403
    sent = client.post(f"/api/v1/chats/{chat_id}/messages", json={"message": "hi"}, headers=h)
    assert sent.status_code == 403
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=h).status_code == 403
    assert client.get("/api/v1/groups", headers=h).status_code == 403


def _agent(org: UUID | None, kind: AgentKind, user: UUID, **kw: Any) -> AgentConfig:
    return AgentConfig(
        id=uuid4(), owner_user_id=user, org_id=org, kind=kind, provider="openai", model="m", **kw
    )


def test_egress_policy_filters_third_party_agents(world) -> None:  # type: ignore[no-untyped-def]
    _, c, login = world
    login("o@acme.io")
    org = _company(c, "o@acme.io")
    user = asyncio.run(c.users.get_by_email("o@acme.io")).id  # type: ignore[union-attr]
    group = asyncio.run(c.groups.create(org, "g", ""))
    byok = asyncio.run(c.agent_configs.create(_agent(org, AgentKind.BYOK, user)))
    personal = asyncio.run(c.agent_configs.create(_agent(None, AgentKind.BYOK, user)))
    custom = asyncio.run(
        c.agent_configs.create(
            _agent(org, AgentKind.CUSTOM_ENDPOINT, user, base_url="https://llm.acme.io/v1")
        )
    )
    local = c.registry.platform_configs()[0]

    def pick(preferred: UUID) -> UUID:
        return asyncio.run(c.registry._pick(user, group.id, preferred)).id  # noqa: SLF001

    assert c.registry is not None
    # company default is platform_only: its admin's own agents still work (consent at creation)
    assert pick(byok.id) == byok.id and pick(custom.id) == custom.id and pick(local.id) == local.id
    with pytest.raises(AgentNotFoundError):  # a company workspace has no personal agents
        pick(personal.id)
    assert asyncio.run(c.registry.blocked_ids(user)) == set()
    asyncio.run(c.tenants.set_egress_policy(org, "any"))
    assert pick(byok.id) == byok.id


def test_egress_policy_also_covers_chats_without_a_folder(world, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, c, login = world
    login("o@acme.io")
    org = _company(c, "o@acme.io")
    user = asyncio.run(c.users.get_by_email("o@acme.io")).id  # type: ignore[union-attr]
    hosted = _agent(None, AgentKind.MANAGED, user)
    local = c.registry.platform_configs()[0]
    monkeypatch.setattr(c.registry, "platform_configs", lambda: [hosted, local])

    def pick(org_id: UUID | None) -> UUID:
        return asyncio.run(c.registry._pick(user, None, hosted.id, org_id)).id  # noqa: SLF001

    with pytest.raises(AgentEgressBlockedError):  # platform_only: the text stays here
        pick(org)
    asyncio.run(c.tenants.set_egress_policy(org, "any"))
    assert pick(org) == hosted.id


def test_default_agent_validated_and_used(world) -> None:  # type: ignore[no-untyped-def]
    client, c, login = world
    h = login("o@acme.io")
    login("o@other.io")
    org, other = _company(c, "o@acme.io"), _company(c, "o@other.io")
    owner = asyncio.run(c.users.get_by_email("o@acme.io")).id  # type: ignore[union-attr]
    stranger = asyncio.run(c.users.get_by_email("o@other.io")).id  # type: ignore[union-attr]
    foreign = asyncio.run(
        c.agent_configs.create(
            _agent(other, AgentKind.CUSTOM_ENDPOINT, stranger, base_url="https://x.io/v1")
        )
    )
    mine = asyncio.run(
        c.agent_configs.create(
            _agent(org, AgentKind.CUSTOM_ENDPOINT, owner, base_url="https://y.io/v1")
        )
    )
    url = f"/api/v1/orgs/{org}/default-agent"
    assert client.put(url, headers=h, json={"agent_id": str(foreign.id)}).status_code == 404
    assert client.put(url, headers=h, json={"agent_id": str(uuid4())}).status_code == 404
    assert client.put(url, headers=h, json={"agent_id": str(mine.id)}).json()[
        "default_agent_id"
    ] == str(mine.id)
    group = asyncio.run(c.groups.create(org, "g", ""))
    assert asyncio.run(c.registry._pick(owner, group.id, None)).id == mine.id  # noqa: SLF001
    plat = c.registry.platform_configs()[0].id
    assert client.put(url, headers=h, json={"agent_id": str(plat)}).status_code == 200
    bad = client.put(f"/api/v1/orgs/{org}/egress-policy", headers=h, json={"policy": "open"})
    assert bad.status_code == 422
    assert (
        client.put(f"/api/v1/orgs/{org}/egress-policy", headers=h, json={"policy": "any"}).json()[
            "egress_policy"
        ]
        == "any"
    )


def _chunk(owner: UUID, dims: int = 4) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=uuid4(), document_id=uuid4(), group_id=uuid4(), owner_id=owner,
        text="t", vector=[1.0] + [0.0] * (dims - 1),
    )  # fmt: skip


async def test_migrate_tenant_guard_idempotence_and_delete_source() -> None:
    from app.adapters.memory.repositories import MemoryDB, MemoryDocumentRepo, MemoryGroupRepo
    from app.domain.models import Document, DocumentStatus

    a, b = uuid4(), uuid4()
    legacy, dest_store = MemoryVectorStore(), MemoryVectorStore()
    await legacy.ensure_collection("legacy", 4)
    await dest_store.ensure_collection("mine", 4)
    await legacy.upsert("legacy", [_chunk(a) for _ in range(5)] + [_chunk(b) for _ in range(3)])
    dest = BoundVectors(dest_store, "mine", a, external=False)
    db = MemoryDB()
    groups, docs = MemoryGroupRepo(db), MemoryDocumentRepo(db)
    group = await groups.create(a, "g", "")
    doc = await docs.create_with_event(Document(
        id=uuid4(), owner_id=a, group_id=group.id, filename="x.txt", content_type="text/plain",
        size_bytes=1, storage_path="p",
    ))  # fmt: skip

    def run(**kw: bool):  # type: ignore[no-untyped-def]
        return migrate_tenant(legacy, "legacy", dest, groups, docs, a, batch=2, **kw)

    blocked = await run()  # status uploaded: refused, nothing copied
    assert blocked.error and blocked.blocked and not dest_store.points["mine"]
    await docs.set_status(doc.id, DocumentStatus.INDEXED)

    r = await run()
    assert (r.source, r.copied, r.destination, r.deleted, r.error) == (5, 5, 5, False, None)
    assert (await run()).destination == 5 and len(dest_store.points["mine"]) == 5  # idempotent
    assert len(legacy.points["legacy"]) == 8  # never deleted without the flag
    assert {x.owner_id for x in dest_store.points["mine"].values()} == {a}

    r = await run(delete_source=True)
    assert r.deleted and {x.owner_id for x in legacy.points["legacy"].values()} == {b}
    assert len(legacy.points["legacy"]) == 3 and len(dest_store.points["mine"]) == 5


async def test_migrate_refuses_source_deletion_when_destination_misses_a_source_id() -> None:
    from app.adapters.memory.repositories import MemoryDB, MemoryDocumentRepo, MemoryGroupRepo

    tenant = uuid4()
    legacy, dest_store = MemoryVectorStore(), MemoryVectorStore()
    await legacy.ensure_collection("legacy", 4)
    await dest_store.ensure_collection("mine", 4)
    chunks = [_chunk(tenant) for _ in range(2)]
    await legacy.upsert("legacy", chunks)

    class MissingPointDestination(BoundVectors):
        async def upsert(self, records: list[ChunkRecord]) -> None:
            await super().upsert(records[:-1])

    report = await migrate_tenant(
        legacy,
        "legacy",
        MissingPointDestination(dest_store, "mine", tenant, external=False),
        MemoryGroupRepo(MemoryDB()),
        MemoryDocumentRepo(MemoryDB()),
        tenant,
        delete_source=True,
    )

    assert report.error == "destination is missing source point ids; nothing deleted"
    assert not report.deleted
    assert set(legacy.points["legacy"]) == {chunk.chunk_id for chunk in chunks}


def test_offboard_deletes_vectors_files_and_rows(world) -> None:  # type: ignore[no-untyped-def]
    from app.domain.models import Document, document_path

    _, c, login = world
    login("o@acme.io")
    org = _company(c, "o@acme.io")

    async def go() -> None:
        group = await c.groups.create(org, "g", "")
        doc_id = uuid4()
        path = document_path(org, group.id, doc_id, "txt")
        await c.file_storage.put(path, b"x", "text/plain")
        await c.documents.create_with_event(Document(
            id=doc_id, owner_id=org, group_id=group.id, filename="a.txt", content_type="text/plain",
            size_bytes=1, storage_path=path,
        ))  # fmt: skip
        ctx = await c.tenants.resolve(org)
        await (await c.vectors.for_tenant(ctx)).upsert([_chunk(org, DIMS)])
        other = uuid4()
        await (await c.vectors.for_tenant(await c.tenants.resolve(other))).upsert(
            [_chunk(other, DIMS)]
        )

        await c.tenant_admin.offboard(UUID(int=0), org)
        ev = [
            e for e in c.outbox.db.outbox.values() if e.type == OutboxEventType.TENANT_OFFBOARDING
        ]  # type: ignore[attr-defined]
        assert len(ev) == 1
        worker = build_worker(c)
        for _ in range(3):
            await worker.run_once()
        assert not c.file_storage.files  # type: ignore[attr-defined]
        assert await c.groups.get(group.id) is None and await c.documents.get_any(doc_id) is None
        names = list(c.vector_store.points)  # type: ignore[attr-defined]
        assert len(names) == 1 and names[0].startswith(f"t_{other.hex}__")  # only theirs is left
        assert len(c.vector_store.points[names[0]]) == 1  # type: ignore[attr-defined]

    asyncio.run(go())


async def test_internal_source_is_operator_only_and_domain_bound() -> None:
    from app.adapters.memory.tenants import MemoryTenantRepo
    from app.core.crypto import FernetCipher
    from app.core.net_guard import UnsafeURLError, is_internal
    from app.services.tenancy import TenantService

    repo, tenant = MemoryTenantRepo(), uuid4()
    svc = DataSourceService(
        repo, TenantService(repo), FernetCipher(Fernet.generate_key().decode()),
        lambda ds: MemoryVectorStore(), DIMS, "production", None, "tenant.internal",
    )  # fmt: skip
    url = "http://acme.tenant.internal:6333"
    assert is_internal(url, "tenant.internal") and not is_internal(url, "")
    assert not is_internal("http://evil.tenant.internal.example.com", "tenant.internal")
    with pytest.raises(UnsafeURLError):  # tenant-typed path still goes through the SSRF guard
        await svc.attach(tenant, url, KEY)
    with pytest.raises(UnsafeURLError):  # internal flag does not open other hosts
        await svc.attach(tenant, "http://10.0.0.5:6333", KEY, internal=True)
    rec = await svc.attach(tenant, url, KEY, internal=True)
    assert rec.status == "healthy" and rec.source.url == url
