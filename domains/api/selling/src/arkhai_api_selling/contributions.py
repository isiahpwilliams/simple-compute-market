"""What a storefront hands the selling library: one frozen bundle of its domain's contributions.

The library discovers or imports no domain.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from arkhai_api.issuance import IssuanceResult
from arkhai_api.labels import IssuanceLabel
from market_core.schemas import SettlementOption
from market_identity import TrustedIdentitySet
from market_negotiation_runtime import Acceptance
from pydantic import BaseModel

_KIND = re.compile(r"^([a-z][a-z0-9_]*)\.v1$")
_TABLE_PREFIX = re.compile(r"^[a-z][a-z0-9_]*$")


def family_table(table_prefix: str, name: str) -> str:
    """A family table's name under a domain's prefix."""
    if not _TABLE_PREFIX.fullmatch(table_prefix):
        raise ValueError("table_prefix must be a lowercase SQL identifier")
    return f"{table_prefix}_{name}"


@dataclass(frozen=True)
class IssuanceSubject:
    """What a listing sells, as the authority's issuance command names it.

    It names no address: the address a buyer calls is the route's, which the
    authority resolves at issuance. ``accepted_terms``, ``terms_digest``, and
    ``request_charge`` are the accepted listing's terms for the authority to pin
    on the key; unset, nothing is pinned.
    """

    service: str
    resource_id: str | None
    accepted_terms: Mapping[str, Any] | None = None
    terms_digest: str | None = None
    request_charge: int | None = None


@dataclass(frozen=True)
class DeliveryContext:
    """The settlement a delivery issues from: the agreed mechanism, its stage's
    reference, and the settlement option the accepted Agreement selected, absent
    where the stored evidence records none."""

    mechanism: str
    settlement_ref: str | None
    settlement_option: SettlementOption | None = None


class IssuanceProjection(Protocol):
    """Maps a listing's ``listing_resource``, and the settlement option the
    accepted Agreement selected, to its issuance subject.

    The option is present where a delivery issues and absent where a caller
    reads only the subject's service and resource, such as publication and
    carry-over; a domain whose subject does not depend on it ignores it.
    """

    def __call__(
        self,
        listing_resource: Mapping[str, Any],
        settlement_option: SettlementOption | None = None,
        /,
    ) -> IssuanceSubject: ...


@dataclass(frozen=True)
class RouteSource:
    """The projected route a listing is derived from."""

    site_id: str
    pool_id: str
    resource_id: str
    offering_mode: str


RouteListingMapping = Callable[[Mapping[str, Any], Mapping[str, Any], RouteSource], Mapping[str, Any]]
"""Maps a route's publication view, an offer's terms, and the route to a ``listing_resource``."""


@dataclass(frozen=True)
class RoutePublication:
    """How a domain's listings derive from its authority's routes.

    ``view_kind`` is the key the authority publishes a route's served facts
    under. ``identity_field`` names the service identity in that view and in an
    offer. ``served_facts`` are the view's other fields, which an offer may not
    state.
    """

    view_kind: str
    identity_field: str
    served_facts: frozenset[str]
    listing_resource: RouteListingMapping

    def __post_init__(self) -> None:
        if not self.view_kind.strip() or not self.identity_field.strip():
            raise ValueError("view_kind and identity_field must be non-empty")
        if self.identity_field in self.served_facts:
            raise ValueError("the identity field keys an offer and is no served fact")


PublicationGuard = Callable[[Mapping[str, Any]], str | None]
"""Returns why a ``listing_resource`` may not be published, or ``None``."""

AcceptanceHook = Callable[[Any, Acceptance], Awaitable[None]]
"""Runs with the storefront's repository before an acceptance is recorded."""

PublicResultExtension = Callable[
    [Mapping[str, Any], IssuanceResult, DeliveryContext], Mapping[str, Any]
]
"""Public fields a delivery carries beside its connection payload; never the secret."""


class UsageReportRefused(ValueError):
    """A usage report the domain does not accept; its message is the reason the ledger records."""


