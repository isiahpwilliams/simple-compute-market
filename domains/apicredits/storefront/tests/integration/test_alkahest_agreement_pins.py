"""An API-credits Alkahest acceptance, pinned to its recorded bytes.

API credits publishes its accepted escrows beside the Alkahest options compiled
from them, so its listing is its own negotiation listing: the seller's
Agreement settles under the option its escrow path synthesizes from the
proposal, and the buyer records the listing's release conditions as published.
Both are pinned, byte for byte, to ``tests/fixtures/alkahest_agreement_pins.json``.

The storefront's negotiation and listing routes, admitted as the storefront
admits them, run over a temporary SQLite database through the canonical
client, with fixed signers, a listing seeded with fixed timestamps, and a fixed
injected instant the client and the storefront share. The container's store,
negotiation runtime and signer are this database's, the runtime's and the test
seller's; the chain configuration names the development address book; the
capacity snapshot and key lookups are controlled at the seams they resolve
through. The negotiation's identifier is the one value the runtime draws at
random, so the pinned bytes name it by a placeholder.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import injected_time
import market_policy.negotiation_thread as thread_module
import pytest
from apicredits_storefront.container import storefront_sqlite_client
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.migrate import CHAIN
from apicredits_storefront.server import build_api_credit_negotiation_runtime
from arkhai_api_buying_alkahest.stage import AlkahestBuyerStage
from arkhai_api_selling.migrations import migrate_storefront_database
from fastapi import FastAPI
from injected_time import InjectedTime
from market_alkahest import ALKAHEST_MECHANISM_ID
from market_core.schemas import SettlementOption, derive_settlement_option_id
from market_identity import TrustedIdentitySet
from market_policy.identity import Identity
from market_policy.negotiation_thread import get_thread_store
from storefront_client import StorefrontClient

import apicredits_storefront.container as container
from apicredits_storefront.controllers.listings_controller import (
    router as listings_router,
)
from apicredits_storefront.controllers.negotiate_controller import (
    router as negotiate_router,
)
from tests.admission import admitted
from tests._settings_overrides import settings_overrides
from tests.credit_routes import OPENAPI_URL
from tests.integration.credit_negotiation import (
    BUYER_SIGNER,
    CONDITION,
    ESCROW,
    SELLER_PRINCIPAL,
    SELLER_SIGNER,
    SERVICE,
    TOKEN,
    anvil_chain,
    terms,
)
from tests.listing_bindings import upsert_bound_listing

PINS = Path(__file__).parents[1] / "fixtures" / "alkahest_agreement_pins.json"
#: The placeholder the pinned Agreement bytes hold for the negotiation's identifier.
NEGOTIATION_ID = "<negotiation_id>"
#: 2026-01-01T00:00:00Z, the instant the client signs at and the storefront accepts at.
INSTANT = 1_767_225_600
LISTED_AT = "2026-01-01T00:00:00"
LISTING_ID = "L-pinned"
_DOMAIN = get_market_domain_contract()


_ESCROW = {
    "chain_name": "anvil",
    "escrow_address": ESCROW,
    "literal_fields": {"token": TOKEN},
    "rates": [{"field": "amount", "per": "token", "value": "100"}],
}


def _published_option() -> dict:
    """The Alkahest option the storefront compiles from its accepted escrow,
    under the escrow's release condition."""
    price = {"asset": TOKEN, "rates": _ESCROW["rates"]}
    settlement = {"schema": ALKAHEST_MECHANISM_ID, "accepted_escrow": {**_ESCROW, "demand": CONDITION}}
    return SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement),
        price=price,
        settlement=settlement,
    ).model_dump(mode="json", exclude_none=True)


@pytest.fixture
def instant():
    """The process time source, fixed at ``INSTANT`` for the client and the storefront."""
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=INSTANT))
    yield
    injected_time.install(before)


@pytest.fixture
async def store(tmp_path, instant):
    """A migrated storefront database holding one listing listed at ``LISTED_AT``."""
    path = str(tmp_path / "credits-storefront.db")
    migrate_storefront_database(CHAIN, path)
    client = storefront_sqlite_client(db_path=path)
    thread_module._thread_store = None
    get_thread_store(sqlite_client=client, identity=Identity(agent_url="http://test-seller:8002"))
    await upsert_bound_listing(
        client,
        listing_id=LISTING_ID,
        status="open",
        created_at=LISTED_AT,
        updated_at=LISTED_AT,
        listing_resource={
            "kind": "api_credits.v1",
            "service_name": SERVICE,
            "openapi_url": OPENAPI_URL,
            "resource_id": "svc-quota",
            "capacity_site_id": "tokens",
            "offering_mode": "api_credits",
        },
        accepted_escrows=[_ESCROW],
        settlement_options=[_published_option()],
        demands=[CONDITION],
        fulfillment_resource=None,
        max_duration_seconds=None,
        storefront_url="http://test-seller:8002",
        seller_principal=SELLER_PRINCIPAL,
    )
    with anvil_chain():
        yield client
    thread_module._thread_store = None


@pytest.fixture
async def storefront(store, fake_capacity, key_records, monkeypatch):
    """The served negotiation and listing routes over ``store``, with the runtime
    the storefront builds."""
    monkeypatch.setattr(container, "resolved_sqlite_client", store)
    monkeypatch.setattr(
        container, "resolved_negotiation_runtime", build_api_credit_negotiation_runtime(_DOMAIN)
    )
    monkeypatch.setattr(container, "resolved_marketplace_signer", SELLER_SIGNER)
    app = FastAPI()
    app.include_router(negotiate_router)
    app.include_router(listings_router)
    with settings_overrides(
        **{
            "identity.scheme": "ed25519",
            "identity.identifier": SELLER_SIGNER.identity.identifier,
        }
    ):
        yield SimpleNamespace(app=admitted(app), db=store)


def _buyer(app) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=BUYER_SIGNER,
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


async def _accepted(app) -> tuple[bytes, dict, dict]:
    """The Agreement bytes, with the negotiation's identifier replaced by the
    placeholder, the buyer's release-conditions record, and the response."""
    async with _buyer(app) as buyer:
        # The published listing's accepted escrows and demands, as the buyer reads them.
        listing = (await buyer.get_listing(LISTING_ID)).extra
        # Three credits at the escrow's listed 100 per credit, accepted as listed.
        response = await buyer.negotiate_new(
            listing_id=LISTING_ID,
            initial_amount=300,
            provision_terms=terms(3).model_dump(mode="json"),
            chain_name="anvil",
            escrow_address=ESCROW,
            proposal_fields={"token": TOKEN},
            literal_fields={"token": TOKEN},
            rates=[{"field": "amount", "per": "token", "value": "100"}],
            demands=[CONDITION],
            escrow_expiration_unix=1_800_000_000,
        )
    agreement = base64.b64decode(response["agreement_bytes"])
    negotiation_id = response["negotiation_id"].encode("utf-8")
    return (
        agreement.replace(negotiation_id, NEGOTIATION_ID.encode("utf-8")),
        AlkahestBuyerStage().listing_record(listing),
        response,
    )


async def test_an_api_credits_purchase_is_accepted_through_its_escrow(storefront):
    pins = json.loads(PINS.read_text(encoding="utf-8"))

    agreement, release_conditions, response = await _accepted(storefront.app)

    assert response["action"] == "accept"
    assert json.loads(agreement)["negotiation_id"] == NEGOTIATION_ID
    assert agreement == pins["agreement"].encode("utf-8")
    assert json.dumps(release_conditions, sort_keys=True) == pins["release_conditions"]
