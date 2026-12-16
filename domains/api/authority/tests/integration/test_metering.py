"""Metered admission: reserve and settle against a key's allowance, the signed usage reports, and a grant cancelled while usage is held.

External boundary: a SQLite database the authority's chain built — in memory,
or a file whose sessions hold connections of their own where requests run
concurrently — with the key service composed over it as a root composes it,
and a usage contribution of the test's own, which prices a bound or a usage as
units at the price the key's terms pin. No application is started; the route
service is called as a binding calls it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import replace
from typing import Any

import injected_time
import pytest
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_authority import (
    AuthorityRouteService,
    KeysService,
    Metering,
    RouteLedger,
    RouteRefusal,
    initialize,
    migrate_database,
)
from injected_time import InjectedTime
from market_identity import Identity, IdentityScheme
from market_resource_pools import ResourcePoolFacts
from arkhai_api_authority.keys_service import MUTATION_LOCK
from arkhai_api_authority.models import UsageHold
from arkhai_api_contracts.routes import ADMIN_ROLE, SELLER_ROLE
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from tests.integration.profiles import CHAIN, CONFIG, LABEL, UnitPricing
from tests.integration.route_authority import ReportingLock

T = 1_794_822_300
HOLD_SECONDS = 600
OWNER = Identity(scheme=IdentityScheme("eip191"), identifier="0xabcd000000000000000000000000000000000001")
SERVICE = "example-model"
RESOURCE = "svc-quota"
SCOPE = {"service": SERVICE, "resource_id": RESOURCE}


@pytest.fixture
def clock():
    before = injected_time.installed()
    yield injected_time.install(InjectedTime(start=T))
    injected_time.install(before)


#: How long a test waits on another thread before failing rather than hanging.
WAIT_SECONDS = 10


def _keys(
    *,
    metering: Metering | None,
    credits: int = 10**9,
    engine: Engine | None = None,
    session_factory: sessionmaker | None = None,
) -> KeysService:
    if engine is None:
        engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    migrate_database(engine, CHAIN)
    config = replace(CONFIG, metering=metering)
    initialize(engine, config.profile)
    session_factory = session_factory or sessionmaker(bind=engine)
    ledger = RouteLedger(session_factory, pool_facts=ResourcePoolFacts())
    ledger.register_resource(
        resource_id=RESOURCE, capacity={"units": credits}, resource_type="example.units", pool_id=config.profile.pool_id
    )
    return KeysService(session_factory=session_factory, capacity_ledger=ledger, config=config)


@pytest.fixture
def keys(clock) -> KeysService:
    return _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS))


def _issue(
    keys: KeysService,
    *,
    negotiation_id: str,
    quantity: int,
    key_mode: str = "new",
    key_id: str | None = None,
    unit_price: int | str = 1,
) -> dict:
    terms = {"unit_price": unit_price}
    request = issuance_request(
        LABEL,
        negotiation_id=negotiation_id,
        owner=OWNER,
        service=SERVICE,
        resource_id=RESOURCE,
        quantity=quantity,
        key=KeyDisposition(mode=key_mode, key_id=key_id),
        accepted_terms=terms,
        terms_digest=accepted_terms_digest(terms),
        request_charge=1,
    )
    return keys.issue(
        fulfillment_id=request.fulfillment_id,
        negotiation_id=negotiation_id,
        owner_scheme=OWNER.scheme.value,
        owner_id=OWNER.identifier,
        service=SERVICE,
        resource_id=RESOURCE,
        quantity=quantity,
        key_mode=key_mode,
        key_id=key_id,
        request_digest=request.request_digest,
        accepted_terms=request.accepted_terms,
        terms_digest=request.terms_digest,
        request_charge=request.request_charge,
    )


def _key(keys: KeysService, quantity: int, *, unit_price: int | str = 1) -> str:
    return _issue(keys, negotiation_id=f"0x{quantity:x}", quantity=quantity, unit_price=unit_price)["key_id"]


def _reserve(keys: KeysService, key_id: str, request_id: str, units: int, **scope: Any) -> dict:
    return keys.reserve(key_id=key_id, request_id=request_id, bound={"units": units}, **(scope or SCOPE))


def _settle(keys: KeysService, key_id: str, request_id: str, units: int, outcome: str = "completed", **scope: Any) -> dict:
    return keys.settle(
        key_id=key_id, request_id=request_id, usage={"units": units, "outcome": outcome}, **(scope or SCOPE)
    )


def _report(keys: KeysService, position: int) -> dict:
    page = keys.list_usage_reports(reader=SELLER_ROLE, after=position - 1, limit=1)
    assert page["reports"][0]["position"] == position
    return json.loads(page["reports"][0]["evidence"])


def _balance(keys: KeysService, key_id: str) -> int:
    return keys.get_key(key_id)["balance"]


def test_a_purchase_sets_the_allowance_and_a_top_up_raises_it(keys):
    key_id = _key(keys, 2_000_000)
    assert _balance(keys, key_id) == 2_000_000

    _reserve(keys, key_id, "req-1", 762)
    _settle(keys, key_id, "req-1", 762)
    _issue(keys, negotiation_id="0xtopup", quantity=1_000_000, key_mode="existing", key_id=key_id)

    assert _balance(keys, key_id) == 2_000_000 - 762 + 1_000_000


def test_concurrent_requests_cannot_overrun_the_allowance(keys):
    key_id = _key(keys, 5)

    first = _reserve(keys, key_id, "req-a", 3)
    second = _reserve(keys, key_id, "req-b", 3)

    assert first == {"ok": True, "held": 3, "balance": 5, "available": 2, "hold_seconds": HOLD_SECONDS}
    assert second == {"ok": False, "reason": "insufficient_credits", "balance": 5, "available": 2, "required": 3}


def test_a_reserve_waits_for_a_usage_hold_another_request_is_committing(clock, tmp_path, monkeypatch):
    """The first reserve is paused as it commits its usage hold, on a connection of its own.

    The second, started then, asks for the authority's lock and cannot take
    it, and has no outcome until the first commits; it is then refused
    against the first's usage hold, so the two never hold the allowance twice.
    Every wait is bounded.
    """
    path = tmp_path / "authority.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    session_factory = sessionmaker(bind=engine)
    keys = _keys(
        metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS),
        engine=engine,
        session_factory=session_factory,
    )
    key_id = _key(keys, 5)
    committing, release, reached = threading.Event(), threading.Event(), threading.Event()
    assert keys._lock is MUTATION_LOCK
    monkeypatch.setattr(keys, "_lock", ReportingLock(MUTATION_LOCK, reached, "second"))

    @event.listens_for(session_factory, "before_commit")
    def pause_the_first_usage_hold(session: Session) -> None:
        if threading.current_thread().name == "first" and any(
            isinstance(pending, UsageHold) for pending in session.new
        ):
            committing.set()
            assert release.wait(WAIT_SECONDS), "the test never released the first usage hold"

    outcomes: dict[str, dict] = {}

    def run(name: str, request_id: str) -> None:
        outcomes[name] = _reserve(keys, key_id, request_id, 3)

    first = threading.Thread(target=run, args=("first", "req-a"), name="first")
    second = threading.Thread(target=run, args=("second", "req-b"), name="second")
    first.start()
    assert committing.wait(WAIT_SECONDS), "the first reserve never committed its usage hold"
    second.start()
    assert reached.wait(WAIT_SECONDS), "the second reserve never asked for the authority's lock"
    taken = MUTATION_LOCK.acquire(blocking=False)
    if taken:
        MUTATION_LOCK.release()
    assert not taken, "the authority's lock could be taken while the first usage hold commits"
    assert "second" not in outcomes, f"the second reserve ran inside the first: {outcomes['second']!r}"
    release.set()
    first.join(WAIT_SECONDS)
    second.join(WAIT_SECONDS)
    assert not first.is_alive() and not second.is_alive()
    engine.dispose()

    assert outcomes["first"]["ok"] is True
    assert outcomes["second"] == {
        "ok": False,
        "reason": "insufficient_credits",
        "balance": 5,
        "available": 2,
        "required": 3,
    }
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT request_id, amount FROM usage_holds").fetchall() == [("req-a", "3")]
        assert connection.execute("SELECT balance FROM api_keys").fetchall() == [("5",)]


def test_a_request_is_settled_for_less_than_its_hold(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)

    settled = _settle(keys, key_id, "req-1", 2)

    assert settled == {"ok": True, "charge": 2, "debited": 2, "balance": 3, "position": 1}
    assert _report(keys, 1)["charge"] == 2
    assert _report(keys, 1)["debited"] == 2
    # The hold is released: the whole balance is free again.
    assert _reserve(keys, key_id, "req-2", 3)["available"] == 0


def test_a_settle_is_repeated(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    first = _settle(keys, key_id, "req-1", 2)

    again = _settle(keys, key_id, "req-1", 2)

    assert again == {**first, "duplicate": True}
    assert _balance(keys, key_id) == 3
    assert keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["next"] == 1


@pytest.mark.parametrize(
    "repeat",
    [{"units": 1, "outcome": "completed"}, {"units": 2, "outcome": "failed"}],
    ids=["other-units", "other-outcome"],
)
def test_a_settle_is_repeated_with_other_usage(keys, repeat):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    _settle(keys, key_id, "req-1", 2)

    refused = keys.settle(key_id=key_id, request_id="req-1", usage=repeat, **SCOPE)

    assert refused == {"ok": False, "reason": "request_mismatch", "balance": 3}
    assert _balance(keys, key_id) == 3
    assert keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"][-1]["position"] == 1


def test_a_reserve_is_repeated(keys):
    key_id = _key(keys, 5)
    first = _reserve(keys, key_id, "req-1", 3)
    clock = injected_time.installed()
    clock.set(T + 100)

    again = _reserve(keys, key_id, "req-1", 3)

    assert again == {**first, "hold_seconds": HOLD_SECONDS - 100}
    # Held once: another 3 does not fit beside it.
    assert _reserve(keys, key_id, "req-2", 3)["reason"] == "insufficient_credits"


def test_an_exact_reserve_retry_after_a_later_write_changes_nothing(keys):
    key_id = _key(keys, 10)
    first = _reserve(keys, key_id, "req-1", 3)
    _reserve(keys, key_id, "req-2", 4)

    again = _reserve(keys, key_id, "req-1", 3)

    assert again == {**first, "available": 3}
    assert _reserve(keys, key_id, "req-3", 4)["reason"] == "insufficient_credits"


def test_an_exact_settle_retry_after_a_later_write_changes_nothing(keys):
    key_id = _key(keys, 10)
    _reserve(keys, key_id, "req-1", 3)
    first = _settle(keys, key_id, "req-1", 2)
    _reserve(keys, key_id, "req-2", 4)
    _settle(keys, key_id, "req-2", 4)

    again = _settle(keys, key_id, "req-1", 2)

    assert again == {**first, "balance": 4, "duplicate": True}
    assert _balance(keys, key_id) == 4
    assert keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["next"] == 2


def test_a_reserve_repeated_with_another_bound_or_scope_is_refused(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)

    other_bound = _reserve(keys, key_id, "req-1", 2)
    other_scope = keys.reserve(key_id=key_id, request_id="req-1", bound={"units": 3}, service=SERVICE)

    assert other_bound == {"ok": False, "reason": "request_mismatch", "balance": 5, "available": 2}
    assert other_scope == {"ok": False, "reason": "request_mismatch", "balance": 5, "available": 2}
    assert _reserve(keys, key_id, "req-2", 2)["available"] == 0


def test_a_reserve_under_a_settled_identity_is_refused(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    _settle(keys, key_id, "req-1", 2)

    assert _reserve(keys, key_id, "req-1", 3) == {
        "ok": False,
        "reason": "request_settled",
        "balance": 3,
        "available": 3,
    }


def test_a_charge_overruns_beside_another_live_hold(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-a", 3)
    _reserve(keys, key_id, "req-b", 2)

    a = _settle(keys, key_id, "req-a", 5)
    b = _settle(keys, key_id, "req-b", 1)

    assert (a["charge"], a["debited"]) == (5, 3)
    assert (b["charge"], b["debited"]) == (1, 1)
    assert (_report(keys, 1)["charge"], _report(keys, 1)["debited"]) == (5, 3)
    assert _balance(keys, key_id) == 1


def _cancel(keys: KeysService, fulfillment_id: str) -> dict:
    return keys.cancel_grant(fulfillment_id, reason="payment_reversed", reference="tx-1:events:7")


def test_a_purchase_is_cancelled_while_a_request_is_in_flight(keys):
    """1000 bought and 500 topped up, 900 spent and 100 held: the hold is the first purchase's last credit."""
    first = _issue(keys, negotiation_id="0xlot-a", quantity=1000)
    key_id = first["key_id"]
    second = _issue(keys, negotiation_id="0xlot-b", quantity=500, key_mode="existing", key_id=key_id)
    _settle(keys, key_id, "req-1", 900)
    _reserve(keys, key_id, "req-2", 100)

    assert _cancel(keys, first["fulfillment_id"]) == {
        "key_id": key_id, "fulfillment_id": first["fulfillment_id"], "cancelled": 0, "balance": 600,
    }
    assert _settle(keys, key_id, "req-2", 100)["debited"] == 100
    assert _cancel(keys, second["fulfillment_id"])["cancelled"] == 500


