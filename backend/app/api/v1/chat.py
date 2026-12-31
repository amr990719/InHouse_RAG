import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import DEFAULT_CHAT_TITLE, AuthenticatedUser, Chat, ChatMessage, Level
from app.services.access import NotFound

router = APIRouter(tags=["chat"])

TITLE_CHARS = 60
HISTORY_TURNS = 12  # the graph trims further to what fits the model


class ChatOut(BaseModel):
    id: UUID
    group_id: UUID | None  # null: a chat with everything the user may read
    title: str
    agent_id: UUID | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, c: Chat) -> "ChatOut":
        return cls(
            id=c.id,
            group_id=c.group_id,
            title=c.title,
            agent_id=c.agent_config_id,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


class MessageOut(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    sources: list[dict[str, Any]]
    error: str | None
    status: Literal["generating", "done"]  # "generating": still being written, check back
    created_at: datetime

    @classmethod
    def of(cls, m: ChatMessage) -> "MessageOut":
        return cls(
            id=m.id,
            role=m.role,
            content=m.content,
            sources=m.sources,
            error=m.error,
            status=m.status,
            created_at=m.created_at,
        )


class ChatDetail(ChatOut):
    messages: list[MessageOut]


class ChatCreate(BaseModel):
    agent_id: UUID | None = None


class ChatUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    agent_id: UUID | None = None


class MessageIn(BaseModel):
    message: str = Field(max_length=8000)
    agent_id: UUID | None = None  # the model for this message; remembered for the chat


@router.get("/groups/{group_id}/chats", response_model=list[ChatOut])
async def list_chats(
    group_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[ChatOut]:
    await c.access.group(user.id, group_id, Level.READ)
    return [ChatOut.of(x) for x in await c.chats.list_by_group(user.id, group_id)]


@router.post("/groups/{group_id}/chats", response_model=ChatOut, status_code=201)
async def create_chat(
    group_id: UUID,
    body: ChatCreate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> ChatOut:
    """A new, empty chat. Any number of chats can exist for the same note group."""
    await c.access.chat_group(user.id, group_id)
    chat = await c.chats.create(user.id, group_id, DEFAULT_CHAT_TITLE, body.agent_id)
    return ChatOut.of(chat)


@router.get("/orgs/{org_id}/chats", response_model=list[ChatOut])
async def list_workspace_chats(
    org_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[ChatOut]:
    """The caller's chats over all their folders. One that used a folder they may no longer read
    is left out."""
    await c.access.org_role(user.id, org_id)
    readable = {g.id for g in await c.access.readable(user.id, org_id)}
    chats = await c.chats.list_by_org(user.id, org_id)
    return [ChatOut.of(x) for x in chats if readable.issuperset(x.used_group_ids)]


@router.post("/orgs/{org_id}/chats", response_model=ChatOut, status_code=201)
async def create_workspace_chat(
    org_id: UUID,
    body: ChatCreate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> ChatOut:
    """A new chat with every folder the caller may read. Which ones is decided again for every
    message, on the server."""
    await c.access.chat_org(user.id, org_id)
    chat = await c.chats.create(user.id, None, DEFAULT_CHAT_TITLE, body.agent_id, org_id)
    return ChatOut.of(chat)


async def _open(c: Container, user_id: UUID, chat_id: UUID) -> Chat:
    """The user's own chat, if they may still read everything it is based on."""
    chat = await c.chats.get(user_id, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found.")
    if chat.group_id is not None:
        await c.access.group(user_id, chat.group_id, Level.READ)
        return chat
    if chat.org_id is None:
        raise NotFound
    await c.access.org_role(user_id, chat.org_id)
    readable = {g.id for g in await c.access.readable(user_id, chat.org_id)}
    if not readable.issuperset(chat.used_group_ids):
        raise NotFound
    return chat


@router.get("/chats/{chat_id}", response_model=ChatDetail)
async def get_chat(
    chat_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> ChatDetail:
    chat = await _open(c, user.id, chat_id)  # revoked access hides old chats too
    messages = await c.runner.settle_stale(user.id, await c.chats.list_messages(user.id, chat_id))
    return ChatDetail(
        **ChatOut.of(chat).model_dump(), messages=[MessageOut.of(m) for m in messages]
    )


@router.patch("/chats/{chat_id}", response_model=ChatOut)
async def update_chat(
    chat_id: UUID,
    body: ChatUpdate,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> ChatOut:
    await _open(c, user.id, chat_id)
    chat = await c.chats.update(
        user.id, chat_id, title=body.title and body.title.strip(), agent_config_id=body.agent_id
    )
    if chat is None:
        raise HTTPException(404, "Chat not found.")
    return ChatOut.of(chat)


@router.delete("/chats/{chat_id}", status_code=204)
async def delete_chat(
    chat_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    if not await c.chats.delete(user.id, chat_id):
        raise HTTPException(404, "Chat not found.")


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/chats/{chat_id}/stop", status_code=204)
async def stop_answer(
    chat_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    """Stops the answer being written. What is written so far stays as the answer."""
    if await c.chats.get(user.id, chat_id) is None:
        raise HTTPException(404, "Chat not found.")
    messages = await c.chats.list_messages(user.id, chat_id)
    await c.runner.stop([m.id for m in messages if m.status == "generating"])


@router.post("/chats/{chat_id}/messages")
async def send_message(
    chat_id: UUID,
    body: MessageIn,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> StreamingResponse:
    """Adds a message and streams the answer as server-sent events.

    Events: `title` (when the chat is named from its first message), `token` (many), `sources`
    (once, cited excerpts), `notice`, `error` (with a `code`), `done`. The answer is written by a
    background task: if the client disconnects it keeps going and is saved, and the message shows
    `status: "generating"` in GET /chats/{id} until it is complete.
    """
    chat = await _open(c, user.id, chat_id)
    # Checked on every message, so a change on the Access page applies to the next question.
    if chat.group_id is not None:
        folders = [await c.access.chat_group(user.id, chat.group_id)]
        org_id = folders[0].owner_id
    else:
        assert chat.org_id is not None  # _open checked it
        org_id = chat.org_id
        folders = await c.access.chat_org(user.id, org_id)

    await c.tenants.resolve(org_id, fresh=True)  # suspension applies to the next message

    earlier = await c.runner.settle_stale(user.id, await c.chats.list_messages(user.id, chat_id))
    if any(m.status == "generating" for m in earlier):
        raise HTTPException(409, "The previous answer is still being written.")
    agent_id = body.agent_id or chat.agent_config_id
    previous = [
        {"role": m.role, "content": m.content}
        for m in earlier[-HISTORY_TURNS:]
        if m.content and not m.error
    ]
    await c.chats.add_message(
        ChatMessage(
            id=uuid4(), chat_id=chat_id, owner_id=user.id, role="user", content=body.message
        )
    )
    answer = await c.chats.add_message(
        ChatMessage(
            id=uuid4(),
            chat_id=chat_id,
            owner_id=user.id,
            role="assistant",
            content="",
            status="generating",
        )
    )
    new_title = (
        " ".join(body.message.split())[:TITLE_CHARS] if chat.title == DEFAULT_CHAT_TITLE else None
    )
    changed_agent = body.agent_id if body.agent_id != chat.agent_config_id else None
    if new_title or changed_agent:
        await c.chats.update(user.id, chat_id, title=new_title, agent_config_id=changed_agent)

    queue = c.runner.start(
        user.id,
        answer,
        {
            "question": body.message,
            "history": previous,
            "user_id": user.id,
            "org_id": org_id,
            "group_id": chat.group_id,
            "folders": {g.id: g.name for g in folders},
            "agent_id": agent_id,
        },
    )

    async def events() -> AsyncIterator[str]:
        try:
            if new_title:
                yield _sse("title", {"title": new_title})
            while (ev := await queue.get()) is not None:
                yield _sse(ev["type"], ev)
        finally:
            c.runner.detach(answer.id)  # leaving does not stop the answer

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
