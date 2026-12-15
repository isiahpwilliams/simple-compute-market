"""Keys, immutable credit grants, consumption, and metered admission.

The authority owns quota, key ownership, bearer hashes, balances, and grant
idempotency. Issuance compares the complete canonical command before any new
mutation; an exact retry converges on the committed grant while changed reuse
conflicts. Every label, offering mode, and key-namespace value comes from the
configuration the service root passes.

A key of a domain whose root composes metering is a spending allowance: a
request's bound is held, as a usage hold, before it is served and its measured usage settled
after, each priced here over the key's pinned terms, and every settle signs a
usage report. Such a key is never consumed, so every debit is held, priced and
reported.

A grant's unused allowance may be cancelled, once. No debit is attributed to a
grant as it is made: spending drains a key's oldest grants first, so what a
grant has left follows from the key's balance and the grants after it, and is
derived when it is cancelled.
"""

from __future__ import annotations

import hashlib
import json
import secrets as _secrets
import threading
from datetime import datetime, timezone
from typing import Any, Mapping, Optional, Sequence

import injected_time
from arkhai_api.amounts import UINT256_MAX
from arkhai_api.purchase import CREDIT_DIMENSION, credit_claim
from arkhai_api.issuance import (
    ADDRESSED_RESULT_VERSION,
    RESULT_VERSION,
    SUPPORTED_RESULT_VERSIONS,
    accepted_terms_digest,
)
from market_identity import Identity, IdentityScheme, canonical_json
from market_identity.records import principal_identity
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_contracts.models import KeyDisposition, RouteResource, issuance_request_model
from arkhai_api_contracts.refusals import (
    CHARGE_MISMATCH,
    METERED_KEY,
    REQUEST_MISMATCH,
    REQUEST_SETTLED,
    RESULT_VERSION_UNSUPPORTED,
    ROUTE_NOT_REGISTERED,
    ROUTE_SERVICE_MISMATCH,
    ROUTE_UNAVAILABLE,
)
from arkhai_api_contracts.routes import SELLER_ROLE
from market_site.ledger import CapacityConflictError, CapacityLedgerService

from arkhai_api_authority.models import (
    ApiKey,
    ConsumptionEvent,
    CreditGrant,
    GrantAddress,
    GrantCancellationRecord,
    GrantTerms,
    RouteEndpointRecord,
    UsageHold,
    UsageReport,
    UsageReportRead,
)
from arkhai_api_authority.profile import AuthorityConfig, Metering

#: The declaration attribute holding a route's resource block.
API_RESOURCE_ATTRIBUTE = "api_resource"

KEY_NOT_FOUND = "key_not_found"
KEY_NOT_OWNED = "key_not_owned"
KEY_REVOKED = "key_revoked"
QUOTA_EXHAUSTED = "quota_exhausted"
FULFILLMENT_CONFLICT = "fulfillment_conflict"
INSUFFICIENT_CREDITS = "insufficient_credits"
KEY_OUT_OF_SCOPE = "key_out_of_scope"
TERMS_DIGEST_MISMATCH = "terms_digest_mismatch"

# Every write of a key or a grant, and every registration of a route, runs
# under this lock, taken before the site ledger's serialization.
MUTATION_LOCK = threading.RLock()

#: How many of a key's consumptions an owner's read answers, newest first.
RECENT_USAGE = 20

_SECONDS_PER_DAY = 86_400

# The usage reports' one acknowledging reader: the ``seller`` role, the one
# storefront an authority sells through. The operator, whom request
# authentication admits on every route, reads them without acknowledging any.
_REPORT_READER = SELLER_ROLE


class IssuanceError(Exception):
    """Issuance refused; ``reason`` is the machine-readable code."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


class MeteringNotServed(Exception):
    """A reserve or settle reached an authority whose root composes no metering."""


class InvalidOwner(ValueError):
    """An owner named as no marketplace principal is written: ``<scheme>:<identifier>``, canonical."""

    def __init__(self, owner: str, message: str) -> None:
        super().__init__(message)
        self.owner = owner
        self.message = message


def select_result_version(named: Sequence[int] | None) -> int:
    """The result version answered to a caller naming ``named``.

    The highest the authority supports among them, chosen from the names alone
    and never from the resource's state; the first to a caller naming none. A
    caller naming none the authority supports is refused, told which side to
    upgrade where every version it names is older, or every one newer, than
    those supported.
    """
    if named is None:
        return RESULT_VERSION
    supported = [version for version in named if version in SUPPORTED_RESULT_VERSIONS]
    if not supported:
        raise IssuanceError(
            RESULT_VERSION_UNSUPPORTED,
            "none of the result versions named is supported; supported: "
            + ", ".join(str(version) for version in SUPPORTED_RESULT_VERSIONS)
            + _upgrade_advice(named),
        )
    return max(supported)


def _upgrade_advice(named: Sequence[int]) -> str:
    if named and all(version < min(SUPPORTED_RESULT_VERSIONS) for version in named):
        return "; upgrade the storefront to a release naming one"
    if named and all(version > max(SUPPORTED_RESULT_VERSIONS) for version in named):
        return "; upgrade the issuing service to a release supporting one"
    return ""


def stored_service_identity(route_resource: type[RouteResource], block: Any) -> str | None:
    """The service identity a stored route block states; a block its domain cannot read states none."""
    if not isinstance(block, Mapping):
        return None
    try:
        return route_resource.model_validate(block).service_identity
    except ValidationError:
        return None


def _within_domain(balance: int) -> int:
    """``balance``, or a refusal naming the bound when it leaves the uint256 domain."""
    if balance > UINT256_MAX:
        raise ValueError("the resulting balance would exceed 2^256 - 1, the uint256 domain")
    return balance


def _held_credits(reservation: Mapping[str, Any]) -> int | None:
    """The credits a reservation holds, read from its dimensions, or None where it holds none."""
    held = (reservation.get("dimensions") or {}).get(CREDIT_DIMENSION)
    if held is None or held != int(held):
        return None
    return int(held)


def _hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _new_secret(key_id: str) -> str:
    """Bearer secret, self-describing so middlewares can derive the key id
    from the Authorization header alone: ``<key_id>.<random>``."""
    return f"{key_id}.{_secrets.token_urlsafe(32)}"


def derive_key_id(key_prefix: str, fulfillment_id: str) -> str:
    """Derive one stable new-key identifier, in the deployment's key namespace, from the grant key."""

    digest = hashlib.sha256(f"key:{fulfillment_id}".encode("utf-8")).hexdigest()
    return f"{key_prefix}_{digest[:16]}"


def _principal(
    scheme: str | None,
    identifier: str | None,
    *,
    field: str,
) -> Identity | None:
    if scheme is None and identifier is None:
        return None
    if scheme is None or identifier is None:
        raise ValueError(f"{field} requires both scheme and identifier")
    return Identity(scheme=IdentityScheme(scheme), identifier=identifier)


