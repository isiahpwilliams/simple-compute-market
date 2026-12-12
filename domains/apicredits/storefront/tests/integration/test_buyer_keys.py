"""A buyer reads its own keys through the storefront, which relays the authority's owner read.

The payment-settlement harness's real routes, admission and SQLite persistence,
with the buyer key route mounted beside the settle routes and the storefront's
own domain fulfillment in place of the harness's issuer. The buyer settles
through the canonical typed client, and reads its keys through the storefront
client's signed request built from the route's shared declaration, which a
storefront and a buyer both sign from. The API-credits authority is scripted
at its HTTP boundary, behind a real authority client; a consumption, a top-up,
a moved route and a fault are programmed at it. That the administrator's
signature is not admitted as the buyer is the party-route sweep in
``test_administrator_reach.py``. Every key and address is a deterministic
development value.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
from arkhai_api.issuance import issuance_request_model, issuance_result_model
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts.models import OwnerKeysResponse
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST
from arkhai_apicredits.label import API_CREDITS_LABEL
from fastapi import FastAPI
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_identity.records import principal_text
from storefront_client import StorefrontClient, StorefrontClientError

import apicredits_storefront.container as _container
import apicredits_storefront.server as server
from apicredits_storefront.domain_runtime import get_market_domain_contract
from tests.admission import admitted
from tests.integration.test_payment_settlement import BUYER, NEGOTIATION, SELLER, harness  # noqa: F401

IssuanceRequest = issuance_request_model(API_CREDITS_LABEL)
IssuanceResult = issuance_result_model(API_CREDITS_LABEL)
ROUTE_ADDRESS = "http://sample-app.test:8085"
_OWNER_KEYS = re.compile(r"/api/v1/owners/(?P<owner>[^/]+)/keys")

# A deterministic development key for this test only; never used on any network.
OTHER = Ed25519Signer(b"\x43" * 32)


class KeyAuthority:
    """Commits every issuance and answers an owner's keys from what it issued,
    as the authority's owner read does.

    ``fault`` set to an ``httpx.Response`` answers every owner read with it, and
    to an exception raises it as the transport would.
    """

    def __init__(self) -> None:
        self.route_address = ROUTE_ADDRESS
        self.requests: list[Any] = []
        self.owners_read: list[str] = []
        self.fault: httpx.Response | Exception | None = None
        self._keys: dict[str, dict[str, Any]] = {}
        self._usage_at = 1_790_000_100

    def handler(self, request: httpx.Request) -> httpx.Response:
        owner_read = _OWNER_KEYS.fullmatch(request.url.path)
        if request.method == "GET" and owner_read is not None:
            return self._owner_keys(unquote(owner_read["owner"]))
        assert (request.method, request.url.path) == ("POST", "/api/v1/issuance")
        issued = IssuanceRequest.model_validate(json.loads(request.content))
        self.requests.append(issued)
        result = IssuanceResult(
            schema=API_CREDITS_LABEL.addressed_issuance_result_schema, base_url=self.route_address,
            fulfillment_id=issued.fulfillment_id, grant_id=issued.fulfillment_id,
            negotiation_id=issued.negotiation_id, owner=issued.owner, service=issued.service,
            resource_id=issued.resource_id, quantity=issued.quantity, key_mode=issued.key.mode,
            key_id="ak_new", balance=issued.quantity, request_digest=issued.request_digest,
            committed_at_unix=1_790_000_000,
        )
        self._keys[result.key_id] = {
            "owner": principal_text(issued.owner),
            "key_id": result.key_id,
            "status": "active",
            "balance": issued.quantity,
            "scope": {"service": issued.service, "resource_id": issued.resource_id},
            "recent_usage": [],
        }
        return httpx.Response(200, json={**result.model_dump(mode="json"), "secret": "ak_new.test-secret"})

    def consume(self, key_id: str, amount: int) -> None:
        """The gate charged ``key_id`` ``amount`` units."""
        key = self._keys[key_id]
        key["balance"] -= amount
        self._usage_at += 60
        occurred_at = datetime.fromtimestamp(self._usage_at, tz=UTC).isoformat()
        key["recent_usage"].insert(0, {"amount": amount, "occurred_at": occurred_at})

    def top_up(self, key_id: str, amount: int) -> None:
        """A later purchase topped ``key_id`` up by ``amount`` units."""
        self._keys[key_id]["balance"] += amount

    def _owner_keys(self, owner: str) -> httpx.Response:
        self.owners_read.append(owner)
        if isinstance(self.fault, Exception):
            raise self.fault
        if self.fault is not None:
            return self.fault
        keys = [
            {
                **{name: value for name, value in key.items() if name != "owner"},
                "route": {"base_url": self.route_address, "enabled": True},
            }
            for key in self._keys.values()
            if key["owner"] == owner
        ]
        return httpx.Response(200, json={"keys": keys})

    def client(self) -> AuthorityClient:
        return AuthorityClient(
            "http://apicredits-authority.test",
            label=API_CREDITS_LABEL,
            transport=httpx.MockTransport(self.handler),
        )


@asynccontextmanager
async def storefront(harness, authority: KeyAuthority) -> AsyncIterator[Any]:  # noqa: F811
    """The harness's storefront with the buyer key route mounted, the authority
    behind its settlement composition, and a buyer and another principal."""
    h = await harness()
    composition = _container.resolved_settlement_composition
    composition.domain = get_market_domain_contract()
    composition.credits_client = authority.client()
    app = FastAPI()
    for router in (server.settle_router, server.settlements_router, server.keys_router):
        app.include_router(router)
    transport = httpx.ASGITransport(app=admitted(app))
    publishers = TrustedIdentitySet(identities=(SELLER.identity,))

    def signed(signer: Ed25519Signer) -> StorefrontClient:
        return StorefrontClient(
            "http://test", signer=signer, caller_role="buyer",
            expected_publishers=publishers, transport=transport,
        )

    async with signed(BUYER) as buyer, signed(OTHER) as other:
        h.buyer, h.other = buyer, other
        yield h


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


async def purchase(h: Any) -> int:
    h.serve()
    ready = await h.buyer.settle_agreement(NEGOTIATION)
    assert ready.status == "ready"
    return ready.extra["tenant_credentials"]["balance"]


async def test_a_buyer_reads_its_key_after_a_purchase_and_the_authoritys_balance_at_each_read(harness):  # noqa: F811
    authority = KeyAuthority()
    async with storefront(harness, authority) as h:
        delivered_balance = await purchase(h)
        bought = await read_keys(h.buyer)
        authority.consume("ak_new", 3)
        charged = await read_keys(h.buyer)
        authority.top_up("ak_new", delivered_balance)
        topped_up = await read_keys(h.buyer)

    (key,) = bought.keys
    assert (key.key_id, key.status, key.balance) == ("ak_new", "active", delivered_balance)
    (issued,) = authority.requests
    assert key.scope is not None and key.route is not None
    assert (key.scope.service, key.scope.resource_id) == (issued.service, issued.resource_id)
    assert (key.route.base_url, key.route.enabled) == (ROUTE_ADDRESS, True)
    assert key.recent_usage == []
    assert [k.balance for k in charged.keys] == [delivered_balance - 3]
    assert [(u.amount, u.occurred_at) for u in charged.keys[0].recent_usage] == [
        (3, "2026-09-21T14:16:00+00:00")
    ]
    assert [k.balance for k in topped_up.keys] == [2 * delivered_balance - 3]
    # Each read asked the authority for the signer's own principal, as written.
    assert authority.owners_read == [principal_text(BUYER.identity)] * 3


async def test_a_moved_route_is_answered_at_its_new_address_while_the_delivery_keeps_the_issued_one(harness):  # noqa: F811
    authority = KeyAuthority()
    moved = "http://moved.test:8085"
    async with storefront(harness, authority) as h:
        await purchase(h)
        authority.route_address = moved
        keys = await read_keys(h.buyer)
        delivered = await h.buyer.settle_agreement(NEGOTIATION)

    assert [k.route.base_url for k in keys.keys if k.route is not None] == [moved]
    assert delivered.extra["tenant_credentials"]["base_url"] == ROUTE_ADDRESS


async def test_another_principal_is_answered_none_of_the_buyers_keys(harness):  # noqa: F811
    authority = KeyAuthority()
    async with storefront(harness, authority) as h:
        await purchase(h)
        others = await read_keys(h.other)
        buyers = await read_keys(h.buyer)

    assert others.keys == []
    assert [k.key_id for k in buyers.keys] == ["ak_new"]
    assert authority.owners_read == [principal_text(OTHER.identity), principal_text(BUYER.identity)]


@pytest.mark.parametrize(
    "fault",
    [
        httpx.ConnectError("connection refused"),
        httpx.Response(500, json={"error": "internal_error"}),
        httpx.Response(200, content=b"<html>proxy</html>"),
    ],
    ids=["unreachable", "5xx", "not-json"],
)
async def test_an_authority_with_no_readable_answer_is_refused_unavailable(harness, fault):  # noqa: F811
    authority = KeyAuthority()
    authority.fault = fault
    async with storefront(harness, authority) as h:
        with pytest.raises(StorefrontClientError) as refused:
            await read_keys(h.buyer)

    assert refused.value.status_code == 503
    assert refused.value.body["detail"]["error"] == "key_authority_unavailable"
    assert "keys" not in refused.value.body["detail"]


async def test_an_authority_refusing_the_storefronts_read_is_a_bad_gateway(harness):  # noqa: F811
    authority = KeyAuthority()
    authority.fault = httpx.Response(403, json={"detail": "Marketplace role is not authorized"})
    async with storefront(harness, authority) as h:
        with pytest.raises(StorefrontClientError) as refused:
            await read_keys(h.buyer)

    assert refused.value.status_code == 502
    assert refused.value.body["detail"]["error"] == "key_authority_refused"
    assert refused.value.body["detail"]["authority_error"] == "http_403"
