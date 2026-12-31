"""Departments, folder access, private folders and chats over everything a person may read."""

import asyncio
import json
from uuid import UUID, uuid4

import pytest

from app.domain.models import FolderGrant, Group, Level, Role, Visibility
from app.services.access import Facts, decide
from tests.integration.test_access_db import check_access_storage
from tests.unit.test_library_chat import _events
from tests.unit.test_library_chat import ctx as ctx
from tests.unit.test_roles import _up
from tests.unit.test_roles import world as world

API = "/api/v1"


def _folder(visibility: Visibility, private_to: UUID | None = None) -> Group:
    return Group(id=uuid4(), owner_id=uuid4(), name="f", visibility=visibility,
                 private_to=private_to)  # fmt: skip


def _grant(g: Group, **who: UUID) -> dict[UUID, list[FolderGrant]]:
    return {g.id: [FolderGrant(id=uuid4(), org_id=g.owner_id, group_id=g.id, **who)]}


def test_every_rule_of_decide() -> None:
    me, other, dep = uuid4(), uuid4(), uuid4()
    company, restricted = _folder(Visibility.COMPANY), _folder(Visibility.RESTRICTED)
    mine, theirs = _folder(Visibility.PRIVATE, me), _folder(Visibility.PRIVATE, other)
    member, admin, outsider = (Facts(me, r) for r in (Role.MEMBER, Role.ADMIN, None))
    levels = [
        [decide(f, g).level for g in (company, restricted, mine, theirs)]
        for f in (outsider, member, admin)
    ]
    n, r, w = Level.NONE, Level.READ, Level.WRITE
    assert levels == [[n, n, n, n], [r, n, w, n], [w, w, w, n]]
    # grants: to me, to my department, to somebody else, to another department
    for grants, departments, want in (
        (_grant(restricted, user_id=me), frozenset(), r),
        (_grant(restricted, department_id=dep), frozenset({dep}), r),
        (_grant(restricted, user_id=other), frozenset(), n),
        (_grant(restricted, department_id=dep), frozenset({uuid4()}), n),
    ):
        assert decide(Facts(me, Role.MEMBER, departments, grants), restricted).level == want
    # a grant never opens somebody's private folder
    assert (
        decide(Facts(me, Role.MEMBER, frozenset(), _grant(theirs, user_id=me)), theirs).level == n
    )


def test_the_memory_store_keeps_the_storage_contract(ctx) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    asyncio.run(check_access_storage(ctx[1]))


@pytest.fixture
def acme(world):  # type: ignore[no-untyped-def]  # noqa: F811
    """HR is open to all; Payroll and Plans are restricted. m is in Finance."""
    client, c, h, org, hr, uid, run_worker = world
    # one more normal user, so that two people can be compared
    r = client.post(f"{API}/orgs/{org}/members", headers=h["a"], json={"email": "f@acme.io"})
    assert r.status_code == 201
    make = lambda name: client.post(  # noqa: E731
        f"{API}/groups", headers=h["a"], json={"name": name}
    ).json()
    payroll, plans = make("Payroll"), make("Plans")
    texts = {hr["id"]: b"Vacation policy: 30 days. " * 9,
             payroll["id"]: b"Salary of the CEO: 900 zebra coins. " * 9,
             plans["id"]: b"The merger with Globex is planned for May. " * 9}  # fmt: skip
    for gid, text in texts.items():
        files = {"file": (f"{gid[:4]}.txt", text, "text/plain")}
        r = client.post(f"{API}/groups/{gid}/documents", files=files, headers=h["a"])
        assert r.status_code == 201
    run_worker()
    fin = client.post(f"{API}/orgs/{org}/departments", headers=h["a"], json={"name": "Finance"})
    assert fin.status_code == 201
    url = f"{API}/orgs/{org}/departments/{fin.json()['id']}"
    r = client.patch(url, headers=h["a"], json={"member_ids": [str(uid("m"))]})
    assert r.status_code == 200 and r.json()["member_ids"] == [str(uid("m"))]
    return client, c, h, org, {"hr": hr, "payroll": payroll, "plans": plans}, uid, fin.json()["id"]


def _set(client, h, org, gid, visibility="restricted", departments=(), people=()):  # type: ignore[no-untyped-def]
    body = {"visibility": visibility, "department_ids": list(departments),
            "user_ids": [str(p) for p in people]}  # fmt: skip
    return client.put(f"{API}/orgs/{org}/folder-access/{gid}", headers=h, json=body)


def _names(client, h):  # type: ignore[no-untyped-def]
    return {g["name"] for g in client.get(f"{API}/groups", headers=h).json()}


