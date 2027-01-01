import re

_SENSITIVE_ASSIGNMENT = re.compile(
    r"\b(api[_-]?key|access[_-]?key|token|secret|password|credential|"
    r"authorization|private[_-]?key)\b\s*[:=]\s*"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
    re.IGNORECASE,
)
_BEARER = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]+=*", re.IGNORECASE)
_JWT = re.compile(
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."
    r"[A-Za-z0-9_-]{10,}\b"
)
_AWS_ACCESS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)

def redact_source_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = _PRIVATE_KEY.sub("[REDACTED_PRIVATE_KEY]", value)
    value = _BEARER.sub("Bearer [REDACTED]", value)
    value = _JWT.sub("[REDACTED_TOKEN]", value)
    value = _AWS_ACCESS_KEY.sub("[REDACTED_KEY]", value)
    return _SENSITIVE_ASSIGNMENT.sub(r"\1=[REDACTED]", value)


def normalize_workato_display_text(value: str) -> str:
    value = value.replace("____source", "Repeats over")
    value = re.sub(r"\.current_item(?=\.|$)", "[each item]", value)
    value = re.sub(
        r"\bunresolved value\b",
        "value not resolved by parser",
        value,
        flags=re.IGNORECASE,
    )
    return re.sub(
        r"\bcustomefields\b",
        r"\g<0> (source typo)",
        value,
        flags=re.IGNORECASE,
    )
