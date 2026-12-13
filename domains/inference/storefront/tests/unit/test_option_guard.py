"""The option guard: only a request-priced option is publishable."""

from __future__ import annotations

import pytest
from core_storefront.publication_runner import PublicationPayload

from inference_storefront.option_guard import RequestPricedTerms, request_priced_refusal
from tests.cards import option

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
