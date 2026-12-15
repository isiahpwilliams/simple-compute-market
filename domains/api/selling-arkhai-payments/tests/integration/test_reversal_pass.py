"""The payment reconciliation's reversal pass over real SQLite, under a neutral domain.

Library integration: the storefront's migrated tables, its persistence, the
payment service and the kit's payment stage are real. Each purchase's payment
lives in the kit's fake payments service, which signs the records the pass
reads; the credits authority is scripted behind the family's typed client,
verifying each request and signing each answer. No application is started.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api.issuance import fulfillment_id
from arkhai_api.labels import IssuanceLabel
from arkhai_api_client import AuthorityClient
from arkhai_api_selling.contributions import IssuanceSubject, SellingContributions
from arkhai_api_selling.issuance import SettlementRefusal
from arkhai_api_selling.migrations import migrate_storefront_database, storefront_chain
from arkhai_api_selling.persistence import StorefrontSQLiteClient
from injected_time import InjectedTime
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM, ArkhaiPaymentsConfig, servicing_stage
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt, dispute_lifecycle
from market_core import SettlementEvidence
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
    verify_response_evidence,
)
from market_schema_migrations import Floor
from pydantic import BaseModel

from arkhai_api_selling_arkhai_payments.service import PaymentSettlementService

# Deterministic development keys and placeholder accounts for these tests only.
BUYER = Ed25519Signer(b"\x41" * 32)
SELLER = Ed25519Signer(b"\x42" * 32)
PAYMENTS = Ed25519Signer(b"\x07" * 32)
CREDITS = Ed25519Signer(b"\x43" * 32)
PAYER = "11111111-1111-4111-8111-111111111111"
PAYEE = "22222222-2222-4222-8222-222222222222"
DISPUTE = "33333333-3333-4333-8333-333333333333"
NOW = 1_800_000_000
DAY = 86_400
PAID = 300


class _Listing(BaseModel):
    listing_resource: dict


EXAMPLE = SellingContributions(
    label=IssuanceLabel("example"),
    kind="example.v1",
    offering_mode="example",
    contribution_id="example",
    table_prefix="example",
    listing_schema=_Listing,
    issuance_projection=lambda resource, _option=None, /: IssuanceSubject(service="alpha", resource_id="quota-a"),
    refusal_noun="Example",
)


def grant_of(negotiation_id: str) -> str:
    return fulfillment_id(EXAMPLE.label, negotiation_id)


class PaymentsService:
    """Every purchase's transaction, each in a fake payments service of its own."""

    def __init__(self) -> None:
        self.transactions: dict[str, FakePaymentsClient] = {}
        self.reads: list[str] = []

    def __call__(self, owner: str) -> PaymentsService:
        return self

    def __enter__(self) -> PaymentsService:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get_transaction(self, transaction: str) -> Any:
        self.reads.append(transaction)
        return self.transactions[transaction].get_transaction(transaction)

    def ensure_agreement_attached(self, transaction: str, *agreed: Any) -> Any:
        return self.transactions[transaction].ensure_agreement_attached(transaction, *agreed)


class CreditsAuthority:
    """A scripted authority holding each grant's unused allowance, cancelled once."""

    def __init__(self) -> None:
        self.unused: dict[str, int] = {}
        self.cancelled: dict[str, int] = {}
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.lose_answer = False

    def client(self) -> AuthorityClient:
        return AuthorityClient(
            "http://authority", label=EXAMPLE.label, transport=httpx.MockTransport(self),
            signer=SELLER, expected_authorities=TrustedIdentitySet(identities=(CREDITS.identity,)),
        )

    def __call__(self, request: httpx.Request) -> httpx.Response:
        stated = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=""
        ).request
        assert stated is not None and stated.operation == "credits_grant_cancel"
        assert (stated.principal, stated.role) == (SELLER.identity, "seller")
        assert stated.addressed_to(CREDITS.identity)
        grant = str(stated.resource)
        self.requests.append((grant, json.loads(request.content)))
        if grant in self.unused:
            self.cancelled.setdefault(grant, self.unused[grant])
            status, body = 200, {
                "key_id": "ek_1", "fulfillment_id": grant, "cancelled": self.cancelled[grant], "balance": 0,
            }
        else:
            status, body = 404, {"error": "grant_not_found", "detail": "no such grant"}
        if self.lose_answer:
            raise httpx.ReadTimeout("the answer was lost", request=request)
        response = httpx.Response(status, json=body)
        response.headers.update(
            sign_market_response(
                signer=CREDITS, status=status, body=response.content, request=stated.binding,
                created=injected_time.now(),
            ).headers
        )
        return response


