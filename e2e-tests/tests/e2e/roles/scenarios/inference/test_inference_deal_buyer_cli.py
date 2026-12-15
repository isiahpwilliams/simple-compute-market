"""Full inference deal, driven by `market inference buy`.

    discover (schema-routed) → negotiate (new key) → settle → call the model
    → a model no route serves and a key bought under another listing are refused
    → a bound past the key's free allowance is refused 402
    → buy again into the existing key → the next request is admitted
    → a completion streams while the model server still holds its end
    → the storefront's ledger charges what the authority debited
    → an hour of lane time later a request is charged once

A second test takes the key the deal bought: a request the model server fails
costs nothing, and the streamed request's settle sent again is debited once.

Each request is admitted on the most it could use and charged what the model
stub reports it used, at the token rates the key was sold at. Every balance is
the buyer's own read of its keys through the storefront, and every charge a
literal worked out here from the stub's token table and the lane's rates, never
read from an answer. Charges and balances lie beyond 2^53, where a double drops
units, and each is asserted to the unit.

The topology (the inference lane): a registry speaking the ``inference``
schema, the inference service, the metering service in front of the
deterministic model stub, the inference storefront (derives a model-card
listing from each of the lane's two routes, both at the meter's address), and
the lane's own compute and API-credit registries, which the buyer pins but the
schema filter leaves alone. The model is called through the meter with the
delivered key, exactly as a client of the served model would. The stub's
journal shows what reached it, and its rules hold a stream and fail a request.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
import pytest
from arkhai_api_client import SyncAuthorityClient
from arkhai_api_contracts.models import OwnerKey
from arkhai_api_gate.client import SettleResult
from arkhai_inference.listings import COMPLETION_RATE, PROMPT_RATE, usage_rates
from arkhai_inference.schema import InferenceMaterialization
from arkhai_inference.usage import MeasuredUsage
from lane_double_controls import ControlClient, Refusal, Rule
from storefront_client import SyncStorefrontClient

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.compute_deal import advance_storefront, assert_storefront_loops_held
from tests.e2e.roles.helpers.domain_deal import (
    DealStage,
    DomainDealState,
    assert_market_run_succeeded,
    ordered_events,
    require_state,
)
from tests.e2e.roles.helpers.inference_lane import key_usage_reports, programmed
from tests.e2e.roles.helpers.lane_time import poll_until
from tests.e2e.roles.scenarios.inference.conftest import lane_setting

log = logging.getLogger(__name__)

pytestmark = [
    pytest.mark.usefixtures("storefront_loops_held", "registry_loops_held"),
    pytest.mark.e2e_inference_deal,
]

#: The development chain's MockERC20, the token the lane's offers settle in
#: (``storefront.inference.lane.toml``).
LANE_TOKEN = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"
#: The lane's offer's usage rates, in credits (``storefront.inference.lane.toml``,
#: one base unit a credit): 100000000000000.25 a prompt token and
#: 2000000000000000 a completion token.
MILLION_PROMPT_TOKENS = 100_000_000_000_000_250_000
MILLION_COMPLETION_TOKENS = 2_000_000_000_000_000_000_000
#: The model, and an option in the lane's token at no more than those rates:
#: the inference schema's version-3 filters, met within one option.
MODEL_QUERY = (
    f'model_id="arkhai/stub-instruct" option_asset in [{LANE_TOKEN}] '
    f"prompt_rate<={MILLION_PROMPT_TOKENS} completion_rate<={MILLION_COMPLETION_TOKENS}"
)
SERVED_MODEL = "stub-instruct"
OTHER_MODEL = "other-instruct"

# Each request is sent as these bytes, whose length is the most prompt tokens it
# is admitted on, and ``max_tokens`` the most completion tokens.
HELLO = b'{"model": "stub-instruct", "max_tokens": 8, "messages": [{"role": "user", "content": "hello"}]}'
COUNT = b'{"model": "stub-instruct", "max_tokens": 8, "messages": [{"role": "user", "content": "count to three"}]}'
COUNT_STREAMED = (
    b'{"model": "stub-instruct", "max_tokens": 8, "stream": true, '
    b'"messages": [{"role": "user", "content": "count to three"}]}'
)
UNLISTED = b'{"model": "not-a-listed-model", "max_tokens": 8, "messages": [{"role": "user", "content": "hello"}]}'
OTHERS = b'{"model": "other-instruct", "max_tokens": 8, "messages": [{"role": "user", "content": "hello"}]}'

# "hello", which the stub answers with 12 prompt and 5 completion tokens:
# 12 * 100000000000000.25 + 5 * 2000000000000000 = 1200000000000003 + 10000000000000000.
HELLO_CHARGE = 11_200_000_000_000_003
# "count to three", streamed or not, 11 prompt and 7 completion tokens:
# 11 * 100000000000000.25 + 7 * 2000000000000000 = 1100000000000002.75 + 14000000000000000,
# a fractional sum, rounded up.
COUNT_CHARGE = 15_100_000_000_000_003
# What HELLO is admitted on, its 95 bytes and 8 completion tokens:
# 95 * 100000000000000.25 + 8 * 2000000000000000 = 9500000000000023.75 + 16000000000000000,
# rounded up.
HELLO_BOUND = 25_500_000_000_000_024

#: Bought into the new key. HELLO and COUNT leave 13699999999999994 of it: short
#: of HELLO_BOUND, and past 2^53.
QUANTITY = 40_000_000_000_000_000
LEFT = 13_699_999_999_999_994
TOPUP = 100_000_000_000_000_000

#: How long the stream's settle, which the meter sends once the stream has
#: ended, may take to reach the authority.
SETTLE_BOUND = timedelta(seconds=30)
SETTLE_POLL = timedelta(milliseconds=200)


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


@dataclass
class _BoughtKey:
    """A key the scenario bought, as its client holds it, and what it should hold and have been charged."""

    key_id: str
    #: Kept out of a failed assertion's report, which prints the key.
    secret: str = field(repr=False)
    base_url: str
    balance: int
    charged: int = 0

    def charge(self, amount: int) -> None:
        self.balance -= amount
        self.charged += amount


@dataclass
class InferenceDealState(DomainDealState):
    """The deal's state, with the key it delivered, whether the top-up gave that
    key room for further requests, and its streamed request's identity."""

    domain_identity: str = "inference.v1"
    key: _BoughtKey | None = None
    topped_up: bool = False
    streamed_request_id: str | None = None


