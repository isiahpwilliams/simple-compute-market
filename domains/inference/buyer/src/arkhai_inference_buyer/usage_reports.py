"""How the inference buyer verifies the usage reports it keeps of its keys."""

from __future__ import annotations

from arkhai_api_buying.contributions import VerifiedUsageReport
from arkhai_inference.usage import decode_signed_usage_evidence, verify_signed_usage_evidence
from market_identity import TrustedIdentitySet


def verify_usage_report(evidence: str, trusted: TrustedIdentitySet) -> VerifiedUsageReport:
    """The key the report charges, its signer and its instant; raises ``ValueError`` when it does not verify."""
    body = verify_signed_usage_evidence(decode_signed_usage_evidence(evidence), trusted_issuers=trusted)
    return VerifiedUsageReport(
        key_id=body.record.key_id, issuer=body.issuer, recorded_at=body.recorded_at_unix
    )
