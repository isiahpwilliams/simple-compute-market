"""An owner's keys as the authority answers them: which keys, what each reports, and one snapshot.

Library integration: the key service and the route registry over a migrated
file-backed database and the real site ledger; no application. State no
issuance can write — a key with no recorded owner, a grant naming no resource,
an owner stored under another scheme — is written in the database itself.

The race with a consumption runs each actor in its own thread and session. The
consumption is paused after its write and before its commit while the read
starts; before it is resumed, the test shows the read has asked for the key
service's lock and has no outcome. Every wait is bounded.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from pathlib import Path

import injected_time
import pytest
from market_identity import Ed25519Signer, Identity, principal_text
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority import KeysService
from arkhai_api_authority.keys_service import MUTATION_LOCK, RECENT_USAGE, InvalidOwner
from arkhai_api_authority.models import ApiKey, CreditGrant

from tests.integration.profiles import CONFIG
from tests.integration.route_authority import OWNER, Authority, ReportingLock, compose, route

WAIT = 10
WEATHER = "https://weather.provider.example"
GEO = "https://geo.provider.example"
# Development principals never used on any network.
OTHER = Identity(scheme="eip191", identifier="0xabcd000000000000000000000000000000000002")
ED25519_OWNER = Ed25519Signer(bytes(range(5, 37))).identity


@pytest.fixture
def clock() -> Iterator[injected_time.InjectedTime]:
    before = injected_time.installed()
    yield injected_time.install(injected_time.InjectedTime(start=1_800_000_000))
    injected_time.install(before)


@pytest.fixture
def authority(tmp_path: Path, clock) -> Authority:
    composed = compose(tmp_path)
    composed.routes.register(route("weather", service="weather", base_url=WEATHER, units=1000))
    composed.routes.register(route("geo", service="geo", base_url=GEO))
    return composed


def owned(authority: Authority, owner: Identity = OWNER) -> list[dict]:
    return authority.keys.list_owner_keys(principal_text(owner))


def insert(authority: Authority, *rows: object) -> None:
    with authority.session_factory() as db, db.begin():
        db.add_all(rows)


def test_an_owners_keys_across_two_routes_are_answered_in_creation_order(authority: Authority, clock):
    geo = authority.issue("neg-geo", service="geo", resource_id="geo", quantity=7, result_versions=[2])
    clock.set(clock.now() + 1)
    weather = authority.issue("neg-weather", service="weather", resource_id="weather", result_versions=[2])
    authority.issue("neg-other", service="weather", resource_id="weather", result_versions=[2], owner=OTHER)

    assert owned(authority) == [
        {
            "key_id": geo["key_id"],
            "status": "active",
            "balance": 7,
            "scope": {"service": "geo", "resource_id": "geo"},
            "route": {"base_url": GEO, "enabled": True},
            "recent_usage": [],
        },
        {
            "key_id": weather["key_id"],
            "status": "active",
            "balance": 5,
            "scope": {"service": "weather", "resource_id": "weather"},
            "route": {"base_url": WEATHER, "enabled": True},
            "recent_usage": [],
        },
    ]


def test_a_key_stored_under_another_scheme_with_the_same_identifier_is_not_answered(authority: Authority):
    insert(
        authority,
        ApiKey(key_id="ak_scheme", secret_hash="0" * 64, owner_scheme="ed25519", owner_id=OWNER.identifier, balance=3),
    )

    assert owned(authority) == []


def test_a_key_with_no_recorded_owner_is_no_ones(authority: Authority):
    insert(authority, ApiKey(key_id="ak_ownerless", secret_hash="0" * 64, owner_scheme=None, owner_id=None, balance=3))
    issued = authority.issue("neg-1", service="weather", resource_id="weather")

    assert [key["key_id"] for key in owned(authority)] == [issued["key_id"]]
    assert owned(authority, OTHER) == []


def test_an_ed25519_owner_is_answered_its_keys(authority: Authority):
    issued = authority.issue("neg-1", service="weather", resource_id="weather", owner=ED25519_OWNER)

    assert [key["key_id"] for key in owned(authority, ED25519_OWNER)] == [issued["key_id"]]
    assert owned(authority) == []


@pytest.mark.parametrize(
    "owner",
    [
        "eip191:0xABCD000000000000000000000000000000000001",
        "eip191:abcd000000000000000000000000000000000001",
        "unknown:0xabcd000000000000000000000000000000000001",
        "0xabcd000000000000000000000000000000000001",
        f"ed25519:{ED25519_OWNER.identifier}=",
        " eip191:0xabcd000000000000000000000000000000000001",
    ],
    ids=["uppercase", "no-prefix", "unknown-scheme", "no-scheme", "padded", "whitespace"],
)
def test_an_owner_not_written_as_the_profile_writes_a_principal_is_refused_naming_it(authority: Authority, owner):
    authority.issue("neg-1", service="weather", resource_id="weather")

    with pytest.raises(InvalidOwner) as refused:
        authority.keys.list_owner_keys(owner)

    assert refused.value.owner == owner
    assert repr(owner) in refused.value.message


def test_a_grant_naming_no_resource_answers_no_scope_and_no_route(authority: Authority):
    insert(
        authority,
        ApiKey(key_id="ak_unscoped", secret_hash="0" * 64, owner_scheme="eip191", owner_id=OWNER.identifier, balance=4),
    )
    insert(
        authority,
        CreditGrant(
            key_id="ak_unscoped", fulfillment_id="f-unscoped", negotiation_id="neg-unscoped",
            service="weather", resource_id=None, owner_scheme="eip191", owner_id=OWNER.identifier,
            quantity=4, reason="issuance",
        ),
    )

    (key,) = owned(authority)

    assert (key["key_id"], key["balance"], key["scope"], key["route"]) == ("ak_unscoped", 4, None, None)


def test_a_withdrawn_route_is_answered_disabled_with_its_address(authority: Authority):
    authority.issue("neg-1", service="weather", resource_id="weather", result_versions=[2])
    authority.routes.register(route("weather", service="weather", base_url=WEATHER, units=1000, enabled=False))

    (key,) = owned(authority)

    assert key["route"] == {"base_url": WEATHER, "enabled": False}


def test_a_moved_route_is_answered_at_its_new_address(authority: Authority):
    authority.issue("neg-1", service="weather", resource_id="weather", result_versions=[2])
    moved = "https://moved.provider.example"
    authority.routes.register(route("weather", service="weather", base_url=moved, units=1000))

    (key,) = owned(authority)

    assert key["route"] == {"base_url": moved, "enabled": True}
    assert authority.rows("SELECT base_url FROM grant_addresses") == [(WEATHER,)]


def test_a_resource_with_no_endpoint_record_answers_no_route(authority: Authority):
    authority.ledger.register_resource(
        resource_id="quota", pool_id="default", total_units=100, resource_type="example.units"
    )
    authority.issue("neg-1", service="weather", resource_id="quota")

    (key,) = owned(authority)

    assert key["scope"] == {"service": "weather", "resource_id": "quota"}
    assert key["route"] is None


def test_recent_usage_is_the_twenty_newest_consumptions_newest_first_with_no_idempotency_key(
    authority: Authority, clock
):
    issued = authority.issue("neg-1", service="weather", resource_id="weather", quantity=1000)
    for amount in range(1, RECENT_USAGE + 3):
        outcome = authority.keys.consume(key_id=issued["key_id"], amount=amount, idempotency_key=f"req-{amount}")
        assert outcome["ok"]
    clock.set(clock.now() + 1)
    authority.keys.consume(key_id=issued["key_id"], amount=1, idempotency_key="req-last")

    (key,) = owned(authority)

    assert RECENT_USAGE == 20
    assert [usage["amount"] for usage in key["recent_usage"]] == [1, *range(RECENT_USAGE + 2, 3, -1)]
    assert key["recent_usage"][0] == {"amount": 1, "occurred_at": "2027-01-15T08:00:01+00:00"}
    assert key["recent_usage"][1]["occurred_at"] == "2027-01-15T08:00:00+00:00"
    assert key["balance"] == 1000 - sum(range(1, RECENT_USAGE + 3)) - 1


class PausingSession(Session):
    """A session pausing the thread named ``consumer`` after its write, before its commit."""

    written = threading.Event()
    resume = threading.Event()

    def commit(self) -> None:
        if threading.current_thread().name == "consumer":
            self.flush()
            self.written.set()
            assert self.resume.wait(timeout=WAIT), "the test never resumed the consumption"
        super().commit()


def test_an_owners_read_waits_for_a_consumption_and_sees_it_whole(authority: Authority, monkeypatch):
    PausingSession.written, PausingSession.resume = threading.Event(), threading.Event()
    issued = authority.issue("neg-1", service="weather", resource_id="weather", quantity=10)
    pausing: sessionmaker[Session] = sessionmaker(class_=PausingSession, **authority.session_factory.kw)
    consumer = KeysService(session_factory=pausing, capacity_ledger=authority.ledger, config=CONFIG)
    reached = threading.Event()
    assert authority.keys._lock is MUTATION_LOCK, "the read does not take the lock a consumption holds"
    monkeypatch.setattr(authority.keys, "_lock", ReportingLock(MUTATION_LOCK, reached, "reader"))
    outcomes: dict[str, object] = {}

    def run(name, call):
        try:
            outcomes[name] = call()
        finally:
            if name == "reader":
                reached.set()

    consuming = threading.Thread(
        target=run,
        args=("consumer", lambda: consumer.consume(key_id=issued["key_id"], amount=3, idempotency_key="req-1")),
        name="consumer",
    )
    reading = threading.Thread(target=run, args=("reader", lambda: owned(authority)), name="reader")
    consuming.start()
    try:
        assert PausingSession.written.wait(timeout=WAIT), "the consumption never wrote"
        reading.start()
        assert reached.wait(timeout=WAIT), "the read never ran"
        acquired = MUTATION_LOCK.acquire(blocking=False)
        if acquired:
            MUTATION_LOCK.release()
        assert not acquired, "the key service's lock could be taken inside the consumption"
        assert "reader" not in outcomes, f"the read ran inside the consumption: {outcomes['reader']!r}"
    finally:
        # Released whatever failed, so the paused consumption leaves no lock held.
        PausingSession.resume.set()
        consuming.join(timeout=WAIT)
        if reading.ident is not None:
            reading.join(timeout=WAIT)
    assert not consuming.is_alive() and not reading.is_alive()

    assert outcomes["consumer"]["balance"] == 7
    (key,) = outcomes["reader"]
    assert key["balance"] == 7
    assert [usage["amount"] for usage in key["recent_usage"]] == [3]
