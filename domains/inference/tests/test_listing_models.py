"""Inference model card and listing validation."""

from __future__ import annotations

import json
from fractions import Fraction

import pytest
from market_core.schemas import RateValue, derive_settlement_option_id
from market_identity import Ed25519Signer, canonical_json
from pydantic import ValidationError

from arkhai_inference.listings.models import (
    INFERENCE_KIND,
    INFERENCE_OFFERING_MODE,
    InferenceModelCard,
    coerce_resource_dict,
)
from arkhai_inference.listings.pricing import usage_rates
from arkhai_inference.schema import InferenceListing

_OWNER = Ed25519Signer(bytes(range(32))).identity
_ASSET = "0x" + "01" * 20
_USD = "USD/2"
_USAGE = [
    {"per": "million_prompt_tokens", "value": "500"},
    {"per": "million_completion_tokens", "value": "1500"},
]


def _priced(rates, *, asset=_ASSET, usage=_USAGE, settlement=None):
    settlement = settlement or {"schema": "alkahest.v1"}
    price = {"asset": asset, "rates": [rate.model_dump(mode="json") for rate in rates]}
    if usage is not None:
        price["usage"] = usage
    return {
        "option_id": derive_settlement_option_id(price=price, settlement=settlement),
        "price": price,
        "settlement": settlement,
    }


def _option(value=1, per="credit", asset=_ASSET, usage=_USAGE, settlement=None):
    return _priced(
        [RateValue(field="amount", per=per, value=value)], asset=asset, usage=usage, settlement=settlement
    )


def _escrow():
    return {
        "chain_name": "anvil",
        "escrow_address": "0x" + "11" * 20,
        "literal_fields": {"token": _ASSET},
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
    }


_OPTION = _option()
_REQUIRED = [
    "model_id",
    "artifact_ref",
    "provenance",
    "served_model_name",
    "context_length",
    "quantization",
    "architecture",
    "supported_parameters",
    "api_style",
    "capacity_site_id",
]


def _card(**overrides):
    card = {
        "model_id": "meta-llama/llama-3.1-8b-instruct",
        "artifact_ref": "hf://meta-llama/Llama-3.1-8B-Instruct@0e9e39f",
        "provenance": "self-hosted",
        "served_model_name": "llama-3.1-8b",
        "context_length": 131072,
        "quantization": "fp8",
        "architecture": {"modality": "text->text"},
        "supported_parameters": ["tools", "response_format"],
        "api_style": "openai.v1",
        "capacity_site_id": "site-a",
    }
    card.update(overrides)
    return card


def test_complete_card_validates_with_defaults():
    card = InferenceModelCard.model_validate(_card())
    assert card.kind == INFERENCE_KIND
    assert card.offering_mode == INFERENCE_OFFERING_MODE
    assert card.api_style == "openai.v1"
    assert card.attestation is None
    assert card.model_owner is None


@pytest.mark.parametrize("field", _REQUIRED)
def test_missing_required_field_is_rejected_by_name(field):
    payload = _card()
    del payload[field]
    with pytest.raises(ValidationError) as exc:
        InferenceModelCard.model_validate(payload)
    assert field in str(exc.value)


def test_offering_mode_is_pinned():
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(offering_mode="api_credits"))


def test_api_style_is_pinned():
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(api_style="grpc"))


@pytest.mark.parametrize(
    "address", [{"endpoint": {"base_url": "https://x.example"}}, {"base_url": "https://x.example"}]
)
def test_a_card_stating_an_address_is_refused(address):
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(**address))


def test_listing_round_trips_through_json_text():
    listing = InferenceListing.model_validate(
        {"listing_resource": json.dumps(_card()), "settlement_options": [_OPTION]}
    )
    stored = json.dumps(listing.model_dump(mode="json"))
    assert InferenceListing.model_validate(json.loads(stored)) == listing


def test_bare_resource_dict_is_lifted_into_a_listing():
    listing = InferenceListing.model_validate(_card())
    assert listing.listing_resource.model_id == "meta-llama/llama-3.1-8b-instruct"


@pytest.mark.parametrize("provenance", [None, "hosted-for-owner", ""])
def test_provenance_must_be_in_the_enumeration(provenance):
    payload = _card()
    if provenance is None:
        del payload["provenance"]
    else:
        payload["provenance"] = provenance
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(payload)


def test_resold_is_a_legitimate_provenance():
    assert InferenceModelCard.model_validate(_card(provenance="resold")).provenance == "resold"


@pytest.mark.parametrize("quantization", ["q4_k_m", "FP8", ""])
def test_quantization_must_be_in_the_enumeration(quantization):
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(quantization=quantization))


