"""The meter's time control, and its gates signing at the time it sets.

Application integration: the meter composed by its own ``create_app`` or
``configured_app`` and started through its lifespan, its control driven
through the lane doubles' typed ``ControlClient``, a completion through httpx.
The inference service is the real one in the same process, so it reads the
source the control sets; the instant is years from the wall clock, so a gate
signing by the wall clock would be refused for its skew.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import injected_time
import pytest
from injected_time import InjectedTime, InvalidTimeSource, WallTime
from lane_double_controls import ControlClient, ControlError, TimeView

from inference_meter_service.main import MeterService, configured_app, create_app
from inference_meter_service.time_control import STATUS_PATH, TIME_PATH
from tests.integration.authority import WatchedAuthority, balance, issue, load_authority, register_route, unload_authority
from tests.integration.meter import ModelServer, ModelServers, Periods, asked, meter
from tests.market import AUTHORITY, AUTHORITY_URL, STUB_MODEL, STUB_ROUTE, STUB_UPSTREAM, credential_file, meter_settings, route_document

T = 2_000_000_000
HOUR = 3_600
# A public test value, never for a public network.
CONTROL_TOKEN = "inference-meter-suite-control-token"
STUB = {"service": STUB_MODEL, "resource_id": STUB_ROUTE}


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    """The process's source, injected at ``T``: the gates sign by the installed source."""
    before = injected_time.installed()
    held = injected_time.install(InjectedTime(start=T))
    assert isinstance(held, InjectedTime)
    yield held
    injected_time.install(before)


@pytest.fixture
def wall() -> Iterator[WallTime]:
    before = injected_time.installed()
    held = injected_time.install(WallTime())
    assert isinstance(held, WallTime)
    yield held
    injected_time.install(before)


@pytest.fixture
async def authority(tmp_path: Path, monkeypatch):
    app = load_authority(tmp_path, monkeypatch)
    try:
        await register_route(app, STUB_ROUTE, route_document(STUB_MODEL))
        yield app
    finally:
        unload_authority()


def _unread(directory: Path, **time: str) -> MeterService:
    """A meter whose authority never answers its route read, so it never becomes ready."""

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return create_app(
        meter_settings(directory, time=time), authority_transport=httpx.MockTransport(unreachable), pause=Periods(),
    )


class Served:
    """A started meter: its HTTP client, and its control over the same transport."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http
        self._loop = asyncio.get_running_loop()

    def _forward(self, request: httpx.Request) -> httpx.Response:
        answer = asyncio.run_coroutine_threadsafe(
            self.http.request(request.method, str(request.url), headers=request.headers, content=request.content),
            self._loop,
        ).result(5)
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

    async def control(self, call: str, *args: object, token: str = CONTROL_TOKEN) -> TimeView:
        """One call of the typed control client, which is synchronous, off the loop."""

        def run() -> TimeView:
            with ControlClient("http://meter.test", token=token, transport=httpx.MockTransport(self._forward)) as client:
                answer = getattr(client, call)(*args)
                return answer.time if call == "status" else answer

        return await asyncio.to_thread(run)


@contextlib.asynccontextmanager
async def _started(service: MeterService, *, loaded: bool) -> AsyncIterator[Served]:
    inbox: asyncio.Queue[dict] = asyncio.Queue()
    outbox: asyncio.Queue[dict] = asyncio.Queue()
    lifespan = asyncio.ensure_future(service({"type": "lifespan"}, inbox.get, outbox.put))
    await inbox.put({"type": "lifespan.startup"})
    assert (await outbox.get())["type"] == "lifespan.startup.complete"
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service), base_url="http://meter.test") as http:
            await asyncio.wait_for((service.loaded if loaded else service.refused).wait(), 5)
            yield Served(http)
    finally:
        await inbox.put({"type": "lifespan.shutdown"})
        assert (await outbox.get())["type"] == "lifespan.shutdown.complete"
        await lifespan


@contextlib.asynccontextmanager
async def _unstarted(service: MeterService) -> AsyncIterator[Served]:
    """``service`` served without its lifespan, so it never reads its routes or calls its authority."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service), base_url="http://meter.test") as http:
        yield Served(http)


async def test_the_meter_s_time_is_set_before_it_has_read_its_routes(source: InjectedTime, tmp_path: Path):
    async with _started(_unread(tmp_path, control_token=CONTROL_TOKEN), loaded=False) as served:
        health = await served.http.get("/health")
        assert await served.control("status") == TimeView(source="injected", now=T)

        assert await served.control("set_time", T + HOUR) == TimeView(source="injected", now=T + HOUR)

        assert await served.control("status") == TimeView(source="injected", now=T + HOUR)
    assert health.status_code == 503
    assert "the authority's routes cannot be read" in health.json()["reason"]
    assert source.now() == T + HOUR


@pytest.mark.parametrize(("now", "expected"), [
    (T - 1, (409, "time_moves_forward")),
    (True, (422, "invalid_time")),
])
async def test_a_refused_setting_changes_nothing(
    source: InjectedTime, tmp_path: Path, now: int, expected: tuple[int, str],
):
    async with _started(_unread(tmp_path, control_token=CONTROL_TOKEN), loaded=False) as served:
        with pytest.raises(ControlError) as refused:
            await served.control("set_time", now)

    assert (refused.value.status, refused.value.code) == expected
    assert source.now() == T


