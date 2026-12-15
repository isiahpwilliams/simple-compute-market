"""The storefront's reading of signed usage evidence: what it accepts, and why it refuses the rest."""

from __future__ import annotations

import json

import pytest
from arkhai_api_selling.contributions import IssuedGrant, UsageReportRefused, VerifiedUsage
from arkhai_inference.usage import signed_usage_report
from market_core.schemas import SettlementOption
from market_identity import Ed25519Signer, TrustedIdentitySet

from inference_storefront.issuance import issuance_projection
from inference_storefront.usage_reporting import read_usage_report, verify_usage_report
from tests.cards import bound_card, option

# Deterministic development keys for these tests only; never used on any network.
AUTHORITY = Ed25519Signer(b"\x66" * 32)
ROTATED = Ed25519Signer(b"\x67" * 32)
NOW = 1_790_000_000
RATES = {"million_prompt_tokens": "500", "million_completion_tokens": "1500"}
USAGE = {"prompt_tokens": 2_000, "completion_tokens": 4_000, "outcome": "completed"}


def _grant(grant_id: str = "grant-1", key_id: str = "ik_1", **rates: str) -> IssuedGrant:
    selected = SettlementOption.model_validate(option("0", **{**RATES, **rates}))
    return IssuedGrant(grant_id=grant_id, key_id=key_id, subject=issuance_projection(bound_card(), selected))


def _report(*, signer: Ed25519Signer = AUTHORITY, debited: int = 7, model_id: str = "stub-instruct") -> str:
    return signed_usage_report(
        USAGE, _grant().subject.accepted_terms, model_id=model_id, key_id="ik_1", request_id="req-1",
        debited=debited, grant_id="grant-1", fulfillment_id="grant-1", recorded_at_unix=NOW, signer=signer,
    )


def _verify(report: str, grant: IssuedGrant | None = None, *signers: Ed25519Signer) -> VerifiedUsage:
    trusted = TrustedIdentitySet(identities=tuple(s.identity for s in signers or (AUTHORITY,)))
    return verify_usage_report(report, grant or _grant(), trusted_issuers=trusted, now_unix=NOW)


def test_a_report_names_its_request_and_grant():
    request = read_usage_report(_report())

    assert (request.key_id, request.request_id, request.grant_id) == ("ik_1", "req-1", "grant-1")


def test_a_verified_report_states_the_derived_charge_and_the_debit():
    assert _verify(_report()) == VerifiedUsage(derived_charge=7, debited=7)
    assert _verify(_report(debited=3)) == VerifiedUsage(derived_charge=7, debited=3)


def test_a_report_signed_before_a_rotation_verifies_while_both_identities_are_trusted():
    assert _verify(_report(signer=ROTATED), None, AUTHORITY, ROTATED).debited == 7


@pytest.mark.parametrize(
    ("report", "grant", "reason"),
    [
        (_report(), _grant(million_prompt_tokens="900"), "price does not match the grant"),
        (_report(), _grant("grant-2"), "grant_id does not match the grant"),
        (_report(), _grant(key_id="ik_2"), "key_id does not match the grant"),
        (_report(model_id="other-instruct"), _grant(), "model_id does not match the grant"),
        (_report(signer=ROTATED), _grant(), "issuer is not trusted"),
    ],
)
def test_a_report_that_does_not_match_the_grant_is_refused_naming_what_differs(report, grant, reason):
    with pytest.raises(UsageReportRefused, match=reason):
        _verify(report, grant)


def test_a_report_altered_after_signing_is_refused():
    altered = json.loads(_report())
    altered["body"]["debited"] = "6" if isinstance(altered["body"]["debited"], str) else 6

    with pytest.raises(UsageReportRefused, match="signature is invalid"):
        _verify(json.dumps(altered, sort_keys=True, separators=(",", ":")))


def test_a_charge_the_record_does_not_derive_is_refused_naming_it():
    altered = json.loads(_report())
    altered["body"]["charge"] = type(altered["body"]["charge"])(8)

    with pytest.raises(UsageReportRefused, match="charge does not match the record") as refused:
        read_usage_report(json.dumps(altered, sort_keys=True, separators=(",", ":")))

    assert "ik_1" not in str(refused.value)


def test_a_report_that_is_no_evidence_is_refused():
    with pytest.raises(UsageReportRefused, match="invalid signed usage evidence"):
        read_usage_report("not json")
