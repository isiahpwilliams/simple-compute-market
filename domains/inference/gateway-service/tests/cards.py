"""Listings the gateway tests read. Every address is a deterministic development value."""

from __future__ import annotations

from typing import Any

import httpx
from market_core.schemas import SettlementOption, derive_settlement_option_id
from storefront_client.models import ListingSummary

from inference_gateway_service.config import GatewaySettings

ASSET = "0x" + "01" * 20
SERVED_MODEL = "stub-instruct"
QUOTA = "stub-instruct-quota"
STOREFRONT_URL = "http://storefront.test"
REGISTRY_URL = "http://registry.test"
UPSTREAM_URL = "http://model.test/v1"


def card(**fields: Any) -> dict[str, Any]:
    """A published card bound to its quota; it states no price."""
    return {
        "kind": "inference.v1",
        "model_id": "arkhai/stub-instruct",
        "artifact_ref": "dev://arkhai/stub-instruct",
        "provenance": "self-hosted",
        "served_model_name": SERVED_MODEL,
        "context_length": 8192,
        "quantization": "none",
        "architecture": {"modality": "text->text"},
        "supported_parameters": ["max_tokens", "stream"],
        "api_style": "openai.v1",
        "resource_id": QUOTA,
        "capacity_site_id": "inference",
        "offering_mode": "inference",
        **fields,
    }


def option(request: int = 3) -> SettlementOption:
    """An option charging ``request`` base units per request, as the listing publishes its options."""
    price = {
        "asset": ASSET,
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
        "usage": [
            {"per": "million_prompt_tokens", "value": "0"},
            {"per": "million_completion_tokens", "value": "0"},
            {"per": "request", "value": str(request)},
        ],
    }
    settlement = {"schema": "alkahest.v1", "chain": "anvil"}
    return SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement),
        price=price,
        settlement=settlement,
    )


def listing(listing_id: str = "lst-1", **fields: Any) -> dict[str, Any]:
    """A published listing: its card, and options charging 1 and 3 per request."""
    return {
        "listing_id": listing_id,
        "status": "open",
        "listing_resource": card(**fields),
        "settlement_options": [option(1).model_dump(mode="json"), option(3).model_dump(mode="json")],
    }


def summary(listing_id: str = "lst-1", **fields: Any) -> ListingSummary:
    return ListingSummary.from_dict(listing(listing_id, **fields))


def settings(**fields: Any) -> GatewaySettings:
    defaults: dict[str, Any] = {
        "storefront_url": STOREFRONT_URL,
        "registry_url": REGISTRY_URL,
        "resource_id": QUOTA,
        "served_model_name": SERVED_MODEL,
        "upstream_base_url": UPSTREAM_URL,
    }
    return GatewaySettings(**{**defaults, **fields})


class Storefront:
    """Serves the listings route over pages, and a single listing by id."""

    def __init__(self, listings: list[dict]) -> None:
        self.listings = listings
        self.pages: list[tuple[int, int]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/listings":
            limit, offset = int(request.url.params["limit"]), int(request.url.params["offset"])
            self.pages.append((limit, offset))
            page = self.listings[offset:offset + limit]
            return httpx.Response(200, json={"listings": page, "count": len(page), "limit": limit, "offset": offset})
        listing_id = request.url.path.rsplit("/", 1)[-1]
        found = [entry for entry in self.listings if entry["listing_id"] == listing_id]
        return httpx.Response(200, json=found[0]) if found else httpx.Response(404, json={"detail": "not found"})
