"""Model cards, route views and offers the storefront tests use. Every address is a deterministic development value."""

from __future__ import annotations

from typing import Any

from arkhai_inference.routes import INFERENCE_ROUTE_KIND
from market_core.schemas import derive_settlement_option_id

ASSET = "0x" + "01" * 20
#: A second token on the development chain, for an offer stating two tokens.
OTHER_ASSET = "0x" + "02" * 20
#: The chain the tests' Alkahest clauses compile on, and the decimals the
#: token cache states for ``ASSET`` there.
CHAIN_ID = 31337
DECIMALS = 18

#: The fields a route's view serves, as the inference authority projects them.
_SERVED = (
    "model_id",
    "artifact_ref",
    "provenance",
    "served_model_name",
    "context_length",
    "quantization",
    "architecture",
    "supported_parameters",
    "api_style",
)


def usage(request: str = "3", **rates: str) -> list[dict[str, str]]:
    """An option's usage rates: ``request`` per request and zero token rates, with ``rates`` beside them, a token rate in place of its zero."""
    values = {"million_prompt_tokens": "0", "million_completion_tokens": "0", "request": request, **rates}
    return [{"per": per, "value": value} for per, value in values.items()]


def clause(request: str = "3", *, asset: str = ASSET, **rates: str) -> dict[str, Any]:
    """One Alkahest settlement clause: one base unit of ``asset`` per credit, with its usage rates."""
    return {
        "mechanism": "alkahest.v1",
        "asset": asset,
        "rate": "0." + "0" * (DECIMALS - 1) + "1",
        "per": "credit",
        "usage": usage(request, **rates),
        "mechanism_input": {"chain": "anvil", "escrow_kind": "erc20_escrow_obligation_default"},
    }


#: The account a payment clause pays, and the account of the dispute authority its option names.
PAYEE = "22222222-2222-4222-8222-222222222222"
DISPUTE_ACCOUNT = "33333333-3333-4333-8333-333333333333"
#: A payment option's usage rates, in millionths of a dollar: $0.075 a million prompt tokens, $0.30 a million completion tokens.
CARD_USAGE = [
    {"per": "million_prompt_tokens", "value": "75000"},
    {"per": "million_completion_tokens", "value": "300000"},
]


def payment_clause(**terms: Any) -> dict[str, Any]:
    """One Arkhai payments clause: a millionth of a dollar a credit, with its usage rates, and ``terms`` in place of its own."""
    return {
        "mechanism": "arkhai.payments.v1",
        "asset": "USD/6",
        "rate": "1",
        "per": "credit",
        "usage": CARD_USAGE,
        "mechanism_input": {
            "payee_account": PAYEE,
            "asset": "USD/6",
            "window": "P7D",
            "dispute_window_seconds": 1_296_000,
        },
        **terms,
    }


def option(request: str = "3", *, asset: str = ASSET, **rates: str) -> dict[str, Any]:
    """A settlement option as a listing publishes it, priced as ``clause`` prices it."""
    price = {
        "asset": asset,
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
        "usage": usage(request, **rates),
    }
    settlement = {"schema": "alkahest.v1", "chain": "anvil"}
    return {
        "option_id": derive_settlement_option_id(price=price, settlement=settlement),
        "price": price,
        "settlement": settlement,
    }


#: Placeholder escrow contract and recipient arbiter addresses for an option
#: built without compiling a clause; no chain holds them.
ESCROW_ADDRESS = "0x" + "85" * 20
RECIPIENT_ARBITER = "0x" + "c6" * 20


def escrow_option(
    request: str = "3",
    *,
    asset: str = ASSET,
    chain: str = "anvil",
    escrow_address: str = ESCROW_ADDRESS,
    recipient: str = "0x" + "33" * 20,
    arbiter: str = RECIPIENT_ARBITER,
    **rates: str,
) -> dict[str, Any]:
    """An Alkahest option as a clause compiles it: its escrow, under its release condition."""
    price = {
        "asset": asset,
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
        "usage": usage(request, **rates),
    }
    settlement = {
        "schema": "alkahest.v1",
        "accepted_escrow": {
            "chain_name": chain,
            "escrow_address": escrow_address,
            "literal_fields": {"token": asset},
            "rates": [{"field": "amount", "per": "credit", "value": "1"}],
            "demand": {"chain_name": chain, "arbiter": arbiter, "demand_data": {"recipient": recipient}},
        },
    }
    return {
        "option_id": derive_settlement_option_id(price=price, settlement=settlement),
        "price": price,
        "settlement": settlement,
    }


def model_card(**fields: Any) -> dict[str, Any]:
    """A card's served facts and terms, before its route's resource binds it."""
    card: dict[str, Any] = {
        "model_id": "arkhai/stub-instruct",
        "artifact_ref": "dev://arkhai/stub-instruct",
        "provenance": "self-hosted",
        "served_model_name": "stub-instruct",
        "context_length": 8192,
        "quantization": "none",
        "architecture": {"modality": "text->text"},
        "supported_parameters": ["max_tokens", "stream"],
        "api_style": "openai.v1",
    }
    card.update(fields)
    return card


def route_view(served_model_name: str = "stub-instruct", **fields: Any) -> dict[str, Any]:
    """The publication view a registered route carries under ``inference.route.v1``."""
    card = model_card(served_model_name=served_model_name, **fields)
    return {"kind": INFERENCE_ROUTE_KIND, **{key: card[key] for key in _SERVED}}


def bound_card(*, resource_id: str = "svc-quota", site_id: str = "tokens", **fields: Any) -> dict[str, Any]:
    """A card bound to its route's resource, as a published listing carries it."""
    return {
        **model_card(**fields),
        "kind": "inference.v1",
        "resource_id": resource_id,
        "capacity_site_id": site_id,
        "offering_mode": "inference",
    }
