"""An option that is not request-priced is refused at derivation, naming its rate, and nothing is published."""

from __future__ import annotations

import pytest

from tests.cards import clause
from tests.integration.conftest import derive, offer, running, set_offers


@pytest.mark.parametrize(
    "priced,rate",
    [
        (clause("1", million_completion_tokens="5"), "million_completion_tokens"),
        (clause("0"), "request"),
        (clause("0.5"), "request"),
    ],
    ids=["per-token", "free-request", "fractional-request"],
)
async def test_an_option_not_request_priced_is_refused_naming_its_rate(
    storefront, quota_site, registries, monkeypatch, priced, rate
):
    set_offers(offer(settlement_clauses=[priced]))
    async with running(monkeypatch) as clients:
        report = await derive(clients.admin)
        listings = await clients.public.list_listings()

    (refused,) = report["actions"]
    assert refused["reason"] == "payload_unbuildable"
    assert f"usage rate {rate}" in refused["error"]
    assert listings.listings == []
    assert registries.published == []


async def test_a_request_rate_beyond_the_json_safe_range_publishes(
    storefront, quota_site, registries, monkeypatch
):
    # 0.01 of an 18-decimal token per request: past 2**53-1 base units.
    set_offers(offer(request=str(10**16)))
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listings = await clients.public.list_listings(status="open")

    (listing,) = listings.listings
    (option,) = listing.extra["settlement_options"]
    assert {"per": "request", "value": str(10**16)} in option["price"]["usage"]
    assert len(registries.published) == 1