def test_a_cancellation_leaves_what_the_live_holds_need(keys):
    issued = _issue(keys, negotiation_id="0xheld", quantity=10)
    key_id = issued["key_id"]
    _reserve(keys, key_id, "req-1", 4)

    assert _cancel(keys, issued["fulfillment_id"])["balance"] == 4
    # The charge beyond the hold has no free allowance left to debit.
    settled = _settle(keys, key_id, "req-1", 6)
    assert (settled["charge"], settled["debited"], settled["balance"]) == (6, 4, 0)


def test_a_hold_that_lapsed_is_cancelled_with_the_rest(keys, clock):
    issued = _issue(keys, negotiation_id="0xlapsed", quantity=10)
    _reserve(keys, issued["key_id"], "req-1", 4)
    clock.set(T + HOLD_SECONDS)

    assert _cancel(keys, issued["fulfillment_id"])["cancelled"] == 10


def test_a_balance_adjusted_below_the_holds_has_nothing_unused(keys):
    issued = _issue(keys, negotiation_id="0xadjusted", quantity=10)
    _reserve(keys, issued["key_id"], "req-1", 6)
    keys.adjust(key_id=issued["key_id"], delta=-7)

    assert _cancel(keys, issued["fulfillment_id"]) == {
        "key_id": issued["key_id"], "fulfillment_id": issued["fulfillment_id"], "cancelled": 0, "balance": 3,
    }


