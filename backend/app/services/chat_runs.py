"""Writes chat answers in the background, so leaving the chat does not stop them.

The answer is a task that belongs to the server, not to the HTTP request. The message row is
created as "generating" and its text is saved while it grows, so a client that comes back later
(or from another device) reads the same message and sees it finish. A heartbeat on the row tells
a message that is still being written from one whose server died.
"""

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any
from uuid import UUID

from app.agents.errors import AgentError
from app.domain.models import ChatMessage, utcnow
from app.ports.repositories import ChatRepo

log = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 15
STALE_AFTER = timedelta(seconds=HEARTBEAT_SECONDS * 4)  # a few missed heartbeats
SAVE_EVERY_SECONDS = 1.0
INTERRUPTED = "The answer was interrupted. Please ask again."

Event = dict[str, Any] | None  # None ends the stream


class ChatRunner:
    def __init__(self, chats: ChatRepo, graph: Any) -> None:
        self._chats, self._graph = chats, graph
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._live: dict[UUID, asyncio.Queue[Event]] = {}  # only while a client is connected
        self._closing = False

    def start(
        self, owner_id: UUID, message: ChatMessage, state: dict[str, Any]
    ) -> asyncio.Queue[Event]:
        """Starts writing `message` (already saved as "generating"). The queue carries live events
        for one connected client; nobody has to read it."""
        queue: asyncio.Queue[Event] = asyncio.Queue()
        self._live[message.id] = queue
        task = asyncio.create_task(self._run(owner_id, message, state))
        self._tasks[message.id] = task  # a reference, or the task could be garbage collected
        task.add_done_callback(lambda _: self._tasks.pop(message.id, None))
        return queue

    def detach(self, message_id: UUID) -> None:
        """The client left. The answer keeps being written."""
        self._live.pop(message_id, None)

    async def stop(self, message_ids: list[UUID]) -> None:
        """The user pressed Stop: what is written so far stays as the answer."""
        tasks = [t for m in message_ids if (t := self._tasks.get(m))]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def wait(self, message_id: UUID) -> None:
        if task := self._tasks.get(message_id):
            await asyncio.gather(task, return_exceptions=True)

    async def close(self) -> None:
        self._closing = True
        await self.stop(list(self._tasks))

    async def settle_stale(self, owner_id: UUID, messages: list[ChatMessage]) -> list[ChatMessage]:
        """Messages stuck as "generating" (their server died) become an error instead of spinning
        forever. A heartbeat keeps live ones fresh."""
        out: list[ChatMessage] = []
        for m in messages:
            if m.status == "generating" and utcnow() - m.updated_at > STALE_AFTER:
                await self._chats.update_message(
                    owner_id, m.id, error=m.error or INTERRUPTED, status="done"
                )
                m = m.model_copy(update={"error": m.error or INTERRUPTED, "status": "done"})
            out.append(m)
        return out

    def _push(self, message_id: UUID, event: Event) -> None:
        if queue := self._live.get(message_id):
            queue.put_nowait(event)

    async def _heartbeat(self, owner_id: UUID, message_id: UUID) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            await self._chats.update_message(owner_id, message_id)

    async def _run(self, owner_id: UUID, message: ChatMessage, state: dict[str, Any]) -> None:
        message_id = message.id
        answer: list[str] = []
        sources: list[dict[str, Any]] = []
        error: str | None = None
        saved = time.monotonic()
        beat = asyncio.create_task(self._heartbeat(owner_id, message_id))
        try:
            async for ev in self._graph.astream(state, stream_mode="custom"):
                if ev["type"] == "folders":
                    # Before any text is saved or shown, so a chat can always be hidden from
                    # someone who loses access to a folder it used.
                    await self._chats.add_used_groups(
                        owner_id, message.chat_id, [UUID(i) for i in ev["ids"]]
                    )
                    continue
                if ev["type"] == "token":
                    answer.append(ev["text"])
                    if time.monotonic() - saved >= SAVE_EVERY_SECONDS:
                        saved = time.monotonic()
                        await self._chats.update_message(
                            owner_id, message_id, content="".join(answer)
                        )
                elif ev["type"] == "sources":
                    sources = ev["sources"]
                self._push(message_id, ev)
            self._push(message_id, {"type": "done"})
        except AgentError as e:
            error = str(e)
            self._push(message_id, {"type": "error", "detail": error, "code": e.code})
        except asyncio.CancelledError:
            error = INTERRUPTED if self._closing else None  # a user's Stop keeps the partial text
            self._push(message_id, {"type": "done"})
        except Exception:
            log.exception("chat failed")
            error = "Something went wrong. Please try again."
            self._push(message_id, {"type": "error", "detail": error, "code": "internal"})
        finally:
            beat.cancel()
            queue = self._live.pop(message_id, None)
            try:
                await asyncio.shield(
                    self._chats.update_message(
                        owner_id,
                        message_id,
                        content="".join(answer),
                        sources=sources,
                        error=error,
                        status="done",
                    )
                )
            finally:
                if queue:
                    queue.put_nowait(None)  # ends the connected client's stream
