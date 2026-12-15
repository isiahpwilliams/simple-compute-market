"""Signed usage evidence is canonical, verifiable, and secret-free."""

from __future__ import annotations

import json

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet
from pydantic import ValidationError

from arkhai_inference.usage.evidence import (
    ExpectedInferenceUsageEvidenceV1,
    InferenceUsageEvidenceBodyV1,
    UsageEvidenceError,
    canonical_signed_usage_evidence,
    decode_signed_usage_evidence,
    sign_inference_usage_evidence,
    usage_evidence_digest,
    verify_inference_usage_evidence,
    verify_signed_usage_evidence,
)
from arkhai_inference.usage.models import UNCHARGED_OUTCOMES

_SECRET = "ak_1.SECRET-BEARER-MATERIAL"
_PROMPT = "PROMPT-TEXT-MUST-NOT-LEAK"
_COMPLETION = "COMPLETION-TEXT-MUST-NOT-LEAK"
_NOW = 2_000_000_000
_ASSET = "0x" + "01" * 20
_USAGE = [
    {"per": "million_prompt_tokens", "value": "500"},
    {"per": "million_completion_tokens", "value": "1500"},
]
_PRICE = {"asset": _ASSET, "rates": [{"field": "amount", "per": "credit", "value": "1"}], "usage": _USAGE}


def _issue(*, bearer_secret, prompt, completion, prompt_tokens=1_000_000, completion_tokens=2_000_000, outcome="completed", **extra):
    # The producing side holds the secret and the texts; the body may carry none.
    del bearer_secret, prompt, completion
    return {
        "record": {
            "model_id": "meta-llama/llama-3.1-8b-instruct",
            "key_id": "ak_1",
            "request_id": "req-1",
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "outcome": outcome,
        },
        "price": _PRICE,
        "charge": 0 if outcome in UNCHARGED_OUTCOMES else 3500,
        "debited": 0 if outcome in UNCHARGED_OUTCOMES else 3500,
        "grant_id": "inference-fulfillment.v1:" + "a" * 64,
        "fulfillment_id": "inference-fulfillment.v1:" + "a" * 64,
        "recorded_at_unix": _NOW,
        **extra,
    }


def _fixture(**extra):
    signer = Ed25519Signer(bytes(range(32)))
    body = InferenceUsageEvidenceBodyV1.model_validate(
        _issue(bearer_secret=_SECRET, prompt=_PROMPT, completion=_COMPLETION, issuer=signer.identity, **extra)
    )
    return signer, body


def _expected(body, **overrides):
    facts = {
        "grant_id": body.grant_id,
        "fulfillment_id": body.fulfillment_id,
        "request_id": body.record.request_id,
        "key_id": body.record.key_id,
        "model_id": body.record.model_id,
        "price": body.price,
        "issuer": body.issuer,
    }
    facts.update(overrides)
    return ExpectedInferenceUsageEvidenceV1.model_validate(facts)


def _verify(evidence, signer, body, **kwargs):
    kwargs.setdefault("trusted_issuers", TrustedIdentitySet(identities=(signer.identity,)))
    kwargs.setdefault("expected", _expected(body))
    return verify_inference_usage_evidence(evidence, **kwargs)


def test_signed_evidence_is_canonical_verifiable_and_secret_free():
    signer, body = _fixture()
    evidence = sign_inference_usage_evidence(body, signer)
    encoded = canonical_signed_usage_evidence(evidence)
    for canary in (_SECRET, _PROMPT, _COMPLETION):
        assert canary not in encoded
    assert decode_signed_usage_evidence(encoded) == evidence
    assert usage_evidence_digest(evidence).startswith("sha256:")
    assert _verify(evidence, signer, body) == body


def test_body_rejects_a_charge_that_does_not_match_the_price():
    signer = Ed25519Signer(bytes(range(32)))
    with pytest.raises(ValidationError, match="charge does not match"):
        InferenceUsageEvidenceBodyV1.model_validate(
            _issue(bearer_secret=_SECRET, prompt=_PROMPT, completion=_COMPLETION, issuer=signer.identity, charge=1)
        )


def test_body_rejects_a_debit_above_its_charge():
    signer = Ed25519Signer(bytes(range(32)))
    with pytest.raises(ValidationError, match="debited exceeds the charge"):
        InferenceUsageEvidenceBodyV1.model_validate(
            _issue(bearer_secret=_SECRET, prompt=_PROMPT, completion=_COMPLETION, issuer=signer.identity, debited=3501)
        )


