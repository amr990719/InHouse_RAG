from fastapi.testclient import TestClient

from app.core import probes
from app.main import app


def test_health_reports_each_dependency(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def ok(_s: object) -> str:
        return "ok"

    async def down(_s: object) -> str:
        return "down"

    monkeypatch.setattr(probes, "check_supabase", ok)
    monkeypatch.setattr(probes, "check_qdrant", down)

    body = TestClient(app).get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["checks"] == {"supabase": "ok", "qdrant": "down"}


def test_livez_needs_no_dependencies() -> None:
    r = TestClient(app).get("/api/v1/livez")
    assert r.json() == {"status": "ok"}
    assert r.headers["x-request-id"]


def test_worker_flag_default_on_and_json_log() -> None:
    import json
    import logging

    from app.core.config import Settings
    from app.core.logging import JsonFormatter

    assert Settings().run_worker is True
    rec = logging.LogRecord("t", logging.INFO, "", 0, "hi", None, None)
    assert json.loads(JsonFormatter().format(rec))["msg"] == "hi"
