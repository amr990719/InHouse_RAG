from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.agents.errors import (
    AgentAuthError,
    AgentCapabilityError,
    AgentEgressBlockedError,
    AgentError,
    AgentNotFoundError,
    AgentRateLimitError,
    AgentUnavailableError,
    AgentValidationError,
)
from app.core.crypto import CryptoConfigError
from app.domain.billing import PlanError
from app.domain.tenancy import TenantSuspended
from app.services.access import AdminNoChat, Forbidden, NotFound

_STATUS: dict[type[Exception], int] = {
    AgentNotFoundError: 404,
    AgentEgressBlockedError: 403,
    AgentValidationError: 400,
    AgentAuthError: 400,
    AgentCapabilityError: 422,
    AgentRateLimitError: 429,
    AgentUnavailableError: 502,
}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, e: RequestValidationError) -> JSONResponse:
        # Standard shape, but never the submitted `input`: it can hold an API key or a password.
        detail = [{"type": x["type"], "loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()]
        return JSONResponse({"detail": detail}, status_code=422)

    @app.exception_handler(AgentError)
    async def _agent(_: Request, e: AgentError) -> JSONResponse:
        status = next((_STATUS[c] for c in type(e).__mro__ if c in _STATUS), 400)
        return JSONResponse({"detail": str(e), "code": e.code}, status_code=status)

    @app.exception_handler(CryptoConfigError)
    async def _crypto(_: Request, e: CryptoConfigError) -> JSONResponse:
        return JSONResponse({"detail": "Key encryption is not configured."}, status_code=503)

    @app.exception_handler(NotFound)
    async def _not_found(_: Request, e: NotFound) -> JSONResponse:
        return JSONResponse({"detail": "Not found."}, status_code=404)

    @app.exception_handler(Forbidden)
    async def _forbidden(_: Request, e: Forbidden) -> JSONResponse:
        return JSONResponse({"detail": "You do not have permission to do this."}, status_code=403)

    @app.exception_handler(AdminNoChat)
    async def _admin_no_chat(_: Request, e: AdminNoChat) -> JSONResponse:
        detail = {
            "code": "admin_no_chat",
            "message": "Administrators set the workspace up. Sign in as a normal user to chat.",
        }
        return JSONResponse({"detail": detail}, status_code=403)

    @app.exception_handler(TenantSuspended)
    async def _suspended(_: Request, e: TenantSuspended) -> JSONResponse:
        detail = {"code": "tenant_suspended", "message": "This account is suspended."}
        return JSONResponse({"detail": detail}, status_code=403)

    @app.exception_handler(PlanError)
    async def _plan(_: Request, e: PlanError) -> JSONResponse:
        return JSONResponse({"detail": e.detail}, status_code=e.status)
