import asyncio
import socket
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.agents.policy import CreditPolicy
from app.container import Container, build_container
from app.core.config import Settings
from app.domain.billing import DowngradeBlocked, Limit, Plan, QuoteError, Subscription, quote
from app.domain.models import AgentKind
from app.main import app
from app.services.credits import CreditService, QuotaExceeded

NOW = datetime(2026, 6, 1, tzinfo=UTC)


def make(enforce: bool = True):  # type: ignore[no-untyped-def]
    settings = Settings(
        data_store="memory", vector_store="memory", file_storage="memory", auth_provider="memory",
        inhouse_master_key=Fernet.generate_key().decode(), environment="development",
        managed_provider="", enforce_plans=enforce,
    )  # fmt: skip
    c: Container = asyncio.run(build_container(settings))
    app.state.container = c
    client = TestClient(app)

    def login(email: str) -> tuple[dict[str, str], UUID]:
        r = client.post("/api/v1/auth/sign-up", json={"email": email, "password": "password123"})
        assert r.status_code == 200, r.text
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return h, UUID(client.get("/api/v1/me", headers=h).json()["id"])

    return client, c, login


@pytest.fixture
def ctx(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))]
    )
    yield make()
    app.state.container = None


def company(c: Container, owner_email: str, name: str = "Acme") -> UUID:
    """A company workspace, provisioned the only way there is: by an operator."""
    t = asyncio.run(c.tenant_admin.create(UUID(int=0), name, owner_email, 1, 1))
    return t.id


def limit(c: Container, code: str, **kw: object) -> None:
    repo = c.billing.plans._plans  # type: ignore[attr-defined]
    repo.plans = [replace(p, **kw) if p.code == code else p for p in repo.plans]  # type: ignore


