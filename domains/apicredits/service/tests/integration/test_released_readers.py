"""What a released reader of the credits service's answers parses.

The released storefront's issuance client and the released middleware read
``quantity``, ``balance`` and ``consumed`` as strict integers, so an answer they
read carries each within 2^53 - 1 as a JSON integer; a value beyond that is
decimal-digit text, which only a current reader parses.

Application integration: the service composed under injected time, driven
through the canonical clients over a transport that keeps the bytes each
request sent and each answer carried, so the assertions read the wire, not a
client's parse of it.
"""

from __future__ import annotations

import json

import httpx

from .composition import Service, ServiceTransport, credit_request, gated_client, seed_quota, seller_client


class _Recording(httpx.AsyncBaseTransport):
    """The service's transport, keeping each exchange's request and answer bodies."""

    def __init__(self, service: Service) -> None:
        self._inner = ServiceTransport(service)
        self.exchanges: list[tuple[str, bytes, bytes]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        sent = request.content
        response = await self._inner.handle_async_request(request)
        answered = await response.aread()
        self.exchanges.append((request.url.path, sent, answered))
        return httpx.Response(response.status_code, headers=response.headers, content=answered)

    def answer(self, suffix: str) -> dict:
        return next(json.loads(body) for path, _, body in reversed(self.exchanges) if path.endswith(suffix))

    def sent(self, suffix: str) -> bytes:
        return next(body for path, body, _ in reversed(self.exchanges) if path.endswith(suffix))


def _is_json_integer(value: object) -> bool:
    return type(value) is int


async def test_an_issuance_result_within_range_carries_json_integers(service: Service) -> None:
    """The wire form api-family's "A released storefront reads an issuance
    result" parses: within range, its quantity and balance are JSON integers."""
    await seed_quota(service.app)
    recording = _Recording(service)

    await seller_client(service.app, transport=recording).submit_issuance(credit_request("neg-released", 25))

    answer = recording.answer("/api/v1/issuance")
    assert _is_json_integer(answer["quantity"]) and answer["quantity"] == 25
    assert _is_json_integer(answer["balance"]) and answer["balance"] == 25


async def test_a_consume_with_an_integer_amount_is_charged_and_answered_in_integers(service: Service) -> None:
    """The wire form api-family's "A released middleware consumes" exchanges:
    the amount sent as a JSON integer, as a released middleware sends it, and
    the balance answered as one."""
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_issuance(credit_request("neg-released-consume", 5))
    recording = _Recording(service)

    await gated_client(service.app, transport=recording).consume(
        key_id=issued.key_id, amount=2, idempotency_key="c-1", request_id="consume-1"
    )

    assert json.loads(recording.sent("/consume"))["amount"] == 2
    answer = recording.answer("/consume")
    assert _is_json_integer(answer["consumed"]) and answer["consumed"] == 2
    assert _is_json_integer(answer["balance"]) and answer["balance"] == 3