def _headers(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}


def _chat(base_url: str, secret: str, body: bytes) -> httpx.Response:
    with httpx.Client(timeout=15) as client:
        return client.post(f"{base_url.rstrip('/')}/chat/completions", headers=_headers(secret), content=body)


@dataclass(frozen=True)
class _Lane:
    """What a stage reads each request's effects through: the buyer's keys, the
    stub's journal and the authority's usage reports."""

    keys: Callable[[], dict[str, OwnerKey]]
    stub: ControlClient
    usage: SyncAuthorityClient

    @contextmanager
    def reaching_the_model(self, *bodies: dict[str, Any]) -> Iterator[None]:
        """The block's requests reach the model server as exactly ``bodies``, none with an ``Authorization`` header."""
        last = self.stub.journal().last
        yield
        entries = self.stub.journal(after=last).entries
        assert [(entry.path, entry.body, entry.authorization) for entry in entries] == [
            ("/v1/chat/completions", body, False) for body in bodies
        ]

    def holds(self, key: _BoughtKey) -> OwnerKey:
        """The key as one read of the buyer's keys answers it, holding what it should."""
        held = self.keys()[key.key_id]
        assert held.balance == key.balance, held
        return held

    def answered(self, key: _BoughtKey, body: bytes, *, charge: int) -> None:
        """``body`` is admitted at once, answered by the model, and charged ``charge``."""
        request = json.loads(body)
        with self.reaching_the_model(request):
            response = _chat(key.base_url, key.secret, body)
        assert response.status_code == 200, f"{response.status_code}: {response.text}"
        reply = response.json()["choices"][0]["message"]["content"]
        assert reply == _stub_reply(request["messages"][0]["content"])
        key.charge(charge)
        self.holds(key)

    def refused(self, key: _BoughtKey, body: bytes, *, status: int, answer: dict[str, Any]) -> None:
        """``body`` is refused with exactly ``status`` and ``answer``, reaches no
        model server, and leaves the key as it was."""
        with self.reaching_the_model():
            response = _chat(key.base_url, key.secret, body)
        assert (response.status_code, response.json()) == (status, answer)
        self.holds(key)

    def ledger(self, key: _BoughtKey, storefront_admin: SyncStorefrontClient) -> None:
        """The storefront's ledger, once its loop is stepped, charges what the
        key was charged and keeps what the authority's balance does.

        The step read every report there is and refused none: a report unread or
        refused would leave the ledger as a report charged nothing does. The loop
        is held, so no timer cycle read one before the step and kept its refusal."""
        assert_storefront_loops_held(storefront_admin)
        step = advance_storefront(storefront_admin, "usage-ledger")
        assert (step["refused"], step["gaps"]) == (0, 0), step
        assert not self.usage.list_usage_reports(after=step["position"]).reports, step
        ledger = self.holds(key).ledger
        assert ledger is not None, "the storefront states no ledger for the key"
        assert (ledger.charged, ledger.remaining) == (key.charged, key.balance), ledger