@pytest.mark.parametrize(("method", "path"), [("GET", STATUS_PATH), ("POST", TIME_PATH)])
@pytest.mark.parametrize("headers", [
    pytest.param({}, id="missing-header"),
    pytest.param({"Authorization": f"Basic {CONTROL_TOKEN}"}, id="wrong-scheme"),
    pytest.param({"Authorization": "Bearer not-the-control-token"}, id="another-token"),
])
async def test_a_control_call_carrying_another_token_is_refused(
    source: InjectedTime, tmp_path: Path, method: str, path: str, headers: dict[str, str],
):
    # A rejection-path test: the typed client always sends its bearer token,
    # so the header it cannot write is sent here, and only the status read.
    body = {"json": {"now": T + HOUR}} if method == "POST" else {}
    async with _started(_unread(tmp_path, control_token=CONTROL_TOKEN), loaded=False) as served:
        response = await served.http.request(method, path, headers=headers, **body)

    assert response.status_code == 401
    assert source.now() == T


async def test_a_request_is_metered_at_the_instant_the_control_set(
    authority, source: InjectedTime, tmp_path: Path,
):
    issued = await issue(authority, quantity=100, **STUB)
    server = ModelServer()
    service = meter(
        tmp_path, WatchedAuthority(authority), ModelServers({"stub-model.test": server}),
        routes=[{"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM}],
        time={"control_token": CONTROL_TOKEN},
    )

    async with _started(service, loaded=True) as served:
        # The control is not metered: it reaches neither the gates nor the model server.
        await served.control("set_time", T + HOUR)
        response = await served.http.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert response.status_code == 200
    assert len(server.received) == 1
    assert await balance(authority, issued, **STUB) == 97


async def test_a_wall_time_meter_serves_no_control(authority, wall: WallTime, tmp_path: Path):
    server = ModelServer()
    service = meter(
        tmp_path, WatchedAuthority(authority), ModelServers({"stub-model.test": server}),
        routes=[{"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM}],
    )

    async with _started(service, loaded=True) as served:
        with pytest.raises(ControlError) as refused:
            await served.control("set_time", T)

    # The meter, not a control, answered: it serves no such path.
    assert (refused.value.status, refused.value.code) == (404, "unexpected_response")
    assert server.received == []


def test_an_injected_meter_without_a_control_token_refuses_to_start(source: InjectedTime, tmp_path: Path):
    with pytest.raises(ValueError, match="time.control_token"):
        _unread(tmp_path)


def _configured(directory: Path, monkeypatch: pytest.MonkeyPatch, time: str = "") -> None:
    """A configuration directory for one route, as a deployment mounts it, ``time`` its time section."""
    (directory / "config.yml").write_text(
        f"routes:\n  - route_id: {STUB_ROUTE}\n    upstream_base_url: {STUB_UPSTREAM}\n"
        f"authority:\n  service_url: {AUTHORITY_URL}\n"
        f"  identity_credential_file: {credential_file(directory)}\n"
        f"  principals:\n    - scheme: {AUTHORITY.identity.scheme.value}\n"
        f"      identifier: {AUTHORITY.identity.identifier}\n"
        + time
    )
    monkeypatch.setenv("CONFIG_DIRECTORY", str(directory))
    monkeypatch.delenv("ACTIVE_PROFILES", raising=False)


async def test_the_configured_meter_installs_and_announces_injected_time(
    source: InjectedTime, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
):
    _configured(tmp_path, monkeypatch, f"time:\n  source: injected\n  control_token: {CONTROL_TOKEN}\n")

    with caplog.at_level(logging.INFO, logger="inference_meter_service.main"):
        service = configured_app()

    installed = injected_time.installed()
    assert isinstance(installed, InjectedTime) and installed is not source
    assert [record.getMessage() for record in caplog.records] == [
        f"time.source is injected: the meter holds {installed.now()} until its time control sets it"]
    # Not started, so its routes are unread: the control answers all the same.
    async with _unstarted(service) as served:
        assert await served.control("status") == TimeView(source="injected", now=installed.now())


async def test_the_configured_meter_on_wall_time_serves_no_time_control(
    source: InjectedTime, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
):
    _configured(tmp_path, monkeypatch)

    with caplog.at_level(logging.INFO, logger="inference_meter_service.main"):
        service = configured_app()

    assert isinstance(injected_time.installed(), WallTime)
    assert caplog.records == []
    # Not started, so its routes are unread: a control path is answered as any other, not ready.
    async with _unstarted(service) as served:
        with pytest.raises(ControlError) as refused:
            await served.control("set_time", T)
    assert refused.value.status == 503


def test_a_misspelled_time_source_refuses_the_start_naming_the_setting(
    source: InjectedTime, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    _configured(tmp_path, monkeypatch, "time:\n  source: injectd\n")

    with pytest.raises(InvalidTimeSource) as refused:
        configured_app()

    assert str(refused.value) == "time.source is \"wall\" or \"injected\", not 'injectd'"
    assert injected_time.installed() is source
