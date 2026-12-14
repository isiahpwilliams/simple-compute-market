"""The recorded issuance pins replayed through the vocabulary: the API-credits cases under `api-credits`, the pinned-terms case under `inference`."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from market_identity import Ed25519Signer, Identity, canonical_json
from pydantic import ValidationError

from arkhai_api.evidence import (
    IssuanceEvidenceBodyV1,
    IssuanceEvidenceError,
    canonical_signed_issuance_evidence,
    decode_signed_issuance_evidence,
    encode_portable_fulfillment_ref,
    issuance_evidence_digest,
    sign_issuance_evidence,
)
from arkhai_api.issuance import (
    ACCEPTED_TERMS_FIELDS,
    KeyDisposition,
    accepted_terms_digest,
    fulfillment_id,
    issuance_request,
    issuance_request_digest,
    issuance_request_model,
    issuance_result_model,
)
from arkhai_api.labels import IssuanceLabel

PINS = Path(__file__).resolve().parents[1] / "fixtures" / "pins" / "issuance_pins.json"
API_CREDITS = IssuanceLabel("api-credits", "api-credit-fulfillment.v1")
INFERENCE = IssuanceLabel("inference")
# The pins' deterministic development issuer; never used on any network.
ISSUER = Ed25519Signer(bytes(range(32)))

RECORDED = json.loads(PINS.read_text(encoding="utf-8"))
CASES = RECORDED["cases"]
INFERENCE_CASES = RECORDED["inference_cases"]


def _recorded_terms(inputs: dict[str, Any]) -> dict[str, Any]:
    """A case's accepted terms, their digest, and its request charge; none for an unpinned case."""
    if "accepted_terms" not in inputs:
        return {}
    return {
        "accepted_terms": inputs["accepted_terms"],
        "terms_digest": accepted_terms_digest(inputs["accepted_terms"]),
        "request_charge": inputs["request_charge"],
    }


def _request(label: IssuanceLabel, inputs: dict[str, Any]):
    return issuance_request(
        label,
        negotiation_id=inputs["negotiation_id"],
        owner=Identity.model_validate(inputs["owner"]),
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=inputs["quantity"],
        key=KeyDisposition.model_validate(inputs["key"]),
        **_recorded_terms(inputs),
    )


def _pins(label: IssuanceLabel, inputs: dict[str, Any]) -> dict[str, str]:
    owner = Identity.model_validate(inputs["owner"])
    request = _request(label, inputs)
    body = IssuanceEvidenceBodyV1(
        domain=label.name,
        condition_anchor=inputs["condition_anchor"],
        obligation_ref=inputs["obligation_ref"],
        fulfillment_id=request.fulfillment_id,
        grant_id=request.fulfillment_id,
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=inputs["quantity"],
        key_mode=inputs["key"]["mode"],
        key_id=inputs["key_id"],
        owner=owner,
        buyer=owner,
        claimant=Identity.model_validate(inputs["claimant"]),
        issuer=ISSUER.identity,
        committed_at_unix=inputs["committed_at_unix"],
        request_digest=request.request_digest,
        terms_digest=request.terms_digest,
        request_charge=request.request_charge,
    )
    evidence = sign_issuance_evidence(label, body, ISSUER)
    evidence_digest = issuance_evidence_digest(label, evidence)
    return {
        "fulfillment_id": request.fulfillment_id,
        "request_digest": request.request_digest,
        "evidence_digest": evidence_digest,
        "signed_evidence": canonical_signed_issuance_evidence(evidence),
        "portable_fulfillment_ref": encode_portable_fulfillment_ref(
            label,
            resolver_id=inputs["resolver_id"],
            attestation_uid=inputs["attestation_uid"],
            evidence_digest=evidence_digest,
        ),
    }


def test_the_pins_record_this_issuer():
    for case in (*CASES, *INFERENCE_CASES):
        assert case["inputs"]["issuer"] == ISSUER.identity.model_dump(mode="json")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_every_pin_matches_byte_for_byte_under_api_credits(case):
    assert _pins(API_CREDITS, case["inputs"]) == case["expected"]


@pytest.mark.parametrize("case", INFERENCE_CASES, ids=lambda case: case["name"])
def test_the_pinned_terms_case_matches_byte_for_byte_under_inference(case):
    inputs = case["inputs"]
    request = _request(INFERENCE, inputs)
    assert {
        **_pins(INFERENCE, inputs),
        "issuance_request": canonical_json(request.model_dump(mode="json")).decode("utf-8"),
        "api_credits_request_digest": _request(API_CREDITS, inputs).request_digest,
    } == case["expected"]


