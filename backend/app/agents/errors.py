"""Agent errors and the single place that maps provider exceptions to them.

Messages are fixed strings: provider error text can echo parts of an API key, so it is never copied.
The provider's text is only read to classify the error. Each error has a stable `code` that the
apps can use.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx


class AgentError(Exception):
    """Base class. Messages are safe to show in the UI and never contain keys."""

    code = "agent_error"


class AgentAuthError(AgentError):
    code = "auth"


class AgentKeyInvalidError(AgentAuthError):
    code = "key_invalid"


class AgentKeyRevokedError(AgentAuthError):
    code = "key_revoked"


class AgentPermissionError(AgentAuthError):
    code = "permission"


class AgentRateLimitError(AgentError):
    code = "rate_limit"


class AgentQuotaError(AgentRateLimitError):
    code = "quota_exceeded"


class AgentModelNotFoundError(AgentError):
    code = "model_not_found"


class AgentUnavailableError(AgentError):
    code = "unavailable"


class AgentCapabilityError(AgentError):
    code = "capability"


class AgentEgressBlockedError(AgentError):
    code = "egress_blocked"


class AgentValidationError(AgentError):
    code = "validation"


class AgentNotFoundError(AgentError):
    code = "not_found"


_QUOTA = (
    "insufficient_quota",
    "exceeded your current quota",
    "quota",
    "billing",
    "credit balance",
    "resource_exhausted",
    "usage limit",
    "spend limit",
    "out of credits",
    "no credits",
)
_REVOKED = ("revoked", "expired", "deactivated", "disabled", "has been deleted")
_BAD_KEY = (
    "api key not valid",
    "api_key_invalid",
    "invalid api key",
    "incorrect api key",
    "invalid x-api-key",
    "invalid_api_key",
    "invalid key",
    "authentication",
    "unauthorized",
)


def _error_text(e: BaseException) -> str:
    """The provider's wording, lower-cased. Some SDKs keep it in `body`, not in str(e)."""
    parts = [str(e), str(getattr(e, "body", "") or "")]
    response = getattr(e, "response", None)
    try:
        parts.append(str(getattr(response, "text", "") or ""))
    except Exception:  # streamed responses raise when read twice
        pass
    return " ".join(parts).lower()


def map_provider_error(e: BaseException) -> AgentError:
    if isinstance(e, AgentError):
        return e
    status = getattr(e, "status_code", None) or getattr(
        getattr(e, "response", None), "status_code", None
    )
    name = type(e).__name__
    text = _error_text(e)  # only used to classify, never copied into the message

    if isinstance(status, int) and status >= 500:  # the provider is down, whatever the text says
        return AgentUnavailableError("The provider could not be reached. Try again in a moment.")

    if any(k in text for k in _QUOTA) and status in (None, 400, 402, 403, 429):
        return AgentQuotaError(
            "The usage limit or quota for this API key is used up. "
            "Check your plan and billing with the provider."
        )
    if status == 429 or "RateLimit" in name:
        return AgentRateLimitError(
            "The provider's rate limit was reached. Wait a moment and try again."
        )
    if status == 404 or "model_not_found" in text or ("model" in text and "not found" in text):
        return AgentModelNotFoundError(
            "The provider does not recognize this model name. Add it again with a valid name."
        )
    is_auth = (
        status in (401, 403)
        or "Authentication" in name
        or "PermissionDenied" in name
        or any(k in text for k in _BAD_KEY)
        or ("key" in text and any(k in text for k in _REVOKED))
    )
    if is_auth:
        if any(k in text for k in _REVOKED):
            return AgentKeyRevokedError(
                "This API key has expired or was revoked. Add a new key for this provider."
            )
        if status == 403 or "PermissionDenied" in name:
            return AgentPermissionError(
                "This API key is not allowed to use this model. Check its permissions."
            )
        return AgentKeyInvalidError(
            "The API key is invalid. Check the key and add the model again."
        )
    if (
        isinstance(e, httpx.TransportError | ConnectionError | TimeoutError)
        or "Connection" in name
        or "Timeout" in name
        or (isinstance(status, int) and status >= 500)
    ):
        return AgentUnavailableError("The provider could not be reached. Try again in a moment.")
    return AgentUnavailableError("The provider returned an error. Try again in a moment.")


@contextmanager
def agent_errors() -> Iterator[None]:
    """Wrap any model call: `with agent_errors(): await model.ainvoke(...)`."""
    try:
        yield
    except Exception as e:
        raise map_provider_error(e) from None
