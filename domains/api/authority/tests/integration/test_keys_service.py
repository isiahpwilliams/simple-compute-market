"""KeysService: issuance idempotency, ownership re-check, consume/verify, a grant's cancellation."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from itertools import permutations
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, fulfillment_id, issuance_request
from arkhai_api.amounts import UINT256_MAX
from arkhai_api.purchase import credit_claim
from arkhai_api_authority import (
    AuthorityRouteService,
    IssuanceError,
    KeysService,
    Metering,
    RouteLedger,
    RouteRefusal,
    UsageContribution,
    derive_key_id,
    initialize,
    migrate_database,
)
from arkhai_api_authority.models import GrantCancellationRecord
from market_identity import Identity, IdentityScheme
from market_resource_pools import ResourcePoolFacts
from market_site.db import CapacityBucket, CapacityReservation
from market_site.ledger import CapacityLedgerService, UndeclaredOfferingModeError

from tests.integration.profiles import CHAIN, CONFIG, LABEL, PROFILE, config_for

BUYER = {
    "buyer_scheme": "eip191",
    "buyer_id": "0xabcd000000000000000000000000000000000001",
}
OTHER = {
    "buyer_scheme": "eip191",
    "buyer_id": "0x9999000000000000000000000000000000000002",
}
ED25519_BUYER = {
    "buyer_scheme": "ed25519",
    "buyer_id": "ERERERERERERERERERERERERERERERERERERERERERE",
}


def _issue(
    service: KeysService,
    *,
    negotiation_id: str,
    quantity: int,
    key_mode: str,
    key_id: str | None = None,
    buyer_scheme: str | None = None,
    buyer_id: str | None = None,
    capacity_reservation_id: str | None = None,
    issuance_service: str = "test-service",
    resource_id: str = "svc-quota",
    accepted_terms: dict | None = None,
    request_charge: int | None = None,
) -> dict:
    if buyer_scheme is None or buyer_id is None:
        raise ValueError("canonical owner is required")
    owner = Identity(scheme=IdentityScheme(buyer_scheme), identifier=buyer_id)
    request = issuance_request(
        LABEL,
        negotiation_id=negotiation_id,
        owner=owner,
        service=issuance_service,
        resource_id=resource_id,
        quantity=quantity,
        key=KeyDisposition(mode=key_mode, key_id=key_id),
        **_terms(accepted_terms, request_charge),
    )
    return service.issue(
        fulfillment_id=request.fulfillment_id,
        negotiation_id=negotiation_id,
        owner_scheme=owner.scheme.value,
        owner_id=owner.identifier,
        service=issuance_service,
        resource_id=resource_id,
        quantity=quantity,
        key_mode=key_mode,
        key_id=key_id,
        request_digest=request.request_digest,
        capacity_reservation_id=capacity_reservation_id,
        accepted_terms=request.accepted_terms,
        terms_digest=request.terms_digest,
        request_charge=request.request_charge,
    )


def _terms(accepted_terms: dict | None, request_charge: int | None) -> dict:
    if accepted_terms is None:
        return {}
    return {
        "accepted_terms": accepted_terms,
        "terms_digest": accepted_terms_digest(accepted_terms),
        "request_charge": request_charge,
    }


def _composed(config=CONFIG, *, credits: int = 1000) -> tuple[CapacityLedgerService, KeysService, object]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    migrate_database(engine, CHAIN)
    initialize(engine, config.profile)
    session_factory = sessionmaker(bind=engine)
    ledger = RouteLedger(session_factory, pool_facts=ResourcePoolFacts())
    ledger.register_resource(
        resource_id="svc-quota",
        capacity={"units": credits},
        resource_type="example.units",
        pool_id=config.profile.pool_id,
    )
    return (
        ledger,
        KeysService(session_factory=session_factory, capacity_ledger=ledger, config=config),
        engine,
    )


@pytest.fixture
def ledger_and_service() -> tuple[CapacityLedgerService, KeysService, object]:
    return _composed()


@pytest.fixture
def ledger(ledger_and_service) -> CapacityLedgerService:
    return ledger_and_service[0]


@pytest.fixture
def service(ledger_and_service) -> KeysService:
    return ledger_and_service[1]


def test_issue_new_key_grants_and_commits_quota(service, ledger):
    result = _issue(
        service,
        negotiation_id="0xe1",
        quantity=100,
        key_mode="new",
        **BUYER,
    )
    assert result["already_issued"] is False
    assert result["balance"] == 100
    # Self-describing secret: middlewares derive the key id from it.
    assert result["secret"].startswith(result["key_id"] + ".")
    assert result["key_id"] == derive_key_id(CONFIG.key_prefix, fulfillment_id(LABEL, "0xe1"))

    # New keys auto-bind to the purchasing marketplace principal.
    key = service.get_key(result["key_id"])
    assert (key["owner_scheme"], key["owner_id"]) == ("eip191", BUYER["buyer_id"])

    # Quota consumed and committed open-ended (credits don't expire).
    assert ledger.snapshot()[0]["available"]["units"] == 900
    reservation = ledger.get_reservation(result["capacity_reservation_id"])
    assert reservation["state"] == "leased"
    assert reservation["lease_end_utc"] is None


def test_issue_is_idempotent_on_negotiation_id(service, ledger):
    first = _issue(service, negotiation_id="0xe2", quantity=50, key_mode="new", **BUYER)
    again = _issue(service, negotiation_id="0xe2", quantity=50, key_mode="new", **BUYER)
    assert again["already_issued"] is True
    assert again["balance"] == 50  # no double grant
    assert ledger.snapshot()[0]["available"]["units"] == 950  # no double quota

    # Unused key: the retry rotates the secret so a lost response can't
    # strand the buyer. Old secret dies, new one verifies.
    assert again["secret"] is not None and again["secret"] != first["secret"]
    key_id = first["key_id"]
    assert service.verify(key_id=key_id, secret=first["secret"])["valid"] is False
    assert service.verify(key_id=key_id, secret=again["secret"])["valid"] is True

    # Once the key has consumed, the buyer evidently holds the secret:
    # no rotation, nothing returned.
    service.consume(key_id=key_id, amount=1, idempotency_key="c1")
    third = _issue(service, negotiation_id="0xe2", quantity=50, key_mode="new", **BUYER)
    assert third["secret"] is None
    assert service.verify(key_id=key_id, secret=again["secret"])["valid"] is True


@pytest.mark.parametrize(
    "changed",
    [
        {"quantity": 21},
        {"buyer_id": OTHER["buyer_id"]},
        {"issuance_service": "different-service"},
        {"resource_id": "different-quota"},
        {"key_mode": "existing", "key_id": "another-key"},
    ],
)
def test_changed_fulfillment_reuse_conflicts_before_mutation(service, ledger, changed):
    first = _issue(
        service,
        negotiation_id="0xchanged",
        quantity=20,
        key_mode="new",
        **BUYER,
    )
    replay = {
        "negotiation_id": "0xchanged",
        "quantity": 20,
        "key_mode": "new",
        **BUYER,
        **changed,
    }
    with pytest.raises(IssuanceError) as caught:
        _issue(service, **replay)
    assert caught.value.reason == "fulfillment_conflict"
    assert service.get_key(first["key_id"])["balance"] == 20
    assert ledger.snapshot()[0]["available"]["units"] == 980


def test_concurrent_exact_retry_commits_one_grant(service, ledger):
    def issue_once() -> dict:
        return _issue(
            service,
            negotiation_id="0xconcurrent",
            quantity=25,
            key_mode="new",
            **BUYER,
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: issue_once(), range(8)))
    assert {result["key_id"] for result in results} == {results[0]["key_id"]}
    assert service.get_key(results[0]["key_id"])["balance"] == 25
    assert ledger.snapshot()[0]["available"]["units"] == 975


def test_existing_key_top_up_rechecks_ownership(service):
    new = _issue(service, negotiation_id="0xe3", quantity=10, key_mode="new", **BUYER)
    key_id = new["key_id"]

    # The same EIP-191 address is normalized before exact-principal comparison.
    topped = _issue(
        service,
        negotiation_id="0xe4",
        quantity=5,
        key_mode="existing",
        key_id=key_id,
        buyer_scheme="eip191",
        buyer_id=BUYER["buyer_id"].upper().replace("0X", "0x"),
    )
    assert topped["balance"] == 15
    assert topped["secret"] is None  # top-ups never carry a secret

    with pytest.raises(IssuanceError) as exc:
        _issue(
            service,
            negotiation_id="0xe5",
            quantity=5,
            key_mode="existing",
            key_id=key_id,
            **OTHER,
        )
    assert exc.value.reason == "key_not_owned"

    with pytest.raises(IssuanceError) as exc:
        _issue(
            service,
            negotiation_id="0xe5-ed25519",
            quantity=5,
            key_mode="existing",
            key_id=key_id,
            **ED25519_BUYER,
        )
    assert exc.value.reason == "key_not_owned"

    with pytest.raises(IssuanceError) as exc:
        _issue(
            service,
            negotiation_id="0xe6",
            quantity=5,
            key_mode="existing",
            key_id="ak_missing",
            **BUYER,
        )
    assert exc.value.reason == "key_not_found"

    service.revoke(key_id)
    with pytest.raises(IssuanceError) as exc:
        _issue(
            service,
            negotiation_id="0xe7",
            quantity=5,
            key_mode="existing",
            key_id=key_id,
            **BUYER,
        )
    assert exc.value.reason == "key_revoked"


def test_issue_requires_a_complete_canonical_owner(service):
    with pytest.raises(ValueError, match="canonical owner"):
        _issue(service, negotiation_id="0xe8", quantity=10, key_mode="new")


def test_issue_commits_negotiation_hold_instead_of_reserving(service, ledger):
    hold = ledger.reserve(
        placement_key="0xheld:hold",
        claim={"offering_mode": PROFILE.offering_mode, "dimensions": {"units": 200}},
        deal_ref={"negotiation_id": "0xheld"},
        ttl_seconds=900,
    )
    result = _issue(
        service,
        negotiation_id="0xheld",
        quantity=200,
        key_mode="new",
        capacity_reservation_id=hold["capacity_reservation_id"],
        **BUYER,
    )
    assert result["capacity_reservation_id"] == hold["capacity_reservation_id"]
    # The hold was committed, not duplicated by a fresh reserve.
    assert ledger.snapshot()[0]["available"]["units"] == 800
    assert ledger.get_reservation(hold["capacity_reservation_id"])["state"] == "leased"


def test_quota_hold_is_bound_to_purchase(service, ledger):
    hold = ledger.reserve(
        placement_key="neg-other:hold",
        claim={"offering_mode": PROFILE.offering_mode, "dimensions": {"units": 1}},
        deal_ref={"negotiation_id": "neg-other"},
        ttl_seconds=900,
    )
    with pytest.raises(IssuanceError) as caught:
        _issue(
            service,
            negotiation_id="neg-purchase",
            quantity=200,
            key_mode="new",
            capacity_reservation_id=hold["capacity_reservation_id"],
            **BUYER,
        )
    assert caught.value.reason == "fulfillment_conflict"
    assert service.get_key(
        derive_key_id(CONFIG.key_prefix, fulfillment_id(LABEL, "neg-purchase"))
    ) is None
    assert ledger.snapshot()[0]["available"]["units"] == 999


def test_a_hold_of_other_credits_conflicts_with_the_purchase(service, ledger):
    hold = ledger.reserve(
        placement_key="0xcredits:hold",
        claim={"offering_mode": PROFILE.offering_mode, "dimensions": {"units": 199}},
        deal_ref={"negotiation_id": "0xcredits"},
        ttl_seconds=900,
    )
    with pytest.raises(IssuanceError) as caught:
        _issue(
            service,
            negotiation_id="0xcredits",
            quantity=200,
            key_mode="new",
            capacity_reservation_id=hold["capacity_reservation_id"],
            **BUYER,
        )
    assert caught.value.reason == "fulfillment_conflict"
    assert ledger.get_reservation(hold["capacity_reservation_id"])["state"] == "reserved"
    assert ledger.snapshot()[0]["available"]["units"] == 801


def test_expired_hold_replaced_and_replay_does_not_commit_twice(service, ledger):
    hold = ledger.reserve(
        placement_key="neg-expired:hold",
        claim={"offering_mode": PROFILE.offering_mode, "dimensions": {"units": 200}},
        deal_ref={"negotiation_id": "neg-expired"},
        ttl_seconds=-1,
    )
    issued = _issue(
        service,
        negotiation_id="neg-expired",
        quantity=200,
        key_mode="new",
        capacity_reservation_id=hold["capacity_reservation_id"],
        **BUYER,
    )
    assert issued["capacity_reservation_id"] != hold["capacity_reservation_id"]
    assert ledger.get_reservation(hold["capacity_reservation_id"])["state"] == "released"
    replay = _issue(
        service,
        negotiation_id="neg-expired",
        quantity=200,
        key_mode="new",
        capacity_reservation_id="missing-replacement-hint",
        **BUYER,
    )
    assert replay["request_digest"] == issued["request_digest"]
    assert replay["already_issued"] and replay["balance"] == 200
    assert ledger.snapshot()[0]["available"]["units"] == 800


def test_a_fresh_issuance_is_placed_under_its_fulfillment(service, ledger):
    """With no hold to commit, issuance reserves under the fulfillment's own
    placement, so a retry of it is recognised by that key."""
    result = _issue(service, negotiation_id="0xplaced", quantity=50, key_mode="new", **BUYER)

    with ledger._session_factory() as db:
        row = db.get(CapacityReservation, result["capacity_reservation_id"])
        assert row.placement_key == f"{result['fulfillment_id']}:issuance"
        assert row.escrow_uid == result["fulfillment_id"]


def test_issue_quota_exhausted_persists_nothing(service, ledger):
    with pytest.raises(IssuanceError) as exc:
        _issue(service, negotiation_id="0xbig", quantity=2000, key_mode="new", **BUYER)
    assert exc.value.reason == "quota_exhausted"
    missing_key_id = derive_key_id(CONFIG.key_prefix, fulfillment_id(LABEL, "0xbig"))
    assert service.get_key(missing_key_id) is None
    assert service.list_grants(missing_key_id) == []
    assert ledger.snapshot()[0]["available"]["units"] == 1000


def test_consume_decrements_with_402_and_idempotency(service):
    new = _issue(service, negotiation_id="0xc1", quantity=3, key_mode="new", **BUYER)
    key_id = new["key_id"]

    assert service.consume(key_id=key_id, amount=2, idempotency_key="c2") == {
        "ok": True,
        "consumed": 2,
        "balance": 1,
    }
    short = service.consume(key_id=key_id, amount=2, idempotency_key="c3")
    assert short == {"ok": False, "reason": "insufficient_credits", "balance": 1}

    # Idempotent flushes: the same key applies once.
    first = service.consume(key_id=key_id, amount=1, idempotency_key="req-1")
    assert first["ok"] is True and first["balance"] == 0
    dup = service.consume(key_id=key_id, amount=1, idempotency_key="req-1")
    assert dup == {"ok": True, "consumed": 0, "duplicate": True, "balance": 0}

    assert service.consume(key_id="ak_missing", amount=1, idempotency_key="c4")["reason"] == "key_not_found"
    service.revoke(key_id)
    assert service.consume(key_id=key_id, amount=1, idempotency_key="c5")["reason"] == "key_revoked"

    with pytest.raises(ValueError):
        service.consume(key_id=key_id, amount=0, idempotency_key="c6")


def test_a_recorded_consumption_is_a_duplicate_before_the_keys_status(service):
    """A repeat applied before the revocation is answered as applied and
    charges nothing, while a new consumption is refused as revoked."""
    new = _issue(service, negotiation_id="0xc2", quantity=3, key_mode="new", **BUYER)
    key_id = new["key_id"]
    service.consume(key_id=key_id, amount=1, idempotency_key="before-revoke")
    service.revoke(key_id)

    repeated = service.consume(key_id=key_id, amount=1, idempotency_key="before-revoke")
    refused = service.consume(key_id=key_id, amount=1, idempotency_key="after-revoke")

    assert repeated == {"ok": True, "consumed": 0, "duplicate": True, "balance": 2}
    assert refused == {"ok": False, "reason": "key_revoked", "balance": 2}
    assert [event["idempotency_key"] for event in service.list_usage(key_id)] == ["before-revoke"]


def test_consume_batch_keeps_order_and_isolates_failures(service):
    a = _issue(service, negotiation_id="0xb1", quantity=5, key_mode="new", **BUYER)
    results = service.consume_batch(
        [
            {"key_id": a["key_id"], "amount": 3, "idempotency_key": "r1"},
            {"key_id": "ak_missing", "amount": 1, "idempotency_key": "i1"},
            {"key_id": a["key_id"], "amount": 3, "idempotency_key": "i2"},  # only 2 left
            {"key_id": a["key_id"], "amount": 2, "idempotency_key": "i3"},
        ]
    )
    assert [r["ok"] for r in results] == [True, False, False, True]
    assert results[-1]["balance"] == 0


def test_a_top_up_onto_a_revoked_key_is_refused_without_a_grant(service, ledger):
    new = _issue(service, negotiation_id="0xr1", quantity=4, key_mode="new", **BUYER)
    service.revoke(new["key_id"])
    before = ledger.snapshot()[0]["available"]["units"]

    with pytest.raises(IssuanceError) as refused:
        _issue(service, negotiation_id="0xr2", quantity=2, key_mode="existing", key_id=new["key_id"], **BUYER)

    assert refused.value.reason == "key_revoked"
    assert service.get_key(new["key_id"])["balance"] == 4
    assert len(service.list_grants(new["key_id"])) == 1
    assert ledger.snapshot()[0]["available"]["units"] == before


def test_verify_checks_secret_and_status(service):
    new = _issue(service, negotiation_id="0xv1", quantity=1, key_mode="new", **BUYER)
    key_id, secret = new["key_id"], new["secret"]

    assert service.verify(key_id=key_id, secret=secret)["valid"] is True
    assert service.verify(key_id=key_id, secret="wrong")["valid"] is False
    assert service.verify(key_id="ak_missing", secret=secret)["valid"] is False

    service.revoke(key_id)
    after = service.verify(key_id=key_id, secret=secret)
    assert after["valid"] is False and after["status"] == "revoked"


def test_adjust_records_grant_and_refuses_negative_balance(service):
    new = _issue(service, negotiation_id="0xa1", quantity=10, key_mode="new", **BUYER)
    key_id = new["key_id"]

    adjusted = service.adjust(key_id=key_id, delta=5, reason="goodwill")
    assert adjusted["balance"] == 15

    with pytest.raises(ValueError):
        service.adjust(key_id=key_id, delta=-100)
    assert service.adjust(key_id="ak_missing", delta=1) is None

    grants = service.list_grants(key_id)
    assert [(g["quantity"], g["reason"]) for g in grants] == [
        (10, "issuance"),
        (5, "goodwill"),
    ]
    assert grants[0]["negotiation_id"] == "0xa1" and grants[1]["negotiation_id"] is None


def _two_purchases(service, *, spent: int = 0) -> tuple[str, str, str]:
    """A key bought with 600 and topped up with 300, ``spent`` of it consumed: the key, and each grant's identity."""
    first = _issue(service, negotiation_id="0xlot-a", quantity=600, key_mode="new", **BUYER)
    key_id = first["key_id"]
    second = _issue(service, negotiation_id="0xlot-b", quantity=300, key_mode="existing", key_id=key_id, **BUYER)
    if spent:
        assert service.consume(key_id=key_id, amount=spent, idempotency_key="spent")["ok"]
    return key_id, first["fulfillment_id"], second["fulfillment_id"]


