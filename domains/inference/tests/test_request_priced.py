"""The request-priced predicate: which usage rate keeps an option from a fixed per-request charge."""

from __future__ import annotations

import pytest
from market_core.schemas import SettlementPrice

from arkhai_inference.listings import METERED_USAGE_RATES, non_request_priced_rate

_MAX_UINT256 = 2**256 - 1


def _price(**rates: str) -> SettlementPrice:
    usage = {"million_prompt_tokens": "0", "million_completion_tokens": "0", "request": "1", **rates}
    return SettlementPrice.model_validate(
        {"asset": "0x" + "01" * 20, "usage": [{"per": per, "value": value} for per, value in usage.items()]}
    )


def test_a_request_priced_option_passes() -> None:
    assert non_request_priced_rate(_price()) is None


@pytest.mark.parametrize("per", METERED_USAGE_RATES)
def test_a_metered_rate_is_named(per: str) -> None:
    assert non_request_priced_rate(_price(**{per: "0.001"})) == per


@pytest.mark.parametrize("value", ["0", "0.5", "1.5"])
def test_a_free_or_fractional_request_rate_is_named(value: str) -> None:
    assert non_request_priced_rate(_price(request=value)) == "request"


def test_an_omitted_request_rate_is_zero_and_named() -> None:
    price = SettlementPrice.model_validate(
        {"asset": "USD/2", "usage": [{"per": "million_prompt_tokens", "value": "0"}, {"per": "million_completion_tokens", "value": "0"}]}
    )
    assert non_request_priced_rate(price) == "request"


def test_the_request_rate_may_be_any_whole_number_in_the_uint256_domain() -> None:
    assert non_request_priced_rate(_price(request=str(10**16))) is None
    assert non_request_priced_rate(_price(request=str(_MAX_UINT256))) is None
    assert non_request_priced_rate(_price(request=str(_MAX_UINT256 + 1))) == "request"
