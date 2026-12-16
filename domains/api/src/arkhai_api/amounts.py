"""Exact amounts: the family's one rule for writing an integer it carries, and its reader of both forms.

A purchased quantity, a key's balance, a grant's quantity and resulting balance,
a consumed amount and a pinned request charge are integers in the uint256
domain; an operator's adjustment is a signed integer of at most that magnitude.
Every form the family writes — a response, a signed request body, a digest's
input, signed evidence, provision terms — carries one as a JSON integer while it
lies within RFC 8785's integer domain (magnitude at most 2^53 - 1) and as
decimal-digit text beyond it. A canonical JSON encoder refuses an integer beyond
that domain, and a reader parsing JSON numbers as binary floats loses its low
digits, so text carries the larger values. Within the domain the integer form
is kept: released readers parse these fields as strict integers, and the
recorded digests and signatures over such values are computed over integers.

Read, either form is accepted. Anything else is refused rather than coerced: a
boolean, a float even when whole, text with a fraction, a sign (but the minus an
adjustment's text carries), an exponent, or surrounding space.
"""

from __future__ import annotations

import re
from functools import partial
from typing import Annotated, Any

from pydantic import BeforeValidator, PlainSerializer, WithJsonSchema

UINT256_MAX = 2**256 - 1
CANONICAL_INTEGER_MAX = 2**53 - 1

_UNSIGNED_TEXT = re.compile(r"[0-9]+")
_SIGNED_TEXT = re.compile(r"-?[0-9]+")
# A uint256 value is at most 78 digits; a longer text is refused before it is
# parsed, so a reader never converts an unbounded string.
_MAX_DIGITS = len(str(UINT256_MAX))


def write_amount(value: int) -> int | str:
    """``value`` in the family's canonical form: a JSON integer within 2^53 - 1, decimal text beyond."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("an amount is an integer")
    return value if abs(value) <= CANONICAL_INTEGER_MAX else str(value)


def canonical_amounts(value: Any) -> Any:
    """``value`` with every integer it holds, at any depth, written by the family's rule.

    For a document the family digests or signs whose integers it does not
    type one by one, such as a grant's accepted terms: canonical JSON admits
    it at any magnitude, and a document whose integers lie within 2^53 - 1 is
    returned equal to itself.
    """

    if isinstance(value, dict):
        return {key: canonical_amounts(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonical_amounts(item) for item in value]
    if isinstance(value, int) and not isinstance(value, bool):
        return write_amount(value)
    return value


def _integer(value: Any, pattern: re.Pattern[str]) -> int:
    if isinstance(value, bool):
        raise ValueError("an amount is an integer, not a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        if len(value.lstrip("-")) > _MAX_DIGITS or not pattern.fullmatch(value):
            raise ValueError("an amount's text is decimal digits only")
        return int(value)
    raise ValueError("an amount is a JSON integer or decimal-digit text")


def read_amount(value: Any, *, minimum: int = 0) -> int:
    """An unsigned amount from a JSON integer or decimal-digit text, within ``minimum`` and 2^256 - 1."""

    amount = _integer(value, _UNSIGNED_TEXT)
    if amount < minimum:
        raise ValueError(f"an amount is at least {minimum}")
    if amount > UINT256_MAX:
        raise ValueError("an amount is at most 2^256 - 1")
    return amount


def read_signed_amount(value: Any) -> int:
    """A signed amount, an adjustment, whose magnitude is at most 2^256 - 1."""

    amount = _integer(value, _SIGNED_TEXT)
    if abs(amount) > UINT256_MAX:
        raise ValueError("an amount's magnitude is at most 2^256 - 1")
    return amount


def _schema(text: re.Pattern[str], minimum: int | None) -> WithJsonSchema:
    # The integer branch states no 2^256 bound: an OpenAPI document served as
    # JSON renders a number that large as a float, which states another bound.
    number: dict[str, Any] = {"type": "integer"}
    if minimum is not None:
        number["minimum"] = minimum
    string = {"type": "string", "pattern": f"^{text.pattern}$", "maxLength": _MAX_DIGITS + (minimum is None)}
    return WithJsonSchema({"anyOf": [number, string]})


# A balance, or a consumed amount, which may be zero.
Amount = Annotated[
    int,
    BeforeValidator(read_amount),
    PlainSerializer(write_amount, when_used="json"),
    _schema(_UNSIGNED_TEXT, 0),
]
# A quantity or a request charge, at least one.
PositiveAmount = Annotated[
    int,
    BeforeValidator(partial(read_amount, minimum=1)),
    PlainSerializer(write_amount, when_used="json"),
    _schema(_UNSIGNED_TEXT, 1),
]
# An operator's adjustment of a balance, either way.
SignedAmount = Annotated[
    int,
    BeforeValidator(read_signed_amount),
    PlainSerializer(write_amount, when_used="json"),
    _schema(_SIGNED_TEXT, None),
]
