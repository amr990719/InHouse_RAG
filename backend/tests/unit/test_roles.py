"""Role matrix: admin (operator-made) vs member (normal user) vs a user of another workspace."""

import asyncio
import socket
from uuid import UUID

import pytest

from tests.unit.test_billing import company, make
from tests.unit.test_library_chat import ctx  # noqa: F401  (fixture: client, container, login, worker)

API = "/api/v1"
ENDPOINT = {"kind": "custom_endpoint", "model": "m", "api_key": "k" * 12,
            "base_url": "https://llm.acme.io/v1"}  # fmt: skip


@pytest.fixture
def world(ctx, monkeypatch):  # type: ignore[no-untyped-def]  # noqa: F811
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))]
    )
    client, c, login, run_worker = ctx
    h = {n: login(f"{n}@acme.io") for n in ("a", "b", "m", "f", "op")}
    for hh in h.values():
        client.get(f"{API}/me", headers=hh)  # creates the user row, like the first request does
    org = str(company(c, "a@acme.io"))
    asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), "op@acme.io"))
    # the operator adds a second admin; admin A adds the normal user
    uid = lambda n: UUID(client.get(f"{API}/me", headers=h[n]).json()["id"])  # noqa: E731
    assert client.post(f"{API}/admin/tenants/{org}/admins", headers=h["op"],
                       json={"email": "b@acme.io"}).status_code == 201  # fmt: skip
    assert client.post(f"{API}/orgs/{org}/members", headers=h["a"],
                       json={"email": "m@acme.io"}).status_code == 201  # fmt: skip
    open_to_all = {"name": "HR", "visibility": "company"}
    doc_group = client.post(f"{API}/groups", headers=h["a"], json=open_to_all).json()
    return client, c, h, org, doc_group, uid, run_worker


def _up(client, h, gid):  # type: ignore[no-untyped-def]
    return client.post(
        f"{API}/groups/{gid}/documents",
        files={"file": ("n.txt", b"Vacation policy: 30 days.", "text/plain")},
        headers=h,
    )


def test_documents_and_folders_matrix(world) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, g, _, run_worker = world
    gid = g["id"]
    for who, code in (("m", 403), ("f", 404)):
        assert _up(client, h[who], gid).status_code == code
        assert (
            client.patch(f"{API}/groups/{gid}", headers=h[who], json={"name": "x"}).status_code
            == code
        )
        assert client.delete(f"{API}/groups/{gid}", headers=h[who]).status_code == code
    for wanted in ("company", "restricted"):  # members only make folders of their own
        body = {"name": "x", "visibility": wanted}
        assert client.post(f"{API}/groups", headers=h["m"], json=body).status_code == 403
    assert (
        client.post(f"{API}/groups", headers=h["f"], json={"name": "x", "org_id": org}).status_code
        == 404
    )
    doc = _up(client, h["b"], gid)  # the second admin writes too
    assert doc.status_code == 201
    run_worker()
    for who, code in (("m", 403), ("f", 404)):
        assert (
            client.delete(f"{API}/documents/{doc.json()['id']}", headers=h[who]).status_code == code
        )
    # read: every member sees a folder that is open to the company; the foreign user does not
    for who in ("a", "b", "m"):
        assert client.get(f"{API}/groups/{gid}/documents", headers=h[who]).status_code == 200
        assert gid in [x["id"] for x in client.get(f"{API}/groups", headers=h[who]).json()]
    assert client.get(f"{API}/groups/{gid}/documents", headers=h["f"]).status_code == 404
    assert gid not in [x["id"] for x in client.get(f"{API}/groups", headers=h["f"]).json()]
    assert (
        client.patch(f"{API}/groups/{gid}", headers=h["a"], json={"name": "R"}).status_code == 200
    )
    assert client.delete(f"{API}/documents/{doc.json()['id']}", headers=h["a"]).status_code == 204
    assert client.delete(f"{API}/groups/{gid}", headers=h["a"]).status_code == 204
    # the removed folder-access routes are gone
    assert client.get(f"{API}/groups/{gid}/access", headers=h["a"]).status_code in (404, 405)