@dataclass(frozen=True)
class ReportedRequest:
    """The key, request and grant a usage report names, as the report states them."""

    key_id: str
    request_id: str
    grant_id: str


@dataclass(frozen=True)
class IssuedGrant:
    """A grant this storefront issued: its identity, its key, and the subject it was issued under,
    whose accepted terms carry the price recorded at acceptance."""

    grant_id: str
    key_id: str
    subject: IssuanceSubject


@dataclass(frozen=True)
class VerifiedUsage:
    """A verified report's two amounts: the charge the domain derived from the
    reported usage and the grant's price, and what the authority debited."""

    derived_charge: int
    debited: int


class UsageReportVerifier(Protocol):
    """Verifies one usage report against the grant it names, and derives its charge."""

    def __call__(
        self,
        evidence: str,
        grant: IssuedGrant,
        /,
        *,
        trusted_issuers: TrustedIdentitySet,
        now_unix: int,
    ) -> VerifiedUsage: ...


@dataclass(frozen=True)
class UsageReporting:
    """How a domain that meters usage reads its authority's usage reports.

    ``read`` names the request a report is about, so the library can find the
    grant to ``verify`` it against; what it returns is unverified. Each raises
    :class:`UsageReportRefused` for a report it does not accept.
    """

    read: Callable[[str], ReportedRequest]
    verify: UsageReportVerifier


class ConsumptionRule(enum.Enum):
    """How the domain's gate charges an admitted request."""

    FIXED_PER_REQUEST = "fixed_per_request"


@dataclass(frozen=True)
class SellingContributions:
    """One domain's contributions to the selling library.

    ``kind`` is ``<schema>.v1``, from whose stem the envelope kinds and the
    opening guard's name are spelled; ``table_prefix`` names the domain's
    tables, its credentials reference, and the one refusal code that names it;
    ``refusal_noun`` is how refusal messages name what is sold.
    """

    label: IssuanceLabel
    kind: str
    offering_mode: str
    contribution_id: str
    table_prefix: str
    listing_schema: type[BaseModel]
    issuance_projection: IssuanceProjection
    consumption_rule: ConsumptionRule
    publication_guards: tuple[PublicationGuard, ...] = ()
    acceptance_hook: AcceptanceHook | None = None
    public_result_extension: PublicResultExtension | None = None
    # Set, the domain's projection pins the option the accepted Agreement
    # selected, so a delivery whose evidence records none is refused before
    # anything is issued; unset, such evidence issues, as a released
    # storefront's stored evidence does.
    pins_selected_option: bool = False
    refusal_noun: str = "credit"
    # Unset, the storefront derives no listing, and no listing is judged
    # against a route.
    route_publication: RoutePublication | None = None
    # Unset, the domain meters no usage, and the storefront keeps no usage ledger.
    usage_reporting: UsageReporting | None = None

    def __post_init__(self) -> None:
        if not _KIND.fullmatch(self.kind):
            raise ValueError("kind must be a lowercase schema name followed by '.v1'")
        if not _TABLE_PREFIX.fullmatch(self.table_prefix):
            raise ValueError("table_prefix must be a lowercase SQL identifier")
        if not self.offering_mode.strip() or not self.contribution_id.strip():
            raise ValueError("offering_mode and contribution_id must be non-empty")
        if "listing_resource" not in self.listing_schema.model_fields:
            raise ValueError("listing_schema must carry a listing_resource field")

    @property
    def schema_name(self) -> str:
        match = _KIND.fullmatch(self.kind)
        assert match is not None
        return match.group(1)

    @property
    def settlement_evidence_kind(self) -> str:
        return f"{self.schema_name}.settlement-evidence.v1"

    @property
    def listing_source_kind(self) -> str:
        return f"{self.schema_name}.quota-listing.v1"

    @property
    def credentials_ref_prefix(self) -> str:
        return f"{self.table_prefix.replace('_', '-')}-credential.v1"

    def table(self, name: str) -> str:
        return family_table(self.table_prefix, name)
