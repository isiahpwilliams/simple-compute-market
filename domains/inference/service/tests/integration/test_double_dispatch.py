"""Reserve's and settle's exact retries change nothing a later write did.

Each re-runs an exact retry, recognising the repeat by its metered request
identity, so each is proven by double-dispatch cases: the request, a later
write to the same key, then the request's exact retry, which must leave the
database (the replay table excluded) as the later write left it and answer
what the route answers now. The family's other re-run routes are proven by
the API-credits service's suite over the same authority, which serves neither
of these two.

Application integration over the composed service under injected time, through
the gate's tokens client: a call repeated under one request ID is the client's
own exact retry, and the same call under a new one is the route's current
answer.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_authority import site_route_contracts
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts.operations import KEY_RESERVE, KEY_SETTLE, METERED_OPERATIONS
from arkhai_api_contracts.routes import ADMIN_ROLE
from arkhai_api_gate.client import TokensClient
from arkhai_inference.label import INFERENCE_LABEL
from injected_time import InjectedTime
from market_authenticated_requests import REPLAY_TABLE
from market_identity import ExactRetry, Identity
from market_site_client.client import SiteCapacityAdminClient
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

from tests.integration.signed_service import (
    AUTHORITIES,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    meter_client,
    unload_service_modules,
)

BASE_URL = "http://inference-service"
START = 1_794_822_300
SCOPE = {"service": "stub-instruct", "resource_id": "stub-instruct-quota"}
PRICE = {
    "asset": "0x" + "01" * 20,
    "usage": [
        {"per": "million_prompt_tokens", "value": "500"},
        {"per": "million_completion_tokens", "value": "1500"},
        {"per": "request", "value": "1"},
    ],
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
}
TERMS = {"attestation": None, "price": PRICE}
BOUND = {"prompt_tokens": 1840, "completion_tokens": 512}
USAGE = {"prompt_tokens": 203, "completion_tokens": 311, "outcome": "completed"}
# Deterministic development principal; never used on any network.
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")


@dataclass(frozen=True)
class World:
    """The meter's client on the composed service, the storefront's, and a key issued at it."""

    meter: TokensClient
    storefront: AuthorityClient
    key_id: str
    database: Path

    async def reserve(self, metered: str, request_id: str | None = None) -> Any:
        return await self.meter.reserve(
            key_id=self.key_id, metered_request_id=metered, bound=BOUND, request_id=request_id, **SCOPE,
        )

    async def settle(self, metered: str, request_id: str | None = None) -> Any:
        return await self.meter.settle(
            key_id=self.key_id, metered_request_id=metered, usage=USAGE, request_id=request_id, **SCOPE,
        )

    def snapshot(self) -> object:
        with sqlite3.connect(self.database) as connection:
            return sqlite_snapshot(connection, exclude={REPLAY_TABLE})


@pytest.fixture
async def world(tmp_path: Path, monkeypatch):
    before = injected_time.installed()
    app = load_signed_app(tmp_path, monkeypatch)
    injected_time.install(InjectedTime(START))
    transport = httpx.ASGITransport(app=app)
    try:
        await SiteCapacityAdminClient(
            BASE_URL, signer=OPERATOR_SIGNER, expected_authorities=AUTHORITIES, transport=transport,
            caller_role=ADMIN_ROLE,
        ).register_resource(
            SCOPE["resource_id"], capacity={"units": 10_000_000}, resource_type="inference",
            attributes={"service": SCOPE["service"]}, pool_id="default",
        )
        storefront = AuthorityClient(
            BASE_URL, label=INFERENCE_LABEL, transport=transport, signer=STOREFRONT_SIGNER,
            expected_authorities=AUTHORITIES,
        )
        issued = await storefront.submit_issuance(
            issuance_request(
                INFERENCE_LABEL, negotiation_id="neg-dd", owner=BUYER, quantity=100,
                key=KeyDisposition(mode="new"), accepted_terms=TERMS, terms_digest=accepted_terms_digest(TERMS),
                **SCOPE,
            )
        )
        yield World(meter_client(app), storefront, issued.key_id, tmp_path / "inference.db")
    finally:
        unload_service_modules()
        injected_time.install(before)


async def _applied(call: Awaitable[Any]) -> Any:
    """The metered call's answer, which must not be a refusal: a refused write leaves nothing a retry could disturb."""
    answer = await call
    assert answer.ok, answer
    return answer


def _case(
    operation: str, call: Callable[[str | None], Awaitable[Any]], later_write: Callable[[], Awaitable[Any]],
) -> DoubleDispatchCase:
    return DoubleDispatchCase(
        operation, lambda: _applied(call("dd-1")), later_write, lambda: call("dd-1"), lambda: call(None)
    )


def _reserve_then_another(world: World) -> DoubleDispatchCase:
    """Retried after another request's hold, it answers its own and holds nothing more."""
    return _case(KEY_RESERVE, lambda id: world.reserve("req-1", id), lambda: _applied(world.reserve("req-2")))


def _reserve_then_its_settle(world: World) -> DoubleDispatchCase:
    """Retried after its request settled, it is refused as settled and holds nothing."""
    return _case(KEY_RESERVE, lambda id: world.reserve("req-1", id), lambda: _applied(world.settle("req-1")))


def _settle_then_another(world: World) -> DoubleDispatchCase:
    """Retried after another request's settle, it answers what it recorded and debits nothing."""
    return _case(KEY_SETTLE, lambda id: world.settle("req-1", id), lambda: _applied(world.settle("req-2")))


def _settle_then_revocation(world: World) -> DoubleDispatchCase:
    """Retried after its key was revoked, it still answers what it recorded."""
    return _case(
        KEY_SETTLE, lambda id: world.settle("req-1", id), lambda: world.storefront.revoke_key(world.key_id)
    )


CASES = (_reserve_then_another, _reserve_then_its_settle, _settle_then_another, _settle_then_revocation)


@pytest.mark.parametrize("build", CASES, ids=lambda build: build.__name__.strip("_"))
async def test_an_exact_retry_after_a_later_write_changes_nothing(world: World, build) -> None:
    case = build(world)

    await run_double_dispatch(case, snapshot=world.snapshot)


async def test_every_metered_rerun_mutation_has_a_double_dispatch_case(world: World) -> None:
    rerun = {
        contract.operation
        for contract in site_route_contracts()
        if contract.operation in METERED_OPERATIONS
        and contract.exact_retry is ExactRetry.RERUN
        and contract.method != "GET"
    }

    assert rerun == {KEY_RESERVE, KEY_SETTLE}
    assert_complete(rerun, [build(world) for build in CASES])
