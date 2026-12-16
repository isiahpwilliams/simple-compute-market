"""The loopback market admits, refuses and reports a request as a profile case reads it."""

from __future__ import annotations

import json
import logging

import httpx
import injected_time
import pytest
import typer
from core_buyer.fixtures.loopback_market import (
    MAX_SKEW_SECONDS,
    NEGOTIATION_ID,
    LoopbackMarket,
    countering_storefront,
    run_command,
    serving,
)
from core_buyer.profile_conformance import PreparedProfiles
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)

# Deterministic development keys for this test only; never used on any network.
_REGISTRY = Ed25519Signer(b"\x05" * 32)
_SELLER = Ed25519Signer(b"\x07" * 32)
_BUYER = Ed25519Signer(b"\x09" * 32)
_OPENING = {
    "listing_id": "listing-1",
    "proposal": {"fields": {"amount": "4"}},
    "provision_terms": {"kind": "example.v1"},
    "buyer_principal": _BUYER.identity.model_dump(mode="json"),
}


@pytest.fixture
def market():
    with serving(LoopbackMarket(
        registry=_REGISTRY, seller=_SELLER, listing={"listing_id": "listing-1"},
        storefront=countering_storefront(_SELLER),
    )) as market:
        yield market


def _send(
    market, *, method="POST", path="/api/v1/negotiate/new", operation="negotiate_new", resource="listing-1",
    to=_SELLER, role="buyer", age=0, body=_OPENING, sent=None,
):
    """The response to one signed request, checked to be ``to``'s own answer to it."""

    raw = b"" if body is None else json.dumps(body).encode()
    created = injected_time.now() - age
    request = MarketRequest(
        method=method, operation=operation, resource=resource, request_id="request-1", role=role, origin=created,
    )
    signed = sign_market_request(
        signer=_BUYER, request=request, body=raw, created=created,
        audience=TrustedIdentitySet(identities=(to.identity,)),
    )
    response = httpx.request(
        method, market.url + path, content=raw if sent is None else sent, headers=signed.headers, trust_env=False,
    )
    answerer = _SELLER if path.startswith("/api/v1/") else _REGISTRY
    assert verify_market_response(
        status=response.status_code, headers=response.headers, body=response.content, request=request.binding,
        expected_principals=TrustedIdentitySet(identities=(answerer.identity,)),
        now=injected_time.now(), max_skew=MAX_SKEW_SECONDS,
    ).verified
    return response


def test_the_registry_serves_its_listing_as_the_sellers(market):
    path = "/listings/listing-1"
    answered = _send(
        market, method="GET", path=path, operation="listing.get", to=_REGISTRY, body=None,
    ).json()
    assert (answered["storefront_url"], answered["publisher_principals"]["identities"]) == (
        market.url, [_SELLER.identity.model_dump(mode="json")],
    )
    assert market.requests == [("GET", path, _BUYER.identity)]


@pytest.mark.parametrize("proposal,returned", [
    ({"fields": {}}, "accepted_escrow_proposal"),
    ({"fields": {}, "settlement_selection": {"option_id": "one"}}, "settlement_selection"),
])
def test_the_storefront_counters_with_what_it_would_settle_by(proposal, returned, market):
    countered = _send(market, body={**_OPENING, "proposal": proposal}).json()
    assert (countered["action"], countered["negotiation_id"]) == ("counter", NEGOTIATION_ID)
    assert countered[returned] == proposal.get("settlement_selection", proposal)
    assert len({"accepted_escrow_proposal", "settlement_selection"} & countered.keys()) == 1


@pytest.mark.parametrize("wrong,status", [
    ({"path": f"/api/v1/negotiate/{NEGOTIATION_ID}"}, 404),
    ({"resource": "listing-2"}, 400),
    ({"operation": "negotiate_continue"}, 400),
    ({"to": _REGISTRY}, 421),
    ({"age": MAX_SKEW_SECONDS + 60}, 401),
    ({"role": "seller"}, 403),
])
def test_a_signed_request_it_refuses_is_still_the_signers(wrong, status, market):
    assert _send(market, **wrong).status_code == status
    assert [signer for _, _, signer in market.requests] == [_BUYER.identity]


def test_a_request_whose_signature_does_not_hold_is_nobodys(market):
    assert _send(market, sent=json.dumps({**_OPENING, "listing_id": "listing-2"}).encode()).status_code == 401
    unsigned = httpx.post(f"{market.url}/api/v1/negotiate/new", json=_OPENING, trust_env=False)
    assert unsigned.status_code == 401
    assert [signer for _, _, signer in market.requests] == [None, None]


@pytest.mark.parametrize("method,content", [("POST", b"not JSON"), ("POST", b"{}"), ("DELETE", b"")])
def test_an_unsigned_request_is_recorded_whatever_it_is(method, content, market):
    path = "/api/v1/negotiate/new"
    answered = httpx.request(method, market.url + path, content=content, trust_env=False)
    assert answered.status_code == 401
    assert market.requests == [(method, path, None)]


def test_a_command_is_reported_by_all_it_showed(market, tmp_path):
    app = typer.Typer()

    @app.command()
    def example():
        typer.echo("printed")
        typer.echo("complained", err=True)
        logging.getLogger("example").warning("logged")
        httpx.get(f"{market.url}/unsigned")
        raise LookupError("unhandled")

    _send(market)
    run = run_command(
        app, [], market=market,
        prepared=PreparedProfiles(profile_store=tmp_path, run_logs=tmp_path, environ={}),
    )
    assert all(text in run.shown for text in ("printed", "complained", "logged", "LookupError: unhandled"))
    assert (run.signed_as, run.reached_seller, run.exit_code) == ((None,), False, 1)


@pytest.mark.parametrize("paths,reached", [
    (["/listings/listing-1"], False),
    (["/listings", "/publishers/1", "/filter-spec"], False),
    (["/listings/listing-1", "/api/v1/negotiate/new"], True),
])
def test_a_command_reaches_the_seller_only_past_the_registry(paths, reached, market, tmp_path):
    app = typer.Typer()

    @app.command()
    def example():
        for path in paths:
            httpx.get(market.url + path, trust_env=False)

    run = run_command(
        app, [], market=market,
        prepared=PreparedProfiles(profile_store=tmp_path, run_logs=tmp_path, environ={}),
    )
    assert (len(run.signed_as), run.reached_seller) == (len(paths), reached)
