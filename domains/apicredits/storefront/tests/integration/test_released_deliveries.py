"""A delivery a released storefront recorded is re-delivered on its buyer's read.

Application integration: the payment-settlement harness's real routes,
admission and SQLite persistence, driven through the canonical typed client,
with the storefront's own domain fulfillment in place of the harness's issuer.
Each release's record under ``tests/fixtures/released_deliveries/`` holds the
settlement evidence of a new-key delivery and the request digest its grant
recorded, both produced by that release's published wheels. Its evidence, its
delivery's progress and its stored secret are written into a database in the
shape marketplace 0.4.0 left, which the harness then migrates through the
current chain; the deal's thread is recorded after. The authority is doubled at
the family client the fulfillment calls, holding that grant: it answers a
request under the grant's request digest as a repeat, rotating the key's secret
while it is unused, and refuses any other as ``fulfillment_conflict``, as the
authority does.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from arkhai_api.issuance import issuance_result_model
from arkhai_api_client import AuthorityError
from arkhai_api_selling.issuance import prepare_issuance_request
from arkhai_apicredits.label import API_CREDITS_LABEL
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_core import SettlementEvidence
from storefront_client import StorefrontClientError

import apicredits_storefront.container as _container
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.migrate import CHAIN
from tests.integration.test_migration_chain import marketplace_0_4_0_database
from tests.integration.test_payment_settlement import BUYER, SELLER, harness  # noqa: F401

RELEASES = sorted(
    (Path(__file__).resolve().parents[1] / "fixtures" / "released_deliveries").glob("marketplace_*.json")
)
IssuanceResult = issuance_result_model(API_CREDITS_LABEL)
KEY_ID = "ak_released"
ADDRESS = "http://sample.local"
# A development value: the secret the released storefront stored.
STORED_SECRET = "ak_released.stored-0001"


class HeldGrantAuthority:
    """The authority holding the released delivery's grant."""

    def __init__(self, fulfillment_id: str, request_digest: str) -> None:
        self.fulfillment_id = fulfillment_id
        self.request_digest = request_digest
        self.requests: list = []
        self.used = False
        self.routed = True

    async def submit_issuance(self, request):
        self.requests.append(request)
        if (request.fulfillment_id, request.request_digest) != (self.fulfillment_id, self.request_digest):
            raise AuthorityError(
                "fulfillment_conflict", "the grant was issued under another request", status_code=409
            )
        if not self.routed:
            raise AuthorityError(
                "route_not_registered", "the resource has no registered route", status_code=503
            )
        return IssuanceResult(
            schema=API_CREDITS_LABEL.addressed_issuance_result_schema, base_url=ADDRESS,
            fulfillment_id=request.fulfillment_id, grant_id=request.fulfillment_id,
            negotiation_id=request.negotiation_id, owner=request.owner, service=request.service,
            resource_id=request.resource_id, quantity=request.quantity, key_mode=request.key.mode,
            key_id=KEY_ID, balance=request.quantity, request_digest=request.request_digest,
            committed_at_unix=1_790_000_000, already_issued=True,
            secret=None if self.used else f"{KEY_ID}.rotated",
        )


def _released_database(path: Path, record: dict) -> None:
    """A 0.4.0 database holding the release's delivery: its evidence, its
    progress `ready`, and its secret, as that release stored them."""
    stored = record["settlement_evidence"]
    negotiation_id = stored["negotiation_id"]
    reference = "api-credit-credential.v1:released"
    marketplace_0_4_0_database(path)
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute(
                "INSERT INTO api_credit_settlement_evidence (negotiation_id, mechanism, "
                "agreement_digest, settlement_ref, status, evidence) VALUES (?, ?, ?, ?, ?, ?)",
                (negotiation_id, stored["mechanism"], stored["evidence"]["agreement_digest"],
                 stored["settlement_ref"], stored["status"], json.dumps(stored["evidence"])),
            )
            connection.execute(
                "INSERT INTO api_credit_issuance_progress (negotiation_id, public_ref, status, "
                "fulfillment_uid, public_result, credentials_ref, created_at, updated_at) "
                "VALUES (?, ?, 'ready', ?, ?, ?, 't', 't')",
                (negotiation_id, negotiation_id, record["fulfillment_id"], json.dumps({
                    "key_id": KEY_ID, "base_url": ADDRESS, "balance": 3,
                    "connection_details": json.dumps({"base_url": ADDRESS, "key_id": KEY_ID}),
                }), reference),
            )
            connection.execute(
                "INSERT INTO api_credit_private_results (credentials_ref, fulfillment_id, "
                "owner_scheme, owner_id, key_id, secret, created_at) VALUES (?, ?, ?, ?, ?, ?, 't')",
                (reference, record["fulfillment_id"], BUYER.identity.scheme.value,
                 BUYER.identity.identifier, KEY_ID, STORED_SECRET),
            )
    finally:
        connection.close()