def _cancel(service, fulfillment_id: str, reference: str = "tx-1:events:7") -> dict:
    return service.cancel_grant(fulfillment_id, reason="payment_reversed", reference=reference)


@pytest.mark.parametrize(("cancelled", "unused"), [("first", 0), ("second", 300)])
def test_the_newest_purchase_holds_what_is_unspent(cancelled, unused):
    """The specification's figures: of 1000 bought, then 500 topped up, 1200 are spent."""
    _, service, _ = _composed(credits=2000)
    first = _issue(service, negotiation_id="0xlot-a", quantity=1000, key_mode="new", **BUYER)
    key_id = first["key_id"]
    second = _issue(service, negotiation_id="0xlot-b", quantity=500, key_mode="existing", key_id=key_id, **BUYER)
    service.consume(key_id=key_id, amount=1200, idempotency_key="spent")

    grant = {"first": first, "second": second}[cancelled]["fulfillment_id"]
    assert _cancel(service, grant) == {
        "key_id": key_id, "fulfillment_id": grant, "cancelled": unused, "balance": 300 - unused,
    }


def test_a_spent_purchase_is_cancelled(service):
    key_id, first, _ = _two_purchases(service, spent=700)

    assert _cancel(service, first) == {"key_id": key_id, "fulfillment_id": first, "cancelled": 0, "balance": 200}
    assert service.get_key(key_id)["balance"] == 200


