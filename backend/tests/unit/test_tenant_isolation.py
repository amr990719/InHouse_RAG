import asyncio
import inspect
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.adapters.agents.embeddings import EmbeddingRegistry
from app.adapters.memory import repositories as mem
from app.adapters.memory.file_storage import MemoryFileStorage
from app.adapters.memory.tenants import MemoryTenantRepo
from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.bound import BoundFiles, BoundVectors, FilesFactory
from app.adapters.tenancy.factory import VectorFactory
from app.container import build_container
from app.core.config import Settings
from app.domain.models import (
    ChunkRecord,
    Document,
    DocumentStatus,
    EmbeddingSpec,
    OutboxEventType,
    ScoredChunk,
    document_path,
    utcnow,
)
from app.domain.tenancy import (
    DataSource,
    DataSourceUnavailable,
    IsolationError,
    TenantContext,
)
from app.main import app
from app.ports.tenancy import TenantFiles, TenantVectors
from app.services.tenancy import TenantService
from app.workers.outbox import OutboxWorker, document_deleting_handler, document_uploaded_handler

DIMS = 4
A, B = uuid4(), uuid4()


def _chunk(owner: UUID, text: str = "same text", doc: UUID | None = None) -> ChunkRecord:
    return ChunkRecord(
        chunk_id=uuid4(), document_id=doc or uuid4(), group_id=uuid4(), owner_id=owner,
        text=text, vector=[1.0, 0.0, 0.0, 0.0],
    )  # fmt: skip


def _ds(kind: str = "qdrant") -> DataSource:
    return DataSource(
        id=uuid4(), kind=kind, collection="c", embedding_dimensions=DIMS, updated_at=utcnow()
    )


class DownStore(MemoryVectorStore):
    async def ensure_collection(self, name: str, dimensions: int) -> None:
        raise ConnectionError("down")


async def test_same_text_in_two_tenants_never_crosses() -> None:
    store = MemoryVectorStore()
    await store.ensure_collection("c", DIMS)
    va, vb = (
        BoundVectors(store, "c", A, external=False),
        BoundVectors(store, "c", B, external=False),
    )
    await va.upsert([_chunk(A)])
    await vb.upsert([_chunk(B)])
    assert [h.chunk.owner_id for h in await va.search([1.0, 0, 0, 0], limit=10)] == [A]
    assert [h.chunk.owner_id for h in await vb.search([1.0, 0, 0, 0], limit=10)] == [B]

    raw, fa, fb = MemoryFileStorage(), None, None
    fa, fb = BoundFiles(raw, A), BoundFiles(raw, B)
    pa, pb = document_path(A, uuid4(), uuid4(), "txt"), document_path(B, uuid4(), uuid4(), "txt")
    await fa.put(pa, b"a", "text/plain")
    await fb.put(pb, b"b", "text/plain")
    assert await fa.get(pa) == b"a"
    with pytest.raises(IsolationError):
        await fa.get(pb)


async def test_upsert_with_foreign_owner_raises() -> None:
    store = MemoryVectorStore()
    await store.ensure_collection("c", DIMS)
    with pytest.raises(IsolationError):
        await BoundVectors(store, "c", A, external=False).upsert([_chunk(A), _chunk(B)])
    assert store.points["c"] == {}


def test_port_signatures_have_no_tenant_or_collection_parameter() -> None:
    for proto in (TenantVectors, TenantFiles):
        for name, fn in inspect.getmembers(proto, inspect.isfunction):
            params = set(inspect.signature(fn).parameters)
            assert not params & {"owner_id", "collection", "tenant_id"}, (proto, name)


async def test_foreign_hit_raises() -> None:
    class Leaky(MemoryVectorStore):
        async def search(self, collection, query_vector, *, filters, limit):  # type: ignore[no-untyped-def]
            return [ScoredChunk(chunk=_chunk(B), score=1.0)]

    store = Leaky()
    with pytest.raises(IsolationError):
        await BoundVectors(store, "c", A, external=False).search([1.0, 0, 0, 0], limit=5)


async def test_delete_and_delete_all_leave_other_tenant_alone() -> None:
    store = MemoryVectorStore()
    await store.ensure_collection("c", DIMS)
    va, vb = (
        BoundVectors(store, "c", A, external=False),
        BoundVectors(store, "c", B, external=False),
    )
    shared_doc = uuid4()  # even an identical document id is scoped by tenant
    await va.upsert([_chunk(A, doc=shared_doc), _chunk(A)])
    await vb.upsert([_chunk(B, doc=shared_doc), _chunk(B)])
    await va.delete(document_id=shared_doc)
    assert len(await va.search([1.0, 0, 0, 0], limit=10)) == 1
    assert len(await vb.search([1.0, 0, 0, 0], limit=10)) == 2
    await va.delete_all()
    assert await va.search([1.0, 0, 0, 0], limit=10) == []
    assert len(await vb.search([1.0, 0, 0, 0], limit=10)) == 2
    with pytest.raises(ValueError):
        await vb.delete()


