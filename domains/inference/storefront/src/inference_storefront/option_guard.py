"""Only a request-priced option is publishable, and only options a buyer can tell apart.

The gate charges a fixed amount per request. An Alkahest purchase names its
option by the escrow it proposes, so two options one proposal cannot tell apart
are never published together.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from arkhai_api_selling.derivation import SettlementTerms
from arkhai_api_selling_alkahest.listing_view import unbuyable_option_pairs
from arkhai_inference.listings import REQUEST_RATE, non_request_priced_rate
from core_storefront.publication_runner import PublicationPayload
from market_core.schemas import SettlementOption


def request_priced_refusal(settlement_options: Iterable[Any]) -> str | None:
    """Why an option may not be published, naming its rate, or ``None``.

    Until consumption is metered, a key is charged the request rate its grant
    pins on each admitted request and nothing else, so a token or image rate
    would be a price the seller never charges, and a request rate must be a
    charge the ledger can take: a whole number of base units of at least one.
    """
    for value in settlement_options:
        option = SettlementOption.model_validate(value)
        per = None if option.price is None else non_request_priced_rate(option.price)
        if per == REQUEST_RATE:
            return (
                f"settlement option {option.option_id}: usage rate {per} must be a whole "
                "number of base units of at least one: the gate charges it per request"
            )
        if per is not None:
            return (
                f"settlement option {option.option_id}: usage rate {per} must be zero: "
                "the gate charges a fixed amount per request"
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


class RequestPricedTerms:
    """The derivation's settlement terms, refusing a candidate whose options are not
    request-priced or not all buyable.

    The guard reads the compiled options, which the family's publication guards,
    reading only the listing's resource, never see; a refusal here is recorded
    under the candidate's site and nothing is published for it.
    """

    def __init__(self, terms: SettlementTerms) -> None:
        self._terms = terms

    async def __call__(self, candidate: Mapping[str, Any]) -> PublicationPayload:
        payload = await self._terms(candidate)
        reason = request_priced_refusal(payload.settlement_options) or unbuyable_refusal(
            payload.settlement_options
        )
        if reason is not None:
            raise ValueError(reason)
        return payload
