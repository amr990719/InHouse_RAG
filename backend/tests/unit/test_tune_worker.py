"""The worker around the chunking agent: queued after indexing, and never at a document's cost."""

import asyncio
from uuid import UUID

import pytest

from app.domain.models import OutboxEventType
from app.rag.autopilot import Autopilot, Result, by_rule
from app.rag.recipes import Recipe
from app.workers.outbox import OutboxWorker, document_tune_handler, document_uploaded_handler
from tests.unit.test_autopilot import BOOK, Scripted
from tests.unit.test_library_chat import ctx as ctx

API = "/api/v1"


@pytest.fixture
def zoo(ctx):  # type: ignore[no-untyped-def]  # noqa: F811
    """An indexed document, and a function that runs the next event with a given model."""
    client, c, login, _ = ctx
    h = login("z@zoo.io")
    gid = client.post(f"{API}/groups", headers=h, json={"name": "Zoo"}).json()["id"]
    files = {"file": ("zoo.md", BOOK.encode(), "text/markdown")}
    doc = client.post(f"{API}/groups/{gid}/documents", headers=h, files=files).json()["id"]

    def step(model: object = None) -> None:
        async def model_for(_: UUID) -> object:
            return (model, "test-model") if model else None

        base = (c.documents, c.tenants, c.vectors, c.files, c.embedding_registry, c.groups)
        handlers = {
            OutboxEventType.DOCUMENT_UPLOADED: document_uploaded_handler(
                *base, c.doc_embeddings, None, c.outbox
            ),
            OutboxEventType.DOCUMENT_TUNE: document_tune_handler(*base, model_for),  # type: ignore[arg-type]
        }
        asyncio.run(OutboxWorker(c.outbox, handlers, batch=1).run_once())

    step()
    row = lambda: client.get(f"{API}/groups/{gid}/documents", headers=h).json()[0]  # noqa: E731
    report = lambda: client.get(f"{API}/documents/{doc}/index-report", headers=h).json()  # noqa: E731
    return client, c, h, doc, step, row, report


def _pieces(c, doc) -> int:  # type: ignore[no-untyped-def]
    return sum(
        str(p.document_id) == doc for points in c.vector_store.points.values() for p in
        points.values()
    )  # fmt: skip


def test_a_document_is_ready_first_and_tested_after(zoo) -> None:  # type: ignore[no-untyped-def]
    _, c, _, doc, step, row, report = zoo
    assert row()["status"] == "indexed" and row()["split"]["testing"] is True
    before = _pieces(c, doc)
    step(Scripted())
    assert row()["split"]["testing"] is False and row()["split"]["status"] == "kept"
    r = report()
    assert r["model"] == "test-model" and r["found"]["of"] > 0 and r["text_kept"] == 1.0
    assert _pieces(c, doc) == before == row()["split"]["pieces"]


def test_a_better_split_is_indexed_again(zoo, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    _, c, _, doc, step, row, _ = zoo

    async def better(self, parsed, on_step=None):  # type: ignore[no-untyped-def]
        r = by_rule(parsed)
        recipe = Recipe("window", 1400)
        report = {**r.report, "status": "improved", "recipe": recipe.to_dict()}
        return Result("improved", recipe, "won", report)

    before = _pieces(c, doc)
    monkeypatch.setattr(Autopilot, "run", better)
    step(Scripted())
    assert row()["split"]["status"] == "improved" and row()["status"] == "indexed"
    assert 0 < _pieces(c, doc) < before  # the old pieces are gone


@pytest.mark.parametrize("model", [None, "down"])
def test_without_a_working_model_the_document_stays_ready(zoo, monkeypatch, model) -> None:  # type: ignore[no-untyped-def]
    _, c, _, doc, step, row, report = zoo

    async def down(*a: object, **k: object) -> None:
        raise ConnectionError("no model")

    monkeypatch.setattr(Autopilot, "run", down)
    before = _pieces(c, doc)
    step(Scripted() if model else None)
    assert row()["status"] == "indexed" and row()["split"]["testing"] is False
    assert row()["split"]["status"] == "rule" and report()["note"]
    assert _pieces(c, doc) == before


def test_a_document_deleted_before_its_test_is_skipped(zoo) -> None:  # type: ignore[no-untyped-def]
    client, c, h, doc, step, _, _ = zoo
    assert client.delete(f"{API}/documents/{doc}", headers=h).status_code in (202, 204)
    step(Scripted())
    assert asyncio.run(c.documents.get_any(UUID(doc))).index_report["testing"] is True  # untouched