@pytest.mark.parametrize("order", list(permutations(range(3))))
def test_cancelling_one_purchase_leaves_the_others_figure_as_it_was(service, order):
    """Of 600 then 300 then 100, with 450 spent, the oldest has 150 left and each newer its whole quantity.

    Whichever is cancelled first, every other purchase still has what it had.
    """
    key_id, first, second = _two_purchases(service, spent=450)
    third = _issue(service, negotiation_id="0xlot-c", quantity=100, key_mode="existing", key_id=key_id, **BUYER)
    figures = {first: 150, second: 300, third["fulfillment_id"]: 100}

    fulfillments = list(figures)

    assert {fulfillments[i]: _cancel(service, fulfillments[i])["cancelled"] for i in order} == figures
    assert service.get_key(key_id)["balance"] == 0


def test_a_negative_adjustment_is_spending_and_a_positive_one_a_lot_of_its_own(service):
    key_id, first, second = _two_purchases(service)
    service.adjust(key_id=key_id, delta=-650, reason="correction")
    service.adjust(key_id=key_id, delta=40, reason="goodwill")

    # 290 remain: the adjustment's 40 and 250 of the top-up.
    assert _cancel(service, first)["cancelled"] == 0
    assert _cancel(service, second) == {
        "key_id": key_id, "fulfillment_id": second, "cancelled": 250, "balance": 40,
    }


