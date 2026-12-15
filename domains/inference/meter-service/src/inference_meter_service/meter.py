"""The meter's request path: admit against the grant, forward, measure, settle.

A request is read for its model, which names the route serving it, before
anything is charged; its key is verified by that route's gate, the
verification hook runs on the key's accepted terms, and the request's
pre-flight bound is reserved at the authority. Only a reserved request is
forwarded, with the buyer's credential replaced by the route's own, and every
reserved request is settled with what its response consumed, or released
unserved. What is forwarded is built before the reserve, so a request that
cannot be forwarded holds nothing, and an error after it settles the request
``failed`` rather than leaving its hold to lapse.

The reserve answers how long its usage hold stands, as a duration, so the
meter needs no clock agreement with the authority: it stops reading a request
at the instant it sent the reserve plus that period, less its settle margin —
the longest its settle and that settle's retries can take — so its settle
reaches the authority before the hold lapses. What a request is charged when
it is cut off there, or its client leaves, is
``inference_meter_service.measurement``'s.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, TypeVar

import httpx
from arkhai_api_gate import GateConfig, GateDecision, PurchasePointer, TokenGate, TokensClient
from arkhai_inference.openai import (
    Endpoint,
    EventStream,
    InvalidRequest,
    forwarded_body,
    parse_request,
    preflight_bound,
    usage_from_body,
)
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from inference_meter_service.measurement import (
    StreamEnd,
    failed,
    streamed_usage,
    unmeasured,
    unstreamed_usage,
)
from inference_meter_service.routes import ServedRoute
from inference_meter_service.verification import VerificationHook, admit_all

INVALID_REQUEST = "invalid_request"
MODEL_NOT_FOUND = "model_not_found"
UPSTREAM_UNAVAILABLE = "upstream_unavailable"
UPSTREAM_TIMEOUT = "upstream_timeout"
HOLD_TOO_SHORT = "hold_too_short"

#: The waits a request's deadline is measured by: ``asyncio.sleep`` in a
#: running meter, a step a test drives in its suite.
Expire = Callable[[float], Awaitable[object]]

# The buyer's Authorization must never reach the model server.
_FORWARDED_REQUEST_HEADERS = frozenset({b"content-type", b"accept"})

# Hop-by-hop headers, plus encoding and length (the body is relayed decoded,
# and a stream rewritten) and the date and server name the meter's server
# writes itself.
_DROPPED_RESPONSE_HEADERS = frozenset({
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "content-encoding",
    "content-length",
    "date",
    "server",
})

_T = TypeVar("_T")


class Meter:
    """Admits, forwards, measures and settles requests to the routes it is given.

    ``gate_config`` is every gate's configuration but its scope and purchase
    pointer, which each route's gate takes from the route; every gate calls
    the authority through ``authority``. ``set_routes`` replaces the routes
    served, building a gate for a route the first time it is served.

    ``expire`` waits out a request's remaining time before its deadline;
    ``request_ids`` names each reserved request, unique within the meter.
    Every measurement and settle runs as work the meter tracks, apart from the
    request it serves, so a client leaving cancels neither; ``idle`` waits for
    it all to end.
    """

    def __init__(
        self,
        gate_config: GateConfig,
        authority: TokensClient,
        http: httpx.AsyncClient,
        *,
        purchase: PurchasePointer = PurchasePointer(),
        verification: VerificationHook = admit_all,
        expire: Expire = asyncio.sleep,
        request_ids: Callable[[], str] = lambda: f"req_{uuid.uuid4().hex}",
    ) -> None:
        self._gate_config = gate_config
        self._authority = authority
        self._http = http
        self._purchase = purchase
        self._verification = verification
        self._expire = expire
        self._request_ids = request_ids
        self._routes: dict[str, ServedRoute] = {}
        self._gates: dict[tuple[str, str], TokenGate] = {}
        self._work: set[asyncio.Task[Any]] = set()
        self._idle = asyncio.Event()
        self._idle.set()

    @property
    def settle_margin(self) -> float:
        """The longest a settle and its retries can take: the time a deadline keeps before a hold lapses."""
        return self._gate_config.settle_budget_seconds

    @property
    def served_models(self) -> list[str]:
        return sorted(self._routes)

    def set_routes(self, routes: dict[str, ServedRoute]) -> None:
        for route in routes.values():
            key = (route.route_id, route.served_model_name)
            if key not in self._gates:
                gate = TokenGate(
                    dataclasses.replace(
                        self._gate_config,
                        scope_service=route.served_model_name,
                        scope_resource_id=route.route_id,
                        purchase=PurchasePointer(
                            service_name=route.served_model_name,
                            storefront_url=self._purchase.storefront_url,
                            registry_url=self._purchase.registry_url,
                        ),
                    ),
                    self._authority,
                )
                gate.start()
                self._gates[key] = gate
        self._routes = dict(routes)

    async def idle(self) -> None:
        """Wait until no measurement or settle the meter started is running."""
        while self._work:
            self._idle.clear()
            await self._idle.wait()

    async def aclose(self) -> None:
        """Wait for every settle in progress, then close the gates; the clients are their owner's to close."""
        await self.idle()
        for gate in self._gates.values():
            await gate.aclose()

    def _track(self, work: Awaitable[_T]) -> asyncio.Task[_T]:
        task = asyncio.ensure_future(work)
        self._work.add(task)
        task.add_done_callback(self._untrack)
        return task

    def _untrack(self, task: asyncio.Task[Any]) -> None:
        self._work.discard(task)
        if not self._work:
            self._idle.set()

    # -- the request path ---------------------------------------------

    async def serve(self, endpoint: Endpoint, path: str, request: Request) -> Response:
        body = await request.body()
        try:
            parsed = parse_request(endpoint, body)
        except InvalidRequest as error:
            return _invalid(error)
        route = self._routes.get(parsed.model)
        if route is None:
            return JSONResponse({"error": MODEL_NOT_FOUND}, status_code=404)
        try:
            bound = preflight_bound(
                parsed, context_length=route.context_length, max_completion_tokens=route.max_completion_tokens,
            )
        except InvalidRequest as error:
            return _invalid(error)
        gate = self._gates[(route.route_id, route.served_model_name)]
        verified = await gate.verify(request.headers.get("authorization"))
        if isinstance(verified, GateDecision):
            return _decision(verified)
        refusal = await self._verification(verified.accepted_terms, verified.terms_digest)
        if refusal is not None:
            return JSONResponse({"error": refusal.error}, status_code=refusal.status)
        # Raw pairs: a header's bytes need not be text any encoding reads.
        headers = [(name, value) for name, value in request.headers.raw if name in _FORWARDED_REQUEST_HEADERS]
        if route.upstream_credential is not None:
            headers.append((b"authorization", f"Bearer {route.upstream_credential}".encode()))
        upstream = self._http.build_request(
            "POST",
            route.upstream_base_url + path,
            content=forwarded_body(parsed, continuous_usage=route.continuous_usage),
            headers=headers,
        )
        relay = _Relay(
            EventStream(
                relay_usage_chunk=parsed.usage_asked,
                relay_chunk_usage=parsed.continuous_usage_asked,
                choices_per_prompt=parsed.choices_per_prompt,
            ),
            continuous_usage=route.continuous_usage,
        )
        request_id = self._request_ids()
        loop = asyncio.get_running_loop()
        # Taken before the reserve is sent, so the deadline falls no later
        # than the authority's.
        sent = loop.time()
        reservation = await gate.reserve(verified, request_id, bound)
        if isinstance(reservation, GateDecision):
            return _decision(reservation)
        if reservation.hold_seconds <= self.settle_margin:
            # Nothing is served, so nothing is reported: the hold lapses.
            gate.release(request_id)
            return JSONResponse({"error": HOLD_TOO_SHORT}, status_code=503)
        deadline = sent + reservation.hold_seconds - self.settle_margin
        settle = _Settle(lambda usage: self._track(gate.settle(request_id, usage)))
        if not parsed.stream:
            return await self._forwarding(settle.ensured(self._unstreamed(upstream, deadline, settle)))
        return await self._forwarding(settle.ensured(self._streamed(upstream, deadline, relay, settle)))

    async def _unstreamed(self, upstream: httpx.Request, deadline: float, settle: _Settle) -> Response:
        async def exchange() -> tuple[httpx.Response, bytes]:
            response = await self._http.send(upstream, stream=True)
            try:
                return response, await response.aread()
            finally:
                await response.aclose()

        try:
            answered = await self._within(exchange(), deadline)
        except httpx.HTTPError:
            await asyncio.shield(settle(failed()))
            return JSONResponse({"error": UPSTREAM_UNAVAILABLE}, status_code=502)
        if answered is None:
            await asyncio.shield(settle(unmeasured()))
            return JSONResponse({"error": UPSTREAM_TIMEOUT}, status_code=504)
        response, content = answered
        await asyncio.shield(settle(unstreamed_usage(response.is_success, usage_from_body(content))))
        return _relayed(content, response)

    async def _streamed(
        self, upstream: httpx.Request, deadline: float, relay: _Relay, settle: _Settle,
    ) -> Response:
        try:
            response = await self._within(self._http.send(upstream, stream=True), deadline)
        except httpx.HTTPError:
            await asyncio.shield(settle(failed()))
            return JSONResponse({"error": UPSTREAM_UNAVAILABLE}, status_code=502)
        if response is None:
            # No answer began, so nothing was relayed or read.
            await asyncio.shield(settle(unmeasured()))
            return JSONResponse({"error": UPSTREAM_TIMEOUT}, status_code=504)
        if not response.is_success:
            try:
                content = await self._within(response.aread(), deadline) or b""
            except httpx.HTTPError:
                content = b""
            finally:
                await response.aclose()
            await asyncio.shield(settle(failed()))
            return _relayed(content, response)

        async def measure_and_settle() -> None:
            end = await relay.read(response, self._remaining(deadline), self._expire)
            await settle(streamed_usage(relay.events, end))

        self._track(settle.ensured(measure_and_settle()))
        return _RelayedStream(relay, response.status_code, _relayed_headers(response.headers))

    def _remaining(self, deadline: float) -> float:
        return max(deadline - asyncio.get_running_loop().time(), 0.0)

    async def _forwarding(self, forward: Awaitable[Response]) -> Response:
        """``forward``'s answer, run as tracked work, so a reserved request is settled whatever becomes of its client.

        Where the request is cancelled first, its answer is never sent: a
        stream it began is relayed to no one, as a client that left.
        """
        work = self._track(forward)
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            work.add_done_callback(_abandoned)
            raise

    async def _within(self, work: Awaitable[_T], deadline: float) -> _T | None:
        """``work``'s result, or ``None`` once the deadline passes first, ``work`` then cancelled."""
        running = asyncio.ensure_future(work)
        expiry = asyncio.ensure_future(self._expire(self._remaining(deadline)))
        try:
            await asyncio.wait({running, expiry}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            expiry.cancel()
            if not running.done():
                running.cancel()
                await asyncio.wait({running})
        return None if running.cancelled() else running.result()


class _Settle:
    """One reserved request's settle: called with its usage, once."""

    def __init__(self, send: Callable[[dict[str, Any]], Awaitable[Any]]) -> None:
        self._send = send
        self._sent = False

    def __call__(self, usage: dict[str, Any]) -> Awaitable[Any]:
        self._sent = True
        return self._send(usage)

    async def ensured(self, work: Awaitable[_T]) -> _T:
        """``work``'s result; an error raised before it settled settles the request ``failed``, then propagates."""
        try:
            return await work
        except Exception:
            if not self._sent:
                await self(failed())
            raise


class _Relay:
    """One streamed response's events, read from the model server and queued for its client.

    The read runs apart from the client, so a client leaving stops only the
    relaying: on a route reporting usage on every chunk the read stops there, at
    the usage reported; on another the stream is read to its end, the
    one measurement such a server gives. The queue is unbounded, so a slow
    client never slows the read, and nothing is queued once the client left.
    """

    def __init__(self, events: EventStream, *, continuous_usage: bool) -> None:
        self.events = events
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.gone = False
        self._continuous_usage = continuous_usage
        self._reading: asyncio.Task[None] | None = None

    async def read(self, response: httpx.Response, remaining: float, expire: Expire) -> StreamEnd:
        """Read ``response`` until it ends, its client leaves a route reporting usage on every chunk, or ``remaining`` passes.

        A transport failure is the stream broken off, an end like any other;
        any other error is the meter's own, and is raised.
        """
        self._reading = asyncio.ensure_future(self._relay(response))
        if self.gone and self._continuous_usage:
            self._reading.cancel()
        expiry = asyncio.ensure_future(expire(remaining))
        try:
            await asyncio.wait({self._reading, expiry}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            expiry.cancel()
            if not self._reading.done():
                self._reading.cancel()
                await asyncio.wait({self._reading})
            # Before the close, so the client's answer ends whatever the close raises.
            self.queue.put_nowait(None)
            await response.aclose()
        cut = self._reading.cancelled()
        error = None if cut else self._reading.exception()
        if error is not None and not isinstance(error, httpx.HTTPError):
            raise error
        return StreamEnd(ended=not cut and error is None, client_left=self.gone)

    async def _relay(self, response: httpx.Response) -> None:
        async for data in response.aiter_bytes():
            self._queue(self.events.feed(data))
        self._queue(self.events.finish())

    def _queue(self, data: bytes) -> None:
        if data and not self.gone:
            self.queue.put_nowait(data)

    def client_left(self) -> None:
        if self.gone:
            return
        self.gone = True
        self.queue.put_nowait(None)
        if self._continuous_usage and self._reading is not None and not self._reading.done():
            # Closing the upstream stops the generation no one will read.
            self._reading.cancel()


class _RelayedStream(Response):
    """A streamed answer sent as its events are read, which notices its client leaving.

    It listens for the client's disconnect beside sending, so a client that
    leaves between two events is noticed at once rather than at the next send.
    """

    def __init__(self, relay: _Relay, status_code: int, headers: Iterable[tuple[bytes, bytes]]) -> None:
        super().__init__(status_code=status_code)
        self.raw_headers = list(headers)
        self.relay = relay

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
        listener = asyncio.ensure_future(self._listen(receive))
        finished = False
        try:
            while (chunk := await self.relay.queue.get()) is not None:
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
            finished = True
        finally:
            listener.cancel()
            if not finished:
                self.relay.client_left()

    async def _listen(self, receive: Any) -> None:
        while (await receive())["type"] != "http.disconnect":
            pass
        self.relay.client_left()


def _abandoned(work: asyncio.Task[Response]) -> None:
    if not work.cancelled() and work.exception() is None and isinstance(answer := work.result(), _RelayedStream):
        answer.relay.client_left()


def _relayed(content: bytes, response: httpx.Response) -> Response:
    """``response``'s answer, its body read whole as ``content``."""
    relayed = Response(content, status_code=response.status_code)
    relayed.raw_headers = [*relayed.raw_headers, *_relayed_headers(response.headers)]
    return relayed


def _relayed_headers(headers: httpx.Headers) -> list[tuple[bytes, bytes]]:
    # Raw pairs, so a repeated header such as set-cookie is relayed as sent.
    return [
        (name, value) for name, value in headers.raw if name.decode("latin-1").lower() not in _DROPPED_RESPONSE_HEADERS
    ]


def _invalid(error: InvalidRequest) -> Response:
    return JSONResponse({"error": INVALID_REQUEST, "detail": str(error)}, status_code=400)


def _decision(decision: GateDecision) -> Response:
    return JSONResponse(decision.body or {}, status_code=decision.status)
