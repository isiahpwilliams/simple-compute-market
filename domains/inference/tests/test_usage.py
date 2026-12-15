"""Usage records and the deterministic charge."""

from __future__ import annotations

import pytest
from market_core.schemas import SettlementPrice
from pydantic import ValidationError

from arkhai_inference.usage.models import InferenceUsageRecord, derive_charge


def _price(asset="0x" + "01" * 20, **rates):
    usage = {"million_prompt_tokens": 500, "million_completion_tokens": 1500, **rates}
    return SettlementPrice.model_validate(
        {"asset": asset, "usage": [{"per": per, "value": str(value)} for per, value in usage.items()]}
    )


def _record(**overrides):
    values = {
        "model_id": "meta-llama/llama-3.1-8b-instruct",
        "key_id": "ak_1",
        "request_id": "req-1",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "outcome": "completed",
    }
    values.update(overrides)
    return InferenceUsageRecord.model_validate(values)


def test_cancelled_stream_is_charged_for_produced_tokens_plus_the_request_charge():
    # The ceiling of 400 * 200 / 1,000,000 + 1 = 1.08.
    price = _price(million_completion_tokens=200, request=1)
    record = _record(completion_tokens=400, outcome="cancelled")
    assert derive_charge(record, price) == 2


def test_failed_request_costs_nothing_whatever_it_counted():
    price = _price(request=5)
    record = _record(prompt_tokens=10_000_000, completion_tokens=10_000_000, outcome="failed")
    assert derive_charge(record, price) == 0


def test_fractional_rates_are_rounded_once_over_the_whole_sum():
    # 0.75 + 0.75 + 0.5 cents is 2; rounding each part up would charge 3.
    price = _price(asset="USD/2", million_prompt_tokens="7.5", million_completion_tokens="7.5", request="0.5")
    record = _record(prompt_tokens=100_000, completion_tokens=100_000)
    assert derive_charge(record, price) == 2


def test_a_rate_finer_than_any_fixed_precision_context_is_exact():
    # The sum is 2 plus 10**-41; a 28-digit Decimal context would round it to 2.
    request = "1." + "0" * 40 + "1"
    price = _price(million_prompt_tokens="1", million_completion_tokens="0", request=request)
    assert derive_charge(_record(prompt_tokens=1_000_000), price) == 3


@pytest.mark.parametrize(
    "prompt,completion,expected",
    [
        (1_000_000, 0, 500),
        (0, 1_000_000, 1500),
        (1_000_000, 1_000_000, 2000),
        (999_999, 0, 500),
        (1_000_001, 0, 501),
        (1, 0, 1),
    ],
)
def test_exact_million_boundaries_round_up(prompt, completion, expected):
    assert derive_charge(_record(prompt_tokens=prompt, completion_tokens=completion), _price()) == expected


def test_unmeasured_request_costs_nothing_not_even_the_request_rate():
    # The model server answered but reported no usage: the provider's loss.
    price = _price(request=5)
    record = _record(prompt_tokens=10, completion_tokens=10, outcome="unmeasured")
    assert derive_charge(record, price) == 0


def test_zero_usage_costs_only_the_request_charge():
    assert derive_charge(_record(), _price()) == 0
    assert derive_charge(_record(), _price(request=3)) == 3


def test_cached_tokens_use_the_cached_rate_when_present():
    record = _record(prompt_tokens=1_000_000, cached_prompt_tokens=1_000_000)
    assert derive_charge(record, _price(million_cached_prompt_tokens=100)) == 600
    assert derive_charge(record, _price()) == 500


def test_images_are_priced_per_unit_outside_the_token_sum():
    record = _record(prompt_tokens=1, image_units=3)
    assert derive_charge(record, _price(image=40)) == 121
    assert derive_charge(record, _price()) == 1


def test_charge_is_always_a_non_negative_int():
    for prompt in (0, 1, 999_999, 1_000_000, 123_456_789):
        for completion in (0, 7, 1_000_000):
            charge = derive_charge(_record(prompt_tokens=prompt, completion_tokens=completion), _price())
            assert type(charge) is int
            assert charge >= 0


def test_large_values_stay_exact_integers():
    price = _price(million_prompt_tokens=10**18, million_completion_tokens=10**18)
    record = _record(prompt_tokens=10**9, completion_tokens=10**9)
    assert derive_charge(record, price) == 2 * 10**21


@pytest.mark.parametrize(
    "field,value",
    [("prompt_tokens", -1), ("prompt_tokens", 1.5), ("prompt_tokens", True), ("outcome", "timeout"), ("outcome", "unknown"), ("request_id", " "), ("extra", 1)],
)
def test_record_rejects_bad_values(field, value):
    with pytest.raises(ValidationError):
        _record(**{field: value})


def test_derive_charge_refuses_a_total_beyond_uint256():
    record = InferenceUsageRecord(model_id="m", key_id="k", request_id="r", prompt_tokens=2_000_000, completion_tokens=0, outcome="completed")
    with pytest.raises(ValueError, match="uint256"):
        derive_charge(record, _price(million_prompt_tokens=2**256 - 1))

