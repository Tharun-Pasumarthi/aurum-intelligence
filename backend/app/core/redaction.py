"""Secret and credential redaction utilities for raw provenance and logs."""

import re

REDACTED = "[REDACTED]"

SENSITIVE_KEY_TOKENS = (
    "apikey",
    "api_key",
    "token",
    "access_token",
    "bot_token",
    "authorization",
    "password",
    "secret",
    "service_role",
    "client_secret",
    "private_key",
)

_QUERY_SECRET_RE = re.compile(
    r"(?i)(apikey|api_key|access_token|bot_token|token|password|secret)=([^&\s]+)"
)
_TELEGRAM_BOT_RE = re.compile(r"(bot\d+:[A-Za-z0-9_-]+)")
_BEARER_RE = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._-]+")


def _is_sensitive_key(key: str) -> bool:
    lower = key.strip().lower()
    return any(tok in lower for tok in SENSITIVE_KEY_TOKENS)


def redact_text(value: str) -> str:
    """Scrub secret query parameters, bearer tokens, and Telegram bot tokens from strings."""
    cleaned = _QUERY_SECRET_RE.sub(lambda m: f"{m.group(1)}={REDACTED}", value)
    cleaned = _TELEGRAM_BOT_RE.sub(f"bot{REDACTED}", cleaned)
    cleaned = _BEARER_RE.sub(lambda m: f"{m.group(1)}{REDACTED}", cleaned)
    return cleaned


def redact_secrets(value: object) -> object:
    """Recursively redact sensitive keys and credential patterns in dicts/lists/strings."""
    if isinstance(value, dict):
        sanitized: dict[object, object] = {}
        for k, v in value.items():
            if isinstance(k, str) and _is_sensitive_key(k):
                sanitized[k] = REDACTED
            else:
                sanitized[k] = redact_secrets(v)
        return sanitized
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return [redact_secrets(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