def test_a_cancellation_leaves_quota_committed_and_the_keys_status(service, ledger):
    key_id, _, second = _two_purchases(service)
    before = ledger.snapshot()[0]["available"]

    _cancel(service, second)

    assert before == ledger.snapshot()[0]["available"] == {"units": 100}
    assert service.get_key(key_id)["status"] == "active"


def test_a_cancellation_is_repeated(ledger_and_service):
    """A repeat after a top-up, naming another reference, answers what was first cancelled and changes nothing."""
    _, service, engine = ledger_and_service
    key_id, _, second = _two_purchases(service, spent=100)
    assert _cancel(service, second)["cancelled"] == 300
    _issue(service, negotiation_id="0xlot-c", quantity=50, key_mode="existing", key_id=key_id, **BUYER)

    repeated = _cancel(service, second, reference="tx-1:events:9")

    assert repeated == {"key_id": key_id, "fulfillment_id": second, "cancelled": 300, "balance": 550}
    assert service.get_key(key_id)["balance"] == 550
    with Session(engine) as db:
        (row,) = db.query(GrantCancellationRecord).all()
        assert (row.reason, row.reference, row.cancelled) == ("payment_reversed", "tx-1:events:7", 300)


def test_a_cancelled_key_is_topped_up(service):
    issued = _issue(service, negotiation_id="0xonly", quantity=20, key_mode="new", **BUYER)
    key_id = issued["key_id"]
    assert _cancel(service, issued["fulfillment_id"])["balance"] == 0
    assert service.consume(key_id=key_id, amount=1, idempotency_key="c1")["reason"] == "insufficient_credits"

    _issue(service, negotiation_id="0xagain", quantity=5, key_mode="existing", key_id=key_id, **BUYER)

    assert service.consume(key_id=key_id, amount=1, idempotency_key="c2") == {"ok": True, "consumed": 1, "balance": 4}


def test_a_revoked_keys_purchase_is_cancelled_and_the_key_stays_revoked(service):
    issued = _issue(service, negotiation_id="0xrevoked", quantity=20, key_mode="new", **BUYER)
    service.revoke(issued["key_id"])

    assert _cancel(service, issued["fulfillment_id"])["cancelled"] == 20
    assert service.get_key(issued["key_id"])["status"] == "revoked"


def test_a_grant_never_issued_is_not_cancelled(service):
    key_id, _, _ = _two_purchases(service)

    assert _cancel(service, "f-unknown") is None
    assert service.get_key(key_id)["balance"] == 900


def test_a_purchase_beyond_2_63_is_cancelled_exactly():
    quantity = 10**20
    _, service, _ = _composed(credits=2 * quantity)
    issued = _issue(service, negotiation_id="0xwhole", quantity=quantity, key_mode="new", **BUYER)
    service.consume(key_id=issued["key_id"], amount=1, idempotency_key="c1")

    assert AuthorityRouteService(service).cancel_grant(
        issued["fulfillment_id"], reason="payment_reversed", reference="tx-1:events:7"
    ) == {
        "key_id": issued["key_id"], "fulfillment_id": issued["fulfillment_id"],
        "cancelled": str(quantity - 1), "balance": 0,
    }


