"""Safe projections of tool output for durable storage and client display.

Tool results are evidence, not instructions. This module strips credential-like
values, internal prompts, private server context, and stack traces before a
result is written to the database or returned to a browser.
"""

import re
from typing import Any

from career_compass.config import settings

MAX_STRING_CHARS = 4000
MAX_ITEMS = 50
MAX_KEYS = 60

SECRET_PATTERNS = (
    re.compile(
        r"(?i)\b(?:api[_ -]?key|password|passwd|secret|credential|private[_ -]?key|"
        r"client[_ -]?secret|access[_ -]?(?:token|key)|refresh[_ -]?token|"
        r"authorization)\s*[:=]\s*[^\s,;]+"
    ),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"),
    re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|"
        r"AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{16,}|AIza[A-Za-z0-9_-]{25,})\b"
    ),
)

SENSITIVE_KEY_PATTERN = re.compile(
    r"(?i)(api[_-]?key|password|passwd|secret|credential|private[_-]?key|"
    r"client[_-]?secret|access[_-]?(token|key)|refresh[_-]?token|authorization|"
    r"provenance[_-]?token|server[_-]?context|system[_-]?prompt|prompt|"
    r"traceback|stack[_-]?trace|exception[_-]?detail|internal[_-]?error)"
)

TRACEBACK_PATTERN = re.compile(
    r"(?im)^(?:Traceback \(most recent call last\)|File \"[^\"]+\", line \d+|"
    r"[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception):).*$"
)


def _sanitize_string(value: str) -> str:
    text = value
    configured_key = settings.openai_api_key or ""
    if len(configured_key) >= 8:
        text = text.replace(configured_key, "[REDACTED CREDENTIAL]")
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[REDACTED CREDENTIAL]", text)
    text = TRACEBACK_PATTERN.sub("[REDACTED INTERNAL DETAIL]", text)
    if len(text) > MAX_STRING_CHARS:
        return text[:MAX_STRING_CHARS] + "… [truncated]"
    return text


def sanitize_public_value(value: Any) -> Any:
    """Recursively project a value into a bounded, non-sensitive structure."""
    if isinstance(value, str):
        return _sanitize_string(value)
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in list(value.items())[:MAX_KEYS]:
            safe_key = str(key)
            if SENSITIVE_KEY_PATTERN.search(safe_key):
                continue
            result[safe_key[:120]] = sanitize_public_value(item)
        return result
    if isinstance(value, (list, tuple)):
        return [sanitize_public_value(item) for item in list(value)[:MAX_ITEMS]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _sanitize_string(str(value))


def sanitize_tool_payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Return a client-safe copy of a validated tool result or argument set."""
    if not isinstance(payload, dict):
        return {}
    sanitized = sanitize_public_value(payload)
    return sanitized if isinstance(sanitized, dict) else {}
