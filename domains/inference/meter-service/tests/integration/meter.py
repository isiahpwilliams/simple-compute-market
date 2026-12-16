"""The meter composed for its tests, started through its lifespan, and the model servers it forwards to.

The model servers are scripted at their HTTP boundary, but for the running one
``tests/vllm`` gives the meter instead. The meter's deadline is
its ``expire`` seam, which here waits until the test passes it, so no test
waits on time. A stream is driven through the meter as an ASGI application,
each part of its answer read as it is sent, since an HTTP client over ASGI
collects a body before returning it.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx

from inference_meter_service.main import MeterService, create_app
from inference_meter_service.verification import VerificationHook, admit_all
from tests.market import meter_settings

# 1,203 prompt and 311 completion tokens: 1.068 at the test's price, and 1 per
# request, charged the ceiling, 3.
USAGE = {"prompt_tokens": 1203, "completion_tokens": 311, "total_tokens": 1514}

Answer = Callable[[httpx.Request], httpx.Response | Awaitable[httpx.Response]]
#: How long a test waits on the meter before failing rather than hanging.
WAIT_SECONDS = 5


async def bounded(awaitable: Awaitable[Any], seconds: float = WAIT_SECONDS) -> Any:
    """``awaitable``'s result, or a failure once ``seconds`` pass."""
    return await asyncio.wait_for(awaitable, seconds)


def completion(usage: dict[str, int] | None = USAGE) -> httpx.Response:
    body: dict[str, Any] = {"object": "chat.completion", "choices": [{"index": 0, "message": {"content": "hi"}}]}
    if usage is not None:
        body["usage"] = usage
    return httpx.Response(200, json=body)


class ModelServer:
    """One model server, answering every request with ``answer`` and keeping each that reached it."""

    def __init__(self, answer: Answer = lambda _: completion()) -> None:
        self.answer = answer
        self.received: list[httpx.Request] = []
        #: Set once any request has reached it.
        self.reached = asyncio.Event()

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.received]

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.received.append(request)
        self.reached.set()
        answered = self.answer(request)
        return await answered if inspect.isawaitable(answered) else answered


class ModelServers(httpx.AsyncBaseTransport):
    """The model servers by host, as the meter's upstream client reaches them."""

    def __init__(self, servers: dict[str, ModelServer]) -> None:
        self._servers = servers

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._servers[request.url.host].handle(request)


def event(payload: dict[str, Any] | str) -> bytes:
    data = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
    return f"data: {data}\n\n".encode()


def delta(content: str, usage: dict[str, int] | None = None) -> bytes:
    chunk: dict[str, Any] = {"object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {"content": content}}]}
    if usage is not None:
        chunk["usage"] = usage
    return event(chunk)


def text(content: str, usage: dict[str, int], *, index: int) -> bytes:
    """A completions stream's chunk of choice ``index``, its usage counting that choice alone."""
    return event({"object": "text_completion", "choices": [{"index": index, "text": content}], "usage": usage})


def usage_chunk(usage: dict[str, int] = USAGE) -> bytes:
    return event({"object": "chat.completion.chunk", "choices": [], "usage": usage})


DONE = event("[DONE]")


def payloads(stream: bytes) -> list[Any]:
    """Each event's data, decoded: a rewritten event is serialized anew, so it is compared as data."""
    events = [part.removeprefix(b"data: ") for part in stream.split(b"\n\n") if part]
    return [event.decode() if event == b"[DONE]" else json.loads(event) for event in events]


class SteppedStream:
    """A streamed answer whose events reach the meter only as the test releases them."""

    def __init__(self, events: list[bytes]) -> None:
        self._events = events
        self._steps: asyncio.Queue[None] = asyncio.Queue()
        self.sent = 0
        #: Whether the stream ended, read to its end or closed by its reader.
        self.closed = False

    def release(self, count: int = 1) -> None:
        for _ in range(count):
            self._steps.put_nowait(None)

    def release_all(self) -> None:
        self.release(len(self._events) - self.sent)

    async def _body(self) -> AsyncIterator[bytes]:
        try:
            for item in self._events:
                await self._steps.get()
                self.sent += 1
                yield item
        finally:
            self.closed = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=self._body())


class Deadline:
    """The meter's ``expire`` seam: each wait it is given lasts until the test passes the deadline."""

    def __init__(self) -> None:
        self.waits: list[float] = []
        self._passed = asyncio.Event()

    async def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)
        await self._passed.wait()

    def pass_(self) -> None:
        self._passed.set()