def test_project_limit(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, _ = login("a@x.io")
    for i in range(3):  # free plan: 3 projects
        assert client.post("/api/v1/groups", headers=h, json={"name": f"g{i}"}).status_code == 201
    r = client.post("/api/v1/groups", headers=h, json={"name": "g4"})
    assert r.status_code == 402
    d = r.json()["detail"]
    assert (d["code"], d["limit"], d["used"], d["max"], d["plan"], d["upgrade_to"]) == (
        "limit_exceeded", "projects", 3, 3, "free", "standard",
    )  # fmt: skip
    assert d["message"]


def test_document_and_storage_limits(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, _ = login("a@x.io")
    limit(c, "free", max_documents=2, max_storage_mb=1)
    gid = client.post("/api/v1/groups", headers=h, json={"name": "g"}).json()["id"]

    def up(n: int) -> int:
        return client.post(
            f"/api/v1/groups/{gid}/documents", headers=h,
            files={"file": ("a.txt", b"x" * n, "text/plain")},
        ).status_code  # fmt: skip

    assert up(600_000) == 201
    r = client.post(  # 0.57 MB used + 0.6 MB passes the 1 MB storage limit
        f"/api/v1/groups/{gid}/documents", headers=h,
        files={"file": ("b.txt", b"x" * 600_000, "text/plain")},
    )  # fmt: skip
    assert r.status_code == 402 and r.json()["detail"]["limit"] == "storage_mb"
    assert up(1000) == 201  # one below the storage limit, second document
    r = client.post(
        f"/api/v1/groups/{gid}/documents", headers=h,
        files={"file": ("c.txt", b"y", "text/plain")},
    )  # fmt: skip
    assert r.status_code == 402 and r.json()["detail"]["limit"] == "documents"


def test_member_limit(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, uid = login("owner@x.io")
    login("m1@x.io")
    login("m2@x.io")
    org = str(company(c, "owner@x.io"))
    assert client.get(f"/api/v1/orgs/{org}/plan", headers=h).json()["status"] == "incomplete"
    asyncio.run(
        c.billing.subs.save(Subscription(UUID(org), "standard", "active", seats=2, doc_packs=1))
    )
    ok = client.post(f"/api/v1/orgs/{org}/members", headers=h, json={"email": "m1@x.io"})
    assert ok.status_code == 201
    r = client.post(f"/api/v1/orgs/{org}/members", headers=h, json={"email": "m2@x.io"})
    assert r.status_code == 402 and r.json()["detail"]["limit"] == "members"
    assert "Billing" in r.json()["detail"]["message"]
    # an unknown email creates and invites the account, but only while seats are left
    r = client.post(f"/api/v1/orgs/{org}/members", headers=h, json={"email": "new@x.io"})
    assert r.status_code == 402 and asyncio.run(c.users.get_by_email("new@x.io")) is None
    asyncio.run(
        c.billing.subs.save(Subscription(UUID(org), "standard", "active", seats=3, doc_packs=1))
    )
    r = client.post(f"/api/v1/orgs/{org}/members", headers=h, json={"email": "new@x.io"})
    assert r.status_code == 201 and asyncio.run(c.users.get_by_email("new@x.io")) is not None


def test_custom_llm_needs_standard(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, uid = login("a@x.io")
    body = {
        "kind": "custom_endpoint",
        "model": "m",
        "api_key": "k",
        "base_url": "https://llm.example.com/v1",
    }
    r = client.post("/api/v1/agents", headers=h, json=body)
    assert r.status_code == 402
    assert r.json()["detail"]["code"] == "plan_required"
    assert r.json()["detail"]["upgrade_to"] == "standard"
    asyncio.run(c.billing.subs.save(Subscription(uid, "standard", "active", seats=1, doc_packs=1)))
    assert client.post("/api/v1/agents", headers=h, json=body).status_code in (200, 201)


def test_log_only_never_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    client, c, login = make(enforce=False)
    try:
        h, _ = login("a@x.io")
        for i in range(5):
            assert (
                client.post("/api/v1/groups", headers=h, json={"name": f"g{i}"}).status_code == 201
            )
    finally:
        app.state.container = None


def test_new_company_is_inactive_until_paid(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, _ = login("a@x.io")
    org = company(c, "a@x.io")
    sub = asyncio.run(c.billing.subs.get(org))
    assert sub and sub.status == "incomplete"
    r = client.post("/api/v1/groups", headers=h, json={"name": "g", "org_id": str(org)})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "subscription_inactive"


def test_self_signup_workspace_is_free_and_writable(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, login = ctx
    h, uid = login("f@x.io")
    me = client.get("/api/v1/me", headers=h).json()
    assert me["workspace_id"] == me["default_org_id"] == str(uid)
    (o,) = client.get("/api/v1/orgs", headers=h).json()
    assert "kind" not in o
    assert (o["plan_id"], o["subscription_status"], o["read_only"], o["is_workspace"]) == (
        "free", "active", False, True,
    )  # fmt: skip
    assert client.post("/api/v1/orgs", headers=h, json={"name": "X"}).status_code == 405
    r = client.post("/api/v1/groups", headers=h, json={"name": "g"})
    assert r.status_code == 201 and r.json()["org_id"] == str(uid)


def test_credits_reserve_settle_and_quota() -> None:
    _, c, _ = make()
    app.state.container = None
    asyncio.run(_credits(c))


async def _credits(c: Container) -> None:
    plans = c.billing.plans
    tenant = UUID(int=7)
    await c.billing.subs.save(Subscription(tenant, "free", "active"))
    limit(c, "free", monthly_credits=2)
    credits = CreditService(
        plans, c.billing.credits._counters, CreditPolicy({AgentKind.MANAGED: 1})
    )  # type: ignore[attr-defined]
    assert await credits.reserve(tenant, AgentKind.LOCAL) == 0  # free kinds hold nothing
    held = await credits.reserve(tenant, AgentKind.MANAGED)
    await credits.settle(tenant, held, 0.5)  # real cost lower than the hold
    assert await credits._counters.used(tenant) == 0.5  # type: ignore[attr-defined]
    await credits.reserve(tenant, AgentKind.MANAGED)
    with pytest.raises(QuotaExceeded) as e:
        await credits.reserve(tenant, AgentKind.MANAGED)
    assert e.value.code == "quota_exceeded"
    plans.enforce = False  # log only: counted, never refused
    await credits.reserve(tenant, AgentKind.MANAGED)


def test_limit_enum_and_plan_helpers() -> None:
    p = Plan("free", "Free", max_projects=2)
    assert p.maximum(Limit.PROJECTS) == 2 and p.upgrade_to() == "standard"
    assert Plan("standard", "Standard").upgrade_to() is None


def test_quote_and_limits() -> None:
    plan = Plan("standard", "Standard", price_per_seat_cents=1500)
    q = quote(plan, 10, 3)
    assert (q.seats_total_cents, q.doc_packs_total_cents, q.monthly_total_cents) == (
        15000,
        1500,
        16500,
    )
    assert (q.members, q.documents, q.storage_mb, q.credits) == (10, 1500, 15000, 5000)
    for seats, packs in ((0, 1), (1, 0), (10_001, 1), (1, 10_001), (True, 1), (1.5, 1)):
        with pytest.raises(QuoteError):
            quote(plan, seats, packs)  # type: ignore[arg-type]


def test_pricing_and_quote_are_public(ctx) -> None:  # type: ignore[no-untyped-def]
    client, _, _ = ctx
    p = client.get("/api/v1/plans").json()
    assert p["price_per_seat_cents"] == 1500 and p["doc_pack_size"] == 500
    assert (p["min_seats"], p["max_seats"]) == (1, 10000)
    q = client.get("/api/v1/quote?seats=2&doc_packs=3").json()
    assert q["monthly_total_cents"] == 4500 and q["limits"]["documents"] == 1500
    assert client.get("/api/v1/quote?seats=0&doc_packs=3").status_code == 422
    assert client.get("/api/v1/quote?seats=x&doc_packs=3").status_code == 422


API = "/api/v1"
PAY = {"amount_cents": 2000, "receipt_no": "R-1", "period_start": "2026-06-01T00:00:00Z",
       "period_end": "2026-07-01T00:00:00Z", "note": "internal"}  # fmt: skip


def operator(c: Container, client: TestClient, login):  # type: ignore[no-untyped-def]
    h, _ = login("op@x.io")
    asyncio.run(c.tenant_admin.grant_operator(UUID(int=0), "op@x.io"))
    return h


def test_payment_ledger_activates_and_is_operator_only(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = operator(c, client, login)
    h, _ = login("o@x.io")
    org = str(company(c, "o@x.io"))
    url = f"{API}/admin/tenants/{org}/payments"
    assert client.post(url, headers=h, json=PAY).status_code == 404  # not an operator
    assert client.get(url, headers=h).status_code == 404
    r = client.post(url, headers=op, json={**PAY, "seats": 3, "doc_packs": 2})
    assert r.status_code == 201 and r.json()["note"] == "internal"
    assert client.post(url, headers=op, json=PAY).status_code == 409  # same receipt
    assert client.post(url, headers=op, json={**PAY, "receipt_no": "R-2",
                       "period_end": "2026-05-01T00:00:00Z"}).status_code == 422  # fmt: skip
    assert (
        client.post(url, headers=op, json={**PAY, "receipt_no": "R-3", "seats": 0}).status_code
        == 422
    )
    sub = asyncio.run(c.billing.subs.get(UUID(org)))
    assert sub and (sub.status, sub.provider, sub.seats, sub.doc_packs) == (
        "active",
        "manual",
        3,
        2,
    )
    assert sub.current_period_end == datetime(2026, 7, 1, tzinfo=UTC)
    assert len(client.get(url, headers=op).json()) == 1
    # the workspace sees its own history without the internal note
    mine = client.get(f"{API}/orgs/{org}/payments", headers=h).json()
    assert len(mine) == 1 and "note" not in mine[0] and mine[0]["receipt_no"] == "R-1"
    h2, _ = login("other@x.io")
    assert client.get(f"{API}/orgs/{org}/payments", headers=h2).status_code == 404
    actions = [
        e["action"] for e in client.get(f"{API}/admin/audit?tenant_id={org}", headers=op).json()
    ]
    assert "payment.record" in actions


def test_manual_subscription_expiry_grace_then_read_only(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = operator(c, client, login)
    h, _ = login("o@x.io")
    org = str(company(c, "o@x.io"))
    end = datetime(2026, 7, 1, tzinfo=UTC)
    client.post(f"{API}/admin/tenants/{org}/payments", headers=op, json=PAY)
    plans = c.billing.plans
    body = {"name": "g", "org_id": org}
    plans._clock = lambda: end - timedelta(days=10, hours=1)  # type: ignore[attr-defined]
    p = client.get(f"{API}/orgs/{org}/plan", headers=h).json()
    assert (p["status"], p["days_left"], p["monthly_total_cents"]) == ("active", 11, 2000)
    assert client.post(f"{API}/groups", headers=h, json=body).status_code == 201
    plans._clock = lambda: end + timedelta(days=6)  # type: ignore[attr-defined]
    p = client.get(f"{API}/orgs/{org}/plan", headers=h).json()
    assert (p["status"], p["writable"], p["days_left"]) == ("past_due", True, 0)
    assert client.post(f"{API}/groups", headers=h, json={**body, "name": "h"}).status_code == 201
    plans._clock = lambda: end + timedelta(days=8)  # type: ignore[attr-defined]
    r = client.post(f"{API}/groups", headers=h, json={**body, "name": "i"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "tenant_read_only"
    assert client.get(f"{API}/groups", headers=h).status_code == 200
    # a renewal payment restores access
    renew = {**PAY, "receipt_no": "R-2", "period_start": "2026-07-01T00:00:00Z",
             "period_end": "2026-08-01T00:00:00Z"}  # fmt: skip
    assert (
        client.post(f"{API}/admin/tenants/{org}/payments", headers=op, json=renew).status_code
        == 201
    )
    assert client.post(f"{API}/groups", headers=h, json={**body, "name": "i"}).status_code == 201


def test_subscription_request_flow(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    op = operator(c, client, login)
    h, _ = login("o@x.io")
    h2, _ = login("m@x.io")
    org = str(company(c, "o@x.io"))  # incomplete: requests are still allowed
    url = f"{API}/orgs/{org}/subscription-requests"
    r = client.post(url, headers=h, json={"seats": 5, "doc_packs": 2, "message": "hi"})
    assert r.status_code == 201 and r.json()["status"] == "new"
    rid = r.json()["id"]
    assert client.post(url, headers=h, json={"seats": 0, "doc_packs": 2}).status_code == 422
    assert client.post(url, headers=h2, json={"seats": 5, "doc_packs": 2}).status_code == 404
    for _ in range(4):
        assert client.post(url, headers=h, json={"seats": 1, "doc_packs": 1}).status_code == 201
    assert client.post(url, headers=h, json={"seats": 1, "doc_packs": 1}).status_code == 429
    assert len(client.get(url, headers=h).json()) == 5
    assert client.get(f"{API}/admin/subscription-requests", headers=h).status_code == 404
    assert len(client.get(f"{API}/admin/subscription-requests?status=new", headers=op).json()) == 5
    assert (
        client.post(f"{API}/admin/subscription-requests/{rid}/handle", headers=h).status_code == 404
    )
    done = client.post(f"{API}/admin/subscription-requests/{rid}/handle", headers=op).json()
    assert done["status"] == "handled" and done["handled_at"]
    assert len(client.get(f"{API}/admin/subscription-requests?status=new", headers=op).json()) == 4
    assert (
        client.post(url, headers=h, json={"seats": 1, "doc_packs": 1}).status_code == 201
    )  # slot freed
    assert (
        client.post(f"{API}/admin/subscription-requests/{uuid4()}/handle", headers=op).status_code
        == 404
    )


def test_estimate_and_downgrade_check(ctx) -> None:  # type: ignore[no-untyped-def]
    client, c, login = ctx
    h, _ = login("o@x.io")
    login("m1@x.io")
    org = company(c, "o@x.io")
    asyncio.run(c.billing.subs.save(Subscription(org, "standard", "active", seats=3, doc_packs=1)))
    client.post(f"{API}/orgs/{org}/members", headers=h, json={"email": "m1@x.io"})
    plan = asyncio.run(c.billing.plans.on_sale())
    assert plan
    with pytest.raises(DowngradeBlocked):
        asyncio.run(c.billing.plans.check_resize(org, quote(plan, 1, 1)))
    asyncio.run(c.billing.plans.check_resize(org, quote(plan, 2, 1)))