async def _record_released_deal(db, record: dict) -> SettlementEvidence:
    """The release's accepted deal, recorded beside its migrated delivery."""
    raw = record["agreement"].encode()
    agreement = json.loads(raw)
    stored = record["settlement_evidence"]
    negotiation_id = stored["negotiation_id"]
    stage = _container.resolved_settlement_composition.servicing[ARKHAI_PAYMENTS_MECHANISM]
    await db.create_negotiation_thread(
        negotiation_id=negotiation_id, our_listing_id=agreement["listing_id"], their_listing_id="",
        our_agent_id="seller", their_agent_id="buyer", buyer_principal=BUYER.identity,
        seller_principal=SELLER.identity, owner_id="seller",
    )
    await db.commit_agreed_terms(
        negotiation_id=negotiation_id, negotiated_scalar=agreement["amount"], agreed_duration_seconds=0,
        agreement_bytes=raw, accepted_at=agreement["accepted_at"], agreed_start_utc=agreement["start_utc"],
        settlement_data=stage.settlement_data(agreement).to_wire(),
    )
    await db.update_negotiation_thread_terminal(negotiation_id=negotiation_id, terminal_state="success")
    await db.save_credit_terms(negotiation_id=negotiation_id, quantity=3, key_mode="new")
    evidence = await db.load_settlement_evidence(negotiation_id=negotiation_id)
    assert evidence is not None
    return evidence


async def _upgraded(harness, tmp_path: Path, record: dict):  # noqa: F811
    """The harness over a 0.4.0 database holding the released delivery, which
    its migration upgrades, with the authority holding the delivery's grant."""
    _released_database(tmp_path / "credits.db", record)
    h = await harness()
    evidence = await _record_released_deal(h.db, record)
    authority = HeldGrantAuthority(record["fulfillment_id"], record["request_digest"])
    composition = _container.resolved_settlement_composition
    composition.domain = get_market_domain_contract()
    composition.credits_client = authority
    return h, evidence, authority


@pytest.mark.parametrize("path", RELEASES, ids=lambda path: path.stem)
async def test_a_released_delivery_reproduces_its_digest_and_its_read_is_a_repeat(
    harness, tmp_path, path  # noqa: F811
):
    record = json.loads(path.read_text(encoding="utf-8"))
    h, evidence, authority = await _upgraded(harness, tmp_path, record)

    request = prepare_issuance_request(_container.SELLING_CONTRIBUTIONS, evidence=evidence)
    read = await h.buyer.settle_agreement(evidence.negotiation_id)

    assert STORED_SECRET.encode() not in Path(h.db.db_path).read_bytes()
    assert (request.fulfillment_id, request.request_digest) == (
        record["fulfillment_id"], record["request_digest"],
    )
    (repeat,) = authority.requests
    assert (repeat.request_digest, repeat.capacity_reservation_id) == (record["request_digest"], None)
    assert read.status == "ready"
    credentials = read.extra["tenant_credentials"]
    assert (credentials["key_id"], credentials["secret"]) == (KEY_ID, f"{KEY_ID}.rotated")


async def test_a_released_delivery_whose_key_was_used_is_read_with_no_secret(harness, tmp_path):  # noqa: F811
    record = json.loads(RELEASES[-1].read_text(encoding="utf-8"))
    h, evidence, authority = await _upgraded(harness, tmp_path, record)
    authority.used = True

    read = await h.buyer.settle_agreement(evidence.negotiation_id)

    assert read.status == "ready"
    assert read.extra["tenant_credentials"]["key_id"] == KEY_ID
    assert "secret" not in read.extra["tenant_credentials"]


async def test_a_released_delivery_whose_resource_has_no_route_is_refused(harness, tmp_path):  # noqa: F811
    record = json.loads(RELEASES[-1].read_text(encoding="utf-8"))
    h, evidence, authority = await _upgraded(harness, tmp_path, record)
    authority.routed = False

    with pytest.raises(StorefrontClientError) as refused:
        await h.buyer.settle_agreement(evidence.negotiation_id)

    assert refused.value.status_code == 502
    assert "key_authority_refused: route_not_registered" in json.dumps(refused.value.body)


def test_the_floor_release_and_marketplace_0_4_0_each_have_a_record():
    floor = CHAIN.floor.release.replace(" ", "_").replace(".", "_")
    assert [path.stem for path in RELEASES] == [floor, "marketplace_0_4_0"]