def test_two_sellers_may_share_a_model_id():
    first = InferenceModelCard.model_validate(_card())
    second = InferenceModelCard.model_validate(
        _card(
            artifact_ref="hf://meta-llama/Llama-3.1-8B-Instruct@1c2d3e4",
            quantization="bf16",
        )
    )
    assert first.model_id == second.model_id
    assert first.quantization != second.quantization


def test_attestation_envelope_does_not_change_the_card():
    plain = InferenceModelCard.model_validate(_card())
    attested = InferenceModelCard.model_validate(
        _card(attestation={"kind": "tee.example", "schema_version": 1, "payload": {"x": 1}})
    )
    assert attested.attestation is not None
    assert attested.model_dump(exclude={"attestation"}) == plain.model_dump(
        exclude={"attestation"}
    )


def test_attestation_envelope_requires_kind_and_version():
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(attestation={"payload": {}}))


def test_attestation_payload_must_be_canonical_json():
    # The card is signed canonically; an integer past I-JSON's range would
    # validate and then fail signing.
    with pytest.raises(ValidationError, match="canonical JSON"):
        InferenceModelCard.model_validate(_card(attestation={"kind": "tee.example", "schema_version": 1, "payload": {"n": 2**64}}))


def test_model_owner_is_a_marketplace_principal():
    card = InferenceModelCard.model_validate(_card(model_owner=_OWNER.model_dump(mode="json")))
    assert card.model_owner == _OWNER


def test_model_id_is_seller_asserted_but_must_be_filter_safe():
    assert InferenceModelCard.model_validate(_card(model_id="Meta/Llama")).model_id == "Meta/Llama"
    for bad in ["", " meta/llama", "meta llama", "meta/llama?x"]:
        with pytest.raises(ValidationError):
            InferenceModelCard.model_validate(_card(model_id=bad))


def test_artifact_digest_must_be_sha256():
    assert InferenceModelCard.model_validate(
        _card(artifact_digest="sha256:" + "ab" * 32)
    ).artifact_digest.startswith("sha256:")
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(artifact_digest="md5:abc"))


def test_a_card_carrying_a_rate_card_is_refused():
    # Prices are the settlement options'; the card states none of its own.
    rate_card = {"asset": _ASSET, "prompt_credits_per_million": 500, "completion_credits_per_million": 1500}
    with pytest.raises(ValidationError, match="rate_card"):
        InferenceListing.model_validate(
            {"listing_resource": _card(rate_card=rate_card), "settlement_options": [_OPTION]}
        )


def test_an_eighteen_decimal_usage_rate_publishes_as_canonical_json():
    # 0.15 tokens per million on an 18-decimal asset: past 2**53-1, so the rate
    # has no JSON number form and travels as the decimal text it was stated in.
    rate = str(15 * 10**16)
    usage = [{"per": "million_prompt_tokens", "value": rate}, {"per": "million_completion_tokens", "value": "0"}]
    listing = InferenceListing.model_validate(
        {"listing_resource": _card(), "settlement_options": [_option(usage=usage)]}
    )
    wire = listing.model_dump(mode="json")
    assert wire["settlement_options"][0]["price"]["usage"][0] == {"per": "million_prompt_tokens", "value": rate}
    assert f'"{rate}"'.encode() in canonical_json(wire)
    assert InferenceListing.model_validate(json.loads(json.dumps(wire))) == listing


def test_a_usd_rate_below_a_cent_per_million_is_exact():
    usage = [*_USAGE, {"per": "million_cached_prompt_tokens", "value": "7.5"}]
    listing = InferenceListing.model_validate(
        {"listing_resource": _card(), "settlement_options": [_option(asset=_USD, usage=usage)]}
    )
    price = listing.settlement_options[0].price
    assert usage_rates(price)["million_cached_prompt_tokens"] == Fraction(15, 2)


@pytest.mark.parametrize("value", ["-1", "1e3", 7.5, 7, "0x10", " 7"])
def test_a_malformed_usage_rate_is_refused(value):
    usage = [{"per": "million_prompt_tokens", "value": value}, _USAGE[1]]
    price = {"asset": _ASSET, "rates": [{"field": "amount", "per": "credit", "value": "1"}], "usage": usage}
    option = {"option_id": "0" * 64, "price": price, "settlement": {"schema": "alkahest.v1"}}
    with pytest.raises(ValidationError, match="usage value"):
        InferenceListing.model_validate({"listing_resource": _card(), "settlement_options": [option]})


