"""An inference listing sold by card: its option, its purchase, and its reversal.

The storefront runs through its lifespan and its typed client, with Arkhai
payments beside Alkahest. Beyond it, the payments service is the payments kit's
fake, injected at the seller stage, and the chain and the inference authority
are scripted as ``deal_parties`` composes them, but for the one case that meters
its key at the running inference service. A dispute authority's ruling
reaches the payments service as the event it records there. Every key, account
and address is a deterministic development value, never used on a public
network.
"""

from __future__ import annotations

from typing import Any

import pytest
from arkhai_api_contracts.models import KeyLedger
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt
from market_identity import Ed25519Signer
from storefront_client import StorefrontClientError

from tests.cards import CARD_USAGE, DISPUTE_ACCOUNT, clause, payment_clause
from tests.integration.conftest import (
    PAYMENTS_SIGNER,
    derive,
    dispute_authority,
    offer,
    open_listing,
    payments_settlement,
    replaced,
    set_offers,
)
from tests.integration.deal_parties import (
    QUANTITY,
    Parties,
    ScriptedChain,
    provision_terms,
    read_keys,
    running,
)
from tests.integration.issuance_authority import ROUTE_ADDRESS, ScriptedAuthority
from tests.integration.running_authority import RunningAuthority

PAYER = "11111111-1111-4111-8111-111111111111"
PAYMENTS = "arkhai.payments.v1"


@pytest.fixture
def sold_by_card(storefront):
    """The seller's configuration with payments on and a dispute authority of its own."""
    with replaced(settlement=payments_settlement(), dispute=[dispute_authority()]):
        yield storefront


async def _payment_listing(parties: Parties) -> tuple[Any, dict[str, Any]]:
    """The listing of an offer sold in the chain's token and by card, and its payment option."""
    set_offers(offer(settlement_clauses=[clause(), payment_clause()]))
    await derive(parties.admin)
    listing = await open_listing(parties.public)
    (option,) = [
        option for option in listing.extra["settlement_options"]
        if option["settlement"]["schema"] == PAYMENTS
    ]
    return listing, option


async def _accepted(parties: Parties) -> tuple[dict[str, Any], dict[str, Any]]:
    """An accepted purchase of ``QUANTITY`` credits through the listing's payment
    option, and the listing's resource."""
    listing, option = await _payment_listing(parties)
    opened = await parties.buyer.negotiate_new(
        listing_id=listing.listing_id,
        initial_amount=QUANTITY,
        provision_terms=provision_terms(),
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": PAYMENTS, "payer_account": PAYER},
            "expiration_unix": 1_900_000_000,
        },
        selection_only=True,
    )
    assert opened["action"] == "accept"
    return opened, listing.listing_resource


def _approve(payments: FakePaymentsClient, opened: dict[str, Any], *, signer: Ed25519Signer = PAYMENTS_SIGNER) -> None:
    """The buyer's approval: the payments service holds the mandate and serves its receipt, signed by ``signer``."""
    mandate = opened["settlement_data"]["mandate"]
    payments.serve(build_signed_receipt(signer=signer, mandate=mandate), mandate=mandate)


def _reverse_wholly(payments: FakePaymentsClient, opened: dict[str, Any]) -> None:
    """The dispute authority's ruling, as the payments service records the reverse it applies."""
    payments.submit(opened["settlement_data"]["transaction_id"], {
        "account": DISPUTE_ACCOUNT, "requestId": "ruling-1",
        "event": {"kind": "reverse", "part": 0, "amount": str(QUANTITY), "payload": {"case_ref": "case-1"}},
    })


async def test_an_offers_payment_clause_publishes_its_option_with_its_usage_rates(
    sold_by_card, registries, monkeypatch
):
    async with running(monkeypatch, ScriptedChain(), ScriptedAuthority(), FakePaymentsClient()) as parties:
        listing, option = await _payment_listing(parties)

    assert {item["settlement"]["schema"] for item in listing.extra["settlement_options"]} == {
        "alkahest.v1", PAYMENTS,
    }
    assert option["price"]["asset"] == "USD/2"
    assert option["price"]["usage"] == CARD_USAGE
    assert option["lifecycle"]["adjudication"]["dispute"]["account"] == DISPUTE_ACCOUNT
    assert len(registries.published) == 1


