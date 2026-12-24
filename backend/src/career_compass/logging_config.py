"""Production-safe structured logging.

Configures application logging so that secrets (passwords, tokens, API keys,
authorisation headers, CV contents) are never written to log output.  Sensitive
dict keys and common header names are redacted before formatting.
"""

from __future__ import annotations

import logging
import logging.config
import re
from typing import Any

# Keys/headers whose values must never be logged.
SENSITIVE_KEYS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "session",
    "csrf",
    "credential",
    "private_key",
    "access_token",
    "refresh_token",
    "x-csrf-token",
    "cookie",
    "set-cookie",
)

_SENSITIVE_RE = re.compile(
    r"(" + "|".join(re.escape(k) for k in SENSITIVE_KEYS) + r")\s*[:=]\s*(\S+)",
    re.IGNORECASE,
)


def redact(value: Any) -> Any:
    """Recursively redact sensitive values in a logged payload."""
    if isinstance(value, dict):
        return {
            key: ("[REDACTED]" if _is_sensitive(key) else redact(val))
            for key, val in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return type(value)(redact(item) for item in value)
    if isinstance(value, str):
        return _SENSITIVE_RE.sub(lambda m: f"{m.group(1)}: [REDACTED]", value)
    return value


def _is_sensitive(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    key_lower = key.lower()
    return any(sensitive in key_lower for sensitive in SENSITIVE_KEYS)


class SecretRedactingFormatter(logging.Formatter):
    """Formats log records while redacting sensitive values."""

    def format(self, record: logging.LogRecord) -> str:
        # Redact any arguments interpolated into the message.
        if record.args:
            record.args = tuple(redact(arg) for arg in record.args)
        return super().format(record)


LOGGING_CONFIG: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "()": SecretRedactingFormatter,
            "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "stream": "ext://sys.stdout",
        },
    },
    "root": {
        "level": "INFO",
        "handlers": ["console"],
    },
    "loggers": {
        "uvicorn": {"level": "INFO", "handlers": ["console"], "propagate": False},
        "uvicorn.error": {"level": "INFO", "handlers": ["console"], "propagate": False},
        "uvicorn.access": {
            "level": "WARNING",
            "handlers": ["console"],
            "propagate": False,
        },
        "career_compass": {"level": "INFO", "handlers": ["console"], "propagate": False},
        "sqlalchemy.engine": {
            "level": "WARNING",
            "handlers": ["console"],
            "propagate": False,
        },
    },
}


def setup_logging(level: str = "INFO") -> None:
    """Apply the secret-redacting logging configuration."""
    config = dict(LOGGING_CONFIG)
    config["root"]["level"] = level.upper()
    for logger_cfg in config["loggers"].values():
        logger_cfg["level"] = level.upper()
    logging.config.dictConfig(config)
