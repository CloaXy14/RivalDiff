"""Secret redaction helpers and structlog configuration."""

import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9_-]+")
_GEMINI_KEY_RE = re.compile(r"AIza[A-Za-z0-9_-]+")
_OPENROUTER_KEY_RE = re.compile(r"sk-or-(?:v1-)?[A-Za-z0-9_-]+")
_BEARER_RE = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._-]+")

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "x-rivaldiff-byok-key",
        "authorization",
        "api_key",
        "apikey",
        "groq_api_key",
        "gemini_api_key",
        "openrouter_api_key",
        "token",
        "secret",
    }
)


def redact_str(value: str) -> str:
    """Redact known API key and bearer token patterns from a string."""
    redacted = _GROQ_KEY_RE.sub("[REDACTED_GROQ_KEY]", value)
    redacted = _GEMINI_KEY_RE.sub("[REDACTED_GEMINI_KEY]", redacted)
    redacted = _OPENROUTER_KEY_RE.sub("[REDACTED_OPENROUTER_KEY]", redacted)
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", redacted)
    return redacted


def _is_sensitive_key(key: Any) -> bool:
    if isinstance(key, str):
        return key.strip().lower() in SENSITIVE_KEYS
    if isinstance(key, bytes):
        return key.decode("utf-8", errors="ignore").strip().lower() in SENSITIVE_KEYS
    return False


def redact_value(value: Any) -> Any:
    """Recursively redact secrets from dicts, lists, tuples, and strings."""
    if isinstance(value, str):
        return redact_str(value)
    if isinstance(value, dict):
        sanitized: dict[Any, Any] = {}
        for k, v in value.items():
            clean_key = redact_str(k) if isinstance(k, str) else k
            if _is_sensitive_key(k):
                sanitized[clean_key] = "[REDACTED]"
            else:
                sanitized[clean_key] = redact_value(v)
        return sanitized
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_value(item) for item in value)
    return value


def redact_secrets_processor(
    logger: Any,
    method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Structlog processor that redacts secrets across all event keys and values."""
    redacted = redact_value(dict(event_dict))
    event_dict.clear()
    event_dict.update(redacted)
    return event_dict


def configure_logging() -> None:
    """Configure structlog with JSON output and mandatory secret redaction."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redact_secrets_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(20),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
