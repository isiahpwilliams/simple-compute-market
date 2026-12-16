"""What the meter settles for each way a response ends, where it cuts one off, and a key changed while one runs.

Application integration: the meter composed by its own ``create_app`` and
started through its lifespan, against the real inference service in process
with metering composed, the model server stepping its events as the test
releases them. The meter's deadline is its ``expire`` seam, passed by the test,
so no test waits on time; each settle is read as the meter sent it, beside the
key's balance at the authority, or, for a key revoked or topped up mid-stream,
from the authority's own usage reports.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from tests.integration.authority import (
    WatchedAuthority,
    balance,
    issue,
    load_authority,
    register_route,
    revoke,
    top_up,
    unload_authority,
    usage_reports,
)
from tests.integration.meter import (
    bounded,
    DONE,
    USAGE,
    Deadline,
    Exchange,
    ModelServer,
    ModelServers,
    SteppedStream,
    asked,
    completion,
    delta,
    meter,
    payloads,
    running,
    text,
    usage_chunk,
)
from tests.market import STUB_MODEL, STUB_ROUTE, STUB_UPSTREAM, route_document

STUB = {"service": STUB_MODEL, "resource_id": STUB_ROUTE}
HOLD_SECONDS = 600
# The default settle budget: three attempts of ten seconds, a second apart.
SETTLE_MARGIN = 32
CHAT = {"model": STUB_MODEL, "messages": [{"role": "user", "content": "hello"}]}


def _route(*, continuous_usage: bool) -> list[dict]:
    return [{"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM, "continuous_usage": continuous_usage}]


async def _authority(tmp_path: Path, monkeypatch, hold_seconds: int):
    app = load_authority(tmp_path, monkeypatch, hold_seconds=hold_seconds)
    await register_route(app, STUB_ROUTE, route_document(STUB_MODEL))
    return app


@pytest.fixture
async def authority(tmp_path: Path, monkeypatch):
    try:
        yield await _authority(tmp_path, monkeypatch, HOLD_SECONDS)
    finally:
        unload_authority()


def _cumulative(completion_tokens: int) -> dict[str, int]:
    return {"prompt_tokens": 20, "completion_tokens": completion_tokens, "total_tokens": 20 + completion_tokens}


def _settled(**counts: int | str) -> dict:
    return {"prompt_tokens": 0, "completion_tokens": 0, "cached_prompt_tokens": 0, "image_units": 0, **counts}


class Streamed:
    """A meter on one route, the model server answering a stream of ``events``, and the authority watched."""

    def __init__(self, tmp_path: Path, authority, events: list[bytes], *, continuous_usage: bool) -> None:
        self.stream = SteppedStream(events)
        self.server = ModelServer(self.stream)
        self.watched = WatchedAuthority(authority)
        self.deadline = Deadline()
        self.service = meter(
            tmp_path, self.watched, ModelServers({"stub-model.test": self.server}),
            deadline=self.deadline, routes=_route(continuous_usage=continuous_usage),
        )

    async def ask(self, secret: str, **body) -> Exchange:
        exchange = Exchange(self.service, "/v1/chat/completions", {**CHAT, "stream": True, **body}, secret=secret)
        await bounded(self.server.reached.wait())
        return exchange


async def test_a_streamed_completion_is_relayed_as_asked_and_settled_from_its_usage(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    streamed = Streamed(
        tmp_path, authority, [delta("one"), delta("two"), usage_chunk(), DONE], continuous_usage=False,
    )

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release_all()
        assert await exchange.status() == 200
        relayed = await exchange.rest()
        await bounded(streamed.service.meter.idle())

    assert streamed.server.bodies[0]["stream_options"] == {"include_usage": True}
    assert relayed == delta("one") + delta("two") + DONE
    assert streamed.watched.settled == [_settled(prompt_tokens=1203, completion_tokens=311, outcome="completed")]
    assert await balance(authority, issued, **STUB) == 97


async def test_a_continuous_route_is_asked_for_usage_on_every_chunk_and_relays_none_unasked(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    streamed = Streamed(
        tmp_path, authority, [delta("one", _cumulative(1)), usage_chunk(_cumulative(1)), DONE], continuous_usage=True,
    )

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release_all()
        assert await exchange.status() == 200
        relayed = await exchange.rest()
        await bounded(streamed.service.meter.idle())

    assert streamed.server.bodies[0]["stream_options"] == {"include_usage": True, "continuous_usage_stats": True}
    assert payloads(relayed) == payloads(delta("one") + DONE)
    assert streamed.watched.settled == [_settled(prompt_tokens=20, completion_tokens=1, outcome="completed")]


async def test_a_client_leaving_a_continuous_route_closes_the_upstream_and_settles_the_last_usage(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    events = [delta("one", _cumulative(1)), delta("two", _cumulative(2)), delta("three", _cumulative(3)), DONE]
    streamed = Streamed(tmp_path, authority, events, continuous_usage=True)

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release(2)
        assert await exchange.status() == 200
        await exchange.part()
        await exchange.part()
        await exchange.leave()
        await bounded(streamed.service.meter.idle())

    assert (streamed.stream.closed, streamed.stream.sent) == (True, 2)
    assert streamed.watched.settled == [_settled(prompt_tokens=20, completion_tokens=2, outcome="cancelled")]


async def test_a_client_leaving_several_prompts_choices_is_charged_each_choice_and_each_prompt_once(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)

    def counted(prompt_tokens: int, completion_tokens: int) -> dict[str, int]:
        return {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}

    # Two prompts of two choices each: the first prompt's are 0 and 1.
    events = [
        text("a", counted(20, 1), index=0), text("b", counted(20, 2), index=1),
        text("c", counted(30, 3), index=2), text("d", counted(30, 4), index=3),
        text("e", counted(20, 5), index=0), DONE,
    ]
    streamed = Streamed(tmp_path, authority, events, continuous_usage=True)

    async with running(streamed.service):
        body = {"model": STUB_MODEL, "prompt": ["one", "two"], "n": 2, "stream": True, "max_tokens": 100}
        exchange = Exchange(streamed.service, "/v1/completions", body, secret=issued.secret)
        streamed.stream.release(5)
        assert await exchange.status() == 200
        for _ in range(5):
            await exchange.part()
        await exchange.leave()
        await bounded(streamed.service.meter.idle())

    assert (streamed.stream.closed, streamed.stream.sent) == (True, 5)
    assert streamed.watched.settled == [_settled(prompt_tokens=50, completion_tokens=14, outcome="cancelled")]


async def test_a_client_leaving_a_route_reporting_usage_at_the_end_is_read_to_its_end(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    streamed = Streamed(
        tmp_path, authority, [delta("one"), delta("two"), usage_chunk(), DONE], continuous_usage=False,
    )

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release()
        assert await exchange.status() == 200
        await exchange.part()
        await exchange.leave()
        streamed.stream.release_all()
        await bounded(streamed.service.meter.idle())

    assert streamed.stream.sent == 4
    assert streamed.watched.settled == [_settled(prompt_tokens=1203, completion_tokens=311, outcome="cancelled")]
    assert await balance(authority, issued, **STUB) == 97


async def test_a_key_revoked_mid_stream_is_charged_for_the_stream_and_refused_its_next_request(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    streamed = Streamed(
        tmp_path, authority, [delta("one"), delta("two"), usage_chunk(), DONE], continuous_usage=False,
    )

    async with running(streamed.service) as client:
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release()
        try:
            assert await exchange.status() == 200
            first = await exchange.part()
            await revoke(authority, issued)
        finally:
            streamed.stream.release_all()
        rest = await exchange.rest()
        await bounded(streamed.service.meter.idle())
        # Were the next request admitted, it would be answered rather than wait on the stream's steps.
        streamed.server.answer = lambda _: completion()
        after = await bounded(client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL)))

    assert (after.status_code, after.json()["error"]) == (403, "key_revoked")
    assert first + rest == delta("one") + delta("two") + DONE
    (report,) = await usage_reports(authority, issued)
    assert (report.record.outcome, report.record.prompt_tokens, report.record.completion_tokens) == (
        "completed", 1203, 311,
    )
    assert int(report.debited) == 3
    assert len(streamed.server.received) == 1


async def test_a_top_up_while_a_request_runs_admits_the_key_s_next_and_each_is_settled_once(
    authority, tmp_path: Path,
):
    # The route's context bounds a request stating no limit: 14 held of 17.
    issued = await issue(authority, quantity=17, **STUB)
    streamed = Streamed(tmp_path, authority, [delta("one"), usage_chunk(), DONE], continuous_usage=False)

    async with running(streamed.service) as client:
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release()
        try:
            assert await exchange.status() == 200
            await exchange.part()
            streamed.server.answer = lambda _: completion()
            refused = await bounded(client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL)))
            # With the 3 free, exactly the bound.
            await top_up(authority, issued, quantity=11, **STUB)
            admitted = await bounded(client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL)))
            settled_when_admitted = await usage_reports(authority, issued)
        finally:
            streamed.stream.release_all()
        await exchange.rest()
        await bounded(streamed.service.meter.idle())

    assert (refused.status_code, refused.json()["error"]) == (402, "insufficient_credits")
    assert (refused.json()["available"], refused.json()["required"]) == (3, 14)
    assert admitted.status_code == 200
    # The admitted request's own settle: the stream, still held, had none yet.
    assert len(settled_when_admitted) == 1
    reports = await usage_reports(authority, issued)
    assert len({report.record.request_id for report in reports}) == len(reports) == 2
    assert [int(report.debited) for report in reports] == [3, 3]
    assert len(streamed.server.received) == 2
    assert await balance(authority, issued, **STUB) == 17 + 11 - 3 - 3


async def test_a_stream_outliving_the_deadline_is_cut_off_at_its_last_usage_before_the_hold_lapses(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    events = [delta("one", _cumulative(1)), delta("two", _cumulative(2)), delta("three", _cumulative(3)), DONE]
    streamed = Streamed(tmp_path, authority, events, continuous_usage=True)

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release(2)
        assert await exchange.status() == 200
        relayed = [await exchange.part(), await exchange.part()]
        streamed.deadline.pass_()
        assert await exchange.part() == b""
        await bounded(streamed.service.meter.idle())

    assert payloads(b"".join(relayed)) == payloads(delta("one") + delta("two"))
    assert (streamed.stream.closed, streamed.stream.sent) == (True, 2)
    assert streamed.watched.settled == [_settled(prompt_tokens=20, completion_tokens=2, outcome="cancelled")]
    # Each wait ends by the reserve's instant plus the hold, less the settle's worst case.
    assert streamed.deadline.waits and all(wait <= HOLD_SECONDS - SETTLE_MARGIN for wait in streamed.deadline.waits)


async def test_a_stream_outliving_the_deadline_on_a_route_reporting_usage_at_the_end_settles_its_deltas(
    authority, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    events = [delta(f"token{index}") for index in range(40)] + [delta(""), usage_chunk(), DONE]
    streamed = Streamed(tmp_path, authority, events, continuous_usage=False)

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        # The forty content-bearing deltas, and one bearing no content.
        streamed.stream.release(41)
        assert await exchange.status() == 200
        relayed = [await exchange.part() for _ in range(41)]
        streamed.deadline.pass_()
        assert await exchange.part() == b""
        await bounded(streamed.service.meter.idle())

    assert len(relayed) == 41
    assert (streamed.stream.closed, streamed.stream.sent) == (True, 41)
    assert streamed.watched.settled == [_settled(completion_tokens=40, outcome="cancelled")]
    # 40 completion tokens: 0.06, and 1 per request, charged the ceiling, 2.
    assert await balance(authority, issued, **STUB) == 98


@pytest.mark.parametrize("stream", [False, True])
async def test_a_request_unanswered_at_the_deadline_is_504_and_settled_unmeasured(
    authority, tmp_path: Path, stream: bool,
):
    issued = await issue(authority, quantity=100, **STUB)
    never = ModelServer()

    closed = asyncio.Event()

    async def hang(_: httpx.Request) -> httpx.Response:
        # Never answered: the meter's deadline cuts the request off.
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()
        return completion()

    never.answer = hang
    watched = WatchedAuthority(authority)
    deadline = Deadline()
    service = meter(
        tmp_path, watched, ModelServers({"stub-model.test": never}), deadline=deadline, routes=_route(continuous_usage=False),
    )

    async with running(service):
        exchange = Exchange(service, "/v1/chat/completions", {**CHAT, "stream": stream}, secret=issued.secret)
        await bounded(never.reached.wait())
        deadline.pass_()
        status = await exchange.status()
        body = await exchange.rest()
        await bounded(service.meter.idle())

    assert (status, json.loads(body)) == (504, {"error": "upstream_timeout"})
    assert closed.is_set()
    assert watched.settled == [_settled(outcome="unmeasured")]
    assert await balance(authority, issued, **STUB) == 100


async def test_a_hold_leaving_no_time_to_settle_forwards_nothing_and_settles_nothing(tmp_path: Path, monkeypatch):
    try:
        authority = await _authority(tmp_path, monkeypatch, hold_seconds=SETTLE_MARGIN)
        issued = await issue(authority, quantity=100, **STUB)
        server = ModelServer()
        watched = WatchedAuthority(authority)

        async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": server}))) as client:
            response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

        assert (response.status_code, response.json()) == (503, {"error": "hold_too_short"})
        assert server.received == []
        assert any(path.endswith("/reserve") for path in watched.paths)
        assert watched.settled == []
    finally:
        unload_authority()


@pytest.mark.parametrize("stream", [False, True])
async def test_a_model_server_failing_settles_failed_and_charges_nothing(authority, tmp_path: Path, stream: bool):
    issued = await issue(authority, quantity=100, **STUB)
    server = ModelServer(lambda _: httpx.Response(503, json={"error": "overloaded"}))
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": server}))) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL, stream=stream))

    assert (response.status_code, response.json()) == (503, {"error": "overloaded"})
    assert watched.settled == [_settled(outcome="failed")]
    assert await balance(authority, issued, **STUB) == 100


@pytest.mark.parametrize("stream", [False, True])
async def test_a_model_server_unreachable_is_502_and_settled_failed(authority, tmp_path: Path, stream: bool):
    issued = await issue(authority, quantity=100, **STUB)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    watched = WatchedAuthority(authority)
    async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": ModelServer(refuse)}))) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL, stream=stream))

    assert (response.status_code, response.json()) == (502, {"error": "upstream_unavailable"})
    assert watched.settled == [_settled(outcome="failed")]
    assert await balance(authority, issued, **STUB) == 100


async def test_a_model_server_reporting_no_usage_settles_unmeasured_and_releases_the_hold(
    authority, tmp_path: Path,
):
    # The route's context bounds a request stating no limit: 14 held of 17.
    issued = await issue(authority, quantity=17, **STUB)
    server = ModelServer(lambda _: completion(usage=None))
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": server}))) as client:
        first = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))
        second = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert (first.status_code, second.status_code) == (200, 200)
    assert watched.settled == [_settled(outcome="unmeasured")] * 2
    assert await balance(authority, issued, **STUB) == 17


async def test_a_stream_reporting_no_usage_settles_unmeasured(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    streamed = Streamed(tmp_path, authority, [delta("one"), DONE], continuous_usage=False)

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release_all()
        assert await exchange.status() == 200
        await exchange.rest()
        await bounded(streamed.service.meter.idle())

    assert streamed.watched.settled == [_settled(outcome="unmeasured")]
    assert await balance(authority, issued, **STUB) == 100


async def test_a_stream_broken_mid_answer_settles_cancelled_from_its_deltas(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)

    async def broken() -> object:
        yield delta("one")
        yield delta("two")
        raise httpx.ReadError("connection reset")

    server = ModelServer(lambda _: httpx.Response(200, headers={"content-type": "text/event-stream"}, content=broken()))
    watched = WatchedAuthority(authority)
    service = meter(tmp_path, watched, ModelServers({"stub-model.test": server}), routes=_route(continuous_usage=False))

    async with running(service):
        exchange = Exchange(service, "/v1/chat/completions", {**CHAT, "stream": True}, secret=issued.secret)
        assert await exchange.status() == 200
        relayed = await exchange.rest()
        await bounded(service.meter.idle())

    assert relayed == delta("one") + delta("two")
    assert watched.settled == [_settled(completion_tokens=2, outcome="cancelled")]


@pytest.mark.parametrize(("stream", "continuous_usage"), [(False, False), (True, False), (True, True)])
async def test_a_request_whose_handling_ends_before_its_answer_is_still_settled(
    authority, tmp_path: Path, stream: bool, continuous_usage: bool,
):
    issued = await issue(authority, quantity=100, **STUB)
    answered = asyncio.Event()
    stepped = SteppedStream([delta("one"), usage_chunk(), DONE])

    async def held(request: httpx.Request) -> httpx.Response:
        await answered.wait()
        return stepped(request) if stream else completion()

    server = ModelServer(held)
    watched = WatchedAuthority(authority)
    service = meter(
        tmp_path, watched, ModelServers({"stub-model.test": server}), routes=_route(continuous_usage=continuous_usage),
    )

    async with running(service):
        exchange = Exchange(service, "/v1/chat/completions", {**CHAT, "stream": stream}, secret=issued.secret)
        await bounded(server.reached.wait())
        await exchange.cancel()
        answered.set()
        if not continuous_usage:
            stepped.release_all()
        await bounded(service.meter.idle())

    if continuous_usage:
        # A stream begun for no one on a route reporting cumulative usage is
        # closed before any of it is read, its events never released: no
        # token, and the request's rate. Were it read on, the meter would
        # wait on it, and never idle.
        assert stepped.sent == 0
        assert watched.settled == [_settled(outcome="cancelled")]
        assert await balance(authority, issued, **STUB) == 99
    else:
        # Otherwise it is read to its end, as for a client that left.
        outcome = "cancelled" if stream else "completed"
        assert watched.settled == [_settled(prompt_tokens=1203, completion_tokens=311, outcome=outcome)]
        assert await balance(authority, issued, **STUB) == 97


async def test_a_failed_stream_whose_body_breaks_is_relayed_empty_and_settled_failed(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)

    async def broken() -> object:
        yield b'{"error": "over'
        raise httpx.ReadError("connection reset")

    server = ModelServer(lambda _: httpx.Response(503, content=broken()))
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": server}))) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL, stream=True))

    assert (response.status_code, response.content) == (503, b"")
    assert watched.settled == [_settled(outcome="failed")]
    assert await balance(authority, issued, **STUB) == 100


@pytest.mark.parametrize("stream", [False, True])
async def test_an_unexpected_error_after_the_reserve_settles_failed_and_releases_the_hold(
    authority, tmp_path: Path, stream: bool,
):
    # The route's context bounds a request stating no limit: 14 held of 17.
    issued = await issue(authority, quantity=17, **STUB)

    def broken(_: httpx.Request) -> httpx.Response:
        raise RuntimeError("no transport failure")

    server = ModelServer(broken)
    watched = WatchedAuthority(authority)
    service = meter(tmp_path, watched, ModelServers({"stub-model.test": server}))

    async with running(service):
        # The error is the HTTP server's to answer, as 500.
        transport = httpx.ASGITransport(app=service, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://meter.test") as client:
            first = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL, stream=stream))
            settled = list(watched.settled)
            server.answer = lambda _: completion()
            second = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert (first.status_code, second.status_code) == (500, 200)
    assert settled == [_settled(outcome="failed")]


class _Unclosable(httpx.AsyncByteStream):
    """A streamed answer that never ends and whose closing fails."""

    async def __aiter__(self):
        yield delta("one")
        await asyncio.Event().wait()

    async def aclose(self) -> None:
        raise RuntimeError("the connection could not be closed")


async def test_a_stream_whose_closing_fails_ends_for_its_client_and_is_settled(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    server = ModelServer(
        lambda _: httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=_Unclosable()),
    )
    watched = WatchedAuthority(authority)
    deadline = Deadline()
    service = meter(tmp_path, watched, ModelServers({"stub-model.test": server}), deadline=deadline)

    async with running(service):
        exchange = Exchange(service, "/v1/chat/completions", {**CHAT, "stream": True}, secret=issued.secret)
        assert await exchange.status() == 200
        first = await exchange.part()
        deadline.pass_()
        ended = await exchange.part()
        await bounded(service.meter.idle())

    assert (first, ended) == (delta("one"), b"")
    assert watched.settled == [_settled(outcome="failed")]


async def test_an_unstreamed_answer_broken_while_it_is_read_is_502_and_settled_failed(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)

    async def broken() -> object:
        yield b'{"choices": ['
        raise httpx.ReadError("connection reset")

    server = ModelServer(lambda _: httpx.Response(200, content=broken()))
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, ModelServers({"stub-model.test": server}))) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert (response.status_code, response.json()) == (502, {"error": "upstream_unavailable"})
    assert watched.settled == [_settled(outcome="failed")]
    assert await balance(authority, issued, **STUB) == 100


async def test_a_stream_the_meter_cannot_read_ends_for_its_client_and_is_settled_failed(authority, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    # JSON nested past the parser's recursion limit, which raises no ValueError.
    unreadable = b"data: " + b"[" * 200_000 + b"\n\n"
    streamed = Streamed(tmp_path, authority, [delta("one"), unreadable, DONE], continuous_usage=False)

    async with running(streamed.service):
        exchange = await streamed.ask(issued.secret)
        streamed.stream.release_all()
        assert await exchange.status() == 200
        relayed = await exchange.rest()
        await bounded(streamed.service.meter.idle())

    assert relayed == delta("one")
    assert streamed.watched.settled == [_settled(outcome="failed")]
    assert await balance(authority, issued, **STUB) == 100
