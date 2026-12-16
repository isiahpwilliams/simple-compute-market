"""A seller's running stack and its registry, as the clients the check is given answer for them.

Each double takes the arguments its client's constructor takes, and answers
with that client's own typed models, paged and filtered as the service does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
from arkhai_api_selling.contributions import RouteSource
from arkhai_inference_seller.document import Model
from inference_storefront.model_card import route_model_card
from market_identity import Identity, Signer, TrustedIdentitySet
from market_settlement_runtime import MechanismReadiness
from registry_client import models as registry_models
from storefront_client import models as storefront_models

#: Addresses of no host: the port-control anycast address, which is globally
#: reachable by its registration, and one of a private network.
PUBLIC = "192.0.0.9"
PRIVATE = "10.0.0.5"


def card(model: Model) -> dict[str, Any]:
    """The model card the storefront's own code derives for ``model``."""
    return route_model_card(
        model.resource.model_dump(mode="json", exclude_none=True),
        {"display_name": model.sale.display_name},
        RouteSource(site_id="default", pool_id="default", resource_id=model.route_id, offering_mode="inference"),
    )


def mechanism(*blockers: str) -> dict[str, Any]:
    """The Alkahest mechanism's readiness as a storefront's status projects it: ready, but for ``blockers``."""
    return MechanismReadiness(
        mechanism="alkahest.v1",
        configured=True,
        enabled=True,
        ready=not blockers,
        blockers=[{"code": "blocked", "message": blocker, "kind": "configuration"} for blocker in blockers],
    ).safe_projection()


def healthy() -> dict[str, Any]:
    """A healthy storefront's status on the wire. Its Alkahest check names the chains it reaches."""
    return {
        "status": "ok",
        "checks": {
            "api": "ok",
            "database": "ok",
            "registry": "ok",
            "credits_service": "ok",
            "alkahest": "base_sepolia",
        },
        "paused": False,
        "settlement": [mechanism()],
        "publication_derivation": {"default": {"holds": [], "refusals": [], "reports": []}},
    }


@dataclass
class RunningStack:
    """What each service holds, every field a test's to change, and what each client was built with."""

    status: dict[str, Any] | Exception
    held: list[dict[str, Any]]
    listed: list[dict[str, Any]] | Exception
    served: list[str]
    addresses: dict[str, tuple[str, ...] | Exception]
    meter: Any = None
    built: dict[str, dict[str, Any]] = field(default_factory=dict)

    def storefront(
        self, base_url: str, signer: Signer, *, caller_role: str, expected_publishers: TrustedIdentitySet, timeout: float
    ) -> _Storefront:
        self.built["storefront"] = {
            "base_url": base_url,
            "signer": signer,
            "caller_role": caller_role,
            "expected_publishers": expected_publishers,
            "timeout": timeout,
        }
        return _Storefront(self)

    def registry(
        self,
        base_url: str,
        *,
        signer: Signer,
        caller_role: str,
        expected_registries: TrustedIdentitySet,
        registry_authority: str,
        timeout: float,
        api_key: str | None,
    ) -> _Registry:
        self.built["registry"] = {
            "base_url": base_url,
            "signer": signer,
            "caller_role": caller_role,
            "expected_registries": expected_registries,
            "registry_authority": registry_authority,
            "timeout": timeout,
            "api_key": api_key,
        }
        return _Registry(self)

    def resolve(self, host: str) -> tuple[str, ...]:
        return _answer(self.addresses[host])

    def get(self, url: str) -> httpx.Response:
        self.built["meter"] = {"url": url}
        if self.meter is not None:
            return _answer(self.meter)
        models = [{"id": name, "object": "model"} for name in self.served]
        return httpx.Response(200, json={"object": "list", "data": models})


def selling(models: tuple[Model, ...], publisher: Identity) -> RunningStack:
    """A stack selling ``models``, each listed under one id at the storefront and the registry."""
    listings = [{"listing_id": f"listing-{model.route_id}", "status": "open", "listing_resource": card(model)} for model in models]
    return RunningStack(
        status=healthy(),
        held=listings,
        listed=[at_registry(listing["listing_id"], listing["listing_resource"], publisher) for listing in listings],
        served=[model.served_model_name for model in models],
        addresses={"market.seller.example": (PUBLIC,), "api.seller.example": (PUBLIC,)},
    )


def at_registry(
    listing_id: str, listing_resource: Mapping[str, Any], publisher: Identity, *, status: str = "open"
) -> dict[str, Any]:
    """A listing as the registry answers with it."""
    return {
        "id": listing_id,
        "status": status,
        "publisher_principals": {"identities": [publisher.model_dump(mode="json")]},
        "listing_resource": dict(listing_resource),
    }


class _Client:
    def __init__(self, stack: RunningStack) -> None:
        self._stack = stack

    def __enter__(self):
        return self

    def __exit__(self, *_: Any) -> None:
        return None


class _Storefront(_Client):
    def get_system_status(self) -> storefront_models.HealthResponse:
        return storefront_models.HealthResponse.from_dict(_answer(self._stack.status))

    def list_listings(self, *, status: str, limit: int, offset: int) -> storefront_models.ListingListResponse:
        rows = [row for row in self._stack.held if row["status"] == status]
        return storefront_models.ListingListResponse.from_dict({"listings": _page(rows, limit, offset)})


class _Registry(_Client):
    def list_listings(
        self, *, status: str, publisher: Identity, limit: int, offset: int
    ) -> registry_models.ListingListResponse:
        named = {"identities": [publisher.model_dump(mode="json")]}
        rows = [
            row
            for row in _answer(self._stack.listed)
            if row["status"] == status and row["publisher_principals"] == named
        ]
        return registry_models.ListingListResponse.from_raw({"items": _page(rows, limit, offset)})


def _page(rows: list[dict[str, Any]], limit: int, offset: int) -> list[dict[str, Any]]:
    # Both services refuse a larger page.
    assert limit <= 200
    return rows[offset : offset + limit]


def _answer(stated: Any) -> Any:
    if isinstance(stated, Exception):
        raise stated
    return stated


def pinned(identity: Identity) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=(identity,))
