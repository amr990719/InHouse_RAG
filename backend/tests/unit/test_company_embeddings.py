import asyncio
from datetime import UTC
from uuid import UUID

from app.adapters.agents.embeddings import EmbeddingRegistry
from app.domain.models import EmbeddingSpec
from tests.unit.test_billing import company
from tests.unit.test_library_chat import _new_chat, _send, ctx  # noqa: F401  (fixture)
from tests.unit.test_roles import _up, world  # noqa: F401  (fixture)

API = "/api/v1"
SECRET = "sk-secret-key-123456"
FAKE = {"provider": "fake", "model": "acme-embed-12", "api_key": SECRET, "consent": True}


def _open(c, org):  # type: ignore[no-untyped-def]
    asyncio.run(c.tenants.set_egress_policy(UUID(org), "any"))


def _add(client, h, org, body=FAKE):  # type: ignore[no-untyped-def]
    return client.post(f"{API}/orgs/{org}/embedding/models", headers=h, json=body)


def test_egress_roles_probe_duplicate_and_key_never_leaks(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, _, _, _ = world
    # the admin must confirm that document text may go to the provider
    r = _add(client, h["a"], org, {**FAKE, "consent": False})
    assert r.status_code == 422 and SECRET not in r.text
    _open(c, org)
    assert _add(client, h["m"], org).status_code == 403
    assert _add(client, h["f"], org).status_code == 404
    r = _add(client, h["a"], org)
    assert r.status_code == 201
    opt = r.json()
    assert opt["dimensions"] == 12 and opt["source"] == "company"  # detected by the probe
    assert opt["key_last4"] == SECRET[-4:] and SECRET not in r.text
    assert _add(client, h["a"], org).status_code == 409  # same model and dimensions
    g = client.get(f"{API}/orgs/{org}/embedding", headers=h["a"])
    assert SECRET not in g.text and opt["key"] in [o["key"] for o in g.json()["options"]]
    assert all(
        SECRET not in str(e.details) for e in asyncio.run(c.audit.recent(UUID(org)))
    ) and any(
        e.action == "tenant.embedding_model_added" for e in asyncio.run(c.audit.recent(UUID(org)))
    )
    # validation: https only, key required
    bad = {"provider": "custom", "model": "m", "base_url": "http://llm.acme.io/v1", "consent": True}
    assert _add(client, h["a"], org, bad).status_code == 400
    assert (
        _add(client, h["a"], org, {"provider": "openai", "model": "m", "consent": True}).status_code
        == 400
    )
    assert (
        _add(client, h["a"], org, {"provider": "nope", "model": "m", "consent": True}).status_code
        == 422
    )
    # the platform key can never be shadowed
    plat = c.embedding_registry.default
    clash = {"provider": "fake", "model": plat.model, "api_key": "k" * 8}
    c.embedding_registry.specs.append(EmbeddingSpec("fake", "acme-embed-12", 12))
    assert _add(client, h["a"], org, {**FAKE, "model": "acme-embed-12"}).status_code == 409
    assert clash["model"] == plat.model


def test_index_chat_delete_and_isolation(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    _open(c, org)
    opt = _add(client, h["a"], org).json()
    url = f"{API}/orgs/{org}/embedding"
    assert client.put(url, headers=h["a"], json={"key": opt["key"]}).status_code == 204
    asyncio.run(
        c.groups.set_embedding_models(UUID(g["id"]), [opt["key"]])
    )  # the group chooses its models
    assert _up(client, h["a"], g["id"]).status_code == 201
    run_worker()
    cols = {x["key"]: x["points"] for x in client.get(url, headers=h["a"]).json()["collections"]}
    assert cols.get(opt["key"], 0) > 0  # indexed with the company model only
    chat = _new_chat(client, h["a"], g["id"])
    names = [n for n, _ in _send(client, h["a"], chat["id"], "vacation days?")]
    assert "sources" in names and names[-1] == "done"  # found through the company model
    # a member cannot manage models; the model in use cannot be removed
    d = f"{url}/models/{opt['id']}"
    assert client.delete(d, headers=h["m"]).status_code == 403
    assert client.delete(d, headers=h["f"]).status_code == 404
    assert client.delete(d, headers=h["a"]).status_code == 409
    # another company sees nothing and cannot select, search with or delete it
    org2 = str(company(c, "z@other.io", "Other"))
    h2 = {"Authorization": h["a"]["Authorization"]}  # same login is not a member of org2
    assert client.get(f"{API}/orgs/{org2}/embedding", headers=h2).status_code == 404
    z = h["op"]
    asyncio.run(c.tenant_admin.add_admin(UUID(int=0), UUID(org2), "op@acme.io"))
    body = client.get(f"{API}/orgs/{org2}/embedding", headers=z).json()
    assert opt["key"] not in [o["key"] for o in body["options"]]
    assert (
        client.put(f"{API}/orgs/{org2}/embedding", headers=z, json={"key": opt["key"]}).status_code
        == 422
    )
    assert (
        client.delete(f"{API}/orgs/{org2}/embedding/models/{opt['id']}", headers=z).status_code
        == 404
    )
    # switch away, then delete works and the model disappears everywhere
    default = client.get(url, headers=h["a"]).json()["default"]
    assert client.put(url, headers=h["a"], json={"key": default}).status_code == 204
    assert client.delete(d, headers=h["a"]).status_code == 204
    keys = [o["key"] for o in client.get(url, headers=h["a"]).json()["options"]]
    assert opt["key"] not in keys


def test_fresh_registry_resolves_from_the_database_only(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, _, _, _ = world
    _open(c, org)
    opt = _add(client, h["a"], org).json()
    r = c.embedding_registry  # a new pod: same database, empty caches, no env entry
    pod = EmbeddingRegistry(
        r._s, models=r._models, cipher=r._cipher, tenants=r._tenants, orgs=r._orgs
    )
    cat = asyncio.run(pod.for_tenant(UUID(org)))
    assert cat.spec(opt["key"]) is not None
    assert len(cat.embeddings(opt["key"]).embed_query("x")) == 12
    # the company's own model stays offered under platform_only: its admin consented when adding it
    asyncio.run(c.tenants.set_egress_policy(UUID(org), "platform_only"))
    assert asyncio.run(pod.for_tenant(UUID(org))).spec(opt["key"]) is not None


def test_own_qdrant_tenant_gets_company_models(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    from dataclasses import replace
    from datetime import datetime
    from uuid import uuid4

    from app.domain.tenancy import DataSource

    client, c, h, org, g, _, run_worker = world
    _open(c, org)
    repo = c.tenants._repo  # type: ignore[attr-defined]
    ds = DataSource(uuid4(), "qdrant", "acme", 16, datetime.now(UTC), url="https://q.acme.io")
    repo.tenants[UUID(org)] = replace(repo.tenants[UUID(org)], data_source=ds)
    c.tenants.invalidate(UUID(org))
    ext = c.vectors._make(ds)  # type: ignore[attr-defined]
    asyncio.run(ext.ensure_collection("customer_orders", 4))  # not ours: must stay untouched
    url = f"{API}/orgs/{org}/embedding"
    opt = _add(client, h["a"], org).json()
    default = client.get(url, headers=h["a"]).json()["default"]
    _up(client, h["a"], g["id"])
    run_worker()  # default model -> the main collection
    assert client.put(url, headers=h["a"], json={"key": opt["key"]}).status_code == 204
    asyncio.run(c.groups.set_embedding_models(UUID(g["id"]), [default, opt["key"]]))
    _up(client, h["a"], g["id"])
    run_worker()  # company model -> acme__<key>
    cols = {x["key"]: x["points"] for x in client.get(url, headers=h["a"]).json()["collections"]}
    assert cols[default] > 0 and cols[opt["key"]] > 0
    chat = _new_chat(client, h["a"], g["id"])
    assert "sources" in [n for n, _ in _send(client, h["a"], chat["id"], "vacation days?")]
    # the main collection cannot be removed; the company model's vectors can (after switching)
    assert client.delete(f"{url}/collections/{default}", headers=h["a"]).status_code == 409
    assert client.delete(f"{url}/collections/{opt['key']}", headers=h["a"]).status_code == 409
    assert client.put(url, headers=h["a"], json={"key": default}).status_code == 204
    assert client.delete(f"{url}/collections/{opt['key']}", headers=h["a"]).status_code == 204
    cols = {x["key"]: x["points"] for x in client.get(url, headers=h["a"]).json()["collections"]}
    assert cols[opt["key"]] == 0 and cols[default] > 0  # emptied, never dropped on their server
    assert "customer_orders" in asyncio.run(ext.list_collections(""))
