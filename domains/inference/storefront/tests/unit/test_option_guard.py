"""The option guard: only request-priced options a buyer can tell apart are publishable."""

from __future__ import annotations

import pytest
from core_storefront.publication_runner import PublicationPayload

from inference_storefront.option_guard import (
    RequestPricedTerms,
    request_priced_refusal,
    unbuyable_refusal,
)
from tests.cards import escrow_option, option

_MAX_UINT256 = 2**256 - 1


def test_a_request_priced_option_is_publishable() -> None:
    assert request_priced_refusal([option("1"), option(str(_MAX_UINT256))]) is None


@pytest.mark.parametrize(
    "per",
    ["million_prompt_tokens", "million_cached_prompt_tokens", "million_completion_tokens", "image"],
)
def test_a_non_zero_metered_rate_is_refused_naming_it(per: str) -> None:
    priced = option("1", **{per: "0.001"})

    reason = request_priced_refusal([option("1"), priced])

    assert reason is not None
    assert f"usage rate {per} must be zero" in reason and priced["option_id"] in reason


@pytest.mark.parametrize("value", ["0", "0.5", str(_MAX_UINT256 + 1)])
def test_a_request_rate_the_ledger_cannot_charge_is_refused_naming_it(value: str) -> None:
    reason = request_priced_refusal([option(value)])

    assert reason is not None and "usage rate request must be a whole number" in reason


class _Terms:
    def __init__(self, *options: dict) -> None:
        self.payload = PublicationPayload(accepted_escrows=(), settlement_options=options, demands=())
        self.seen: list[dict] = []

    async def __call__(self, candidate: dict) -> PublicationPayload:
        self.seen.append(candidate)
        return self.payload


async def test_the_terms_pass_a_request_priced_payload_through() -> None:
    inner = _Terms(option("1"))

    assert await RequestPricedTerms(inner)({"offer": "o"}) is inner.payload
    assert inner.seen == [{"offer": "o"}]


async def test_the_terms_refuse_a_payload_with_a_metered_option() -> None:
    with pytest.raises(ValueError, match="million_completion_tokens"):
        await RequestPricedTerms(_Terms(option("1", million_completion_tokens="2")))({})


def test_two_options_sharing_an_escrow_contract_in_different_tokens_are_refused_naming_both() -> None:
    first, second = escrow_option(), escrow_option(asset="0x" + "02" * 20)

    reason = unbuyable_refusal([first, second])

    assert reason == (
        f"settlement options {first['option_id']} and {second['option_id']}: escrow_contract_shared"
    )


def test_two_options_one_proposal_cannot_tell_apart_are_refused_naming_both() -> None:
    first, second = escrow_option("1"), escrow_option("3")

    reason = unbuyable_refusal([first, second])

    assert reason == (
        f"settlement options {first['option_id']} and {second['option_id']}: escrow_indistinguishable"
    )


@pytest.mark.parametrize(
    "second",
    [
        escrow_option(chain="devnet"),
        escrow_option(escrow_address="0x" + "86" * 20, asset="0x" + "02" * 20),
        escrow_option(arbiter="0x" + "c7" * 20),
    ],
    ids=["one token on two chains", "tokens on two escrow contracts", "two release conditions"],
)
def test_options_a_proposal_tells_apart_publish(second: dict) -> None:
    assert unbuyable_refusal([escrow_option(), second]) is None


async def test_the_terms_refuse_a_payload_with_an_unbuyable_pair_naming_both() -> None:
    first, second = escrow_option("1"), escrow_option("3")

    with pytest.raises(ValueError) as refused:
        await RequestPricedTerms(_Terms(first, second))({})

    assert str(refused.value) == (
        f"settlement options {first['option_id']} and {second['option_id']}: escrow_indistinguishable"
    )


async def test_the_terms_pass_options_a_proposal_tells_apart() -> None:
    inner = _Terms(escrow_option(), escrow_option(chain="devnet"))

    assert await RequestPricedTerms(inner)({}) is inner.payload
