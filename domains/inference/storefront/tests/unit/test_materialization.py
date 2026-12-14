"""The delivery's public materialization: the accepted card and the option the key was sold under."""

from __future__ import annotations

import pytest
from arkhai_api.issuance import IssuanceResult
from arkhai_api_selling.contributions import DeliveryContext
from arkhai_inference.listings import InferenceModelCard
from arkhai_inference.schema import InferenceMaterialization
from market_core.schemas import SettlementOption
from market_identity import Ed25519Signer
from pydantic import ValidationError

from inference_storefront.materialization import public_result_extension
from tests.cards import bound_card, option

ESCROW_UID = "0x" + "ab" * 32
SELECTED = SettlementOption.model_validate(option("3"))
DELIVERY = DeliveryContext("alkahest.v1", ESCROW_UID, SELECTED)


def _result(**fields) -> IssuanceResult:
    values = {
        "schema": "arkhai.inference.issuance-result.v1",
        "negotiation_id": "neg-1",
        "fulfillment_id": "inference-fulfillment.v1:abc",
        "grant_id": "inference-fulfillment.v1:abc",
        "owner": Ed25519Signer(b"\x11" * 32).identity,
        "service": "stub-instruct",
        "resource_id": "svc-quota",
        "quantity": 40,
        "key_mode": "new",
        "key_id": "ik_1",
        "balance": 40,
        "request_digest": "sha256:" + "0" * 64,
        "committed_at_unix": 1,
    }
    values.update(fields)
    return IssuanceResult.model_validate(values)


def test_the_extension_carries_the_contracts_materialization_of_the_accepted_card() -> None:
    card = bound_card()

    extension = public_result_extension(card, _result(), DELIVERY)

    assert set(extension) == {"materialization"}
    materialization = InferenceMaterialization.model_validate(extension["materialization"])
    assert materialization.listing_resource == InferenceModelCard.model_validate(card)
    assert materialization.settlement_option == SELECTED
    assert (materialization.quantity, materialization.key_mode, materialization.key_id) == (
        40,
        "new",
        "ik_1",
    )
    assert materialization.fulfillment_id == "inference-fulfillment.v1:abc"
    assert (materialization.mechanism, materialization.escrow_uid) == ("alkahest.v1", ESCROW_UID)


def test_a_price_other_than_the_selected_options_is_refused() -> None:
    extension = public_result_extension(bound_card(), _result(), DELIVERY)
    tampered = dict(extension["materialization"])
    selected = dict(tampered["settlement_option"])
    selected["price"] = {**selected["price"], "usage": option("1")["price"]["usage"]}
    tampered["settlement_option"] = selected

    with pytest.raises(ValidationError, match="settlement option ID"):
        InferenceMaterialization.model_validate(tampered)


def test_a_delivery_recording_no_selected_option_is_refused() -> None:
    with pytest.raises(ValidationError, match="settlement_option"):
        public_result_extension(bound_card(), _result(), DeliveryContext("alkahest.v1", ESCROW_UID))


def test_an_existing_key_top_up_names_the_key() -> None:
    extension = public_result_extension(
        bound_card(),
        _result(key_mode="existing", key_id="ik_existing"),
        DELIVERY,
    )

    assert extension["materialization"]["key_mode"] == "existing"
    assert extension["materialization"]["key_id"] == "ik_existing"
