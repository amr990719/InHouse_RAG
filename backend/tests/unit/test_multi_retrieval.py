from uuid import UUID, uuid4

from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings

from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.factory import VectorFactory
from app.domain.models import ChunkRecord, EmbeddingSpec
from app.domain.tenancy import TenantContext
from app.rag.retrieval import retrieve

M1, M2 = EmbeddingSpec("fake", "m1", 2), EmbeddingSpec("fake", "m2", 3)
A, B, GROUP = uuid4(), uuid4(), uuid4()


class Catalog:
    default = M1

    def __init__(self, *specs: EmbeddingSpec) -> None:
        self._specs = {s.key: s for s in specs}

    def spec(self, key: str) -> EmbeddingSpec | None:
        return self._specs.get(key)

    def embeddings(self, key: str | None) -> Embeddings:
        return DeterministicFakeEmbedding(size=self._specs[key or self.default.key].dimensions)


async def _put(f: VectorFactory, owner: UUID, spec: EmbeddingSpec, doc: UUID, n: int = 2) -> None:
    v = await f.for_tenant(TenantContext(tenant_id=owner), spec)
    emb = Catalog(M1, M2).embeddings(spec.key)
    await v.upsert([
        ChunkRecord(chunk_id=uuid4(), document_id=doc, group_id=GROUP, owner_id=owner,
                    text=f"t{i}", metadata={"chunk": i}, vector=emb.embed_query(f"t{i}"))
        for i in range(n)
    ])  # fmt: skip


async def test_reindexed_document_is_found_once_and_delete_empties_both() -> None:
    f = VectorFactory(MemoryVectorStore(), M1.model, M1.dimensions, lambda ds: None)  # type: ignore[arg-type,return-value]
    ctx, doc = TenantContext(tenant_id=A), uuid4()
    await _put(f, A, M1, doc)
    await _put(f, A, M2, doc)
    hits = await retrieve("t0", catalog=Catalog(M1, M2), vectors=await f.for_tenant_all(ctx),
                          group_id=GROUP, limit=10)  # fmt: skip
    assert sorted(h.chunk.metadata["chunk"] for h in hits) == [0, 1]
    for _, v in await f.for_tenant_all(ctx):
        await v.delete(document_id=doc)
    assert [await v.count() for _, v in await f.for_tenant_all(ctx)] == [0, 0]


async def test_tenants_never_mix_and_unknown_model_is_skipped() -> None:
    f = VectorFactory(MemoryVectorStore(), M1.model, M1.dimensions, lambda ds: None)  # type: ignore[arg-type,return-value]
    da, db = uuid4(), uuid4()
    await _put(f, A, M1, da)
    await _put(f, A, M2, da)
    await _put(f, B, M1, db)
    await _put(f, B, M2, db)
    got = await retrieve("t0", catalog=Catalog(M1, M2),
                         vectors=await f.for_tenant_all(TenantContext(tenant_id=A)),
                         group_id=GROUP, limit=10)  # fmt: skip
    assert {h.chunk.document_id for h in got} == {da}
    only_m1 = await retrieve("t0", catalog=Catalog(M1),
                             vectors=await f.for_tenant_all(TenantContext(tenant_id=A)),
                             group_id=GROUP, limit=10)  # fmt: skip
    assert len(only_m1) == 2  # the m2 collection was skipped, no crash
