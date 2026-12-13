"""Which payment settle calls re-deliver a key's secret, against real storefront persistence.

The payments kit's receipt checks and the authority are doubled; the stage, its
settlement service, the selling library's issuance and the storefront's tables
are real. Only an answer to the buyer re-delivers: the reconciliation, which
answers no one, completes an issuance and repeats none.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest
from arkhai_api.issuance import IssuanceRequest, issuance_result_model
from arkhai_api.labels import IssuanceLabel
from arkhai_api.purchase import provision_terms_model
from arkhai_api_client import AuthorityError
from arkhai_api_selling.contributions import ConsumptionRule, IssuanceSubject, SellingContributions
from arkhai_api_selling.issuance import SettlementRefusal, fulfill_from_hold, settlement_evidence
from arkhai_api_selling.migrations import migrate_storefront_database, storefront_chain
from arkhai_api_selling.persistence import StorefrontSQLiteClient
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer
from market_schema_migrations import Floor
from pydantic import BaseModel, ConfigDict

from arkhai_api_selling_arkhai_payments.stage import ArkhaiPaymentsSellerStage

# Deterministic development keys for these tests only; never used on any network.
SELLER = Ed25519Signer(bytes(range(32)))
BUYER = Ed25519Signer(bytes(range(1, 33))).identity
NEGOTIATION = "neg-payment"
TRANSACTION = "ab" * 32
LISTING = {"product": "alpha", "quota": "quota-a"}
ACCEPTED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc).isoformat()


class _Resource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str
    quota: str | None = None


class _Listing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_resource: _Resource


EXAMPLE = SellingContributions(
    label=IssuanceLabel("example"),
    kind="example.v1",
    offering_mode="example",
    contribution_id="example",
    table_prefix="example",
    listing_schema=_Listing,
    issuance_projection=lambda resource: IssuanceSubject(
        service=str(resource.get("product") or ""), resource_id=resource.get("quota")
    ),
    consumption_rule=ConsumptionRule.FIXED_PER_REQUEST,
)
IssuanceResult = issuance_result_model(EXAMPLE.label)


class _Authority:
    """The authority's issuance and its repeats, as its keys service answers them:
    each answer to an unused key's grant rotates its secret, and only the secret
    of the last rotation is accepted."""

    def __init__(self) -> None:
        self.requests: list[IssuanceRequest] = []
        self.current: str | None = None
        self.answers = 0

    async def submit_issuance(self, request: IssuanceRequest) -> IssuanceResult:
        self.requests.append(request)
        if len(self.requests) > self.answers:
            raise AuthorityError("unavailable", "the keys service is restarting", status_code=503)
        self.current = f"ak_new.s3cret-{len(self.requests)}"
        return IssuanceResult(
            schema=EXAMPLE.label.addressed_issuance_result_schema, base_url="https://route.example/v1",
            fulfillment_id=request.fulfillment_id, grant_id=request.fulfillment_id,
            negotiation_id=request.negotiation_id, owner=request.owner, service=request.service,
            resource_id=request.resource_id, quantity=request.quantity, key_mode="new", key_id="ak_new",
            balance=request.quantity, request_digest=request.request_digest, committed_at_unix=1_790_000_000,
            already_issued=len(self.requests) > 1, secret=self.current,
        )

    def accepts(self, secret: str) -> bool:
        return secret == self.current


class _Payments:
    """The payments kit's servicing of an accepted deal whose receipt is already verified."""

    data = SimpleNamespace(transaction_id=TRANSACTION, to_wire=lambda: {"transaction_id": TRANSACTION})

    def accepted(self, _raw: bytes, _settlement_data: Any):
        return {}, self.data

    def receipt_matches(self, _receipt: Any, _agreement: Any, _data: Any) -> bool:
        return True

    async def deposit_if_advertised(self, _agreement: Any, _data: Any) -> None:
        return None


def _agreement() -> tuple[Agreement, bytes]:
    option = SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": "USD/2", "rates": []}, settlement={"schema": ARKHAI_PAYMENTS_MECHANISM},
        ),
        price={"asset": "USD/2", "rates": []}, settlement={"schema": ARKHAI_PAYMENTS_MECHANISM},
    )
    agreement = Agreement(
        negotiation_id=NEGOTIATION, listing_id="L-1", listing_hash="0" * 64,
        buyer=BUYER.model_dump(mode="json"), seller=SELLER.identity.model_dump(mode="json"),
        settlement=option, amount=300, asset="USD/2", duration_seconds=0,
        start_utc=ACCEPTED_AT, accepted_at=ACCEPTED_AT,
        provision_terms=provision_terms_model(EXAMPLE.kind).purchase(quantity=3).model_dump(mode="json"),
    )
    return agreement, agreement.model_dump_json(exclude_none=True).encode()


