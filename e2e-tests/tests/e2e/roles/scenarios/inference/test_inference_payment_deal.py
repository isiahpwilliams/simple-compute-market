"""An inference key bought and topped up by card, then its first purchase reversed by a ruling.

    discover → negotiate (arkhai.payments.v1) → approve → receipt-gated issuance
             → use through the meter → top up by card → use again
             → `keys` keeps the key's usage reports
             → `dispute` files a case on the first purchase
             → the operator rules the first purchase reversed whole
             → one reconciliation cycle cancels what that purchase left unspent,
               and the second purchase's allowance stays

The buyer is a wallet-free Ed25519 identity with only Arkhai payments enabled,
so selection cannot fall back to Alkahest. Usage is drawn from the oldest
purchase first, so every request before the ruling is charged to the first,
and what is left after its reversal is exactly what the second bought.

The scenario makes the operator's decision at the mediation double, which
reverses the payment at the payments double, so it needs the lane's own
doubles and is blocked without them before it buys anything. The storefront's loops are held for the module. Each cycle the scenario
reads an effect of, it steps.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import pytest
from lane_double_controls import Ruling
from market_arkhai_payments import ArkhaiPaymentsConfig
from market_identity import IdentityScheme

from tests.e2e.roles.buyer_cli import BuyerCli, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.compute_deal import advance_storefront, assert_storefront_loops_held
from tests.e2e.roles.helpers.domain_deal import (
    DealStage,
    DomainDealState,
    ordered_events,
    require_state,
)
from tests.e2e.roles.helpers.lane_doubles import LaneDoubleRules
from tests.e2e.roles.helpers.mediation import (
    buyer_dispute_credential_toml,
    buyer_mediation_environment,
    configured_mediation,
)
from tests.e2e.roles.helpers.payments import (
    buyer_payments_client,
    buyer_payments_environment,
    configured_payments,
    payment_config_toml,
    payment_setting,
)
from tests.e2e.roles.scenarios.inference.conftest import (
    STUB_USAGE,
    assert_answered,
    buy_credits,
    chat,
    derive_lane_listings,
    lane_registry_pins,
    lane_setting,
)

log = logging.getLogger(__name__)

pytestmark = [
    # The payments target first, so a run without one is a blocked skip before
    # the storefront is held or the doubles' evidence is read.
    pytest.mark.usefixtures(
        "payments_config", "storefront_loops_held", "lane_doubles_evidence", "lane_double_rules",
    ),
    pytest.mark.e2e_inference_payment_deal,
]

#: What the lane's card option charges a million tokens of each kind, in
#: credits: its rates in ``storefront.inference.lane.toml``, one base unit a credit.
PROMPT_RATE = 75_000
COMPLETION_RATE = 300_000
#: The model, and an option in the asset the payments double admits.
MODEL_QUERY = (
    'model_id="arkhai/stub-instruct" option_asset in ["USD/6"] '
    f"prompt_rate<={PROMPT_RATE} completion_rate<={COMPLETION_RATE}"
)
#: What each answer is charged: the usage the model stub reports, at those
#: rates, rounded up once to a whole credit.
REQUEST_CHARGE = math.ceil(
    Fraction(
        STUB_USAGE["prompt_tokens"] * PROMPT_RATE + STUB_USAGE["completion_tokens"] * COMPLETION_RATE,
        10**6,
    )
)
#: One dollar, then half of one.
FIRST_PURCHASE = 1_000_000
SECOND_PURCHASE = 500_000


@dataclass
class _Key:
    """The bought key, as its stages learn of it."""

    secret: str | None = None
    base_url: str | None = None
    answered: int = 0
    topped_up: bool = False
    ledger_read: bool = False
    case_ref: str | None = None
    reversed: bool = False

    def call(self) -> None:
        """One completion, answered, and charged like every other."""
        assert_answered(
            chat(str(self.base_url), str(self.secret), model=lane_setting("INFERENCE.SERVED_MODEL_NAME"))
        )
        self.answered += 1

    @property
    def charged(self) -> int:
        return self.answered * REQUEST_CHARGE


@pytest.fixture(scope="module")
def payments_config() -> ArkhaiPaymentsConfig:
    """The trusted payments target, or a blocked scenario when it is not ready.

    The lane's own settings are checked first and fail when absent.
    """
    lane_setting("INFERENCE.REGISTRY_URL")
    lane_setting("INFERENCE.STOREFRONT_URL")
    return configured_payments()


@pytest.fixture(scope="module")
def card_buyer_cli(payments_config, buyer_cli_binary, tmp_path_factory) -> BuyerCli:
    mediation = configured_mediation()
    pins = lane_registry_pins()
    return create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("inference_card_buyer_cli"),
        domain_identity="inference.v1",
        marketplace_scheme=IdentityScheme.ED25519,
        marketplace_credential=str(payment_setting("BUYER_MARKETPLACE_CREDENTIAL")),
        registries=[url for url, _ in pins],
        registry_authorities=dict(pins),
        credential_variable="ARKHAI_E2E_PAYMENT_BUYER_MARKETPLACE_CREDENTIAL",
        credential_environment={
            **buyer_payments_environment(payments_config),
            **buyer_mediation_environment(mediation),
        },
        toml_sections=(
            "[Settlement]",
            "schema_version = 1",
            'priority = ["arkhai.payments.v1"]',
            "",
            *payment_config_toml(payments_config),
            "",
            "[inference]",
            f"payer_account = {_toml_quote(str(payment_setting('BUYER_ACCOUNT')))}",
            "",
            *buyer_dispute_credential_toml(mediation),
            "",
        ),
    )


@pytest.fixture(scope="module")
def deal() -> DomainDealState:
    return DomainDealState(domain_identity="inference.v1")


@pytest.fixture(scope="module")
def key() -> _Key:
    return _Key()


def _read_keys(buyer: BuyerCli, key_id: str) -> tuple[dict[str, Any], list[str]]:
    """The key as `market inference keys` shows it, and what the command says of the read."""
    shown = buyer.run(["inference", "keys", "--json"], timeout=60.0)
    assert shown.returncode == 0, shown.stderr()
    (storefront,) = json.loads(shown.stdout())["storefronts"]
    (read,) = [entry for entry in storefront["keys"] if entry["key_id"] == key_id]
    return read, storefront.get("notes", [])


def _figures(read: dict[str, Any]) -> dict[str, int]:
    return {name: int(amount) for name, amount in read["ledger"].items()}


def test_a_key_is_bought_by_card_after_a_verified_receipt(
    card_buyer_cli: BuyerCli, deal: DomainDealState, key: _Key, inference_storefront_admin,
) -> None:
    derive_lane_listings(inference_storefront_admin)
    buy = buy_credits(card_buyer_cli, "--new-key", quantity=FIRST_PURCHASE, query=MODEL_QUERY)
    lifecycle = ordered_events(
        buy.read_events(),
        "discover",
        "negotiation_started",
        "negotiation_completed",
        "payment_approved",
        "settlement_submitted",
        "credentials_delivered",
        "run_ended",
    )
    deal.complete(DealStage.DISCOVERY, listing_id=str(lifecycle[1]["listing_id"]))
    deal.complete(DealStage.NEGOTIATION, negotiation_id=str(lifecycle[-1]["negotiation_id"]))
    deal.complete(DealStage.SETTLEMENT, settlement_id=str(lifecycle[3]["transaction_id"]))
    credentials = card_buyer_cli.credentials("inference", buy.run_id)
    key.secret, key.base_url = credentials["secret"], credentials["base_url"]
    assert int(credentials["balance"]) == FIRST_PURCHASE
    deal.complete(
        DealStage.DELIVERY,
        fulfillment_ref=str(lifecycle[-1]["fulfillment_uid"]),
        delivery={"key_id": credentials["key_id"]},
    )
    key.call()
    key.call()


def test_the_key_is_topped_up_by_a_second_card_purchase(
    card_buyer_cli: BuyerCli, deal: DomainDealState, key: _Key,
) -> None:
    require_state(deal, "delivery")
    topup = buy_credits(
        card_buyer_cli, "--key-id", deal.delivery["key_id"], quantity=SECOND_PURCHASE, query=MODEL_QUERY
    )
    topped = topup.wait_for_event("credentials_delivered", timeout=10.0)
    assert topped["key_id"] == deal.delivery["key_id"]
    assert int(topped["balance"]) == FIRST_PURCHASE + SECOND_PURCHASE - key.charged
    key.topped_up = True
    key.call()


def test_reading_the_key_keeps_its_usage_reports(
    card_buyer_cli: BuyerCli, deal: DomainDealState, key: _Key, inference_storefront_admin,
) -> None:
    """Once the storefront's ledger holds the authority's reports, the buyer's read keeps one for each request."""
    require_state(deal, "delivery")
    require_state(key, "topped_up")
    assert_storefront_loops_held(inference_storefront_admin)
    advance_storefront(inference_storefront_admin, "usage-ledger")

    read, notes = _read_keys(card_buyer_cli, deal.delivery["key_id"])

    assert notes == [f"{deal.delivery['key_id']}: kept {key.answered} new usage reports"]
    bought = FIRST_PURCHASE + SECOND_PURCHASE
    assert _figures(read) == {
        "purchased": bought, "charged": key.charged, "cancelled": 0, "remaining": bought - key.charged,
    }
    key.ledger_read = True


