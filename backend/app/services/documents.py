import re
from pathlib import Path
from uuid import UUID, uuid4

from app.domain.billing import Limit
from app.domain.models import Document, Level, document_path
from app.ports.repositories import DocumentRepo
from app.ports.tenancy import FilesFactory, TenantResolver
from app.rag.parse import ALLOWED_EXTENSIONS
from app.services.access import AccessService, NotFound
from app.services.plans import MB, PlanService


class InvalidUpload(Exception):
    """Message is safe to show to the user."""


class TooLarge(InvalidUpload):
    pass


class DocumentService:
    def __init__(
        self,
        access: AccessService,
        documents: DocumentRepo,
        tenants: TenantResolver,
        files: FilesFactory,
        max_bytes: int,
        plans: PlanService | None = None,
    ) -> None:
        self._access, self._documents = access, documents
        self._tenants, self._files = tenants, files
        self.max_bytes = max_bytes
        self._plans = plans

    async def upload(self, user_id: UUID, group_id: UUID, filename: str, data: bytes) -> Document:
        group, _ = await self._access.group(user_id, group_id, Level.WRITE)
        files = self._files.for_tenant(
            await self._tenants.resolve(group.owner_id, fresh=True)
        )  # 403 if suspended
        name = Path(filename).name or "document"
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise InvalidUpload("Only PDF, Word (.docx), .csv, .txt and .md files are supported.")
        if not data:
            raise InvalidUpload("The file is empty.")
        if len(data) > self.max_bytes:
            raise TooLarge(f"The file is larger than {self.max_bytes // (1024 * 1024)} MB.")

        if self._plans:
            await self._plans.check(group.owner_id, Limit.DOCUMENTS)
            await self._plans.check(group.owner_id, Limit.STORAGE_MB, len(data) / MB)
        doc_id = uuid4()
        path = document_path(group.owner_id, group_id, doc_id, re.sub(r"\W", "", ext) or "bin")
        await files.put(path, data, ALLOWED_EXTENSIONS[ext])
        try:
            return await self._documents.create_with_event(
                Document(
                    id=doc_id,
                    owner_id=group.owner_id,
                    group_id=group_id,
                    filename=name[:255],
                    content_type=ALLOWED_EXTENSIONS[ext],
                    size_bytes=len(data),
                    storage_path=path,
                )
            )
        except Exception:
            await files.delete(path)  # do not leave an orphan file behind
            raise

    async def list(self, user_id: UUID, group_id: UUID) -> list[Document]:
        await self._access.group(user_id, group_id, Level.READ)
        return await self._documents.list_by_group(group_id)

    async def requeue_group(self, user_id: UUID, group_id: UUID) -> int:
        """Index this group's documents again with the company's current model (admins only)."""
        await self._access.group(user_id, group_id, Level.WRITE)
        return await self._documents.requeue_group(group_id)

    async def report(self, user_id: UUID, document_id: UUID) -> Document:
        """The document with its index report, for anyone who may read it (it holds quotes)."""
        doc = await self._documents.get(document_id)
        if doc is None:
            raise NotFound
        await self._access.group(user_id, doc.group_id, Level.READ)
        return doc

    async def delete(self, user_id: UUID, document_id: UUID) -> None:
        doc = await self._documents.get(document_id)
        if doc is None:
            raise NotFound
        await self._access.group(user_id, doc.group_id, Level.WRITE)
        if not await self._documents.mark_deleting_with_event(document_id):
            raise NotFound

    async def requeue_tenant(self, tenant_id: UUID) -> int:
        """Index this tenant's indexed/failed documents again (with its current embedding model)."""
        return await self._documents.requeue_tenant(tenant_id)
