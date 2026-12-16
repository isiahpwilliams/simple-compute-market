"""What the stub reads from a request and answers an error with: a JSON body, a whole number, and OpenAI's error envelope."""

from __future__ import annotations

import json
import re
from typing import Any


def json_body(raw: bytes) -> Any:
    """The JSON value ``raw`` holds, or ``None`` when it holds none.

    Python's parser also takes ``NaN``, the infinities and an unpaired
    surrogate, which no JSON answer can carry, so a value is JSON here only when
    it can be written out again: the journal answers with it.
    """
    try:
        value = json.loads(raw)
        json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return None
    return value


def whole_number(text: str) -> int | None:
    """The whole number from 0 that ``text`` spells in decimal digits alone, or ``None``."""
    if re.fullmatch(r"[0-9]+", text) is None:
        return None
    try:
        return int(text)
    except ValueError:  # More digits than Python converts, and than any sequence number has.
        return None


def error_body(status: int, *, message: str, code: str | None) -> dict[str, Any]:
    """OpenAI's error envelope for an answer of ``status``."""
    kind = "server_error" if status >= 500 else "invalid_request_error"
    return {"error": {"message": message, "type": kind, "code": code}}
