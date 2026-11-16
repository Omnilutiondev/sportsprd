from __future__ import annotations

import re

_PATTERNS = [
    re.compile(r"(apiKey=)[^&\s]+", re.IGNORECASE),
    re.compile(r"([?&]key=)[^&\s]+", re.IGNORECASE),
    re.compile(r"(Authorization:\s*Bearer\s+)\S+", re.IGNORECASE),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}"),
]


MARKET_TERMS = ("odds", "betting", "wager", "moneyline", "spread", "payout", "expected value", "parlay")


def snippet(value: str | None, limit: int = 240) -> str:
    text_value = (value or "").strip()
    if any(term in text_value.lower() for term in MARKET_TERMS):
        return ""
    return text_value[:limit] + ("…" if len(text_value) > limit else "")


def text(value: str) -> str:
    out = str(value)
    for pattern in _PATTERNS:
        out = pattern.sub(r"\1[redacted]", out)
    return out


def value(payload):
    if isinstance(payload, str):
        return text(payload)
    if isinstance(payload, dict):
        return {key: value(item) for key, item in payload.items()}
    if isinstance(payload, list):
        return [value(item) for item in payload]
    return payload
