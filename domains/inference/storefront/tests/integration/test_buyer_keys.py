"""A buyer reads its own keys through the storefront, which relays the authority's owner read.

The buyer buys through the storefront's typed client and a raw signed settle,
as the suite's other purchases do, and reads its keys through the storefront
client's signed request built from the route's shared declaration, which a
storefront and a buyer both sign from. The inference authority is scripted at
its HTTP boundary, behind the storefront's real authority client; a
consumption, a top-up, a moved route and a fault are programmed at it. That the
administrator's signature is not admitted as the buyer is the party-route sweep
in ``test_administrator_reach.py``. Every key and address is a deterministic
development value.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from arkhai_api_contracts.models import OwnerKeysResponse
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_identity.records import principal_text
from storefront_client import StorefrontClient
from storefront_client.client import StorefrontClientError
from storefront_client.settlement_routes import SETTLE

from tests.integration.conftest import SELLER_SIGNER
from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    QUANTITY,
    Parties,
    ScriptedChain,
    offered_listing,
    open_negotiation,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ROUTE_ADDRESS, ScriptedAuthority

# A deterministic development key for this test only; never used on any network.
OTHER_SIGNER = Ed25519Signer(bytes.fromhex("12" * 32))


async def read_keys(client: StorefrontClient) -> OwnerKeysResponse:
    # No typed client method reads this route yet, so the request is signed
    # from the route's shared declaration, which the storefront admits by.
    return OwnerKeysResponse.model_validate(
        await client.authenticated_request(
            BUYER_KEYS_LIST.method,
            BUYER_KEYS_LIST.path,
            role=BUYER_KEYS_LIST.role,
            operation=BUYER_KEYS_LIST.operation,
        )
    )


async def purchase(parties: Parties) -> None:
    listing = await offered_listing(parties)
    opened = await open_negotiation(parties, listing)
    await parties.buyer.authenticated_request(
        "POST",
        SETTLE.path(ESCROW_UID),
        role=SETTLE.role,
        operation=SETTLE.operation,
        resource=ESCROW_UID,
        body={
            "negotiation_id": opened["negotiation_id"],
            "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
            "buyer_evm_address": BUYER_WALLET,
            "chain_name": "anvil",
        },
    )
    settled = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
    assert settled.ready


def other_buyer(parties: Parties) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=OTHER_SIGNER,
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=parties.app),
    )


async def test_a_buyer_reads_its_key_after_a_purchase_and_the_authoritys_balance_at_each_read(
    storefront, registries, monkeypatch
):
    authority = ScriptedAuthority()
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        await purchase(parties)
        bought = await read_keys(parties.buyer)
        authority.consume("ik_new", 3)
        charged = await read_keys(parties.buyer)
        authority.top_up("ik_new", QUANTITY)
        topped_up = await read_keys(parties.buyer)

    (key,) = bought.keys
    assert (key.key_id, key.status, key.balance) == ("ik_new", "active", QUANTITY)
    (issued,) = authority.requests
    assert key.scope is not None and key.route is not None
    assert (key.scope.service, key.scope.resource_id) == (issued["service"], issued["resource_id"])
    assert (key.route.base_url, key.route.enabled) == (ROUTE_ADDRESS, True)
    assert key.recent_usage == []
    assert [k.balance for k in charged.keys] == [QUANTITY - 3]
    assert [(u.amount, u.occurred_at) for u in charged.keys[0].recent_usage] == [
        (3, "2026-09-21T14:16:00+00:00")
    ]
    assert [k.balance for k in topped_up.keys] == [2 * QUANTITY - 3]
    # Each read asked the authority for the signer's own principal, as written.
    assert authority.owners_read == [principal_text(BUYER_SIGNER.identity)] * 3


async def test_a_moved_route_is_answered_at_its_new_address_while_the_delivery_keeps_the_issued_one(
    storefront, registries, monkeypatch
):
    authority = ScriptedAuthority()
    moved = "http://moved-gateway.test:8090/v1"
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        await purchase(parties)
        authority.route_address = moved
        keys = await read_keys(parties.buyer)
        delivered = await parties.buyer.get_settle_status(ESCROW_UID)

    assert [k.route.base_url for k in keys.keys if k.route is not None] == [moved]
    assert delivered.tenant_credentials["base_url"] == ROUTE_ADDRESS


async def test_another_principal_is_answered_none_of_the_buyers_keys(storefront, registries, monkeypatch):
    authority = ScriptedAuthority()
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        await purchase(parties)
        async with other_buyer(parties) as other:
            others = await read_keys(other)
        buyers = await read_keys(parties.buyer)

    assert others.keys == []
    assert [k.key_id for k in buyers.keys] == ["ik_new"]
    assert authority.owners_read == [
        principal_text(OTHER_SIGNER.identity),
        principal_text(BUYER_SIGNER.identity),
    ]


@pytest.mark.parametrize(
    "fault",
    [
        httpx.ConnectError("connection refused"),
        httpx.Response(500, json={"error": "internal_error"}),
        httpx.Response(200, content=b"<html>proxy</html>"),
    ],
    ids=["unreachable", "5xx", "not-json"],
)
async def test_an_authority_with_no_readable_answer_is_refused_unavailable(
    storefront, registries, monkeypatch, fault
):
    authority = ScriptedAuthority()
    authority.fault = fault
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        with pytest.raises(StorefrontClientError) as refused:
            await read_keys(parties.buyer)

    assert refused.value.status_code == 503
    assert _detail(refused.value)["error"] == "key_authority_unavailable"
    assert "keys" not in _detail(refused.value)


async def test_an_authority_refusing_the_storefronts_read_is_a_bad_gateway(storefront, registries, monkeypatch):
    authority = ScriptedAuthority()
    authority.fault = httpx.Response(403, json={"detail": "Marketplace role is not authorized"})
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        with pytest.raises(StorefrontClientError) as refused:
            await read_keys(parties.buyer)

    assert refused.value.status_code == 502
    assert _detail(refused.value)["error"] == "key_authority_refused"
    assert _detail(refused.value)["authority_error"] == "http_403"


def _detail(error: StorefrontClientError) -> dict[str, Any]:
    return error.body["detail"]