def test_a_balance_past_2_63_is_consumed_exactly_and_answered_as_text():
    """Balances are exact past 2^53 and past an SQLite integer's 2^63 - 1, and
    every answer writes a value beyond 2^53 - 1 as decimal text. The issuance
    is one token at eighteen decimals; the balance is then raised past 2^63 by
    an adjustment."""
    ledger, service, _ = _composed(credits=2 * 10**18)
    routes = AuthorityRouteService(service)
    token = 10**18
    new = _issue(service, negotiation_id="0xd1", quantity=token, key_mode="new", **BUYER)
    key_id = new["key_id"]
    assert new["balance"] == token

    consumed = routes.consume(key_id, amount=10**16, idempotency_key="d1")
    assert consumed == {"ok": True, "consumed": "10000000000000000", "balance": "990000000000000000"}

    routes.adjust(key_id, delta=10**20 - 99 * 10**16, reason="raise")
    after = routes.consume(key_id, amount=10**16, idempotency_key="d2")
    assert after == {"ok": True, "consumed": "10000000000000000", "balance": "99990000000000000000"}
    assert service.get_key(key_id)["balance"] == 99_990_000_000_000_000_000
    assert routes.verify(key_id, secret=new["secret"])["balance"] == "99990000000000000000"
    assert [g["quantity"] for g in routes.list_grants(key_id)["grants"]] == [
        "1000000000000000000",
        "99010000000000000000",
    ]
    assert [e["amount"] for e in routes.list_usage(key_id, after_id=0, limit=10)["events"]] == [
        "10000000000000000",
        "10000000000000000",
    ]
    assert ledger.snapshot()[0]["available"]["units"] == 2 * 10**18 - token


def test_an_eighteen_decimal_purchase_is_issued_and_consumed():
    """A hundred tokens at eighteen decimals, past what an SQLite integer
    holds, are reserved, issued and consumed exactly."""
    ledger, service, _ = _composed(credits=10**21)
    routes = AuthorityRouteService(service)
    new = _issue(service, negotiation_id="0xq1", quantity=10**20, key_mode="new", **BUYER)
    assert new["balance"] == 10**20

    consumed = routes.consume(new["key_id"], amount=10**16, idempotency_key="q1")

    assert consumed == {"ok": True, "consumed": "10000000000000000", "balance": "99990000000000000000"}
    assert service.get_key(new["key_id"])["balance"] == 99_990_000_000_000_000_000
    assert ledger.snapshot()[0]["available"] == {"units": 9 * 10**20}


def test_a_quota_past_28_digits_is_left_exactly():
    """A route's quota past 10^28 credits is reserved against exactly: 10^30 + 7
    less a 10^20 purchase leaves its last digit, and a purchase of the exact
    remainder fits while one credit more is refused."""
    capacity = 10**30 + 7
    ledger, service, _ = _composed(credits=capacity)
    _issue(service, negotiation_id="0xd1", quantity=10**20, key_mode="new", **BUYER)
    remainder = capacity - 10**20
    assert ledger.snapshot()[0]["available"] == {"units": remainder}

    with pytest.raises(IssuanceError) as refused:
        _issue(service, negotiation_id="0xd2", quantity=remainder + 1, key_mode="new", **BUYER)
    assert refused.value.reason == "quota_exhausted"
    _issue(service, negotiation_id="0xd3", quantity=remainder, key_mode="new", **BUYER)
    assert ledger.snapshot()[0]["available"] == {"units": 0}


def test_a_purchase_beyond_2_63_reserves_quota():
    """The authority's own reservation and a purchase-time hold, claimed
    through ``credit_claim`` as the Arkhai-payments stage claims it, each hold
    10^20 credits exactly in the ledger's dimensions, and neither the
    resource's nor the reservations' scalar mirrors carry a credit."""
    ledger, service, engine = _composed(credits=10**21)
    reserved = _issue(service, negotiation_id="0xq2", quantity=10**20, key_mode="new", **BUYER)
    hold = ledger.reserve(
        placement_key="0xq3:hold",
        claim=credit_claim(
            offering_mode=PROFILE.offering_mode, resource_id="svc-quota", quantity=10**20
        ),
        deal_ref={"negotiation_id": "0xq3"},
        ttl_seconds=900,
    )
    held = _issue(
        service,
        negotiation_id="0xq3",
        quantity=10**20,
        key_mode="new",
        capacity_reservation_id=hold["capacity_reservation_id"],
        **BUYER,
    )

    assert held["capacity_reservation_id"] == hold["capacity_reservation_id"]
    for issued in (reserved, held):
        reservation = ledger.get_reservation(issued["capacity_reservation_id"])
        assert (reservation["state"], reservation["dimensions"]) == ("leased", {"units": 10**20})
    row = ledger.snapshot()[0]
    assert (row["capacity"], row["available"]) == ({"units": 10**21}, {"units": 8 * 10**20})
    assert (row["value"], row["available_units"]) == (None, None)
    with Session(engine) as db:
        assert db.query(CapacityBucket.total_units).scalar() is None
        assert {units for (units,) in db.query(CapacityReservation.units)} == {0}


def test_a_balance_would_leave_the_uint256_domain(service, ledger):
    new = _issue(service, negotiation_id="0xm1", quantity=10, key_mode="new", **BUYER)
    key_id = new["key_id"]
    service.adjust(key_id=key_id, delta=UINT256_MAX - 15, reason="raise")
    available = ledger.snapshot()[0]["available"]["units"]

    with pytest.raises(ValueError, match=r"2\^256 - 1"):
        _issue(service, negotiation_id="0xm2", quantity=10, key_mode="existing", key_id=key_id, **BUYER)
    with pytest.raises(ValueError, match=r"2\^256 - 1"):
        service.adjust(key_id=key_id, delta=6)
    refused = AuthorityRouteService(service)
    with pytest.raises(RouteRefusal) as answered:
        refused.adjust(key_id, delta=6, reason=None)

    assert answered.value.status_code == 409
    assert "2^256 - 1" in answered.value.body["detail"]
    assert service.get_key(key_id)["balance"] == UINT256_MAX - 5
    assert [g["reason"] for g in service.list_grants(key_id)] == ["issuance", "raise"]
    assert ledger.snapshot()[0]["available"]["units"] == available
    # The largest balance the domain holds is admitted.
    assert service.adjust(key_id=key_id, delta=5)["balance"] == UINT256_MAX


def test_usage_log_pages_by_event_id(service):
    new = _issue(service, negotiation_id="0xu1", quantity=10, key_mode="new", **BUYER)
    for i in range(4):
        service.consume(key_id=new["key_id"], amount=1, idempotency_key=f"r{i}")
    events = service.list_usage(new["key_id"])
    assert len(events) == 4
    page = service.list_usage(new["key_id"], after_id=events[1]["id"], limit=2)
    assert [e["idempotency_key"] for e in page] == ["r2", "r3"]


# The profile replaces every offering-mode literal.


