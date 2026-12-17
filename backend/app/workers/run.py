from app.container import Container
from app.domain.models import OutboxEventType
from app.workers.offboard import tenant_offboarding_handler
from app.workers.outbox import OutboxWorker, document_deleting_handler, document_uploaded_handler


def build_worker(c: Container) -> OutboxWorker:
    handlers = {
        OutboxEventType.DOCUMENT_UPLOADED: document_uploaded_handler(
            c.documents,
            c.tenants,
            c.vectors,
            c.files,
            c.embedding_registry,
            c.groups,
            c.doc_embeddings,
            c.structure_model,
        ),
        OutboxEventType.DOCUMENT_DELETING: document_deleting_handler(
            c.documents, c.tenants, c.vectors, c.files
        ),
        OutboxEventType.TENANT_OFFBOARDING: tenant_offboarding_handler(
            c.groups, c.documents, c.tenants, c.vectors, c.files
        ),
    }
    return OutboxWorker(c.outbox, handlers)
