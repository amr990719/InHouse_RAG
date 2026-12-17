"""Reachability probes for /health. Vendor-agnostic: plain HTTP only."""

import httpx

from app.core.config import Settings


async def _http_ok(url: str, headers: dict[str, str] | None = None) -> bool:
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            return (await client.get(url, headers=headers)).status_code < 500
    except httpx.HTTPError:
        return False


async def check_supabase(s: Settings) -> str:
    if not s.supabase_url:
        return "unconfigured"
    ok = await _http_ok(
        f"{s.supabase_url.rstrip('/')}/auth/v1/health",
        {"apikey": s.supabase_secret_key},
    )
    return "ok" if ok else "down"


async def check_qdrant(s: Settings) -> str:
    return "ok" if await _http_ok(f"{s.qdrant_url.rstrip('/')}/readyz") else "down"
