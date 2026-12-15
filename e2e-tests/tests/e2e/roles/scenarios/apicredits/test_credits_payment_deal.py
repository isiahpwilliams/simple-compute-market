"""Full API-credit deal settled through Arkhai payments, then refunded by the seller.

    discover → negotiate (arkhai.payments.v1) → approve → receipt-gated issuance
             → consume → re-drive settlement from the run log → seller refund
             → the credits left unspent are cancelled, and the key is refused

The buyer is a wallet-free Ed25519 identity with only Arkhai payments enabled,
so selection cannot fall back to Alkahest. The scenario needs a reachable
payments service and the credits storefront configured for the same service,
which the API-credit lane runs as its payments double, its derived listing
offering a payment option. An absent external payments target reports blocked;
an unready lane-owned one and invalid lane settings fail. The refund stage signs
as the storefront's own principal through the seller's typed client and reads
the transaction back from the payments service as the payer. What the refund
leaves of the key is read as its buyer reads it, through `market credits keys`,
and as its user meets it, at the sample app. The storefront's loops are held for
the module, so the cancellation is the refund request's own and never a
reconciliation pass's.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from market_arkhai_payments import ArkhaiPaymentsConfig
from market_identity import Identity, IdentityScheme, TrustedIdentitySet, create_signer
from storefront_client import SyncStorefrontClient

from tests.e2e.roles.buyer_cli import BuyerCli, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.compute_deal import assert_storefront_loops_held
from tests.e2e.roles.helpers.domain_deal import (
    DealStage,
    DomainDealState,
    assert_market_run_succeeded,
    ordered_events,
    require_state,
)
from tests.e2e.roles.helpers.payments import (
    buyer_payments_client,
    buyer_payments_environment,
    configured_payments,
    payment_config_toml,
    payment_setting,
)
from tests.e2e.roles.scenarios.apicredits.conftest import (
    derive_lane_listing,
    forecast,
    lane_setting,
)

# The address the lane's route for the sample app registers
# (domains/apicredits/routes.credits.yaml), which the credits service resolves
# at issuance; the listing states none.
ROUTE_ADDRESS = "http://sample-app:8085"

log = logging.getLogger(__name__)

pytestmark = [
    # The payments target first, so a run without one is a blocked skip before
    # the storefront is held or the doubles' evidence is read.
    pytest.mark.usefixtures("payments_config", "storefront_loops_held", "lane_doubles_evidence"),
    pytest.mark.e2e_credits_payment_deal,
]


def _registry_pin(prefix: str) -> tuple[str, dict[str, Any]]:
    url = lane_setting(f"API_CREDITS.{prefix}_URL").rstrip("/")
    return url, {
        "authority": lane_setting(f"API_CREDITS.{prefix}_AUTHORITY_ID"),
        "identities": [
            {
                "scheme": lane_setting(f"API_CREDITS.{prefix}_SCHEME"),
                "identifier": lane_setting(f"API_CREDITS.{prefix}_IDENTIFIER"),
            }
        ],
    }


@pytest.fixture(scope="module")
def payments_config() -> ArkhaiPaymentsConfig:
    """The trusted payments target, or a blocked scenario when it is not ready.

    The lane's own settings are checked first and fail when absent; only the
    payments target, an authority the lane does not supply, blocks the scenario.
    """

    lane_setting("API_CREDITS.REGISTRY_URL")
    lane_setting("API_CREDITS.STOREFRONT_URL")
    return configured_payments()


@pytest.fixture(scope="module")
def payment_buyer_cli(payments_config, buyer_cli_binary, tmp_path_factory) -> BuyerCli:
    compute_registry, compute_pin = _registry_pin("COMPUTE_REGISTRY")
    credits_registry, credits_pin = _registry_pin("REGISTRY")
    section = (
        "[Settlement]",
        "schema_version = 1",
        'priority = ["arkhai.payments.v1"]',
        "",
        *payment_config_toml(payments_config),
        "",
        "[apicredits]",
        f"payer_account = {_toml_quote(str(payment_setting('BUYER_ACCOUNT')))}",
        "",
    )
    return create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("credits_payment_buyer_cli"),
        domain_identity="api_credits.v1",
        marketplace_scheme=IdentityScheme.ED25519,
        marketplace_credential=str(payment_setting("BUYER_MARKETPLACE_CREDENTIAL")),
        registries=(compute_registry, credits_registry),
        registry_authorities={compute_registry: compute_pin, credits_registry: credits_pin},
        credential_variable="ARKHAI_E2E_PAYMENT_BUYER_MARKETPLACE_CREDENTIAL",
        credential_environment=buyer_payments_environment(payments_config),
        toml_sections=tuple(section),
    )


@pytest.fixture(scope="module")
def payment_deal_state() -> DomainDealState:
    return DomainDealState(domain_identity="api_credits.v1")


@pytest.fixture(scope="module")
def payment_run() -> dict:
    return {}


def _balance(buyer: BuyerCli, key_id: str) -> int:
    """The key's current balance, as its buyer reads it from the storefront."""
    shown = buyer.run(["credits", "keys", "--json"], timeout=60.0)
    assert shown.returncode == 0, shown.stderr()
    (balance,) = [
        key["balance"]
        for storefront in json.loads(shown.stdout())["storefronts"]
        for key in storefront["keys"]
        if key["key_id"] == key_id
    ]
    return int(balance)