async def test_a_card_purchase_issues_its_key_once_its_signed_receipt_verifies(
    sold_by_card, registries, monkeypatch
):
    authority, payments = ScriptedAuthority(), FakePaymentsClient()
    async with running(monkeypatch, ScriptedChain(), authority, payments) as parties:
        opened, listing_resource = await _accepted(parties)
        negotiation_id = opened["negotiation_id"]
        unpaid = await parties.buyer.settle_agreement(negotiation_id)
        _approve(payments, opened, signer=Ed25519Signer(b"\x08" * 32))
        with pytest.raises(StorefrontClientError) as forged:
            await parties.buyer.settle_agreement(negotiation_id)
        issued_unproven = list(authority.requests)

        _approve(payments, opened)
        settled = await parties.buyer.settle_agreement(negotiation_id)
        status = await parties.buyer.get_settle_status(negotiation_id)
        (key,) = (await read_keys(parties)).keys

    assert (unpaid.status, unpaid.retryable) == ("pending", True)
    assert forged.value.status_code == 409
    assert issued_unproven == []
    assert settled.status == "ready"
    (issued,) = authority.requests
    assert (issued["service"], issued["quantity"]) == ("stub-instruct", QUANTITY)
    # The key is pinned to the option the buyer paid through.
    assert issued["accepted_terms"]["price"]["asset"] == "USD/2"
    assert issued["accepted_terms"]["price"]["usage"] == CARD_USAGE
    delivered = status.tenant_credentials
    assert (delivered["secret"], delivered["base_url"]) == ("ik_new.s3cret", ROUTE_ADDRESS)
    assert delivered["materialization"]["listing_resource"]["served_model_name"] == listing_resource["served_model_name"]
    assert (key.key_id, key.balance) == ("ik_new", QUANTITY)


async def test_a_rulings_whole_reverse_cancels_the_purchases_unused_allowance_once(
    sold_by_card, registries, monkeypatch
):
    authority, payments = ScriptedAuthority(), FakePaymentsClient()
    async with running(monkeypatch, ScriptedChain(), authority, payments) as parties:
        opened, _ = await _accepted(parties)
        _approve(payments, opened)
        await parties.buyer.settle_agreement(opened["negotiation_id"])
        (grant,) = [sent["fulfillment_id"] for sent in authority.requests]
        authority.consume("ik_new", 15)
        authority.unused[grant] = QUANTITY - 15
        _reverse_wholly(payments, opened)

        first = await parties.admin.admin_run_lifecycle_cycle("payment-reconciliation")
        second = await parties.admin.admin_run_lifecycle_cycle("payment-reconciliation")
        (key,) = (await read_keys(parties)).keys

    assert [done["reversals_attempted"] for done in (first, second)] == [1, 0]
    assert [(sent, body["reason"]) for sent, body in authority.cancellations] == [(grant, "payment_reversed")]
    assert (key.status, key.balance) == ("active", 0)


async def test_a_reversed_purchases_ledger_agrees_with_the_balance_a_running_service_leaves(
    sold_by_card, registries, tmp_path, monkeypatch
):
    """What the storefront records as cancelled is what the inference service took from the key."""
    payments = FakePaymentsClient()
    with RunningAuthority.composed(tmp_path, monkeypatch) as authority:
        await authority.register_route("svc-quota")
        async with running(monkeypatch, ScriptedChain(), authority, payments) as parties:
            opened, _ = await _accepted(parties)
            _approve(payments, opened)
            await parties.buyer.settle_agreement(opened["negotiation_id"])
            (bought,) = (await read_keys(parties)).keys
            # 3 cents for its prompt and 12 for its completion under the option's rates.
            debited = await authority.meter(
                bought.key_id, "req-1",
                {"prompt_tokens": 400_000, "completion_tokens": 400_000, "outcome": "completed"},
                scope={"service": "stub-instruct", "resource_id": "svc-quota"},
            )
            _reverse_wholly(payments, opened)
            await parties.admin.admin_run_lifecycle_cycle("payment-reconciliation")
            await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
            (key,) = (await read_keys(parties)).keys

    assert debited == 15
    assert key.ledger == KeyLedger(
        purchased=QUANTITY, charged=15, cancelled=QUANTITY - 15, remaining=0
    )
    assert key.balance == key.ledger.remaining
