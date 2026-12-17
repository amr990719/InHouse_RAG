import asyncio
from datetime import timedelta
from uuid import uuid4

from app.adapters.memory import repositories as mem
from app.agents.errors import AgentUnavailableError
from app.domain.models import ChatMessage, utcnow
from app.services.chat_runs import INTERRUPTED, STALE_AFTER, ChatRunner


class Graph:
    """Stands in for the chat graph: two tokens, optionally waiting between them."""

    def __init__(self, gate: asyncio.Event | None = None, fail: Exception | None = None) -> None:
        self.gate, self.fail = gate, fail

    async def astream(self, state, stream_mode):  # type: ignore[no-untyped-def]
        yield {"type": "token", "text": "Hello "}
        if self.gate:
            await self.gate.wait()
        if self.fail:
            raise self.fail
        yield {"type": "token", "text": "there"}
        yield {"type": "sources", "sources": [{"index": 1}]}


async def setup(graph: Graph):  # type: ignore[no-untyped-def]
    db = mem.MemoryDB()
    chats = mem.MemoryChatRepo(db)
    user = uuid4()
    chat = await chats.create(user, uuid4(), "t", None)
    msg = await chats.add_message(
        ChatMessage(
            id=uuid4(),
            chat_id=chat.id,
            owner_id=user,
            role="assistant",
            content="",
            status="generating",
        )  # fmt: skip
    )
    return chats, ChatRunner(chats, graph), user, chat, msg


async def stored(chats, user, chat):  # type: ignore[no-untyped-def]
    (m,) = await chats.list_messages(user, chat.id)
    return m


async def test_answer_is_finished_and_saved_after_the_client_left() -> None:
    chats, runner, user, chat, msg = await setup(Graph())
    runner.start(user, msg, {})
    runner.detach(msg.id)  # the user left the chat right away
    await runner.wait(msg.id)
    m = await stored(chats, user, chat)
    assert (m.content, m.status, m.error, m.sources) == (
        "Hello there",
        "done",
        None,
        [{"index": 1}],
    )


async def test_connected_client_gets_the_events_and_then_the_end() -> None:
    chats, runner, user, chat, msg = await setup(Graph())
    queue = runner.start(user, msg, {})
    events = []
    while (ev := await queue.get()) is not None:
        events.append(ev["type"])
    assert events == ["token", "token", "sources", "done"]


async def test_stop_keeps_what_was_written() -> None:
    gate = asyncio.Event()  # never opened: the model is "thinking"
    chats, runner, user, chat, msg = await setup(Graph(gate))
    queue = runner.start(user, msg, {})
    assert (await queue.get())["type"] == "token"  # type: ignore[index]
    await runner.stop([msg.id])
    m = await stored(chats, user, chat)
    assert (m.content, m.status, m.error) == ("Hello ", "done", None)


async def test_server_shutdown_marks_the_answer_interrupted() -> None:
    chats, runner, user, chat, msg = await setup(Graph(asyncio.Event()))
    queue = runner.start(user, msg, {})
    await queue.get()
    await runner.close()
    m = await stored(chats, user, chat)
    assert (m.status, m.error) == ("done", INTERRUPTED)


async def test_model_error_is_saved_with_the_partial_text() -> None:
    chats, runner, user, chat, msg = await setup(Graph(fail=AgentUnavailableError("down")))
    queue = runner.start(user, msg, {})
    events = []
    while (ev := await queue.get()) is not None:
        events.append(ev["type"])
    assert events == ["token", "error"]
    m = await stored(chats, user, chat)
    assert (m.content, m.status, m.error) == ("Hello ", "done", "down")


async def test_a_message_nobody_updates_any_more_becomes_an_error() -> None:
    chats, runner, user, chat, msg = await setup(Graph())
    old = msg.model_copy(update={"updated_at": utcnow() - STALE_AFTER - timedelta(seconds=1)})
    (settled,) = await runner.settle_stale(user, [old])
    assert (settled.status, settled.error) == ("done", INTERRUPTED)
    fresh = await runner.settle_stale(user, [msg])
    assert fresh[0].status == "generating"  # still being written: left alone
