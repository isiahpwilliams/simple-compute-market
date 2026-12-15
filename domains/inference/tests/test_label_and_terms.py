"""The inference issuance label and the accepted terms both inference roots build."""

from __future__ import annotations

from market_core.schemas import SettlementOption, derive_settlement_option_id

from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.listings import InferenceModelCard, accepted_terms


def _option(request: str) -> SettlementOption:
    price = {
        "asset": "0x" + "01" * 20,
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
        "usage": [
            {"per": "million_prompt_tokens", "value": "0"},
            {"per": "million_completion_tokens", "value": "0"},
            {"per": "request", "value": request},
        ],
    }
    settlement = {"schema": "alkahest.v1"}
    return SettlementOption.model_validate(
        {"option_id": derive_settlement_option_id(price=price, settlement=settlement), "price": price, "settlement": settlement}
    )


def _card(**fields) -> InferenceModelCard:
    return InferenceModelCard.model_validate(
        {
            "model_id": "arkhai/stub-instruct",
            "artifact_ref": "dev://arkhai/stub-instruct",
            "provenance": "self-hosted",
            "served_model_name": "stub-instruct",
            "context_length": 8192,
            "quantization": "none",
            "architecture": {"modality": "text->text"},
            "supported_parameters": [],
            "api_style": "openai.v1",
            "capacity_site_id": "default",
            **fields,
        }
    )


def test_the_label_spells_inference_schemas_and_the_default_fulfilment_prefix() -> None:
    assert INFERENCE_LABEL.name == "inference"
    assert INFERENCE_LABEL.fulfillment_id_prefix == "inference-fulfillment.v1"
    assert INFERENCE_LABEL.issuance_request_schema == "arkhai.inference.issuance-request.v1"


def test_the_accepted_terms_are_the_selected_options_price_and_the_attestation_as_plain_json() -> None:
    attestation = {"kind": "example.v1", "schema_version": 1, "payload": {}}
    card = _card(attestation=attestation)
    option = _option("1")

    assert accepted_terms(card, option) == {
        "price": option.price.model_dump(mode="json"),
        "attestation": attestation,
    }
    assert accepted_terms(_card(), option)["attestation"] is None


def test_two_options_of_one_listing_give_two_sets_of_terms() -> None:
    card = _card()
    one, three = accepted_terms(card, _option("1")), accepted_terms(card, _option("3"))
    assert one != three
    assert one["price"]["usage"][2] == {"per": "request", "value": "1"}
    assert three["price"]["usage"][2] == {"per": "request", "value": "3"}