class Storefront:
    """The payment service over one migrated database, its payments and its credits authority."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.payments = PaymentsService()
        self.credits = CreditsAuthority()
        self.delivered: list[str] = []
        self.purchases: dict[str, Any] = {}
        self.events: list[tuple[str, str, dict[str, Any]]] = []
        self.stage = servicing_stage(
            ArkhaiPaymentsConfig(
                enabled=True, service_url="http://127.0.0.1:9", service_identity=PAYMENTS.identity,
                fee_bps=250, development_auth=True,
            ),
            client_for_owner=self.payments,
        )
        self.start()

    def start(self) -> None:
        """Compose the service over the database, as at the storefront's start."""
        self.db = StorefrontSQLiteClient(self.path, EXAMPLE)
        self.service = PaymentSettlementService(
            db=self.db,
            composition=SimpleNamespace(
                domain=SimpleNamespace(fulfillment=self), servicing={}, contributions=EXAMPLE,
                credits_client=self.credits.client(),
            ),
            stage=self.stage,
            mechanism=ARKHAI_PAYMENTS_MECHANISM,
            stage_event=lambda stage, event, **fields: self.events.append((stage, event, fields)),
        )

    async def fulfill(self, *, evidence: SettlementEvidence, **_: Any) -> Mapping[str, Any]:
        self.delivered.append(evidence.negotiation_id)
        return {"status": "fulfilled", "fulfillment_uid": grant_of(evidence.negotiation_id)}

    async def purchase(
        self, negotiation_id: str = "neg-1", *, issued: int | None = None, deposit: bool = False
    ) -> str:
        """A paid purchase with its verified evidence, ``issued`` credits of it unused where it was delivered."""
        body = {
            "price": {"asset": "USD/2", "rates": []},
            "settlement": {"schema": ARKHAI_PAYMENTS_MECHANISM, "payee_account": PAYEE, "window": "P7D",
                           "deposit_agreement": deposit},
            "lifecycle": dispute_lifecycle(DISPUTE),
        }
        agreement = Agreement(
            negotiation_id=negotiation_id, listing_id="listing-1", listing_hash="0" * 64,
            buyer=BUYER.identity.model_dump(mode="json"), seller=SELLER.identity.model_dump(mode="json"),
            settlement=SettlementOption(option_id=derive_settlement_option_id(**body), **body),
            settlement_params={"payer_account": PAYER}, amount=PAID, asset="USD/2", duration_seconds=0,
            start_utc="2027-01-15T08:00:00Z", accepted_at="2027-01-15T08:00:00Z",
            provision_terms={"kind": EXAMPLE.kind, "quantity": 3},
        )
        raw = agreement.model_dump_json(exclude_none=True).encode()
        data = self.stage.settlement_data(json.loads(raw))
        await self.db.create_negotiation_thread(
            negotiation_id=negotiation_id, our_listing_id="listing-1", their_listing_id="",
            our_agent_id="seller", their_agent_id="buyer", owner_id="seller",
            buyer_principal=BUYER.identity, seller_principal=SELLER.identity,
        )
        await self.db.commit_agreed_terms(
            negotiation_id=negotiation_id, negotiated_scalar=PAID, agreed_duration_seconds=0,
            agreement_bytes=raw, accepted_at=agreement.accepted_at, agreed_start_utc=agreement.start_utc,
            settlement_data=data.to_wire(),
        )
        await self.db.update_negotiation_thread_terminal(negotiation_id=negotiation_id, terminal_state="success")
        receipt = build_signed_receipt(signer=PAYMENTS, mandate=data.mandate, approved_at=NOW)
        await self.db.save_settlement_evidence(
            SettlementEvidence(
                negotiation_id, ARKHAI_PAYMENTS_MECHANISM, data.transaction_id, "verified",
                {"kind": EXAMPLE.settlement_evidence_kind, "schema_version": 1,
                 "agreement_digest": hashlib.sha256(raw).hexdigest(),
                 "source": {**data.to_wire(), "receipt": receipt.model_dump(mode="json", by_alias=True, exclude_none=True)},
                 "delivery": {"owner": BUYER.identity.model_dump(mode="json"), "listing_resource": {},
                              "quantity": 3, "key_mode": "new", "key_id": None, "listing_id": "listing-1"}},
            )
        )
        payments = FakePaymentsClient(signer=PAYMENTS, observed_at=NOW + 60)
        payments.serve(receipt, mandate=data.mandate)
        self.payments.transactions[data.transaction_id] = payments
        self.purchases[negotiation_id] = data
        if issued is not None:
            await self.deliver(negotiation_id, "ready")
            self.credits.unused[grant_of(negotiation_id)] = issued
        return data.transaction_id

    async def deliver(self, negotiation_id: str, *statuses: str) -> None:
        """Start delivery, then record ``statuses`` as issuance reaches them."""
        await self.progress(negotiation_id, "provisioning")
        assert await self.db.claim_credit_delivery_start(negotiation_id=negotiation_id)
        for status in statuses:
            await self.progress(negotiation_id, status)

    async def progress(self, negotiation_id: str, status: str) -> None:
        await self.db.save_issuance_progress(negotiation_id=negotiation_id, public_ref=negotiation_id, status=status)

    def rule(self, negotiation_id: str = "neg-1", amount: int = PAID, case: str = "case-1") -> str:
        """The dispute authority's ruling reverses ``amount`` at the payments service; returns that record's reference."""
        transaction = self.purchases[negotiation_id].transaction_id
        stored = self.payments.transactions[transaction].submit(transaction, {
            "account": DISPUTE, "requestId": f"ruling-{case}",
            "event": {"kind": "reverse", "part": 0, "amount": str(amount), "payload": {"case_ref": case}},
        })
        return f"{transaction}:events:{stored.sequence}"

    async def reconcile(self, **options: Any) -> tuple[int, int]:
        done = await self.service.reconcile_reversals_once(**options)
        return done.attempted, done.failed

    async def reversal(self, negotiation_id: str = "neg-1") -> dict[str, Any] | None:
        return await self.db.load_payment_reversal(negotiation_id=negotiation_id)

    async def open(self) -> list[str]:
        return await self.db.list_open_payment_purchases(mechanism=ARKHAI_PAYMENTS_MECHANISM, limit=100)


