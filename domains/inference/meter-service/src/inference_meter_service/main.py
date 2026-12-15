"""The meter's entry point: not ready until it has read its routes from the authority, then the meter.

The process reads the time of the world from one source, installed by
``configured_app`` from ``time.source``: ``"wall"`` by default, ``"injected"``
in a lane whose every party shares one time a scenario sets. The gates sign
every call to the inference authority at that source's instant. Under injected
time the meter serves a time control and status
(``inference_meter_service.time_control``) behind the bearer token
``time.control_token``, ahead of the gates and whether or not the routes have
been read; a wall-time meter serves neither.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import injected_time
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_api_contracts.models import Route
from arkhai_api_contracts.routes import SERVICE_ROLE
from arkhai_api_gate import GateConfig, PurchasePointer, TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_signer, build_trusted_authorities
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.openai import CHAT, COMPLETIONS
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from inference_meter_service.config import (
    AUTHORITY_LABEL,
    CONTROL_TOKEN_SETTING,
    TIME_SOURCE_SETTING,
    MeterSettings,
    load_settings,
    read_secret_file,
)
from inference_meter_service.meter import Expire, Meter
from inference_meter_service.routes import RoutesRefused, ServedRoute, route_table
from inference_meter_service.time_control import CONTROL_PATHS, control_app
from inference_meter_service.verification import VerificationHook, admit_all

logger = logging.getLogger(__name__)

Scope = dict[str, Any]
Receive = Callable[[], Awaitable[dict[str, Any]]]
Send = Callable[[dict[str, Any]], Awaitable[None]]


class MeterService:
    """Answers ``503`` until the routes are first read, then serves the meter.

    The meter can start before its authority answers, so a route read the
    authority does not answer is reported by ``/health`` and retried every
    ``retry_seconds``. A configuration the routes refuse ends the loading: it
    is not one waiting can cure, so the meter never becomes ready. Once
    loaded, the routes are read again every ``refresh_seconds``, each read
    through ``refresh_routes``; a read that fails then keeps the routes last
    read. ``pause`` waits out each period.

    ``control`` answers ``control_paths`` whatever the loading's state, so a
    meter on injected time can be set before its routes are read.
    """

    def __init__(
        self,
        meter: Meter,
        read_routes: Callable[[], Awaitable[dict[str, Any]]],
        *,
        refresh_seconds: float,
        retry_seconds: float,
        control: FastAPI | None = None,
        control_paths: frozenset[str] = frozenset(),
        close: Callable[[], Awaitable[None]] | None = None,
        pause: Expire = asyncio.sleep,
    ) -> None:
        self.meter = meter
        self._pause = pause
        self._read_routes = read_routes
        self._refresh_seconds = refresh_seconds
        self._retry_seconds = retry_seconds
        self._control = control
        self._control_paths = control_paths
        self._close = close
        self._app = _meter_app(meter)
        self._ready = False
        self._reason = "the routes have not been read yet"
        self._loader: asyncio.Task[None] | None = None
        #: Set once the routes are first read, and once any read is refused.
        self.loaded = asyncio.Event()
        self.refused = asyncio.Event()

    @property
    def ready(self) -> bool:
        return self._ready

    async def refresh_routes(self) -> None:
        """Read the authority's routes and serve the configured ones it holds enabled."""
        self.meter.set_routes(await self._read_routes())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
        elif self._control is not None and scope["type"] == "http" and scope["path"] in self._control_paths:
            await self._control(scope, receive, send)
        elif self._ready:
            await self._app(scope, receive, send)
        elif scope["type"] == "http":
            response = JSONResponse({"status": "not_ready", "reason": self._reason}, status_code=503)
            await response(scope, receive, send)

    async def _lifespan(self, receive: Receive, send: Send) -> None:
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                self._loader = asyncio.ensure_future(self._load_then_refresh())
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                try:
                    await self._stop()
                except Exception as error:  # noqa: BLE001 — reported as the shutdown's failure
                    await send({"type": "lifespan.shutdown.failed", "message": repr(error)})
                else:
                    await send({"type": "lifespan.shutdown.complete"})
                return

    async def _load_then_refresh(self) -> None:
        while True:
            try:
                await self.refresh_routes()
            except (AuthorityError, httpx.HTTPError) as error:
                self._reason = f"the authority's routes cannot be read: {error}"
                self.refused.set()
                await self._pause(self._retry_seconds)
                continue
            except Exception as error:  # noqa: BLE001 — reported by /health, not retried
                logger.exception("the meter failed to load its routes and will not retry")
                self._reason = f"failed: {error!r}"
                self.refused.set()
                return
            break
        self._ready = True
        self.loaded.set()
        while True:
            await self._pause(self._refresh_seconds)
            try:
                await self.refresh_routes()
            except Exception:  # noqa: BLE001 — the routes last read are kept
                logger.exception("the meter's routes could not be read again; it serves those last read")

    async def _stop(self) -> None:
        if self._loader is not None and not self._loader.done():
            self._loader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._loader
        try:
            await self.meter.aclose()
        finally:
            if self._close is not None:
                await self._close()


