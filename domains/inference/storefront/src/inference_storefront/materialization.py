"""The delivery's public materialization: the accepted card and the option the key was sold under."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from arkhai_api.issuance import IssuanceResult
from arkhai_api_selling.contributions import DeliveryContext
from arkhai_inference.listings import InferenceModelCard, coerce_resource_dict
from arkhai_inference.schema import InferenceMaterialization

PUBLIC_RESULT_KEY = "materialization"


def public_result_extension(
    listing_resource: Mapping[str, Any], result: IssuanceResult, delivery: DeliveryContext
) -> dict[str, Any]:
    """The accepted listing's materialization, under ``PUBLIC_RESULT_KEY``.

    The listing is the one recorded at acceptance and the option the one its
    Agreement selected, so a republication at another price does not change
    what the buyer is shown. Without the option there is no price to show, and
    the materialization is refused.
    """
    card = InferenceModelCard.model_validate(coerce_resource_dict(listing_resource))
    materialization = InferenceMaterialization(
        listing_resource=card,
        settlement_option=delivery.settlement_option,
        escrow_uid=delivery.settlement_ref,
        quantity=result.quantity,
        key_mode=result.key_mode,
        key_id=result.key_id,
        fulfillment_id=result.fulfillment_id,
        mechanism=delivery.mechanism,
    )
    return {PUBLIC_RESULT_KEY: materialization.model_dump(mode="json", exclude_none=True)}