def _issue_under(config, service, negotiation_id, *, capacity_reservation_id=None):
    owner = Identity(scheme=IdentityScheme("eip191"), identifier=BUYER["buyer_id"])
    request = issuance_request(
        config.label, negotiation_id=negotiation_id, owner=owner, service="svc",
        resource_id="svc-quota", quantity=5, key=KeyDisposition(mode="new"),
    )
    return service.issue(
        fulfillment_id=request.fulfillment_id, negotiation_id=negotiation_id,
        owner_scheme=owner.scheme.value, owner_id=owner.identifier, service="svc",
        resource_id="svc-quota", quantity=5, key_mode="new", key_id=None,
        request_digest=request.request_digest, capacity_reservation_id=capacity_reservation_id,
    )


def test_a_reservation_under_the_profiles_mode_is_committed_and_another_mode_refused():
    config = config_for("inference")
    ledger, service, _ = _composed(config)

    hold = ledger.reserve(
        placement_key="neg-own-mode:hold",
        claim={"offering_mode": "inference", "dimensions": {"units": 5}},
        deal_ref={"negotiation_id": "neg-own-mode"},
        ttl_seconds=900,
    )
    issued = _issue_under(config, service, "neg-own-mode", capacity_reservation_id=hold["capacity_reservation_id"])
    assert issued["capacity_reservation_id"] == hold["capacity_reservation_id"]
    assert ledger.get_reservation(hold["capacity_reservation_id"])["state"] == "leased"

    # The seeded pool declares only the profile's mode, so the other mode is refused at admission.
    with pytest.raises(UndeclaredOfferingModeError):
        ledger.reserve(
            placement_key="neg-other-mode:hold",
            claim={"offering_mode": "api_credits", "dimensions": {"units": 5}},
            deal_ref={"negotiation_id": "neg-other-mode"},
            ttl_seconds=900,
        )


def test_a_hold_under_another_mode_conflicts_with_the_purchase():
    config = config_for("inference")
    ledger, service, _ = _composed(config)
    hold = ledger.reserve(
        placement_key="neg-other:hold",
        claim={"offering_mode": "inference", "dimensions": {"units": 5}},
        deal_ref={"negotiation_id": "neg-other"},
        ttl_seconds=900,
    )
    with pytest.raises(IssuanceError) as refused:
        _issue_under(config, service, "neg-purchase", capacity_reservation_id=hold["capacity_reservation_id"])
    assert refused.value.reason == "fulfillment_conflict"


def test_a_fresh_reservation_claims_the_profiles_mode_and_the_result_carries_its_label():
    config = config_for("inference")
    ledger, service, _ = _composed(config)
    issued = _issue_under(config, service, "neg-fresh")
    reservation = ledger.get_reservation(issued["capacity_reservation_id"])
    assert reservation["offering_mode"] == "inference"
    assert issued["schema"] == config.label.issuance_result_schema
    assert issued["key_id"].startswith(f"{config.key_prefix}_")


# Accepted terms and key scope

TERMS = {"attestation": None, "rate_card": {"asset": "USD/6", "request_credits": 1}}
REPRICED = {"attestation": None, "rate_card": {"asset": "USD/6", "request_credits": 10}}


def _pinned_key(service, negotiation_id="0xp1", **overrides):
    fields = {"accepted_terms": TERMS, "request_charge": 1, **overrides}
    return _issue(service, negotiation_id=negotiation_id, quantity=10, key_mode="new", **BUYER, **fields)


def _secret_of(result) -> str:
    return result["secret"]


def test_a_pinned_issuance_stores_its_terms_and_its_result_carries_none(service):
    pinned = _pinned_key(service)
    unpinned = _issue(service, negotiation_id="0xu1", quantity=10, key_mode="new", **BUYER)

    assert set(pinned) == set(unpinned)
    assert not {"accepted_terms", "terms_digest", "request_charge"} & set(pinned)
    grant = service.list_grants(pinned["key_id"])[0]
    assert (grant["accepted_terms"], grant["terms_digest"], grant["request_charge"]) == (
        TERMS, accepted_terms_digest(TERMS), 1,
    )
    assert "accepted_terms" not in service.list_grants(unpinned["key_id"])[0]


def test_verify_returns_a_pinned_keys_terms_and_nothing_for_an_unpinned_key(service):
    pinned = _pinned_key(service)
    unpinned = _issue(service, negotiation_id="0xu1", quantity=10, key_mode="new", **BUYER)

    verified = service.verify(key_id=pinned["key_id"], secret=_secret_of(pinned))
    assert verified == {
        "valid": True, "status": "active", "balance": 10,
        "accepted_terms": TERMS, "terms_digest": accepted_terms_digest(TERMS), "request_charge": 1,
    }
    assert service.verify(key_id=unpinned["key_id"], secret=_secret_of(unpinned)) == {
        "valid": True, "status": "active", "balance": 10,
    }


def test_a_terms_digest_that_does_not_match_its_payload_is_refused(service, ledger):
    with pytest.raises(IssuanceError) as exc:
        service.issue(
            fulfillment_id=fulfillment_id(LABEL, "0xbad"), negotiation_id="0xbad",
            owner_scheme=BUYER["buyer_scheme"], owner_id=BUYER["buyer_id"],
            service="test-service", resource_id="svc-quota", quantity=1, key_mode="new",
            request_digest="sha256:" + "0" * 64, accepted_terms=TERMS,
            terms_digest="sha256:" + "1" * 64, request_charge=1,
        )
    assert exc.value.reason == "terms_digest_mismatch"
    assert ledger.snapshot()[0]["available"]["units"] == 1000


@pytest.mark.parametrize(
    "changed",
    [
        {"issuance_service": "other-service"},
        {"resource_id": "other-quota"},
        {"accepted_terms": REPRICED, "request_charge": 10},
        {"accepted_terms": None, "request_charge": None},
    ],
    ids=["service", "resource", "terms", "unpinned"],
)
def test_a_top_up_outside_the_first_grants_scope_is_refused_and_changes_nothing(service, ledger, changed):
    key = _pinned_key(service)
    fields = {"accepted_terms": TERMS, "request_charge": 1, **changed}

    with pytest.raises(IssuanceError) as exc:
        _issue(service, negotiation_id="0xp2", quantity=5, key_mode="existing", key_id=key["key_id"], **BUYER, **fields)

    assert exc.value.reason == "key_out_of_scope"
    assert len(service.list_grants(key["key_id"])) == 1
    assert service.get_key(key["key_id"])["balance"] == 10
    assert ledger.snapshot()[0]["available"]["units"] == 990


