"""The inference buyer verifies the authority's signed evidence, and reads its key and instant from it."""

from __future__ import annotations

import pytest
from arkhai_api_buying.contributions import VerifiedUsageReport
from arkhai_inference.usage import (
    InferenceUsageEvidenceBodyV1,
    canonical_signed_usage_evidence,
    sign_inference_usage_evidence,
)
from market_identity import Ed25519Signer, TrustedIdentitySet

from arkhai_inference_buyer.cli import CONTRIBUTIONS

# Deterministic development keys for these tests only; never used on any network.
AUTHORITY = Ed25519Signer(bytes(range(32)))
STRANGER = Ed25519Signer(bytes(range(1, 33)))
RECORDED_AT = 2_000_000_000


def _report() -> str:
    body = InferenceUsageEvidenceBodyV1.model_validate({
        "record": {
            "model_id": "arkhai/stub", "key_id": "ak_1", "request_id": "req-1",
            "prompt_tokens": 1_000_000, "completion_tokens": 0, "outcome": "completed",
        },
        "price": {
            "asset": "USD/2",
            "rates": [{"field": "amount", "per": "credit", "value": "1"}],
            "usage": [
                {"per": "million_prompt_tokens", "value": "500"},
                {"per": "million_completion_tokens", "value": "1500"},
            ],
        },
        "charge": 500,
        "debited": 500,
        "grant_id": "grant-1",
        "fulfillment_id": "grant-1",
        "recorded_at_unix": RECORDED_AT,
        "issuer": AUTHORITY.identity,
    })
    return canonical_signed_usage_evidence(sign_inference_usage_evidence(body, AUTHORITY))


def _verify(evidence: str, signer: Ed25519Signer = AUTHORITY) -> VerifiedUsageReport:
    assert CONTRIBUTIONS.verify_usage_report is not None
    return CONTRIBUTIONS.verify_usage_report(evidence, TrustedIdentitySet(identities=(signer.identity,)))


def test_a_signed_report_states_its_key_its_signer_and_when_it_was_recorded():
    assert _verify(_report()) == VerifiedUsageReport("ak_1", AUTHORITY.identity, RECORDED_AT)


def test_a_report_another_principal_must_have_signed_or_whose_bytes_changed_is_refused():
    with pytest.raises(ValueError, match="issuer is not trusted"):
        _verify(_report(), STRANGER)
    with pytest.raises(ValueError, match="signature is invalid"):
        _verify(_report().replace("req-1", "req-2"))
    with pytest.raises(ValueError, match="invalid signed usage evidence"):
        _verify("not a report")
