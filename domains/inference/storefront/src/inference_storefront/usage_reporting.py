"""How this storefront reads the inference authority's signed usage reports."""

from __future__ import annotations

from arkhai_api_selling.contributions import (
    IssuedGrant,
    ReportedRequest,
    UsageReporting,
    UsageReportRefused,
    VerifiedUsage,
)
from arkhai_inference.usage import (
    ExpectedInferenceUsageEvidenceV1,
    SignedInferenceUsageEvidenceV1,
    UsageEvidenceError,
    decode_signed_usage_evidence,
    derive_charge,
    pinned_price,
    verify_inference_usage_evidence,
)
from market_identity import TrustedIdentitySet
from pydantic import ValidationError


def _decoded(evidence: str) -> SignedInferenceUsageEvidenceV1:
    """The report's evidence, a malformed one refused with each problem its validation names.

    The evidence's own validation derives the charge from its record and its
    price, so a charge stated otherwise is among those problems.
    """
    try:
        return decode_signed_usage_evidence(evidence)
    except UsageEvidenceError as error:
        reason = str(error)
        if isinstance(error.__cause__, ValidationError):
            # The messages alone: an error's input would repeat the report.
            reason += ": " + "; ".join(problem["msg"] for problem in error.__cause__.errors())
        raise UsageReportRefused(reason) from error


def read_usage_report(evidence: str) -> ReportedRequest:
    """The key, request and grant the report names, none of them verified."""
    body = _decoded(evidence).body
    return ReportedRequest(
        key_id=body.record.key_id, request_id=body.record.request_id, grant_id=body.grant_id
    )


def verify_usage_report(
    evidence: str, grant: IssuedGrant, /, *, trusted_issuers: TrustedIdentitySet, now_unix: int
) -> VerifiedUsage:
    """Hold the report to ``grant`` and the price its accepted terms pin, and derive its charge from that price.

    The issuer expected is the report's own once it is among the trusted ones,
    so a report signed before the authority rotated its identity verifies
    while the storefront trusts both. A grant's identity is its fulfillment's.
    """
    signed = _decoded(evidence)
    try:
        price = pinned_price(grant.subject.accepted_terms or {})
        # The evidence's own validation holds its stated charge to the one its
        # price derives, and verification holds that price to the grant's.
        body = verify_inference_usage_evidence(
            signed,
            trusted_issuers=trusted_issuers,
            expected=ExpectedInferenceUsageEvidenceV1(
                grant_id=grant.grant_id,
                fulfillment_id=grant.grant_id,
                request_id=signed.body.record.request_id,
                key_id=grant.key_id,
                model_id=grant.subject.service,
                price=price,
                issuer=signed.body.issuer,
            ),
            now_unix=now_unix,
        )
    except ValueError as error:
        raise UsageReportRefused(str(error)) from error
    return VerifiedUsage(derived_charge=derive_charge(body.record, price), debited=body.debited)


USAGE_REPORTING = UsageReporting(read=read_usage_report, verify=verify_usage_report)
