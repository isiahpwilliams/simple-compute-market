"""Whole-token amounts as the settlement token's base units, converted exactly.

A seller states prices and sales limits in whole tokens; the services read base
units. The conversion moves the decimal point of the stated text, so no digit is
rounded whatever the amount's length or the token's decimals.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Non-negative decimal text without a sign, an exponent or a leading zero.
DECIMAL_TEXT = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


@dataclass(frozen=True)
class TokenAmount:
    """One amount in both forms: whole tokens as stated, and base units as decimal text."""

    tokens: str
    base_units: str

    @property
    def whole_base_units(self) -> int:
        """The base units as an integer, refused where they carry a fraction."""
        if "." in self.base_units:
            raise ValueError("is finer than one base unit of the token")
        return int(self.base_units)


def to_base_units(tokens: str, decimals: int) -> TokenAmount:
    """``tokens`` whole tokens of a token of ``decimals`` decimals, keeping any fraction of a base unit."""
    if not DECIMAL_TEXT.fullmatch(tokens):
        raise ValueError("must be plain decimal text in whole tokens")
    whole, _, fraction = tokens.partition(".")
    shifted = fraction.ljust(decimals, "0")
    units = (whole + shifted[:decimals]).lstrip("0") or "0"
    remainder = shifted[decimals:].rstrip("0")
    return TokenAmount(tokens, f"{units}.{remainder}" if remainder else units)


def one_base_unit(decimals: int) -> str:
    """One base unit of a token of ``decimals`` decimals, in whole tokens."""
    return "1" if decimals == 0 else "0." + "0" * (decimals - 1) + "1"