@pytest.fixture
def time():
    """The process's injected source at the payments' instant; the one before is restored."""
    before = injected_time.installed()
    source = InjectedTime(NOW + 60)
    injected_time.install(source)
    yield source
    injected_time.install(before)


@pytest.fixture
def storefront(tmp_path, time) -> Storefront:
    path = str(tmp_path / "storefront.db")
    migrate_storefront_database(
        storefront_chain(
            EXAMPLE.table_prefix, baseline_id="example_storefront_baseline", service="the example storefront",
            command="example-storefront-migrate", floor=Floor("0.0.0"),
        ),
        path,
    )
    return Storefront(path)


async def test_a_ruling_that_reverses_a_purchase_wholly_cancels_its_unused_allowance_once(storefront):
    transaction = await storefront.purchase(issued=2)
    reference = storefront.rule()

    assert await storefront.reconcile() == (1, 0)
    assert await storefront.reconcile() == (0, 0)

    assert storefront.credits.requests == [
        (grant_of("neg-1"), {"reason": "payment_reversed", "reference": reference})
    ]
    recorded = await storefront.reversal()
    assert (recorded["state"], recorded["reference"], recorded["cancelled"]) == ("cancelled", reference, 2)
    assert verify_response_evidence(
        recorded["answer_record"], body=recorded["answer_body"],
        trusted=TrustedIdentitySet(identities=(CREDITS.identity,)),
        expected_operation="credits_grant_cancel", expected_resource=grant_of("neg-1"),
    ).verified
    assert storefront.events == [
        ("settlement", "reversal_cancelled", {
            "negotiation_id": "neg-1", "settlement_ref": transaction, "reference": reference, "cancelled": 2,
        })
    ]
    # The storefront moves no money: the ruling's reverse is the only event.
    assert [call for call, _ in storefront.payments.transactions[transaction].calls] == ["get_transaction"]


async def test_a_ruling_that_reverses_part_of_a_purchase_leaves_its_allowance(storefront):
    await storefront.purchase(issued=2)
    storefront.rule(amount=PAID - 1)

    assert await storefront.reconcile() == (1, 0)

    assert await storefront.reversal() is None
    assert (storefront.credits.requests, storefront.events) == ([], [])
    assert await storefront.open() == ["neg-1"]