def _world(down: bool = False):  # type: ignore[no-untyped-def]
    db = mem.MemoryDB()
    docs = mem.MemoryDocumentRepo(db)
    platform, files = MemoryVectorStore(), MemoryFileStorage()
    sources = {A: _ds(), B: _ds()}
    stores: dict[UUID, MemoryVectorStore] = {ds.id: MemoryVectorStore() for ds in sources.values()}
    if down:
        stores[sources[B].id] = DownStore()
    repo = MemoryTenantRepo()
    for t, ds in sources.items():
        repo.tenants[t] = TenantContext(tenant_id=t, data_source=ds)
    factory = VectorFactory(platform, "legacy", DIMS, lambda ds: stores[ds.id])
    tenants = TenantService(repo)
    handlers = {
        OutboxEventType.DOCUMENT_UPLOADED: document_uploaded_handler(
            docs,
            tenants,
            factory,
            FilesFactory(files),
            EmbeddingRegistry(Settings(), [EmbeddingSpec("fake", "legacy", DIMS)]),
            mem.MemoryGroupRepo(db),
            mem.MemoryDocumentEmbeddingRepo(db),
        ),
        OutboxEventType.DOCUMENT_DELETING: document_deleting_handler(
            docs, tenants, factory, FilesFactory(files)
        ),
    }
    return db, docs, platform, files, sources, stores, repo, factory, OutboxWorker(
        mem.MemoryOutboxRepo(db), handlers
    )  # fmt: skip


async def _add_doc(docs, files, owner: UUID) -> Document:  # type: ignore[no-untyped-def]
    doc_id = uuid4()
    path = document_path(owner, uuid4(), doc_id, "txt")
    await files.put(path, b"Same text everywhere. " * 20, "text/plain")
    return await docs.create_with_event(
        Document(
            id=doc_id,
            owner_id=owner,
            group_id=uuid4(),
            filename="same.txt",
            content_type="text/plain",
            size_bytes=1,
            storage_path=path,
        )  # fmt: skip
    )


async def test_outbox_indexes_only_into_its_own_tenant() -> None:
    db, docs, platform, files, sources, stores, *_, worker = _world()
    da, db_ = await _add_doc(docs, files, A), await _add_doc(docs, files, B)
    await worker.run_once()
    assert (await docs.get_any(da.id)).status == DocumentStatus.INDEXED  # type: ignore[union-attr]
    owners = {t: {c.owner_id for c in stores[sources[t].id].points["c"].values()} for t in (A, B)}
    assert owners == {A: {A}, B: {B}}
    assert platform.points == {}  # tenant data went nowhere else
    assert all(e.payload["tenant_id"] in (str(A), str(B)) for e in db.outbox.values())
    assert db_.owner_id == B


async def test_data_source_down_keeps_document_processing_and_never_uses_platform() -> None:
    _, docs, platform, files, _, stores, _, _, worker = _world(down=True)
    doc = await _add_doc(docs, files, B)
    await worker.run_once()
    assert (await docs.get_any(doc.id)).status == DocumentStatus.PROCESSING  # type: ignore[union-attr]
    assert platform.points == {}
    assert all(not s.points.get("c") for s in stores.values())


async def test_data_source_down_raises_for_search() -> None:
    *_, repo, factory, _ = _world(down=True)
    with pytest.raises(DataSourceUnavailable):
        await factory.for_tenant(repo.tenants[B])


async def test_tenant_files_reject_traversal_and_foreign_prefix() -> None:
    f = BoundFiles(MemoryFileStorage(), A)
    for bad in (f"{A}/../{B}/x", "/etc/passwd", f"{B}/g/d/original.txt", f"{A}\\..\\x", "x"):
        with pytest.raises(IsolationError):
            await f.get(bad)
        with pytest.raises(IsolationError):
            await f.put(bad, b"", "text/plain")


async def test_concurrent_for_tenant_returns_own_objects() -> None:
    *_, repo, factory, _ = _world()

    async def one(t: UUID) -> list[UUID]:
        v = await factory.for_tenant(repo.tenants[t])
        await v.upsert([_chunk(t)])
        await asyncio.sleep(0)
        return [h.chunk.owner_id for h in await v.search([1.0, 0, 0, 0], limit=10)]

    res = await asyncio.gather(*(one(t) for t in (A, B) * 10))
    assert [r[0] for r in res] == [A, B] * 10 and all(len(set(r)) == 1 for r in res)


def test_suspended_tenant_gets_403_on_everything() -> None:
    s = Settings(
        data_store="memory", vector_store="memory", file_storage="memory", auth_provider="memory",
        embedding_provider="fake", embedding_dimensions=16, managed_provider="",
        inhouse_master_key=Fernet.generate_key().decode(),
    )  # fmt: skip
    c = asyncio.run(build_container(s))
    app.state.container = c
    try:
        client = TestClient(app)
        r = client.post("/api/v1/auth/sign-up", json={"email": "a@b.c", "password": "password123"})
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        gid = client.post("/api/v1/groups", headers=h, json={"name": "g"}).json()["id"]
        up = lambda: client.post(  # noqa: E731
            f"/api/v1/groups/{gid}/documents", headers=h,
            files={"file": ("a.txt", b"hello world " * 10, "text/plain")},
        )  # fmt: skip
        doc = up().json()
        chat = client.post(f"/api/v1/groups/{gid}/chats", json={}, headers=h).json()

        org = UUID(client.get("/api/v1/groups", headers=h).json()[0]["org_id"])
        c.tenants._repo.tenants[org] = TenantContext(tenant_id=org, status="suspended")  # type: ignore[attr-defined]
        assert up().status_code == 403
        sent = client.post(
            f"/api/v1/chats/{chat['id']}/messages", json={"message": "hi"}, headers=h
        )
        assert sent.status_code == 403 and sent.json()["detail"]["code"] == "tenant_suspended"
        assert client.delete(f"/api/v1/documents/{doc['id']}", headers=h).status_code == 403
        assert client.post("/api/v1/groups", headers=h, json={"name": "x"}).status_code == 403
        assert client.get("/api/v1/me", headers=h).status_code == 200  # stays open to say why
    finally:
        app.state.container = None
