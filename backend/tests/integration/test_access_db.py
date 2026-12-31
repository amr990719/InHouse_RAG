"""What the access rules expect from storage. The unit tests run the same check on the memory
adapter, so both adapters behave the same."""

from typing import Any
from uuid import UUID, uuid4

import pytest

from app.container import Container
from app.domain.models import (
    Document,
    DuplicateDepartment,
    FolderGrant,
    OutboxEventType,
    Role,
    Visibility,
)


@pytest.mark.integration
async def test_supabase_stores_access_rules(container: Container) -> None:
    await check_access_storage(container)


async def check_access_storage(c: Any) -> None:
    admin, member, other = uuid4(), uuid4(), uuid4()
    for uid in (admin, member, other):
        await c.users.get_or_create(uid, f"it-{uid.hex[:10]}@example.com")
        await c.orgs.ensure_personal(uid, f"it-{uid.hex[:10]}@example.com")
    org = (await c.orgs.create_company(admin, "it-company")).id
    await c.orgs.set_member(org, member, Role.MEMBER)
    rules = c.rules

    # departments: names are unique whatever the case, membership is idempotent
    hr = await rules.create_department(org, "HR")
    it = await rules.create_department(org, "IT")
    with pytest.raises(DuplicateDepartment):
        await rules.create_department(org, "hr")
    with pytest.raises(DuplicateDepartment):
        await rules.rename_department(org, it.id, "Hr")
    assert await rules.rename_department(org, it.id, "Technik")
    assert not await rules.rename_department(admin, it.id, "x")  # another workspace
    for _ in range(2):
        await rules.set_department_member(org, hr.id, member, True)
    assert await rules.departments_of(org, member) == {hr.id}
    assert [(d.name, d.member_ids) for d in await rules.departments(org)] == [
        ("HR", [member]),
        ("Technik", []),
    ]

    # folders and grants
    pay = await c.groups.create(org, "Pay", "", None, visibility=Visibility.RESTRICTED)
    mine = await c.groups.create(
        org, "Mine", "", None, visibility=Visibility.PRIVATE, private_to=member
    )
    plain = await c.groups.create(org, "Plain", "")
    assert plain.visibility == Visibility.COMPANY and plain.private_to is None
    assert (await c.groups.get(mine.id)).private_to == member
    for who in ({"department_id": hr.id}, {"department_id": hr.id}, {"user_id": member}):
        await rules.add_grant(
            FolderGrant(id=uuid4(), org_id=org, group_id=pay.id, granted_by=admin, **who)
        )
    grants = await rules.grants(org)
    assert len(grants) == 2 and {g.group_id for g in grants} == {pay.id}
    await rules.remove_grant(org, next(g.id for g in grants if g.user_id))
    assert (await c.groups.set_visibility(pay.id, Visibility.COMPANY)).visibility == "company"

    # a chat over everything: no folder, remembers the folders it used
    chat = await c.chats.create(member, None, "all", None, org_id=org)
    in_folder = await c.chats.create(member, plain.id, "one", None)
    await c.chats.add_used_groups(member, chat.id, [pay.id, plain.id])
    await c.chats.add_used_groups(member, chat.id, [plain.id])
    seen = await c.chats.list_by_org(member, org)
    assert [x.id for x in seen] == [chat.id] and set(seen[0].used_group_ids) == {pay.id, plain.id}
    assert [x.id for x in await c.chats.list_by_group(member, plain.id)] == [in_folder.id]

    # documents: the report, and the event that starts the chunking agent
    doc = Document(id=uuid4(), owner_id=org, group_id=pay.id, filename="a.md", size_bytes=1,
                   content_type="text/markdown", storage_path=f"{org}/a")  # fmt: skip
    await c.documents.create_with_event(doc)
    await c.documents.set_index_report(doc.id, {"status": "rule", "recipe": {"size": 900}})
    listed = await c.documents.list_by_groups([pay.id, plain.id])
    assert [d.id for d in listed] == [doc.id] and listed[0].index_report["recipe"]["size"] == 900
    assert await c.documents.list_by_groups([]) == []
    await c.outbox.enqueue(OutboxEventType.DOCUMENT_TUNE, {"document_id": str(doc.id)})
    assert await c.outbox.claim(50, [OutboxEventType.TENANT_OFFBOARDING]) == []
    mine_events = await _claim(c, doc.id)
    assert mine_events == {OutboxEventType.DOCUMENT_UPLOADED, OutboxEventType.DOCUMENT_TUNE}

    # leaving the company takes the department place and personal grants along
    await rules.add_grant(FolderGrant(id=uuid4(), org_id=org, group_id=pay.id, user_id=member))
    await c.orgs.remove_member(org, member)
    assert await rules.departments_of(org, member) == set()
    assert [g.department_id for g in await rules.grants(org)] == [hr.id]
    assert await rules.delete_department(org, hr.id) and await rules.grants(org) == []
    assert not await rules.delete_department(org, hr.id)
    await c.groups.delete(pay.id)
    assert await c.groups.get(pay.id) is None


async def _claim(c: Any, document_id: UUID) -> set[OutboxEventType]:
    """The types of this document's events; everything claimed is put back or finished."""
    found = set()
    for e in await c.outbox.claim(50, list(OutboxEventType)):
        if e.payload.get("document_id") == str(document_id):
            found.add(e.type)
            await c.outbox.complete(e.id)
        else:
            await c.outbox.fail(e.id, "", e.available_at)
    return found
