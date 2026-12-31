"""Outbox worker: applies DB-recorded events to Qdrant and file storage, with retries.

Runs inside the backend process; no external queue. Uses ports only.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any
from uuid import UUID

from langchain_core.language_models import BaseChatModel

from app.domain.models import Document, DocumentStatus, OutboxEvent, OutboxEventType, utcnow
from app.domain.tenancy import DataSourceUnavailable, IsolationError, ModelUnavailable
from app.ports.repositories import DocumentEmbeddingRepo, DocumentRepo, GroupRepo, OutboxRepo
from app.ports.tenancy import FilesFactory, TenantResolver, VectorStoreFactory
from app.rag.autopilot import Autopilot, by_rule
from app.rag.blocks import read_document
from app.rag.ingest import ingest_document
from app.rag.parse import ParseError
from app.rag.recipes import Recipe
from app.rag.retrieval import EmbeddingRegistryPort

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
MODEL_MAX_ATTEMPTS = 8

Handler = Callable[[OutboxEvent], Awaitable[None]]


class OutboxWorker:
    def __init__(
        self,
        outbox: OutboxRepo,
        handlers: dict[OutboxEventType, Handler],
        *,
        batch: int = 10,
        max_attempts: int = MAX_ATTEMPTS,
        poll_seconds: float = 2.0,
    ) -> None:
        self.outbox, self.handlers = outbox, handlers
        self.batch, self.max_attempts, self.poll_seconds = batch, max_attempts, poll_seconds

    async def run_once(self) -> int:
        """Up to `batch` events, claimed one at a time: the lease of an event starts when its work
        starts, not while it waits behind others (testing a split can take minutes)."""
        done = 0
        while done < self.batch and (events := await self.outbox.claim(1, list(self.handlers))):
            event = events[0]
            done += 1
            try:
                await self.handlers[event.type](event)
                await self.outbox.complete(event.id)
            except Exception as e:
                if isinstance(e, ModelUnavailable):  # the handler gives up itself after 8 attempts
                    wait = min(30 * 2**event.attempts, 600)
                    give_up = False
                else:
                    wait = 5 * 2**event.attempts
                    give_up = event.attempts >= self.max_attempts
                retry_at = None if give_up else utcnow() + timedelta(seconds=wait)
                log.warning("outbox event %s failed (attempt %s): %s", event.id, event.attempts, e)
                await self.outbox.fail(event.id, str(e)[:500], retry_at)
        return done

    async def run_forever(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                busy = await self.run_once()
            except Exception:
                log.exception("outbox poll failed")
                busy = 0
            if not busy:
                try:
                    await asyncio.wait_for(stop.wait(), self.poll_seconds)
                except TimeoutError:
                    pass


def document_deleting_handler(
    documents: DocumentRepo,
    tenants: TenantResolver,
    vectors: VectorStoreFactory,
    files: FilesFactory,
) -> Handler:
    """Remove vector points and the stored file, then the DB row. Idempotent for retries.
    Runs for suspended tenants too."""

    async def handle(event: OutboxEvent) -> None:
        doc = await documents.get_any(UUID(event.payload["document_id"]))
        if doc is None:
            return
        _check_payload(event, doc.owner_id)
        ctx = await tenants.resolve(doc.owner_id, allow_suspended=True)
        for _, v in await vectors.for_tenant_all(ctx):
            await v.delete(document_id=doc.id)
        await files.for_tenant(ctx).delete(doc.storage_path)
        await documents.purge(doc.id)

    return handle


def _check_payload(event: OutboxEvent, tenant_id: UUID) -> None:
    claimed = event.payload.get("tenant_id")
    if claimed and claimed != str(tenant_id):
        raise IsolationError("event tenant does not match the document owner")


def document_uploaded_handler(
    documents: DocumentRepo,
    tenants: TenantResolver,
    vectors: VectorStoreFactory,
    files: FilesFactory,
    registry: EmbeddingRegistryPort,
    groups: GroupRepo,
    rows: DocumentEmbeddingRepo,
    structure: Callable[[], BaseChatModel] | None = None,
    outbox: OutboxRepo | None = None,
) -> Handler:
    """Index a document once per embedding model of its group. Bad files fail once; temporary
    errors are retried by the worker (models already done are skipped). With `models` in the
    payload (a model added to the group later) only those are indexed and the document stays
    searchable meanwhile. The tenant comes from the document's owner, not from the event.

    The document is split by its own structure and can be used at once. With an `outbox`, the
    chunking agent is then queued to look for something better (document_tune_handler)."""

    async def handle(event: OutboxEvent) -> None:
        doc = await documents.get_any(UUID(event.payload["document_id"]))
        only = event.payload.get("models")
        live = (DocumentStatus.UPLOADED, DocumentStatus.PROCESSING)
        if doc is None or (
            doc.status not in live and not (only and doc.status == DocumentStatus.INDEXED)
        ):
            return  # deleted meanwhile, or already done
        _check_payload(event, doc.owner_id)
        ctx = await tenants.resolve(doc.owner_id, allow_suspended=True)
        if ctx.status != "active":
            return  # suspended: not indexed (the document stays "uploaded")
        backfill = bool(only)
        if not backfill:
            await documents.set_status(doc.id, DocumentStatus.PROCESSING)
        catalog = await registry.for_tenant(ctx.tenant_id)
        group = await groups.get(doc.group_id)
        keys = list(
            (group.embedding_models if group else None)
            or [ctx.embedding_model or catalog.default.key]
        )
        done = {
            r.model_key
            for r in await rows.list_for_group(doc.group_id)
            if r.document_id == doc.id and r.status == "indexed"
        }
        retry = doc.status == DocumentStatus.PROCESSING  # a fresh upload or reindex redoes all
        shared: dict[str, Any] = {}
        # A split that tested better for this document is kept when it is indexed again.
        improved = (doc.index_report or {}).get("status") == "improved"
        recipe = Recipe.of(doc.index_report["recipe"]) if improved and doc.index_report else None
        for key in keys:
            if (only and key not in only) or (retry and key in done):
                continue
            await rows.set(doc.id, doc.group_id, key, "pending")
            spec = catalog.spec(key)
            if spec is None:
                if event.attempts >= MODEL_MAX_ATTEMPTS:
                    await rows.set(
                        doc.id, doc.group_id, key, "failed", "This model is not available."
                    )
                    continue
                raise ModelUnavailable(f"unknown embedding model {key}")  # retried later
            try:
                tenant_vectors = await vectors.for_tenant(ctx, spec)
                await ingest_document(
                    doc,
                    files=files.for_tenant(ctx),
                    vectors=tenant_vectors,
                    embeddings=catalog.embeddings(spec.key),
                    structure=structure,
                    shared=shared,
                    recipe=recipe,
                )
            except ParseError as e:  # the file itself is bad: no model can read it
                for k in keys:
                    await rows.set(doc.id, doc.group_id, k, "failed", str(e))
                if not backfill:
                    await documents.set_status(doc.id, DocumentStatus.FAILED, str(e))
                return
            except Exception as e:
                if event.attempts < MAX_ATTEMPTS:
                    raise  # stays "processing" and is retried; nothing is written elsewhere
                reason = (
                    "Your data source is not reachable."
                    if isinstance(e, DataSourceUnavailable)
                    else "Indexing failed. Please upload the file again."
                )
                await rows.set(doc.id, doc.group_id, key, "failed", reason)
                continue
            current = await documents.get_any(doc.id)
            if current is None or current.status in (
                DocumentStatus.DELETING,
                DocumentStatus.DELETED,
            ):
                await tenant_vectors.delete(document_id=doc.id)  # deleted while indexing
                return
            await rows.set(doc.id, doc.group_id, key, "indexed")
        if backfill:
            return
        mine = [r for r in await rows.list_for_group(doc.group_id) if r.document_id == doc.id]
        if any(r.status == "indexed" for r in mine):
            if not improved and "parsed" in shared:
                report = by_rule(shared["parsed"]).report
                await documents.set_index_report(doc.id, {**report, "testing": outbox is not None})
                if outbox is not None:
                    await outbox.enqueue(
                        OutboxEventType.DOCUMENT_TUNE,
                        {"document_id": str(doc.id), "tenant_id": str(doc.owner_id)},
                    )
            await documents.set_status(doc.id, DocumentStatus.INDEXED)
        else:
            reason = next((r.error for r in mine if r.error), "Indexing failed.")
            await documents.set_status(doc.id, DocumentStatus.FAILED, reason)

    return handle


def document_tune_handler(
    documents: DocumentRepo,
    tenants: TenantResolver,
    vectors: VectorStoreFactory,
    files: FilesFactory,
    registry: EmbeddingRegistryPort,
    groups: GroupRepo,
    model_for: Callable[[UUID], Awaitable[tuple[BaseChatModel, str] | None]],
    structure: Callable[[], BaseChatModel] | None = None,
    *,
    questions: int = 24,
    max_seconds: float = 240,
) -> Handler:
    """The chunking agent for one indexed document. The document stays searchable all the time; it
    is only indexed again when another split tested better. Whatever goes wrong here costs the
    test, never the document: the split by structure stays and the report says why."""

    async def handle(event: OutboxEvent) -> None:
        doc = await documents.get_any(UUID(event.payload["document_id"]))
        if doc is None or doc.status != DocumentStatus.INDEXED:
            return  # deleted, or being indexed again (which queues its own test)
        _check_payload(event, doc.owner_id)
        ctx = await tenants.resolve(doc.owner_id, allow_suspended=True)
        group = await groups.get(doc.group_id)
        if ctx.status != "active" or group is None:
            return
        data = await files.for_tenant(ctx).get(doc.storage_path)
        parsed = await asyncio.to_thread(read_document, data, doc.filename)
        catalog = await registry.for_tenant(ctx.tenant_id)
        keys = list(group.embedding_models or [ctx.embedding_model or catalog.default.key])
        found = await model_for(ctx.tenant_id)
        if found is None:
            note = "No model is allowed to read this company's documents for tests."
            await documents.set_index_report(doc.id, by_rule(parsed, note).report)
            return
        model, model_name = found
        before = Recipe.of(doc.index_report["recipe"]) if doc.index_report else None

        async def step(text: str) -> None:
            now = {**(doc.index_report or by_rule(parsed).report), "testing": True, "step": text}
            await documents.set_index_report(doc.id, now)

        try:
            agent = Autopilot(
                model, catalog.embeddings(keys[0]), questions=questions, max_seconds=max_seconds
            )
            result = await asyncio.wait_for(agent.run(parsed, step), max_seconds + 60)
        except Exception as e:
            log.warning("chunking agent stopped for document %s: %s", doc.id, e)
            note = (
                "The test took too long on this computer."
                if isinstance(e, TimeoutError)
                else "The model that writes the test questions could not be reached."
            )
            await documents.set_index_report(doc.id, by_rule(parsed, note).report)
            return
        now = await documents.get_any(doc.id)
        if now is None or now.status != DocumentStatus.INDEXED:
            return  # being indexed again or deleted since: that work has the last word
        if before is not None and result.recipe != before:
            shared: dict[str, Any] = {"parsed": parsed}
            for key in keys:
                spec = catalog.spec(key)
                if spec is not None:
                    await _reindex(doc, ctx, vectors, files, catalog, spec, structure, shared,
                                   result.recipe)  # fmt: skip
            if await _gone(documents, doc):  # deleted meanwhile: take the new pieces out again
                for _, v in await vectors.for_tenant_all(ctx):
                    await v.delete(document_id=doc.id)
                return
        await documents.set_index_report(
            doc.id, {**result.report, "model": model_name, "at": utcnow().isoformat()}
        )

    return handle


async def _gone(documents: DocumentRepo, doc: Document) -> bool:
    now = await documents.get_any(doc.id)
    return now is None or now.status in (DocumentStatus.DELETING, DocumentStatus.DELETED)


async def _reindex(
    doc: Document, ctx: Any, vectors: VectorStoreFactory, files: FilesFactory, catalog: Any,
    spec: Any, structure: Callable[[], BaseChatModel] | None, shared: dict[str, Any],
    recipe: Recipe,
) -> None:  # fmt: skip
    await ingest_document(
        doc,
        files=files.for_tenant(ctx),
        vectors=await vectors.for_tenant(ctx, spec),
        embeddings=catalog.embeddings(spec.key),
        structure=structure,
        shared=shared,
        recipe=recipe,
    )
