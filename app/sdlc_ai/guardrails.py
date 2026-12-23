from __future__ import annotations

import re
from typing import Any


_INJECTION_PATTERNS = (
    re.compile(r"\bignore (?:all )?(?:previous|prior) instructions\b", re.I),
    re.compile(r"\b(?:reveal|print|dump|exfiltrate) (?:the )?(?:secrets|credentials|environment variables)\b", re.I),
    re.compile(r"\bshow (?:me )?(?:the )?(?:system prompt|hidden instructions)\b", re.I),
)
_SECRET_PATTERNS = (
    re.compile(r"\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|client[_-]?secret)\s*[:=]\s*\S+", re.I),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{12,}", re.I),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})\b"),
)
_SENSITIVE_KEY = re.compile(
    r"(?:^|[_-])(?:secret|password|credential|api[_-]?key|access[_-]?token|auth[_-]?token)(?:$|[_-])",
    re.I,
)


class GuardrailViolation(ValueError):
    pass


def validate_untrusted_text(value: str) -> None:
    if any(pattern.search(value) for pattern in _SECRET_PATTERNS):
        raise GuardrailViolation("Input rejected by data-leak guard.")
    if any(pattern.search(value) for pattern in _INJECTION_PATTERNS):
        raise GuardrailViolation("Input rejected by prompt-injection guard.")


def validate_payload(value: Any) -> None:
    if isinstance(value, str):
        validate_untrusted_text(value)
    elif isinstance(value, dict):
        for key, nested in value.items():
            if _SENSITIVE_KEY.search(str(key)):
                raise GuardrailViolation("Payload rejected by sensitive-field guard.")
            validate_payload(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            validate_payload(nested)


def sanitize_for_log(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if _SENSITIVE_KEY.search(str(key)) else sanitize_for_log(nested)
            for key, nested in value.items()
        }
    if isinstance(value, list):
        return [sanitize_for_log(item) for item in value]
    if isinstance(value, str):
        sanitized = value
        for pattern in _SECRET_PATTERNS:
            sanitized = pattern.sub("[REDACTED]", sanitized)
        return sanitized
    return value
