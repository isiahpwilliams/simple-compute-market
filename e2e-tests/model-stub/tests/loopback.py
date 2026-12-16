"""Serve the stub's app on a loopback port.

A stream held or paused part-way has sent some of its answer, and httpx's
in-process transport collects a whole answer before returning any of it. So a
test that reads a stream as it arrives runs the app under uvicorn in a
background thread on ``127.0.0.1`` and points its clients at it, and steps the
stub's chunks with a ``Gate``.
"""

from __future__ import annotations

import asyncio
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import uvicorn


class _LoopbackServer(uvicorn.Server):
    """A uvicorn server that stops on an event rather than at its next poll.

    Uvicorn's own main loop reads ``should_exit`` every tenth of a second, so
    each stop would wait for a poll. This loop waits on an event the stopping
    thread sets on the server's own event loop instead.
    """

    def __init__(self, config: uvicorn.Config) -> None:
        super().__init__(config)
        self.running = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None

    async def main_loop(self) -> None:
        self._stop = asyncio.Event()
        self._loop = asyncio.get_running_loop()
        self.running.set()
        await self.on_tick(0)
        if not self.should_exit:
            await self._stop.wait()

    def stop(self) -> None:
        # ``should_exit`` first: a main loop that has not yet made its event
        # reads it before waiting, and one that has is woken through its loop.
        self.should_exit = True
        if self._loop is not None and self._stop is not None:
            self._loop.call_soon_threadsafe(self._stop.set)


@contextmanager
def serving(app: Any, *, startup_timeout: float = 10.0) -> Iterator[str]:
    """Run ``app`` until the block exits; yields its base URL."""

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = _LoopbackServer(uvicorn.Config(app, lifespan="off", log_level="critical"))

    def run() -> None:
        try:
            server.run(sockets=[sock])
        finally:
            # A server that failed to start ends here, and wakes the wait below.
            server.running.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    if not server.running.wait(startup_timeout) or not server.started:
        server.stop()
        raise RuntimeError("loopback stub did not start")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.stop()
        thread.join(timeout=startup_timeout)
        sock.close()


class Gate:
    """The stub's pause between chunks, closed until the test opens it."""

    def __init__(self, bound: float) -> None:
        self._bound = bound
        self._opened = threading.Event()
        self.open = self._opened.set

    async def pause(self) -> None:
        # Off the stub's event loop, which still answers other requests meanwhile.
        assert await asyncio.to_thread(self._opened.wait, self._bound)
