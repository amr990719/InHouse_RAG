from datetime import datetime
from typing import Any, Literal
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel

from app.api.deps import current_user, get_container
from app.container import Container
from app.domain.models import AuthenticatedUser, Document, DocumentStatus, Level
from app.services.documents import InvalidUpload, TooLarge

router = APIRouter(tags=["documents"])


class SplitOut(BaseModel):
    """How the document was split, in short. Details: GET /documents/{id}/index-report."""

    label: str
    status: Literal["improved", "kept", "rule"]
    pieces: int
    testing: bool  # the chunking agent is still working on it
    step: str | None

    @classmethod
    def of(cls, report: dict[str, Any] | None) -> "SplitOut | None":
        if not report:
            return None
        return cls(
            label=report["recipe"]["label"],
            status=report["status"],
            pieces=report["checks"]["pieces"],
            testing=bool(report.get("testing")),
            step=report.get("step"),
        )


class DocumentOut(BaseModel):
    id: UUID
    group_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    split: SplitOut | None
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
            split=SplitOut.of(d.index_report),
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


class RecipeOut(BaseModel):
    kind: str
    size: int
    overlap: int
    context: bool
    label: str


class TrialOut(BaseModel):
    label: str
    why: str
    pieces: int
    found: int
    cut: int  # answers that were cut in two
    buried: int  # answers in a piece that came too low in the results
    chosen: bool


class FoundOut(BaseModel):
    before: int
    now: int
    of: int


class GradesOut(BaseModel):
    questions: int
    correct: int
    complete: int
    grounded: int


class ExampleOut(BaseModel):
    question: str
    answer: str
    before: bool
    now: bool


class IndexReportOut(BaseModel):
    """What the chunking agent did for one document and what it measured."""

    document_id: UUID
    status: Literal["improved", "kept", "rule"]
    testing: bool
    recipe: RecipeOut
    reason: str
    note: str | None  # why it was not tested
    text_kept: float
    rows_cut: int
    pieces: int
    trials: list[TrialOut]
    found: FoundOut | None  # questions kept aside: fixed split before, this split now
    answers: dict[Literal["before", "now"], GradesOut] | None  # graded by a model
    examples: list[ExampleOut]
    model: str | None
    seconds: int | None


@router.get("/documents/{document_id}/index-report", response_model=IndexReportOut)
async def get_index_report(
    document_id: UUID,
    user: AuthenticatedUser = Depends(current_user),
    c: Container = Depends(get_container),
) -> IndexReportOut:
    doc = await c.document_service.report(user.id, document_id)
    r = doc.index_report
    if not r:
        raise HTTPException(404, "This document has no report yet.")
    return IndexReportOut(
        document_id=doc.id,
        status=r["status"],
        testing=bool(r.get("testing")),
        recipe=RecipeOut(**r["recipe"]),
        reason=r["reason"],
        note=r.get("note") or None,
        text_kept=r["checks"]["text_kept"],
        rows_cut=r["checks"]["rows_cut"],
        pieces=r["checks"]["pieces"],
        trials=[TrialOut(**t) for t in r.get("trials", [])],
        found=FoundOut(**r["found"]) if r.get("found") else None,
        answers={k: GradesOut(**v) for k, v in r["answers"].items()} if r.get("answers") else None,
        examples=[ExampleOut(**e) for e in r.get("examples", [])],
        model=r.get("model"),
        seconds=r.get("seconds"),
    )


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
