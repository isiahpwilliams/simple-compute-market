"""A grant's cancellation against a debit of its key, and against itself.

Library integration over a file-backed database, each actor in its own thread
and session. The first actor is paused as it commits, its writes made and
unseen; the second is shown to ask for the key service's lock, which cannot be
taken, and to have no outcome before the first is released. Every wait is
bounded, and what is asserted is the state both leave.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import injected_time
import pytest
from injected_time import InjectedTime
from sqlalchemy import event
from sqlalchemy.orm import Session

from arkhai_api_authority import Metering
from arkhai_api_authority.keys_service import MUTATION_LOCK

from tests.integration.profiles import UnitPricing
from tests.integration.route_authority import Authority, ReportingLock, compose, route

WAIT = 10
SCOPE = {"service": "weather", "resource_id": "weather"}


@pytest.fixture(autouse=True)
def clock():
    before = injected_time.installed()
    yield injected_time.install(InjectedTime(start=1_794_822_300))
    injected_time.install(before)


def _issued(authority: Authority) -> tuple[str, str]:
    """A key bought with 10 credits: the key, and its grant's identity."""
    authority.routes.register(route())
    issued = authority.issue("neg-1", quantity=10, accepted_terms={"unit_price": 1}, **SCOPE)
    return issued["key_id"], issued["fulfillment_id"]


def _cancel(authority: Authority, fulfillment_id: str) -> Callable[[], dict]:
    return lambda: authority.keys.cancel_grant(
        fulfillment_id, reason="payment_reversed", reference="tx-1:events:7"
    )


def _in_turn(authority: Authority, monkeypatch, first: Callable[[], dict], second: Callable[[], dict]) -> tuple[dict, dict]:
    """Run ``first`` paused at its commit, ``second`` to the lock it waits on, then release ``first``."""
    committing, release, reached = threading.Event(), threading.Event(), threading.Event()
    assert authority.keys._lock is MUTATION_LOCK
    monkeypatch.setattr(authority.keys, "_lock", ReportingLock(MUTATION_LOCK, reached, "second"))

    @event.listens_for(authority.session_factory, "before_commit")
    def pause_the_first(session: Session) -> None:
        if threading.current_thread().name == "first":
            session.flush()
            committing.set()
            assert release.wait(WAIT), "the test never released the first actor"

    outcomes: dict[str, dict] = {}
    actors = [
        threading.Thread(target=lambda: outcomes.update(first=first()), name="first"),
        threading.Thread(target=lambda: outcomes.update(second=second()), name="second"),
    ]
    actors[0].start()
    assert committing.wait(WAIT), "the first actor never committed"
    actors[1].start()
    assert reached.wait(WAIT), "the second actor never asked for the key service's lock"
    taken = MUTATION_LOCK.acquire(blocking=False)
    if taken:
        MUTATION_LOCK.release()
    assert not taken, "the key service's lock could be taken while the first actor commits"
    assert "second" not in outcomes, f"the second actor ran inside the first: {outcomes['second']!r}"
    release.set()
    for actor in actors:
        actor.join(WAIT)
        assert not actor.is_alive()
    return outcomes["first"], outcomes["second"]


def _state(authority: Authority) -> tuple[list[tuple], list[tuple]]:
    return (
        authority.rows("SELECT balance FROM api_keys"),
        authority.rows("SELECT cancelled FROM grant_cancellations"),
    )


def test_a_consume_waits_for_the_cancellation_and_is_refused(tmp_path: Path, monkeypatch):
    authority = compose(tmp_path)
    key_id, grant = _issued(authority)

    cancelled, consumed = _in_turn(
        authority, monkeypatch, _cancel(authority, grant),
        lambda: authority.keys.consume(key_id=key_id, amount=4, idempotency_key="c1"),
    )

    assert cancelled["cancelled"] == 10
    assert consumed == {"ok": False, "reason": "insufficient_credits", "balance": 0}
    assert _state(authority) == ([("0",)], [("10",)])


def test_a_cancellation_waits_for_the_consume_and_takes_what_it_left(tmp_path: Path, monkeypatch):
    authority = compose(tmp_path)
    key_id, grant = _issued(authority)

    consumed, cancelled = _in_turn(
        authority, monkeypatch,
        lambda: authority.keys.consume(key_id=key_id, amount=4, idempotency_key="c1"),
        _cancel(authority, grant),
    )

    assert consumed == {"ok": True, "consumed": 4, "balance": 6}
    assert cancelled["cancelled"] == 6
    assert _state(authority) == ([("0",)], [("6",)])


def _metered(tmp_path: Path) -> tuple[Authority, str, str]:
    """A metered key bought with 10, holding 3 for ``req-1``, which settles at 5, and 2 for ``req-2``."""
    authority = compose(tmp_path, metering=Metering(usage=UnitPricing(), hold_seconds=600))
    key_id, grant = _issued(authority)
    for request_id, units in (("req-1", 3), ("req-2", 2)):
        assert authority.keys.reserve(key_id=key_id, request_id=request_id, bound={"units": units}, **SCOPE)["ok"]
    return authority, key_id, grant


def _settle(authority: Authority, key_id: str) -> Callable[[], dict]:
    return lambda: authority.keys.settle(
        key_id=key_id, request_id="req-1", usage={"units": 5, "outcome": "completed"}, **SCOPE
    )


def test_a_settle_waits_for_the_cancellation_and_debits_its_hold(tmp_path: Path, monkeypatch):
    authority, key_id, grant = _metered(tmp_path)

    cancelled, settled = _in_turn(authority, monkeypatch, _cancel(authority, grant), _settle(authority, key_id))

    assert (cancelled["cancelled"], cancelled["balance"]) == (5, 5)
    assert (settled["charge"], settled["debited"], settled["balance"]) == (5, 3, 2)
    # What is left is the other request's hold, whole.
    assert authority.rows("SELECT request_id, amount FROM usage_holds") == [("req-2", "2")]
    assert _state(authority) == ([("2",)], [("5",)])


def test_a_cancellation_waits_for_the_settle_and_leaves_the_other_hold(tmp_path: Path, monkeypatch):
    authority, key_id, grant = _metered(tmp_path)

    settled, cancelled = _in_turn(authority, monkeypatch, _settle(authority, key_id), _cancel(authority, grant))

    assert (settled["debited"], settled["balance"]) == (5, 5)
    assert (cancelled["cancelled"], cancelled["balance"]) == (3, 2)
    assert _state(authority) == ([("2",)], [("3",)])


def test_two_cancellations_of_one_grant_record_one(tmp_path: Path, monkeypatch):
    authority = compose(tmp_path)
    _, grant = _issued(authority)

    first, second = _in_turn(authority, monkeypatch, _cancel(authority, grant), _cancel(authority, grant))

    assert first == second
    assert _state(authority) == ([("0",)], [("10",)])
