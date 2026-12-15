"""Only an option the meter can charge is publishable, and only options a buyer can tell apart.

A key is charged at settle from the usage the meter measured, priced over the
option's rates; the meter counts tokens and no image unit. An Alkahest
purchase names its option by the escrow it proposes, so two options one
proposal cannot tell apart are never published together.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from arkhai_api_selling.derivation import SettlementTerms
from arkhai_api_selling_alkahest.listing_view import unbuyable_option_pairs
from arkhai_inference.listings import IMAGE_RATE, usage_rates
from core_storefront.publication_runner import PublicationPayload
from market_core.schemas import SettlementOption


def image_rate_refusal(settlement_options: Iterable[Any]) -> str | None:
    """Why an option may not be published, naming its image rate, or ``None``.

    The meter counts no image unit, so an image rate would be a price the
    seller never charges; an image in a chat request is counted in the model
    server's prompt tokens instead.
    """
    for value in settlement_options:
        option = SettlementOption.model_validate(value)
        if option.price is not None and usage_rates(option.price)[IMAGE_RATE]:
            return (
                f"settlement option {option.option_id}: usage rate {IMAGE_RATE} must be zero: "
                "the meter counts no image units"
            )
    return None


def unbuyable_refusal(settlement_options: Iterable[Any]) -> str | None:
    """Why two Alkahest options cannot both be bought, naming both, or ``None``.

    Two options on one chain and escrow contract with different literal fields
    are refused because the seller holds a proposal to the first such option's
    fields; two equal in chain, contract, literal fields and release condition
    because one proposal names both.
    """
    pairs = unbuyable_option_pairs(list(settlement_options))
    if not pairs:
        return None
    pair = pairs[0]
    return f"settlement options {pair.first} and {pair.second}: {pair.reason}"


class MeteredTerms:
    """The derivation's settlement terms, refusing a candidate with an option the
    meter cannot charge, or whose options are not all buyable.

    The guard reads the compiled options, which the family's publication guards,
    reading only the listing's resource, never see; a refusal here is recorded
    under the candidate's site and nothing is published for it.
    """

    def __init__(self, terms: SettlementTerms) -> None:
        self._terms = terms

    async def __call__(self, candidate: Mapping[str, Any]) -> PublicationPayload:
        payload = await self._terms(candidate)
        reason = image_rate_refusal(payload.settlement_options) or unbuyable_refusal(
            payload.settlement_options
        )
        if reason is not None:
            raise ValueError(reason)
        return payload