def test_a_top_up_inside_the_scope_is_granted(service):
    key = _pinned_key(service)
    topped = _issue(service, negotiation_id="0xp2", quantity=5, key_mode="existing", key_id=key["key_id"], **BUYER, accepted_terms=TERMS, request_charge=1)
    assert topped["balance"] == 15


def test_an_unpinned_key_admits_only_unpinned_top_ups(service):
    key = _issue(service, negotiation_id="0xu1", quantity=10, key_mode="new", **BUYER)
    assert _issue(service, negotiation_id="0xu2", quantity=5, key_mode="existing", key_id=key["key_id"], **BUYER)["balance"] == 15
    with pytest.raises(IssuanceError) as exc:
        _issue(service, negotiation_id="0xu3", quantity=5, key_mode="existing", key_id=key["key_id"], **BUYER, accepted_terms=TERMS, request_charge=1)
    assert exc.value.reason == "key_out_of_scope"


def test_a_replay_with_other_terms_conflicts(service):
    _pinned_key(service)
    with pytest.raises(IssuanceError) as exc:
        _pinned_key(service, accepted_terms=REPRICED, request_charge=10)
    assert exc.value.reason == "fulfillment_conflict"
    assert _pinned_key(service)["already_issued"] is True


@pytest.mark.parametrize(
    "scope",
    [{"service": "other-service"}, {"resource_id": "other-quota"}, {"service": "other-service", "resource_id": "svc-quota"}],
)
def test_verify_and_consume_outside_the_keys_scope_refuse_uncharged(service, scope):
    key = _pinned_key(service)

    assert service.verify(key_id=key["key_id"], secret=_secret_of(key), **scope) == {
        "valid": False, "status": "key_out_of_scope", "balance": 0,
    }
    assert service.consume(key_id=key["key_id"], amount=1, **scope, idempotency_key="c7") == {
        "ok": False, "reason": "key_out_of_scope", "balance": 0,
    }
    assert service.get_key(key["key_id"])["balance"] == 10
    assert service.list_usage(key["key_id"]) == []


def test_a_batched_consume_is_scoped_per_item(service):
    key = _pinned_key(service)
    inside = {"service": "test-service", "resource_id": "svc-quota"}

    results = service.consume_batch(
        [
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b1", "service": "other-service"},
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b2", **inside},
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b3", "resource_id": "other-quota"},
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b4"},
        ]
    )

    assert results == [
        {"ok": False, "reason": "key_out_of_scope", "balance": 0},
        {"ok": True, "consumed": 1, "balance": 9},
        {"ok": False, "reason": "key_out_of_scope", "balance": 0},
        {"ok": True, "consumed": 1, "balance": 8},
    ]
    assert len(service.list_usage(key["key_id"])) == 2


def test_verify_and_consume_inside_or_without_a_scope_admit_and_charge(service):
    key = _pinned_key(service)
    scope = {"service": "test-service", "resource_id": "svc-quota"}

    assert service.verify(key_id=key["key_id"], secret=_secret_of(key), **scope)["valid"] is True
    assert service.consume(key_id=key["key_id"], amount=1, **scope, idempotency_key="c8") == {"ok": True, "consumed": 1, "balance": 9}
    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="c9") == {"ok": True, "consumed": 1, "balance": 8}
    assert service.verify(key_id=key["key_id"], secret="wrong", **scope) == {
        "valid": False, "status": "active", "balance": 8,
    }


# A pinned key's charge


def test_a_pinned_key_charged_another_amount_is_refused_carrying_its_unchanged_balance(service):
    key = _pinned_key(service)

    assert service.consume(key_id=key["key_id"], amount=2, idempotency_key="c10") == {
        "ok": False, "reason": "charge_mismatch", "balance": 10,
    }
    assert service.get_key(key["key_id"])["balance"] == 10
    assert service.list_usage(key["key_id"]) == []


def test_a_mismatch_beyond_the_balance_is_a_mismatch_not_insufficient_credits(service):
    key = _pinned_key(service)

    assert service.consume(key_id=key["key_id"], amount=11, idempotency_key="c11") == {
        "ok": False, "reason": "charge_mismatch", "balance": 10,
    }


def test_a_key_refusal_precedes_a_mismatch(service):
    key = _pinned_key(service)

    assert service.consume(key_id=key["key_id"], amount=2, service="other-service", idempotency_key="c12") == {
        "ok": False, "reason": "key_out_of_scope", "balance": 0,
    }
    service.revoke(key["key_id"])
    assert service.consume(key_id=key["key_id"], amount=2, idempotency_key="c13") == {
        "ok": False, "reason": "key_revoked", "balance": 10,
    }


def test_a_request_repeated_at_another_amount_is_a_mismatch_not_a_duplicate(service):
    key = _pinned_key(service)
    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1")["ok"] is True

    assert service.consume(key_id=key["key_id"], amount=2, idempotency_key="r1") == {
        "ok": False, "reason": "charge_mismatch", "balance": 9,
    }
    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1") == {
        "ok": True, "consumed": 0, "duplicate": True, "balance": 9,
    }


def test_a_batch_refuses_its_mismatched_item_in_place_and_applies_the_others(service):
    key = _pinned_key(service)

    results = service.consume_batch(
        [
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b1"},
            {"key_id": key["key_id"], "amount": 3, "idempotency_key": "b2"},
            {"key_id": key["key_id"], "amount": 1, "idempotency_key": "b3"},
        ]
    )

    assert results == [
        {"ok": True, "consumed": 1, "balance": 9},
        {"ok": False, "reason": "charge_mismatch", "balance": 9},
        {"ok": True, "consumed": 1, "balance": 8},
    ]
    assert len(service.list_usage(key["key_id"])) == 2


def test_an_unpinned_key_is_charged_the_amount_sent(service):
    key = _issue(service, negotiation_id="0xu1", quantity=10, key_mode="new", **BUYER)

    assert service.consume(key_id=key["key_id"], amount=3, idempotency_key="c14") == {"ok": True, "consumed": 3, "balance": 7}
    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="c15") == {"ok": True, "consumed": 1, "balance": 6}


# The order a consumption is judged in


def test_a_recorded_key_repeated_out_of_scope_is_refused_without_a_balance(service):
    key = _pinned_key(service)
    service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1")

    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1", service="other-service") == {
        "ok": False, "reason": "key_out_of_scope", "balance": 0,
    }


def test_a_pinned_keys_repeat_at_its_charge_is_a_duplicate_after_revocation(service):
    key = _pinned_key(service)
    service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1")
    service.revoke(key["key_id"])

    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1") == {
        "ok": True, "consumed": 0, "duplicate": True, "balance": 9,
    }


