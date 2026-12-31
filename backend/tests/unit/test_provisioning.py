import asyncio
from collections.abc import Iterator
from uuid import UUID

import pytest

from app.main import app
from tests.unit.test_billing import company, make

API = "/api/v1"


@pytest.fixture
def ctx() -> Iterator[tuple]:  # type: ignore[type-arg]
    yield make(enforce=False)
    app.state.container = None


def _op(c, login, email="op@x.io"):  # type: ignore[no-untyped-def]
    h, _ = login(email)
    asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), email))
    return h


def test_public_plans(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, _ = ctx
    r = client.get(f"{API}/plans")  # no auth
    assert r.status_code == 200
    p = r.json()
    assert (p["currency"], p["price_per_seat_cents"], p["doc_pack_size"]) == ("eur", 1500, 500)
    assert (p["price_per_doc_pack_cents"], p["storage_mb_per_doc_pack"]) == (500, 5000)
    assert p["features"] == {"allow_byo_vector_db": True, "allow_custom_llm": True}
    assert "checkout_available" not in p


def test_me_and_org_list_fields(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, uid = login("a@x.io")
    me = client.get(f"{API}/me", headers=h).json()
    assert me["is_operator"] is False and me["default_org_id"] == me["workspace_id"] == str(uid)
    asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), "a@x.io"))
    assert client.get(f"{API}/me", headers=h).json()["is_operator"] is True
    org = company(c, "a@x.io")
    me = client.get(f"{API}/me", headers=h).json()
    assert me["workspace_id"] == me["default_org_id"] == str(org)  # the company wins
    orgs = client.get(f"{API}/orgs", headers=h).json()
    assert all("kind" not in o for o in orgs)
    by = {o["id"]: o for o in orgs}
    assert by[str(uid)]["plan_id"] == "free" and by[str(uid)]["is_workspace"] is False
    assert by[str(org)]["read_only"] is True and by[str(org)]["is_workspace"] is True
    g = client.post(f"{API}/groups", headers=h, json={"name": "g"})
    assert g.status_code == 201 and g.json()["org_id"] == str(org)  # no org_id: the workspace
    g = client.post(f"{API}/groups", headers=h, json={"name": "g", "org_id": str(uid)})
    assert g.status_code == 404  # the hidden personal workspace is not a way around the company


def test_org_plan_has_used_and_limits(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, _ = login("a@x.io")
    org = str(company(c, "a@x.io"))
    p = client.get(f"{API}/orgs/{org}/plan", headers=h).json()
    assert p["code"] == "standard"
    assert (p["seats"], p["doc_packs"], p["monthly_total_cents"]) == (1, 1, 2000)
    assert p["limits"]["members"] == 1
    assert p["used"] == {"projects": 0, "documents": 0, "storage_mb": 0, "members": 1, "credits": 0}


def test_provision_existing_owner_is_idempotent_and_audited(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = _op(c, login)
    owner, _ = login("boss@acme.io")
    body = {
        "name": "Acme",
        "owner_email": "boss@acme.io",
        "seats": 5,
        "doc_packs": 2,
        "activate": True,
    }
    r1 = client.post(f"{API}/admin/tenants", headers=op, json=body)
    assert r1.status_code == 201, r1.text
    t = r1.json()
    assert (t["admin_emails"], t["seats"], t["doc_packs"], t["subscription_status"]) == (
        ["boss@acme.io"], 5, 2, "active",
    )  # fmt: skip
    assert t["member_count"] == 1 and t["document_count"] == 0
    sub = asyncio.run(c.billing.subs.get(UUID(t["id"])))
    assert sub and sub.provider == "manual"
    assert client.post(f"{API}/admin/tenants", headers=op, json=body).json()["id"] == t["id"]
    assert len(client.get(f"{API}/admin/tenants", headers=op).json()) == 1
    orgs = client.get(f"{API}/orgs", headers=owner).json()
    assert any(
        o["id"] == t["id"] and o["role"] == "admin" and o["can_write"] and not o["read_only"]
        for o in orgs
    )
    actions = [e["action"] for e in client.get(f"{API}/admin/audit", headers=op).json()]
    assert actions.count("tenant.create") == 2
    bad = client.post(f"{API}/admin/tenants", headers=op, json={**body, "seats": 0})
    assert bad.status_code == 422


def test_provision_unknown_owner_sends_invite(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = _op(c, login)
    body = {"name": "Beta", "owner_email": "new@beta.io", "seats": 1, "doc_packs": 1}
    t = client.post(f"{API}/admin/tenants", headers=op, json=body).json()
    assert t["subscription_status"] == "incomplete" and t["admin_emails"] == ["new@beta.io"]
    again = client.post(f"{API}/admin/tenants", headers=op, json=body)
    assert again.status_code == 201 and again.json()["id"] == t["id"]
    assert len(client.get(f"{API}/admin/tenants", headers=op).json()) == 1
    details = client.get(f"{API}/admin/audit", headers=op).json()
    assert any(e["details"].get("invited") is True for e in details)


def test_manual_plan_and_status(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = _op(c, login)
    login("o@x.io")
    t = client.post(
        f"{API}/admin/tenants",
        headers=op,
        json={"name": "C", "owner_email": "o@x.io", "seats": 1, "doc_packs": 1},
    ).json()
    url = f"{API}/admin/tenants/{t['id']}/plan"
    assert client.put(url, headers=op, json={}).status_code == 400
    assert client.put(url, headers=op, json={"status": "bogus"}).status_code == 422
    assert client.put(url, headers=op, json={"seats": 0}).status_code == 422
    assert (
        client.put(
            url, headers=op, json={"status": "active", "seats": 7, "doc_packs": 3}
        ).status_code
        == 204
    )
    got = client.get(f"{API}/admin/tenants/{t['id']}", headers=op).json()
    assert (got["seats"], got["doc_packs"], got["subscription_status"]) == (7, 3, "active")
    assert client.put(url, headers=op, json={"status": "canceled"}).status_code == 204
    got = client.get(f"{API}/admin/tenants/{t['id']}", headers=op).json()
    assert (got["seats"], got["doc_packs"], got["subscription_status"]) == (7, 3, "canceled")


def test_users_cannot_create_companies(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, login = ctx
    h, _ = login("u@x.io")
    assert client.post(f"{API}/orgs", headers=h, json={"name": "A"}).status_code == 405


def test_admin_routes_are_in_openapi(ctx) -> None:  # type: ignore[no-untyped-def]
    paths = app.openapi()["paths"]
    assert "/api/v1/admin/tenants" in paths and "/api/v1/plans" in paths
    assert paths["/api/v1/admin/tenants"]["post"]["tags"] == ["admin"]


def test_provision_with_users_sets_roles_and_checks_seats(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = _op(c, login)
    body = {"name": "Beta", "owner_email": "boss@beta.io", "seats": 2, "doc_packs": 1,
            "activate": True, "member_emails": ["u1@beta.io"]}  # fmt: skip
    r = client.post(f"{API}/admin/tenants", headers=op, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["member_count"] == 2 and r.json()["admin_emails"] == ["boss@beta.io"]
    too_many = {**body, "name": "Gamma", "member_emails": ["a@g.io", "b@g.io"]}
    assert client.post(f"{API}/admin/tenants", headers=op, json=too_many).status_code == 422
