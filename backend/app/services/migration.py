from dataclasses import dataclass, field
from uuid import UUID

from app.domain.models import DocumentStatus, SearchFilters
from app.ports.repositories import DocumentRepo, GroupRepo
from app.ports.tenancy import TenantVectors
from app.ports.vector_store import VectorStore

IN_FLIGHT = (DocumentStatus.UPLOADED, DocumentStatus.PROCESSING)


@dataclass
class MigrationReport:
    tenant_id: UUID
    source: int = 0  # the tenant's points in the legacy collection before the run
    copied: int = 0
    destination: int = 0
    deleted: bool = False
    blocked: list[str] = field(default_factory=list)  # documents still uploaded/processing
    error: str | None = None


async def migrate_tenant(
    legacy: VectorStore,
    legacy_collection: str,
    dest: TenantVectors,
    groups: GroupRepo,
    documents: DocumentRepo,
    tenant_id: UUID,
    *,
    delete_source: bool = False,
    force: bool = False,
    batch: int = 200,
) -> MigrationReport:
    """Copies one tenant's points from the shared legacy collection into its own, with the same
    point ids (re-running overwrites, never duplicates). Never touches another tenant: the source
    scroll is filtered by owner and `dest` rejects foreign chunks. The legacy points are deleted
    only with `delete_source` and only after every source point id is present in the destination.
    Deletion is restricted to that verified source-id snapshot."""
    report = MigrationReport(tenant_id)
    if not force:
        for g in await groups.list_by_orgs([tenant_id]):
            for d in await documents.list_by_group(g.id):
                if d.status in IN_FLIGHT:
                    report.blocked.append(f"{d.id} {d.status.value}")
        if report.blocked:
            report.error = "documents are still being indexed (use --force to ignore)"
            return report
    if await legacy.dimensions(legacy_collection) is None:
        report.error = "no legacy collection"
        return report
    f = SearchFilters(owner_id=tenant_id)
    report.source = await legacy.count(legacy_collection, filters=f)
    source_ids: list[UUID] = []
    offset: object | None = None
    while True:
        chunks, offset = await legacy.scroll(
            legacy_collection, filters=f, limit=batch, offset=offset
        )
        if chunks:
            await dest.upsert(chunks)
            report.copied += len(chunks)
            source_ids.extend(chunk.chunk_id for chunk in chunks)
        if offset is None:
            break
    report.destination = await dest.count()
    if delete_source and not await dest.contains_ids(source_ids):
        report.error = "destination is missing source point ids; nothing deleted"
    elif delete_source:
        await legacy.delete_ids(legacy_collection, source_ids)
        report.deleted = True
    return report