def test_chats_are_private_but_documents_are_shared(world) -> None:  # type: ignore[no-untyped-def]
    client, _, h, _, g, _, run_worker = world
    gid = g["id"]
    assert _up(client, h["a"], gid).status_code == 201
    run_worker()
    chat = client.post(f"{API}/groups/{gid}/chats", json={}, headers=h["m"]).json()
    ask = lambda who, cid: client.post(  # noqa: E731
        f"{API}/chats/{cid}/messages", json={"message": "vacation?"}, headers=h[who]
    )
    assert ask("m", chat["id"]).status_code == 200  # member queries the shared documents
    r = client.post(f"{API}/groups/{gid}/chats", json={}, headers=h["b"])  # admins do not chat
    assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_no_chat"
    assert client.get(f"{API}/groups/{gid}/chats", headers=h["b"]).json() == []
    for who in ("b", "f"):  # not even an admin reads, writes or stops someone else's chat
        assert client.get(f"{API}/chats/{chat['id']}", headers=h[who]).status_code == 404
        assert client.post(f"{API}/chats/{chat['id']}/stop", headers=h[who]).status_code == 404
        assert ask(who, chat["id"]).status_code == 404
        assert client.delete(f"{API}/chats/{chat['id']}", headers=h[who]).status_code == 404
    assert client.get(f"{API}/chats/{chat['id']}", headers=h["m"]).status_code == 200
    assert client.post(f"{API}/groups/{gid}/chats", json={}, headers=h["f"]).status_code == 404


def test_agents_matrix(world) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, _, _, _ = world
    org_agent = {**ENDPOINT, "org_id": org}
    assert client.post(f"{API}/agents", headers=h["m"], json=org_agent).status_code == 403
    assert client.post(f"{API}/agents", headers=h["m"], json=ENDPOINT).status_code == 403
    assert client.post(f"{API}/agents", headers=h["f"], json=org_agent).status_code == 404
    byok = {"kind": "byok", "provider": "openai", "model": "m", "api_key": "k" * 12}
    assert client.post(f"{API}/agents", headers=h["a"], json=byok).status_code == 403  # no personal
    shared = {**byok, "org_id": org}  # an external key shared with the company: consent needed
    r = client.post(f"{API}/agents", headers=h["a"], json=shared)
    assert r.status_code == 400 and "Confirm" in r.json()["detail"]
    assert (
        client.post(f"{API}/agents", headers=h["a"], json={**shared, "consent": True}).status_code
        == 201
    )
    made = client.post(f"{API}/agents", headers=h["a"], json=org_agent)
    assert made.status_code == 201, made.text
    aid = made.json()["id"]
    listed = lambda who: {x["id"] for x in client.get(f"{API}/agents", headers=h[who]).json()}  # noqa: E731
    assert aid in listed("m") and aid in listed("b") and aid not in listed("f")
    assert (
        client.patch(f"{API}/agents/{aid}", headers=h["m"], json={"is_default": True}).status_code
        == 403
    )
    assert client.delete(f"{API}/agents/{aid}", headers=h["m"]).status_code == 403
    assert client.delete(f"{API}/agents/{aid}", headers=h["f"]).status_code == 404
    assert (
        client.patch(f"{API}/agents/{aid}", headers=h["b"], json={"api_key": "z" * 12}).status_code
        == 200
    )
    # self-signup users keep their own BYOK in their own workspace, as admin
    assert client.post(f"{API}/agents", headers=h["f"], json=byok).status_code == 201
    assert client.delete(f"{API}/agents/{aid}", headers=h["b"]).status_code == 204


def test_settings_billing_and_data_source_are_admin_only(world) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, _, _, _ = world
    o = f"{API}/orgs/{org}"
    routes = [
        ("get", f"{o}/settings", None), ("put", f"{o}/default-agent", {"agent_id": None}),
        ("put", f"{o}/egress-policy", {"policy": "any"}), ("get", f"{o}/plan", None),
        ("get", f"{o}/payments", None), ("get", f"{o}/subscription-requests", None),
        ("get", f"{o}/data-source", None), ("put", f"{o}/data-source", {"url": "http://localhost:6333"}),
        ("post", f"{o}/data-source/test", None), ("delete", f"{o}/data-source", None),
        ("get", f"{o}/members", None),
    ]  # fmt: skip
    for method, url, body in routes:
        kw = {"json": body} if body is not None else {}
        assert getattr(client, method)(url, headers=h["m"], **kw).status_code == 403, url
        assert getattr(client, method)(url, headers=h["f"], **kw).status_code == 404, url
    for url in (f"{o}/settings", f"{o}/plan", f"{o}/members"):
        assert client.get(url, headers=h["a"]).status_code == 200, url
    assert (
        client.put(f"{o}/egress-policy", headers=h["b"], json={"policy": "any"}).status_code == 200
    )


