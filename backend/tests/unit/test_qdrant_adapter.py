from uuid import uuid4

from qdrant_client import AsyncQdrantClient

from app.adapters.qdrant.vector_store import QdrantVectorStore
from app.domain.models import ChunkRecord, SearchFilters


async def test_qdrant_adapter_filters_by_owner_and_deletes_by_document() -> None:
    store = QdrantVectorStore(AsyncQdrantClient(":memory:"))  # qdrant-client local mode
    await store.ensure_collection("c", 2)
    alice, bob, g, doc = uuid4(), uuid4(), uuid4(), uuid4()

    def chunk(owner, document):  # type: ignore[no-untyped-def]
        return ChunkRecord(
            chunk_id=uuid4(), document_id=document, group_id=g, owner_id=owner,
            text="hello", page=3, vector=[1.0, 0.0],
        )  # fmt: skip

    await store.upsert("c", [chunk(alice, doc), chunk(bob, uuid4())])
    hits = await store.search("c", [1.0, 0.0], filters=SearchFilters(owner_id=alice), limit=10)
    assert [(h.chunk.owner_id, h.chunk.page) for h in hits] == [(alice, 3)]

    await store.delete("c", filters=SearchFilters(owner_id=alice, document_id=doc))
    assert (
        await store.search("c", [1.0, 0.0], filters=SearchFilters(owner_id=alice), limit=10) == []
    )
    assert (
        len(await store.search("c", [1.0, 0.0], filters=SearchFilters(owner_id=bob), limit=10)) == 1
    )
