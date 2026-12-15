"""The meter against the real inference service in process: its routes, admission, forwarding and settle.

Application integration: the meter composed by its own ``create_app`` and
started through its lifespan, the inference service composed with metering in
the same process (``tests.integration.authority``), and the model servers
scripted at their HTTP boundary. Keys are issued and routes registered through
the typed clients the storefront and the operator use.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from arkhai_api.issuance import accepted_terms_digest

from inference_meter_service.verification import VerificationRefusal
from tests.integration.authority import (
    WatchedAuthority,
    balance,
    issue,
    load_authority,
    register_route,
    unload_authority,
)
from tests.integration.meter import (
    bounded,
    DONE,
    USAGE,
    Exchange,
    ModelServer,
    ModelServers,
    SteppedStream,
    asked,
    delta,
    meter,
    running,
    usage_chunk,
)
from tests.market import (
    OTHER_MODEL,
    OTHER_ROUTE,
    REGISTRY_URL,
    STOREFRONT_URL,
    STUB_MODEL,
    STUB_ROUTE,
    TERMS,
    route_document,
)

STUB = {"service": STUB_MODEL, "resource_id": STUB_ROUTE}
OTHER = {"service": OTHER_MODEL, "resource_id": OTHER_ROUTE}


@pytest.fixture
async def authority(tmp_path: Path, monkeypatch):
    app = load_authority(tmp_path, monkeypatch)
    try:
        await register_route(app, STUB_ROUTE, route_document(STUB_MODEL))
        await register_route(app, OTHER_ROUTE, route_document(OTHER_MODEL))
        yield app
    finally:
        unload_authority()


@pytest.fixture
def servers() -> tuple[ModelServer, ModelServer, ModelServers]:
    stub, other = ModelServer(), ModelServer()
    return stub, other, ModelServers({"stub-model.test": stub, "other-model.test": other})


async def test_one_meter_serves_two_models(authority, servers, tmp_path: Path):
    stub, other, by_host = servers
    stub_key = await issue(authority, quantity=100, **STUB)
    other_key = await issue(authority, quantity=100, negotiation_id="neg-2", **OTHER)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host)) as client:
        to_stub = await client.post("/v1/chat/completions", **asked(stub_key.secret, STUB_MODEL))
        to_other = await client.post("/v1/chat/completions", **asked(other_key.secret, OTHER_MODEL))

    assert (to_stub.status_code, to_other.status_code) == (200, 200)
    assert [body["model"] for body in stub.bodies] == [STUB_MODEL]
    assert [body["model"] for body in other.bodies] == [OTHER_MODEL]
    assert await balance(authority, stub_key, **STUB) == 97
    assert await balance(authority, other_key, **OTHER) == 97


async def test_a_client_lists_the_models_of_enabled_routes_alone(authority, servers, tmp_path: Path):
    await register_route(authority, OTHER_ROUTE, route_document(OTHER_MODEL, enabled=False))

    async with running(meter(tmp_path, WatchedAuthority(authority), servers[2])) as client:
        listed = await client.get("/v1/models")

    assert listed.status_code == 200
    assert [model["id"] for model in listed.json()["data"]] == [STUB_MODEL]


async def test_a_configured_route_withdrawn_at_the_authority_stops_being_served(authority, servers, tmp_path: Path):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **STUB)
    service = meter(tmp_path, WatchedAuthority(authority), by_host)

    async with running(service) as client:
        before = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))
        await register_route(authority, STUB_ROUTE, route_document(STUB_MODEL, enabled=False))
        await service.refresh_routes()
        after = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))
        listed = await client.get("/v1/models")

    assert before.status_code == 200
    assert (after.status_code, after.json()) == (404, {"error": "model_not_found"})
    assert len(stub.received) == 1
    assert await balance(authority, issued, **STUB) == 97
    assert [model["id"] for model in listed.json()["data"]] == [OTHER_MODEL]


async def test_a_route_the_meter_is_not_configured_for_is_not_served(authority, servers, tmp_path: Path):
    issued = await issue(authority, quantity=100, **OTHER)
    routes = [{"route_id": STUB_ROUTE, "upstream_base_url": "http://stub-model.test/v1"}]

    async with running(meter(tmp_path, WatchedAuthority(authority), servers[2], routes=routes)) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, OTHER_MODEL))
        listed = await client.get("/v1/models")

    assert response.status_code == 404
    assert servers[1].received == []
    assert [model["id"] for model in listed.json()["data"]] == [STUB_MODEL]


async def test_a_request_naming_an_unlisted_model_is_404_with_no_authority_call(authority, servers, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, servers[2])) as client:
        calls = len(watched.paths)
        response = await client.post("/v1/chat/completions", **asked(issued.secret, "missing-instruct"))
        asked_after = watched.paths[calls:]

    assert (response.status_code, response.json()) == (404, {"error": "model_not_found"})
    assert asked_after == []
    assert (servers[0].received, servers[1].received) == ([], [])
    assert await balance(authority, issued, **STUB) == 100


async def test_a_key_bought_for_another_model_is_403_and_untouched(authority, servers, tmp_path: Path):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **OTHER)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host)) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert response.status_code == 403
    assert stub.received == []
    assert await balance(authority, issued, **OTHER) == 100


async def test_a_bound_beyond_the_free_allowance_is_402_with_the_purchase_pointer(authority, servers, tmp_path: Path):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=2, **STUB)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host)) as client:
        # At most 1,000 completion tokens: 1.5, the prompt's few, and 1 per request, held as 3.
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL, max_tokens=1000))

    assert response.status_code == 402
    refusal = response.json()
    assert refusal["error"] == "insufficient_credits"
    assert (refusal["balance"], refusal["available"], refusal["required"]) == (2, 2, 3)
    assert refusal["purchase"] == {
        "service_name": STUB_MODEL, "storefront_url": STOREFRONT_URL, "registry_url": REGISTRY_URL,
    }
    assert stub.received == []
    assert await balance(authority, issued, **STUB) == 2


async def test_a_metered_request_is_charged_what_it_consumed(authority, servers, tmp_path: Path):
    stub, _, by_host = servers
    # A request stating no limit is bounded by the route's context, 8,192
    # completion tokens: 12.288, the prompt's few, and 1 per request, held as 14.
    issued = await issue(authority, quantity=17, **STUB)
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, by_host)) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))
        # The first hold is released at its settle, or the 14 left would not cover a second.
        second = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert response.status_code == 200
    assert response.json()["usage"] == USAGE
    assert watched.settled[0] == {
        "prompt_tokens": 1203, "completion_tokens": 311, "cached_prompt_tokens": 0, "image_units": 0,
        "outcome": "completed",
    }
    assert second.status_code == 200
    assert await balance(authority, issued, **STUB) == 11


async def test_a_completions_request_is_metered_as_a_chat_one_is(authority, servers, tmp_path: Path):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **STUB)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host)) as client:
        response = await client.post(
            "/v1/completions",
            json={"model": STUB_MODEL, "prompt": "hello", "max_tokens": 16},
            headers={"authorization": f"Bearer {issued.secret}"},
        )

    assert response.status_code == 200
    assert str(stub.received[0].url) == "http://stub-model.test/v1/completions"
    assert await balance(authority, issued, **STUB) == 97


async def test_an_unreadable_request_is_400_uncharged(authority, servers, tmp_path: Path):
    issued = await issue(authority, quantity=100, **STUB)

    async with running(meter(tmp_path, WatchedAuthority(authority), servers[2])) as client:
        response = await client.post(
            "/v1/chat/completions", content=b"{not json", headers={"authorization": f"Bearer {issued.secret}"},
        )

    assert (response.status_code, response.json()["error"]) == (400, "invalid_request")
    assert servers[0].received == []
    assert await balance(authority, issued, **STUB) == 100


@pytest.mark.parametrize("credential", [None, "route-credential"])
async def test_a_forwarded_request_carries_no_credential_of_the_buyer(
    authority, servers, tmp_path: Path, credential: str | None,
):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **STUB)
    route: dict[str, Any] = {"route_id": STUB_ROUTE, "upstream_base_url": "http://stub-model.test/v1"}
    if credential is not None:
        secret = tmp_path / "upstream-credential"
        secret.write_text(credential + "\n")
        route["upstream_credential_file"] = str(secret)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host, routes=[route])) as client:
        response = await client.post(
            "/v1/chat/completions",
            **asked(issued.secret, STUB_MODEL),
        )

    assert response.status_code == 200
    forwarded = stub.received[0]
    assert str(forwarded.url) == "http://stub-model.test/v1/chat/completions"
    expected = None if credential is None else f"Bearer {credential}"
    assert forwarded.headers.get("authorization") == expected
    assert issued.secret not in forwarded.headers.get("authorization", "")


async def test_a_completion_is_streamed_before_the_model_server_sends_its_last_event(
    authority, servers, tmp_path: Path,
):
    stub, _, by_host = servers
    stream = SteppedStream([delta("first"), delta("second"), usage_chunk(), DONE])
    stub.answer = stream
    issued = await issue(authority, quantity=100, **STUB)
    service = meter(tmp_path, WatchedAuthority(authority), by_host)

    async with running(service):
        exchange = Exchange(
            service, "/v1/chat/completions",
            {"model": STUB_MODEL, "stream": True, "messages": [{"role": "user", "content": "hello"}]},
            secret=issued.secret,
        )
        await bounded(stub.reached.wait())
        stream.release()
        assert await exchange.status() == 200
        first = await exchange.part()
        sent_when_first_arrived = stream.sent
        stream.release_all()
        rest = await exchange.rest()
        await bounded(service.meter.idle())

    assert b"first" in first
    assert sent_when_first_arrived == 1
    assert b"second" in rest and rest.endswith(DONE)
    assert await balance(authority, issued, **STUB) == 97


class Hook:
    """A verification hook keeping what it was given, refusing with ``refusal``."""

    def __init__(self, refusal: VerificationRefusal | None = None) -> None:
        self.refusal = refusal
        self.given: list[tuple[Any, Any]] = []

    async def __call__(self, accepted_terms: Any, terms_digest: Any) -> VerificationRefusal | None:
        self.given.append((accepted_terms, terms_digest))
        return self.refusal


async def test_with_no_proof_format_configured_a_request_is_admitted_and_forwarded(
    authority, servers, tmp_path: Path,
):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **STUB)

    async with running(meter(tmp_path, WatchedAuthority(authority), by_host)) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert response.status_code == 200
    assert len(stub.received) == 1
    assert await balance(authority, issued, **STUB) == 97


async def test_the_verification_hook_sees_the_key_s_terms_and_may_refuse_before_any_hold(
    authority, servers, tmp_path: Path,
):
    stub, _, by_host = servers
    issued = await issue(authority, quantity=100, **STUB)
    hook = Hook(VerificationRefusal(status=403, error="unverified_provider"))
    watched = WatchedAuthority(authority)

    async with running(meter(tmp_path, watched, by_host, verification=hook)) as client:
        response = await client.post("/v1/chat/completions", **asked(issued.secret, STUB_MODEL))

    assert (response.status_code, response.json()) == (403, {"error": "unverified_provider"})
    assert hook.given == [(TERMS, accepted_terms_digest(TERMS))]
    assert not any(path.endswith(("/reserve", "/settle")) for path in watched.paths)
    assert stub.received == []
    assert await balance(authority, issued, **STUB) == 100
