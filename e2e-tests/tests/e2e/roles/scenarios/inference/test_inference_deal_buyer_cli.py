"""Full inference deal, driven by `market inference buy`.

    discover (schema-routed) → negotiate (new key) → settle → call the model
    → an unlisted model is refused uncharged
    → a bound past the key's free allowance is refused 402
    → buy again into the existing key → call again → stream a completion
    → a key bought under another listing is refused here
    → an hour of lane time later a request is charged once

Each request is admitted on the most it could use and charged what the model
stub reports it used, at the token rates the key was sold at. One charge lies
beyond 2^53, and the key's balances are an odd unit past that range, which a
double cannot hold: the scenario asserts each such balance to the unit.

The topology (the inference lane): a registry speaking the ``inference``
schema, the inference service, the metering service in front of the
deterministic model stub, the inference storefront (derives a model-card
listing from each of the lane's two routes, both at the meter's address), and
the lane's own compute and API-credit registries, which the buyer pins but the
schema filter leaves alone. The model is called through the meter with the
delivered key, exactly as a client of the served model would.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from typing import Any

import httpx
import pytest
from arkhai_inference.listings import COMPLETION_RATE, PROMPT_RATE, usage_rates
from arkhai_inference.schema import InferenceMaterialization

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.compute_deal import advance_storefront
from tests.e2e.roles.helpers.domain_deal import (
    DealStage,
    DomainDealState,
    assert_market_run_succeeded,
    ordered_events,
)
from tests.e2e.roles.scenarios.inference.conftest import lane_setting

log = logging.getLogger(__name__)

pytestmark = pytest.mark.e2e_inference_deal

#: The development chain's MockERC20, the token the lane's offers settle in
#: (``storefront.inference.lane.toml``).
LANE_TOKEN = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"
#: What the lane's offer charges one token of each kind, in credits: its rates
#: per million in ``storefront.inference.lane.toml``, one base unit a credit.
PROMPT_TOKEN = 10**14
COMPLETION_TOKEN = 2 * 10**15
#: The model, and an option in the lane's token at no more than those rates:
#: the inference schema's version-3 filters, met within one option.
MODEL_QUERY = (
    f'model_id="arkhai/stub-instruct" option_asset in [{LANE_TOKEN}] '
    f"prompt_rate<={PROMPT_TOKEN * 10**6} completion_rate<={COMPLETION_TOKEN * 10**6}"
)
OTHER_MODEL = "other-instruct"
PROMPT = "hello"
MAX_TOKENS = 8
#: What the model stub reports every answer used, and so what each is charged.
STUB_USAGE = {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17}
REQUEST_CHARGE = 12 * PROMPT_TOKEN + 5 * COMPLETION_TOKEN


def _body(model: str, *, stream: bool = False) -> bytes:
    return json.dumps({
        "model": model, "stream": stream, "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": PROMPT}],
    }).encode()


def _bound(body: bytes) -> int:
    """The credits a request is admitted on: a prompt token for each byte of its body, and every completion token it allows."""
    return len(body) * PROMPT_TOKEN + MAX_TOKENS * COMPLETION_TOKEN


#: Requests a first purchase answers, and a top-up answers more: one for its
#: own step, one for the stream, one for the hour's advance.
REQUESTS = 4
TOPUP_REQUESTS = 3


def _stub_reply(prompt: str) -> str:
    """The model stub's reply to ``prompt``: a digest of it, so any change shows."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"Stub reply {digest[:8]} {digest[8:16]} {digest[16:24]}."


