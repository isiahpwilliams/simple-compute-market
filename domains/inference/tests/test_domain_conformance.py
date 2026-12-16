"""The inference contract against the shared market-domain harness."""

from __future__ import annotations

import pytest
from market_core import (
    MARKET_DOMAIN_CONTRACT_VERSION,
    DomainCodecExample,
    DomainConformanceCase,
    assert_domain_conformance,
)
from market_core.schemas import derive_settlement_option_id
from pydantic import ValidationError

from arkhai_inference.domain_runtime import market_domain
from arkhai_inference.schema import (
    InferenceListing,
    InferenceMaterialization,
    InferenceMessage,
    InferenceReceipt,
    InferenceResult,
    InferenceTerms,
)

_OBLIGATION = "c" * 64
_CARD = {
    "model_id": "meta-llama/llama-3.1-8b-instruct",
    "artifact_ref": "hf://meta-llama/Llama-3.1-8B-Instruct@0e9e39f",
    "provenance": "self-hosted",
    "served_model_name": "llama-3.1-8b",
    "context_length": 131072,
    "quantization": "fp8",
    "architecture": {"modality": "text->text"},
    "supported_parameters": ["tools"],
    "api_style": "openai.v1",
    "capacity_site_id": "site-a",
}
_USAGE = [
    {"per": "million_prompt_tokens", "value": "500"},
    {"per": "million_completion_tokens", "value": "1500"},
]
_PRICE = {"asset": "0x" + "01" * 20, "rates": [{"field": "amount", "per": "credit", "value": "1"}], "usage": _USAGE}
_SETTLEMENT = {"schema": "alkahest.v1"}
_OPTION = {
    "option_id": derive_settlement_option_id(price=_PRICE, settlement=_SETTLEMENT),
    "price": _PRICE,
    "settlement": _SETTLEMENT,
}
_MESSAGE = {"kind": "inference.v1", "version": 1, "payload": {"quantity": 10, "key": {"mode": "new"}}}
_MATERIALIZATION = {
    "obligation_ref": _OBLIGATION,
    "mechanism": "alkahest.v1",
    "fulfillment_id": "inference-fulfillment.v1:" + "d" * 64,
    "quantity": 10,
    "settlement_option": _OPTION,
    "listing_resource": _CARD,
}
_RECEIPT = {"status": "fulfilled", "obligation_ref": _OBLIGATION}
_RESULT = {"action": "issue"}


def _example(model, value):
    return DomainCodecExample(input=value, expected=model.model_validate(value))


def test_contract_identity_and_version():
    contract = market_domain()
    assert contract.identity == "inference.v1"
    assert contract.contract_version == MARKET_DOMAIN_CONTRACT_VERSION
    assert contract.declared_capabilities == frozenset()


def test_contract_passes_the_shared_conformance_harness():
    assert_domain_conformance(
        DomainConformanceCase(
            contract=market_domain(),
            listing=_example(InferenceListing, {"listing_resource": _CARD, "settlement_options": [_OPTION]}),
            message=_example(InferenceMessage, _MESSAGE),
            terms=_example(InferenceTerms, {**_MESSAGE, "listing_ref": "listing-1"}),
            materialization=_example(InferenceMaterialization, _MATERIALIZATION),
            receipt=_example(InferenceReceipt, _RECEIPT),
            result=_example(InferenceResult, _RESULT),
            capabilities=frozenset(),
        )
    )


def test_codecs_accept_wire_and_model_inputs():
    codecs = market_domain().codecs
    listing = codecs.listing({"listing_resource": _CARD})
    assert codecs.listing(listing) == listing
    assert codecs.message(_MESSAGE).quantity == 10
    assert codecs.terms({**_MESSAGE, "listing_ref": "l"}).listing_ref == "l"
    assert codecs.materialization(_MATERIALIZATION).settlement_option.price.usage[0].value == "500"
    assert codecs.receipt(_RECEIPT).status == "fulfilled"
    assert codecs.result(_RESULT).status == "success"


@pytest.mark.parametrize(
    "codec,value",
    [
        ("listing", {"listing_resource": {**_CARD, "provenance": None}}),
        ("message", {**_MESSAGE, "payload": {"quantity": 0}}),
        ("message", {**_MESSAGE, "buyer_principal": {"scheme": "ed25519", "identifier": "x" * 43}}),
        ("terms", {**_MESSAGE, "kind": "api_credits.v1"}),
        ("materialization", {k: v for k, v in _MATERIALIZATION.items() if k != "settlement_option"}),
        ("materialization", {**_MATERIALIZATION, "listing_resource": {**_CARD, "rate_card": _PRICE}}),
        ("materialization", {**_MATERIALIZATION, "obligation_ref": None, "escrow_uid": None}),
        ("materialization", {**_MATERIALIZATION, "key_mode": "existing"}),
        ("receipt", {"status": "fulfilled"}),
        ("receipt", {**_RECEIPT, "status": " "}),
        ("result", {"action": " "}),
    ],
)
def test_codecs_reject_invalid_inputs(codec, value):
    with pytest.raises(ValidationError):
        getattr(market_domain().codecs, codec)(value)


def test_materialization_pins_the_selected_option():
    materialization = InferenceMaterialization.model_validate(_MATERIALIZATION)
    assert materialization.model_dump(mode="json")["settlement_option"] == _OPTION


def _repriced_option(**price):
    # The option's identity is kept while its price changes, as a handoff
    # showing a price other than the one the buyer selected would carry it.
    return {**_OPTION, "price": {**_PRICE, **price}}


def test_materialization_with_a_price_other_than_the_selected_options_is_refused():
    dearer = [_USAGE[0], {**_USAGE[1], "value": "3000"}]
    with pytest.raises(ValidationError, match="settlement option ID"):
        InferenceMaterialization.model_validate({**_MATERIALIZATION, "settlement_option": _repriced_option(usage=dearer)})


def test_materialization_with_an_option_no_inference_listing_could_carry_is_refused():
    price = {**_PRICE, "usage": [_USAGE[0]]}
    option = {"option_id": derive_settlement_option_id(price=price, settlement=_SETTLEMENT), "price": price, "settlement": _SETTLEMENT}
    with pytest.raises(ValidationError, match="million_completion_tokens"):
        InferenceMaterialization.model_validate({**_MATERIALIZATION, "settlement_option": option})


def test_materialization_without_the_accepted_listing_is_refused():
    # A price with no listing beside it is held to nothing the buyer accepted.
    unlisted = {k: v for k, v in _MATERIALIZATION.items() if k != "listing_resource"}
    with pytest.raises(ValidationError, match="listing_resource"):
        InferenceMaterialization.model_validate(unlisted)
