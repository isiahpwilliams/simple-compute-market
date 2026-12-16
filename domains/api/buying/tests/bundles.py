"""A neutral domain's buying bundle, so no real domain's values enter these tests."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from arkhai_api.purchase import provision_terms_model
from market_identity import (
    Identity,
    SignatureProof,
    Signer,
    TrustedIdentitySet,
    canonical_json,
    get_identity_verifier,
)

from arkhai_api_buying.contributions import BuyingContributions, ListingRendering, VerifiedUsageReport

TERMS = provision_terms_model("example.v1")


def _resource(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


CONTRIBUTIONS = BuyingContributions(
    schema_id="example",
    provision_terms=TERMS,
    command="example",
    command_help="Example market.",
    noun="example",
    resource_query_example="product=alpha",
    rendering=ListingRendering(
        resource=_resource,
        summary_header="Product",
        summary=lambda resource: str(resource.get("product") or "-"),
    ),
)


def signed_report(signer: Signer, key_id: str, request: str, *, at: int) -> str:
    """One usage report of a neutral metering authority, in its canonical bytes."""
    body = {"key_id": key_id, "request": request, "at": at, "issuer": signer.identity.model_dump(mode="json")}
    proof = SignatureProof.from_bytes(signer.identity.scheme, signer.sign(canonical_json(body)))
    return canonical_json({"body": body, "proof": proof.model_dump(mode="json")}).decode()


def verify_report(evidence: str, trusted: TrustedIdentitySet) -> VerifiedUsageReport:
    report = json.loads(evidence)
    issuer = Identity.model_validate(report["body"]["issuer"])
    proof = SignatureProof.model_validate(report["proof"])
    if issuer not in trusted:
        raise ValueError("issuer is not trusted")
    if not get_identity_verifier(issuer.scheme).verify_signature(
        issuer, canonical_json(report["body"]), proof.to_bytes()
    ):
        raise ValueError("signature is invalid")
    return VerifiedUsageReport(report["body"]["key_id"], issuer, report["body"]["at"])


#: The same domain, its authority metering usage.
METERED = replace(CONTRIBUTIONS, verify_usage_report=verify_report)