async def test_partial_reverses_that_add_up_to_the_whole_cancel_once(storefront):
    await storefront.purchase(issued=2)
    storefront.rule(amount=100, case="case-1")
    await storefront.reconcile()
    assert storefront.credits.requests == []
    completing = storefront.rule(amount=PAID - 100, case="case-2")

    await storefront.reconcile()
    await storefront.reconcile()

    assert [body["reference"] for _, body in storefront.credits.requests] == [completing]
    assert (await storefront.reversal())["cancelled"] == 2


async def _settle(storefront: Storefront) -> str:
    settled = await storefront.service.settle(
        "neg-1", buyer_principal=BUYER.identity, seller_principal=SELLER.identity
    )
    assert settled.status_code == 200
    return settled.payload["status"]


async def test_a_paid_purchase_is_delivered(storefront):
    """What the reversals below stop: with none recorded, the same purchase's settle issues."""
    await storefront.purchase()

    assert await _settle(storefront) == "ready"
    assert storefront.delivered == ["neg-1"]


@pytest.mark.parametrize("first", ["reversal-pass", "settle"])
async def test_a_reverse_that_precedes_issuance_blocks_it_and_cancels_nothing(storefront, first):
    """Whichever reads the reverse first, the pass or the settle about to issue."""
    transaction = await storefront.purchase()
    reference = storefront.rule()

    if first == "reversal-pass":
        assert await storefront.reconcile() == (1, 0)
    assert await _settle(storefront) == "refunded"
    assert await _settle(storefront) == "refunded"
    advanced = await storefront.service.reconcile_once()

    assert (await storefront.reversal())["state"] == "nothing_issued"
    assert (advanced.attempted, storefront.delivered, storefront.credits.requests) == (0, [], [])
    # Reported as it is recorded, not again by each settle that finds it recorded.
    assert storefront.events == [
        ("settlement", "reversal_nothing_issued", {
            "negotiation_id": "neg-1", "settlement_ref": transaction, "reference": reference,
        })
    ]


async def test_a_delivery_is_not_held_up_by_a_payment_record_that_cannot_be_read(storefront):
    """The stored receipt proves the payment; the reverse unread then is the next pass's to act on."""
    transaction = await storefront.purchase()
    storefront.rule()
    storefront.payments.transactions[transaction].unavailable = True

    assert await _settle(storefront) == "ready"
    storefront.credits.unused[grant_of("neg-1")] = 3
    storefront.payments.transactions[transaction].unavailable = False
    assert await storefront.reconcile() == (1, 0)

    assert (await storefront.reversal())["cancelled"] == 3


async def test_a_delivery_waits_for_an_advertised_deposit_that_cannot_be_made(storefront):
    """The buyer may have chosen the option for its deposit, so a verified receipt alone does not deliver."""
    transaction = await storefront.purchase(deposit=True)
    payments = storefront.payments.transactions[transaction]
    payments.unavailable = payments.attach_unavailable = True

    with pytest.raises(SettlementRefusal, match="deposit is unavailable") as refused:
        await _settle(storefront)
    assert (refused.value.status_code, storefront.delivered) == (503, [])

    payments.unavailable = payments.attach_unavailable = False
    assert await _settle(storefront) == "ready"
    assert (len(payments.attachments), storefront.delivered) == (1, ["neg-1"])


async def test_a_reverse_that_arrives_while_issuance_is_in_flight_waits_for_the_grant(storefront):
    await storefront.purchase()
    await storefront.deliver("neg-1")
    storefront.rule()

    assert await storefront.reconcile() == (1, 0)
    assert (await storefront.reversal())["state"] == "observed"
    assert storefront.events == []

    await storefront.progress("neg-1", "ready")
    storefront.credits.unused[grant_of("neg-1")] = 3
    assert await storefront.reconcile() == (1, 0)
    recorded = await storefront.reversal()
    assert (recorded["state"], recorded["cancelled"]) == ("cancelled", 3)
    assert storefront.credits.requests[0] == storefront.credits.requests[1]


