import asyncio

from fastapi import APIRouter

from app.core import probes
from app.core.config import get_settings

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, object]:
    s = get_settings()
    supabase, qdrant = await asyncio.gather(probes.check_supabase(s), probes.check_qdrant(s))
    checks = {"supabase": supabase, "qdrant": qdrant}
    status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status, "checks": checks}


@router.get("/livez")
async def livez() -> dict[str, str]:
    return {"status": "ok"}  # no dependency checks: used by container HEALTHCHECK
