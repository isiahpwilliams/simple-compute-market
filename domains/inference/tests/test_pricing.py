"""The rates an inference listing may advertise: one base unit per credit, and usage rates in each option."""

from __future__ import annotations

from fractions import Fraction

import pytest
from market_core.schemas import RateValue, SettlementOption, SettlementPrice, derive_settlement_option_id

from arkhai_inference.listings.pricing import (
    UNIT_RATE,
    USAGE_RATES,
    checked_credit_total,
    usage_rates,
    validate_listing_rates,
)

_ASSET = "0x" + "01" * 20
_OTHER_ASSET = "0x" + "02" * 20
_USAGE = [
    {"per": "million_prompt_tokens", "value": "500"},
    {"per": "million_completion_tokens", "value": "1500"},
]
_UNIT = RateValue(field="amount", per="credit", value=1)


def _option(*rates: RateValue, asset: str = _ASSET, usage: list[dict] | None = None) -> SettlementOption:
    rates = rates or (_UNIT,)
    price = {
        "asset": asset,
        "rates": [rate.model_dump(mode="json") for rate in rates],
        "usage": _USAGE if usage is None else usage,
    }
    settlement = {"schema": "alkahest.v1"}
    return SettlementOption.model_validate(
        {
            "option_id": derive_settlement_option_id(price=price, settlement=settlement),
            "price": price,
            "settlement": settlement,
        }
    )


def _escrow() -> dict:
    return {
        "chain_name": "anvil",
        "escrow_address": "0x" + "11" * 20,
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
    }


def test_a_credit_total_is_the_exact_product():
    assert checked_credit_total(UNIT_RATE, 7) == 7
    assert checked_credit_total(UNIT_RATE, 2_000_000) == 2_000_000


@pytest.mark.parametrize("quantity", [0, -1, 1.5, True, "five", 2**256])
def test_a_credit_total_refuses_what_is_not_a_positive_integer_within_uint256(quantity):
    with pytest.raises(ValueError):
        checked_credit_total(UNIT_RATE, quantity)


def test_unit_rate_options_in_different_assets_are_admitted():
    validate_listing_rates([_option(), _option(asset=_OTHER_ASSET), _option(asset="USD/2")], [])


@pytest.mark.parametrize("value", [0, 2, 100])
def test_an_option_at_another_rate_is_refused(value):
    with pytest.raises(ValueError, match="exactly one"):
        validate_listing_rates([_option(RateValue(field="amount", per="credit", value=value))], [])


@pytest.mark.parametrize("per", ["hour", "token", "request"])
def test_an_option_not_priced_per_credit_is_refused(per):
    with pytest.raises(ValueError, match="per credit"):
        validate_listing_rates([_option(RateValue(field="amount", per=per, value=1))], [])


def test_an_option_with_two_amount_rates_is_refused():
    with pytest.raises(ValueError, match="exactly one amount rate"):
        validate_listing_rates([_option(_UNIT, _UNIT)], [])


def test_an_option_with_a_second_obligation_rate_beside_its_amount_rate_is_refused():
    other = RateValue(field="nativeAmount", per="credit", value=1)
    with pytest.raises(ValueError, match="exactly one amount rate"):
        validate_listing_rates([_option(_UNIT, other)], [])


def test_an_option_with_no_amount_rate_is_refused():
    other = RateValue(field="nativeAmount", per="credit", value=1)
    with pytest.raises(ValueError, match="exactly one amount rate"):
        validate_listing_rates([_option(other)], [])


def test_any_accepted_escrow_is_refused():
    with pytest.raises(ValueError, match="not an accepted escrow"):
        validate_listing_rates([_option()], [_escrow()])


@pytest.mark.parametrize("missing", ["million_prompt_tokens", "million_completion_tokens"])
def test_an_option_without_a_required_usage_rate_is_refused(missing):
    usage = [entry for entry in _USAGE if entry["per"] != missing]
    with pytest.raises(ValueError, match=missing):
        validate_listing_rates([_option(usage=usage)], [])


def test_an_option_pricing_a_unit_outside_the_vocabulary_is_refused():
    with pytest.raises(ValueError, match="'million_tokens'"):
        validate_listing_rates([_option(usage=[*_USAGE, {"per": "million_tokens", "value": "1"}])], [])


def test_usage_rates_read_every_unit_exactly_and_an_omitted_one_as_zero():
    price = SettlementPrice.model_validate(
        {
            "asset": "USD/2",
            "usage": [
                {"per": "million_prompt_tokens", "value": "7.5"},
                {"per": "million_completion_tokens", "value": "0.000000000000000000001"},
                {"per": "request", "value": str(10**30)},
            ],
        }
    )
    rates = usage_rates(price)
    assert set(rates) == set(USAGE_RATES)
    assert rates["million_prompt_tokens"] == Fraction(15, 2)
    assert rates["million_completion_tokens"] == Fraction(1, 10**21)
    assert rates["request"] == 10**30
    assert rates["million_cached_prompt_tokens"] == rates["image"] == 0