@pytest.mark.parametrize("case", INFERENCE_CASES, ids=lambda case: case["name"])
def test_the_pinned_terms_are_digested_and_signed_but_their_payload_is_not(case):
    expected = case["expected"]
    digest = accepted_terms_digest(case["inputs"]["accepted_terms"])
    assert json.loads(expected["issuance_request"])["terms_digest"] == digest
    body = json.loads(expected["signed_evidence"])["body"]
    assert (body["terms_digest"], body["request_charge"]) == (digest, case["inputs"]["request_charge"])
    assert "accepted_terms" not in body
    assert expected["request_digest"] != expected["api_credits_request_digest"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_the_fulfillment_identity_is_derived_from_the_negotiation_alone(case):
    expected = case["expected"]["fulfillment_id"]
    assert fulfillment_id(API_CREDITS, case["inputs"]["negotiation_id"]) == expected
    assert expected.startswith("api-credit-fulfillment.v1:")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_the_same_inputs_under_inference_differ_in_every_value(case):
    under_inference = _pins(INFERENCE, case["inputs"])
    for name, value in case["expected"].items():
        assert under_inference[name] != value, name
    assert under_inference["fulfillment_id"].startswith("inference-fulfillment.v1:")


def test_each_label_accepts_only_its_own_request():
    inputs = CASES[0]["inputs"]
    request = issuance_request(
        API_CREDITS,
        negotiation_id=inputs["negotiation_id"],
        owner=Identity.model_validate(inputs["owner"]),
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=inputs["quantity"],
        key=KeyDisposition.model_validate(inputs["key"]),
    )
    wire = request.model_dump(mode="json", exclude_none=True)
    assert issuance_request_model(API_CREDITS).model_validate(wire) == request
    with pytest.raises(ValidationError):
        issuance_request_model(INFERENCE).model_validate(wire)
    with pytest.raises(ValidationError):
        issuance_request_model(INFERENCE).model_validate({**wire, "schema": INFERENCE.issuance_request_schema})
    assert issuance_request_digest(INFERENCE, request) != request.request_digest


def test_the_result_versions_a_caller_accepts_are_outside_the_digest_and_omitted_when_unset():
    inputs = CASES[0]["inputs"]
    fields = dict(
        negotiation_id=inputs["negotiation_id"],
        owner=Identity.model_validate(inputs["owner"]),
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=inputs["quantity"],
        key=KeyDisposition.model_validate(inputs["key"]),
    )
    plain = issuance_request(API_CREDITS, **fields)
    accepting = issuance_request(API_CREDITS, **fields, result_versions=[1, 2])

    assert accepting.request_digest == plain.request_digest == CASES[0]["expected"]["request_digest"]
    assert issuance_request_digest(API_CREDITS, accepting) == plain.request_digest
    assert "result_versions" not in plain.model_dump(mode="json")
    assert accepting.model_dump(mode="json") == {**plain.model_dump(mode="json"), "result_versions": [1, 2]}
    model = issuance_request_model(API_CREDITS)
    assert model.model_validate(plain.model_dump(mode="json")).result_versions is None
    for refused in ([], [0], ["2"], [True]):
        with pytest.raises(ValidationError):
            model.model_validate({**plain.model_dump(mode="json"), "result_versions": refused})


def test_a_result_holds_only_under_its_label():
    inputs = CASES[0]["inputs"]
    identity = fulfillment_id(API_CREDITS, inputs["negotiation_id"])
    wire = {
        "schema": API_CREDITS.issuance_result_schema,
        "negotiation_id": inputs["negotiation_id"],
        "fulfillment_id": identity,
        "grant_id": identity,
        "owner": inputs["owner"],
        "service": inputs["service"],
        "resource_id": inputs["resource_id"],
        "quantity": inputs["quantity"],
        "key_mode": "new",
        "key_id": inputs["key_id"],
        "balance": inputs["quantity"],
        "request_digest": CASES[0]["expected"]["request_digest"],
        "committed_at_unix": inputs["committed_at_unix"],
        "secret": f"{inputs['key_id']}.private",
    }
    result = issuance_result_model(API_CREDITS).model_validate(wire)
    assert result.secret == wire["secret"]
    assert "secret" not in result.model_dump(mode="json")
    # The first version never carries the address; the second always does.
    assert "base_url" not in result.model_dump(mode="json")
    second = {**wire, "schema": API_CREDITS.addressed_issuance_result_schema}
    addressed = issuance_result_model(API_CREDITS).model_validate({**second, "base_url": "https://api.provider.example"})
    assert addressed.model_dump(mode="json")["base_url"] == "https://api.provider.example"
    for mismatched in ({**wire, "base_url": "https://api.provider.example"}, second):
        with pytest.raises(ValidationError):
            issuance_result_model(API_CREDITS).model_validate(mismatched)
    with pytest.raises(ValidationError):
        issuance_result_model(API_CREDITS).model_validate(
            {**wire, "schema": "arkhai.api-credits.issuance-result.v3"}
        )
    with pytest.raises(ValidationError):
        issuance_result_model(INFERENCE).model_validate({**wire, "schema": INFERENCE.issuance_result_schema})
    with pytest.raises(ValidationError):
        issuance_result_model(API_CREDITS).model_validate({**wire, "key_mode": "existing"})


def test_evidence_decodes_only_under_its_label():
    recorded = CASES[0]["expected"]["signed_evidence"]
    assert canonical_signed_issuance_evidence(decode_signed_issuance_evidence(API_CREDITS, recorded)) == recorded
    with pytest.raises(IssuanceEvidenceError):
        decode_signed_issuance_evidence(INFERENCE, recorded)


# Accepted terms

ACCEPTED_TERMS = {"attestation": None, "rate_card": {"asset": "USD/6", "request_credits": 1}}


def _with_terms(label: IssuanceLabel = INFERENCE, *, quantity: int | str | None = None, **terms: Any):
    inputs = CASES[0]["inputs"]
    return issuance_request(
        label,
        negotiation_id=inputs["negotiation_id"],
        owner=Identity.model_validate(inputs["owner"]),
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=inputs["quantity"] if quantity is None else quantity,
        key=KeyDisposition.model_validate(inputs["key"]),
        **terms,
    )


def _terms(**overrides: Any) -> dict[str, Any]:
    terms = {
        "accepted_terms": ACCEPTED_TERMS,
        "terms_digest": accepted_terms_digest(ACCEPTED_TERMS),
        "request_charge": 1,
    }
    return {**terms, **overrides}


def test_a_request_without_terms_serialises_none_of_them():
    assert not set(ACCEPTED_TERMS_FIELDS) & set(_with_terms(API_CREDITS).model_dump(mode="json"))


def test_a_request_with_terms_digests_the_digest_and_charge_and_not_the_payload():
    request = _with_terms(**_terms())
    assert request.model_dump(mode="json")["accepted_terms"] == ACCEPTED_TERMS
    unpinned = _with_terms()
    assert request.request_digest != unpinned.request_digest
    other_payload = {"attestation": {"kind": "x"}, "rate_card": ACCEPTED_TERMS["rate_card"]}
    # The same digest and charge over another payload digest identically; the
    # model refuses that pairing, so it is checked through the digest function.
    assert issuance_request_digest(INFERENCE, request) == issuance_request_digest(
        INFERENCE, request.model_copy(update={"accepted_terms": other_payload})
    )
    assert issuance_request_digest(INFERENCE, request) != issuance_request_digest(
        INFERENCE, request.model_copy(update={"request_charge": 2})
    )
    wire = request.model_dump(mode="json")
    assert issuance_request_model(INFERENCE).model_validate(wire) == request


def test_terms_are_set_together_and_their_digest_matches_the_payload():
    with pytest.raises(ValidationError, match="does not match accepted_terms"):
        _with_terms(**_terms(terms_digest="sha256:" + "0" * 64))
    with pytest.raises(ValidationError, match="set together"):
        _with_terms(**_terms(terms_digest=None))
    with pytest.raises(ValidationError, match="set together"):
        _with_terms(**_terms(accepted_terms=None))
    with pytest.raises(ValidationError, match="only beside accepted_terms"):
        _with_terms(request_charge=1)


def test_terms_pinning_no_charge_digest_the_digest_alone_and_omit_the_charge():
    request = _with_terms(**_terms(request_charge=None))
    wire = request.model_dump(mode="json")

    assert "request_charge" not in wire
    assert wire["terms_digest"] == accepted_terms_digest(ACCEPTED_TERMS)
    assert request.request_digest not in {
        _with_terms().request_digest,
        _with_terms(**_terms()).request_digest,
    }
    assert issuance_request_model(INFERENCE).model_validate(wire) == request


def test_the_request_charge_is_an_amount_of_at_least_one_in_the_uint256_domain():
    assert _with_terms(**_terms(request_charge=2**256 - 1)).request_charge == 2**256 - 1
    for charge in (0, 2**256, True, 1.0):
        with pytest.raises(ValidationError, match="request_charge|amount"):
            _with_terms(**_terms(request_charge=charge))


def test_a_wire_request_outside_the_charge_domain_is_refused_by_the_model():
    wire = _with_terms(**_terms()).model_dump(mode="json")
    for charge in (0, 2**256, "1.5", "-1", "1e3", " 1"):
        with pytest.raises(ValidationError, match="request_charge"):
            issuance_request_model(INFERENCE).model_validate({**wire, "request_charge": charge})


# Amounts beyond the canonical integer domain

LARGE = 10**20


def test_a_quantity_beyond_the_canonical_integer_domain_is_digested():
    request = _with_terms(quantity=LARGE, **_terms(request_charge=10**16))
    wire = request.model_dump(mode="json")
    # The canonical rule: a JSON integer within 2^53 - 1, decimal-digit text beyond.
    assert (wire["quantity"], wire["request_charge"]) == ("100000000000000000000", "10000000000000000")
    assert (request.quantity, request.request_charge) == (LARGE, 10**16)
    # The wire form reads back to the same request, its digest recomputed over it.
    read = issuance_request_model(INFERENCE).model_validate_json(canonical_json(wire))
    assert read == request
    assert issuance_request_digest(INFERENCE, read) == request.request_digest
    # Either form of the quantity digests alike.
    assert _with_terms(quantity=str(LARGE), **_terms(request_charge=10**16)) == request
    # Within the domain the quantity stays an integer, so its digest is the recorded one.
    assert _with_terms(API_CREDITS, quantity=str(CASES[0]["inputs"]["quantity"])).request_digest == (
        CASES[0]["expected"]["request_digest"]
    )


def test_evidence_beyond_the_canonical_integer_domain_signs_and_decodes():
    request = _with_terms(quantity=LARGE, **_terms(request_charge=2**60))
    inputs = CASES[0]["inputs"]
    owner = Identity.model_validate(inputs["owner"])
    body = IssuanceEvidenceBodyV1(
        domain=INFERENCE.name,
        condition_anchor=inputs["condition_anchor"],
        obligation_ref=inputs["obligation_ref"],
        fulfillment_id=request.fulfillment_id,
        grant_id=request.fulfillment_id,
        service=inputs["service"],
        resource_id=inputs["resource_id"],
        quantity=LARGE,
        key_mode="new",
        key_id=inputs["key_id"],
        owner=owner,
        buyer=owner,
        claimant=Identity.model_validate(inputs["claimant"]),
        issuer=ISSUER.identity,
        committed_at_unix=inputs["committed_at_unix"],
        request_digest=request.request_digest,
        terms_digest=request.terms_digest,
        request_charge=2**60,
    )
    encoded = canonical_signed_issuance_evidence(sign_issuance_evidence(INFERENCE, body, ISSUER))
    signed_body = json.loads(encoded)["body"]
    assert (signed_body["quantity"], signed_body["request_charge"]) == (str(LARGE), str(2**60))
    assert decode_signed_issuance_evidence(INFERENCE, encoded).body == body


def test_accepted_terms_holding_a_large_integer_digest_as_their_canonical_form():
    terms = {"attestation": None, "limit": LARGE, "nested": [{"small": 3, "flag": True}]}
    canonical = {"attestation": None, "limit": str(LARGE), "nested": [{"small": 3, "flag": True}]}
    assert accepted_terms_digest(terms) == accepted_terms_digest(canonical)
    request = _with_terms(**_terms(accepted_terms=terms, terms_digest=accepted_terms_digest(terms)))
    assert request.accepted_terms == canonical
    # Terms whose integers lie within the domain are carried and digested unchanged.
    assert accepted_terms_digest(ACCEPTED_TERMS) == "sha256:" + hashlib.sha256(canonical_json(ACCEPTED_TERMS)).hexdigest()
