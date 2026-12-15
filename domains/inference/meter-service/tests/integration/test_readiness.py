"""The meter's readiness and its route reads: not ready until its routes are first read, a refused table never retried.

Application integration: the meter's service started through its lifespan
and served over ASGI, its routes read through a scripted read, and each
period between reads ended by the test through the service's ``pause`` seam.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest
from arkhai_api_client import AuthorityError
from arkhai_api_gate import GateConfig, TokensClient

from inference_meter_service.config import AUTHORITY_LABEL
from inference_meter_service.main import MeterService
from inference_meter_service.meter import Meter
from inference_meter_service.routes import RoutesRefused, ServedRoute
from tests.integration.meter import Periods
from tests.market import AUTHORITY_URL, STUB_MODEL, STUB_ROUTE, STUB_UPSTREAM

RETRY_SECONDS = 5.0
REFRESH_SECONDS = 30.0
ROUTE = ServedRoute(
    route_id=STUB_ROUTE, served_model_name=STUB_MODEL, context_length=8192, max_completion_tokens=None,
    upstream_base_url=STUB_UPSTREAM, upstream_credential=None, continuous_usage=False,
)
REFUSED = RoutesRefused(f"routes {STUB_ROUTE} and twin-instruct-quota both serve {STUB_MODEL}")


class Reads:
    """The route reads, each answering the next of ``answers``: a table, or an error to raise."""

    def __init__(self, answers: list[Any]) -> None:
        self._answers = answers
        self.count = 0
        self.read = asyncio.Event()

    async def __call__(self) -> dict[str, ServedRoute]:
        self.count += 1
        self.read.set()
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _service(read: Callable[[], Awaitable[dict[str, Any]]], periods: Periods) -> MeterService:
    meter = Meter(
        GateConfig(service_url=AUTHORITY_URL, authority_label=AUTHORITY_LABEL),
        TokensClient(service_url=AUTHORITY_URL),
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500))),
    )
    return MeterService(
        meter, read, refresh_seconds=REFRESH_SECONDS, retry_seconds=RETRY_SECONDS, pause=periods,
    )


@contextlib.asynccontextmanager
async def _started(service: MeterService) -> AsyncIterator[httpx.AsyncClient]:
    inbox: asyncio.Queue[dict] = asyncio.Queue()
    outbox: asyncio.Queue[dict] = asyncio.Queue()
    lifespan = asyncio.ensure_future(service({"type": "lifespan"}, inbox.get, outbox.put))
    await inbox.put({"type": "lifespan.startup"})
    assert (await outbox.get())["type"] == "lifespan.startup.complete"
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=service), base_url="http://meter.test") as client:
            yield client
    finally:
        await inbox.put({"type": "lifespan.shutdown"})
        assert (await outbox.get())["type"] == "lifespan.shutdown.complete"
        await lifespan


async def test_two_configured_routes_serving_one_model_leave_the_meter_unready_for_good():
    reads, periods = Reads([REFUSED]), Periods()
    service = _service(reads, periods)

    async with _started(service) as client:
        await asyncio.wait_for(service.refused.wait(), 5)
        health = await client.get("/health")
        models = await client.get("/v1/models")

    assert (health.status_code, models.status_code) == (503, 503)
    assert f"both serve {STUB_MODEL}" in health.json()["reason"]
    # Not retried: no period was waited out before another read.
    assert (reads.count, periods.waited, service.ready) == (1, [], False)


async def test_an_authority_not_yet_answering_is_asked_again_each_retry_period_until_it_does():
    reads = Reads([AuthorityError("credits_unavailable", status_code=503), httpx.ConnectError("refused"), {STUB_MODEL: ROUTE}])
    periods = Periods()
    service = _service(reads, periods)

    async with _started(service) as client:
        await asyncio.wait_for(service.refused.wait(), 5)
        waiting = await client.get("/health")
        periods.advance(2)
        await asyncio.wait_for(service.loaded.wait(), 5)
        ready = await client.get("/health")
        models = await client.get("/v1/models")

    assert waiting.status_code == 503
    assert "the authority's routes cannot be read" in waiting.json()["reason"]
    assert ready.status_code == 200
    assert [model["id"] for model in models.json()["data"]] == [STUB_MODEL]
    assert periods.waited[:2] == [RETRY_SECONDS, RETRY_SECONDS]


@pytest.mark.parametrize("failure", [REFUSED, httpx.ConnectError("refused")], ids=["refused", "unanswered"])
async def test_a_refresh_that_fails_keeps_the_routes_last_read(failure: Exception):
    reads, periods = Reads([{STUB_MODEL: ROUTE}, failure, {}]), Periods()
    service = _service(reads, periods)

    async with _started(service) as client:
        await asyncio.wait_for(service.loaded.wait(), 5)
        reads.read.clear()
        periods.advance()
        await asyncio.wait_for(reads.read.wait(), 5)
        kept = await client.get("/v1/models")
        reads.read.clear()
        periods.advance()
        await asyncio.wait_for(reads.read.wait(), 5)
        emptied = await client.get("/v1/models")

    assert [model["id"] for model in kept.json()["data"]] == [STUB_MODEL]
    assert emptied.json()["data"] == []
    assert periods.waited[:2] == [REFRESH_SECONDS, REFRESH_SECONDS]
