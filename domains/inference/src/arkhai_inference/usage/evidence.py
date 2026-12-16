"""Canonical, signed, secret-free inference usage evidence."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Literal, Self

from market_core.schemas import SettlementPrice, Uint256Amount
from market_identity import (
    Identity,
    SignatureProof,
    Signer,
    TrustedIdentitySet,
    canonical_json,
    get_identity_verifier,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator

from arkhai_inference.listings.pricing import validate_price
from arkhai_inference.usage.models import InferenceUsageRecord, derive_charge

EVIDENCE_PROTOCOL = "arkhai.inference.usage-evidence.v1"
EVIDENCE_CAPABILITY = "inference.usage.v1"
_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,511}$")
_MAX_EVIDENCE_BYTES = 32_768


class UsageEvidenceError(ValueError):
    """Signed evidence is malformed, untrusted, or mis-charged."""


class _EvidenceContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class AttestationRef(_EvidenceContract):
    """A proof's kind, version, and digest; the proof itself is held elsewhere.

    Evidence carries no opaque payload, because a free-form field could carry a
    prompt or a secret into a signed, durable record. A future proof format is
    a new ``kind`` under the same reference.
    """

    kind: str = Field(pattern=r"^[a-z0-9]+(?:[.-][a-z0-9]+)*$", max_length=64)
    schema_version: int = Field(ge=1)
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class InferenceUsageEvidenceBodyV1(_EvidenceContract):
    """Public usage fact signed by the authority that metered it.

    ``charge`` is what the record costs under the pinned price; ``debited`` is
    what the authority took from the key's allowance for it, at most the
    charge, and less only where the allowance could not cover it, the
    difference being the provider's loss. The debit is signed because no reader
    can derive it from the record and the price: it depends on the key's other
    holds and top-ups, which only the authority sees.
    """

    protocol: Literal["arkhai.inference.usage-evidence.v1"] = EVIDENCE_PROTOCOL
    schema_version: Literal["1"] = "1"
    capability: Literal["inference.usage.v1"] = EVIDENCE_CAPABILITY
    domain: Literal["inference"] = "inference"
    record: InferenceUsageRecord
    price: SettlementPrice
    charge: Uint256Amount
    debited: Uint256Amount
    grant_id: str = Field(min_length=1, max_length=512)
    fulfillment_id: str = Field(min_length=1, max_length=512)
    issuer: Identity
    recorded_at_unix: int = Field(ge=0)
    attestation: AttestationRef | None = None

    @model_validator(mode="after")
    def validate_bindings(self) -> Self:
        for field_name in ("grant_id", "fulfillment_id"):
            if not _SAFE_REF.fullmatch(getattr(self, field_name)):
                raise ValueError(f"{field_name} must be a safe opaque reference")
        # The price is held to an inference option's shape, so no rate slot
        # carries free text into the signed record.
        validate_price(self.price)
        if self.charge != derive_charge(self.record, self.price):
            raise ValueError("charge does not match the record under the pinned price")
        if self.debited > self.charge:
            raise ValueError("debited exceeds the charge")
        return self


class SignedInferenceUsageEvidenceV1(_EvidenceContract):
    """Evidence body plus one scheme-matched marketplace signature."""

    body: InferenceUsageEvidenceBodyV1
    proof: SignatureProof

    @model_validator(mode="after")
    def proof_matches_issuer(self) -> Self:
        if self.proof.scheme != self.body.issuer.scheme:
            raise ValueError("evidence proof scheme does not match issuer")
        return self


class ExpectedInferenceUsageEvidenceV1(_EvidenceContract):
    """Grant and request facts evidence must match.

    A body is self-consistent even for another grant or another request, so
    the consumer states which one it is settling. The grant and request
    identities together name one usage record; charging that pair once is
    the consumer's rule, and binding here is what lets it hold it.
    """

    grant_id: str
    fulfillment_id: str
    request_id: str
    key_id: str
    model_id: str
    price: SettlementPrice
    issuer: Identity


def _evidence_signing_bytes(body: InferenceUsageEvidenceBodyV1) -> bytes:
    return EVIDENCE_PROTOCOL.encode() + b"\0" + canonical_json(
        body.model_dump(mode="json")
    )


def sign_inference_usage_evidence(
    body: InferenceUsageEvidenceBodyV1,
    signer: Signer,
) -> SignedInferenceUsageEvidenceV1:
    """Sign one canonical evidence body with its declared issuer."""

    if signer.identity != body.issuer:
        raise UsageEvidenceError("evidence signer does not match issuer")
    proof = SignatureProof.from_bytes(
        signer.identity.scheme,
        signer.sign(_evidence_signing_bytes(body)),
    )
    return SignedInferenceUsageEvidenceV1(body=body, proof=proof)


def canonical_signed_usage_evidence(
    evidence: SignedInferenceUsageEvidenceV1,
) -> str:
    """Encode the signed object in the only admitted JSON representation."""

    return canonical_json(evidence.model_dump(mode="json")).decode("utf-8")


def usage_evidence_digest(evidence: SignedInferenceUsageEvidenceV1) -> str:
    encoded = canonical_signed_usage_evidence(evidence).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def decode_signed_usage_evidence(value: str | bytes) -> SignedInferenceUsageEvidenceV1:
    """Decode bounded canonical evidence and reject alternate JSON encodings.

    Evidence within the size limit can still nest deeper than the parser
    recurses, which is refused as any other text that is no evidence.
    """

    raw = value.encode("utf-8") if isinstance(value, str) else value
    if len(raw) > _MAX_EVIDENCE_BYTES:
        raise UsageEvidenceError("usage evidence exceeds size limit")
    try:
        decoded = json.loads(raw)
        evidence = SignedInferenceUsageEvidenceV1.model_validate(decoded)
    except (TypeError, ValueError, RecursionError) as exc:
        raise UsageEvidenceError("invalid signed usage evidence") from exc
    if canonical_signed_usage_evidence(evidence).encode("utf-8") != raw:
        raise UsageEvidenceError("usage evidence must use canonical JSON")
    return evidence


def verify_signed_usage_evidence(
    evidence: SignedInferenceUsageEvidenceV1, *, trusted_issuers: TrustedIdentitySet
) -> InferenceUsageEvidenceBodyV1:
    """The body, once its issuer is trusted and its signature holds.

    For a reader holding no grant to compare the body with, such as the key's
    owner: what the body states is then its issuer's word. The attestation is
    ignored.
    """

    body = evidence.body
    if body.issuer not in trusted_issuers:
        raise UsageEvidenceError("usage evidence issuer is not trusted")
    verifier = get_identity_verifier(body.issuer.scheme)
    if not verifier.verify_signature(
        body.issuer,
        _evidence_signing_bytes(body),
        evidence.proof.to_bytes(),
    ):
        raise UsageEvidenceError("usage evidence signature is invalid")
    return body


def verify_inference_usage_evidence(
    evidence: SignedInferenceUsageEvidenceV1,
    *,
    trusted_issuers: TrustedIdentitySet,
    expected: ExpectedInferenceUsageEvidenceV1,
) -> InferenceUsageEvidenceBodyV1:
    """The body, once its issuer is trusted, its signature holds and it states ``expected``'s facts.

    The instant it was recorded is its issuer's claim and decides nothing here:
    a consumer whose clock differs would refuse a sound report. The attestation
    is ignored.
    """

    body = verify_signed_usage_evidence(evidence, trusted_issuers=trusted_issuers)
    if body.issuer != expected.issuer:
        raise UsageEvidenceError("usage evidence issuer is not trusted")
    facts = (
        ("grant_id", body.grant_id, expected.grant_id),
        ("fulfillment_id", body.fulfillment_id, expected.fulfillment_id),
        ("request_id", body.record.request_id, expected.request_id),
        ("key_id", body.record.key_id, expected.key_id),
        ("model_id", body.record.model_id, expected.model_id),
        ("price", body.price, expected.price),
    )
    for name, actual, wanted in facts:
        if actual != wanted:
            raise UsageEvidenceError(f"usage evidence {name} does not match the grant")
    return body
