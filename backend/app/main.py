import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import register_error_handlers
from app.api.v1 import (
    access,
    admin,
    agents,
    auth,
    billing,
    chat,
    data_source,
    documents,
    embedding,
    group_embeddings,
    groups,
    health,
    me,
    orgs,
    tenant_settings,
)
from app.container import build_container
from app.core.config import get_settings
from app.core.logging import RequestContextMiddleware, setup_logging
from app.workers.run import run_workers

settings = get_settings()
setup_logging(settings.log_format)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.container = None
    stop, tasks = asyncio.Event(), []
    try:
        c = await build_container(settings)
    except Exception as e:  # keep /health reachable while the stack is being configured
        log.error("container not configured, API limited to /health: %s", e)
    else:
        app.state.container = c
        if settings.run_worker:
            tasks = [
                asyncio.create_task(run_workers(c, stop)),
                asyncio.create_task(c.data_sources.run_health_loop(stop)),
            ]
    yield
    stop.set()
    for t in tasks:
        await t
    if app.state.container:
        await app.state.container.runner.close()


app = FastAPI(
    title="inhouse API",
    version="0.1.0",
    lifespan=lifespan,
    generate_unique_id_function=lambda route: route.name,  # readable names in the generated client
)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_error_handlers(app)
for r in (
    health.router,
    auth.router,
    me.router,
    agents.router,
    orgs.router,
    access.router,
    groups.router,
    group_embeddings.router,
    documents.router,
    chat.router,
    billing.router,
    data_source.router,
    embedding.router,
    tenant_settings.router,
    admin.router,
):
    app.include_router(r, prefix="/api/v1")
