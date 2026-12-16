"""Whole-token amounts converted to base units on the text's digits."""

from __future__ import annotations

from fractions import Fraction

import pytest
from arkhai_inference_seller.amounts import one_base_unit, to_base_units


@pytest.mark.parametrize(
    ("tokens", "decimals", "base_units"),
    [
        ("0.10", 6, "100000"),
        ("0.075", 2, "7.5"),
        ("5000", 6, "5000000000"),
        ("0", 6, "0"),
        ("0.000", 2, "0"),
        ("0.0000001", 6, "0.1"),
        ("12.50", 0, "12.5"),
        ("7", 0, "7"),
        # More digits than a float or a default decimal context carries.
        ("123456789012345.123456789012345678", 18, "123456789012345123456789012345678"),
        ("0.1234567890123456789", 18, "123456789012345678.9"),
    ],
)
def test_an_amount_is_converted_exactly(tokens, decimals, base_units):
    amount = to_base_units(tokens, decimals)

    assert (amount.tokens, amount.base_units) == (tokens, base_units)
    assert Fraction(amount.base_units) == Fraction(tokens) * 10**decimals


@pytest.mark.parametrize("tokens", ["", "-1", "+1", "1e3", ".5", "5.", "01", "1,000", "1 ", "nan"])
def test_text_that_is_not_plain_decimal_is_refused(tokens):
    with pytest.raises(ValueError, match="plain decimal text"):
        to_base_units(tokens, 6)


def test_a_fraction_of_a_base_unit_is_no_whole_amount():
    assert to_base_units("0.01", 2).whole_base_units == 1
    with pytest.raises(ValueError, match="finer than one base unit"):
        _ = to_base_units("0.001", 2).whole_base_units


@pytest.mark.parametrize(("decimals", "tokens"), [(0, "1"), (2, "0.01"), (18, "0.000000000000000001")])
def test_one_base_unit_is_stated_in_whole_tokens(decimals, tokens):
    assert one_base_unit(decimals) == tokens
    assert to_base_units(tokens, decimals).base_units == "1"
