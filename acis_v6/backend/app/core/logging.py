"""Structured logging with automatic credential and landholder PII redaction."""

from __future__ import annotations

import logging
import re

_SECRET_URL_RE = re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)")
_PII_KEY_RE = re.compile(
    r"(?i)\b(holder_name|khata_no|password|postgres_password|secret)\b\s*[:=]\s*(['\"]?[^,\s}\]]+['\"]?)"
)


class RedactingFilter(logging.Filter):
    """Sanitize passwords, connection secrets, and landholder PII keys from log output."""

    def __init__(self, extra_secrets: tuple[str, ...] = ()) -> None:
        super().__init__()
        self._extra_secrets = tuple(s for s in extra_secrets if s and len(s) >= 6)

    def sanitize(self, text: str) -> str:
        cleaned = _SECRET_URL_RE.sub(r"\1***REDACTED***\3", text)
        cleaned = _PII_KEY_RE.sub(r"\1=***REDACTED***", cleaned)
        for secret in self._extra_secrets:
            if secret in cleaned:
                cleaned = cleaned.replace(secret, "***REDACTED***")
        return cleaned

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.sanitize(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.sanitize(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (self.sanitize(v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }
        return True


def configure_logging(level: str = "INFO", extra_secrets: tuple[str, ...] = ()) -> logging.Logger:
    """Configure root ACIS V6 logger with redacting filter."""
    logger = logging.getLogger("acis_v6")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        handler.addFilter(RedactingFilter(extra_secrets=extra_secrets))
        logger.addHandler(handler)
    logger.propagate = False
    return logger
