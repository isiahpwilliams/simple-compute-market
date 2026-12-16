"""The decimal context a site computes its dimension amounts in, and the bound
every amount it reads is held to.

A dimension's stored integer value is exact at any magnitude, and a quota may
hold credits up to 2^256 − 1, 78 digits, which the default context's 28
significant digits would round. So every declared or claimed amount is bounded
where it is read (``carried``): its integer part has at most
``INTEGER_DIGITS`` digits and it has at most ``FRACTION_DIGITS`` fractional
digits, so it spans at most 96 digits from its most to its least significant.
The context's 100 digits carry any sum or difference of such amounts, and the
held totals a resource's capacity bounds, exactly. ``Inexact`` is trapped, so a
result the context still cannot carry raises rather than rounds. A capacity a
version before the bound stored beyond it is not computed with: the ledger
leaves that resource out of every availability read until it is re-declared.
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

INTEGER_DIGITS = 78
"""The most digits an amount's integer part has: 2^256 − 1 has 78."""

FRACTION_DIGITS = 18
"""The most fractional digits an amount has."""

BOUND = (
    f"at most {INTEGER_DIGITS} integer digits and {FRACTION_DIGITS} "
    "fractional digits"
)
"""The bound ``carried`` holds an amount to, as a refusal states it."""

EXACT_DIMENSIONS = Context(
    prec=100,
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
    """Whether ``value`` lies within the bound, so its sums are held exactly.

    The bound is on the places ``value``'s digits occupy, not on how many
    there are: ``1E-90`` has one digit but its least significant sits ninety
    places below the point, and ``1E+80`` one whose most significant sits
    eighty above it, so neither is carried. Trailing zeros occupy no place.
    """
    _, digits, exponent = value.as_tuple()
    if not isinstance(exponent, int):
        return False
    significant = "".join(map(str, digits)).rstrip("0")
    if not significant:
        return True
    lowest = exponent + len(digits) - len(significant)
    highest = exponent + len(digits) - 1
    return highest < INTEGER_DIGITS and lowest >= -FRACTION_DIGITS
