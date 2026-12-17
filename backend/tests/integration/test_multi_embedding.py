"""Several embedding models per tenant on real Supabase and Qdrant (fake embeddings, no Ollama).

Every tenant here is the personal workspace of a throwaway user; all removed on teardown.
Handlers are called directly (not through OutboxWorker) so no foreign outbox event is ever claimed.
"""

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Any

import pytest

from app.adapters.agents.embeddings import EmbeddingRegistry
from app.adapters.supabase.client import create_service_client
from app.container import Container
from app.core.config import Settings
from app.domain.models import (
    Document,
    DocumentStatus,
    EmbeddingSpec,
    OutboxEvent,
    OutboxEventType,
    document_path,
    tenant_collection,
)
from app.workers.offboard import tenant_offboarding_handler
from app.workers.outbox import document_deleting_handler, document_uploaded_handler

pytestmark = pytest.mark.integration

SPEC_A = EmbeddingSpec("fake", "it-fake-a", 8)
SPEC_B = EmbeddingSpec("fake", "it-fake-b", 12)


class Tenant:
    def __init__(self, uid: uuid.UUID, group_id: uuid.UUID) -> None:
        self.id, self.group_id = uid, group_id
        self.paths: list[str] = []


@pytest.fixture
def catalog(settings: Settings) -> EmbeddingRegistry:
    return EmbeddingRegistry(settings, [SPEC_A, SPEC_B])


@pytest.fixture
async def sb(settings: Settings) -> Any:
    return await create_service_client(settings)


@pytest.fixture
async def make_tenant(
    container: Container, sb: Any
) -> AsyncIterator[Callable[[], Coroutine[Any, Any, Tenant]]]:
    made: list[Tenant] = []
    auth_ids: list[str] = []

    async def make() -> Tenant:
        email = f"it-{uuid.uuid4().hex[:10]}@example.com"
        created = await sb.auth.admin.create_user(
            {"email": email, "password": "Test-password-123", "email_confirm": True}
        )
        auth_ids.append(created.user.id)
        uid = uuid.UUID(created.user.id)
        await container.users.get_or_create(uid, email)
        await container.orgs.ensure_personal(uid, email)
        await container.tenants.ensure(uid)
        group = await container.groups.create(uid, "it-group", "")
        t = Tenant(uid, group.id)
        made.append(t)
        return t

    yield make

    for t in made:
        try:
            for name in await container.vector_store.list_collections(f"t_{t.id.hex}__"):
                await container.vector_store.drop_collection(name)
            for p in t.paths:
                try:
                    await container.file_storage.delete(p)
                except Exception:  # noqa: BLE001  (already gone)
                    pass
            await sb.table("outbox_events").delete().eq("payload->>tenant_id", str(t.id)).execute()
            await sb.table("organizations").delete().eq("id", str(t.id)).execute()
            await sb.table("users").delete().eq("id", str(t.id)).execute()
        except Exception:  # noqa: BLE001  (keep cleaning the others)
            pass
    for aid in auth_ids:
        try:
            await sb.auth.admin.delete_user(aid)
        except Exception:  # noqa: BLE001
            pass


async def add_doc(c: Container, sb: Any, t: Tenant, text: str) -> Document:
    """Stored file plus a documents row inserted directly (no outbox event is created)."""
    doc_id = uuid.uuid4()
    path = document_path(t.id, t.group_id, doc_id, "txt")
    t.paths.append(path)
    await c.file_storage.put(path, text.encode(), "text/plain")
    doc = Document(
        id=doc_id, owner_id=t.id, group_id=t.group_id, filename="a.txt",
        content_type="text/plain", size_bytes=len(text), storage_path=path,
    )  # fmt: skip
    await sb.table("documents").insert(doc.model_dump(mode="json")).execute()
    return doc


async def requeue(c: Container, sb: Any, t: Tenant) -> int:
    """requeue_tenant_documents, then drop its outbox events at once: a live backend worker
    polls the same outbox and would fail our fake-model documents with its own catalog."""
    n = await c.documents.requeue_tenant(t.id)
    await sb.table("outbox_events").delete().eq("payload->>tenant_id", str(t.id)).execute()
    return n