@pytest.mark.parametrize("failed_first", [True, False], ids=["failed-then-read", "read-then-failed"])
async def test_a_reverse_of_a_purchase_whose_issuance_failed_is_nothing_issued(storefront, failed_first):
    """The authority's refusal of the grant resolves it, and nothing further is sent."""
    await storefront.purchase()
    await storefront.deliver("neg-1", *(["failed"] if failed_first else []))
    storefront.rule()
    await storefront.reconcile()
    if not failed_first:
        assert (await storefront.reversal())["state"] == "observed"
        await storefront.progress("neg-1", "failed")
        await storefront.reconcile()
    sent = len(storefront.credits.requests)

    assert await storefront.reconcile() == (0, 0)

    assert (await storefront.reversal())["state"] == "nothing_issued"
    assert sent == len(storefront.credits.requests) == (1 if failed_first else 2)
    assert [event for _, event, _ in storefront.events] == ["reversal_nothing_issued"]


async def test_a_grant_standing_behind_a_failed_issuance_is_cancelled(storefront):
    """An issuance fails here too where the authority's answer could not be used, though it issued the grant."""
    await storefront.purchase()
    await storefront.deliver("neg-1", "failed")
    storefront.credits.unused[grant_of("neg-1")] = 3
    storefront.rule()

    assert await storefront.reconcile() == (1, 0)

    recorded = await storefront.reversal()
    assert (recorded["state"], recorded["cancelled"]) == ("cancelled", 3)


async def test_more_purchases_than_one_pass_reads_are_each_read_in_turn(storefront, time):
    """Of five open under a limit of two, the newest is read by the third pass, and its reversal acted on."""
    names = [f"neg-{n}" for n in range(5)]
    transactions = [await storefront.purchase(name, issued=1) for name in names]
    storefront.rule("neg-4")

    for _ in range(3):
        assert await storefront.reconcile(limit=2) == (2, 0)
        time.set(time.now() + 1)

    assert storefront.payments.reads == [*transactions, transactions[0]]
    assert (await storefront.reversal("neg-4"))["state"] == "cancelled"


async def test_a_storefront_restarted_mid_cancellation_sends_it_again_and_records_one(storefront):
    """The authority cancelled and its answer was lost; the resend needs nothing from the payments service."""
    transaction = await storefront.purchase(issued=2)
    storefront.rule()
    storefront.credits.lose_answer = True
    assert await storefront.reconcile() == (1, 1)
    assert (await storefront.reversal())["state"] == "observed"

    storefront.credits.lose_answer = False
    storefront.credits.unused[grant_of("neg-1")] = 99
    storefront.payments.transactions[transaction].unavailable = True
    storefront.start()
    assert await storefront.reconcile() == (1, 0)

    assert (await storefront.reversal())["cancelled"] == 2
    first, second = storefront.credits.requests
    assert first == second


async def test_a_purchase_that_paid_out_is_read_no_more(storefront, time):
    transaction = await storefront.purchase(issued=2)
    assert await storefront.reconcile() == (1, 0)
    assert await storefront.open() == ["neg-1"]

    time.set(NOW + 40 * DAY)
    storefront.payments.transactions[transaction].observed_at = NOW + 40 * DAY
    assert await storefront.reconcile() == (1, 0)

    assert await storefront.open() == []
    assert await storefront.reconcile() == (0, 0)
    assert (await storefront.reversal(), storefront.credits.requests) == (None, [])


async def test_a_purchase_held_by_an_open_extension_is_still_read(storefront, time):
    """A case open past the hold's end keeps the part held, and the ruling that closes it is acted on."""
    transaction = await storefront.purchase(issued=2)
    payments = storefront.payments.transactions[transaction]
    payments.submit(transaction, {
        "account": DISPUTE, "requestId": "case-opened",
        "event": {"kind": "extend", "part": 0, "payload": {"case_ref": "case-1"}},
    })
    time.set(NOW + 10 * DAY)
    payments.observed_at = NOW + 10 * DAY

    assert await storefront.reconcile() == (1, 0)
    assert await storefront.open() == ["neg-1"]
    storefront.rule()
    assert await storefront.reconcile() == (1, 0)

    assert (await storefront.reversal())["cancelled"] == 2


async def test_one_failed_read_skips_no_other_purchase(storefront):
    unreadable = await storefront.purchase("neg-1", issued=2)
    await storefront.purchase("neg-2", issued=3)
    storefront.payments.transactions[unreadable].unavailable = True
    storefront.rule("neg-2")

    assert await storefront.reconcile() == (2, 1)

    assert (await storefront.reversal("neg-2"))["cancelled"] == 3
    assert await storefront.reversal("neg-1") is None
    assert await storefront.open() == ["neg-1"]