def test_a_revocation_precedes_a_pinned_keys_changed_repeat(service):
    key = _pinned_key(service)
    service.consume(key_id=key["key_id"], amount=1, idempotency_key="r1")
    service.revoke(key["key_id"])

    assert service.consume(key_id=key["key_id"], amount=2, idempotency_key="r1") == {
        "ok": False, "reason": "key_revoked", "balance": 9,
    }


def test_an_unpinned_keys_repeat_at_another_amount_is_a_duplicate(service):
    key = _issue(service, negotiation_id="0xu2", quantity=10, key_mode="new", **BUYER)
    service.consume(key_id=key["key_id"], amount=3, idempotency_key="r1")

    assert service.consume(key_id=key["key_id"], amount=5, idempotency_key="r1") == {
        "ok": True, "consumed": 0, "duplicate": True, "balance": 7,
    }
    service.revoke(key["key_id"])
    assert service.consume(key_id=key["key_id"], amount=5, idempotency_key="r1")["duplicate"] is True


def test_a_mismatch_precedes_the_balance(service):
    key = _pinned_key(service)
    for index in range(10):
        service.consume(key_id=key["key_id"], amount=1, idempotency_key=f"spend-{index}")

    assert service.consume(key_id=key["key_id"], amount=2, idempotency_key="over") == {
        "ok": False, "reason": "charge_mismatch", "balance": 0,
    }
    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="over") == {
        "ok": False, "reason": "insufficient_credits", "balance": 0,
    }


def test_a_batch_judges_each_item_in_the_consume_order(service):
    pinned = _pinned_key(service)
    unpinned = _issue(service, negotiation_id="0xu3", quantity=10, key_mode="new", **BUYER)
    service.consume(key_id=pinned["key_id"], amount=1, idempotency_key="p1")
    service.consume(key_id=unpinned["key_id"], amount=2, idempotency_key="u1")

    results = service.consume_batch(
        [
            {"key_id": "ak_missing", "amount": 1, "idempotency_key": "p1"},
            {"key_id": pinned["key_id"], "amount": 1, "idempotency_key": "p1", "service": "other-service"},
            {"key_id": pinned["key_id"], "amount": 1, "idempotency_key": "p1"},
            {"key_id": pinned["key_id"], "amount": 2, "idempotency_key": "p1"},
            {"key_id": unpinned["key_id"], "amount": 4, "idempotency_key": "u1"},
        ]
    )

    assert results == [
        {"ok": False, "reason": "key_not_found", "balance": 0},
        {"ok": False, "reason": "key_out_of_scope", "balance": 0},
        {"ok": True, "consumed": 0, "duplicate": True, "balance": 9},
        {"ok": False, "reason": "charge_mismatch", "balance": 9},
        {"ok": True, "consumed": 0, "duplicate": True, "balance": 8},
    ]


# Terms pinning no request charge, as a metering domain's grant pins them: where
# the authority meters, such a key is debited by settle alone; where it meters
# nothing, it is consumed as an unpinned key is.

PRICED = {"attestation": None, "price": {"usage": [{"unit": "prompt_tokens", "rate": "1"}]}}


def _unpriced_key(service, negotiation_id="0xt1", **overrides):
    fields = {"accepted_terms": PRICED, "request_charge": None, **overrides}
    return _issue(service, negotiation_id=negotiation_id, quantity=10, key_mode="new", **BUYER, **fields)


def test_an_issuance_with_terms_and_no_charge_stores_the_terms_alone(service):
    key = _unpriced_key(service)

    grant = service.list_grants(key["key_id"])[0]
    assert (grant["accepted_terms"], grant["terms_digest"]) == (PRICED, accepted_terms_digest(PRICED))
    assert "request_charge" not in grant
    assert service.verify(key_id=key["key_id"], secret=_secret_of(key)) == {
        "valid": True, "status": "active", "balance": 10,
        "accepted_terms": PRICED, "terms_digest": accepted_terms_digest(PRICED),
    }


def test_a_replay_of_terms_with_no_charge_is_answered_and_one_with_a_charge_conflicts(service, ledger):
    key = _unpriced_key(service)

    assert _unpriced_key(service)["already_issued"] is True
    with pytest.raises(IssuanceError) as exc:
        _unpriced_key(service, request_charge=1)
    assert exc.value.reason == "fulfillment_conflict"
    pinned = _pinned_key(service, negotiation_id="0xt2", accepted_terms=PRICED)
    with pytest.raises(IssuanceError) as exc:
        _unpriced_key(service, negotiation_id="0xt2")
    assert exc.value.reason == "fulfillment_conflict"
    assert [len(service.list_grants(k["key_id"])) for k in (key, pinned)] == [1, 1]
    assert ledger.snapshot()[0]["available"]["units"] == 980


def test_a_key_pinning_no_charge_admits_only_top_ups_pinning_none(service):
    key = _unpriced_key(service)
    top_up = {"quantity": 5, "key_mode": "existing", "key_id": key["key_id"], **BUYER, "accepted_terms": PRICED}

    assert _issue(service, negotiation_id="0xt3", **top_up)["balance"] == 15
    with pytest.raises(IssuanceError) as exc:
        _issue(service, negotiation_id="0xt4", **top_up, request_charge=1)
    assert exc.value.reason == "key_out_of_scope"


def test_a_key_pinning_no_charge_is_charged_the_amount_sent_where_nothing_is_metered(service):
    key = _unpriced_key(service)

    assert service.consume(key_id=key["key_id"], amount=3, idempotency_key="t1") == {
        "ok": True, "consumed": 3, "balance": 7,
    }
    assert service.consume(key_id=key["key_id"], amount=5, idempotency_key="t1") == {
        "ok": True, "consumed": 0, "duplicate": True, "balance": 7,
    }
    assert service.consume_batch([{"key_id": key["key_id"], "amount": 2, "idempotency_key": "t2"}]) == [
        {"ok": True, "consumed": 2, "balance": 5},
    ]


def test_a_key_pinning_no_charge_is_refused_metered_key_where_its_domain_meters():
    usage = MagicMock(spec=UsageContribution)
    _, service, _ = _composed(replace(CONFIG, metering=Metering(usage=usage, hold_seconds=600)))
    key = _unpriced_key(service)

    assert service.consume(key_id=key["key_id"], amount=1, idempotency_key="t1") == {
        "ok": False, "reason": "metered_key", "balance": 10,
    }
    assert service.consume_batch([{"key_id": key["key_id"], "amount": 1, "idempotency_key": "t2"}]) == [
        {"ok": False, "reason": "metered_key", "balance": 10},
    ]
    assert service.list_usage(key["key_id"]) == []
    assert usage.mock_calls == []
