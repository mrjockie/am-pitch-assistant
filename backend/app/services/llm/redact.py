"""Mask personal data before LLM prompts/responses are written to the audit log.

Covers emails, Indonesian phone numbers, NIK (16-digit national ID) and long card/account-like numbers.
Applied to the *log copy* only; the model still receives what the AM entered.
"""
from __future__ import annotations

import re
from typing import Any

_PATTERNS = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"(?<!\d)\d{16}(?!\d)"), "[NIK]"),
    (re.compile(r"(?<![\d])(?:\+62|62|0)8\d{1,3}[- ]?\d{3,4}[- ]?\d{3,5}(?!\d)"), "[PHONE]"),
    (re.compile(r"(?<!\d)\d{12,19}(?!\d)"), "[NUMBER]"),
]


def redact_text(text: str) -> str:
    for pattern, token in _PATTERNS:
        text = pattern.sub(token, text)
    return text


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    return value
