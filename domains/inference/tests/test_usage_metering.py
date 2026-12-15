"""The domain's metered pricing: a bound, a usage, and a signed report over the pinned price."""

from __future__ import annotations

import pytest
from market_core.schemas import SettlementPrice
from market_identity import Ed25519Signer

from arkhai_inference.usage.evidence import decode_signed_usage_evidence
from arkhai_inference.usage.metering import price_bound, price_usage, signed_usage_report


def _price(asset="0x" + "01" * 20, **rates):
    usage = {"million_prompt_tokens": 500, "million_completion_tokens": 1500, **rates}
    return SettlementPrice.model_validate(
        {"asset": asset, "usage": [{"per": per, "value": str(value)} for per, value in usage.items()]}
    )


_TERMS = {"price": None, "attestation": None}


def _terms(**rates):
    price = _price(**rates).model_dump(mode="json")
    price["rates"] = [{"field": "amount", "per": "credit", "value": "1"}]
    return {**_TERMS, "price": price}


def _usage(**overrides):
    values = {"prompt_tokens": 1203, "completion_tokens": 311, "outcome": "completed"}
    values.update(overrides)
    return values


def test_a_bound_is_priced_over_the_pinned_price():
    # 1,840 * 500 + 512 * 1,500 per million is 1.688; with a request rate of 1, 2.688.
    bound = {"prompt_tokens": 1840, "completion_tokens": 512}
    assert price_bound(bound, _terms(request=1)) == 3


def test_a_bound_prices_its_prompt_at_the_higher_of_the_prompt_and_cached_rates():
    bound = {"prompt_tokens": 1_000_000, "completion_tokens": 0}
    assert price_bound(bound, _terms(million_cached_prompt_tokens=900)) == 900
    assert price_bound(bound, _terms(million_cached_prompt_tokens=100)) == 500


def test_a_bound_at_a_whole_context_is_priced_like_any_other():
    # 8,192 * 500 + 256 * 1,500 per million is 4.48.
    bound = {"prompt_tokens": 8192, "completion_tokens": 256}
    assert price_bound(bound, _terms()) == 5


def test_a_zero_request_rate_prices_tokens_alone():
    assert price_bound({"prompt_tokens": 1, "completion_tokens": 0}, _terms(request=0)) == 1
    assert price_bound({"prompt_tokens": 0, "completion_tokens": 0}, _terms(request=0)) == 0


def test_a_usage_is_charged_by_the_derivation():
    # The charge arithmetic of "A metered request is charged what it consumed": the ceiling of 2.068.
    charge = price_usage(_usage(), _terms(request=1), model_id="m", key_id="k", request_id="r")
    assert charge == 3


@pytest.mark.parametrize("outcome", ["failed", "unmeasured"])
def test_a_usage_measuring_nothing_chargeable_costs_nothing(outcome):
    charge = price_usage(_usage(outcome=outcome), _terms(request=1), model_id="m", key_id="k", request_id="r")
    assert charge == 0


@pytest.mark.parametrize(
    "bound",
    [
        {"prompt_tokens": -1, "completion_tokens": 0},
        {"prompt_tokens": "1", "completion_tokens": 0},
        {"prompt_tokens": 1.5, "completion_tokens": 0},
        {"prompt_tokens": 1},
        {"prompt_tokens": 1, "completion_tokens": 0, "outcome": "completed"},
    ],
)
def test_a_malformed_bound_is_refused(bound):
    with pytest.raises(ValueError):
        price_bound(bound, _terms())


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": 1, "completion_tokens": 0},
        {"prompt_tokens": 1, "completion_tokens": 0, "outcome": "timeout"},
        {"prompt_tokens": True, "completion_tokens": 0, "outcome": "completed"},
        {"prompt_tokens": 1, "completion_tokens": 0, "outcome": "completed", "text": "PROMPT"},
    ],
)
def test_a_malformed_usage_is_refused(usage):
    with pytest.raises(ValueError):
        price_usage(usage, _terms(), model_id="m", key_id="k", request_id="r")


def test_a_key_pinning_no_price_cannot_be_metered():
    with pytest.raises(ValueError, match="pin no price"):
        price_bound({"prompt_tokens": 1, "completion_tokens": 0}, _TERMS)


def test_a_signed_report_states_the_charge_and_the_debit():
    signer = Ed25519Signer(bytes(range(32)))
    report = signed_usage_report(
        _usage(),
        _terms(request=1),
        model_id="llama-3.1-8b-instruct",
        key_id="inf_1",
        request_id="req-1",
        debited=2,
        grant_id="inference-fulfillment.v1:" + "a" * 64,
        fulfillment_id="inference-fulfillment.v1:" + "a" * 64,
        recorded_at_unix=2_000_000_000,
        signer=signer,
    )
    evidence = decode_signed_usage_evidence(report)
    assert (evidence.body.charge, evidence.body.debited) == (3, 2)
    assert evidence.body.record.model_dump(include={"key_id", "request_id", "outcome"}) == {
        "key_id": "inf_1",
        "request_id": "req-1",
        "outcome": "completed",
    }
    assert evidence.body.issuer == signer.identity
