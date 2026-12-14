"""The decimal context a site computes its dimension amounts in.

A dimension's stored value is exact at any magnitude, and a quota may hold
credits up to 2^256 − 1, 78 digits, which the default context's 28 significant
digits would round. Eighty digits carry any such value and its sums exactly.
A declared or claimed amount spanning more digits is refused where it is read
(``carried``), and ``Inexact`` is trapped, so a result the context still
cannot carry raises rather than rounds.
"""

from __future__ import annotations

from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
)

EXACT_DIMENSIONS = Context(
    prec=80,
    rounding=ROUND_HALF_EVEN,
    traps=[InvalidOperation, DivisionByZero, Overflow, Inexact],
)


def plus(left: Decimal, right: Decimal) -> Decimal:
    """``left + right``, exactly."""
    return EXACT_DIMENSIONS.add(left, right)


def minus(left: Decimal, right: Decimal) -> Decimal:
    """``left - right``, exactly."""
    return EXACT_DIMENSIONS.subtract(left, right)


def normalized(value: Decimal) -> Decimal:
    """``value`` with trailing zeros stripped, exactly."""
    return EXACT_DIMENSIONS.normalize(value)


def carried(value: Decimal) -> bool:
    """Whether ``value``'s digits fit the context, so it is held exactly."""
    return len(value.as_tuple().digits) <= EXACT_DIMENSIONS.prec
