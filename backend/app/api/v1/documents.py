from datetime import datetime
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, Document, DocumentStatus, Level
from app.services.documents import InvalidUpload, TooLarge

router = APIRouter(tags=["documents"])


class DocumentOut(BaseModel):
    id: UUID
    group_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    created_at: datetime

    @classmethod
    def of(cls, d: Document) -> "DocumentOut":
        return cls(
            id=d.id,
            group_id=d.group_id,
            filename=d.filename,
            content_type=d.content_type,
            size_bytes=d.size_bytes,
            status=d.status,
            error=d.error,
            created_at=d.created_at,
        )


@router.post("/groups/{group_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    group_id: UUID,
    file: UploadFile,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> DocumentOut:
    """Stores the file and queues indexing. Poll the list for status (uploaded -> indexed)."""
    limit = c.document_service.max_bytes
    # Expo (React Native) percent-encodes file names in multipart uploads; browsers do not.
    data = await file.read(limit + 1)
    try:
        doc = await c.document_service.upload(user.id, group_id, unquote(file.filename or ""), data)
    except TooLarge as e:
        raise HTTPException(413, str(e)) from None
    except InvalidUpload as e:
        raise HTTPException(400, str(e)) from None
    return DocumentOut.of(doc)


@router.get("/groups/{group_id}/documents", response_model=list[DocumentOut])
async def list_documents(
    group_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> list[DocumentOut]:
    return [DocumentOut.of(d) for d in await c.document_service.list(user.id, group_id)]


@router.post("/groups/{group_id}/reindex", status_code=202)
async def reindex_group(
    group_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> dict[str, int]:
    """Admin choice: index this group again with the company's current embedding model."""
    group, _ = await c.access.group(user.id, group_id, Level.WRITE)
    n = await c.document_service.requeue_group(user.id, group_id)
    await c.audit.add(
        user.id, "group.reindex", group.owner_id, {"group": str(group_id), "queued": n}
    )
    return {"queued": n}


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> None:
    """Marks the document as deleting; vectors and the file are removed in the background."""
    await c.document_service.delete(user.id, document_id)
