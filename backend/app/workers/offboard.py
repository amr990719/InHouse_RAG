"""Tenant offboarding: vectors, stored files, then rows. Idempotent, so a retry after a partial run
finishes the job. Never reads content, only deletes."""

from uuid import UUID

from app.domain.models import OutboxEvent
from app.ports.repositories import DocumentRepo, GroupRepo
from app.ports.tenancy import FilesFactory, TenantResolver, VectorStoreFactory
from app.workers.outbox import Handler


def tenant_offboarding_handler(
    groups: GroupRepo,
    documents: DocumentRepo,
    tenants: TenantResolver,
    vectors: VectorStoreFactory,
    files: FilesFactory,
) -> Handler:
    async def handle(event: OutboxEvent) -> None:
        tenant_id = UUID(event.payload["tenant_id"])
        ctx = await tenants.resolve(tenant_id, allow_suspended=True, fresh=True)
        if ctx.status != "deleting":
            return  # resumed or never offboarded: do not delete anything
        for _, v in await vectors.for_tenant_all(ctx):
            await v.delete_all()
        bound = files.for_tenant(ctx)
        for group in await groups.list_by_orgs([tenant_id]):
            for doc in await documents.list_by_group(group.id):
                await bound.delete(doc.storage_path)
                await documents.purge(doc.id)
            await groups.delete(group.id)

    return handle
