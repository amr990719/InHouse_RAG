import logging

from app.core.logging import RedactFilter


def test_secrets_are_redacted() -> None:
    rec = logging.LogRecord("t", logging.INFO, "", 0, "key=%s", ("sk-abcdefghij123",), None)
    RedactFilter().filter(rec)
    assert "sk-abcdefghij123" not in rec.getMessage()