def _buy(cli: BuyerCli, *key: str, quantity: int, query: str = MODEL_QUERY) -> Any:
    run = cli.run([
        "inference", "buy",
        "--quantity", str(quantity),
        *key,
        "--resource", query,
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--expiration", "3600",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(run, command=f"market inference buy {' '.join(key)}")
    return run


def _chat(base_url: str, secret: str, *, model: str) -> httpx.Response:
    with httpx.Client(timeout=15) as client:
        return client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
            content=_body(model),
        )


def _assert_answered(response: httpx.Response) -> None:
    assert response.status_code == 200, f"{response.status_code}: {response.text}"
    answer = response.json()
    assert answer["choices"][0]["message"]["content"] == _stub_reply(PROMPT)
    assert answer["usage"] == STUB_USAGE


def _assert_refused_for_credit(response: httpx.Response, *, balance: int, required: int) -> dict[str, Any]:
    """A 402 naming what the request required and what the key still holds, none of it held.

    A count beyond 2^53 is stated as decimal text, so each is read as an integer.
    """
    assert response.status_code == 402, response.text
    body = response.json()
    assert body["error"] == "insufficient_credits"
    stated = tuple(int(body[field]) for field in ("balance", "available", "required"))
    assert stated == (balance, balance, required), body
    return body


def _listings_derived(inference_storefront_admin) -> None:
    """Step the storefront's chain probe and then a derivation pass, so discovery
    reads the listings derived from the lane's two routes instead of racing the
    derivation's timer."""
    advance_storefront(inference_storefront_admin, "alkahest-chain-probe")
    advance_storefront(inference_storefront_admin, "listing-derivation")
    listings = inference_storefront_admin.list_listings(status="open").listings
    served = sorted(listing.listing_resource.get("served_model_name") for listing in listings)
    assert served == [OTHER_MODEL, lane_setting("INFERENCE.SERVED_MODEL_NAME")], listings
    assert not any("endpoint" in listing.listing_resource for listing in listings)


@pytest.fixture(scope="module")
def inference_deal_state() -> DomainDealState:
    return DomainDealState(domain_identity="inference.v1")


def test_inference_full_deal(
    inference_buyer_cli: BuyerCli,
    inference_deal_state: DomainDealState,
    monkeypatch: pytest.MonkeyPatch,
    lane_time,
    inference_storefront_admin,
) -> None:
    served_model = lane_setting("INFERENCE.SERVED_MODEL_NAME")
    bound = _bound(_body(served_model))
    # Admitted while the free allowance covers the bound, so a key bought for
    # the last request's bound and the others' charges answers REQUESTS. The
    # one credit more keeps its balance odd past 2^53: arithmetic through a
    # double would lose that unit.
    quantity = (REQUESTS - 1) * REQUEST_CHARGE + bound + 1
    left = quantity - REQUESTS * REQUEST_CHARGE

    # The lane registers a second model's route at the meter's address beside
    # the one the meter serves, and the storefront offers both: a stepped
    # derivation pass publishes both listings, so the model filter has one to
    # leave out, and step (i) buys it.
    _listings_derived(inference_storefront_admin)

    # --- a. The schema filter routes discovery to the inference registry -----
    # Wide enough that the table prints the model id whole.
    monkeypatch.setenv("COLUMNS", "240")
    listed = inference_buyer_cli.run(
        ["inference", "listing", "list", "--resource", MODEL_QUERY], timeout=60.0,
    )
    assert listed.returncode == 0, f"listing list: {listed.stderr()[-2000:]}"
    assert "arkhai/stub-instruct" in listed.stdout(), listed.stdout()
    assert f"arkhai/{OTHER_MODEL}" not in listed.stdout(), listed.stdout()
    unfiltered = inference_buyer_cli.run(["inference", "listing", "list"], timeout=60.0)
    assert unfiltered.returncode == 0, f"listing list: {unfiltered.stderr()[-2000:]}"
    assert f"arkhai/{OTHER_MODEL}" in unfiltered.stdout(), unfiltered.stdout()
    for registry, schema in (
        (lane_setting("INFERENCE.COMPUTE_REGISTRY_URL"), "compute.market"),
        (lane_setting("INFERENCE.API_CREDITS_REGISTRY_URL"), "api_credits"),
    ):
        assert f"skipping {registry.rstrip('/')}: serves schema '{schema}'" in listed.stderr(), listed.stderr()

    # --- b. Buy credits into a new key ----------------------------------------
    buy = _buy(inference_buyer_cli, "--new-key", quantity=quantity)
    events = buy.read_events()
    lifecycle = ordered_events(
        events,
        "discover",
        "negotiation_started",
        "negotiation_completed",
        "settlement_submitted",
        "credentials_delivered",
        "run_ended",
    )
    inference_deal_state.complete(DealStage.DISCOVERY, listing_id=str(lifecycle[1]["listing_id"]))
    inference_deal_state.complete(
        DealStage.NEGOTIATION, negotiation_id=str(lifecycle[-1]["negotiation_id"]),
    )
    inference_deal_state.complete(DealStage.SETTLEMENT, settlement_id=str(lifecycle[-1]["escrow_uid"]))
    buy.wait_for_event("credentials_delivered", timeout=10.0)
    creds = inference_buyer_cli.credentials("inference", buy.run_id)
    secret, base_url, key_id = creds["secret"], creds["base_url"], creds["key_id"]
    assert secret and key_id, "credentials event is incomplete"
    # The address the lane's route registers, which the authority resolved at
    # issuance: the meter's.
    route_address = lane_setting("INFERENCE.METER_URL").rstrip("/") + "/v1"
    assert base_url.rstrip("/") == route_address
    assert creds.get("service_name") == served_model, creds
    # Issued exactly: the quantity lies past 2^53, where a float drops the last unit.
    assert int(creds["balance"]) == quantity, creds
    inference_deal_state.complete(
        DealStage.DELIVERY,
        fulfillment_ref=str(lifecycle[-1]["fulfillment_uid"]),
        delivery={"key_id": key_id, "service": served_model},
    )
    log.info("[inference] issued key %s, base_url %s", key_id, base_url)

    # --- c. The public result materializes the option it was sold under ------
    # Delivery results stay behind the buyer's private result boundary, so the
    # materialization is read from the saved delivery, not the run log. The
    # listing publishes options only, so the buyer bought through its option's
    # escrow, and the option carries the rates the key is charged at.
    assert "materialization" in creds, f"the saved delivery holds no materialization: {sorted(creds)}"
    materialization = InferenceMaterialization.model_validate(creds["materialization"])
    assert materialization.listing_resource.served_model_name == served_model
    option = materialization.settlement_option
    assert (materialization.mechanism, option.settlement_schema) == ("alkahest.v1", "alkahest.v1")
    assert option.price is not None and option.price.asset.lower() == LANE_TOKEN
    assert {per: rate for per, rate in usage_rates(option.price).items() if rate} == {
        PROMPT_RATE: PROMPT_TOKEN * 10**6, COMPLETION_RATE: COMPLETION_TOKEN * 10**6,
    }
    assert materialization.key_id == key_id

    # --- d. The model answers through the meter ------------------------------
    _assert_answered(_chat(base_url, secret, model=served_model))

    # --- e. An unlisted model is refused before anything is charged ----------
    unlisted = _chat(base_url, secret, model="not-a-listed-model")
    assert unlisted.status_code == 404, unlisted.text
    for _ in range(REQUESTS - 1):
        _assert_answered(_chat(base_url, secret, model=served_model))

    # --- f. A bound past the free allowance is refused, pointing at more -----
    # What is left is exact, so each of the REQUESTS took its usage's charge
    # alone and the unlisted model's took nothing.
    body = _assert_refused_for_credit(
        _chat(base_url, secret, model=served_model), balance=left, required=bound,
    )
    assert body["purchase"]["storefront_url"] == lane_setting("INFERENCE.STOREFRONT_URL").rstrip("/")
    assert body["purchase"]["registry_url"] == lane_setting("INFERENCE.REGISTRY_URL").rstrip("/")
    inference_deal_state.complete(
        DealStage.TEARDOWN, teardown={"kind": "grant_consumed", "status_code": 402},
    )
    inference_deal_state.assert_complete()

    # --- g. A top-up into the same key is admitted at the next request -------
    # The meter asks the authority of every bound, so nothing it remembers of
    # the refusal outlives the top-up.
    topup = _buy(inference_buyer_cli, "--key-id", key_id, quantity=TOPUP_REQUESTS * REQUEST_CHARGE)
    topped = topup.wait_for_event("credentials_delivered", timeout=10.0)
    assert (topped["key_id"], int(topped["balance"])) == (key_id, left + TOPUP_REQUESTS * REQUEST_CHARGE), topped
    topup.wait_for_event("run_ended", predicate=lambda e: e.get("status") == "ready", timeout=10.0)
    _assert_answered(_chat(base_url, secret, model=served_model))

    # --- h. A streamed completion is relayed as it is produced ---------------
    arrivals: list[tuple[float, str]] = []
    with httpx.Client(timeout=15) as client, client.stream(
        "POST",
        f"{base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        content=_body(served_model, stream=True),
    ) as response:
        assert response.status_code == 200
        for line in response.iter_lines():
            if line.startswith("data: "):
                arrivals.append((time.monotonic(), line.removeprefix("data: ")))
    assert arrivals and arrivals[-1][1] == "[DONE]"
    # Every event but the last carries a piece of the reply: the usage the meter
    # asked the model for is not relayed to a client that did not ask.
    pieces = [json.loads(data)["choices"][0]["delta"]["content"] for _, data in arrivals[:-1]]
    assert "".join(pieces) == _stub_reply(PROMPT)
    # The stub pauses after every chunk, so a relayed stream spreads its events
    # over at least that long; a buffered one delivers them all at once.
    pause = float(lane_setting("INFERENCE.STUB_CHUNK_DELAY_SECONDS"))
    assert arrivals[-1][0] - arrivals[0][0] >= 0.5 * pause * len(pieces), arrivals

    # --- i. A key bought under another listing is refused here ---------------
    other_query = f'model_id="arkhai/{OTHER_MODEL}"'
    other = _buy(inference_buyer_cli, "--new-key", quantity=2, query=other_query)
    other.wait_for_event("credentials_delivered", timeout=10.0)
    other_creds = inference_buyer_cli.credentials("inference", other.run_id)
    assert other_creds["key_id"] != key_id
    assert other_creds["balance"] == 2
    # Its route shares the meter's address, and the meter serves only the other's.
    assert other_creds["base_url"].rstrip("/") == route_address
    refused = _chat(base_url, other_creds["secret"], model=served_model)
    assert refused.status_code == 403, refused.text
    assert refused.json()["error"] == "key_out_of_scope"
    unserved = _chat(base_url, other_creds["secret"], model=OTHER_MODEL)
    assert unserved.status_code == 404, unserved.text
    # The uncharged proof: a top-up reports the authority's balance, which
    # still holds both credits the key was bought with.
    other_topup = _buy(inference_buyer_cli, "--key-id", other_creds["key_id"], quantity=1, query=other_query)
    delivered = other_topup.wait_for_event("credentials_delivered", timeout=10.0)
    assert (delivered["key_id"], delivered["balance"]) == (other_creds["key_id"], 3), delivered

    # --- j. An hour of lane time later, a request is still charged once ------
    # Past the signing skew, so the meter's signed calls are admitted only
    # because it and the service both moved. A blocked skip on a wall-time run.
    if lane_time is None:
        pytest.skip("blocked: an hour forward needs lane time, and the run has none")
    lane_time.reach(lane_time.now() + 3600, fixed_by_agreement=False)
    _assert_answered(_chat(base_url, secret, model=served_model))
    # The top-up's three requests, the streamed one among them, each took the
    # same charge, so the key holds what it did before the top-up.
    _assert_refused_for_credit(
        _chat(base_url, secret, model=served_model), balance=left, required=bound,
    )
