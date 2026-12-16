"""Immutable issuance evidence persistence.

The repository writes the domain's own table, named from its bundle's table
prefix, and signs and decodes evidence under its issuance label. No bearer
secret is stored: an owner's read obtains it from the key's authority.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import injected_time
from arkhai_api.evidence import (
    ExpectedIssuanceEvidenceV1,
    IssuanceEvidenceBodyV1,
    SignedIssuanceEvidenceV1,
    canonical_signed_issuance_evidence,
    decode_signed_issuance_evidence,
    encode_portable_fulfillment_ref,
    issuance_evidence_digest,
    sign_issuance_evidence,
    verify_issuance_evidence,
)
from market_identity import Signer, TrustedIdentitySet

from arkhai_api_selling.contributions import SellingContributions


class IssuanceEvidenceConflict(RuntimeError):
    """An immutable evidence identity was reused with changed data."""


class FulfillmentPublisher(Protocol):
    async def publish_fulfillment(
        self,
        *,
        condition_anchor: str,
        evidence: str | None,
    ) -> str: ...


@dataclass(frozen=True)
class EvidencePublication:
    evidence_digest: str
    evidence: SignedIssuanceEvidenceV1
    canonical_evidence: str


@dataclass(frozen=True)
class PortableEvidencePublication:
    evidence_digest: str
    attestation_uid: str
    fulfillment_ref: str


class IssuanceEvidenceRepository:
    """SQLite repository keyed by digest and unique fulfillment identity."""

    def __init__(self, db_path: str | Path, contributions: SellingContributions) -> None:
        self._db_path = str(db_path)
        self._label = contributions.label
        self._table = contributions.table("issuance_evidence")

    def store(
        self,
        evidence: SignedIssuanceEvidenceV1,
    ) -> EvidencePublication:
        canonical = canonical_signed_issuance_evidence(evidence)
        digest = issuance_evidence_digest(self._label, evidence)
        fulfillment_id = evidence.body.fulfillment_id
        connection = sqlite3.connect(self._db_path, timeout=30)
        try:
            connection.execute("BEGIN IMMEDIATE")
            by_digest = connection.execute(
                f"SELECT fulfillment_id, signed_evidence "
                f"FROM {self._table} WHERE evidence_digest = ?",
                (digest,),
            ).fetchone()
            by_fulfillment = connection.execute(
                f"SELECT evidence_digest, signed_evidence "
                f"FROM {self._table} WHERE fulfillment_id = ?",
                (fulfillment_id,),
            ).fetchone()
            if by_digest is not None:
                if by_digest != (fulfillment_id, canonical):
                    raise IssuanceEvidenceConflict(
                        "evidence digest is already bound to changed evidence"
                    )
                connection.commit()
                return EvidencePublication(digest, evidence, canonical)
            if by_fulfillment is not None:
                if by_fulfillment != (digest, canonical):
                    raise IssuanceEvidenceConflict(
                        "fulfillment_id is already bound to changed evidence"
                    )
                connection.commit()
                return EvidencePublication(digest, evidence, canonical)
            connection.execute(
                f"INSERT INTO {self._table}"
                "(evidence_digest, fulfillment_id, signed_evidence, created_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    digest,
                    fulfillment_id,
                    canonical,
                    injected_time.now_datetime().isoformat(),
                ),
            )
            connection.commit()
            return EvidencePublication(digest, evidence, canonical)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get(self, evidence_digest: str) -> SignedIssuanceEvidenceV1 | None:
        connection = sqlite3.connect(self._db_path, timeout=30)
        try:
            row = connection.execute(
                f"SELECT signed_evidence FROM {self._table} WHERE evidence_digest = ?",
                (evidence_digest,),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        evidence = decode_signed_issuance_evidence(self._label, str(row[0]))
        if issuance_evidence_digest(self._label, evidence) != evidence_digest:
            raise IssuanceEvidenceConflict(
                "stored issuance evidence no longer matches its digest"
            )
        return evidence


class IssuanceEvidenceService:
    """Signs, verifies, stores, resolves, and digest-publishes issuance evidence."""

    def __init__(
        self,
        repository: IssuanceEvidenceRepository,
        *,
        contributions: SellingContributions,
        signer: Signer,
        trusted_issuers: TrustedIdentitySet,
        clock: Callable[[], int] = injected_time.now,
        max_future_skew_seconds: int = 30,
    ) -> None:
        if signer.identity not in trusted_issuers:
            raise ValueError("evidence signer is not in the trusted issuer set")
        self._repository = repository
        self._label = contributions.label
        self._signer = signer
        self._trusted_issuers = trusted_issuers
        self._clock = clock
        self._max_future_skew_seconds = max_future_skew_seconds

    def body(self, **fields: object) -> IssuanceEvidenceBodyV1:
        """An evidence body under this service's label."""
        return IssuanceEvidenceBodyV1(domain=self._label.name, **fields)

    def publish(
        self,
        body: IssuanceEvidenceBodyV1,
    ) -> EvidencePublication:
        evidence = sign_issuance_evidence(self._label, body, self._signer)
        self._verify_self_consistent(evidence)
        return self._repository.store(evidence)

    def resolve(
        self,
        evidence_digest: str,
    ) -> SignedIssuanceEvidenceV1 | None:
        evidence = self._repository.get(evidence_digest)
        if evidence is None:
            return None
        self._verify_self_consistent(evidence)
        return evidence

    def resolve_verified(
        self,
        evidence_digest: str,
        *,
        expected: ExpectedIssuanceEvidenceV1,
    ) -> SignedIssuanceEvidenceV1 | None:
        evidence = self._repository.get(evidence_digest)
        if evidence is None:
            return None
        verify_issuance_evidence(
            self._label,
            evidence,
            expected=expected,
            trusted_issuers=self._trusted_issuers,
            now_unix=self._clock(),
            max_future_skew_seconds=self._max_future_skew_seconds,
        )
        return evidence

    async def publish_portable(
        self,
        body: IssuanceEvidenceBodyV1,
        *,
        publisher: FulfillmentPublisher,
        resolver_id: str,
    ) -> PortableEvidencePublication:
        publication = self.publish(body)
        attestation_uid = await publisher.publish_fulfillment(
            condition_anchor=body.condition_anchor,
            evidence=publication.canonical_evidence,
        )
        fulfillment_ref = encode_portable_fulfillment_ref(
            self._label,
            resolver_id=resolver_id,
            attestation_uid=attestation_uid,
            evidence_digest=publication.evidence_digest,
        )
        return PortableEvidencePublication(
            evidence_digest=publication.evidence_digest,
            attestation_uid=attestation_uid,
            fulfillment_ref=fulfillment_ref,
        )

    def _verify_self_consistent(
        self,
        evidence: SignedIssuanceEvidenceV1,
    ) -> None:
        body = evidence.body
        expected = ExpectedIssuanceEvidenceV1(
            condition_anchor=body.condition_anchor,
            obligation_ref=body.obligation_ref,
            fulfillment_id=body.fulfillment_id,
            grant_id=body.grant_id,
            service=body.service,
            resource_id=body.resource_id,
            quantity=body.quantity,
            key_mode=body.key_mode,
            key_id=body.key_id,
            owner=body.owner,
            buyer=body.buyer,
            claimant=body.claimant,
            issuer=body.issuer,
            request_digest=body.request_digest,
            funding_expiration_unix=body.committed_at_unix,
            terms_digest=body.terms_digest,
            request_charge=body.request_charge,
        )
        verify_issuance_evidence(
            self._label,
            evidence,
            expected=expected,
            trusted_issuers=self._trusted_issuers,
            now_unix=self._clock(),
            max_future_skew_seconds=self._max_future_skew_seconds,
        )