def test_a_key_is_revoked_while_its_request_runs(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    keys.revoke(key_id)

    settled = _settle(keys, key_id, "req-1", 2)

    assert (settled["ok"], settled["debited"]) == (True, 2)
    assert _report(keys, settled["position"])["key_id"] == key_id
    assert _reserve(keys, key_id, "req-2", 1) == {
        "ok": False,
        "reason": "key_revoked",
        "balance": 3,
        "available": 3,
    }


def test_a_hold_is_never_settled(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    injected_time.installed().set(T + HOLD_SECONDS - 1)
    assert _reserve(keys, key_id, "req-2", 3)["reason"] == "insufficient_credits"

    injected_time.installed().set(T + HOLD_SECONDS)

    assert _reserve(keys, key_id, "req-2", 3)["ok"] is True
    assert _balance(keys, key_id) == 5
    assert keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"] == []


def test_a_settle_arrives_after_its_hold_lapsed(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    _reserve(keys, key_id, "req-2", 2)
    injected_time.installed().set(T + HOLD_SECONDS)
    _reserve(keys, key_id, "req-3", 4)

    # req-1's hold lapsed and was deleted: it debits the free allowance alone, 1.
    settled = _settle(keys, key_id, "req-1", 3)

    assert (settled["charge"], settled["debited"], settled["balance"]) == (3, 1, 4)
    assert (_report(keys, 1)["charge"], _report(keys, 1)["debited"]) == (3, 1)


def test_a_settle_with_no_hold_debits_the_free_allowance_alone(keys):
    key_id = _key(keys, 5)

    settled = _settle(keys, key_id, "never-held", 2)

    assert (settled["charge"], settled["debited"], settled["balance"]) == (2, 2, 3)


def test_a_failed_request_is_charged_nothing_and_still_reported(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)

    settled = _settle(keys, key_id, "req-1", 3, outcome="failed")

    assert (settled["charge"], settled["debited"], settled["balance"]) == (0, 0, 5)
    assert keys.list_owner_keys(f"eip191:{OWNER.identifier}")[0]["recent_usage"] == []
    assert _report(keys, 1)["debited"] == 0


def test_a_settle_is_recorded_as_the_keys_consumption(keys):
    key_id = _key(keys, 5)
    _reserve(keys, key_id, "req-1", 3)
    _settle(keys, key_id, "req-1", 2)

    usage = keys.list_owner_keys(f"eip191:{OWNER.identifier}")[0]["recent_usage"]

    assert [event["amount"] for event in usage] == [2]


def test_a_report_states_the_grant_and_the_served_model(keys):
    issued = _issue(keys, negotiation_id="0xgrant", quantity=5)
    _reserve(keys, issued["key_id"], "req-1", 3)
    _settle(keys, issued["key_id"], "req-1", 2)

    report = _report(keys, 1)

    assert report["model_id"] == SERVICE
    assert report["grant_id"] == report["fulfillment_id"] == issued["fulfillment_id"]
    assert report["recorded_at_unix"] == T


def test_a_metered_key_is_consumed(keys):
    key_id = _key(keys, 5)

    single = keys.consume(key_id=key_id, amount=1, idempotency_key="c1", **SCOPE)
    batched = keys.consume_batch([{"key_id": key_id, "amount": 1, "idempotency_key": "c2", **SCOPE}])

    assert single == {"ok": False, "reason": "metered_key", "balance": 5}
    assert batched == [{"ok": False, "reason": "metered_key", "balance": 5}]
    assert _balance(keys, key_id) == 5


def test_a_metered_keys_unknown_or_out_of_scope_consume_is_refused_as_any_keys(keys):
    key_id = _key(keys, 5)

    assert keys.consume(key_id="missing", amount=1, idempotency_key="c1")["reason"] == "key_not_found"
    assert keys.consume(key_id=key_id, amount=1, idempotency_key="c1", service="other")["reason"] == "key_out_of_scope"


@pytest.mark.parametrize("call", ["reserve", "settle"])
def test_an_unknown_or_out_of_scope_key_is_refused(keys, call):
    key_id = _key(keys, 5)
    act = _reserve if call == "reserve" else _settle

    assert act(keys, "missing", "req-1", 1) == {"ok": False, "reason": "key_not_found", "balance": 0}
    assert act(keys, key_id, "req-1", 1, service="other", resource_id=RESOURCE) == {
        "ok": False,
        "reason": "key_out_of_scope",
        "balance": 0,
    }
    assert _balance(keys, key_id) == 5


@pytest.mark.parametrize("call", ["reserve", "settle"])
def test_api_credits_meters_nothing(clock, call):
    keys = _keys(metering=None)
    key_id = _key(keys, 5)
    routes = AuthorityRouteService(keys)

    with pytest.raises(RouteRefusal) as refused:
        if call == "reserve":
            routes.reserve(key_id, request_id="req-1", bound={"units": 1}, **SCOPE)
        else:
            routes.settle(key_id, request_id="req-1", usage={"units": 1, "outcome": "completed"}, **SCOPE)

    assert refused.value.status_code == 404
    assert keys.consume(key_id=key_id, amount=1, idempotency_key="c1", **SCOPE) == {
        "ok": True,
        "consumed": 1,
        "balance": 4,
    }


COMPLETED = {"units": 2, "outcome": "completed"}
#: The body field each metered route reads its request's facts from.
_PAYLOAD = {"reserve": "bound", "settle": "usage"}


def test_the_route_service_answers_each_refusal_with_its_status_and_body(keys):
    routes = AuthorityRouteService(keys)
    key_id = _key(keys, 5)
    routes.reserve(key_id, request_id="req-a", bound={"units": 3}, **SCOPE)

    def refusal(call) -> tuple[int, dict]:
        with pytest.raises(RouteRefusal) as refused:
            call()
        return refused.value.status_code, refused.value.body

    assert refusal(lambda: routes.reserve(key_id, request_id="req-b", bound={"units": 3}, **SCOPE)) == (
        402,
        {"error": "insufficient_credits", "balance": 5, "available": 2, "required": 3},
    )
    assert refusal(lambda: routes.reserve(key_id, request_id="req-a", bound={"units": 1}, **SCOPE)) == (
        409,
        {"error": "request_mismatch", "balance": 5, "available": 2},
    )
    for call in (routes.reserve, routes.settle):
        assert refusal(lambda: call(key_id, request_id="req-a", **{_PAYLOAD[call.__name__]: COMPLETED}, service="other")) == (
            403,
            {"error": "key_out_of_scope", "balance": 0},
        )
    assert refusal(lambda: routes.settle(key_id, request_id="req-a", usage=COMPLETED, service=SERVICE)) == (
        409,
        {"error": "request_mismatch", "balance": 5},
    )
    for call in (routes.reserve, routes.settle):
        assert refusal(lambda: call("missing", request_id="req-c", **{_PAYLOAD[call.__name__]: COMPLETED}, **SCOPE)) == (
            404,
            {"error": "key_not_found", "balance": 0},
        )
    assert refusal(lambda: routes.reserve(key_id, request_id="req-d", bound={"units": -1}, **SCOPE))[0] == 422
    assert refusal(lambda: routes.settle(key_id, request_id="req-a", usage={"units": 1}, **SCOPE))[0] == 422
    assert routes.settle(key_id, request_id="req-a", usage={"units": 2, "outcome": "completed"}, **SCOPE) == {
        "ok": True,
        "charge": 2,
        "debited": 2,
        "balance": 3,
        "position": 1,
    }
    assert refusal(lambda: routes.reserve(key_id, request_id="req-a", bound={"units": 3}, **SCOPE)) == (
        409,
        {"error": "request_settled", "balance": 3, "available": 3},
    )
    assert refusal(lambda: routes.consume(key_id, amount=1, idempotency_key="c1", **SCOPE)) == (
        409,
        {"error": "metered_key", "balance": 3},
    )
    keys.revoke(key_id)
    assert refusal(lambda: routes.reserve(key_id, request_id="req-e", bound={"units": 1}, **SCOPE)) == (
        403,
        {"error": "key_revoked", "balance": 3, "available": 3},
    )


def test_an_allowance_beyond_2_53_is_held_and_answered_exactly(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS), credits=10**21)
    routes = AuthorityRouteService(keys)
    # A unit priced beyond 2^53 is written as decimal text in the terms, as the family writes any amount.
    key_id = _key(keys, 10**21, unit_price=str(2**53 + 1))

    held = routes.reserve(key_id, request_id="req-1", bound={"units": 1}, **SCOPE)
    settled = routes.settle(key_id, request_id="req-1", usage={"units": 1, "outcome": "completed"}, **SCOPE)

    assert (held["held"], held["balance"]) == (str(2**53 + 1), str(10**21))
    assert (settled["charge"], settled["debited"]) == (str(2**53 + 1), str(2**53 + 1))
    assert _balance(keys, key_id) == 10**21 - 2**53 - 1


def test_the_storefront_reads_reports_after_its_position(keys):
    key_id = _key(keys, 100)
    for index in range(44):
        _settle(keys, key_id, f"req-{index}", 1)

    page = keys.list_usage_reports(reader=SELLER_ROLE, after=41, limit=100)

    assert [report["position"] for report in page["reports"]] == [42, 43, 44]
    assert page["next"] == 44
    assert [json.loads(report["evidence"])["request_id"] for report in page["reports"]] == [
        "req-41",
        "req-42",
        "req-43",
    ]


def test_reports_are_read_a_page_at_a_time(keys):
    key_id = _key(keys, 100)
    for index in range(5):
        _settle(keys, key_id, f"req-{index}", 1)

    first = keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=2)
    second = keys.list_usage_reports(reader=SELLER_ROLE, after=first["next"], limit=2)
    last = keys.list_usage_reports(reader=SELLER_ROLE, after=5, limit=2)

    assert [r["position"] for r in first["reports"]] == [1, 2]
    assert [r["position"] for r in second["reports"]] == [3, 4]
    assert last == {"reports": [], "next": 5}


def test_a_pruned_position_is_seen_as_missing(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-old-1", 1)
    _settle(keys, key_id, "req-old-2", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=2, limit=10)
    clock.set(T + 86_400 + 1)

    _settle(keys, key_id, "req-new", 1)

    page = keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)
    assert [report["position"] for report in page["reports"]] == [3]


def test_a_report_not_yet_read_is_kept_past_its_retention(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    for index in range(3):
        _settle(keys, key_id, f"req-old-{index}", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=1, limit=1)
    clock.set(T + 10 * 86_400)

    _settle(keys, key_id, "req-new", 1)

    page = keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)
    assert [report["position"] for report in page["reports"]] == [2, 3, 4]


def test_reports_are_kept_past_their_retention_while_none_has_been_read(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-old", 1)
    clock.set(T + 10 * 86_400)

    _settle(keys, key_id, "req-new", 1)

    assert [report["position"] for report in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [1, 2]


def test_a_read_after_the_last_position_acknowledges_no_later_report(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    assert keys.list_usage_reports(reader=SELLER_ROLE, after=100, limit=10) == {"reports": [], "next": 100}
    _settle(keys, key_id, "req-2", 1)
    clock.set(T + 10 * 86_400)

    _settle(keys, key_id, "req-3", 1)

    assert [report["position"] for report in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [2, 3]


def test_an_earlier_read_does_not_move_the_read_position_back(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    _settle(keys, key_id, "req-2", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=2, limit=10)
    keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)
    clock.set(T + 10 * 86_400)

    _settle(keys, key_id, "req-3", 1)

    assert [report["position"] for report in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [3]


def test_an_operators_read_acknowledges_no_report(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    _settle(keys, key_id, "req-2", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=1, limit=10)
    assert [r["position"] for r in keys.list_usage_reports(reader=ADMIN_ROLE, after=0, limit=10)["reports"]] == [1, 2]
    keys.list_usage_reports(reader=ADMIN_ROLE, after=2, limit=10)
    clock.set(T + 10 * 86_400)

    _settle(keys, key_id, "req-3", 1)

    assert [r["position"] for r in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [2, 3]


def test_the_route_service_acknowledges_only_the_storefronts_read(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    routes = AuthorityRouteService(keys)
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    _settle(keys, key_id, "req-2", 1)
    routes.list_usage_reports(reader=ADMIN_ROLE, after=2, limit=10)
    clock.set(T + 10 * 86_400)
    _settle(keys, key_id, "req-3", 1)
    assert [r["position"] for r in routes.list_usage_reports(reader=SELLER_ROLE, after=1, limit=10)["reports"]] == [2, 3]

    _settle(keys, key_id, "req-4", 1)

    assert [r["position"] for r in routes.list_usage_reports(reader=ADMIN_ROLE, after=0, limit=10)["reports"]] == [2, 3, 4]


def test_positions_continue_past_every_pruned_report(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=1, limit=10)
    clock.set(T + 10 * 86_400)
    _settle(keys, key_id, "req-2", 1)
    keys.list_usage_reports(reader=SELLER_ROLE, after=2, limit=10)
    clock.set(T + 20 * 86_400)

    settled = _settle(keys, key_id, "req-3", 1)

    assert settled["position"] == 3
    assert [report["position"] for report in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [3]


def test_a_request_whose_report_was_pruned_is_still_settled_once(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 2)
    keys.list_usage_reports(reader=SELLER_ROLE, after=1, limit=10)
    clock.set(T + 2 * 86_400)
    _settle(keys, key_id, "req-2", 1)

    assert _settle(keys, key_id, "req-1", 2) == {"ok": False, "reason": "request_settled", "balance": 97}
    assert _reserve(keys, key_id, "req-1", 1)["reason"] == "request_settled"
    with pytest.raises(RouteRefusal) as refused:
        AuthorityRouteService(keys).settle(key_id, request_id="req-1", usage={"units": 2, "outcome": "completed"}, **SCOPE)
    assert (refused.value.status_code, refused.value.body) == (409, {"error": "request_settled", "balance": 97})
    assert _balance(keys, key_id) == 97


def test_a_request_settled_for_nothing_whose_report_was_pruned_is_still_settled_once(clock):
    keys = _keys(metering=Metering(usage=UnitPricing(), hold_seconds=HOLD_SECONDS, report_retention_days=1))
    key_id = _key(keys, 100)
    assert _settle(keys, key_id, "req-1", 2, outcome="failed")["debited"] == 0
    keys.list_usage_reports(reader=SELLER_ROLE, after=1, limit=10)
    clock.set(T + 2 * 86_400)
    _settle(keys, key_id, "req-2", 1)
    assert [r["position"] for r in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [2]

    assert _settle(keys, key_id, "req-1", 2, outcome="failed") == {"ok": False, "reason": "request_settled", "balance": 99}
    assert _settle(keys, key_id, "req-1", 2) == {"ok": False, "reason": "request_settled", "balance": 99}
    assert _reserve(keys, key_id, "req-1", 1)["reason"] == "request_settled"
    assert _balance(keys, key_id) == 99
    assert [r["position"] for r in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [2]


def test_reports_are_kept_without_limit_by_default(keys):
    key_id = _key(keys, 100)
    _settle(keys, key_id, "req-1", 1)
    injected_time.installed().set(T + 3650 * 86_400)

    _settle(keys, key_id, "req-2", 1)

    assert [report["position"] for report in keys.list_usage_reports(reader=SELLER_ROLE, after=0, limit=10)["reports"]] == [1, 2]

