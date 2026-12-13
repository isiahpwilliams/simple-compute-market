"""What an inference listing's issuance names: the served model, and the terms the key is pinned to."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from arkhai_api.issuance import accepted_terms_digest
from arkhai_api_selling.contributions import IssuanceSubject
from market_core.schemas import SettlementOption
from arkhai_inference.listings import (
    InferenceModelCard,
    accepted_terms,
    coerce_resource_dict,
    request_charge,
)


def issuance_projection(
    listing_resource: Mapping[str, Any], settlement_option: SettlementOption | None = None, /,
) -> IssuanceSubject:
    """Project the accepted card, and the option the Agreement selected, onto the issuance subject.

    The served model name is the digested service, so a grant binds to what the
    gateway admits in a request's ``model``. The terms pinned are the selected
    option's price with the card's attestation, and the charge that option's
    request rate, so two buyers of one listing who selected different options
    are each charged their own. With no option, as publication reads the
    subject's service and resource alone, nothing is pinned; a delivery always
    gives one, since this storefront's bundle refuses evidence naming none.
    """
    card = InferenceModelCard.model_validate(coerce_resource_dict(listing_resource))
    if settlement_option is None:
        return IssuanceSubject(service=card.served_model_name, resource_id=card.resource_id)
    price = settlement_option.price
    if price is None:
        raise ValueError("the selected settlement option states no price to pin")
    terms = accepted_terms(card, settlement_option)
    return IssuanceSubject(
        service=card.served_model_name,
        resource_id=card.resource_id,
        accepted_terms=terms,
        terms_digest=accepted_terms_digest(terms),
        request_charge=request_charge(price),
    )
