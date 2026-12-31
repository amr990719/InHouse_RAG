from uuid import uuid4

import pytest

from app.adapters.memory import repositories as mem
from app.adapters.memory.auth import MemoryAuthProvider
from app.adapters.memory.vector_store import MemoryVectorStore
from app.container import build_container
from app.core.config import Settings
from app.domain.models import (
    ChunkRecord,
    Document,
    DocumentStatus,
    OutboxEventType,
    SearchFilters,
    document_path,
)
from app.ports.auth import AuthError


def _chunk(owner, group, vec):  # type: ignore[no-untyped-def]
    return ChunkRecord(
        chunk_id=uuid4(), document_id=uuid4(), group_id=group, owner_id=owner, text="t", vector=vec
    )


async def test_vector_search_never_crosses_tenants() -> None:
    store = MemoryVectorStore()
    await store.ensure_collection("c", 2)
    alice, bob, g = uuid4(), uuid4(), uuid4()
    await store.upsert("c", [_chunk(alice, g, [1, 0]), _chunk(bob, g, [1, 0])])
    hits = await store.search("c", [1, 0], filters=SearchFilters(owner_id=alice), limit=10)
    assert [h.chunk.owner_id for h in hits] == [alice]


async def test_document_and_outbox_event_are_written_together() -> None:
    db = mem.MemoryDB()
    docs = mem.MemoryDocumentRepo(db)
    owner, group = uuid4(), uuid4()
    doc_id = uuid4()
    doc = Document(
        id=doc_id, owner_id=owner, group_id=group, filename="a.pdf", content_type="application/pdf",
        size_bytes=1, storage_path=document_path(owner, group, doc_id, "pdf"),
    )  # fmt: skip
    await docs.create_with_event(doc)
    assert [e.type for e in db.outbox.values()] == [OutboxEventType.DOCUMENT_UPLOADED]
    assert await docs.mark_deleting_with_event(doc_id)
    assert (await docs.get(doc_id)).status == DocumentStatus.DELETING  # type: ignore[union-attr]


async def test_outbox_claim_complete_and_retry() -> None:
    db = mem.MemoryDB()
    db.add_event(OutboxEventType.DOCUMENT_UPLOADED, {})
    outbox = mem.MemoryOutboxRepo(db)
    (event,) = await outbox.claim(10, list(OutboxEventType))
    assert event.attempts == 1
    await outbox.complete(event.id)
    assert await outbox.claim(10, list(OutboxEventType)) == []


async def test_auth_roundtrip() -> None:
    auth = MemoryAuthProvider()
    s = await auth.sign_up("a@b.c", "pw")
    assert (await auth.verify_token(s.access_token)).email == "a@b.c"
    await auth.sign_out(s.access_token)
    with pytest.raises(AuthError):
        await auth.verify_token(s.access_token)


async def test_container_builds_memory_and_rejects_unknown() -> None:
    mem = {
        "data_store": "memory",
        "vector_store": "memory",
        "file_storage": "memory",
        "auth_provider": "memory",
    }
    assert await build_container(Settings(**mem))
    with pytest.raises(ValueError):
        await build_container(Settings(**{**mem, "data_store": "nope"}))
    with pytest.raises(ValueError, match="SUPABASE_URL"):
        await build_container(
            Settings(**{**mem, "data_store": "supabase"}, supabase_url="", supabase_secret_key="")
        )


async def test_requeue_all_queues_indexed_and_failed_documents_only() -> None:
    db = mem.MemoryDB()
    docs = mem.MemoryDocumentRepo(db)
    owner, group = uuid4(), uuid4()
    for status in (DocumentStatus.INDEXED, DocumentStatus.FAILED, DocumentStatus.DELETING):
        await docs.create_with_event(
            Document(id=uuid4(), owner_id=owner, group_id=group, filename="a.txt",
                     content_type="text/plain", size_bytes=1, storage_path="p", status=status)
        )  # fmt: skip
    db.outbox.clear()
    assert await docs.requeue_all() == 2
    assert len(db.outbox) == 2
    assert {d.status for d in db.documents.values()} == {
        DocumentStatus.UPLOADED,
        DocumentStatus.DELETING,
    }
