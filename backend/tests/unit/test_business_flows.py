"""Business flows, each one a use case driven through the HTTP API (plus the outbox worker)."""

import asyncio
import json
import socket
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app.adapters.agents import provider as provider_mod
from app.container import build_container
from app.core.config import Settings, get_settings
from app.domain.models import EmbeddingSpec
from app.main import app
from app.workers.run import build_worker

API = "/api/v1"
ANSWER = "The policy gives 30 days [1] and Fridays are remote [2]."
DOC_A = b"Vacation policy: employees get 30 days. Secret codeword: zebra-alpha."


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    monkeypatch.setattr(
        provider_mod, "make_chat_model", lambda *a, **k: FakeListChatModel(responses=[ANSWER] * 50)
    )
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))]
    )
    s = Settings(
        data_store="memory", vector_store="memory", file_storage="memory", auth_provider="memory",
        embedding_provider="fake", embedding_dimensions=16, answer_sources=True,
        inhouse_master_key=Fernet.generate_key().decode(), managed_provider="",
        enforce_plans=True, environment="development",
    )  # fmt: skip
    c = asyncio.run(build_container(s))
    app.state.container = c
    client = TestClient(app)
    worker = build_worker(c)

    def login(email: str) -> dict[str, str]:
        body = {"email": email, "password": "password123"}
        r = client.post(f"{API}/auth/sign-up", json=body)
        if r.status_code == 400:  # already created by an operator invite or earlier in the flow
            r = client.post(f"{API}/auth/sign-in", json=body)
        assert r.status_code == 200, r.text
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        client.get(f"{API}/me", headers=h)  # creates the user row
        return h

    def operator(email: str = "op@platform.io") -> dict[str, str]:
        h = login(email)
        asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), email))
        return h

    def run_worker() -> None:
        asyncio.run(worker.run_once())

    def company(op, name, admin, members=(), seats=5, activate=True) -> str:  # type: ignore[no-untyped-def]
        login(admin)
        for m in members:
            login(m)
        r = client.post(
            f"{API}/admin/tenants", headers=op,
            json={"name": name, "owner_email": admin, "seats": seats, "doc_packs": 1,
                  "activate": activate, "member_emails": list(members)},
        )  # fmt: skip
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def upload(h, gid, text=DOC_A, name="p.txt"):  # type: ignore[no-untyped-def]
        return client.post(
            f"{API}/groups/{gid}/documents", headers=h, files={"file": (name, text, "text/plain")}
        )

    def ask(h, gid, question="How many vacation days?"):  # type: ignore[no-untyped-def]
        chat = client.post(f"{API}/groups/{gid}/chats", json={}, headers=h).json()
        r = client.post(f"{API}/chats/{chat['id']}/messages", json={"message": question}, headers=h)
        assert r.status_code == 200, r.text
        events: dict[str, dict] = {}  # type: ignore[type-arg]
        name = ""
        for line in r.text.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events[name] = json.loads(line[6:])
        return chat["id"], events

    yield SimpleNamespace(
        client=client, c=c, login=login, operator=operator, run_worker=run_worker,
        company=company, upload=upload, ask=ask,
    )  # fmt: skip
    app.state.container = None


def _members(e, h, org):  # type: ignore[no-untyped-def]
    return e.client.get(f"{API}/orgs/{org}/members", headers=h)


def test_bf1_seat_limit_then_operator_raises_seats(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["u1@acme.io", "u2@acme.io"], seats=3)
    admin = env.login("admin@acme.io")
    env.login("u3@acme.io")
    add = lambda: env.client.post(  # noqa: E731
        f"{API}/orgs/{org}/members", headers=admin, json={"email": "u3@acme.io"}
    )
    r = add()
    assert r.status_code == 402 and r.json()["detail"]["limit"] == "members"
    assert "in use" in r.json()["detail"]["message"]
    r = env.client.put(f"{API}/admin/tenants/{org}/plan", headers=op, json={"seats": 4})
    assert r.status_code == 204
    assert add().status_code == 201


