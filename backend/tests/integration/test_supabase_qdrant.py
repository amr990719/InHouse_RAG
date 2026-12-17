from uuid import uuid4

import pytest
from supabase import create_client

from app.container import Container
from app.core.config import Settings
from app.domain.models import (
    ChunkRecord,
    Document,
    OutboxEventType,
    document_path,
)
from app.workers.outbox import OutboxWorker, document_deleting_handler

pytestmark = pytest.mark.integration


async def test_delete_removes_row_points_and_file(container: Container, user) -> None:  # type: ignore[no-untyped-def]
    c = container
    group = await c.groups.create(user, "it-group", "")
    doc_id = uuid4()
    path = document_path(user, group.id, doc_id, "txt")
    await c.file_storage.put(path, b"hello", "text/plain")
    await c.documents.create_with_event(
        Document(
            id=doc_id,
            owner_id=user,
            group_id=group.id,
            filename="a.txt",
            content_type="text/plain",
            size_bytes=5,
            storage_path=path,
        )  # fmt: skip
    )
    vec = [0.1] * (await _dims(c))
    bound = await c.vectors.for_tenant(await c.tenants.resolve(user))
    await bound.upsert(
        [
            ChunkRecord(
                chunk_id=uuid4(),
                document_id=doc_id,
                group_id=group.id,
                owner_id=user,
                text="hello",
                vector=vec,
            )  # fmt: skip
        ],
    )

    assert await c.documents.mark_deleting_with_event(doc_id)
    handler = document_deleting_handler(c.documents, c.tenants, c.vectors, c.files)
    worker = OutboxWorker(c.outbox, {OutboxEventType.DOCUMENT_DELETING: handler}, batch=50)
    for _ in range(3):
        await worker.run_once()

    assert await c.documents.get_any(doc_id) is None
    hits = await bound.search(vec, limit=5)
    assert hits == []
    with pytest.raises(Exception):  # noqa: B017  (storage client raises its own error type)
        await c.file_storage.get(path)
    await c.groups.delete(group.id)


async def _dims(c: Container) -> int:
    from app.core.config import get_settings

    return get_settings().embedding_dimensions


def test_anon_key_cannot_read_tables(settings: Settings) -> None:
    anon = create_client(settings.supabase_url, settings.supabase_publishable_key)
    for table in (
        "users",
        "groups",
        "documents",
        "agent_configs",
        "usage_records",
        "outbox_events",
    ):
        try:
            rows = anon.table(table).select("*").limit(1).execute().data
        except Exception:
            continue  # permission denied is the expected outcome
        assert rows == [], f"anon key can read {table}"
    with pytest.raises(Exception):  # noqa: B017
        anon.rpc("claim_outbox_events", {"p_limit": 1, "p_lease": "1 minute"}).execute()


async def test_sign_up_works_without_email_confirmation(container: Container) -> None:
    from app.adapters.supabase.client import create_service_client
    from app.core.config import get_settings

    email = f"it-signup-{uuid4().hex[:8]}@example.com"
    session = await container.auth.sign_up(email, "Test-password-123")
    try:
        assert (await container.auth.verify_token(session.access_token)).email == email
    finally:
        sb = await create_service_client(get_settings())
        uid = str(session.user.id)
        await sb.table("organizations").delete().eq("id", uid).execute()
        await sb.table("users").delete().eq("id", uid).execute()
        await sb.auth.admin.delete_user(uid)


async def test_chats_and_messages_roundtrip_and_cascade(container: Container, user) -> None:  # type: ignore[no-untyped-def]
    from app.domain.models import ChatMessage

    c = container
    group = await c.groups.create(user, "chat-it", "")
    first = await c.chats.create(user, group.id, "New chat", None)
    second = await c.chats.create(user, group.id, "New chat", None)
    msg = ChatMessage(
        id=uuid4(), chat_id=first.id, owner_id=user, role="assistant",
        content="hi", sources=[{"index": 1, "filename": "a.txt", "page": 2}], error=None,
    )  # fmt: skip
    await c.chats.add_message(msg)

    chats = await c.chats.list_by_group(user, group.id)
    assert [x.id for x in chats] == [first.id, second.id]  # the one with activity is first
    (stored,) = await c.chats.list_messages(user, first.id)
    assert stored.sources[0]["page"] == 2

    renamed = await c.chats.update(user, second.id, title="Exam prep", agent_config_id=None)
    assert renamed and renamed.title == "Exam prep"
    assert await c.chats.delete(user, first.id)
    assert await c.chats.list_messages(user, first.id) == []  # messages went with the chat

    assert await c.groups.delete(group.id)  # chats go with the group
    assert await c.chats.get(user, second.id) is None