async def index(c: Container, catalog: EmbeddingRegistry, doc: Document) -> None:
    await c.documents.set_status(doc.id, DocumentStatus.UPLOADED)  # undo any stray worker run
    handler = document_uploaded_handler(
        c.documents, c.tenants, c.vectors, c.files, catalog, c.groups, c.doc_embeddings
    )
    event = OutboxEvent(
        id=uuid.uuid4(),
        type=OutboxEventType.DOCUMENT_UPLOADED,
        payload={"document_id": str(doc.id), "tenant_id": str(doc.owner_id)},
    )
    await handler(event)
    got = await c.documents.get_any(doc.id)
    assert got is not None and got.status == DocumentStatus.INDEXED, got


async def reindex(
    c: Container, sb: Any, catalog: EmbeddingRegistry, t: Tenant, docs: list[Document]
) -> None:
    assert await requeue(c, sb, t) == len(docs)
    for d in docs:
        await index(c, catalog, d)


async def collections(c: Container, t: Tenant) -> list[str]:
    return sorted(await c.vector_store.list_collections(f"t_{t.id.hex}__"))


def names(t: Tenant) -> list[str]:
    return sorted(tenant_collection(t.id, s.model, s.dimensions) for s in (SPEC_A, SPEC_B))


async def two_models(
    c: Container, sb: Any, catalog: EmbeddingRegistry, t: Tenant, text: str
) -> Document:
    """Index one document under model A, switch the tenant to B and reindex it."""
    await c.tenants.set_embedding_model(t.id, SPEC_A.key)
    doc = await add_doc(c, sb, t, text)
    await index(c, catalog, doc)
    await c.tenants.set_embedding_model(t.id, SPEC_B.key)
    await reindex(c, sb, catalog, t, [doc])
    return doc


async def test_embedding_model_column_roundtrip(container: Container, make_tenant: Any) -> None:
    t = await make_tenant()
    repo = container.tenants.repo
    ctx = await repo.get(t.id)
    assert ctx is not None and ctx.embedding_model is None
    await repo.set_embedding_model(t.id, SPEC_B.key)
    ctx = await repo.get(t.id)
    assert ctx is not None and ctx.embedding_model == SPEC_B.key
    await repo.set_embedding_model(t.id, None)
    ctx = await repo.get(t.id)
    assert ctx is not None and ctx.embedding_model is None