def test_blank_strings_are_rejected():
    for field in ("served_model_name", "artifact_ref", "capacity_site_id"):
        with pytest.raises(ValidationError):
            InferenceModelCard.model_validate(_card(**{field: "   "}))
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(supported_parameters=["tools", " "]))


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        InferenceModelCard.model_validate(_card(royalty_bps=100))


def test_duplicate_settlement_option_ids_are_rejected():
    with pytest.raises(ValidationError):
        InferenceListing.model_validate(
            {"listing_resource": _card(), "settlement_options": [_OPTION, _OPTION]}
        )


def test_each_option_advertises_exactly_one_amount_rate():
    unit = RateValue(field="amount", per="credit", value=1)
    settlement = {"schema": "alkahest.v1"}
    rateless = {"option_id": derive_settlement_option_id(settlement=settlement), "settlement": settlement}
    for option in (_priced([]), _priced([unit, unit]), rateless):
        with pytest.raises(ValidationError, match="exactly one amount rate"):
            InferenceListing.model_validate({"listing_resource": _card(), "settlement_options": [option]})


def test_a_listing_offering_an_accepted_escrow_is_refused():
    # An escrow has no price envelope to state usage rates in.
    with pytest.raises(ValidationError, match="not an accepted escrow"):
        InferenceListing.model_validate(
            {"listing_resource": _card(), "settlement_options": [_OPTION], "accepted_escrows": [_escrow()]}
        )


def test_retired_offer_resource_key_is_rejected():
    with pytest.raises(ValidationError):
        InferenceListing.model_validate({"offer_resource": _card()})


def test_resource_coercion_reads_only_a_json_object():
    stored = InferenceModelCard.model_validate(_card()).model_dump(mode="json")
    assert coerce_resource_dict(json.dumps(stored)) == stored
    assert coerce_resource_dict("not json") == {}
    assert coerce_resource_dict(None) == {}


@pytest.mark.parametrize(
    "option,reason",
    [
        (_option(value=2), "exactly one"),
        (_option(value=0), "exactly one"),
        (_option(per="hour"), "per credit"),
        (_option(usage=[_USAGE[1]]), "million_prompt_tokens"),
        (_option(usage=[_USAGE[0]]), "million_completion_tokens"),
        (_option(usage=None), "million_prompt_tokens"),
        (_option(usage=[*_USAGE, {"per": "million_tokens", "value": "1"}]), "million_tokens"),
    ],
    ids=["two-per-credit", "zero-per-credit", "per-hour", "no-prompt-rate", "no-completion-rate", "no-usage", "unknown-unit"],
)
def test_listing_refuses_a_settlement_option_the_domain_prohibits(option, reason):
    with pytest.raises(ValidationError, match=reason):
        InferenceListing.model_validate({"listing_resource": _card(), "settlement_options": [option]})


def test_a_listing_may_take_payment_in_a_second_asset():
    token_usage = [
        {"per": "million_prompt_tokens", "value": str(15 * 10**16)},
        {"per": "million_completion_tokens", "value": str(60 * 10**16)},
    ]
    usd_usage = [
        {"per": "million_prompt_tokens", "value": "15"},
        {"per": "million_completion_tokens", "value": "60"},
    ]
    listing = InferenceListing.model_validate(
        {
            "listing_resource": _card(),
            "settlement_options": [_option(usage=token_usage), _option(asset=_USD, usage=usd_usage)],
        }
    )
    token, usd = listing.settlement_options
    # Each option's rates are read in its own asset, never the other's.
    assert (token.price_asset, usage_rates(token.price)["million_prompt_tokens"]) == (_ASSET, 15 * 10**16)
    assert (usd.price_asset, usage_rates(usd.price)["million_prompt_tokens"]) == (_USD, 15)


def test_two_options_in_one_asset_carry_their_own_usage_rates():
    cheap = [{"per": "million_prompt_tokens", "value": "1"}, {"per": "million_completion_tokens", "value": "2"}]
    dear = [{"per": "million_prompt_tokens", "value": "3"}, {"per": "million_completion_tokens", "value": "4"}]
    first = _option(usage=cheap, settlement={"schema": "alkahest.v1", "chain": "anvil"})
    second = _option(usage=dear, settlement={"schema": "alkahest.v1", "chain": "base"})
    listing = InferenceListing.model_validate(
        {"listing_resource": _card(), "settlement_options": [first, second]}
    )
    assert [option.price.model_dump(mode="json")["usage"] for option in listing.settlement_options] == [cheap, dear]
    bare = {_option(usage=None, settlement=option["settlement"])["option_id"] for option in (first, second)}
    ids = {option.option_id for option in listing.settlement_options}
    assert len(ids) == 2
    assert not ids & bare
