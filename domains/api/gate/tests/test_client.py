"""TokensClient: the idempotency key every consumption carries, its signed
calls to the authority under the version 3 profile, the exact retry a call
under a request ID it already signed makes, and how a metered request's
reserve and settle answers are read.

The authority is a double behind ``httpx.MockTransport``: it verifies each
request with ``kit/identity``'s ``verify_market_request`` and signs its answer
with ``sign_market_response``, as the authority's admission core does, so
the client's signing and its verification of the answer are both exercised.
Keys are deterministic development fixtures, never used on a public network.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import (
    Ed25519Signer,
    Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)

from arkhai_api_gate.client import (
    BATCH_RESOURCE,
    CONSUME_BATCH_OPERATION,
    CONSUME_OPERATION,
    CALL_REFUSED,
    CREDITS_UNAVAILABLE,
    RESERVE_OPERATION,
    SETTLE_OPERATION,
    UNAUTHENTICATED_SERVICE,
    VERIFY_OPERATION,
    ReserveResult,
    SettleResult,
    TokensClient,
)
from arkhai_api_gate.config import GateConfig
from arkhai_api_gate.gate import Reservation, TokenGate
from arkhai_api_gate.signing import GATED_APP_ROLE, REMEMBERED_REQUESTS, AuthoritySigning, SignedCall

START = 1_800_000_000
AUTHORITY = Ed25519Signer(bytes(range(32)))
GATED_APP = Ed25519Signer(bytes(range(1, 33)))
IMPOSTOR = Ed25519Signer(bytes(range(2, 34)))


@pytest.fixture(autouse=True)
def held_time() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    source = injected_time.install(InjectedTime(START))
    yield source
    injected_time.install(before)


class Authority:
    """An authority double: it verifies each signed request and answers
    signed by ``signer``, recording what it verified."""

    def __init__(self, answers: dict[str, tuple[int, Any]], *, signer: Signer = AUTHORITY) -> None:
        self._answers = answers
        self._signer = signer
        self.requests: list[Any] = []
        self.bodies: list[Any] = []
        self.contents: list[bytes] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        content = request.read()
        verified = verify_market_request(method=request.method, headers=request.headers, body=content)
        assert verified.verified, verified.code
        stated = verified.request
        assert stated is not None and stated.addressed_to(AUTHORITY.identity)
        self.requests.append(stated)
        self.contents.append(content)
        self.bodies.append(json.loads(content) if content else None)
        status, payload = self._answers[stated.operation]
        body = json.dumps(payload).encode()
        signed = sign_market_response(
            signer=self._signer, status=status, body=body, request=stated.binding, created=injected_time.now()
        )
        return httpx.Response(status, content=body, headers={**signed.headers, "Content-Type": "application/json"})


def _signed_client(authority: Authority) -> TokensClient:
    return TokensClient(
        service_url="http://authority",
        http=httpx.AsyncClient(transport=httpx.MockTransport(authority.handle)),
        signing=AuthoritySigning(
            signer=GATED_APP, expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,)), authority_label="authority"
        ),
    )


def _unsigned_client(seen: list[Any]) -> TokensClient:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.read()))
        return httpx.Response(200, json={"ok": True, "consumed": 1, "balance": 4, "results": []})

    return TokensClient(
        service_url="http://authority",
        admin_key="admin-key",
        http=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
    )


async def test_a_consume_given_no_idempotency_key_is_sent_with_a_minted_one() -> None:
    seen: list[Any] = []
    client = _unsigned_client(seen)

    await client.consume(key_id="key-1", amount=1)
    await client.consume(key_id="key-1", amount=1)

    first, second = (body["idempotency_key"] for body in seen)
    assert first and second and first != second


async def test_a_consume_given_its_idempotency_key_is_sent_with_it() -> None:
    seen: list[Any] = []

    await _unsigned_client(seen).consume(key_id="key-1", amount=1, idempotency_key="caller-key")

    assert seen == [{"amount": 1, "idempotency_key": "caller-key"}]


async def test_a_batch_item_given_no_idempotency_key_is_sent_with_a_minted_one() -> None:
    seen: list[Any] = []

    await _unsigned_client(seen).consume_batch(
        [{"key_id": "key-1", "amount": 1, "idempotency_key": "kept"}, {"key_id": "key-2", "amount": 1}]
    )

    (body,) = seen
    kept, minted = body["items"]
    assert kept["idempotency_key"] == "kept"
    assert minted["idempotency_key"] and minted["idempotency_key"] != "kept"


async def test_a_signed_consume_states_its_key_as_the_resource_and_reads_the_signed_answer() -> None:
    authority = Authority({CONSUME_OPERATION: (200, {"ok": True, "consumed": 2, "balance": 3})})

    result = await _signed_client(authority).consume(key_id="key-1", amount=2)

    (request,) = authority.requests
    assert (request.role, request.operation, request.resource) == (GATED_APP_ROLE, CONSUME_OPERATION, "key-1")
    assert request.origin == START and request.principal == GATED_APP.identity
    assert authority.bodies[0]["idempotency_key"]
    assert (result.ok, result.consumed, result.balance) == (True, 2, 3)


async def test_a_signed_batch_states_no_resource() -> None:
    authority = Authority({CONSUME_BATCH_OPERATION: (200, {"results": [{"ok": True, "consumed": 1, "balance": 4}]})})

    (result,) = await _signed_client(authority).consume_batch([{"key_id": "key-1", "amount": 1}])

    (request,) = authority.requests
    assert (request.operation, request.resource) == (CONSUME_BATCH_OPERATION, BATCH_RESOURCE)
    assert BATCH_RESOURCE is None
    assert result.ok


async def test_a_signed_refusal_is_read_as_the_authoritys_decision() -> None:
    authority = Authority({CONSUME_OPERATION: (402, {"error": "insufficient_credits", "balance": 0})})

    result = await _signed_client(authority).consume(key_id="key-1", amount=1)

    assert (result.ok, result.reason) == (False, "insufficient_credits")


@pytest.mark.parametrize(
    ("refusal", "balance"),
    [
        ({"balance": 3}, 3),
        ({"balance": 0}, 0),
        ({}, None),
        ({"balance": None}, None),
        ({"balance": "3"}, 3),
        ({"balance": "9007199254740993"}, 2**53 + 1),
        ({"balance": "x"}, None),
        ({"balance": 3.0}, None),
        ({"balance": 2.5}, None),
        ({"balance": True}, None),
        ({"balance": -1}, None),
    ],
    ids=[
        "whole", "zero", "absent", "null", "text", "text-beyond-2^53", "unreadable-text",
        "zero-fraction", "fraction", "boolean", "negative",
    ],
)
async def test_a_refusal_carries_its_balance_only_when_it_states_an_amount(
    refusal: dict[str, Any], balance: int | None,
) -> None:
    authority = Authority({
        CONSUME_OPERATION: (402, {"error": "insufficient_credits", **refusal}),
        CONSUME_BATCH_OPERATION: (200, {"results": [{"ok": False, "reason": "insufficient_credits", **refusal}]}),
    })
    client = _signed_client(authority)

    single = await client.consume(key_id="key-1", amount=1)
    (batched,) = await client.consume_batch([{"key_id": "key-1", "amount": 1}])

    assert (single.ok, single.reason, single.balance) == (False, "insufficient_credits", balance)
    assert (batched.ok, batched.reason, batched.balance) == (False, "insufficient_credits", balance)


async def test_a_signed_verify_states_its_key_and_reads_the_answer() -> None:
    authority = Authority({VERIFY_OPERATION: (200, {"valid": True, "status": "active", "balance": 9})})

    result = await _signed_client(authority).verify(key_id="key-1", secret="key-1.secret")

    assert (authority.requests[0].operation, authority.requests[0].resource) == (VERIFY_OPERATION, "key-1")
    assert (result.valid, result.balance) == (True, 9)


async def test_an_answer_signed_by_another_principal_fails_closed_as_unauthenticated() -> None:
    authority = Authority(
        {
            CONSUME_OPERATION: (200, {"ok": True, "consumed": 1, "balance": 9}),
            CONSUME_BATCH_OPERATION: (200, {"results": [{"ok": True, "consumed": 1, "balance": 9}]}),
        },
        signer=IMPOSTOR,
    )
    client = _signed_client(authority)

    consumed = await client.consume(key_id="key-1", amount=1)
    (batched,) = await client.consume_batch([{"key_id": "key-1", "amount": 1}])

    assert (consumed.ok, consumed.reason) == (False, UNAUTHENTICATED_SERVICE)
    assert (batched.ok, batched.reason) == (False, UNAUTHENTICATED_SERVICE)


async def test_an_unsigned_answer_to_a_signed_verify_is_not_valid() -> None:
    def unsigned(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"valid": True, "status": "active", "balance": 9})

    client = TokensClient(
        service_url="http://authority",
        http=httpx.AsyncClient(transport=httpx.MockTransport(unsigned)),
        signing=AuthoritySigning(
            signer=GATED_APP, expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,)), authority_label="authority"
        ),
    )

    result = await client.verify(key_id="key-1", secret="key-1.secret")

    assert result.valid is False


# ---------------------------------------------------------------------------
# The exact-retry seam
# ---------------------------------------------------------------------------


async def test_a_consume_under_a_signed_request_id_repeats_its_origin_signed_anew(held_time: InjectedTime) -> None:
    authority = Authority({CONSUME_OPERATION: (200, {"ok": True, "consumed": 0, "duplicate": True, "balance": 3})})
    client = _signed_client(authority)

    await client.consume(key_id="key-1", amount=1, idempotency_key="i-1", request_id="consume-1")
    held_time.set(START + 60)
    retried = await client.consume(key_id="key-1", amount=1, idempotency_key="i-1", request_id="consume-1")

    first, retry = authority.requests
    assert (first.request_id, retry.request_id) == ("consume-1", "consume-1")
    assert (first.origin, retry.origin) == (START, START)
    assert (first.created, retry.created) == (START, START + 60)
    assert retried.duplicate is True


async def test_a_request_id_reused_for_another_consumption_is_refused_before_sending() -> None:
    authority = Authority({CONSUME_OPERATION: (200, {"ok": True, "consumed": 1, "balance": 3})})
    client = _signed_client(authority)
    await client.consume(key_id="key-1", amount=1, idempotency_key="i-1", request_id="consume-1")

    with pytest.raises(ValueError, match="changed request content"):
        await client.consume(key_id="key-1", amount=1, idempotency_key="i-2", request_id="consume-1")

    assert len(authority.requests) == 1


def _signing() -> AuthoritySigning:
    return AuthoritySigning(signer=GATED_APP, expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,)), authority_label="authority")


def _origin(call: SignedCall) -> int:
    stated = verify_market_request(method="POST", headers=call.headers, body=call.content or b"").request
    assert stated is not None
    return stated.origin


def test_a_signing_without_a_request_id_is_a_new_request(held_time: InjectedTime) -> None:
    signing = _signing()

    first = signing.sign(method="POST", operation=VERIFY_OPERATION, resource="key-1", body={"secret": "s"})
    held_time.set(START + 60)
    second = signing.sign(method="POST", operation=VERIFY_OPERATION, resource="key-1", body={"secret": "s"})

    assert first.binding.request_id != second.binding.request_id
    assert (_origin(first), _origin(second)) == (START, START + 60)


def test_the_oldest_signed_request_is_forgotten_beyond_the_bound(held_time: InjectedTime) -> None:
    signing = _signing()

    def sign(request_id: str, secret: str) -> SignedCall:
        return signing.sign(
            method="POST", operation=VERIFY_OPERATION, resource="key-1", body={"secret": secret}, request_id=request_id
        )

    for index in range(REMEMBERED_REQUESTS + 1):
        sign(f"verify-{index}", f"secret-{index}")
    held_time.set(START + 60)

    remembered = sign("verify-1", "secret-1")
    forgotten = sign("verify-0", "another")

    assert (_origin(remembered), _origin(forgotten)) == (START, START + 60)


# Amounts beyond the canonical integer domain


async def test_a_signed_request_beyond_the_canonical_integer_domain() -> None:
    large = 10**19
    authority = Authority(
        {
            CONSUME_OPERATION: (200, {"ok": True, "consumed": str(large), "balance": "9007199254740993"}),
            CONSUME_BATCH_OPERATION: (200, {"results": [{"ok": True, "consumed": str(large), "balance": "1"}]}),
            VERIFY_OPERATION: (
                200,
                {"valid": True, "status": "active", "balance": "9007199254740993", "request_charge": str(10**16)},
            ),
        }
    )
    client = _signed_client(authority)

    consumed = await client.consume(key_id="key-1", amount=large, idempotency_key="i")
    (batched,) = await client.consume_batch([{"key_id": "key-1", "amount": large}])
    verified = await client.verify(key_id="key-1", secret="key-1.secret")

    # Each body is signed, and the authority double verified it, with the amount as text.
    assert authority.bodies[0] == {"amount": "10000000000000000000", "idempotency_key": "i"}
    assert authority.bodies[1]["items"][0]["amount"] == "10000000000000000000"
    assert (consumed.ok, consumed.consumed, consumed.balance) == (True, large, 2**53 + 1)
    assert (batched.ok, batched.consumed) == (True, large)
    assert (verified.balance, verified.request_charge) == (2**53 + 1, 10**16)


async def test_a_body_within_range_signs_byte_identically() -> None:
    authority = Authority({CONSUME_OPERATION: (200, {"ok": True, "consumed": 2, "balance": 3})})

    await _signed_client(authority).consume(key_id="key-1", amount=2, idempotency_key="i")

    # The bytes sent and signed: within 2^53 - 1 the amount is a JSON integer.
    assert authority.contents == [b'{"amount":2,"idempotency_key":"i"}']


@pytest.mark.parametrize("balance", [True, 1.5, "1.5", "-1", "1e3", " 1", 2**256])
async def test_a_balance_that_is_not_an_amount_is_unavailable(balance: Any) -> None:
    authority = Authority({VERIFY_OPERATION: (200, {"valid": True, "status": "active", "balance": balance})})

    result = await _signed_client(authority).verify(key_id="key-1", secret="key-1.secret")

    assert result.valid is False and result.balance == 0


# A metered request's reserve and settle

HELD = {"ok": True, "held": 10, "balance": 100, "available": 90, "hold_seconds": 60}
SETTLED = {"ok": True, "charge": 4, "debited": 4, "balance": 96, "position": 1}


async def test_a_signed_reserve_and_settle_state_their_key_and_read_the_signed_answers() -> None:
    authority = Authority({RESERVE_OPERATION: (200, HELD), SETTLE_OPERATION: (200, SETTLED)})
    client = _signed_client(authority)

    held = await client.reserve(key_id="key-1", metered_request_id="req-1", bound={"units": 10})
    settled = await client.settle(key_id="key-1", metered_request_id="req-1", usage={"units": 4})

    assert [(request.operation, request.resource) for request in authority.requests] == [
        (RESERVE_OPERATION, "key-1"), (SETTLE_OPERATION, "key-1"),
    ]
    assert authority.bodies == [
        {"request_id": "req-1", "bound": {"units": 10}}, {"request_id": "req-1", "usage": {"units": 4}},
    ]
    assert held == ReserveResult(ok=True, balance=100, held=10, available=90, hold_seconds=60)
    assert settled == SettleResult(ok=True, balance=96, charge=4, debited=4, position=1)


async def test_a_gate_sends_a_settle_whose_answer_was_lost_again_as_the_same_signed_request(
    held_time: InjectedTime,
) -> None:
    authority = Authority({
        VERIFY_OPERATION: (200, {"valid": True, "status": "active", "balance": 100}),
        RESERVE_OPERATION: (200, HELD),
        SETTLE_OPERATION: (200, {**SETTLED, "duplicate": True}),
    })
    lost = [True]

    def handle(request: httpx.Request) -> httpx.Response:
        answer = authority.handle(request)
        if request.url.path.endswith("/settle") and lost:
            lost.pop()
            held_time.set(START + 5)
            raise httpx.ReadTimeout("the settle's answer was lost")
        return answer

    client = TokensClient(
        service_url="http://authority",
        http=httpx.AsyncClient(transport=httpx.MockTransport(handle)),
        signing=AuthoritySigning(
            signer=GATED_APP, expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,)), authority_label="authority"
        ),
    )
    gate = TokenGate(
        GateConfig(service_url="http://authority", authority_label="authority", settle_retry_seconds=0.0), client,
    )
    reservation = await gate.reserve(await gate.verify("Bearer key-1.s"), "req-1", {"units": 10})
    assert isinstance(reservation, Reservation)

    settled = await gate.settle("req-1", {"units": 4})

    first, second = (request for request in authority.requests if request.operation == SETTLE_OPERATION)
    assert first.request_id == second.request_id
    # The repeat is signed with the first attempt's origin, as an exact retry is.
    assert (first.origin, second.origin) == (START, START)
    assert (settled.ok, settled.duplicate) == (True, True)


def _answering(status: int, body: Any) -> TokensClient:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body)

    return TokensClient(service_url="http://authority", http=httpx.AsyncClient(transport=httpx.MockTransport(handle)))


UNREADABLE = [
    (503, {"error": "insufficient_credits", "balance": 1}),
    (200, [HELD]),
    (200, {**HELD, "ok": "true"}),
    (200, {"error": "insufficient_credits", "balance": 1}),
    (408, {"error": "request_timeout"}),
    (429, {"error": "rate_limited"}),
    (409, {"code": "request_in_progress", "detail": "The authenticated request is still in progress"}),
    (409, {"code": "exact_retry_outcome_unknown", "detail": "The request's attempt ended without a recorded outcome"}),
]
UNREADABLE_IDS = [
    "5xx", "not-an-object", "string-ok", "a-refusal-answered-200", "408", "429",
    "request-in-progress", "exact-retry-outcome-unknown",
]


@pytest.mark.parametrize(("status", "body"), [
    *UNREADABLE,
    (200, {**HELD, "hold_seconds": True}),
    (200, {**HELD, "hold_seconds": -1}),
    (200, {**HELD, "held": "1.5"}),
    (200, {key: value for key, value in HELD.items() if key != "hold_seconds"}),
    (200, {key: value for key, value in HELD.items() if key != "available"}),
], ids=[*UNREADABLE_IDS, "boolean-duration", "negative-duration", "fractional-held", "no-duration", "no-available"])
async def test_a_reserve_without_a_readable_answer_is_unavailable(status: int, body: Any) -> None:
    result = await _answering(status, body).reserve(key_id="key-1", metered_request_id="req-1", bound={})

    assert result == ReserveResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)


@pytest.mark.parametrize(("status", "body"), [
    *UNREADABLE,
    (200, {**SETTLED, "position": 0}),
    (200, {**SETTLED, "position": True}),
    (200, {**SETTLED, "debited": 2.5}),
    (200, {**SETTLED, "duplicate": "false"}),
    (200, {key: value for key, value in SETTLED.items() if key != "debited"}),
], ids=[*UNREADABLE_IDS, "position-zero", "boolean-position", "fractional-debit", "string-duplicate", "no-debit"])
async def test_a_settle_without_a_readable_answer_is_unavailable(status: int, body: Any) -> None:
    result = await _answering(status, body).settle(key_id="key-1", metered_request_id="req-1", usage={})

    assert result == SettleResult(ok=False, balance=None, reason=CREDITS_UNAVAILABLE)


@pytest.mark.parametrize(("status", "body"), [
    (404, {"detail": "this authority meters nothing"}),
    (422, {"detail": "the bound is not readable"}),
    (409, {"error": "", "balance": 1}),
    (400, "not an object"),
    (409, {**HELD, **SETTLED}),
    (409, {"detail": "Request ID was reused with changed signed content"}),
    (409, {"code": ["request_in_progress"]}),
], ids=["404-detail", "422-detail", "empty-reason", "not-an-object", "a-refusal-saying-ok", "changed-reuse", "a-listed-code"])
async def test_a_refusal_naming_no_reason_is_a_refused_call_not_an_unanswered_one(status: int, body: Any) -> None:
    client = _answering(status, body)

    reserved = await client.reserve(key_id="key-1", metered_request_id="req-1", bound={})
    settled = await client.settle(key_id="key-1", metered_request_id="req-1", usage={})

    assert (reserved.ok, reserved.reason) == (False, CALL_REFUSED)
    assert (settled.ok, settled.reason) == (False, CALL_REFUSED)


async def test_a_reserve_refusal_carries_each_amount_only_where_it_states_one() -> None:
    refusal = {"error": "insufficient_credits", "balance": 5, "available": 2.5, "required": "9007199254740993"}

    result = await _answering(402, refusal).reserve(key_id="key-1", metered_request_id="req-1", bound={})

    assert result == ReserveResult(
        ok=False, balance=5, available=None, required=9007199254740993, reason="insufficient_credits",
    )