def test_bf2_admin_uploads_member_reads_and_chats(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["m@acme.io"])
    admin, member = env.login("admin@acme.io"), env.login("m@acme.io")
    gid = env.client.post(f"{API}/groups", headers=admin, json={"name": "HR"}).json()["id"]
    doc = env.upload(admin, gid)
    assert doc.status_code == 201
    env.run_worker()
    listed = env.client.get(f"{API}/groups/{gid}/documents", headers=member).json()
    assert [d["status"] for d in listed] == ["indexed"]
    assert gid in [g["id"] for g in env.client.get(f"{API}/groups", headers=member).json()]
    _, ev = env.ask(member, gid)
    assert ev["sources"]["sources"][0]["filename"] == "p.txt"
    assert env.upload(member, gid).status_code == 403
    r = env.client.patch(f"{API}/groups/{gid}", headers=member, json={"name": "x"})
    assert r.status_code == 403
    assert (
        env.client.delete(f"{API}/documents/{doc.json()['id']}", headers=member).status_code == 403
    )
    assert env.client.delete(f"{API}/groups/{gid}", headers=member).status_code == 403
    assert org


def test_bf3_two_companies_are_isolated(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    env.company(op, "A", "admin@a.io", ["m@a.io"])
    env.company(op, "B", "admin@b.io", ["m@b.io"])
    a_admin, b_admin, b_mem = (env.login(x) for x in ("admin@a.io", "admin@b.io", "m@b.io"))
    gid = env.client.post(f"{API}/groups", headers=a_admin, json={"name": "A"}).json()["id"]
    doc = env.upload(a_admin, gid).json()
    env.run_worker()
    chat_id, _ = env.ask(a_admin, gid)
    for h in (b_admin, b_mem):
        assert env.client.get(f"{API}/groups/{gid}/documents", headers=h).status_code == 404
        assert (
            env.client.patch(f"{API}/groups/{gid}", headers=h, json={"name": "x"}).status_code
            == 404
        )
        assert env.upload(h, gid).status_code == 404
        assert env.client.delete(f"{API}/documents/{doc['id']}", headers=h).status_code == 404
        assert env.client.get(f"{API}/chats/{chat_id}", headers=h).status_code == 404
        assert env.client.post(f"{API}/groups/{gid}/chats", json={}, headers=h).status_code == 404
        assert gid not in [g["id"] for g in env.client.get(f"{API}/groups", headers=h).json()]
    # B asks about text that only exists in A
    bg = env.client.post(f"{API}/groups", headers=b_admin, json={"name": "B"}).json()["id"]
    _, ev = env.ask(b_mem, bg, "What is the secret codeword?")
    assert ev["sources"]["sources"] == []
    assert "zebra" not in json.dumps(ev)
    for h in (b_admin, b_mem):  # not an operator
        assert env.client.get(f"{API}/admin/tenants", headers=h).status_code == 404
        assert env.client.get(f"{API}/admin/audit", headers=h).status_code == 404
        assert (
            env.client.post(f"{API}/admin/tenants/{UUID(int=1)}/suspend", headers=h).status_code
            == 404
        )


def test_bf4_chats_are_private(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["m@acme.io"])
    admin, member = env.login("admin@acme.io"), env.login("m@acme.io")
    gid = env.client.post(f"{API}/groups", headers=admin, json={"name": "HR"}).json()["id"]
    env.upload(admin, gid)
    env.run_worker()
    cid, _ = env.ask(member, gid)
    assert env.client.get(f"{API}/chats/{cid}", headers=member).status_code == 200
    assert env.client.get(f"{API}/chats/{cid}", headers=admin).status_code == 404
    assert cid not in [
        c["id"] for c in env.client.get(f"{API}/groups/{gid}/chats", headers=admin).json()
    ]
    uid = env.client.get(f"{API}/me", headers=member).json()["id"]
    r = env.client.delete(f"{API}/orgs/{org}/members/{uid}", headers=admin)
    assert r.status_code == 204, r.text
    assert env.client.get(f"{API}/chats/{cid}", headers=member).status_code == 404
    assert env.client.get(f"{API}/chats/{cid}", headers=admin).status_code == 404


def _collections(env, org):  # type: ignore[no-untyped-def]
    return {
        n: sum(1 for _ in pts.values())
        for n, pts in env.c.vector_store.points.items()
        if n.startswith(f"t_{UUID(org).hex}__")
    }


def test_bf5_embedding_switch_reindex_and_delete(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["m@acme.io"])
    admin, member = env.login("admin@acme.io"), env.login("m@acme.io")
    env.c.embedding_registry.specs.append(EmbeddingSpec(provider="fake", model="b", dimensions=8))
    url = f"{API}/orgs/{org}/embedding"
    opts = env.client.get(url, headers=admin).json()["options"]
    key_a, key_b = opts[0]["key"], "b__8"
    assert key_b in [o["key"] for o in opts]
    gid = env.client.post(f"{API}/groups", headers=admin, json={"name": "g"}).json()["id"]
    d1 = env.upload(admin, gid, DOC_A, "one.txt").json()
    env.run_worker()
    assert set(k.split("__", 1)[1] for k in _collections(env, org)) == {key_a}
    assert env.client.put(url, headers=member, json={"key": key_b}).status_code == 403
    assert env.client.post(f"{API}/orgs/{org}/reindex", headers=member).status_code == 403
    assert env.client.put(url, headers=admin, json={"key": key_b}).status_code == 204
    d2 = env.upload(admin, gid, b"Second doc: remote work is allowed on Fridays.", "two.txt").json()
    env.run_worker()
    # a company default change does not touch the group: it keeps its own models
    assert {k.split("__", 1)[1] for k in _collections(env, org)} == {key_a}
    gm = f"{API}/groups/{gid}/embeddings"
    assert env.client.post(gm, headers=member, json={"key": key_b}).status_code == 403
    assert env.client.post(gm, headers=admin, json={"key": key_b}).json() == {"queued": 2}
    env.run_worker()
    cols = _collections(env, org)
    assert {k.split("__", 1)[1] for k in cols} == {key_a, key_b}
    names = {n for n in cols}
    assert len(names) == 2 and all(cols[n] > 0 for n in names)
    _, ev = env.ask(member, gid, "vacation days and remote work?")
    assert {s["filename"] for s in ev["sources"]["sources"]} == {"one.txt", "two.txt"}
    for d in (d1, d2):
        assert env.client.delete(f"{API}/documents/{d['id']}", headers=admin).status_code == 204
    env.run_worker()
    assert all(n == 0 for n in _collections(env, org).values())


def test_bf6_billing_read_only_until_payment_then_grace(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", activate=False)
    admin = env.login("admin@acme.io")
    r = env.client.post(f"{API}/groups", headers=admin, json={"name": "g"})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "subscription_inactive"
    assert env.client.get(f"{API}/groups", headers=admin).status_code == 200  # reads still work
    now = datetime.now(UTC)
    pay = lambda n, end: env.client.post(  # noqa: E731
        f"{API}/admin/tenants/{org}/payments", headers=op,
        json={"amount_cents": 2000, "receipt_no": n,
              "period_start": (end - timedelta(days=30)).isoformat(),
              "period_end": end.isoformat()},
    )  # fmt: skip
    assert pay("R1", now + timedelta(days=30)).status_code == 201
    plan = env.client.get(f"{API}/orgs/{org}/plan", headers=admin).json()
    assert plan["status"] == "active"
    assert env.client.post(f"{API}/groups", headers=admin, json={"name": "g"}).status_code == 201
    # the paid period ended 2 days ago: past_due, full access inside the grace period
    assert pay("R2", now - timedelta(days=2)).status_code == 201
    plan = env.client.get(f"{API}/orgs/{org}/plan", headers=admin).json()
    assert plan["status"] == "past_due"
    assert env.client.post(f"{API}/groups", headers=admin, json={"name": "h"}).status_code == 201
    # ended 10 days ago (grace is 7 days): read-only
    assert pay("R3", now - timedelta(days=10)).status_code == 201
    r = env.client.post(f"{API}/groups", headers=admin, json={"name": "i"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "tenant_read_only"
    assert env.client.get(f"{API}/groups", headers=admin).status_code == 200


def test_bf7_sign_up_closed(env, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    env.company(op, "Acme", "admin@acme.io")
    monkeypatch.setenv("ALLOW_SIGNUP", "false")
    get_settings.cache_clear()
    try:
        body = {"email": "new@acme.io", "password": "password123"}
        assert env.client.post(f"{API}/auth/sign-up", json=body).status_code == 403
        r = env.client.post(
            f"{API}/auth/sign-in", json={"email": "admin@acme.io", "password": "password123"}
        )
        assert r.status_code == 200 and r.json()["access_token"]
        assert env.client.get(f"{API}/auth/config").json() == {"allow_signup": False}
    finally:
        get_settings.cache_clear()


def test_bf8_suspend_and_resume(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io")
    admin = env.login("admin@acme.io")
    gid = env.client.post(f"{API}/groups", headers=admin, json={"name": "g"}).json()["id"]
    chat = env.client.post(f"{API}/groups/{gid}/chats", json={}, headers=admin).json()
    say = lambda: env.client.post(  # noqa: E731
        f"{API}/chats/{chat['id']}/messages", json={"message": "hi"}, headers=admin
    )
    assert env.client.post(f"{API}/admin/tenants/{org}/suspend", headers=op).status_code == 204
    for r in (
        env.upload(admin, gid),
        say(),
        env.client.get(f"{API}/groups", headers=admin),
        env.client.post(f"{API}/groups", headers=admin, json={"name": "x"}),
    ):
        assert r.status_code == 403 and r.json()["detail"]["code"] == "tenant_suspended"
    assert env.client.post(f"{API}/admin/tenants/{org}/resume", headers=op).status_code == 204
    assert env.upload(admin, gid).status_code == 201
    assert say().status_code == 200


def test_bf9_admin_role_is_operator_only(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["m@acme.io"])
    admin = env.login("admin@acme.io")
    env.login("b@acme.io")
    r = env.client.post(
        f"{API}/orgs/{org}/members", headers=admin, json={"email": "b@acme.io", "role": "admin"}
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_role_operator_only"
    r = env.client.post(
        f"{API}/admin/tenants/{org}/admins", headers=op, json={"email": "b@acme.io"}
    )
    assert r.status_code == 201, r.text
    uid = lambda h: env.client.get(f"{API}/me", headers=h).json()["id"]  # noqa: E731
    b, a = uid(env.login("b@acme.io")), uid(admin)
    # a company admin cannot remove an admin
    r = env.client.delete(f"{API}/orgs/{org}/members/{b}", headers=admin)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_role_operator_only"
    assert env.client.delete(f"{API}/admin/tenants/{org}/admins/{b}", headers=op).status_code == 204
    r = env.client.delete(f"{API}/admin/tenants/{org}/admins/{a}", headers=op)
    assert r.status_code == 409  # the last admin stays


def test_bf10_org_agent_key_hidden_and_usable_by_member(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    org = env.company(op, "Acme", "admin@acme.io", ["m@acme.io"])
    admin, member = env.login("admin@acme.io"), env.login("m@acme.io")
    gid = env.client.post(f"{API}/groups", headers=admin, json={"name": "g"}).json()["id"]
    env.upload(admin, gid)
    env.run_worker()
    body = {"kind": "custom_endpoint", "model": "m", "api_key": "sk-secret-1234567890",
            "base_url": "https://llm.acme.io/v1", "org_id": org}  # fmt: skip
    r = env.client.post(f"{API}/agents", headers=admin, json=body)
    assert r.status_code == 201, r.text
    agent = r.json()
    assert "sk-secret-1234567890" not in r.text and agent["key_last4"] == "7890"
    listing = env.client.get(f"{API}/agents", headers=member)
    assert "sk-secret" not in listing.text and agent["id"] in [a["id"] for a in listing.json()]
    chat = env.client.post(f"{API}/groups/{gid}/chats", json={}, headers=member).json()
    r = env.client.post(
        f"{API}/chats/{chat['id']}/messages",
        json={"message": "vacation?", "agent_id": agent["id"]}, headers=member,
    )  # fmt: skip
    assert r.status_code == 200 and "event: token" in r.text and "event: error" not in r.text
    assert env.client.post(f"{API}/agents", headers=member, json=body).status_code == 403
    bad = {**body, "base_url": "http://llm.acme.io/v1"}
    assert env.client.post(f"{API}/agents", headers=admin, json=bad).status_code in (400, 422)


def test_bf11_offboard_removes_only_that_company(env) -> None:  # type: ignore[no-untyped-def]
    op = env.operator()
    a = env.company(op, "A", "admin@a.io")
    b = env.company(op, "B", "admin@b.io")
    ha, hb = env.login("admin@a.io"), env.login("admin@b.io")
    gids = {}
    for org, h in ((a, ha), (b, hb)):
        gids[org] = env.client.post(f"{API}/groups", headers=h, json={"name": "g"}).json()["id"]
        env.upload(h, gids[org])
    env.run_worker()
    assert _collections(env, a) and _collections(env, b)
    assert env.client.post(f"{API}/admin/tenants/{a}/offboard", headers=op).status_code == 202
    env.run_worker()
    assert _collections(env, a) == {} or all(n == 0 for n in _collections(env, a).values())
    assert not [
        n
        for n in env.c.vector_store.points
        if n.startswith(f"t_{UUID(a).hex}__") and env.c.vector_store.points[n]
    ]
    assert asyncio.run(env.c.groups.list_by_orgs([UUID(a)])) == []
    docs_b = env.client.get(f"{API}/groups/{gids[b]}/documents", headers=hb).json()
    assert [d["status"] for d in docs_b] == ["indexed"]
    assert all(n > 0 for n in _collections(env, b).values()) and _collections(env, b)
