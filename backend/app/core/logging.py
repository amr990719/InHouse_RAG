import json
import logging
import re
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

# Masks API keys / bearer tokens / JWTs in log output.
_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_-]{8,}|sb_(?:secret|publishable)_\S+|AIza[\w-]{20,}|Bearer\s+\S+"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[\w.-]+)"
)

# Set `tenant_id_var` once the tenant is verified. Never put message or document text in log calls.
request_id_var: ContextVar[str] = ContextVar("request_id", default="")
tenant_id_var: ContextVar[str] = ContextVar("tenant_id", default="")


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _SECRET.sub("[REDACTED]", record.getMessage())
        record.args = None
        record.request_id = request_id_var.get()
        record.tenant_id = tenant_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", ""),
            "tenant_id": getattr(record, "tenant_id", ""),
        }
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        rid = uuid.uuid4().hex
        request_id_var.set(rid)
        tenant_id_var.set("")
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response


def setup_logging(fmt: str = "text") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RedactFilter())
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