def test_a_debit_below_its_charge_signs_and_verifies():
    # The authority debits less only where the key's allowance could not cover
    # the charge; the evidence states both, and the shortfall is the provider's loss.
    signer, body = _fixture(debited=3000)
    evidence = sign_inference_usage_evidence(body, signer)
    decoded = decode_signed_usage_evidence(canonical_signed_usage_evidence(evidence))
    assert (decoded.body.charge, decoded.body.debited) == (3500, 3000)
    assert '"debited":"3000"' in canonical_signed_usage_evidence(evidence)
    assert _verify(decoded, signer, body) == body


def test_body_rejects_evidence_stating_no_debit():
    signer = Ed25519Signer(bytes(range(32)))
    fields = _issue(bearer_secret=_SECRET, prompt=_PROMPT, completion=_COMPLETION, issuer=signer.identity)
    del fields["debited"]
    with pytest.raises(ValidationError, match="debited"):
        InferenceUsageEvidenceBodyV1.model_validate(fields)


@pytest.mark.parametrize("debited", [-1, "1.5", 1.5, True, None])
def test_body_rejects_a_debit_that_is_not_a_whole_amount(debited):
    signer = Ed25519Signer(bytes(range(32)))
    with pytest.raises(ValidationError):
        InferenceUsageEvidenceBodyV1.model_validate(
            _issue(bearer_secret=_SECRET, prompt=_PROMPT, completion=_COMPLETION, issuer=signer.identity, debited=debited)
        )


def test_unmeasured_request_evidence_carries_zero_charge_and_debit():
    _, body = _fixture(outcome="unmeasured")
    assert (body.charge, body.debited) == (0, 0)


def test_evidence_nested_past_the_parser_is_refused():
    with pytest.raises(UsageEvidenceError, match="invalid signed usage evidence"):
        decode_signed_usage_evidence("[" * 30_000)


def test_tampered_charge_fails_to_decode():
    signer, body = _fixture()
    encoded = canonical_signed_usage_evidence(sign_inference_usage_evidence(body, signer))
    tampered = json.loads(encoded)
    tampered["body"]["charge"] = 1
    with pytest.raises(UsageEvidenceError):
        decode_signed_usage_evidence(json.dumps(tampered, separators=(",", ":"), sort_keys=True))


def test_non_canonical_encoding_is_rejected():
    signer, body = _fixture()
    encoded = canonical_signed_usage_evidence(sign_inference_usage_evidence(body, signer))
    with pytest.raises(UsageEvidenceError, match="canonical"):
        decode_signed_usage_evidence(json.dumps(json.loads(encoded), indent=2))


def test_untrusted_issuer_is_rejected():
    signer, body = _fixture()
    evidence = sign_inference_usage_evidence(body, signer)
    other = Ed25519Signer(bytes(range(1, 33)))
    with pytest.raises(UsageEvidenceError, match="not trusted"):
        _verify(evidence, signer, body, trusted_issuers=TrustedIdentitySet(identities=(other.identity,)))
    with pytest.raises(UsageEvidenceError, match="not trusted"):
        _verify(evidence, signer, body, expected=_expected(body, issuer=other.identity))


def test_signer_must_be_the_declared_issuer():
    _, body = _fixture()
    with pytest.raises(UsageEvidenceError, match="does not match issuer"):
        sign_inference_usage_evidence(body, Ed25519Signer(bytes(range(1, 33))))


def test_forged_signature_is_rejected():
    signer, body = _fixture()
    evidence = sign_inference_usage_evidence(body, signer)
    forged = evidence.model_copy(update={"body": body.model_copy(update={"recorded_at_unix": _NOW - 1})})
    with pytest.raises(UsageEvidenceError, match="signature is invalid"):
        _verify(forged, signer, body)