async def _paid_deal(tmp_path) -> tuple[ArkhaiPaymentsSellerStage, dict[str, Any], _Authority]:
    """The stage over an accepted deal whose payment is verified and not yet issued."""
    chain = storefront_chain(
        EXAMPLE.table_prefix, baseline_id="v0_3_0_baseline_example_storefront",
        service="the example storefront", command="example-storefront-migrate", floor=Floor("0.0.0"),
    )
    migrate_storefront_database(chain, tmp_path / "storefront.db")
    db = StorefrontSQLiteClient(str(tmp_path / "storefront.db"), EXAMPLE)
    agreement, raw = _agreement()
    await db.create_negotiation_thread(
        negotiation_id=NEGOTIATION, our_listing_id="L-1", their_listing_id="",
        our_agent_id="seller", their_agent_id="buyer",
        buyer_principal=BUYER, seller_principal=SELLER.identity, owner_id="seller",
    )
    await db.commit_agreed_terms(
        negotiation_id=NEGOTIATION, negotiated_scalar=300, agreed_duration_seconds=0,
        agreement_bytes=raw, accepted_at=ACCEPTED_AT, agreed_start_utc=ACCEPTED_AT,
    )
    await db.update_negotiation_thread_terminal(negotiation_id=NEGOTIATION, terminal_state="success")
    await db.save_settlement_evidence(settlement_evidence(
        EXAMPLE, agreement, raw, reference=TRANSACTION, status="verified",
        source={"transaction_id": TRANSACTION, "receipt": {"signed": "receipt"}},
        order={"listing_resource": LISTING},
    ))
    authority = _Authority()
    authority.answers = 2

    async def fulfill(*, evidence, retry_uncertain, db, credits_client):
        return await fulfill_from_hold(
            EXAMPLE, evidence=evidence, db=db, credits_client=credits_client,
            stage_event=lambda *_a, **_k: None, retry_uncertain=retry_uncertain,
        )

    composition = SimpleNamespace(
        contributions=EXAMPLE, servicing={ARKHAI_PAYMENTS_MECHANISM: _Payments()},
        domain=SimpleNamespace(fulfillment=SimpleNamespace(fulfill=fulfill)), credits_client=authority,
    )
    stage = ArkhaiPaymentsSellerStage(
        EXAMPLE, fulfils_through_capacity=True, capacity=None, hold_ttl_seconds=lambda: 0,
        composition=lambda: composition, sqlite_client=lambda: db, reconciliation_interval=lambda: 45,
        stage_event=lambda *_a, **_k: None,
    )
    # The context the storefront's settle routes hand the stage for the buyer's own call.
    call = {
        "db": db, "composition": composition, "reference": NEGOTIATION,
        "body": SimpleNamespace(negotiation_id=NEGOTIATION, buyer_principal=BUYER), "signer": SELLER,
    }
    return stage, call, authority


async def test_a_reconciliation_completing_an_issuance_repeats_none_and_the_buyers_read_does_once(tmp_path):
    stage, call, authority = await _paid_deal(tmp_path)

    step = await stage.reconciliation_step()

    assert (step["attempted"], step["failed"]) == (1, 0)
    assert len(authority.requests) == 1
    assert (await call["db"].load_issuance_progress(reference=NEGOTIATION))["status"] == "ready"

    read = await stage.status(**call)

    assert len(authority.requests) == 2
    assert authority.requests[1].request_digest == authority.requests[0].request_digest
    secret = read.payload["tenant_credentials"]["secret"]
    assert authority.accepts(secret)
    assert b"s3cret" not in (tmp_path / "storefront.db").read_bytes()


async def test_a_buyers_inline_settle_that_issues_answers_with_a_re_delivered_secret(tmp_path):
    stage, call, authority = await _paid_deal(tmp_path)

    answer = await stage.settle(**call)

    assert (answer.status_code, answer.payload["status"]) == (200, "ready")
    issued, repeated = authority.requests
    assert repeated.fulfillment_id == issued.fulfillment_id and repeated.capacity_reservation_id is None
    secret = answer.payload["tenant_credentials"]["secret"]
    assert secret == "ak_new.s3cret-2" and authority.accepts(secret)
    assert b"s3cret" not in (tmp_path / "storefront.db").read_bytes()


async def test_a_buyers_read_whose_secret_the_authority_does_not_re_deliver_is_refused_without_a_retry(tmp_path):
    stage, call, authority = await _paid_deal(tmp_path)
    authority.answers = 1

    with pytest.raises(SettlementRefusal) as refused:
        await stage.status(**call)

    assert refused.value.status_code == 503
    assert refused.value.detail.startswith("key_authority_unavailable:")
    # The issuance, then one repeat for the read's answer: none for a second try.
    assert len(authority.requests) == 2
    assert (await call["db"].load_issuance_progress(reference=NEGOTIATION))["status"] == "ready"
    assert b"s3cret" not in (tmp_path / "storefront.db").read_bytes()