def _owner_admits(
    key: ApiKey,
    buyer: Identity | None,
) -> tuple[bool, str]:
    """Authorize an exact canonical principal against the key owner."""
    owner = _principal(key.owner_scheme, key.owner_id, field="stored owner")
    if owner is None:
        return True, ""
    if buyer == owner:
        return True, ""
    return False, "key is bound to a different marketplace principal"


def _creating_grant(db: Session, key_id: str) -> CreditGrant | None:
    """The issuance grant that created ``key_id``, which scopes the key."""
    return (
        db.query(CreditGrant)
        .filter(CreditGrant.key_id == key_id, CreditGrant.fulfillment_id.isnot(None))
        .order_by(CreditGrant.id.asc())
        .first()
    )


def _first_grant(db: Session, key_id: str) -> tuple[CreditGrant | None, GrantTerms | None]:
    """The issuance grant that created ``key_id``, which scopes the key, and its terms row."""
    grant = _creating_grant(db, key_id)
    if grant is None:
        return None, None
    return grant, db.get(GrantTerms, grant.id)


def _utc_text(instant: datetime) -> str:
    """An instant in ISO 8601, read as UTC where the database returns it without a zone."""
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.isoformat()


def _in_scope(
    grant: CreditGrant | None, *, service: str | None, resource_id: str | None
) -> bool:
    """Whether a key's first grant names the service and resource a caller expects."""
    if service is None and resource_id is None:
        return True
    if grant is None:
        return False
    return (service is None or grant.service == service) and (
        resource_id is None or grant.resource_id == resource_id
    )


def _settle_event(request_id: str) -> str:
    """The idempotency key of the consumption event a settle's debit records."""
    return f"settle:{request_id}"


def _canonical_text(value: Mapping[str, Any], *, what: str) -> str:
    """``value`` as canonical JSON text, by which a repeated request is recognised."""
    try:
        return canonical_json(dict(value)).decode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"the {what} is not a canonical JSON object: {exc}") from exc


def _pinned_charge(row: GrantTerms | None) -> int | None:
    """The per-request charge a terms row pins; none for no row, or terms pinning none."""
    if row is None or row.request_charge is None:
        return None
    return int(row.request_charge)


def _pinned(row: GrantTerms | None) -> tuple[str | None, int | None]:
    """The terms digest and request charge a grant pins, by which a replay or top-up is compared."""
    return (None if row is None else row.terms_digest, _pinned_charge(row))


def _pinned_terms(row: GrantTerms | None) -> dict[str, Any]:
    """A terms row as the wire carries it, empty when unpinned, with no charge when it pins none.

    A payload that does not match its digest is a corrupt store, so the read fails.
    """
    if row is None:
        return {}
    accepted_terms = json.loads(row.accepted_terms)
    if accepted_terms_digest(accepted_terms) != row.terms_digest:
        raise RuntimeError(f"grant {row.grant_id} terms do not match their digest")
    terms: dict[str, Any] = {"accepted_terms": accepted_terms, "terms_digest": row.terms_digest}
    charge = _pinned_charge(row)
    if charge is not None:
        terms["request_charge"] = charge
    return terms


