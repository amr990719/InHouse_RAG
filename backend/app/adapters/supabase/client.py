"""The only place that creates Supabase clients."""

from supabase import AsyncClient, acreate_client

from app.core.config import Settings


async def create_service_client(s: Settings) -> AsyncClient:
    """Service role client. Never sign users in on it: that would replace its credentials."""
    return await acreate_client(s.supabase_url, s.supabase_secret_key)


async def create_anon_client(s: Settings) -> AsyncClient:
    """Throwaway client for user sign-in/up, so user sessions never touch the service client."""
    return await acreate_client(s.supabase_url, s.supabase_publishable_key)
