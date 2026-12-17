"""Gap-filling unit tests: embedding catalog, collection names, RRF, embedding API, provisioning,
sign-up flag and the SSRF guard."""

import asyncio
import json
from uuid import UUID, uuid4

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings

from app.adapters.agents.embeddings import EmbeddingRegistry
from app.core import net_guard
from app.core.config import Settings, get_settings
from app.domain.models import (
    ChunkRecord,
    EmbeddingSpec,
    ScoredChunk,
    parse_tenant_collection,
    tenant_collection,
)
from app.rag import retrieval
from app.rag.retrieval import retrieve
from tests.unit.test_library_chat import ctx  # noqa: F401  (fixture)
from tests.unit.test_provisioning import _op
from tests.unit.test_provisioning import ctx as prov_ctx  # noqa: F401  (fixture)
from tests.unit.test_roles import _up, world  # noqa: F401  (fixture)

API = "/api/v1"


# (1) upload handler, unknown embedding model
def test_upload_retries_for_unknown_model(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    asyncio.run(c.groups.set_embedding_models(UUID(g["id"]), ["ghost__9"]))
    r = _up(client, h["a"], g["id"])
    assert r.status_code == 201
    run_worker()
    docs = client.get(f"{API}/groups/{g['id']}/documents", headers=h["a"]).json()
    assert docs[0]["status"] == "processing"  # retried later, not failed (see test_outbox_worker)


# (2) EmbeddingRegistry and catalog parsing
def _reg() -> EmbeddingRegistry:
    return EmbeddingRegistry(Settings(embedding_provider="fake", embedding_dimensions=4))


def test_registry_unknown_key_and_default() -> None:
    reg = _reg()
    assert reg.spec("nope__1") is None
    with pytest.raises(KeyError):
        reg.embeddings("nope__1")
    assert reg.embeddings(None) is reg.embeddings(reg.default.key)  # cached, default works


def test_catalog_invalid_json_is_a_clear_error() -> None:
    with pytest.raises(ValueError, match="(?i)json|expecting"):
        Settings(embedding_catalog="{not json").embedding_specs()


def test_catalog_dedupes_with_default_first() -> None:
    s = Settings(
        embedding_provider="fake", embedding_model="a", embedding_dimensions=4,
        embedding_catalog=json.dumps([
            {"provider": "fake", "model": "b", "dimensions": 8},
            {"provider": "fake", "model": "b", "dimensions": 8},
            {"provider": "fake", "model": "a", "dimensions": 4},
        ]),
    )  # fmt: skip
    assert [x.key for x in s.embedding_specs()] == ["a__4", "b__8"]


# (3) parse_tenant_collection
T = uuid4()


@pytest.mark.parametrize(
    "name",
    [
        f"x_{T.hex}__m__4",  # wrong prefix
        f"t_{T.hex}__m",  # missing dims
        f"t_{T.hex}__m__x",  # non-numeric dims
        f"t_{T.hex.upper()}__m__4",  # uppercase hex
        f"t_{T.hex[:-1]}__m__4",  # short hex
        f"t_{T.hex}extra__m__4",  # junk after the hex
        "",
    ],
)
def test_parse_tenant_collection_rejects(name: str) -> None:
    assert parse_tenant_collection(name) is None


def test_parse_tenant_collection_round_trip_and_extra_segments() -> None:
    assert parse_tenant_collection(tenant_collection(T, "q:8b", 4096)) == (T.hex, "q_8b__4096")
    assert parse_tenant_collection(f"t_{T.hex}__a_b__7") == (T.hex, "a_b__7")
    assert parse_tenant_collection(f"t_{T.hex}__a__b__7") is None  # one strict shape


# (4) RRF merge
class _Store:
    def __init__(self, ids: list[tuple[UUID, int]], scale: float) -> None:
        self.hits = [
            ScoredChunk(
                chunk=ChunkRecord(
                    chunk_id=uuid4(), document_id=d, group_id=uuid4(), owner_id=T, text="t",
                    metadata={"chunk": n}, vector=[],
                ),
                score=scale / (i + 1),
            )
            for i, (d, n) in enumerate(ids)
        ]  # fmt: skip

    async def search(self, vector, *, group_id=None, limit=5):  # type: ignore[no-untyped-def]
        return self.hits[:limit]


class _Cat:
    default = EmbeddingSpec("fake", "m1", 2)
    other = EmbeddingSpec("fake", "m2", 2)

    def spec(self, key: str) -> EmbeddingSpec | None:
        return {self.default.key: self.default, self.other.key: self.other}.get(key)

    def embeddings(self, key: str | None) -> Embeddings:
        return DeterministicFakeEmbedding(size=2)


async def _rrf(stores: list[_Store], limit: int = 5) -> list[ScoredChunk]:
    keys = [_Cat.default.key, _Cat.other.key]
    return await retrieve(
        "q", catalog=_Cat(), vectors=list(zip(keys, stores, strict=False)),  # type: ignore[arg-type]
        limit=limit,
    )  # fmt: skip


async def test_rrf_is_rank_only_and_dedupes_keeping_best_rank() -> None:
    d1, d2 = uuid4(), uuid4()
    for scale in (1.0, 1e6):  # score scale of one model must not matter
        a = _Store([(d1, 0), (d2, 0)], 1.0)
        b = _Store([(d2, 0), (d1, 0), (d1, 1)], scale)
        got = await _rrf([a, b])
        ids = [(h.chunk.document_id, h.chunk.metadata["chunk"]) for h in got]
        assert len(ids) == len(set(ids)) == 3  # (d1,0) and (d2,0) counted once
        k = retrieval.RRF_K
        assert got[0].score == pytest.approx(1 / (k + 1) + 1 / (k + 2))  # ranks 1+2 or 2+1
        assert ids[-1] == (d1, 1)  # only found once, at rank 3


async def test_rrf_limit_and_empty() -> None:
    d = uuid4()
    store = _Store([(d, i) for i in range(6)], 1.0)
    assert len(await _rrf([store, _Store([], 1.0)], limit=3)) == 3
    assert await _rrf([_Store([], 1.0), _Store([], 1.0)]) == []
    assert await retrieve("q", catalog=_Cat(), vectors=[]) == []


# (5) GET/PUT /orgs/{id}/embedding
def test_embedding_get_counts_two_models_and_put_unindexed(world) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, h, org, g, _, run_worker = world
    url = f"{API}/orgs/{org}/embedding"
    c.embedding_registry.specs.append(EmbeddingSpec("fake", "m2", 8))
    c.embedding_registry.specs.append(EmbeddingSpec("fake", "m3", 8))
    assert _up(client, h["a"], g["id"]).status_code == 201
    run_worker()
    assert client.put(url, headers=h["a"], json={"key": "m2__8"}).status_code == 204
    asyncio.run(
        c.groups.set_embedding_models(UUID(g["id"]), [c.embedding_registry.default.key, "m2__8"])
    )
    assert _up(client, h["a"], g["id"]).status_code == 201
    run_worker()
    body = client.get(url, headers=h["a"]).json()
    pts = {x["key"]: x["points"] for x in body["collections"]}
    assert len(pts) == 2 and all(n > 0 for n in pts.values()) and "m2__8" in pts
    assert body["current"] == "m2__8"
    assert {o["key"] for o in body["options"]} >= {"m2__8", "m3__8", body["default"]}
    # a catalog key that was never indexed is accepted
    assert client.put(url, headers=h["a"], json={"key": "m3__8"}).status_code == 204
    assert client.get(url, headers=h["a"]).json()["current"] == "m3__8"


# (6) POST /admin/tenants members and seats
def _members(c, org: str):  # type: ignore[no-untyped-def]
    return {m.email: m.role for m in asyncio.run(c.orgs.members(UUID(org)))}


def test_provision_seat_check_dedupe_and_roles(prov_ctx) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client, c, login = prov_ctx
    op = _op(c, login)
    login("exists@x.io")  # an account that already exists
    base = {"name": "Acme", "owner_email": "boss@x.io", "seats": 2, "doc_packs": 1}
    url = f"{API}/admin/tenants"
    # seats < 1 + members
    r = client.post(
        url, headers=op, json={**base, "seats": 2, "member_emails": ["a@x.io", "b@x.io"]}
    )
    assert r.status_code == 422
    # duplicates and blanks collapse to one member; existing account is not invited again
    r = client.post(
        url, headers=op,
        json={**base, "member_emails": ["exists@x.io", " exists@x.io ", "", "  "]},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    assert r.json()["member_count"] == 2
    audit = client.get(f"{API}/admin/audit", headers=op).json()
    invited = [e["details"].get("invited") for e in audit if e["action"] == "tenant.create"]
    assert invited == [True]  # only the new owner was invited
    # owner email in member_emails keeps the admin role
    r = client.post(url, headers=op, json={**base, "name": "B", "member_emails": ["boss@x.io"]})
    assert r.status_code == 201, r.text
    roles = _members(c, r.json()["id"])
    assert roles["boss@x.io"].value == "admin" and len(roles) == 1


# (7) sign-up closed, sign-in and refresh still work
def test_signup_closed_keeps_sign_in_and_refresh(ctx, monkeypatch) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    client = ctx[0]
    body = {"email": "u@x.io", "password": "password123"}
    assert client.post(f"{API}/auth/sign-up", json=body).status_code == 200
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    get_settings.cache_clear()
    try:
        assert (
            client.post(f"{API}/auth/sign-up", json={**body, "email": "n@x.io"}).status_code == 403
        )
        r = client.post(f"{API}/auth/sign-in", json=body)
        assert r.status_code == 200
        r2 = client.post(f"{API}/auth/refresh", json={"refresh_token": r.json()["refresh_token"]})
        assert r2.status_code == 200 and r2.json()["access_token"]
    finally:
        get_settings.cache_clear()


# (8) net_guard
@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1/", "https://10.0.0.5/", "https://192.168.1.1/", "https://172.16.0.1/",
        "https://169.254.169.254/", "https://[::1]/", "https://[fe80::1]/", "https://[fc00::1]/",
        "https://[::ffff:10.0.0.1]/", "https://0.0.0.0/",
    ],
)  # fmt: skip
def test_net_guard_rejects_non_public_ips(url: str) -> None:
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url(url, "production")


