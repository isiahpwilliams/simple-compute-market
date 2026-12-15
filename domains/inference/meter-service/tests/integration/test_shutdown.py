"""A meter told to stop while it reads a stream charges it before stopping: one its client stays for, and one its client left.

Application integration: the meter composed by its own ``create_app`` and served
by ``uvicorn`` on a loopback port, as its image's command serves it, against the
real inference service in process. Stopping is the server's to do, so it is
proven over a real connection and by a real ``SIGTERM``; the model server holds
the stream, and the way to the authority the settle, until the test releases each.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from types import FrameType
from typing import Any

import httpx
import pytest
import uvicorn

from tests.integration.authority import WatchedAuthority, balance, issue, load_authority, register_route, unload_authority
from tests.integration.meter import (
    DONE,
    WAIT_SECONDS,
    ModelServer,
    ModelServers,
    SteppedStream,
    asked,
    bounded,
    delta,
    meter,
    usage_chunk,
)
from tests.market import STUB_MODEL, STUB_ROUTE, STUB_UPSTREAM, route_document

STUB = {"service": STUB_MODEL, "resource_id": STUB_ROUTE}


class HeldSettles(httpx.AsyncBaseTransport):
    """The authority, reached by a settle only once the test releases it."""

    def __init__(self, authority: WatchedAuthority) -> None:
        self._authority = authority
        self.arrived = asyncio.Event()
        self.released = asyncio.Event()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/settle"):
            self.arrived.set()
            await self.released.wait()
        return await self._authority.handle_async_request(request)


class ServedMeter(uvicorn.Server):
    """The meter's server, stopped by ``SIGTERM``, which signals each step of its stop.

    Uvicorn's own main loop reads ``should_exit`` every tenth of a second; this
    one waits on an event the signal's handler sets instead, so a stop begins at
    once. Its shutdown is uvicorn's own, which polls for the connections to end.
    """

    def __init__(self, app: Any) -> None:
        super().__init__(uvicorn.Config(self._observed(app), log_level="warning"))
        self.serving = asyncio.Event()
        #: Set once the meter has stopped answering a request, its client answered whole or gone.
        self.answered = asyncio.Event()
        #: Set once the server, told to stop, has begun to.
        self.stopping = asyncio.Event()
        #: Set once every connection has ended and the meter itself is asked to shut down.
        self.closing = asyncio.Event()
        self._told = asyncio.Event()

    def _observed(self, app: Any) -> Any:
        async def observed(scope: Any, receive: Any, send: Any) -> None:
            async def received() -> Any:
                message = await receive()
                if message["type"] == "lifespan.shutdown":
                    self.closing.set()
                return message

            await app(scope, received, send)
            if scope["type"] == "http":
                self.answered.set()

        return observed

    async def main_loop(self) -> None:
        # Writes the date every answer carries, as uvicorn's own loop does on its first tick.
        await self.on_tick(0)
        self.serving.set()
        await self._told.wait()

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        super().handle_exit(sig, frame)
        self._told.set()

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self.stopping.set()
        await super().shutdown(sockets)


@contextlib.asynccontextmanager
async def served(app: Any) -> AsyncIterator[tuple[ServedMeter, asyncio.Task[None], str]]:
    """``app`` served in this event loop, with the task that ends as the server stops, and its base URL."""
    # Uvicorn raises the signal it was stopped by again once it has stopped,
    # for the handler it replaced: here one that leaves the tests running.
    previous = signal.signal(signal.SIGTERM, lambda *_: None)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    server = ServedMeter(app)
    running = asyncio.ensure_future(server.serve(sockets=[sock]))
    # A server that stops without asking the meter to ends the wait for that too, so its test fails at once.
    running.add_done_callback(lambda _: server.closing.set())
    try:
        await bounded(server.serving.wait())
        yield server, running, f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        if not running.done():
            # A failed test may hold a request the server would wait for.
            server.force_exit = True
            server.handle_exit(signal.SIGTERM, None)
            await bounded(running)
        sock.close()
        signal.signal(signal.SIGTERM, previous)


@pytest.fixture
async def authority(tmp_path: Path, monkeypatch):
    try:
        app = load_authority(tmp_path, monkeypatch)
        await register_route(app, STUB_ROUTE, route_document(STUB_MODEL))
        yield app
    finally:
        unload_authority()


async def test_a_meter_told_to_stop_finishes_its_stream_and_settles_it_before_stopping(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    stream = SteppedStream([delta("one"), delta("two"), delta("three"), usage_chunk(), DONE])
    watched = WatchedAuthority(authority)
    settles = HeldSettles(watched)
    service = meter(
        tmp_path, settles, ModelServers({"stub-model.test": ModelServer(stream)}),
        routes=[{"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM}],
    )

    try:
        async with served(service) as (server, running, base_url):
            await bounded(service.loaded.wait())
            async with httpx.AsyncClient(base_url=base_url, timeout=WAIT_SECONDS) as buyer:
                request = asked(issued.secret, STUB_MODEL, stream=True)
                async with buyer.stream("POST", "/v1/chat/completions", **request) as response:
                    assert response.status_code == 200
                    received = response.aiter_raw()
                    stream.release()
                    first = await anext(received)

                    signal.raise_signal(signal.SIGTERM)
                    await bounded(server.stopping.wait())
                    assert not running.done()

                    stream.release_all()
                    rest = b"".join([part async for part in received])
            assert first + rest == delta("one") + delta("two") + delta("three") + DONE

            # The stream has ended and the meter is asked to shut down, its settle still unanswered.
            await bounded(settles.arrived.wait())
            await bounded(server.closing.wait())
            assert watched.settled == []
            assert not running.done()

            settles.released.set()
            await bounded(asyncio.shield(running))
            # Read as the server stops, with nothing else awaited: a settle still on its way is not here yet.
            assert [usage["outcome"] for usage in watched.settled] == ["completed"]
    finally:
        # A failed test leaves neither the stream nor its settle in progress.
        stream.release_all()
        settles.released.set()
        await bounded(service.meter.idle())

    assert await balance(authority, issued, **STUB) == 97


async def test_a_meter_told_to_stop_reads_a_departed_clients_stream_to_its_end_and_settles_it_before_stopping(
    authority, tmp_path: Path,
):
    """On a route without ``continuous_usage``, whose abandoned stream is read to its end.

    No connection and no call to the authority is open as the meter stops, so
    only its own wait for its work holds it.
    """
    issued = await issue(authority, quantity=100, **STUB)
    stream = SteppedStream([delta("one"), delta("two"), delta("three"), usage_chunk(), DONE])
    watched = WatchedAuthority(authority)
    service = meter(
        tmp_path, watched, ModelServers({"stub-model.test": ModelServer(stream)}),
        routes=[{"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM}],
    )

    try:
        async with served(service) as (server, running, base_url):
            await bounded(service.loaded.wait())
            async with httpx.AsyncClient(base_url=base_url, timeout=WAIT_SECONDS) as buyer:
                request = asked(issued.secret, STUB_MODEL, stream=True)
                async with buyer.stream("POST", "/v1/chat/completions", **request) as response:
                    assert response.status_code == 200
                    stream.release()
                    assert await anext(response.aiter_raw()) == delta("one")
            # The stream is still held, so the meter stops answering only because its client left.
            await bounded(server.answered.wait())

            signal.raise_signal(signal.SIGTERM)
            await bounded(server.closing.wait())
            assert watched.settled == []
            assert not running.done()

            stream.release_all()
            await bounded(asyncio.shield(running))
            # Read as the server stops, with nothing else awaited: a settle still on its way is not here yet.
            assert [usage["outcome"] for usage in watched.settled] == ["cancelled"]
    finally:
        # A failed test leaves neither the stream nor its settle in progress.
        stream.release_all()
        await bounded(service.meter.idle())

    # The whole stream's usage, as a client that stayed is charged.
    assert await balance(authority, issued, **STUB) == 97
