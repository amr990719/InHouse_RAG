import asyncio
import socket
from uuid import uuid4

import pytest

from app.adapters.agents import embeddings as emb
from app.adapters.memory.vector_store import MemoryVectorStore
from app.adapters.tenancy.factory import VectorFactory
from app.domain.models import EmbeddingSpec, tenant_collection, utcnow
from app.domain.tenancy import DataSource, TenantContext
from tests.unit.test_company_embeddings import FAKE, SECRET, _add, _open
from tests.unit.test_library_chat import ctx  # noqa: F401  (fixture)
from tests.unit.test_roles import world  # noqa: F401  (fixture)
from tests.unit.test_vector_sweep import _chunk

API = "/api/v1"
A, B = uuid4(), uuid4()


def test_custom_endpoint_is_always_pinned_even_with_an_uppercase_scheme(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[str] = []
    real = emb.pinned_clients
    monkeypatch.setattr(
        emb, "pinned_clients", lambda env="production": calls.append(env) or real(env)
    )
    e = emb.build_company_embeddings("custom", "m", "k", "HTTPS://llm.example.org/v1")
    assert calls == ["production"]
    # the name resolves to a private address at connect time: refused, nothing is sent
    seen: list[str] = []

    def private(host, port, *a, **k):  # type: ignore[no-untyped-def]
        seen.append(host)
        return [(2, 1, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr(socket, "getaddrinfo", private)
    with pytest.raises(Exception):  # noqa: B017  (the client wraps the guard's error)
        asyncio.run(e.aembed_query("x"))
    assert seen == ["llm.example.org"]


def test_slug_is_ascii_and_stable() -> None:
    assert EmbeddingSpec("", "qwen3-embedding:8b", 4096).key == "qwen3_embedding_8b__4096"
    assert EmbeddingSpec("", "Text--Embed 3", 8).key == "text_embed_3__8"
    assert EmbeddingSpec("", "é模型", 8).key == "__8"  # empty slug: the service refuses it
    assert tenant_collection(A, "qwen3-embedding:8b", 4096).endswith("__qwen3_embedding_8b__4096")


async def test_external_sweeps_never_drop_or_touch_foreign_points() -> None:
    s, ext = MemoryVectorStore(), MemoryVectorStore()
    ds = DataSource(uuid4(), "qdrant", "mine", 2, utcnow())
    f = VectorFactory(s, "m1", 2, lambda d: ext)
    tctx = TenantContext(tenant_id=A, data_source=ds)
    await ext.ensure_collection("mine__zz__3", 3)  # a decoy shaped like ours
    foreign = _chunk(B, uuid4(), 3)
    await ext.upsert("mine__zz__3", [foreign])
    mine = await f.for_tenant(tctx, EmbeddingSpec("o", "yy", 3))
    doc = uuid4()
    chunk = _chunk(A, doc, 3)
    await mine.upsert([chunk])
    for sweep in (
        lambda v: v.delete(document_id=doc),
        lambda v: v.delete(group_id=chunk.group_id),
        lambda v: v.delete_all(),
    ):
        for _, v in await f.for_tenant_all(tctx):
            await sweep(v)
        assert "mine__zz__3" in await ext.list_collections("")
        assert list(ext.points["mine__zz__3"]) == [foreign.chunk_id]
    assert "mine__yy__3" in await ext.list_collections("") and "mine" in ext.points


async def test_dropped_collection_is_recreated_once() -> None:
    s, ext = MemoryVectorStore(), MemoryVectorStore()
    ds = DataSource(uuid4(), "qdrant", "mine", 2, utcnow())
    f = VectorFactory(s, "m1", 2, lambda d: ext)
    for tctx, store in (
        (TenantContext(tenant_id=A), s),
        (TenantContext(tenant_id=A, data_source=ds), ext),
    ):
        v = await f.for_tenant(tctx)
        for name in await store.list_collections(""):
            await store.drop_collection(name)  # another pod dropped it
        await v.upsert([_chunk(A, uuid4())])
        await store.drop_collection(next(iter(store.points)))
        assert await v.search([1.0, 1.0], limit=3) == []


def test_slug_dup_cap_validation_and_failclosed(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, _, _, _ = world
    _open(c, org)
    built: list[str] = []
    real = c.embedding_models._build
    c.embedding_models._build = lambda *a: built.append(a[1]) or real(*a)
    assert _add(client, h["a"], org, {**FAKE, "model": "é模型"}).status_code == 422
    assert _add(client, h["a"], org, FAKE).status_code == 201
    assert _add(client, h["a"], org, {**FAKE, "model": "ACME embed 12"}).status_code == 409
    assert built == ["acme-embed-12"]  # the duplicate never reached the provider
    for i in range(9):
        assert _add(client, h["a"], org, {**FAKE, "model": f"m{i}"}).status_code == 201
    assert _add(client, h["a"], org, {**FAKE, "model": "one-more"}).status_code == 409
    # input caps
    assert _add(client, h["a"], org, {**FAKE, "model": "x" * 121}).status_code == 422
    assert _add(client, h["a"], org, {**FAKE, "api_key": "k" * 401}).status_code == 422
    # a validation error never echoes the request body
    r = client.post(f"{API}/orgs/{org}/embedding/models", headers=h["a"],
                    json={"provider": "openai", "api_key": SECRET})  # fmt: skip
    assert r.status_code == 422 and SECRET not in r.text and "input" not in r.text
    assert r.json()["detail"][0]["loc"][-1] == "model"

    # unknown organization: the consent is still required, never skipped
    async def gone(_):  # type: ignore[no-untyped-def]
        return None

    c.orgs.get = gone  # type: ignore[method-assign]
    assert _add(client, h["a"], org, {**FAKE, "model": "zzz", "consent": False}).status_code == 422