@pytest.mark.parametrize(
    ("url", "env"),
    [
        ("http://example.com/", "production"),
        ("http://example.com/", "development"),  # http only for localhost in dev
        ("http://localhost/", "production"),
        ("https://user:pw@example.com/", "production"),
        ("https://user@example.com/", "production"),
        ("https://example.com:22/", "production"),
        ("ftp://example.com/", "production"),
    ],
)
def test_net_guard_rejects_scheme_userinfo_port(url: str, env: str) -> None:
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url(url, env)


def test_net_guard_dev_localhost_http_ok() -> None:
    net_guard.check_url("http://localhost:8080/", "development")


def test_net_guard_rebinding_hostname_and_mixed_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    def answer(*ips: str):  # type: ignore[no-untyped-def]
        return lambda h, p, *a, **k: [(2, 1, 6, "", (ip, p)) for ip in ips]

    monkeypatch.setattr(
        "socket.getaddrinfo", answer("127.0.0.1")
    )  # public-looking name -> loopback
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url("https://rebind.example.com/", "production")
    monkeypatch.setattr("socket.getaddrinfo", answer("93.184.216.34", "10.0.0.1"))  # one bad answer
    with pytest.raises(net_guard.UnsafeURLError):
        net_guard.check_url("https://mixed.example.com/", "production")
    monkeypatch.setattr("socket.getaddrinfo", answer("93.184.216.34"))
    net_guard.check_url("https://ok.example.com/", "production")


def test_net_guard_pin_revalidates_at_connect_time(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    monkeypatch.setattr(
        "socket.getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("10.0.0.1", p))]
    )
    with pytest.raises(net_guard.UnsafeURLError):  # DNS flipped after the up-front check
        net_guard._pin(httpx.Request("GET", "https://flip.example.com/"), "production")
