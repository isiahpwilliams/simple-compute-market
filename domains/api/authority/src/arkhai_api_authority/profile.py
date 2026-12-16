"""What a service root hands the authority: its capacity profile, its configuration, and any metering."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from arkhai_api.labels import IssuanceLabel
from arkhai_api_contracts.models import RouteResource
from market_resource_pools_contracts.backing import CapacityBacking
from market_resource_pools_contracts.hints import (
    ADVERTISABLE_MODES_POLICY_TAG,
    CAPACITY_BACKING_POLICY_TAG,
)

_MODE = re.compile(r"^[a-z][a-z0-9_]*$")
_KEY_PREFIX = re.compile(r"^[a-z][a-z0-9]*$")


@dataclass(frozen=True)
class CapacityProfile:
    """The one offering mode and seeded pool a deployment of the authority serves.

    The authority reads every mode, provider, pool, and backing value from here
    and names none itself, so two domains' deployments differ only in the
    profile their roots pass. ``route_resource`` is the domain's model of what
    a route serves, which validates a registered block and names its service
    identity.
    """

    offering_mode: str
    pool_provider: str
    pool_id: str
    pool_label: str
    deliverable_modes: frozenset[str]
    advertisable_modes: frozenset[str]
    backing: CapacityBacking
    route_resource: type[RouteResource]

    def __post_init__(self) -> None:
        for name in ("offering_mode", "pool_provider"):
            if not _MODE.fullmatch(getattr(self, name)):
                raise ValueError(f"{name} must be lowercase words joined by underscores")
        for name in ("pool_id", "pool_label"):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"{name} must not be empty")
        for name in ("deliverable_modes", "advertisable_modes"):
            modes = getattr(self, name)
            if not modes or any(not _MODE.fullmatch(mode) for mode in modes):
                raise ValueError(f"{name} must name at least one offering mode")
        if self.offering_mode not in self.deliverable_modes:
            raise ValueError("deliverable_modes must include offering_mode")
        if not self.advertisable_modes <= self.deliverable_modes:
            raise ValueError("a pool advertises only what it delivers")

    def pool_policy_tags(self) -> dict[str, Any]:
        """The seeded pool's declarations, as the pool resolver reads them."""

        return {
            "deliverable_modes": sorted(self.deliverable_modes),
            ADVERTISABLE_MODES_POLICY_TAG: sorted(self.advertisable_modes),
            CAPACITY_BACKING_POLICY_TAG: self.backing.label,
        }


class UsageContribution(Protocol):
    """A metering domain's reading of a bound and a usage, each over a key's pinned accepted terms.

    The authority holds the pinned terms and the allowance, so it prices both
    a request's bound and its usage itself; a bound or usage the domain cannot
    read, or terms pinning nothing to price against, raise ``ValueError``.
    ``model_id`` is the service the key's first grant names.
    """

    def price_bound(self, bound: Mapping[str, Any], accepted_terms: Mapping[str, Any]) -> int:
        """The amount held for ``bound``."""
        ...

    def price_usage(
        self,
        usage: Mapping[str, Any],
        accepted_terms: Mapping[str, Any],
        *,
        model_id: str,
        key_id: str,
        request_id: str,
    ) -> int:
        """The charge ``usage`` derives."""
        ...

    def signed_report(
        self,
        usage: Mapping[str, Any],
        accepted_terms: Mapping[str, Any],
        *,
        model_id: str,
        key_id: str,
        request_id: str,
        debited: int,
        grant_id: str,
        fulfillment_id: str,
        recorded_at_unix: int,
    ) -> str:
        """The domain's canonical signed usage evidence for one settled request, stating what was debited."""
        ...


def _whole(value: object) -> bool:
    """Whether ``value`` is an ``int`` of at least one, a ``bool`` being none."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


@dataclass(frozen=True)
class Metering:
    """A metering domain's admission: its usage contribution and the authority's settings for it.

    ``hold_seconds`` is how long a usage hold stands on the authority's clock;
    ``report_retention_days`` is how long after it is recorded a usage
    report is kept, without limit when ``None``, and never until the
    storefront has read it.
    """

    usage: UsageContribution
    hold_seconds: int
    report_retention_days: int | None = None

    def __post_init__(self) -> None:
        if not _whole(self.hold_seconds):
            raise ValueError("metering.hold_seconds must be a whole number of seconds of at least one")
        if self.report_retention_days is not None and not _whole(self.report_retention_days):
            raise ValueError("metering.report_retention_days must be a whole number of days of at least one, or unset")


@dataclass(frozen=True)
class AuthorityConfig:
    """One deployment's label, profile, database, key namespace, reported distribution, and metering.

    ``metering`` is absent for a domain that meters nothing, whose keys are
    consumed per request; present, the authority admits its keys by reserve
    and settle alone.
    """

    label: IssuanceLabel
    profile: CapacityProfile
    database_url: str
    distribution: str
    key_prefix: str
    metering: Metering | None = None

    def __post_init__(self) -> None:
        if not self.database_url.strip():
            raise ValueError("database_url must not be empty")
        if not self.distribution.strip():
            raise ValueError("distribution must not be empty")
        if not _KEY_PREFIX.fullmatch(self.key_prefix):
            raise ValueError("key_prefix must be lowercase letters and digits")