async def test_requeue_only_given_tenant(
    container: Container, sb: Any, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    c = container
    x, y = await make_tenant(), await make_tenant()
    dx_ok, dx_failed, dx_up = [await add_doc(c, sb, x, f"x{i}") for i in range(3)]
    dy = await add_doc(c, sb, y, "y")
    await c.documents.set_status(dx_ok.id, DocumentStatus.INDEXED)
    await c.documents.set_status(dx_failed.id, DocumentStatus.FAILED, "boom")
    await c.documents.set_status(dy.id, DocumentStatus.INDEXED)
    # dx_up stays "uploaded": must not be counted

    assert await requeue(c, sb, x) == 2
    for d, status in [
        (dx_ok, "uploaded"),
        (dx_failed, "uploaded"),
        (dx_up, "uploaded"),
        (dy, "indexed"),
    ]:
        got = await c.documents.get_any(d.id)
        assert got is not None and got.status.value == status
    got_failed = await c.documents.get_any(dx_failed.id)
    assert got_failed is not None and got_failed.error is None


async def test_two_models_dedup_and_catalog_subset(
    container: Container, sb: Any, settings: Settings, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    from app.rag.retrieval import retrieve

    c = container
    t = await make_tenant()
    text = f"unique text {uuid.uuid4().hex}"
    await two_models(c, sb, catalog, t, text)

    assert await collections(c, t) == names(t)
    ctx = await c.tenants.resolve(t.id, fresh=True)
    allv = await c.vectors.for_tenant_all(ctx)
    assert sorted(k for k, _ in allv) == sorted([SPEC_A.key, SPEC_B.key])

    hits = await retrieve(text, catalog=catalog, vectors=allv, group_id=t.group_id, limit=5)
    assert len(hits) == 1 and text in hits[0].chunk.text

    only_a = EmbeddingRegistry(settings, [SPEC_A])
    hits = await retrieve(text, catalog=only_a, vectors=allv, group_id=t.group_id, limit=5)
    assert len(hits) == 1 and text in hits[0].chunk.text


async def test_tenants_isolated_across_collections(
    container: Container, sb: Any, settings: Settings, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    from app.rag.retrieval import retrieve

    c = container
    x, y = await make_tenant(), await make_tenant()
    tx, ty = f"x-secret {uuid.uuid4().hex}", f"y-secret {uuid.uuid4().hex}"
    await two_models(c, sb, catalog, x, tx)
    await two_models(c, sb, catalog, y, ty)

    assert await collections(c, x) == names(x)
    assert await collections(c, y) == names(y)
    cx = await c.tenants.resolve(x.id, fresh=True)
    allx = await c.vectors.for_tenant_all(cx)
    assert sorted(k for k, _ in allx) == sorted([SPEC_A.key, SPEC_B.key])
    for key, v in allx:
        spec = catalog.spec(key)
        assert spec is not None
        qv = await catalog.embeddings(key).aembed_query(ty)
        assert all(
            h.chunk.owner_id == x.id and ty not in h.chunk.text
            for h in await v.search(qv, limit=10)
        )
    hits = await retrieve(ty, catalog=catalog, vectors=allx, limit=10)
    assert [h.chunk.text for h in hits] == [tx]


async def test_document_delete_hits_both_collections(
    container: Container, sb: Any, settings: Settings, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    c = container
    t = await make_tenant()
    await c.tenants.set_embedding_model(t.id, SPEC_A.key)
    d1, d2 = await add_doc(c, sb, t, "first doc"), await add_doc(c, sb, t, "second doc")
    for d in (d1, d2):
        await index(c, catalog, d)
    await c.tenants.set_embedding_model(t.id, SPEC_B.key)
    await reindex(c, sb, catalog, t, [d1, d2])
    ctx = await c.tenants.resolve(t.id, fresh=True)
    assert [await v.count() for _, v in await c.vectors.for_tenant_all(ctx)] == [2, 2]

    event = OutboxEvent(
        id=uuid.uuid4(), type=OutboxEventType.DOCUMENT_DELETING,
        payload={"document_id": str(d1.id), "tenant_id": str(t.id)},
    )  # fmt: skip
    await document_deleting_handler(c.documents, c.tenants, c.vectors, c.files)(event)

    assert await c.documents.get_any(d1.id) is None
    assert await c.documents.get_any(d2.id) is not None
    for key, v in await c.vectors.for_tenant_all(ctx):
        qv = await catalog.embeddings(key).aembed_query("second doc")
        hits = await v.search(qv, limit=10)
        assert [h.chunk.document_id for h in hits] == [d2.id]


async def test_offboarding_drops_only_own_collections(
    container: Container, sb: Any, settings: Settings, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    c = container
    x, y = await make_tenant(), await make_tenant()
    await two_models(c, sb, catalog, x, "gone")
    await two_models(c, sb, catalog, y, "stays")
    await c.tenants.set_status(x.id, "deleting", "it")
    event = OutboxEvent(
        id=uuid.uuid4(), type=OutboxEventType.TENANT_OFFBOARDING, payload={"tenant_id": str(x.id)}
    )  # fmt: skip
    await tenant_offboarding_handler(c.groups, c.documents, c.tenants, c.vectors, c.files)(event)

    assert await collections(c, x) == []
    assert await collections(c, y) == names(y)
    cy = await c.tenants.resolve(y.id, fresh=True)
    assert [await v.count() for _, v in await c.vectors.for_tenant_all(cy)] == [1, 1]


async def test_unknown_model_collection_is_skipped(
    container: Container, sb: Any, settings: Settings, catalog: EmbeddingRegistry, make_tenant: Any
) -> None:
    from app.rag.retrieval import retrieve

    c = container
    t = await make_tenant()
    text = f"known {uuid.uuid4().hex}"
    await two_models(c, sb, catalog, t, text)
    stray = tenant_collection(t.id, "it-not-in-registry", 5)
    await c.vector_store.ensure_collection(stray, 5)

    ctx = await c.tenants.resolve(t.id, fresh=True)
    allv = await c.vectors.for_tenant_all(ctx)
    assert len(allv) == 3  # listed...
    hits = await retrieve(text, catalog=catalog, vectors=allv, group_id=t.group_id, limit=5)
    assert len(hits) == 1 and text in hits[0].chunk.text  # ...but skipped, no KeyError
