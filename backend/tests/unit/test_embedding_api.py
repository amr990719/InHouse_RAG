import asyncio
from uuid import UUID

from app.domain.models import EmbeddingSpec
from tests.unit.test_billing import company
from tests.unit.test_library_chat import ctx  # noqa: F401  (fixture)
from tests.unit.test_roles import _up, world  # noqa: F401  (fixture)

API = "/api/v1"


def test_embedding_roles_and_reindex(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    url = f"{API}/orgs/{org}/embedding"
    assert client.get(url, headers=h["m"]).status_code == 403
    assert client.get(url, headers=h["f"]).status_code == 404
    assert client.put(url, headers=h["m"], json={"key": "x"}).status_code == 403
    assert client.put(url, headers=h["f"], json={"key": "x"}).status_code == 404
    assert client.put(url, headers=h["a"], json={"key": "nope"}).status_code == 422
    body = client.get(url, headers=h["a"]).json()
    assert body["current"] == body["default"] == body["options"][0]["key"]
    other = {"provider": "fake", "model": "m2", "dimensions": 8}
    c.embedding_registry.specs.append(EmbeddingSpec(**other))
    assert client.put(url, headers=h["a"], json={"key": "m2__8"}).status_code == 204
    assert client.get(url, headers=h["a"]).json()["current"] == "m2__8"
    assert any(e.action == "tenant.embedding_set" for e in asyncio.run(c.audit.recent(UUID(org))))

    # a second company with a document is untouched by this company's reindex
    org2 = str(company(c, "z@other.io", "Other"))
    assert _up(client, h["a"], g["id"]).status_code in (200, 201, 202)
    run_worker()
    r = client.post(f"{API}/orgs/{org}/reindex", headers=h["a"])
    assert r.status_code == 202 and r.json()["queued"] == 1
    assert client.post(f"{API}/orgs/{org}/reindex", headers=h["m"]).status_code == 403
    assert asyncio.run(c.document_service.requeue_tenant(UUID(org2))) == 0


def test_specs_and_parse() -> None:
    from uuid import uuid4

    from app.core.config import Settings
    from app.domain.models import parse_tenant_collection, tenant_collection

    s = Settings(
        _env_file=None,  # the code defaults, not the developer's .env
        embedding_catalog='[{"provider":"fake","model":"a:b","dimensions":4},'
        '{"provider":"ollama","model":"qwen3-embedding:8b","dimensions":4096}]',
    )
    assert [x.key for x in s.embedding_specs()] == ["qwen3_embedding_8b__4096", "a_b__4"]
    t = uuid4()
    assert parse_tenant_collection(tenant_collection(t, "a:b", 4)) == (t.hex, "a_b__4")
    assert parse_tenant_collection("chunks__x__4") is None


async def test_group_keys_narrow_but_delete_sweeps_all() -> None:
    from uuid import uuid4

    from app.adapters.memory.vector_store import MemoryVectorStore
    from app.adapters.tenancy.factory import VectorFactory
    from app.domain.tenancy import TenantContext
    from app.rag.retrieval import only_searched, retrieve
    from tests.unit.test_multi_retrieval import GROUP, M1, M2, A, B, Catalog, _put

    f = VectorFactory(MemoryVectorStore(), M1.model, M1.dimensions, lambda ds: None)  # type: ignore[arg-type,return-value]
    d1, d2, db = uuid4(), uuid4(), uuid4()
    await _put(f, A, M1, d1)
    await _put(f, A, M2, d2)
    await _put(f, B, M2, db)
    ta, ctxb = TenantContext(tenant_id=A), TenantContext(tenant_id=B)

    async def docs(c: TenantContext, keys: tuple[str, ...] | None) -> set[UUID]:
        hits = await retrieve("t0", catalog=Catalog(M1, M2),
                              vectors=only_searched(await f.for_tenant_all(c), keys),
                              group_id=GROUP, limit=10)  # fmt: skip
        return {h.chunk.document_id for h in hits}

    assert await docs(ta, (M1.key,)) == {d1}  # a group's own models narrow the search
    assert await docs(ta, None) == {d1, d2}
    assert await docs(ctxb, None) == {db}  # B has its own collections
    for _, v in await f.for_tenant_all(ta):  # deletes sweep every collection
        await v.delete(document_id=d2)
    assert await docs(ta, None) == {d1}


def test_delete_model_vectors(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    url = f"{API}/orgs/{org}/embedding"
    default = client.get(url, headers=h["a"]).json()["default"]
    assert _up(client, h["a"], g["id"]).status_code in (200, 201, 202)
    run_worker()
    c.embedding_registry.specs.append(EmbeddingSpec("fake", "m2", 8))
    assert client.put(url, headers=h["a"], json={"key": "m2__8"}).status_code == 204
    asyncio.run(c.groups.set_embedding_models(UUID(g["id"]), [default, "m2__8"]))
    assert _up(client, h["a"], g["id"]).status_code in (200, 201, 202)
    run_worker()
    keys = lambda: {x["key"] for x in client.get(url, headers=h["a"]).json()["collections"]}  # noqa: E731
    assert {default, "m2__8"} <= keys()
    gone = f"{url}/collections/{default}"
    assert client.delete(gone, headers=h["m"]).status_code == 403
    assert client.delete(gone, headers=h["f"]).status_code == 404
    assert client.delete(f"{url}/collections/m2__8", headers=h["a"]).status_code == 409  # in use
    assert client.delete(f"{url}/collections/nope__1", headers=h["a"]).status_code == 404
    assert client.delete(gone, headers=h["a"]).status_code == 204
    assert default not in keys() and "m2__8" in keys()
    assert any(
        e.action == "tenant.embedding_vectors_deleted"
        for e in asyncio.run(c.audit.recent(UUID(org)))
    )


def test_group_models_add_remove_and_chat_gate(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    c.embedding_registry.specs.append(EmbeddingSpec("fake", "m2", 8))
    gm = f"{API}/groups/{g['id']}/embeddings"
    default = c.embedding_registry.default.key
    body = client.get(gm, headers=h["m"]).json()
    assert [m["key"] for m in body["models"]] == [default] and body["can_chat"] is True
    assert "m2__8" in [x["key"] for x in body["available"]]
    assert _up(client, h["a"], g["id"]).status_code in (200, 201, 202)
    assert client.get(gm, headers=h["m"]).json()["models"][0]["status"] == "building"
    run_worker()
    m0 = client.get(gm, headers=h["m"]).json()["models"][0]
    assert (m0["status"], m0["indexed"], m0["total"]) == ("ready", 1, 1)
    # roles and validation
    assert client.post(gm, headers=h["m"], json={"key": "m2__8"}).status_code == 403
    assert client.post(gm, headers=h["f"], json={"key": "m2__8"}).status_code == 404
    assert client.post(gm, headers=h["a"], json={"key": "nope__1"}).status_code == 422
    assert client.post(gm, headers=h["a"], json={"key": default}).status_code == 409
    # add a second model later: only that copy is built, the first stays searchable
    assert client.post(gm, headers=h["a"], json={"key": "m2__8"}).json() == {"queued": 1}
    states = {m["key"]: m for m in client.get(gm, headers=h["m"]).json()["models"]}
    assert states[default]["status"] == "ready" and states["m2__8"]["status"] == "building"
    run_worker()
    states = {m["key"]: m for m in client.get(gm, headers=h["m"]).json()["models"]}
    assert states["m2__8"]["status"] == "ready" and states["m2__8"]["indexed"] == 1
    cols = {
        x["key"]: x["points"]
        for x in client.get(f"{API}/orgs/{org}/embedding", headers=h["a"]).json()["collections"]
    }
    assert cols[default] > 0 and cols["m2__8"] > 0
    # remove one: its vectors for this group go, the other stays; the last cannot be removed
    assert client.delete(f"{gm}/{default}", headers=h["m"]).status_code == 403
    assert client.delete(f"{gm}/{default}", headers=h["a"]).status_code == 204
    cols = {
        x["key"]: x["points"]
        for x in client.get(f"{API}/orgs/{org}/embedding", headers=h["a"]).json()["collections"]
    }
    assert cols[default] == 0 and cols["m2__8"] > 0
    assert client.delete(f"{gm}/m2__8", headers=h["a"]).status_code == 409
    # a new group picks its own models at creation
    r = client.post(
        f"{API}/groups", headers=h["a"], json={"name": "two", "embedding_models": ["m2__8"]}
    )
    gm2 = f"{API}/groups/{r.json()['id']}/embeddings"
    assert [m["key"] for m in client.get(gm2, headers=h["a"]).json()["models"]] == ["m2__8"]
    bad = client.post(
        f"{API}/groups", headers=h["a"], json={"name": "x", "embedding_models": ["nope__1"]}
    )
    assert bad.status_code == 422


def test_backfill_records_models_of_old_groups(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    assert _up(client, h["a"], g["id"]).status_code in (200, 201, 202)
    run_worker()
    gid = UUID(g["id"])
    c.doc_embeddings.db.doc_embeddings.clear()  # type: ignore[attr-defined]  # as before this feature
    c.groups.db.groups[gid] = c.groups.db.groups[gid].model_copy(update={"embedding_models": None})  # type: ignore[attr-defined]
    assert asyncio.run(c.group_embeddings.backfill(UUID(org))) == (1, 1)
    m = client.get(f"{API}/groups/{g['id']}/embeddings", headers=h["m"]).json()["models"][0]
    assert (m["status"], m["indexed"], m["total"]) == ("ready", 1, 1)
    assert asyncio.run(c.group_embeddings.backfill(UUID(org))) == (0, 1)  # repeating is harmless
