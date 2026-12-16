"""Settings and clients shared by the API-credit lane's scenarios."""

from __future__ import annotations

import httpx
import pytest
from market_identity import Identity, TrustedIdentitySet, create_signer
from storefront_client import SyncStorefrontClient

from e2e_harness.settings import settings
from tests.e2e.roles.helpers import compute_deal


def lane_setting(name: str) -> str:
    """One API-credit lane setting, failing the scenario when it is absent.

    The lane supplies its own configuration, so a missing value is a broken
    lane, not a scenario to skip: in this lane a skip would leave nothing
    passing and the run green. Only an external authority the lane does not
    supply, such as a payments target, may block a scenario.
    """
    value = str(settings.get(name, "") or "").strip()
    if not value:
        pytest.fail(f"API-credit lane setting {name} is not configured")
    return value


def forecast(secret: str, base_url: str) -> httpx.Response:
    """One call of the gated sample app, the service the credits buy, under a key's secret."""
    with httpx.Client(timeout=15) as client:
        return client.get(
            f"{base_url.rstrip('/')}/api/forecast",
            headers={"Authorization": f"Bearer {secret}"},
        )


def derive_lane_listing(credits_storefront_admin) -> None:
    """Step the storefront's chain probe and then a derivation pass, so discovery
    reads the listing derived from the lane's route instead of racing the
    derivation's timer."""
    compute_deal.advance_storefront(credits_storefront_admin, "alkahest-chain-probe")
    compute_deal.advance_storefront(credits_storefront_admin, "listing-derivation")
    listings = credits_storefront_admin.list_listings(status="open").listings
    services = [listing.listing_resource.get("service_name") for listing in listings]
    assert services == ["weather-api"], f"no listing was derived from the lane's route: {listings}"
    assert listings[0].listing_resource.get("base_url") is None, listings[0].listing_resource


@pytest.fixture(scope="module")
def credits_storefront_admin():
    """The credits storefront's administrator, which steps its loops."""
    client = SyncStorefrontClient(
        lane_setting("API_CREDITS.STOREFRONT_URL"),
        create_signer(
            lane_setting("API_CREDITS.STOREFRONT_ADMIN_SCHEME"),
            lane_setting("API_CREDITS.STOREFRONT_ADMIN_CREDENTIAL"),
        ),
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(
            identities=(
                Identity(
                    scheme=lane_setting("API_CREDITS.STOREFRONT_SCHEME"),
                    identifier=lane_setting("API_CREDITS.STOREFRONT_IDENTIFIER"),
                ),
            )
        ),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def storefront_loops_held(credits_storefront_admin):
    """The credits storefront's lifecycle loops, held for the module, which steps
    the derivation itself before it discovers a listing."""
    with compute_deal.storefront_loops_held(credits_storefront_admin) as held:
        yield held