class KeysService:
    """Key/grant/consumption operations over the credits tables."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        capacity_ledger: CapacityLedgerService,
        *,
        config: AuthorityConfig,
    ) -> None:
        self._session_factory = session_factory
        self._ledger = capacity_ledger
        self._lock = MUTATION_LOCK
        self._label = config.label
        self._profile = config.profile
        self._key_prefix = config.key_prefix
        self._metering = config.metering
        self._request_model = issuance_request_model(config.label)

    # ------------------------------------------------------------------
    # Issuance (settlement fulfillment)
    # ------------------------------------------------------------------

    def issue(
        self,
        *,
        fulfillment_id: str,
        negotiation_id: str,
        owner_scheme: str,
        owner_id: str,
        service: str,
        resource_id: str,
        quantity: int,
        key_mode: str,
        request_digest: str,
        key_id: str | None = None,
        capacity_reservation_id: str | None = None,
        accepted_terms: Mapping[str, Any] | None = None,
        terms_digest: str | None = None,
        request_charge: int | None = None,
        result_versions: Sequence[int] | None = None,
    ) -> dict[str, Any]:
        """Atomically commit one immutable grant under ``fulfillment_id``.

        Accepted terms are stored beside the grant and read back only through
        ``verify`` and ``list_grants``; the result is the same with or without them.

        ``result_versions`` are the result versions the caller accepts, which
        no digest or replay comparison covers; `select_result_version` chooses
        the one answered, and refuses before anything is written. Where that is
        the version carrying an address, a repeat is answered from its grant
        before the route is judged, and the route is judged before the key, so
        a storefront's mistake is not named as a fault of the buyer's key: a
        grant is made only over an enabled route, or a disabled one whose hold
        the purchase placed, under the route's service identity, and answers
        the route's address, recorded beside the grant. A repeat returns the
        recorded address, and a repeat of a grant with none recorded records
        and returns the route's then. Otherwise the first version is answered,
        with no address and none recorded, and no route is judged.
        """
        addressed = select_result_version(result_versions) == ADDRESSED_RESULT_VERSION

        owner = _principal(owner_scheme, owner_id, field="owner")
        if owner is None:
            raise ValueError("owner is required")
        terms = None if accepted_terms is None else dict(accepted_terms)
        if terms is not None and terms_digest != accepted_terms_digest(terms):
            raise IssuanceError(
                TERMS_DIGEST_MISMATCH, "terms_digest does not match accepted_terms"
            )
        key_target = KeyDisposition(mode=key_mode, key_id=key_id)
        self._request_model(
            negotiation_id=negotiation_id,
            fulfillment_id=fulfillment_id,
            owner=owner,
            service=service,
            resource_id=resource_id,
            quantity=quantity,
            key=key_target,
            request_digest=request_digest,
            capacity_reservation_id=capacity_reservation_id,
            accepted_terms=terms,
            terms_digest=terms_digest,
            request_charge=request_charge,
            result_versions=None if result_versions is None else list(result_versions),
        )
        pinned = (terms_digest, request_charge)

        with self._lock, self._session_factory() as db:
            prior = (
                db.query(CreditGrant)
                .filter(CreditGrant.fulfillment_id == fulfillment_id)
                .first()
            )
            if prior is not None:
                self._assert_replay(
                    prior,
                    negotiation_id=negotiation_id,
                    owner=owner,
                    service=service,
                    resource_id=resource_id,
                    quantity=quantity,
                    key=key_target,
                    request_digest=request_digest,
                    pinned=pinned,
                    prior_terms=db.get(GrantTerms, prior.id),
                )
                return self._reissue(db, prior, addressed=addressed)

            if addressed:
                self._judge_route(
                    db,
                    service=service,
                    resource_id=resource_id,
                    fulfillment_id=fulfillment_id,
                    capacity_reservation_id=capacity_reservation_id,
                )

            secret: str | None = None
            if key_target.mode == "existing":
                key = db.get(ApiKey, key_target.key_id)
                if key is None:
                    raise IssuanceError(
                        KEY_NOT_FOUND,
                        f"key {key_target.key_id!r} not found",
                    )
                if key.status != "active":
                    raise IssuanceError(
                        KEY_REVOKED,
                        f"key {key_target.key_id!r} is {key.status}",
                    )
                admitted, why = _owner_admits(key, owner)
                if not admitted:
                    raise IssuanceError(KEY_NOT_OWNED, why)
                # One balance is spent on what every grant bought, at one charge,
                # so a top-up must match the first grant's scope and terms.
                first, first_terms = _first_grant(db, key.key_id)
                first_pinned = _pinned(first_terms)
                if first is None:
                    raise IssuanceError(
                        KEY_OUT_OF_SCOPE, f"key {key.key_id!r} has no issuance grant to scope it"
                    )
                if (first.service, first.resource_id) != (service, resource_id) or first_pinned != pinned:
                    raise IssuanceError(
                        KEY_OUT_OF_SCOPE,
                        f"key {key.key_id!r} is scoped to service {first.service!r}, "
                        f"resource {first.resource_id!r}, and the terms of its first grant",
                    )
            else:
                new_id = derive_key_id(self._key_prefix, fulfillment_id)
                key = db.get(ApiKey, new_id)
                if key is None:
                    secret = _new_secret(new_id)
                    key = ApiKey(
                        key_id=new_id,
                        secret_hash=_hash_secret(secret),
                        owner_scheme=owner.scheme.value,
                        owner_id=owner.identifier,
                        status="active",
                        balance=0,
                    )
                    db.add(key)
                else:
                    stored_owner = _principal(
                        key.owner_scheme,
                        key.owner_id,
                        field="stored owner",
                    )
                    if stored_owner != owner:
                        raise IssuanceError(
                            FULFILLMENT_CONFLICT,
                            "derived key is bound to another canonical owner",
                        )
                    if key.status != "active":
                        raise IssuanceError(
                            KEY_REVOKED,
                            f"key {new_id!r} is {key.status}",
                        )
                    secret = _new_secret(key.key_id)
                    key.secret_hash = _hash_secret(secret)

            new_balance = _within_domain(int(key.balance or 0) + int(quantity))
            committed_reservation = self._commit_quota(
                fulfillment_id=fulfillment_id,
                negotiation_id=negotiation_id,
                quantity=quantity,
                capacity_reservation_id=capacity_reservation_id,
                resource_id=resource_id,
            )
            grant = CreditGrant(
                key_id=key.key_id,
                fulfillment_id=fulfillment_id,
                negotiation_id=negotiation_id,
                service=service,
                resource_id=resource_id,
                key_mode=key_target.mode,
                key_target_id=key_target.key_id,
                owner_scheme=owner.scheme.value,
                owner_id=owner.identifier,
                request_digest=request_digest,
                capacity_reservation_id=committed_reservation,
                result_balance=new_balance,
                quantity=int(quantity),
                reason="issuance",
            )
            db.add(grant)
            key.balance = new_balance
            base_url = self._route_address(db, resource_id) if addressed else None
            try:
                if terms is not None or base_url is not None:
                    db.flush()
                if base_url is not None:
                    db.add(GrantAddress(grant_id=grant.id, base_url=base_url))
                if terms is not None:
                    db.add(
                        GrantTerms(
                            grant_id=grant.id,
                            accepted_terms=canonical_json(terms).decode("utf-8"),
                            terms_digest=terms_digest,
                            request_charge=None if request_charge is None else int(request_charge),
                        )
                    )
                db.commit()
            except IntegrityError:
                db.rollback()
                prior = (
                    db.query(CreditGrant)
                    .filter(CreditGrant.fulfillment_id == fulfillment_id)
                    .first()
                )
                if prior is None:
                    raise
                self._assert_replay(
                    prior,
                    negotiation_id=negotiation_id,
                    owner=owner,
                    service=service,
                    resource_id=resource_id,
                    quantity=quantity,
                    key=key_target,
                    request_digest=request_digest,
                    pinned=pinned,
                    prior_terms=db.get(GrantTerms, prior.id),
                )
                return self._reissue(db, prior, addressed=addressed)
            db.refresh(grant)
            return self._grant_result(
                grant,
                key,
                secret=secret,
                already_issued=False,
                base_url=base_url,
            )

    @staticmethod
    def _assert_replay(
        prior: CreditGrant,
        *,
        negotiation_id: str,
        owner: Identity,
        service: str,
        resource_id: str,
        quantity: int,
        key: KeyDisposition,
        request_digest: str,
        pinned: tuple[str | None, int | None],
        prior_terms: GrantTerms | None,
    ) -> None:
        stored_pinned = _pinned(prior_terms)
        expected = (
            negotiation_id,
            owner.scheme.value,
            owner.identifier,
            service,
            resource_id,
            int(quantity),
            key.mode,
            key.key_id,
            request_digest,
            pinned,
        )
        stored = (
            prior.negotiation_id,
            prior.owner_scheme,
            prior.owner_id,
            prior.service,
            prior.resource_id,
            int(prior.quantity),
            prior.key_mode,
            prior.key_target_id,
            prior.request_digest,
            stored_pinned,
        )
        if stored != expected:
            raise IssuanceError(
                FULFILLMENT_CONFLICT,
                "fulfillment_id is already bound to a different issuance request",
            )

    def _reissue(self, db: Session, prior: CreditGrant, *, addressed: bool) -> dict[str, Any]:
        """Return the committed grant and rotate only an unused new-key secret."""

        key = db.get(ApiKey, prior.key_id)
        if key is None:
            raise RuntimeError("committed grant references a missing API key")
        owner = _principal(prior.owner_scheme, prior.owner_id, field="grant owner")
        admitted, why = _owner_admits(key, owner)
        if not admitted:
            raise IssuanceError(KEY_NOT_OWNED, why)
        # The address is resolved before a secret is rotated, so a repeat
        # refused for want of its route changes nothing.
        base_url: str | None = None
        record_address = False
        if addressed:
            base_url = self._recorded_address(db, prior)
            if base_url is None:
                base_url = self._route_address(db, str(prior.resource_id))
                if base_url is None:
                    raise IssuanceError(
                        ROUTE_NOT_REGISTERED,
                        f"resource {prior.resource_id!r} has no registered route to address its grant",
                    )
                record_address = True
        secret: str | None = None
        if prior.key_mode == "new" and key.status == "active":
            consumed = (
                db.query(ConsumptionEvent)
                .filter(ConsumptionEvent.key_id == key.key_id)
                .first()
            )
            if consumed is None:
                secret = _new_secret(key.key_id)
                key.secret_hash = _hash_secret(secret)
        if record_address:
            db.add(GrantAddress(grant_id=prior.id, base_url=base_url))
        db.commit()
        return self._grant_result(
            prior,
            key,
            secret=secret,
            already_issued=True,
            base_url=base_url,
        )

    def _judge_route(
        self,
        db: Session,
        *,
        service: str,
        resource_id: str,
        fulfillment_id: str,
        capacity_reservation_id: str | None,
    ) -> None:
        """Refuse an issuance its route does not admit.

        A declared resource with no endpoint record awaits its route and is
        retried. A resource with no declaration, or a route not enabled, is
        unavailable, unless the purchase holds quota placed while it was
        enabled: the buyer has paid. The route's service identity is the
        authority's record; the request's statement of it is the storefront's.
        """
        declaration = next(
            (row for row in self._ledger.list_resources() if row["resource_id"] == resource_id), None
        )
        if declaration is None:
            raise IssuanceError(ROUTE_UNAVAILABLE, f"resource {resource_id!r} is not declared")
        if db.get(RouteEndpointRecord, resource_id) is None:
            raise IssuanceError(
                ROUTE_NOT_REGISTERED, f"resource {resource_id!r} is declared and its route is not registered"
            )
        if not declaration["enabled"] and not self._holds(
            self._live_hold(fulfillment_id, capacity_reservation_id), resource_id
        ):
            raise IssuanceError(
                ROUTE_UNAVAILABLE, f"route {resource_id!r} is not enabled and the purchase holds no quota on it"
            )
        identity = stored_service_identity(
            self._profile.route_resource, declaration["attributes"].get(API_RESOURCE_ATTRIBUTE)
        )
        if identity != service:
            raise IssuanceError(
                ROUTE_SERVICE_MISMATCH,
                f"route {resource_id!r} serves {identity!r}, not {service!r}",
            )

    def _holds(self, reservation: Mapping[str, Any] | None, resource_id: str) -> bool:
        """Whether ``reservation`` is a hold on ``resource_id``."""
        return reservation is not None and self._ledger.get_reservation_backing_resource_id(
            reservation["capacity_reservation_id"]
        ) == resource_id

    def _live_hold(self, fulfillment_id: str, capacity_reservation_id: str | None) -> dict[str, Any] | None:
        """The quota hold the purchase placed, while it is held."""
        self._ledger.expire_due_holds()
        reservation = self._ledger.get_reservation_by_escrow(fulfillment_id)
        if reservation is None and capacity_reservation_id:
            reservation = self._ledger.get_reservation(capacity_reservation_id)
        if reservation is not None and reservation["state"] in {"reserved", "leased"}:
            return reservation
        return None

    @staticmethod
    def _recorded_address(db: Session, grant: CreditGrant) -> str | None:
        recorded = db.get(GrantAddress, grant.id)
        return None if recorded is None else str(recorded.base_url)

    @staticmethod
    def _route_address(db: Session, resource_id: str) -> str | None:
        route = db.get(RouteEndpointRecord, resource_id)
        return None if route is None else str(route.base_url)

    def _grant_result(
        self,
        grant: CreditGrant,
        key: ApiKey,
        *,
        secret: str | None,
        already_issued: bool,
        base_url: str | None,
    ) -> dict[str, Any]:
        owner = _principal(grant.owner_scheme, grant.owner_id, field="grant owner")
        committed_at = grant.granted_at
        if committed_at.tzinfo is None:
            committed_at = committed_at.replace(tzinfo=timezone.utc)
        # The address is absent, never null, from the first result version.
        versioned = (
            {"schema": self._label.issuance_result_schema}
            if base_url is None
            else {"schema": self._label.addressed_issuance_result_schema, "base_url": base_url}
        )
        return {
            **versioned,
            "fulfillment_id": grant.fulfillment_id,
            "grant_id": grant.fulfillment_id,
            "negotiation_id": grant.negotiation_id,
            "owner": owner.model_dump(mode="json") if owner else None,
            "service": grant.service,
            "resource_id": grant.resource_id,
            "quantity": int(grant.quantity),
            "key_mode": grant.key_mode,
            "key_id": key.key_id,
            "balance": int(
                grant.result_balance
                if grant.result_balance is not None
                else key.balance or 0
            ),
            "request_digest": grant.request_digest,
            "committed_at_unix": int(committed_at.timestamp()),
            "capacity_reservation_id": grant.capacity_reservation_id,
            "already_issued": already_issued,
            "secret": secret,
        }

    def _commit_quota(
        self,
        *,
        fulfillment_id: str,
        negotiation_id: str,
        quantity: int,
        capacity_reservation_id: str | None,
        resource_id: str,
    ) -> str:
        reservation = self._live_hold(fulfillment_id, capacity_reservation_id)
        if reservation is not None:
            backing_resource = self._ledger.get_reservation_backing_resource_id(
                reservation["capacity_reservation_id"]
            )
            if (
                reservation["offering_mode"] != self._profile.offering_mode
                or _held_credits(reservation) != quantity
                or backing_resource != resource_id
                or reservation["deal_ref"].get("negotiation_id") != negotiation_id
            ):
                raise IssuanceError(
                    FULFILLMENT_CONFLICT,
                    "quota hold does not match the authorized purchase",
                )
            committed = self._ledger.commit(
                capacity_reservation_id=reservation["capacity_reservation_id"],
                lease_end_utc=None,
                idempotency_ref=fulfillment_id,
            )
            if committed is not None:
                return str(committed["capacity_reservation_id"])

        # Credits are claimed as a dimension, which the ledger holds exactly;
        # its scalar mirror is an INTEGER column, and the ledger a root
        # composes mirrors a dimension no route declares. A purchase-time
        # hold this issuance commits was claimed in the same shape.
        claim = credit_claim(
            offering_mode=self._profile.offering_mode,
            resource_id=resource_id,
            quantity=quantity,
        )
        # The quota ledger's correlation field is named escrow_uid; its value
        # here is the neutral fulfillment ID, not a settlement reference. The
        # issuance is the fulfillment's one placement, so a retry of it is
        # answered with the reservation it made.
        reserved = self._ledger.reserve(
            placement_key=f"{fulfillment_id}:issuance",
            claim=claim,
            deal_ref={
                "escrow_uid": fulfillment_id,
                "negotiation_id": negotiation_id,
            },
        )
        if reserved is None:
            raise IssuanceError(
                QUOTA_EXHAUSTED,
                f"no quota resource can cover {quantity} units",
            )
        try:
            committed = self._ledger.commit(
                capacity_reservation_id=reserved["capacity_reservation_id"],
                lease_end_utc=None,
                idempotency_ref=fulfillment_id,
            )
        except CapacityConflictError as exc:
            raise IssuanceError(QUOTA_EXHAUSTED, str(exc)) from exc
        if committed is None:
            raise IssuanceError(QUOTA_EXHAUSTED, "quota commitment disappeared")
        return str(committed["capacity_reservation_id"])

    def get_credit_issuance(
        self, fulfillment_id: str, *, result_versions: Sequence[int] | None = None
    ) -> dict[str, Any] | None:
        """Return a committed grant projection without bearer material.

        The version answered is chosen as an issuance's is. The one carrying an
        address is answered only where the grant records one; a read records
        nothing.
        """
        addressed = select_result_version(result_versions) == ADDRESSED_RESULT_VERSION

        with self._lock, self._session_factory() as db:
            grant = (
                db.query(CreditGrant)
                .filter(CreditGrant.fulfillment_id == fulfillment_id)
                .first()
            )
            if grant is None:
                return None
            key = db.get(ApiKey, grant.key_id)
            if key is None:
                raise RuntimeError("committed grant references a missing API key")
            return self._grant_result(
                grant,
                key,
                secret=None,
                already_issued=True,
                base_url=self._recorded_address(db, grant) if addressed else None,
            )

    # ------------------------------------------------------------------
    # Middleware-facing: consume / verify
    # ------------------------------------------------------------------

    def consume(
        self,
        *,
        key_id: str,
        amount: int,
        idempotency_key: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Decrement ``amount`` credits. Outcome dict, never raises for
        market-state conditions. Judged in order: an unknown key; a named
        ``service`` or ``resource_id`` the key's first grant does not match,
        ``key_out_of_scope`` with no balance; on an authority composing
        metering, ``metered_key``, since such a key is debited by settle
        alone; a repeat of a recorded
        ``idempotency_key``, at the recorded amount or on a key whose first
        grant pins no charge, answered as a duplicate; a revoked key; an
        ``amount`` other than a pinned key's request charge, a repeat at
        another amount included, ``charge_mismatch``; the balance. A key
        whose first grant pins no charge — no terms, or terms alone — is
        charged the amount sent:

        - ``{"ok": True, "consumed": N, "balance": B}``
        - ``{"ok": True, "consumed": 0, "balance": B, "duplicate": True}``
          — the idempotency key was already applied
        - ``{"ok": False, "reason": ..., "balance": B}`` — not found /
          metered / revoked / charge mismatch / insufficient credits
        - ``{"ok": False, "reason": "key_out_of_scope", "balance": 0}``
        """
        if amount < 1:
            raise ValueError(f"amount must be >= 1, got {amount}")
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"ok": False, "reason": KEY_NOT_FOUND, "balance": 0}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"ok": False, "reason": KEY_OUT_OF_SCOPE, "balance": 0}
            if self._metering is not None:
                return {"ok": False, "reason": METERED_KEY, "balance": int(key.balance or 0)}
            charge = _pinned_charge(first_terms)
            seen = (
                db.query(ConsumptionEvent)
                .filter(
                    ConsumptionEvent.key_id == key_id,
                    ConsumptionEvent.idempotency_key == idempotency_key,
                )
                .first()
            )
            if seen is not None and (charge is None or int(seen.amount) == amount):
                return {
                    "ok": True,
                    "consumed": 0,
                    "duplicate": True,
                    "balance": int(key.balance or 0),
                }
            if key.status != "active":
                return {
                    "ok": False,
                    "reason": KEY_REVOKED,
                    "balance": int(key.balance or 0),
                }
            if charge is not None and (seen is not None or amount != charge):
                return {
                    "ok": False,
                    "reason": CHARGE_MISMATCH,
                    "balance": int(key.balance or 0),
                }
            balance = int(key.balance or 0)
            if balance < amount:
                return {
                    "ok": False,
                    "reason": INSUFFICIENT_CREDITS,
                    "balance": balance,
                }
            db.add(
                ConsumptionEvent(
                    key_id=key_id,
                    amount=int(amount),
                    idempotency_key=idempotency_key,
                )
            )
            key.balance = balance - int(amount)
            db.commit()
            return {"ok": True, "consumed": int(amount), "balance": int(key.balance)}

    def consume_batch(self, items: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Apply a middleware flush; items are independent, order kept, and
        each is scoped and refused exactly as a single ``consume``."""
        return [
            self.consume(
                key_id=str(item["key_id"]),
                amount=int(item["amount"]),
                idempotency_key=str(item["idempotency_key"]),
                service=item.get("service"),
                resource_id=item.get("resource_id"),
            )
            for item in items
        ]

    def verify(
        self,
        *,
        key_id: str,
        secret: str,
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Check a presented bearer secret. Constant-time hash compare;
        ``valid`` only for an active key with a matching secret.

        A valid key carries its pinned terms, omitted when unpinned, and its
        request charge, omitted where its terms pin none. A named
        ``service`` or ``resource_id`` its first grant does not match answers
        ``key_out_of_scope``, with no balance and no terms.
        """
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"valid": False, "status": None, "balance": 0}
            matches = _secrets.compare_digest(
                _hash_secret(secret),
                str(key.secret_hash),
            )
            valid = bool(matches and key.status == "active")
            if not valid:
                return {"valid": False, "status": key.status, "balance": int(key.balance or 0)}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"valid": False, "status": KEY_OUT_OF_SCOPE, "balance": 0}
            return {
                "valid": True,
                "status": key.status,
                "balance": int(key.balance or 0),
                **_pinned_terms(first_terms),
            }

    # ------------------------------------------------------------------
    # Metered admission: reserve, settle, and the usage reports
    # ------------------------------------------------------------------

    def _require_metering(self) -> Metering:
        if self._metering is None:
            raise MeteringNotServed("this authority composes no usage contribution and meters nothing")
        return self._metering

    def reserve(
        self,
        *,
        key_id: str,
        request_id: str,
        bound: Mapping[str, Any],
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Place a usage hold of the amount ``bound`` prices at on ``key_id`` for ``request_id``.

        Judged in order: an unknown key; a scope its first grant does not
        match; a usage hold already under ``request_id``, answered when its
        bound and scope are the ones sent and refused ``request_mismatch``
        otherwise; a request already settled, ``request_settled``; a revoked
        key; the free allowance — the balance less every live usage hold —
        against the bound's price. A usage hold whose deadline has passed is
        deleted first, so it counts against nothing. Nothing is written but
        the usage hold.

        - ``{"ok": True, "held": H, "balance": B, "available": A, "hold_seconds": S}``
        - ``{"ok": False, "reason": "insufficient_credits", "balance": B, "available": A, "required": R}``
        - ``{"ok": False, "reason": ..., "balance": B, "available": A}`` —
          mismatch / settled / revoked
        - ``{"ok": False, "reason": ..., "balance": 0}`` — not found / out of
          scope, as a consume's
        """
        metering = self._require_metering()
        bound_text = _canonical_text(bound, what="bound")
        with self._lock, self._session_factory() as db:
            now = injected_time.now()
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"ok": False, "reason": KEY_NOT_FOUND, "balance": 0}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"ok": False, "reason": KEY_OUT_OF_SCOPE, "balance": 0}
            self._lapse_usage_holds(db, key_id, now)
            balance = int(key.balance or 0)
            available = max(0, balance - self._usage_held(db, key_id))
            held = db.get(UsageHold, (key_id, request_id))
            if held is not None:
                db.commit()
                if (held.bound, held.service, held.resource_id) != (bound_text, service, resource_id):
                    return {"ok": False, "reason": REQUEST_MISMATCH, "balance": balance, "available": available}
                return {
                    "ok": True,
                    "held": int(held.amount),
                    "balance": balance,
                    "available": available,
                    "hold_seconds": int(held.deadline_unix) - now,
                }
            if self._settled(db, key_id, request_id) is not None or self._debited(db, key_id, request_id):
                db.commit()
                return {"ok": False, "reason": REQUEST_SETTLED, "balance": balance, "available": available}
            if key.status != "active":
                db.commit()
                return {"ok": False, "reason": KEY_REVOKED, "balance": balance, "available": available}
            required = metering.usage.price_bound(bound, _pinned_terms(first_terms).get("accepted_terms", {}))
            if required > available:
                db.commit()
                return {
                    "ok": False,
                    "reason": INSUFFICIENT_CREDITS,
                    "balance": balance,
                    "available": available,
                    "required": required,
                }
            db.add(
                UsageHold(
                    key_id=key_id,
                    request_id=request_id,
                    service=service,
                    resource_id=resource_id,
                    bound=bound_text,
                    amount=required,
                    deadline_unix=now + metering.hold_seconds,
                )
            )
            db.commit()
            return {
                "ok": True,
                "held": required,
                "balance": balance,
                "available": available - required,
                "hold_seconds": metering.hold_seconds,
            }

    def settle(
        self,
        *,
        key_id: str,
        request_id: str,
        usage: Mapping[str, Any],
        service: str | None = None,
        resource_id: str | None = None,
    ) -> dict[str, Any]:
        """Debit what ``usage`` charges for ``request_id``, release its usage hold, and sign its report.

        Judged in order: an unknown key; a scope its first grant does not
        match; a settled request, answered with what it recorded when its
        usage and scope are the ones sent and refused ``request_mismatch``
        otherwise; a request whose report the retention pruned but whose debit
        stands, ``request_settled``, since only the debit remains to answer
        from; a live usage hold under another scope, ``request_mismatch``. A
        settle is otherwise admitted whatever the key's status, so usage a
        revoked key's request consumed is still debited and reported.

        The debit is the derived charge, capped at the request's usage hold
        plus the free allowance, the free allowance alone where no usage hold
        is live, so the balance never falls below what the key's other live
        usage holds need; a charge beyond the cap is the provider's loss, and
        the report states both figures. The debit is recorded as the key's
        consumption event, the usage hold deleted, and the report signed and
        stored under the next position,
        in one transaction under the authority's lock, so no position commits
        behind one a reader has seen.

        - ``{"ok": True, "charge": C, "debited": D, "balance": B, "position": P}``,
          with ``"duplicate": True`` for a repeat
        - ``{"ok": False, "reason": ..., "balance": B}`` — not found / out of
          scope / mismatch / settled
        """
        metering = self._require_metering()
        usage_text = _canonical_text(usage, what="usage")
        with self._lock, self._session_factory() as db:
            now = injected_time.now()
            key = db.get(ApiKey, key_id)
            if key is None:
                return {"ok": False, "reason": KEY_NOT_FOUND, "balance": 0}
            first, first_terms = _first_grant(db, key_id)
            if not _in_scope(first, service=service, resource_id=resource_id):
                return {"ok": False, "reason": KEY_OUT_OF_SCOPE, "balance": 0}
            if first is None:
                raise ValueError(f"key {key_id!r} has no issuance grant to meter against")
            self._lapse_usage_holds(db, key_id, now)
            balance = int(key.balance or 0)
            recorded = self._settled(db, key_id, request_id)
            if recorded is not None:
                db.commit()
                if (recorded.usage, recorded.service, recorded.resource_id) != (usage_text, service, resource_id):
                    return {"ok": False, "reason": REQUEST_MISMATCH, "balance": balance}
                return {
                    "ok": True,
                    "charge": int(recorded.charge),
                    "debited": int(recorded.debited),
                    "balance": balance,
                    "position": int(recorded.position),
                    "duplicate": True,
                }
            if self._debited(db, key_id, request_id):
                db.commit()
                return {"ok": False, "reason": REQUEST_SETTLED, "balance": balance}
            hold = db.get(UsageHold, (key_id, request_id))
            if hold is not None and (hold.service, hold.resource_id) != (service, resource_id):
                db.commit()
                return {"ok": False, "reason": REQUEST_MISMATCH, "balance": balance}
            terms = _pinned_terms(first_terms).get("accepted_terms", {})
            model_id = str(first.service)
            charge = metering.usage.price_usage(
                usage, terms, model_id=model_id, key_id=key_id, request_id=request_id
            )
            others = self._usage_held(db, key_id) - (0 if hold is None else int(hold.amount))
            debited = min(charge, max(0, balance - others))
            evidence = metering.usage.signed_report(
                usage,
                terms,
                model_id=model_id,
                key_id=key_id,
                request_id=request_id,
                debited=debited,
                grant_id=str(first.fulfillment_id),
                fulfillment_id=str(first.fulfillment_id),
                recorded_at_unix=now,
            )
            position = self._last_position(db) + 1
            if hold is not None:
                db.delete(hold)
            if debited:
                db.add(ConsumptionEvent(key_id=key_id, amount=debited, idempotency_key=_settle_event(request_id)))
                key.balance = balance - debited
            db.add(
                UsageReport(
                    position=position,
                    key_id=key_id,
                    request_id=request_id,
                    service=service,
                    resource_id=resource_id,
                    usage=usage_text,
                    charge=charge,
                    debited=debited,
                    evidence=evidence,
                    recorded_at_unix=now,
                )
            )
            self._prune_reports(db, metering, now)
            db.commit()
            return {
                "ok": True,
                "charge": charge,
                "debited": debited,
                "balance": balance - debited,
                "position": position,
            }

    def list_usage_reports(self, *, reader: str, after: int = 0, limit: int = 100) -> dict[str, Any]:
        """The reports after position ``after``, in order, at most ``limit``, and the position to read after next.

        ``reader`` is the admitted caller's role. The ``seller``'s read after a
        position acknowledges every report up to it, at most the last one
        stored, so the retention prunes it only from then on: a report the
        storefront has not read is still owed and kept. Any other caller's
        read, the operator's, acknowledges nothing. Positions are dense, so a
        reader finding one missing knows it was pruned.
        """
        with self._lock, self._session_factory() as db:
            if reader == _REPORT_READER:
                self._record_read(db, min(int(after), self._last_position(db)))
            rows = (
                db.query(UsageReport)
                .filter(UsageReport.position > int(after))
                .order_by(UsageReport.position.asc())
                .limit(int(limit))
                .all()
            )
            db.commit()
            return {
                "reports": [{"position": int(row.position), "evidence": str(row.evidence)} for row in rows],
                "next": int(rows[-1].position) if rows else int(after),
            }

    @staticmethod
    def _lapse_usage_holds(db: Session, key_id: str, now: int) -> None:
        """Delete ``key_id``'s usage holds whose deadline has passed; a lapsed one counts against nothing."""
        db.query(UsageHold).filter(UsageHold.key_id == key_id, UsageHold.deadline_unix <= now).delete(
            synchronize_session="fetch"
        )

    @staticmethod
    def _usage_held(db: Session, key_id: str) -> int:
        """What ``key_id``'s live usage holds hold, summed exactly in Python."""
        return sum(int(hold.amount) for hold in db.query(UsageHold).filter(UsageHold.key_id == key_id))

    @staticmethod
    def _settled(db: Session, key_id: str, request_id: str) -> UsageReport | None:
        return (
            db.query(UsageReport)
            .filter(UsageReport.key_id == key_id, UsageReport.request_id == request_id)
            .first()
        )

    @staticmethod
    def _debited(db: Session, key_id: str, request_id: str) -> bool:
        """Whether a settle of ``request_id`` debited ``key_id``, which its consumption event outlives its report to show."""
        return (
            db.query(ConsumptionEvent.id)
            .filter(ConsumptionEvent.key_id == key_id, ConsumptionEvent.idempotency_key == _settle_event(request_id))
            .first()
            is not None
        )

    @staticmethod
    def _last_position(db: Session) -> int:
        last = db.query(UsageReport.position).order_by(UsageReport.position.desc()).first()
        return 0 if last is None else int(last[0])

    @staticmethod
    def _record_read(db: Session, through: int) -> None:
        """Record that the storefront has read every report up to ``through``; the record never moves back."""
        read = db.get(UsageReportRead, _REPORT_READER)
        if read is None:
            db.add(UsageReportRead(reader=_REPORT_READER, read_through=max(through, 0)))
        elif through > read.read_through:
            read.read_through = through

    @staticmethod
    def _prune_reports(db: Session, metering: Metering, now: int) -> None:
        """Delete the reports older than the retention that the storefront has read.

        A report it has not read is still owed to it, so it is kept
        whatever its age. Pruning runs only as a settle stores a report
        recorded ``now``, so the last position always remains and the next one
        follows it.
        """
        if metering.report_retention_days is None:
            return
        read = db.get(UsageReportRead, _REPORT_READER)
        if read is None:
            return
        db.query(UsageReport).filter(
            UsageReport.position <= read.read_through,
            UsageReport.recorded_at_unix < now - metering.report_retention_days * _SECONDS_PER_DAY,
        ).delete(synchronize_session="fetch")

    # ------------------------------------------------------------------
    # Admin / guard lookups
    # ------------------------------------------------------------------

    def get_key(self, key_id: str) -> Optional[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            return self._key_payload(key) if key else None

    def list_keys(
        self,
        *,
        status: str | None = None,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            q = db.query(ApiKey)
            if status is not None:
                q = q.filter(ApiKey.status == status)
            if owner_id is not None:
                q = q.filter(ApiKey.owner_id == owner_id)
            # Times are whole seconds, so keys created in one second tie on
            # ``created_at``; the key id keeps their order stable between reads.
            return [
                self._key_payload(k)
                for k in q.order_by(ApiKey.created_at.asc(), ApiKey.key_id.asc())
            ]

    def list_owner_keys(self, owner: str) -> list[dict[str, Any]]:
        """Every key ``owner`` holds, each with its scope, its route and its
        recent consumptions, as one snapshot.

        ``owner`` is the principal as the identity profile writes it; any other
        text is refused as :class:`InvalidOwner`. A key is the owner's when its
        stored scheme and identifier are the owner's exactly, so a key with no
        recorded owner is no one's. A key's scope is its creating grant's
        service and resource, none where that grant records either as null; its
        route is the scope's resource's endpoint record and the ledger's stored
        ``enabled`` for it, none where either is missing.

        Read under the key service's lock, which every consume and registration
        holds, then the ledger's serialization, which a registration holds
        through its commit: the order a registration takes them in. A route's
        ``enabled`` is the ledger's declaration, which the key service's tables
        do not hold, so one database session alone could not make the snapshot.
        """
        try:
            principal = principal_identity(owner)
        except ValueError as exc:
            raise InvalidOwner(owner, f"owner {owner!r} is not a marketplace principal: {exc}") from exc
        with self._lock, self._ledger.serialized():
            enabled = {row["resource_id"]: bool(row["enabled"]) for row in self._ledger.list_resources()}
            with self._session_factory() as db:
                keys = (
                    db.query(ApiKey)
                    .filter(
                        ApiKey.owner_scheme == principal.scheme.value,
                        ApiKey.owner_id == principal.identifier,
                    )
                    .order_by(ApiKey.created_at.asc(), ApiKey.key_id.asc())
                    .all()
                )
                return [self._owner_key(db, key, enabled) for key in keys]

    @staticmethod
    def _owner_key(db: Session, key: ApiKey, enabled: Mapping[str, bool]) -> dict[str, Any]:
        grant = _creating_grant(db, key.key_id)
        scope: dict[str, str] | None = None
        route: dict[str, Any] | None = None
        if grant is not None and grant.service is not None and grant.resource_id is not None:
            scope = {"service": str(grant.service), "resource_id": str(grant.resource_id)}
            endpoint = db.get(RouteEndpointRecord, grant.resource_id)
            if endpoint is not None and grant.resource_id in enabled:
                route = {"base_url": str(endpoint.base_url), "enabled": enabled[grant.resource_id]}
        # Newest first in the order consumptions were recorded: their times
        # are whole seconds, so several share one.
        usage = (
            db.query(ConsumptionEvent)
            .filter(ConsumptionEvent.key_id == key.key_id)
            .order_by(ConsumptionEvent.id.desc())
            .limit(RECENT_USAGE)
            .all()
        )
        return {
            "key_id": key.key_id,
            "status": key.status,
            "balance": int(key.balance or 0),
            "scope": scope,
            "route": route,
            "recent_usage": [
                {"amount": int(event.amount), "occurred_at": _utc_text(event.occurred_at)} for event in usage
            ],
        }

    def revoke(self, key_id: str) -> Optional[dict[str, Any]]:
        """Idempotent: revoking a revoked key returns it unchanged."""
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return None
            key.status = "revoked"
            db.commit()
            return self._key_payload(key)

    def adjust(
        self,
        *,
        key_id: str,
        delta: int,
        reason: str | None = None,
    ) -> Optional[dict[str, Any]]:
        """Operator credit adjustment, recorded as a grant row (no
        escrow). Refuses to take the balance below zero."""
        if delta == 0:
            raise ValueError("delta must be non-zero")
        with self._lock, self._session_factory() as db:
            key = db.get(ApiKey, key_id)
            if key is None:
                return None
            balance = int(key.balance or 0)
            if balance + delta < 0:
                raise ValueError(
                    f"adjustment {delta} would take balance {balance} below zero"
                )
            _within_domain(balance + delta)
            db.add(
                CreditGrant(
                    key_id=key_id,
                    quantity=int(delta),
                    reason=reason or "admin_adjustment",
                )
            )
            key.balance = balance + int(delta)
            db.commit()
            return self._key_payload(key)

    def cancel_grant(
        self, fulfillment_id: str, *, reason: str, reference: str
    ) -> dict[str, Any] | None:
        """Take the unused allowance of the grant ``fulfillment_id`` issued from its key, once.

        None where no grant was issued under ``fulfillment_id``. A grant
        already cancelled answers the amount its record states beside the
        key's balance now, and changes nothing, whatever reason or reference
        the repeat names.

        The key's lots are its grants of positive quantity, purchases and
        adjustments alike, oldest first, less those cancelled. A live usage
        hold counts as spent, so a cancellation takes none of it and a request
        in flight still settles from its hold. The key's status and the quota the grant committed are left as
        they are: neither is the allowance's to change.

        ``{"key_id": ..., "fulfillment_id": ..., "cancelled": C, "balance": B}``
        """
        with self._lock, self._session_factory() as db:
            grant = (
                db.query(CreditGrant).filter(CreditGrant.fulfillment_id == fulfillment_id).first()
            )
            if grant is None:
                return None
            key = db.get(ApiKey, grant.key_id)
            if key is None:
                raise RuntimeError("committed grant references a missing API key")
            recorded = db.get(GrantCancellationRecord, grant.id)
            if recorded is None:
                self._lapse_usage_holds(db, key.key_id, injected_time.now())
                recorded = GrantCancellationRecord(
                    grant_id=grant.id,
                    reason=reason,
                    reference=reference,
                    cancelled=self._unused_allowance(db, key, grant),
                )
                db.add(recorded)
                key.balance = int(key.balance or 0) - int(recorded.cancelled)
                db.commit()
            return {
                "key_id": key.key_id,
                "fulfillment_id": fulfillment_id,
                "cancelled": int(recorded.cancelled),
                "balance": int(key.balance or 0),
            }

    @classmethod
    def _unused_allowance(cls, db: Session, key: ApiKey, grant: CreditGrant) -> int:
        """What of ``grant`` its key has not spent or held, spending draining the oldest lot first.

        The key's free allowance belongs to its newest lots, so ``grant`` has
        what remains of it after every uncancelled lot granted later, at most
        its own quantity.
        """
        free = int(key.balance or 0) - cls._usage_held(db, key.key_id)
        later = (
            db.query(CreditGrant.quantity)
            .outerjoin(GrantCancellationRecord, GrantCancellationRecord.grant_id == CreditGrant.id)
            .filter(
                CreditGrant.key_id == key.key_id,
                CreditGrant.id > grant.id,
                GrantCancellationRecord.grant_id.is_(None),
            )
        )
        # Summed in Python: a quantity is stored as text, exact at any magnitude.
        newer = sum(quantity for (quantity,) in later if quantity > 0)
        return max(0, min(free - newer, int(grant.quantity)))

    def last_unaddressed_issuance_at(self) -> str | None:
        """When the latest grant made by issuance and recording no address was
        granted, in ISO 8601 UTC, or None where there is none.

        Every grant answered with an address records one, so this is the last
        issuance answered with none, as a caller naming no result version is,
        or as a release before routes answered every one.
        """
        with self._lock, self._session_factory() as db:
            row = (
                db.query(CreditGrant.granted_at)
                .outerjoin(GrantAddress, GrantAddress.grant_id == CreditGrant.id)
                .filter(CreditGrant.fulfillment_id.isnot(None), GrantAddress.grant_id.is_(None))
                .order_by(CreditGrant.id.desc())
                .first()
            )
        if row is None:
            return None
        granted_at = row[0]
        if granted_at.tzinfo is None:
            granted_at = granted_at.replace(tzinfo=timezone.utc)
        return granted_at.isoformat()

    def list_grants(self, key_id: str) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            rows = (
                db.query(CreditGrant)
                .filter(CreditGrant.key_id == key_id)
                .order_by(CreditGrant.id.asc())
                .all()
            )
            terms = {
                row.grant_id: row
                for row in db.query(GrantTerms).filter(
                    GrantTerms.grant_id.in_([grant.id for grant in rows])
                )
            }
            return [
                {
                    "id": row.id,
                    "key_id": row.key_id,
                    "fulfillment_id": row.fulfillment_id,
                    "negotiation_id": row.negotiation_id,
                    "service": row.service,
                    "resource_id": row.resource_id,
                    "key_mode": row.key_mode,
                    "key_target_id": row.key_target_id,
                    "owner_scheme": row.owner_scheme,
                    "owner_id": row.owner_id,
                    "request_digest": row.request_digest,
                    "quantity": int(row.quantity),
                    "reason": row.reason,
                    "granted_at": row.granted_at.isoformat()
                    if row.granted_at
                    else None,
                    **_pinned_terms(terms.get(row.id)),
                }
                for row in rows
            ]

    def list_usage(
        self,
        key_id: str,
        *,
        after_id: int = 0,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._lock, self._session_factory() as db:
            rows = (
                db.query(ConsumptionEvent)
                .filter(
                    ConsumptionEvent.key_id == key_id,
                    ConsumptionEvent.id > int(after_id),
                )
                .order_by(ConsumptionEvent.id.asc())
                .limit(int(limit))
                .all()
            )
            return [
                {
                    "id": row.id,
                    "key_id": row.key_id,
                    "amount": int(row.amount),
                    "idempotency_key": row.idempotency_key,
                    "occurred_at": row.occurred_at.isoformat()
                    if row.occurred_at
                    else None,
                }
                for row in rows
            ]

    @staticmethod
    def _key_payload(key: ApiKey) -> dict[str, Any]:
        """Public key shape — never includes the secret hash."""
        return {
            "key_id": key.key_id,
            "status": key.status,
            "owner_scheme": key.owner_scheme,
            "owner_id": key.owner_id,
            "balance": int(key.balance or 0),
            "created_at": key.created_at.isoformat() if key.created_at else None,
        }