class Periods:
    """The service's ``pause`` seam: each period between route reads ends only as the test advances it."""

    def __init__(self) -> None:
        self.waited: list[float] = []
        self._ends: asyncio.Queue[None] = asyncio.Queue()

    async def __call__(self, seconds: float) -> None:
        self.waited.append(seconds)
        await self._ends.get()

    def advance(self, count: int = 1) -> None:
        for _ in range(count):
            self._ends.put_nowait(None)


def meter(
    directory: Path,
    authority: httpx.AsyncBaseTransport,
    servers: httpx.AsyncBaseTransport | None,
    *,
    deadline: Deadline | None = None,
    verification: VerificationHook = admit_all,
    **settings: Any,
) -> MeterService:
    """The meter as ``create_app`` composes it; its routes are read once, and again only through ``refresh_routes``.

    It forwards to ``servers``, or through its own client with none.
    """
    return create_app(
        meter_settings(directory, **settings),
        authority_transport=authority,
        # With no read timeout, as the meter's own client has none.
        upstream=None if servers is None else httpx.AsyncClient(transport=servers, timeout=None),
        verification=verification,
        expire=deadline or Deadline(),
        pause=Periods(),
    )


@contextlib.asynccontextmanager
async def running(service: MeterService, *, loaded: bool = True) -> AsyncIterator[httpx.AsyncClient]:
    """``service`` started through its lifespan, once its routes are read or, unless ``loaded``, refused."""
    inbox: asyncio.Queue[dict] = asyncio.Queue()
    outbox: asyncio.Queue[dict] = asyncio.Queue()
    lifespan = asyncio.ensure_future(service({"type": "lifespan"}, inbox.get, outbox.put))
    await inbox.put({"type": "lifespan.startup"})
    assert (await outbox.get())["type"] == "lifespan.startup.complete"
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service), base_url="http://meter.test") as client:
            await bounded((service.loaded if loaded else service.refused).wait())
            yield client
    finally:
        await inbox.put({"type": "lifespan.shutdown"})
        assert (await outbox.get())["type"] == "lifespan.shutdown.complete"
        await lifespan


def asked(secret: str, model: str, **body: Any) -> dict[str, Any]:
    """A chat completion request's arguments for an HTTP client, under the buyer's key."""
    return {
        "json": {"model": model, "messages": [{"role": "user", "content": "hello"}], **body},
        "headers": {"authorization": f"Bearer {secret}"},
    }


class Exchange:
    """One request to the meter as an ASGI application: its answer read part by part, its client able to leave.

    Each wait on the answer is bounded by ``seconds``.
    """

    def __init__(
        self, app: Any, path: str, body: dict[str, Any], *, secret: str, seconds: float = WAIT_SECONDS,
    ) -> None:
        self._seconds = seconds
        self._body = json.dumps(body).encode()
        self._requested = False
        self._left = asyncio.Event()
        self._parts: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
            "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
            "headers": [(b"content-type", b"application/json"), (b"authorization", f"Bearer {secret}".encode())],
            "client": ("127.0.0.1", 50000), "server": ("meter.test", 80),
        }
        self.served = asyncio.ensure_future(app(scope, self._receive, self._parts.put))

    async def _receive(self) -> dict[str, Any]:
        if not self._requested:
            self._requested = True
            return {"type": "http.request", "body": self._body, "more_body": False}
        await self._left.wait()
        return {"type": "http.disconnect"}

    async def status(self) -> int:
        start = await bounded(self._parts.get(), self._seconds)
        assert start["type"] == "http.response.start"
        return start["status"]

    async def part(self) -> bytes:
        """The next part of the body; empty once the answer has ended."""
        message = await bounded(self._parts.get(), self._seconds)
        return message["body"] if message.get("more_body") else message.get("body", b"")

    async def rest(self) -> bytes:
        """The body's remaining parts, to its end."""
        await bounded(asyncio.shield(self.served), self._seconds)
        parts = []
        while not self._parts.empty():
            parts.append((await self._parts.get()).get("body", b""))
        return b"".join(parts)

    async def cancel(self) -> None:
        """End the request's handling before it answers, as a server ending it would, with no disconnect."""
        self.served.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await bounded(self.served)

    async def leave(self) -> None:
        """Disconnect, and wait until the meter has stopped answering."""
        self._left.set()
        await bounded(asyncio.shield(self.served))
