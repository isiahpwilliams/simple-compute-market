"""What each service is configured with, written from one document and one set of keys.

A fact two services state is written to both from here, so they cannot disagree.
Each file is JSON. The authority and the meter read theirs as YAML, where a hex
address in quotes stays text. Every container path named here is one the packaged Compose
file mounts.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from arkhai_api_contracts.models import Route, RouteCapacity, RouteEndpoint
from arkhai_inference.listings.pricing import CACHED_PROMPT_RATE, COMPLETION_RATE, PROMPT_RATE
from market_identity import Identity

from arkhai_inference_seller.amounts import one_base_unit
from arkhai_inference_seller.document import Model, SellerDocument
from arkhai_inference_seller.keys import Principals

#: Where the meter and the storefront reach the authority, on the stack's own network.
AUTHORITY_URL = "http://inference-service:8086"
AUTHORITY_CREDENTIAL = "/run/secrets/arkhai/inference-service/credential"
ROUTE_DEFINITIONS = "/etc/arkhai/routes.yaml"
METER_CREDENTIAL = "/run/secrets/arkhai/meter-identity"
STOREFRONT_PORT = 8000
STOREFRONT_DATABASE = "/app/data/storefront.db"

#: The pool the authority creates for itself, and the site the storefront knows it as.
POOL = "default"
SITE = "default"
MECHANISM = "alkahest.v1"
ESCROW_KIND = "erc20_escrow_obligation_default"

# Characters JSON leaves as they are and YAML does not read back: it refuses the
# unprintable and folds the two separators as line breaks.
_YAML_UNSAFE = re.compile("[\x7f-\x9f\u2028\u2029\ufeff\ufffe\uffff]")


def authority_profile(principals: Principals) -> bytes:
    return _json(
        {
            "site_signing_key_file": AUTHORITY_CREDENTIAL,
            "site_principal": _principal(principals.authority),
            "route_definitions_path": ROUTE_DEFINITIONS,
            "trusted_principals": {
                "seller": [_principal(principals.storefront)],
                "service": [_principal(principals.meter)],
            },
        }
    )


def route_definitions(document: SellerDocument) -> bytes:
    """Every model's route, a withdrawn one's disabled: the authority keeps a route its document stops naming."""
    return _json({"routes": [_route(model, document.meter.public_url) for model in document.models]})


def meter_profile(document: SellerDocument, principals: Principals) -> bytes:
    return _json(
        {
            "authority": {
                "service_url": AUTHORITY_URL,
                "identity_credential_file": METER_CREDENTIAL,
                "principals": [_principal(principals.authority)],
            },
            # Where a buyer refused for credit buys more.
            "market": {
                "storefront_url": document.storefront.public_url,
                "registry_url": document.registry.url,
            },
            "routes": [
                {
                    "route_id": model.route_id,
                    "upstream_base_url": model.sale.upstream_base_url,
                    "continuous_usage": model.sale.continuous_usage,
                }
                for model in document.models
            ],
        }
    )


def storefront_document(document: SellerDocument, principals: Principals) -> bytes:
    """The storefront's public settings. Its wallet key, registry token and any keyed node address are in its secret overlay."""
    authority = {"identities": [_principal(principals.authority)]}
    storefront = _principal(principals.storefront)
    alkahest = document.alkahest
    registry = document.registry
    return _json(
        {
            "agent_id": "inferenceseller",
            "port": STOREFRONT_PORT,
            "base_url": document.storefront.public_url,
            "db_path": STOREFRONT_DATABASE,
            "identity": {**storefront, "admin_principals": {"identities": [storefront]}},
            "settlement": {
                "schema_version": 1,
                "priority": [MECHANISM],
                "alkahest": {"enabled": True},
            },
            "chains": {alkahest.chain: {"rpc_url": alkahest.rpc_url, "chain_id": alkahest.chain_id}},
            "registry": {
                "urls": [registry.url],
                "authorities": {
                    registry.url: {
                        "authority": registry.authority,
                        "identities": [_principal(principal) for principal in registry.principals.identities],
                    }
                },
            },
            "credits": {"service_url": AUTHORITY_URL, "expected_authorities": authority},
            "capacity": {"sites": {SITE: {"url": AUTHORITY_URL, "expected_authorities": authority}}},
            "offers": [_offer(model, document) for model in document.models],
        }
    )


def rendered_models(route_definitions_text: str) -> dict[str, str]:
    """Each route of a route-definitions document rendered before, and the name its model is served under."""
    return {
        route["route_id"]: route["resource"]["served_model_name"]
        for route in json.loads(route_definitions_text)["routes"]
    }


def rendered_routes(meter_profile_text: str) -> tuple[str, ...]:
    """Each route of a meter's profile rendered before."""
    return tuple(route["route_id"] for route in json.loads(meter_profile_text)["routes"])


def _route(model: Model, address: str) -> dict[str, Any]:
    return Route(
        route_id=model.route_id,
        pool_id=POOL,
        capacity=RouteCapacity(units=model.sales_limit.whole_base_units),
        enabled=model.sale.enabled,
        endpoint=RouteEndpoint(base_url=address),
        resource=model.resource.model_dump(mode="json", exclude_none=True),
    ).model_dump(mode="json")


def _offer(model: Model, document: SellerDocument) -> dict[str, Any]:
    price = model.price
    return {
        "served_model_name": model.served_model_name,
        "display_name": model.sale.display_name,
        "settlement_clauses": [
            {
                "mechanism": MECHANISM,
                "asset": document.alkahest.token,
                # A credit is one base unit of the token, so the price is in the usage rates.
                "rate": one_base_unit(document.alkahest.decimals),
                "per": "credit",
                "usage": [
                    {"per": PROMPT_RATE, "value": price.prompt.base_units},
                    {"per": CACHED_PROMPT_RATE, "value": price.cached_prompt.base_units},
                    {"per": COMPLETION_RATE, "value": price.completion.base_units},
                ],
                "mechanism_input": {"chain": document.alkahest.chain, "escrow_kind": ESCROW_KIND},
            }
        ],
    }


def _principal(identity: Identity) -> dict[str, str]:
    return identity.model_dump(mode="json")


def _json(value: Mapping[str, Any]) -> bytes:
    text = json.dumps(value, indent=2, ensure_ascii=False)
    return (_YAML_UNSAFE.sub(lambda match: f"\\u{ord(match[0]):04x}", text) + "\n").encode()
