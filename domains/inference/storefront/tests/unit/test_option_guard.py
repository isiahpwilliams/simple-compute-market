"""The option guard: only options the meter can charge, and a buyer can tell apart, are publishable."""

from __future__ import annotations

import pytest
from core_storefront.publication_runner import PublicationPayload

from inference_storefront.option_guard import (
    MeteredTerms,
    image_rate_refusal,
    unbuyable_refusal,
)
from tests.cards import escrow_option, option

_MAX_UINT256 = 2**256 - 1


@pytest.mark.parametrize(
    "priced",
    [
        option("1"),
        option(str(_MAX_UINT256)),
        option("0", million_prompt_tokens="500", million_completion_tokens="1500"),
        option("0.5", million_cached_prompt_tokens="0.25"),
    ],
    ids=["request-rate", "uint256-request-rate", "token-rates", "fractional-rates"],
)
def test_an_option_priced_in_tokens_and_requests_is_publishable(priced: dict) -> None:
    assert image_rate_refusal([priced]) is None


def test_a_non_zero_image_rate_is_refused_naming_it() -> None:
    priced = option("1", image="0.001")

    reason = image_rate_refusal([option("1"), priced])

    assert reason == f"settlement option {priced['option_id']}: usage rate image must be zero: the meter counts no image units"


def test_a_zero_image_rate_is_publishable() -> None:
    assert image_rate_refusal([option("1", image="0")]) is None


class _Terms:
    def __init__(self, *options: dict) -> None:
        self.payload = PublicationPayload(accepted_escrows=(), settlement_options=options, demands=())
        self.seen: list[dict] = []

    async def __call__(self, candidate: dict) -> PublicationPayload:
        self.seen.append(candidate)
        return self.payload


async def test_the_terms_pass_a_token_priced_payload_through() -> None:
    inner = _Terms(option("0", million_completion_tokens="2"))

    assert await MeteredTerms(inner)({"offer": "o"}) is inner.payload
    assert inner.seen == [{"offer": "o"}]


async def test_the_terms_refuse_a_payload_with_an_image_rate() -> None:
    with pytest.raises(ValueError, match="usage rate image"):
        await MeteredTerms(_Terms(option("1", image="2")))({})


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
        await MeteredTerms(_Terms(first, second))({})

    assert str(refused.value) == (
        f"settlement options {first['option_id']} and {second['option_id']}: escrow_indistinguishable"
    )


async def test_the_terms_pass_options_a_proposal_tells_apart() -> None:
    inner = _Terms(escrow_option(), escrow_option(chain="devnet"))

    assert await MeteredTerms(inner)({}) is inner.payload