def _listings_derived(inference_storefront_admin) -> None:
    """Step the storefront's chain probe and then a derivation pass, so discovery
    reads the listings derived from the lane's two routes instead of racing the
    derivation's timer."""
    assert_storefront_loops_held(inference_storefront_admin)
    advance_storefront(inference_storefront_admin, "alkahest-chain-probe")
    advance_storefront(inference_storefront_admin, "listing-derivation")
    listings = inference_storefront_admin.list_listings(status="open").listings
    served = sorted(listing.listing_resource.get("served_model_name") for listing in listings)
    assert served == [OTHER_MODEL, SERVED_MODEL], listings
    assert not any("endpoint" in listing.listing_resource for listing in listings)


@pytest.fixture(scope="module")
def inference_deal_state() -> InferenceDealState:
    return InferenceDealState()


@pytest.fixture(scope="module")
def lane(inference_buyer_keys, model_stub, inference_usage_operator) -> _Lane:
    return _Lane(keys=inference_buyer_keys, stub=model_stub, usage=inference_usage_operator)


def test_inference_full_deal(
    inference_buyer_cli: BuyerCli,
    inference_deal_state: InferenceDealState,
    monkeypatch: pytest.MonkeyPatch,
    lane_time,
    inference_storefront_admin: SyncStorefrontClient,
    inference_usage_operator: SyncAuthorityClient,
    lane: _Lane,
) -> None:
    """One complete deal, discovery through teardown, each of its stages completed once."""
    # The literal bodies name the model the lane serves.
    assert lane_setting("INFERENCE.SERVED_MODEL_NAME") == SERVED_MODEL
    storefront_url = lane_setting("INFERENCE.STOREFRONT_URL").rstrip("/")
    purchase = {
        "service_name": SERVED_MODEL,
        "storefront_url": storefront_url,
        "registry_url": lane_setting("INFERENCE.REGISTRY_URL").rstrip("/"),
    }

    # The lane registers a second model's route at the meter's address beside
    # the one the meter serves, and the storefront offers both: a stepped
    # derivation pass publishes both listings, so the model filter has one to
    # leave out, and step (e) buys it.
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
    before = set(lane.keys())
    buy = _buy(inference_buyer_cli, "--new-key", quantity=QUANTITY)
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
    assert creds.get("service_name") == SERVED_MODEL
    # The purchase made one key, the delivered one, and it holds the quantity.
    bought = {key: held.balance for key, held in lane.keys().items() if key not in before}
    assert bought == {key_id: QUANTITY}
    key = _BoughtKey(key_id=key_id, secret=secret, base_url=base_url, balance=QUANTITY)
    inference_deal_state.key = key
    inference_deal_state.complete(
        DealStage.DELIVERY,
        fulfillment_ref=str(lifecycle[-1]["fulfillment_uid"]),
        delivery={"key_id": key_id, "service": SERVED_MODEL},
    )
    log.info("[inference] issued key %s, base_url %s", key_id, base_url)

    # --- c. The public result materializes the option it was sold under ------
    # Delivery results stay behind the buyer's private result boundary, so the
    # materialization is read from the saved delivery, not the run log. The
    # listing publishes options only, so the buyer bought through its option's
    # escrow, and the option carries the rates the key is charged at.
    assert "materialization" in creds, f"the saved delivery holds no materialization: {sorted(creds)}"
    materialization = InferenceMaterialization.model_validate(creds["materialization"])
    assert materialization.listing_resource.served_model_name == SERVED_MODEL
    option = materialization.settlement_option
    assert (materialization.mechanism, option.settlement_schema) == ("alkahest.v1", "alkahest.v1")
    assert option.price is not None and option.price.asset.lower() == LANE_TOKEN
    assert {per: rate for per, rate in usage_rates(option.price).items() if rate} == {
        PROMPT_RATE: MILLION_PROMPT_TOKENS, COMPLETION_RATE: MILLION_COMPLETION_TOKENS,
    }
    assert materialization.key_id == key_id

    # --- d. The model answers through the meter, each request charged --------
    lane.answered(key, HELLO, charge=HELLO_CHARGE)
    lane.answered(key, COUNT, charge=COUNT_CHARGE)

    # --- e. A model no route serves, and a key of another listing, are refused
    lane.refused(key, UNLISTED, status=404, answer={"error": "model_not_found"})
    other = _buy(inference_buyer_cli, "--new-key", quantity=2, query=f'model_id="arkhai/{OTHER_MODEL}"')
    other.wait_for_event("credentials_delivered", timeout=10.0)
    other_creds = inference_buyer_cli.credentials("inference", other.run_id)
    assert other_creds["key_id"] != key_id
    # Its route shares the meter's address, and the meter serves only the
    # deal's, so the key is refused there and its own model is unserved.
    assert other_creds["base_url"].rstrip("/") == route_address
    other_key = _BoughtKey(
        key_id=other_creds["key_id"], secret=other_creds["secret"],
        base_url=other_creds["base_url"], balance=2,
    )
    lane.refused(other_key, HELLO, status=403, answer={"error": "key_out_of_scope", "purchase": purchase})
    lane.refused(other_key, OTHERS, status=404, answer={"error": "model_not_found"})
    lane.holds(key)

    # --- f. A bound past the free allowance is refused, pointing at more -----
    # An amount beyond 2^53 is written as decimal text.
    assert key.balance == LEFT
    lane.refused(key, HELLO, status=402, answer={
        "error": "insufficient_credits",
        "balance": str(LEFT), "available": str(LEFT), "required": str(HELLO_BOUND),
        "purchase": purchase,
    })
    inference_deal_state.complete(
        DealStage.TEARDOWN, teardown={"kind": "grant_consumed", "status_code": 402},
    )
    inference_deal_state.assert_complete()

    # --- g. A top-up into the same key is admitted at the next request -------
    # The meter asks the authority of every bound, so nothing it remembers of
    # the refusal outlives the top-up.
    topup = _buy(inference_buyer_cli, "--key-id", key_id, quantity=TOPUP)
    topped = topup.wait_for_event("credentials_delivered", timeout=10.0)
    assert topped["key_id"] == key_id, topped
    topup.wait_for_event("run_ended", predicate=lambda e: e.get("status") == "ready", timeout=10.0)
    key.balance += TOPUP
    lane.holds(key)
    lane.answered(key, HELLO, charge=HELLO_CHARGE)
    inference_deal_state.topped_up = True

    # --- h. A streamed completion is relayed as the model server sends it ----
    reported = len(key_usage_reports(inference_usage_operator, key_id))
    hold = Rule(
        rule_id="deal-stream", match={"route": "chat", "stream": "true"}, hold_stream_after_chunks=1,
    )
    forwarded = {**json.loads(COUNT_STREAMED), "stream_options": {"include_usage": True}}
    with (
        lane.reaching_the_model(forwarded),
        programmed(lane.stub, hold) as view,
        httpx.Client(timeout=15) as client,
    ):
        with client.stream(
            "POST", f"{base_url.rstrip('/')}/chat/completions",
            headers=_headers(secret), content=COUNT_STREAMED,
        ) as response:
            assert response.status_code == 200
            events = (
                line.removeprefix("data: ") for line in response.iter_lines() if line.startswith("data: ")
            )
            # Read while the stub still holds the rest, so the meter relays an
            # event as it receives it.
            streamed = [next(events)]
            assert view().waiting == 1
            lane.stub.resume_rule(hold.rule_id)
            streamed += events
        assert (view().matched, view().waiting) == (1, 0)
    assert streamed[-1] == "[DONE]"
    # Every event but the last carries a piece of the reply: the usage the meter
    # asked the model for is not relayed to a client that did not ask.
    pieces = [json.loads(data)["choices"][0]["delta"]["content"] for data in streamed[:-1]]
    assert "".join(pieces) == _stub_reply("count to three")
    # The meter settles a stream after it has ended, so the request's report is
    # awaited before its charge is read.
    reports = poll_until(
        lambda: key_usage_reports(inference_usage_operator, key_id)[reported:], bool,
        bound=SETTLE_BOUND, interval=SETTLE_POLL, what="the streamed request's usage report",
    )
    assert len(reports) == 1, reports
    inference_deal_state.streamed_request_id = reports[0].record.request_id
    key.charge(COUNT_CHARGE)
    lane.holds(key)

    # --- i. The storefront's ledger charges what the authority debited -------
    lane.ledger(key, inference_storefront_admin)

    # --- j. An hour of lane time later, a request is still charged once ------
    # Past the signing skew, so the meter's signed calls are admitted only
    # because it and the service both moved. A blocked skip on a wall-time run.
    if lane_time is None:
        pytest.skip("blocked: an hour forward needs lane time, and the run has none")
    lane_time.reach(lane_time.now() + 3600, fixed_by_agreement=False)
    lane.answered(key, HELLO, charge=HELLO_CHARGE)