def test_member_management_and_operator_only_admins(world) -> None:  # type: ignore[no-untyped-def]
    client, c, h, org, _, uid, _ = world
    o, op = f"{API}/orgs/{org}", h["op"]
    # company admins cannot grant admin, by any route
    for who in ("a", "b"):
        r = client.post(
            f"{o}/members", headers=h[who], json={"email": "f@acme.io", "role": "admin"}
        )
        assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_role_operator_only"
    assert (
        client.patch(f"{o}/members/{uid('m')}", headers=h["a"], json={"role": "admin"}).status_code
        == 405
    )
    # nor remove an admin
    r = client.delete(f"{o}/members/{uid('b')}", headers=h["a"])
    assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_role_operator_only"
    # members and foreign users cannot manage members
    for who, code in (("m", 403), ("f", 404)):
        assert (
            client.post(f"{o}/members", headers=h[who], json={"email": "x@x.io"}).status_code
            == code
        )
        assert client.delete(f"{o}/members/{uid('m')}", headers=h[who]).status_code == code
    # adding an existing admin as a normal user never demotes them
    r = client.post(f"{o}/members", headers=h["a"], json={"email": "b@acme.io"})
    assert r.json()["role"] == "admin"
    assert asyncio.run(c.orgs.role(UUID(org), uid("b"))).value == "admin"  # type: ignore[union-attr]
    # operator routes: only operators; admin of the company is not enough
    admins = f"{API}/admin/tenants/{org}/admins"
    assert (
        client.post(admins, headers=h["a"], json={"email": "n@x.io"}).status_code == 404
    )  # hidden from non-operators
    assert client.delete(f"{admins}/{uid('b')}", headers=h["a"]).status_code == 404
    # invite for an unknown email, audited
    r = client.post(admins, headers=op, json={"email": "new@acme.io"})
    assert r.status_code == 201 and r.json()["role"] == "admin"
    assert client.delete(f"{admins}/{uid('m')}", headers=op).status_code == 404  # not an admin
    assert client.delete(f"{admins}/{r.json()['user_id']}", headers=op).status_code == 204
    assert client.delete(f"{admins}/{uid('b')}", headers=op).status_code == 204
    assert client.delete(f"{admins}/{uid('a')}", headers=op).status_code == 409  # the last admin
    actions = [e["action"] for e in client.get(f"{API}/admin/audit", headers=op).json()]
    assert actions.count("tenant.admin_add") == 2 and actions.count("tenant.admin_remove") == 2
    assert client.delete(f"{o}/members/{uid('m')}", headers=h["a"]).status_code == 204


def test_me_and_orgs_expose_role_and_can_write(world) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, _, _, _ = world
    for who, role in (("a", "admin"), ("b", "admin"), ("m", "member")):
        me = client.get(f"{API}/me", headers=h[who]).json()
        assert (me["role"], me["can_write"], me["workspace_id"]) == (role, role == "admin", org)
        mine = next(x for x in client.get(f"{API}/orgs", headers=h[who]).json() if x["id"] == org)
        assert (mine["role"], mine["can_write"]) == (role, role == "admin")
    me = client.get(f"{API}/me", headers=h["f"]).json()  # self-signup: admin of their own workspace
    assert me["role"] == "admin" and me["can_write"] and me["workspace_id"] == me["id"]


def test_members_use_seats() -> None:
    client, c, login = make(enforce=True)
    try:
        h, _ = login("a@acme.io")
        login("m@acme.io")
        org = company(c, "a@acme.io")  # one seat: the admin
        r = client.post(f"{API}/orgs/{org}/members", headers=h, json={"email": "m@acme.io"})
        assert r.status_code == 402
    finally:
        app_state_reset()


def app_state_reset() -> None:
    from app.main import app

    app.state.container = None
