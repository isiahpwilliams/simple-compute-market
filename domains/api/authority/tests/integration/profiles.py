"""Test profiles, labels, chain, and usage pricing; nothing here names a deployed domain's values."""

from collections.abc import Mapping
from typing import Any, ClassVar, Literal

from arkhai_api.amounts import canonical_amounts
from arkhai_api.labels import IssuanceLabel
from arkhai_api_authority import AuthorityConfig, CapacityProfile, authority_chain
from arkhai_api_contracts.models import RouteResource
from market_identity import canonical_json
from market_resource_pools_contracts import BACKED
from market_schema_migrations import Floor


class ExampleRouteResource(RouteResource):
    """A domain's block with the least a route needs: its kind and its service identity."""

    KIND: ClassVar[str] = "example.v1"

    kind: Literal["example.v1"]
    service: str
    note: str | None = None

    @property
    def service_identity(self) -> str:
        return self.service


LABEL = IssuanceLabel("example")
PROFILE = CapacityProfile(
    offering_mode="example",
    pool_provider="example",
    pool_id="default",
    pool_label="Default Pool",
    deliverable_modes=frozenset({"example"}),
    advertisable_modes=frozenset({"example"}),
    backing=BACKED,
    route_resource=ExampleRouteResource,
)
COMMAND = "example-service-migrate"
CHAIN = authority_chain(service="the example service", command=COMMAND, floor=Floor("0.0.0"))
CONFIG = AuthorityConfig(
    label=LABEL, profile=PROFILE, database_url="sqlite:///:memory:", distribution="example-service",
    key_prefix="ak",
)


def config_for(offering_mode: str) -> AuthorityConfig:
    profile = CapacityProfile(
        offering_mode=offering_mode,
        pool_provider=offering_mode,
        pool_id="default",
        pool_label="Default Pool",
        deliverable_modes=frozenset({offering_mode}),
        advertisable_modes=frozenset({offering_mode}),
        backing=BACKED,
        route_resource=ExampleRouteResource,
    )
    return AuthorityConfig(
        label=IssuanceLabel(offering_mode.replace("_", "-")), profile=profile,
        database_url="sqlite:///:memory:", distribution="example-service", key_prefix="ex",
    )


class UnitPricing:
    """A metering domain of the test's own: a bound or usage of ``units``, each at the pinned ``unit_price``.

    A ``failed`` usage costs nothing. Its report is the settled facts as
    canonical JSON, unsigned: the authority stores and serves a report unread.
    """

    def price_bound(self, bound: Mapping[str, Any], accepted_terms: Mapping[str, Any]) -> int:
        return self._units(bound) * self._price(accepted_terms)

    def price_usage(
        self, usage: Mapping[str, Any], accepted_terms: Mapping[str, Any], *, model_id: str, key_id: str, request_id: str
    ) -> int:
        units = self._units(usage)
        if usage.get("outcome") not in ("completed", "failed"):
            raise ValueError("a usage states its outcome")
        return 0 if usage["outcome"] == "failed" else units * self._price(accepted_terms)

    def signed_report(self, usage: Mapping[str, Any], accepted_terms: Mapping[str, Any], **facts: Any) -> str:
        charge = self.price_usage(
            usage, accepted_terms, model_id=facts["model_id"], key_id=facts["key_id"], request_id=facts["request_id"]
        )
        return canonical_json(canonical_amounts({"usage": dict(usage), "charge": charge, **facts})).decode("utf-8")

    @staticmethod
    def _units(value: Mapping[str, Any]) -> int:
        units = value.get("units")
        if isinstance(units, bool) or not isinstance(units, int) or units < 0:
            raise ValueError("units is a whole count")
        return units

    @staticmethod
    def _price(accepted_terms: Mapping[str, Any]) -> int:
        if "unit_price" not in accepted_terms:
            raise ValueError("the terms pin no price")
        return int(accepted_terms["unit_price"])