def _shown(monkeypatch, c):  # type: ignore[no-untyped-def]
    """Every prompt that reaches the chat model."""
    from app.workflows import chat

    seen: list[str] = []
    real = chat._messages

    def spy(state, show):  # type: ignore[no-untyped-def]
        out = real(state, show)
        seen.append(str(out[-1].content))
        return out

    monkeypatch.setattr(chat, "_messages", spy)
    return seen


def test_new_folders_are_closed_until_access_is_given(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, g, uid, fin = acme
    pay = g["payroll"]["id"]
    assert _names(client, h["m"]) == _names(client, h["f"]) == {"HR"}
    for path in (f"groups/{pay}/documents", f"groups/{pay}/chats", f"groups/{pay}/embeddings"):
        assert client.get(f"{API}/{path}", headers=h["m"]).status_code == 404  # not 403: no hint
    # to a department
    r = _set(client, h["a"], org, pay, departments=[fin])
    assert r.status_code == 200 and r.json()["department_ids"] == [fin]
    assert _names(client, h["m"]) == {"HR", "Payroll"} and _names(client, h["f"]) == {"HR"}
    # to a person, instead of the department
    assert _set(client, h["a"], org, pay, people=[uid("f")]).status_code == 200
    assert _names(client, h["m"]) == {"HR"} and _names(client, h["f"]) == {"HR", "Payroll"}
    # leaving the department ends what only the department gave
    _set(client, h["a"], org, pay, departments=[fin])
    url = f"{API}/orgs/{org}/departments/{fin}"
    client.patch(url, headers=h["a"], json={"member_ids": []})
    assert _names(client, h["m"]) == {"HR"}


def test_only_admins_manage_access(acme) -> None:  # type: ignore[no-untyped-def]
    client, c, h, org, g, uid, fin = acme
    pay = g["payroll"]["id"]
    client.get(f"{API}/me", headers=h["op"])
    calls = [
        ("get", "departments", None),
        ("post", "departments", {"name": "x"}),
        ("patch", f"departments/{fin}", {"name": "x"}),
        ("delete", f"departments/{fin}", None),
        ("get", "folder-access", None),
        ("put", f"folder-access/{pay}", {"visibility": "company"}),
        ("get", f"access-check/{uid('f')}", None),
    ]
    for method, path, body in calls:
        for who, code in (("m", 403), ("op", 404)):  # a member; somebody from outside
            r = client.request(method, f"{API}/orgs/{org}/{path}", headers=h[who], json=body)
            assert r.status_code == code, (method, path, who)
    url = f"{API}/orgs/{org}/departments"
    assert client.post(url, headers=h["a"], json={"name": "finance"}).status_code == 409
    assert client.post(url, headers=h["a"], json={"name": "  "}).status_code == 422
    # people and departments must belong to the company
    assert _set(client, h["a"], org, pay, people=[uid("op")]).status_code == 422
    assert _set(client, h["a"], org, pay, departments=[str(uuid4())]).status_code == 422
    r = client.patch(f"{url}/{fin}", headers=h["a"], json={"member_ids": [str(uid("op"))]})
    assert r.status_code == 422
    actions = {e.action for e in asyncio.run(c.audit.recent(UUID(org)))}
    assert {"department.create", "department.update", "member.add"} <= actions


def test_a_private_folder_belongs_to_its_owner_alone(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, _, _, _ = acme
    r = client.post(f"{API}/groups", headers=h["m"], json={"name": "My notes"})
    assert r.status_code == 201 and r.json()["visibility"] == "private"
    mine = r.json()["id"]
    assert _up(client, h["m"], mine).status_code == 201  # members add their own documents
    for who in ("a", "b", "f"):  # not even an admin
        assert "My notes" not in _names(client, h[who])
        assert client.get(f"{API}/groups/{mine}/documents", headers=h[who]).status_code == 404
        assert _up(client, h[who], mine).status_code == 404
        assert client.delete(f"{API}/groups/{mine}", headers=h[who]).status_code == 404
    assert _set(client, h["a"], org, mine, "company").status_code == 404
    seen = client.get(f"{API}/orgs/{org}/folder-access", headers=h["a"])
    assert seen.json()["private"]["folders"] == 1 and seen.json()["private"]["documents"] == 1
    assert "My notes" not in seen.text and mine not in seen.text
    r = client.post(f"{API}/groups/{mine}/embeddings", headers=h["m"], json={"key": "x__1"})
    assert r.status_code == 403  # search models stay an admin's choice
    assert client.delete(f"{API}/groups/{mine}", headers=h["m"]).status_code == 204


def test_check_access_says_what_the_chat_does(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, g, uid, fin = acme
    _set(client, h["a"], org, g["payroll"]["id"], departments=[fin])
    client.post(f"{API}/groups", headers=h["m"], json={"name": "My notes"})
    r = client.get(f"{API}/orgs/{org}/access-check/{uid('m')}", headers=h["a"]).json()
    assert r["can_chat"] is True
    got = {f["name"]: (f["level"], [x["kind"] for x in f["reasons"]]) for f in r["folders"]}
    assert got == {"HR": ("read", ["company"]), "Payroll": ("read", ["department"]),
                   "Plans": ("none", ["no_grant"])}  # fmt: skip
    readable = {n for n, (level, _) in got.items() if level != "none"}
    assert readable | {"My notes"} == _names(client, h["m"])
    admin = client.get(f"{API}/orgs/{org}/access-check/{uid('b')}", headers=h["a"]).json()
    assert admin["can_chat"] is False and {f["level"] for f in admin["folders"]} == {"write"}


def _workspace_chat(client, h, org):  # type: ignore[no-untyped-def]
    r = client.post(f"{API}/orgs/{org}/chats", json={}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _say(client, h, chat, text):  # type: ignore[no-untyped-def]
    return client.post(f"{API}/chats/{chat}/messages", json={"message": text}, headers=h)


def test_a_chat_over_everything_uses_only_readable_folders(acme, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, c, h, org, g, uid, fin = acme
    prompts = _shown(monkeypatch, c)
    chat = _workspace_chat(client, h["m"], org)
    assert _say(client, h["m"], chat, "salary of the CEO?").status_code == 200
    assert "30 days" in prompts[-1]
    assert "zebra" not in prompts[-1] and "Globex" not in prompts[-1]
    assert g["payroll"]["id"][:4] not in prompts[-1]  # not even the file name
    # access given: the next question finds it, in the same chat
    _set(client, h["a"], org, g["payroll"]["id"], departments=[fin])
    r = _say(client, h["m"], chat, "salary of the CEO?")
    assert "zebra" in prompts[-1] and "Globex" not in prompts[-1]
    assert "folders" not in [name for name, _ in _events(r)]  # internal event
    # access taken away: the chat that used it is gone, from the list too
    _set(client, h["a"], org, g["payroll"]["id"])
    assert client.get(f"{API}/chats/{chat}", headers=h["m"]).status_code == 404
    assert _say(client, h["m"], chat, "again?").status_code == 404
    assert (
        client.patch(f"{API}/chats/{chat}", headers=h["m"], json={"title": "x"}).status_code == 404
    )
    assert client.get(f"{API}/orgs/{org}/chats", headers=h["m"]).json() == []
    # an own private folder is part of "everything I may read"; nobody else's is
    mine = client.post(f"{API}/groups", headers=h["f"], json={"name": "Mine"}).json()["id"]
    assert _up(client, h["f"], mine).status_code == 201
    assert mine in {str(x.id) for x in asyncio.run(c.access.readable(uid("f"), UUID(org)))}
    assert mine not in {str(x.id) for x in asyncio.run(c.access.readable(uid("m"), UUID(org)))}


def test_nothing_readable_finds_nothing(acme, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client, c, h, org, g, _, _ = acme
    prompts = _shown(monkeypatch, c)
    _set(client, h["a"], org, g["hr"]["id"], "restricted")
    r = _say(client, h["m"], _workspace_chat(client, h["m"], org), "vacation?")
    assert r.status_code == 200 and prompts == []  # no search result, no model call
    assert "could not find" in json.dumps(_events(r))


def test_company_admins_do_not_chat(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, g, _, _ = acme
    for url in (f"{API}/orgs/{org}/chats", f"{API}/groups/{g['hr']['id']}/chats"):
        r = client.post(url, json={}, headers=h["a"])
        assert r.status_code == 403 and r.json()["detail"]["code"] == "admin_no_chat"
    me = lambda who: client.get(f"{API}/me", headers=h[who]).json()["can_chat"]  # noqa: E731
    assert me("a") is False and me("m") is True
    assert me("op") is True  # the only user of a personal workspace is its admin and chats


def test_a_chat_needs_access_for_every_change(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, org, g, _, fin = acme
    pay = g["payroll"]["id"]
    _set(client, h["a"], org, pay, departments=[fin])
    chat = client.post(f"{API}/groups/{pay}/chats", json={}, headers=h["m"]).json()["id"]
    _set(client, h["a"], org, pay)
    r = client.patch(f"{API}/chats/{chat}", headers=h["m"], json={"title": "still here"})
    assert r.status_code == 404


def test_the_index_report_is_for_readers_only(acme) -> None:  # type: ignore[no-untyped-def]
    client, _, h, _, g, _, _ = acme
    pay = g["payroll"]["id"]
    doc = client.get(f"{API}/groups/{pay}/documents", headers=h["a"]).json()[0]
    assert doc["split"]["status"] == "rule" and doc["split"]["pieces"] >= 1
    url = f"{API}/documents/{doc['id']}/index-report"
    assert client.get(url, headers=h["a"]).json()["text_kept"] == 1.0
    assert client.get(url, headers=h["m"]).status_code == 404