def test_the_buyer_files_a_case_on_the_first_purchase(
    card_buyer_cli: BuyerCli, deal: DomainDealState, key: _Key,
) -> None:
    require_state(deal, "negotiation_id", "delivery")
    require_state(key, "ledger_read")
    asked = {"effects": [{"kind": "reverse", "part": 0, "amount": str(FIRST_PURCHASE)}]}
    filed = card_buyer_cli.run([
        "inference", "dispute", str(deal.negotiation_id),
        "--claim", "The model answered nothing I could use.",
        "--outcome", json.dumps(asked),
        "--json",
    ], timeout=90.0)
    assert filed.returncode == 0, filed.stderr()
    answer = json.loads(filed.stdout())
    assert answer["status"] == "accepted", answer
    assert [part["status"] for part in answer["parts"]] == ["held"], answer
    assert answer["reports"] == key.answered, answer
    key.case_ref = answer["case_ref"]


def test_the_operator_reverses_the_first_purchase_whole(
    card_buyer_cli: BuyerCli,
    deal: DomainDealState,
    key: _Key,
    payments_config: ArkhaiPaymentsConfig,
    lane_double_rules: LaneDoubleRules,
    inference_storefront_admin,
) -> None:
    """The ruling moves the money alone: the key keeps its allowance until the storefront reads it."""
    require_state(deal, "settlement_id")
    require_state(key, "case_ref", "topped_up")
    # Held, so the unchanged balance below is the ruling's and not a timer's yet to fire.
    assert_storefront_loops_held(inference_storefront_admin)
    ruled = lane_double_rules.controls["mediation"].decide(str(key.case_ref), Ruling(
        basis="operator", delivery_end=False, close=True,
        effects=[{"kind": "reverse", "part": 0, "amount": str(FIRST_PURCHASE)}],
    ))
    assert ruled.state == "closed", ruled
    with buyer_payments_client(payments_config, str(payment_setting("BUYER_ACCOUNT"))) as client:
        snapshot = client.get_transaction(str(deal.settlement_id)).snapshot
    assert {part.status.value for part in snapshot.parts} == {"reversed"}
    key.reversed = True

    read, _notes = _read_keys(card_buyer_cli, deal.delivery["key_id"])
    assert int(read["balance"]) == FIRST_PURCHASE + SECOND_PURCHASE - key.charged


def test_the_next_reconciliation_cancels_only_the_first_purchases_unused_allowance(
    card_buyer_cli: BuyerCli, deal: DomainDealState, key: _Key, inference_storefront_admin,
) -> None:
    require_state(key, "reversed", "ledger_read")
    assert_storefront_loops_held(inference_storefront_admin)

    advance_storefront(inference_storefront_admin, "payment-reconciliation")

    read, _notes = _read_keys(card_buyer_cli, deal.delivery["key_id"])
    assert int(read["balance"]) == SECOND_PURCHASE
    assert _figures(read) == {
        "purchased": FIRST_PURCHASE + SECOND_PURCHASE,
        "charged": key.charged,
        "cancelled": FIRST_PURCHASE - key.charged,
        "remaining": SECOND_PURCHASE,
    }
    deal.complete(DealStage.TEARDOWN, teardown={"kind": "allowance_cancelled", "case": key.case_ref})
    deal.assert_complete()
    # What the second purchase bought still answers.
    key.call()
    read, _notes = _read_keys(card_buyer_cli, deal.delivery["key_id"])
    assert int(read["balance"]) == SECOND_PURCHASE - REQUEST_CHARGE