def test_payment_deal_issues_credits_after_a_verified_receipt(
    payment_buyer_cli: BuyerCli,
    payment_deal_state: DomainDealState,
    payment_run: dict,
    credits_storefront_admin,
) -> None:
    derive_lane_listing(credits_storefront_admin)
    buy = payment_buyer_cli.run([
        "credits", "buy",
        "--quantity", "3",
        "--new-key",
        "--resource", "service_name=weather-api",
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(buy, command="market credits buy (arkhai.payments.v1)")
    events = buy.read_events()
    lifecycle = ordered_events(
        events,
        "discover",
        "negotiation_started",
        "negotiation_completed",
        "payment_approved",
        "settlement_submitted",
        "credentials_delivered",
        "run_ended",
    )
    payment_deal_state.complete(DealStage.DISCOVERY, listing_id=str(lifecycle[1]["listing_id"]))
    payment_deal_state.complete(
        DealStage.NEGOTIATION, negotiation_id=str(lifecycle[-1]["negotiation_id"])
    )
    payment_deal_state.complete(
        DealStage.SETTLEMENT, settlement_id=str(lifecycle[3]["transaction_id"])
    )
    buy.wait_for_event("credentials_delivered", timeout=10.0)
    credentials = payment_buyer_cli.credentials("credits", buy.run_id)
    assert credentials["base_url"].rstrip("/") == ROUTE_ADDRESS
    consumed = forecast(credentials["secret"], credentials["base_url"])
    assert consumed.status_code == 200, consumed.text
    payment_deal_state.complete(
        DealStage.DELIVERY,
        fulfillment_ref=str(lifecycle[-1].get("fulfillment_uid") or credentials["key_id"]),
        delivery={"key_id": credentials["key_id"], "service": "weather-api"},
    )
    payment_run["run_id"] = buy.run_id


def test_settlement_re_driven_from_the_run_log_is_idempotent(
    payment_buyer_cli: BuyerCli,
    payment_deal_state: DomainDealState,
    payment_run: dict,
) -> None:
    """A second buyer settlement from the run log returns the same delivery.

    This proves idempotent re-drive from the buyer's run log; it does not
    restart the storefront or the payments service.
    """
    require_state(payment_deal_state, "settlement_id", "fulfillment_ref")
    again = payment_buyer_cli.run(
        ["credits", "settle", "--from", payment_run["run_id"], "--settlement-timeout", "60"],
        timeout=90.0,
    )
    assert_market_run_succeeded(again, command="market credits settle --from <run>")
    delivered = again.wait_for_event("credentials_delivered", timeout=10.0)
    assert delivered["key_id"] == payment_deal_state.delivery["key_id"]


def test_the_seller_refund_reverses_the_held_payment(
    payment_buyer_cli: BuyerCli,
    payment_deal_state: DomainDealState,
    payments_config: ArkhaiPaymentsConfig,
    credits_storefront_admin,
) -> None:
    require_state(payment_deal_state, "negotiation_id", "settlement_id", "delivery")
    assert_storefront_loops_held(credits_storefront_admin)
    # One of the three credits bought is spent, so the refund leaves two unspent.
    assert _balance(payment_buyer_cli, payment_deal_state.delivery["key_id"]) == 2
    # The seller is the storefront's own principal, so its key is in the scheme
    # the lane pins the storefront under, and the storefront signs as it.
    storefront_principal = Identity(
        scheme=IdentityScheme(lane_setting("API_CREDITS.STOREFRONT_SCHEME")),
        identifier=lane_setting("API_CREDITS.STOREFRONT_IDENTIFIER"),
    )
    seller = create_signer(
        storefront_principal.scheme.value, str(payment_setting("SELLER_MARKETPLACE_CREDENTIAL")),
    )
    assert seller.identity == storefront_principal
    with SyncStorefrontClient(
        lane_setting("API_CREDITS.STOREFRONT_URL"),
        signer=seller,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(identities=(storefront_principal,)),
    ) as storefront:
        refunded = storefront.refund_settlement(payment_deal_state.negotiation_id)
    assert refunded.status == "refunded"
    assert refunded.settlement_ref == payment_deal_state.settlement_id

    with buyer_payments_client(payments_config, str(payment_setting("BUYER_ACCOUNT"))) as client:
        snapshot = client.get_transaction(payment_deal_state.settlement_id).snapshot
    assert {part.status.value for part in snapshot.parts} == {"reversed"}
    payment_deal_state.complete(
        DealStage.TEARDOWN,
        teardown={"kind": "payment_reversed", "transaction": payment_deal_state.settlement_id},
    )
    payment_deal_state.assert_complete()


def test_the_refund_cancels_the_credits_left_unspent(
    payment_buyer_cli: BuyerCli,
    payment_deal_state: DomainDealState,
    payment_run: dict,
) -> None:
    """The two credits left unspent are gone, and the key buys nothing more.

    The refund attempts the cancellation before it answers, and the lane's sample
    app verifies every request, so nothing here waits. A cancellation that failed
    would be a held reconciliation pass's to finish, and fails this stage.
    """
    require_state(payment_deal_state, "delivery", "teardown")

    assert _balance(payment_buyer_cli, payment_deal_state.delivery["key_id"]) == 0
    credentials = payment_buyer_cli.credentials("credits", payment_run["run_id"])
    refused = forecast(credentials["secret"], credentials["base_url"])
    assert refused.status_code == 402, refused.text
    assert refused.json()["error"] == "insufficient_credits"