def test_inference_metering(
    inference_deal_state: InferenceDealState,
    inference_storefront_admin: SyncStorefrontClient,
    inference_usage_operator: SyncAuthorityClient,
    inference_meter_settle: Callable[..., SettleResult],
    lane: _Lane,
) -> None:
    """What the deal's key is not charged for: a failed answer, and a settle sent twice."""
    # --- a. A request the model server fails is relayed and costs nothing ----
    require_state(inference_deal_state, "key", "topped_up")
    key = inference_deal_state.key
    assert key is not None
    # The ledger before the failure, every charge of the deal in it.
    lane.ledger(key, inference_storefront_admin)
    failure = Rule(
        rule_id="metering-failure", match={"route": "chat"},
        refusal=Refusal(status=500, code="programmed_failure"),
    )
    with lane.reaching_the_model(json.loads(HELLO)), programmed(lane.stub, failure):
        failed = _chat(key.base_url, key.secret, HELLO)
    assert (failed.status_code, failed.json()) == (500, {"error": {
        "message": "refused as programmed", "type": "server_error", "code": "programmed_failure",
    }})
    lane.holds(key)
    failure_report = key_usage_reports(inference_usage_operator, key.key_id)[-1]
    assert (failure_report.record.outcome, int(failure_report.debited)) == ("failed", 0)
    lane.ledger(key, inference_storefront_admin)

    # --- b. The streamed request's settle, sent again, is debited once -------
    require_state(inference_deal_state, "streamed_request_id")
    (report,) = [
        body for body in key_usage_reports(inference_usage_operator, key.key_id)
        if body.record.request_id == inference_deal_state.streamed_request_id
    ]
    assert int(report.debited) == COUNT_CHARGE
    scope = lane.holds(key).scope
    assert scope is not None, "the key read states no scope"
    recorded = report.record.model_dump(include=set(MeasuredUsage.model_fields))

    def settle_again(measured: dict[str, Any]) -> SettleResult:
        return inference_meter_settle(
            key_id=key.key_id, metered_request_id=report.record.request_id, usage=measured,
            service=scope.service, resource_id=scope.resource_id,
        )

    repeated = settle_again(recorded)
    assert (repeated.ok, repeated.duplicate, repeated.charge, repeated.debited, repeated.balance) == (
        True, True, COUNT_CHARGE, COUNT_CHARGE, key.balance,
    ), repeated
    lane.holds(key)
    differing = settle_again({**recorded, "completion_tokens": recorded["completion_tokens"] + 1})
    assert (differing.ok, differing.reason) == (False, "request_mismatch"), differing
    lane.holds(key)
    lane.ledger(key, inference_storefront_admin)
