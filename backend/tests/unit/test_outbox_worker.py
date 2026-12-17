from uuid import uuid4

from app.adapters.memory import repositories as mem
from app.adapters.memory.file_storage import MemoryFileStorage
from app.adapters.memory.tenants import MemoryTenantRepo
from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.bound import FilesFactory
from app.adapters.tenancy.factory import VectorFactory
from app.domain.models import (
    ChunkRecord,
    Document,
    OutboxEventType,
    SearchFilters,
    document_path,
    tenant_collection,
    utcnow,
)
from app.services.tenancy import TenantService
from app.workers.outbox import OutboxWorker, document_deleting_handler


async def test_group_delete_then_worker_removes_rows_points_and_files() -> None:
    db = mem.MemoryDB()
    docs, groups = mem.MemoryDocumentRepo(db), mem.MemoryGroupRepo(db)
    vectors, files = MemoryVectorStore(), MemoryFileStorage()
    owner = uuid4()
    col = tenant_collection(owner, "c", 2)
    await vectors.ensure_collection(col, 2)
    group = await groups.create(owner, "g", "")
    doc_id = uuid4()
    path = document_path(owner, group.id, doc_id, "pdf")
    await docs.create_with_event(
        Document(
            id=doc_id,
            owner_id=owner,
            group_id=group.id,
            filename="a.pdf",
            content_type="application/pdf",
            size_bytes=1,
            storage_path=path,
        )  # fmt: skip
    )
    await files.put(path, b"x", "application/pdf")
    await vectors.upsert(
        col,
        [
            ChunkRecord(
                chunk_id=uuid4(),
                document_id=doc_id,
                group_id=group.id,
                owner_id=owner,
                text="t",
                vector=[1, 0],
            )  # fmt: skip
        ],
    )

    assert await groups.delete(group.id)
    factory = VectorFactory(vectors, "c", 2, lambda ds: vectors)
    handler = document_deleting_handler(
        docs, TenantService(MemoryTenantRepo()), factory, FilesFactory(files)
    )
    worker = OutboxWorker(mem.MemoryOutboxRepo(db), {OutboxEventType.DOCUMENT_DELETING: handler})
    # first claim returns the upload event too; it has no handler and is retried later
    await worker.run_once()

    assert await docs.get_any(doc_id) is None
    assert files.files == {}
    assert await vectors.search(col, [1, 0], filters=SearchFilters(owner_id=owner), limit=5) == []


async def test_failed_event_is_retried_then_abandoned() -> None:
    db = mem.MemoryDB()
    db.add_event(OutboxEventType.DOCUMENT_UPLOADED, {})
    outbox = mem.MemoryOutboxRepo(db)

    async def boom(_e: object) -> None:
        raise RuntimeError("down")

    worker = OutboxWorker(outbox, {OutboxEventType.DOCUMENT_UPLOADED: boom}, max_attempts=2)
    await worker.run_once()
    (event,) = db.outbox.values()
    assert event.processed_at is None and event.available_at > utcnow()

    db.outbox[event.id] = event.model_copy(update={"available_at": utcnow()})
    await worker.run_once()
    assert next(iter(db.outbox.values())).processed_at is not None  # gave up after 2 attempts


async def test_unknown_model_retries_then_succeeds_or_fails() -> None:
    from datetime import timedelta

    from langchain_core.embeddings import DeterministicFakeEmbedding

    from app.domain.models import DocumentStatus, EmbeddingSpec
    from app.workers.outbox import document_uploaded_handler

    class Catalog:
        default = EmbeddingSpec("fake", "d", 4)
        known: dict[str, EmbeddingSpec] = {}

        def spec(self, key: str) -> EmbeddingSpec | None:
            return self.known.get(key)

        def embeddings(self, key: str | None) -> DeterministicFakeEmbedding:
            return DeterministicFakeEmbedding(size=4)

        async def for_tenant(self, tenant_id):  # type: ignore[no-untyped-def]
            return self

    async def setup():  # type: ignore[no-untyped-def]
        db, owner, cat = mem.MemoryDB(), uuid4(), Catalog()
        cat.known = {}
        docs, groups, files = (
            mem.MemoryDocumentRepo(db),
            mem.MemoryGroupRepo(db),
            MemoryFileStorage(),
        )
        tenants, store = MemoryTenantRepo(), MemoryVectorStore()
        await tenants.set_embedding_model(owner, "x__4")
        group, did = await groups.create(owner, "g", ""), uuid4()
        path = document_path(owner, group.id, did, "txt")
        await docs.create_with_event(
            Document(
                id=did,
                owner_id=owner,
                group_id=group.id,
                filename="a.txt",
                content_type="text/plain",
                size_bytes=3,
                storage_path=path,
            )  # fmt: skip
        )
        await files.put(path, b"hello world", "text/plain")
        handler = document_uploaded_handler(
            docs, TenantService(tenants), VectorFactory(store, "d", 4, lambda ds: store),
            FilesFactory(files), cat,  # type: ignore[arg-type]
            mem.MemoryGroupRepo(db), mem.MemoryDocumentEmbeddingRepo(db),
        )  # fmt: skip
        worker = OutboxWorker(
            mem.MemoryOutboxRepo(db), {OutboxEventType.DOCUMENT_UPLOADED: handler}
        )
        return db, docs, did, cat, worker

    async def due(db: mem.MemoryDB) -> None:  # fake clock: make the backoff elapse
        for k, e in db.outbox.items():
            db.outbox[k] = e.model_copy(update={"available_at": utcnow() - timedelta(seconds=1)})

    db, docs, did, cat, worker = await setup()
    assert await worker.run_once() == 1
    ev = next(iter(db.outbox.values()))
    assert ev.available_at > utcnow() + timedelta(seconds=30)  # 30 s * 2**1, not 5 s
    assert (await docs.get_any(did)).status == DocumentStatus.PROCESSING  # type: ignore[union-attr]
    assert await worker.run_once() == 0  # not due yet
    for _ in range(3):  # past the usual 5 attempts and still retrying
        await due(db)
        await worker.run_once()
    assert (await docs.get_any(did)).status == DocumentStatus.PROCESSING  # type: ignore[union-attr]
    cat.known = {"x__4": EmbeddingSpec("fake", "x", 4)}  # a pod that knows the model
    await due(db)
    await worker.run_once()
    assert (await docs.get_any(did)).status == DocumentStatus.INDEXED  # type: ignore[union-attr]

    db, docs, did, cat, worker = await setup()
    for _ in range(8):
        await due(db)
        await worker.run_once()
    doc = await docs.get_any(did)
    assert doc is not None and doc.status == DocumentStatus.FAILED
    assert doc.error == "This model is not available."
