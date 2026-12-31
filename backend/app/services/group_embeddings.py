"""Which embedding models a note group is indexed and searched with.

Each group has its own set of models (null = the company's default). Every document of the group
has one collection copy per model; models can be added later (the existing documents are indexed
for that model only) or removed (that model's vectors of this group are deleted)."""

import asyncio
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.domain.models import (
    Document,
    DocumentStatus,
    Group,
    Level,
    OutboxEventType,
    Visibility,
)
from app.ports.repositories import DocumentEmbeddingRepo, DocumentRepo, GroupRepo, OutboxRepo
from app.ports.tenancy import TenantResolver, VectorStoreFactory
from app.rag.retrieval import EmbeddingRegistryPort
from app.services.access import AccessService

MAX_GROUP_MODELS = 5
_LIVE = (DocumentStatus.UPLOADED, DocumentStatus.PROCESSING, DocumentStatus.INDEXED)


class GroupEmbeddingError(Exception):
    """Message is safe to show to the user."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class ModelState:
    key: str
    model: str
    status: Literal["ready", "building", "failed"]
    indexed: int
    total: int
    error: str | None


class GroupEmbeddingService:
    def __init__(
        self,
        groups: GroupRepo,
        documents: DocumentRepo,
        rows: DocumentEmbeddingRepo,
        tenants: TenantResolver,
        registry: EmbeddingRegistryPort,
        vectors: VectorStoreFactory,
        outbox: OutboxRepo,
        access: AccessService,
    ) -> None:
        self._groups, self._documents, self._rows = groups, documents, rows
        self._tenants, self._registry, self._vectors = tenants, registry, vectors
        self._outbox, self._access = outbox, access

    async def default_key(self, tenant_id: UUID) -> str:
        ctx = await self._tenants.resolve(tenant_id, allow_suspended=True)
        return ctx.embedding_model or (await self._registry.for_tenant(tenant_id)).default.key

    async def keys(self, group: Group) -> list[str]:
        return list(group.embedding_models or [await self.default_key(group.owner_id)])

    async def keys_for(self, group_id: UUID) -> list[str] | None:
        g = await self._groups.get(group_id)
        return None if g is None else await self.keys(g)

    async def _check(self, tenant_id: UUID, keys: list[str]) -> None:
        catalog = await self._registry.for_tenant(tenant_id)
        for k in keys:
            if catalog.spec(k) is None:
                raise GroupEmbeddingError(422, f"Unknown or unavailable embedding model: {k}")
        if len(set(keys)) != len(keys) or not 1 <= len(keys) <= MAX_GROUP_MODELS:
            raise GroupEmbeddingError(422, f"Pick 1 to {MAX_GROUP_MODELS} different models.")

    async def create_group(
        self,
        org_id: UUID,
        name: str,
        description: str,
        keys: list[str] | None,
        *,
        visibility: Visibility = Visibility.COMPANY,
        private_to: UUID | None = None,
    ) -> Group:
        keys = keys or [await self.default_key(org_id)]
        await self._check(org_id, keys)
        return await self._groups.create(
            org_id, name, description, keys, visibility=visibility, private_to=private_to
        )

    async def _editable(self, user_id: UUID, group_id: UUID) -> Group:
        """Search models cost storage and may send text out, so only admins choose them."""
        group, _ = await self._access.group(user_id, group_id, Level.WRITE)
        if group.visibility == Visibility.PRIVATE:
            raise GroupEmbeddingError(403, "Private folders use the company's search model.")
        return group

    async def states(self, group: Group) -> list[ModelState]:
        catalog = await self._registry.for_tenant(group.owner_id)
        docs = [d for d in await self._documents.list_by_group(group.id) if d.status in _LIVE]
        live = {d.id for d in docs}
        queued = {d.id for d in docs if d.status != DocumentStatus.INDEXED}  # still being indexed
        rows = [r for r in await self._rows.list_for_group(group.id) if r.document_id in live]
        out: list[ModelState] = []
        for key in await self.keys(group):
            mine = {r.document_id: r for r in rows if r.model_key == key}
            done = sum(r.status == "indexed" for r in mine.values())
            waiting = queued | {i for i, r in mine.items() if r.status == "pending"}
            waiting -= {i for i, r in mine.items() if r.status == "indexed"}
            if done == len(live):
                status: Literal["ready", "building", "failed"] = "ready"
                error = None
            elif waiting:
                status, error = "building", None
            else:  # nothing is running and some documents have no copy in this model
                status = "failed"
                error = next((r.error for r in mine.values() if r.error), None) or (
                    f"{len(live) - done} document(s) are not indexed in this model. Retry to fix."
                )
            spec = catalog.spec(key)
            out.append(ModelState(key, spec.model if spec else key, status, done, len(live), error))
        return out

    async def backfill(self, org_id: UUID) -> tuple[int, int]:
        """One-off for data indexed before groups had model sets: record which collections hold
        each indexed document and set each group's models from that. Returns (groups, documents).
        Safe to repeat; reads vector counts only."""
        ctx = await self._tenants.resolve(org_id, allow_suspended=True)
        every = await self._vectors.for_tenant_all(ctx)
        n_groups = n_docs = 0
        for group in await self._groups.list_by_orgs([org_id]):
            found: set[str] = set()
            for doc in await self._documents.list_by_group(group.id):
                if doc.status != DocumentStatus.INDEXED:
                    continue
                for key, v in every:
                    if await v.count(document_id=doc.id):
                        await self._rows.set(doc.id, group.id, key, "indexed")
                        found.add(key)
                        n_docs += 1
            if group.embedding_models is None:
                keys = [k for k, _ in every if k in found] or [await self.default_key(org_id)]
                await self._groups.set_embedding_models(group.id, keys)
                n_groups += 1
        return n_groups, n_docs

    async def add(self, user_id: UUID, group_id: UUID, key: str) -> int:
        group = await self._editable(user_id, group_id)
        keys = await self.keys(group)
        if key in keys:
            raise GroupEmbeddingError(409, "This group already uses that model.")
        await self._check(group.owner_id, [*keys, key])
        await self._groups.set_embedding_models(group.id, [*keys, key])
        done = [
            d
            for d in await self._documents.list_by_group(group.id)
            if d.status == DocumentStatus.INDEXED
        ]
        await asyncio.gather(*(self._queue(d, key) for d in done))
        return len(done)

    async def _queue(self, doc: Document, key: str) -> None:
        await self._rows.set(doc.id, doc.group_id, key, "pending")
        await self._outbox.enqueue(
            OutboxEventType.DOCUMENT_UPLOADED,
            {"document_id": str(doc.id), "tenant_id": str(doc.owner_id), "models": [key]},
        )

    async def remove(self, user_id: UUID, group_id: UUID, key: str) -> None:
        """Deletes this group's vectors in that model's collection. Other models are untouched."""
        group = await self._editable(user_id, group_id)
        keys = await self.keys(group)
        if key not in keys:
            raise GroupEmbeddingError(404, "This group does not use that model.")
        if len(keys) == 1:
            raise GroupEmbeddingError(409, "A group needs at least one model.")
        ctx = await self._tenants.resolve(group.owner_id, allow_suspended=True)
        found = dict(await self._vectors.for_tenant_all(ctx)).get(key)
        if found is not None:
            await found.delete(group_id=group.id)
        await self._rows.delete_group_model(group.id, key)
        await self._groups.set_embedding_models(group.id, [k for k in keys if k != key])