@pytest.mark.parametrize(
    "fact,value",
    [
        ("grant_id", "inference-fulfillment.v1:" + "b" * 64),
        ("fulfillment_id", "inference-fulfillment.v1:" + "b" * 64),
        ("request_id", "req-2"),
        ("key_id", "ak_2"),
        ("model_id", "meta-llama/llama-3.1-70b-instruct"),
        ("price", {**_PRICE, "usage": [_USAGE[0], {**_USAGE[1], "value": "1600"}]}),
        ("price", {**_PRICE, "asset": "USD/2"}),
    ],
)
def test_evidence_for_another_grant_is_refused(fact, value):
    signer, body = _fixture()
    evidence = sign_inference_usage_evidence(body, signer)
    with pytest.raises(UsageEvidenceError, match=f"{fact} does not match"):
        _verify(evidence, signer, body, expected=_expected(body, **{fact: value}))


_ATTESTATION = {"kind": "tee.example", "schema_version": 1, "digest": "sha256:" + "e" * 64}


def test_attestation_reference_is_carried_and_ignored_by_verification():
    signer, body = _fixture(attestation=_ATTESTATION)
    evidence = sign_inference_usage_evidence(body, signer)
    verified = _verify(evidence, signer, body)
    assert verified.attestation is not None
    assert verified.charge == 3500


def test_failed_request_evidence_carries_zero_charge():
    _, body = _fixture(outcome="failed")
    assert body.charge == 0


def test_evidence_on_an_eighteen_decimal_price_signs_and_round_trips():
    # 10**21 base units per million tokens is past 2**53-1: the rate and the
    # charge travel as decimal text, so the body stays canonical and signable.
    rate = str(10**21)
    price = {**_PRICE, "usage": [{"per": "million_prompt_tokens", "value": rate}, {**_USAGE[1], "value": "0"}]}
    signer, body = _fixture(price=price, prompt_tokens=1_000_000, completion_tokens=0, charge=10**21, debited=10**21)
    evidence = sign_inference_usage_evidence(body, signer)
    encoded = canonical_signed_usage_evidence(evidence)
    assert f'"charge":"{rate}"' in encoded
    assert f'{{"per":"million_prompt_tokens","value":"{rate}"}}' in encoded
    decoded = decode_signed_usage_evidence(encoded)
    assert decoded.body.charge == 10**21
    assert _verify(decoded, signer, body).price.usage[0].value == rate


@pytest.mark.parametrize(
    "attestation",
    [
        {**_ATTESTATION, "payload": {"quote": _SECRET}},
        {**_ATTESTATION, "digest": _PROMPT},
        {**_ATTESTATION, "kind": _SECRET},
        {**_ATTESTATION, "kind": _PROMPT},
    ],
    ids=["payload", "digest", "kind-secret", "kind-prompt"],
)
def test_attestation_cannot_carry_a_secret_or_a_text(attestation):
    # Each slot of the reference either refuses free text or bounds it to a digest.
    with pytest.raises(ValidationError):
        _fixture(attestation=attestation)


_UNIT_RATE = _PRICE["rates"][0]


@pytest.mark.parametrize(
    "rates",
    [
        [{**_UNIT_RATE, "field": _SECRET}],
        [{**_UNIT_RATE, "per": _PROMPT}],
        [_UNIT_RATE, {**_UNIT_RATE, "field": _SECRET}],
    ],
    ids=["field", "per", "second-rate"],
)
def test_the_pinned_price_cannot_carry_a_secret_or_a_text(rates):
    # The price is held to an inference option's shape: its rate slots are
    # fixed names, so none can carry free text into the signed record.
    with pytest.raises(ValidationError, match="amount rate|per credit"):
        _fixture(price={**_PRICE, "rates": rates})


def test_a_reader_holding_no_grant_verifies_the_issuer_and_signature_alone():
    signer, body = _fixture()
    evidence = sign_inference_usage_evidence(body, signer)
    stranger = Ed25519Signer(bytes(range(1, 33)))

    assert verify_signed_usage_evidence(
        evidence, trusted_issuers=TrustedIdentitySet(identities=(signer.identity,))
    ) == body
    with pytest.raises(UsageEvidenceError, match="issuer is not trusted"):
        verify_signed_usage_evidence(evidence, trusted_issuers=TrustedIdentitySet(identities=(stranger.identity,)))
    altered = evidence.model_copy(update={"body": body.model_copy(update={"recorded_at_unix": _NOW + 1})})
    with pytest.raises(UsageEvidenceError, match="signature is invalid"):
        verify_signed_usage_evidence(altered, trusted_issuers=TrustedIdentitySet(identities=(signer.identity,)))
