"""Two sellers of one model: a buyer tells them apart, and deals with each.

    derive each storefront's listing → search by model, by a rate bound, by the
    second's quantization, and by the one-seller deal's own query
    → buy a key from each, each delivering its own seller's address
    → the first seller's key is refused at the second's meter
    → one request at each seller, each charged that seller's literal

The second seller (``compose.inference-lane.yml``) is a whole one: an inference
service, a metering service and a storefront of its own, with the first seller's
registry, chain and model stub. It offers the first's model, under the same
names and in the same asset, at another quantization and higher token rates.

A key's balance is the buyer's own read of its keys at the storefront that sold
it, and each charge a literal worked out from the stub's token table and that
seller's rates. A stage that deals with one seller reads the other's key too,
since what keeps the two apart is each one's own authority.
"""

from __future__ import annotations

import dataclasses
from typing import NamedTuple

import pytest
from storefront_client import SyncStorefrontClient

from tests.e2e.roles.buyer_cli import BuyerCli
from tests.e2e.roles.helpers.inference_lane import (
    HELLO,
    HELLO_CHARGE,
    LANE_TOKEN,
    MILLION_PROMPT_TOKENS,
    MODEL_QUERY,
    SERVED_MODEL,
    BoughtKey,
    KeyReads,
    buy_credits,
    derived_listings,
)
from tests.e2e.roles.scenarios.inference.conftest import lane_setting

pytestmark = [
    pytest.mark.usefixtures("storefront_loops_held", "registry_loops_held"),
    pytest.mark.e2e_inference_two_sellers,
]

MODEL = 'model_id="arkhai/stub-instruct"'
#: The first seller's prompt rate, which the second's is above.
RATE_BOUND = f"{MODEL} option_asset in [{LANE_TOKEN}] prompt_rate<={MILLION_PROMPT_TOKENS}"
SECOND_S_QUANTIZATION = f"{MODEL} quantization in [int8]"

# What the second seller charges HELLO, which the stub answers with 12 prompt and 5
# completion tokens, at 300000000000000.25 a prompt token and 3000000000000000 a
# completion token (``storefront.inference.lane-second.toml``):
# 12 * 300000000000000.25 + 5 * 3000000000000000 = 3600000000000003 + 15000000000000000.
SECOND_HELLO_CHARGE = 18_600_000_000_000_003

#: Each covers what its seller admits HELLO on, its 95 bytes and 8 completion
#: tokens: 25500000000000024 at the first's rates, and at the second's
#: 95 * 300000000000000.25 + 8 * 3000000000000000, rounded up, 52500000000000024.
FIRST_QUANTITY = 40_000_000_000_000_000
SECOND_QUANTITY = 60_000_000_000_000_000


class Listed(NamedTuple):
    """The listing each seller publishes of the model, by its id, and every one either publishes."""

    first: str
    second: str
    every: frozenset[str]


@pytest.fixture(scope="module")
def listed(
    storefront_loops_held,
    inference_storefront_admin: SyncStorefrontClient,
    second_inference_storefront_admin: SyncStorefrontClient,
) -> Listed:
    """Both sellers' listings, derived and published by a step at each storefront.

    Held before it derived any, a storefront publishes none until it is stepped,
    so no stage rests on what its timers did before the module.
    """
    first, second = (
        derived_listings(admin) for admin in (inference_storefront_admin, second_inference_storefront_admin)
    )
    (of_first,), (of_second,) = (
        [listing.listing_id for listing in listings
         if listing.listing_resource.get("served_model_name") == SERVED_MODEL]
        for listings in (first, second)
    )
    return Listed(of_first, of_second, frozenset(listing.listing_id for listing in [*first, *second]))


def test_a_buyer_tells_two_sellers_of_one_model_apart(
    inference_buyer_cli: BuyerCli, listed: Listed, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The registry's filters are the buyer's comparison: nothing ranks the sellers."""
    # Wide enough that the table prints each listing's id whole.
    monkeypatch.setenv("COLUMNS", "240")

    def found(query: str) -> set[str]:
        search = inference_buyer_cli.run(["inference", "listing", "list", "--resource", query], timeout=60.0)
        assert search.returncode == 0, f"listing list: {search.stderr()[-2000:]}"
        return {listing for listing in listed.every if listing in search.stdout()}

    assert found(MODEL) == {listed.first, listed.second}
    assert found(RATE_BOUND) == {listed.first}
    assert found(SECOND_S_QUANTIZATION) == {listed.second}
    assert found(MODEL_QUERY) == {listed.first}


def _bought(cli: BuyerCli, query: str, quantity: int) -> BoughtKey:
    run = buy_credits(cli, "--new-key", quantity=quantity, query=query)
    run.wait_for_event("credentials_delivered", timeout=10.0)
    delivered = cli.credentials("inference", run.run_id)
    return BoughtKey(
        key_id=delivered["key_id"], secret=delivered["secret"], base_url=delivered["base_url"], balance=quantity,
    )


def test_a_buyer_deals_with_each_of_two_sellers(
    inference_buyer_cli: BuyerCli,
    listed: Listed,
    inference_buyer_keys,
    second_inference_buyer_keys,
    model_stub,
) -> None:
    """A key from each seller is served, refused and charged by its own seller alone."""
    at_first = KeyReads(keys=inference_buyer_keys, stub=model_stub)
    at_second = KeyReads(keys=second_inference_buyer_keys, stub=model_stub)

    # --- a. A purchase from each delivers its own seller's address ------------
    first = _bought(inference_buyer_cli, RATE_BOUND, FIRST_QUANTITY)
    second = _bought(inference_buyer_cli, SECOND_S_QUANTIZATION, SECOND_QUANTITY)
    assert (first.base_url.rstrip("/"), second.base_url.rstrip("/")) == (
        lane_setting("INFERENCE.METER_URL").rstrip("/") + "/v1",
        lane_setting("INFERENCE_SECOND.METER_URL").rstrip("/") + "/v1",
    )
    at_first.holds(first)
    at_second.holds(second)

    # --- b. One seller's key is no key at the other's meter -------------------
    # The second's authority holds no such key, so the answer names no purchase.
    astray = dataclasses.replace(first, base_url=second.base_url)
    at_first.refused(astray, HELLO, status=401, answer={"error": "invalid_api_key"})
    at_second.holds(second)

    # --- c. A request at each is charged that seller's rates, to its own key --
    at_first.answered(first, HELLO, charge=HELLO_CHARGE)
    at_second.holds(second)
    at_second.answered(second, HELLO, charge=SECOND_HELLO_CHARGE)
    at_first.holds(first)
