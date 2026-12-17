from uuid import uuid4

from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.factory import VectorFactory
from app.domain.models import ChunkRecord, EmbeddingSpec, utcnow
from app.domain.tenancy import DataSource, TenantContext

A, B = uuid4(), uuid4()


def _chunk(owner, doc, dims=2):  # type: ignore[no-untyped-def]
    return ChunkRecord(
        chunk_id=uuid4(), document_id=doc, group_id=uuid4(), owner_id=owner, text="t",
        vector=[1.0] * dims,
    )  # fmt: skip


async def test_list_collections_prefix() -> None:
    s = MemoryVectorStore()
    for n in ("a__1", "ab__1", "b__1"):
        await s.ensure_collection(n, 2)
    assert sorted(await s.list_collections("a")) == ["a__1", "ab__1"]
    assert len(await s.list_collections()) == 3


async def test_for_tenant_all_is_tenant_scoped_and_skips_junk() -> None:
    s = MemoryVectorStore()
    f = VectorFactory(s, "m1", 2, lambda ds: s)
    spec2 = EmbeddingSpec("ollama", "m2", 3)
    await f.for_tenant(TenantContext(tenant_id=A))
    await f.for_tenant(TenantContext(tenant_id=A), spec2)
    await f.for_tenant(TenantContext(tenant_id=B))
    for junk in (
        f"t_{A.hex}__nodims",
        f"t_{A.hex}x__m__2",
        f"t_{A.hex[:-1]}__m__2",
        f"t_{A.hex}__m__x",
    ):
        await s.ensure_collection(junk, 2)
    got = await f.for_tenant_all(TenantContext(tenant_id=A))
    assert sorted(k for k, _ in got) == ["m1__2", "m2__3"]
    assert [k for k, _ in await f.for_tenant_all(TenantContext(tenant_id=B))] == ["m1__2"]


async def test_external_source_lists_only_its_own_model_collections() -> None:
    s, ext = MemoryVectorStore(), MemoryVectorStore()
    ds = DataSource(
        id=uuid4(), kind="qdrant", collection="mine", embedding_dimensions=2, updated_at=utcnow()
    )
    for other in ("customer_orders", "mine_backup", "mine__junk", "mine__x__y"):
        await ext.ensure_collection(other, 2)  # the customer's own collections
    f = VectorFactory(s, "m1", 2, lambda d: ext)
    ctx = TenantContext(tenant_id=A, data_source=ds)
    await (await f.for_tenant(ctx, EmbeddingSpec("o", "m2", 3))).upsert([_chunk(A, uuid4(), 3)])
    got = await f.for_tenant_all(ctx)
    assert [k for k, _ in got] == ["m1__2", "m2__3"]
    for _, v in got:  # offboarding-style sweep drops only ours
        await v.delete_all()
    left = await ext.list_collections("")
    assert {"customer_orders", "mine_backup", "mine__junk", "mine__x__y"} <= set(left)
    assert "mine__m2__3" in left  # never dropped on a customer's server, only emptied
    assert [await v.count() for _, v in got] == [0, 0]


async def test_document_delete_sweeps_every_model_collection() -> None:
    s = MemoryVectorStore()
    f = VectorFactory(s, "m1", 2, lambda ds: s)
    ctx_a, ctx_b = TenantContext(tenant_id=A), TenantContext(tenant_id=B)
    d1, d2, db = uuid4(), uuid4(), uuid4()
    for spec, dims in ((None, 2), (EmbeddingSpec("o", "m2", 3), 3)):
        va = await f.for_tenant(ctx_a, spec)
        await va.upsert([_chunk(A, d1, dims), _chunk(A, d2, dims)])
        vb = await f.for_tenant(ctx_b, spec)
        await vb.upsert([_chunk(B, db, dims)])
    for _, v in await f.for_tenant_all(ctx_a):
        await v.delete(document_id=d1)
    for _, v in await f.for_tenant_all(ctx_a):
        assert await v.count() == 1
    for _, v in await f.for_tenant_all(ctx_b):
        assert await v.count() == 1
