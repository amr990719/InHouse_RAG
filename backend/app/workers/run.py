import asyncio

from app.container import Container
from app.domain.models import OutboxEventType
from app.workers.offboard import tenant_offboarding_handler
from app.workers.outbox import (
    Handler,
    OutboxWorker,
    document_deleting_handler,
    document_tune_handler,
    document_uploaded_handler,
)


def build_worker(c: Container) -> OutboxWorker:
    return OutboxWorker(c.outbox, build_handlers(c))


async def run_workers(c: Container, stop: asyncio.Event) -> None:
    """One worker for uploads and deletes, one for the chunking agent: testing a split takes
    minutes, and a new upload must not wait for it."""
    handlers = build_handlers(c)
    tune = {OutboxEventType.DOCUMENT_TUNE: handlers.pop(OutboxEventType.DOCUMENT_TUNE)}
    await asyncio.gather(
        OutboxWorker(c.outbox, handlers).run_forever(stop),
        OutboxWorker(c.outbox, tune).run_forever(stop),
    )


def build_handlers(c: Container) -> dict[OutboxEventType, Handler]:
    return {
        OutboxEventType.DOCUMENT_UPLOADED: document_uploaded_handler(
            c.documents,
            c.tenants,
            c.vectors,
            c.files,
            c.embedding_registry,
            c.groups,
            c.doc_embeddings,
            c.structure_model,
            c.outbox if c.tuning.enabled else None,
        ),
        OutboxEventType.DOCUMENT_TUNE: document_tune_handler(
            c.documents,
            c.tenants,
            c.vectors,
            c.files,
            c.embedding_registry,
            c.groups,
            c.tuning.model_for,
            c.structure_model,
            questions=c.tuning.questions,
            max_seconds=c.tuning.max_seconds,
        ),
        OutboxEventType.DOCUMENT_DELETING: document_deleting_handler(
            c.documents, c.tenants, c.vectors, c.files
        ),
        OutboxEventType.TENANT_OFFBOARDING: tenant_offboarding_handler(
            c.groups, c.documents, c.tenants, c.vectors, c.files
        ),
    }
