"""The family's one rule for writing an amount, and its reader of both forms."""

import pytest
from market_identity import canonical_json

from arkhai_api.amounts import (
    CANONICAL_INTEGER_MAX,
    UINT256_MAX,
    canonical_amounts,
    read_amount,
    read_signed_amount,
    write_amount,
)


@pytest.mark.parametrize(
    ("value", "written"),
    [
        (0, 0),
        (5, 5),
        (CANONICAL_INTEGER_MAX, CANONICAL_INTEGER_MAX),
        (CANONICAL_INTEGER_MAX + 1, "9007199254740992"),
        (10**20, "100000000000000000000"),
        (UINT256_MAX, str(UINT256_MAX)),
        (-CANONICAL_INTEGER_MAX, -CANONICAL_INTEGER_MAX),
        (-(10**20), "-100000000000000000000"),
    ],
)
def test_an_amount_is_an_integer_within_the_canonical_domain_and_text_beyond(value, written):
    assert write_amount(value) == written
    # Canonical JSON admits the written form at every magnitude.
    canonical_json({"amount": written})
    reader = read_amount if value >= 0 else read_signed_amount
    assert reader(written) == reader(str(value)) == value


@pytest.mark.parametrize(
    "value",
    [True, False, 1.0, 1.5, "1.5", "-5", "+5", "1e3", " 5", "5 ", "", "0x10", None, [5], 2**256, str(2**256), "1" * 79],
)
def test_a_value_that_is_not_an_exact_unsigned_integer_is_refused(value):
    with pytest.raises(ValueError):
        read_amount(value)


def test_leading_zeros_are_decimal_digits_and_read_as_their_value():
    assert read_amount("05") == read_amount("0005") == 5
    assert read_signed_amount("-05") == -5
    assert read_amount("0" * 77 + "5") == 5


def test_a_minimum_is_held_in_either_form():
    assert read_amount("1", minimum=1) == 1
    for value in (0, "0"):
        with pytest.raises(ValueError, match="at least 1"):
            read_amount(value, minimum=1)


@pytest.mark.parametrize("value", [True, 1.5, "+5", "--5", "- 5", "5-", -(2**256), "-" + str(2**256)])
def test_a_signed_amount_admits_only_a_leading_minus(value):
    with pytest.raises(ValueError):
        read_signed_amount(value)


def test_the_writer_refuses_what_is_not_an_integer():
    for value in (True, 1.0, "5"):
        with pytest.raises(TypeError):
            write_amount(value)  # type: ignore[arg-type]


def test_a_document_is_written_with_every_integer_by_the_rule():
    document = {"a": 10**20, "b": [1, {"c": -(10**20), "d": True, "e": None, "f": "text", "g": 1.5}]}
    assert canonical_amounts(document) == {
        "a": "100000000000000000000",
        "b": [1, {"c": "-100000000000000000000", "d": True, "e": None, "f": "text", "g": 1.5}],
    }
    small = {"a": 1, "b": [2, {"c": "3"}]}
    assert canonical_amounts(small) == small