def _meter_app(meter: Meter) -> FastAPI:
    app = FastAPI(title="inference-meter", docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Response:
        return await meter.serve(CHAT, "/chat/completions", request)

    @app.post("/v1/completions")
    async def completions(request: Request) -> Response:
        return await meter.serve(COMPLETIONS, "/completions", request)

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        # Ungated: the listings already publish what is for sale.
        return {"object": "list", "data": [{"id": name, "object": "model"} for name in meter.served_models]}

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def create_app(
    settings: MeterSettings,
    *,
    authority_transport: httpx.AsyncBaseTransport | None = None,
    upstream: httpx.AsyncClient | None = None,
    source: injected_time.TimeSource | None = None,
    verification: VerificationHook = admit_all,
    expire: Expire = asyncio.sleep,
    pause: Expire = asyncio.sleep,
) -> MeterService:
    """The meter ``settings`` configure, signing toward its authority as ``service``.

    ``authority_transport`` carries every call to the authority, a pooled
    client's own unless given; ``upstream`` is the client forwarding to the
    model servers. ``source`` is the time the meter reads, the process's
    installed source unless given; when it is injected the time control is
    served, and ``time.control_token`` is required. ``expire`` waits out a
    request's time before its deadline, and ``pause`` each period between
    route reads. Every credential the settings name is read here, so a
    missing one stops the start.
    """
    control, control_paths = _time_control(source or injected_time.installed(), settings.time.control_token)
    credentials = {
        route.route_id: read_secret_file(
            route.upstream_credential_file, f"the upstream_credential_file of route {route.route_id}"
        )
        for route in settings.routes
        if route.upstream_credential_file is not None
    }
    configured = settings.authority
    signer = build_signer(
        read_secret_file(configured.identity_credential_file, "authority.identity_credential_file"),
        configured.identity_scheme,
    )
    trusted = build_trusted_authorities(configured.principals)
    authority_http = httpx.AsyncClient(transport=authority_transport, timeout=configured.request_timeout_seconds)
    tokens = TokensClient(
        service_url=configured.service_url,
        timeout=configured.request_timeout_seconds,
        http=authority_http,
        signing=AuthoritySigning(
            signer=signer,
            expected_authorities=trusted,
            authority_label=AUTHORITY_LABEL,
            max_response_skew=configured.max_response_skew,
        ),
    )
    routes_client = AuthorityClient(
        configured.service_url,
        label=INFERENCE_LABEL,
        transport=authority_transport,
        signer=signer,
        expected_authorities=trusted,
        max_response_skew=configured.max_response_skew,
        caller_role=SERVICE_ROLE,
    )
    forwarding = upstream or httpx.AsyncClient(
        timeout=httpx.Timeout(None, connect=settings.upstream.connect_timeout_seconds),
        # httpx's default admits 100 connections over every route together, so
        # one model's long streams would leave another's requests waiting here
        # with credits held. Each model server queues its own requests.
        limits=httpx.Limits(max_connections=None, max_keepalive_connections=None),
    )
    meter = Meter(
        GateConfig(
            service_url=configured.service_url,
            authority_label=AUTHORITY_LABEL,
            max_response_skew=configured.max_response_skew,
            verify_ttl_seconds=configured.verify_ttl_seconds,
            request_timeout_seconds=configured.request_timeout_seconds,
            settle_attempts=configured.settle_attempts,
            settle_retry_seconds=configured.settle_retry_seconds,
        ),
        tokens,
        forwarding,
        purchase=PurchasePointer(
            storefront_url=settings.market.storefront_url, registry_url=settings.market.registry_url,
        ),
        verification=verification,
        expire=expire,
    )

    serving: dict[str, ServedRoute] | None = None

    async def read_routes() -> dict[str, ServedRoute]:
        nonlocal serving
        registered: list[Route] = await routes_client.list_routes(timeout=configured.request_timeout_seconds)
        serving = route_table(registered, settings.routes, credentials, serving=serving)
        return serving

    async def close() -> None:
        try:
            await routes_client.close()
            await authority_http.aclose()
        finally:
            await forwarding.aclose()

    return MeterService(
        meter,
        read_routes,
        refresh_seconds=configured.routes_refresh_seconds,
        retry_seconds=configured.routes_retry_seconds,
        control=control,
        control_paths=control_paths,
        close=close,
        pause=pause,
    )


def _time_control(source: injected_time.TimeSource, token: str | None) -> tuple[FastAPI | None, frozenset[str]]:
    """The time control over an injected ``source`` and the paths it serves; none on wall time."""
    if not injected_time.TimeRouteService(source).settable:
        return None, frozenset()
    if not token:
        raise ValueError(
            f"{CONTROL_TOKEN_SETTING} is required when {TIME_SOURCE_SETTING} is "
            '"injected": the time control is served behind it'
        )
    return control_app(source, token), CONTROL_PATHS


def configured_app() -> MeterService:
    """The meter as its configuration gives it, its time source installed first.

    Any time source but ``"wall"`` or ``"injected"`` refuses the start, naming
    the setting; an injected source is announced.
    """
    settings = load_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    source = injected_time.install(injected_time.source_for(settings.time.source, setting=TIME_SOURCE_SETTING))
    if source.name != injected_time.WALL:
        # A warning, so it is shown under the server's default logging.
        logger.warning(
            "%s is %s: the meter holds %s until its time control sets it",
            TIME_SOURCE_SETTING, source.name, source.now(),
        )
    return create_app(settings, source=source)
