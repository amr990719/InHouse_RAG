"""Integration tests need a real Supabase dev project (schema applied) and a Qdrant server.

Run: docker compose up -d qdrant && uv run pytest -m integration
"""

import uuid
from collections.abc import AsyncIterator

import pytest

from app.container import Container, build_container
from app.core.config import Settings


@pytest.fixture
def settings() -> Settings:
    s = Settings(data_store="supabase", vector_store="qdrant", file_storage="supabase")
    s.auth_provider = "supabase"
    if not (s.supabase_url and s.supabase_secret_key and s.supabase_publishable_key):
        pytest.skip("Supabase credentials not set in .env")
    return s


@pytest.fixture
async def container(settings: Settings) -> Container:
    c = await build_container(settings)
    if not await c.vector_store.ping():
        pytest.skip("Qdrant not reachable")
    return c


@pytest.fixture
async def user(container: Container, settings: Settings) -> AsyncIterator[uuid.UUID]:
    """Test user created through the admin API (no confirmation email), deleted afterwards."""
    from app.adapters.supabase.client import create_service_client

    sb = await create_service_client(settings)
    admin = sb.auth.admin
    email, password = f"it-{uuid.uuid4().hex[:10]}@example.com", "Test-password-123"
    created = await admin.create_user({"email": email, "password": password, "email_confirm": True})
    uid = uuid.UUID(created.user.id)
    session = await container.auth.sign_in(email, password)  # exercises the auth adapter
    assert (await container.auth.verify_token(session.access_token)).id == uid
    await container.users.get_or_create(uid, email)
    await container.orgs.ensure_personal(uid, email)
    yield uid
    await sb.table("organizations").delete().eq("id", str(uid)).execute()  # cascades groups
    await sb.table("users").delete().eq("id", str(uid)).execute()  # no leftover rows after a run
    await admin.delete_user(created.user.id)
