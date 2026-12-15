"""The API-credit service's migration chain, its command, its startup check, and
its authority's reading of the rows the chain carries.

The chain begins at the service's baselines, which reproduce the schema the
marketplace v0.3.0 release's service built (``tests/fixtures/v0_3_0_floor``)
but for one index a migration after the baseline repairs: a fresh database is
migrated, a database that release ran on is adopted, and any other non-empty
database is refused unchanged by its cause; a database without the admission
core's replay table gains it, keeping its rows, and a release database's amounts
are rebuilt as decimal text, each value unchanged. The
application's startup only checks, refusing any database not exactly at the
chain with a message naming
``apicredits-service-migrate``, and then seeds the ``default`` pool, which no
migration writes.

External boundary: file-backed SQLite in a temp directory, migrated through the
engine as ``apicredits-service-migrate`` runs it; the command itself runs
through its entry point with the service's own configuration loader. No
application is started.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import replace
from importlib.metadata import entry_points
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session

from arkhai_api.issuance import KeyDisposition, issuance_request
from market_authenticated_requests import REPLAY_TABLE, REPLAY_TABLE_MIGRATION_ID
from market_identity import Identity, IdentityScheme
from market_resource_pools import DEFAULT_POOL_ID, ResourcePool, ResourcePoolFacts
from market_resource_pools.db import Base as PoolsBase
from market_schema_migrations import (
    Chain,
    CheckState,
    MigrationRefused,
    UnsupportedCause,
    migrate,
    schema_snapshot,
)
from market_schema_migrations.sqlalchemy_adapter import SqlAlchemyMigrationConnection
from market_site.db import Base as SiteBase
from market_site.ledger import CapacityLedgerService
from market_site.migrations import RESERVATION_ACTIVATION_DEADLINE

from arkhai_api_authority import (
    IncompatibleDatabase,
    KeysService,
    create_db_engine,
    create_session_factory,
)
from arkhai_api_authority import check_database as check_against
from arkhai_api_authority import migrate_database as migrate_against
from arkhai_api_authority.migrations import EXACT_AMOUNTS, GRANT_CANCELLATIONS
from arkhai_api_authority.models import ApiKey, Base, ConsumptionEvent, CreditGrant, GrantTerms

from apicredits_service import migrate as migrate_command
from apicredits_service.config import ISSUANCE_LABEL, authority_config
from apicredits_service.container import build_capacity_ledger, initialise_database
from apicredits_service.migrate import CHAIN, FLOOR_IDS

COMMAND = "apicredits-service-migrate"


def migrate_database(engine: Engine):
    return migrate_against(engine, CHAIN)


def check_database(engine: Engine):
    return check_against(engine, CHAIN)


_SERVICE_TABLES = (
    "api_keys",
    "credit_grants",
    "consumption_events",
    "grant_terms",
    "route_endpoints",
    "definition_document_imports",
    "grant_addresses",
    "usage_holds",
    "usage_reports",
    "usage_report_reads",
    "grant_cancellations",
)
#: What the service marketplace-v0.4.0 released applied after its baselines.
_V0_4_0_LATER = ("20261106_002_reservation_placement_key",)
_UNKNOWN_ID = "20991231_001_from_a_newer_image"
_FLOOR = Path(__file__).resolve().parents[1] / "fixtures" / "v0_3_0_floor"
#: The index the site ledger's baseline names, which the v0.3.0 service's
#: models never created; the site ledger's
#: ``20261126_001_capacity_bucket_host_index`` gives an adopted database it.
_HOST_INDEX = "uq_capacity_buckets_host_id"
_HOST_INDEX_REPAIR = "20261126_001_capacity_bucket_host_index"


def _floor_ids() -> list[str]:
    return json.loads((_FLOOR / "floor_ids.json").read_text(encoding="utf-8"))


def _floor_snapshot() -> dict:
    return json.loads((_FLOOR / "schema.json").read_text(encoding="utf-8"))


def _floor_database(path: Path, *, recorded: list[str] | None = None) -> Path:
    """A database as the v0.3.0 release's service left it, its ledger recording
    ``recorded`` in place of the release's IDs where given."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript((_FLOOR / "ddl.sql").read_text(encoding="utf-8"))
        with connection:
            connection.executemany(
                "INSERT INTO schema_migrations (id) VALUES (?)",
                [(i,) for i in (_floor_ids() if recorded is None else recorded)],
            )
    finally:
        connection.close()
    return path


def _engine(path: Path) -> Engine:
    return create_db_engine(f"sqlite:///{path}", is_sqlite=True)


def _migrated(path: Path) -> Path:
    engine = _engine(path)
    try:
        migrate_database(engine)
    finally:
        engine.dispose()
    return path


def _snapshot(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return schema_snapshot(connection)
    finally:
        connection.close()


def _recorded(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT id FROM schema_migrations")]
    finally:
        connection.close()


def _execute(path: Path, *statements: str) -> None:
    connection = sqlite3.connect(path)
    try:
        with connection:
            for statement in statements:
                connection.execute(statement)
    finally:
        connection.close()


def _behind(path: Path) -> Path:
    """A database its baselines built and no later migration reached."""
    engine = _engine(path)
    try:
        with engine.connect() as connection:
            migrate(
                Chain(
                    service=CHAIN.service,
                    command=CHAIN.command,
                    baselines=CHAIN.baselines,
                    floor=CHAIN.floor,
                ),
                SqlAlchemyMigrationConnection(connection),
            )
    finally:
        engine.dispose()
    return path


def _pool_ids(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT id FROM resource_pools")]
    finally:
        connection.close()


class TestAFreshDatabase:
    def test_migrates_to_the_chain_and_writes_no_pool(self, tmp_path):
        path = _migrated(tmp_path / "credits.db")

        assert sorted(_recorded(path)) == sorted(CHAIN.ids)
        assert _pool_ids(path) == []
        engine = _engine(path)
        try:
            assert check_database(engine).compatible
        finally:
            engine.dispose()

    def test_the_service_baseline_reproduces_the_services_own_tables(self, tmp_path):
        """The chain builds the authority's tables as its models build them."""
        migrated = _snapshot(_migrated(tmp_path / "credits.db"))
        modelled = tmp_path / "modelled.db"
        engine = create_engine(f"sqlite:///{modelled}")
        Base.metadata.create_all(engine)
        engine.dispose()

        expected = _snapshot(modelled)
        assert {t: migrated["tables"][t] for t in _SERVICE_TABLES} == expected["tables"]

    def test_every_mapped_table_and_column_exists(self, tmp_path):
        """Nothing but the chain creates schema, so every table and column the
        service's three metadata sets map must be one the chain creates."""
        engine = _engine(_migrated(tmp_path / "credits.db"))
        try:
            inspector = inspect(engine)
            for metadata in (Base.metadata, PoolsBase.metadata, SiteBase.metadata):
                for table in metadata.tables.values():
                    columns = {c["name"] for c in inspector.get_columns(table.name)}
                    assert set(table.columns.keys()) <= columns, table.name
        finally:
            engine.dispose()

    def test_a_rerun_changes_nothing(self, tmp_path):
        path = _migrated(tmp_path / "credits.db")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            report = migrate_database(engine)
        finally:
            engine.dispose()

        assert report.applied == ()
        assert path.read_bytes() == before


class TestTheReplayTable:
    """The admission core's replay table, a migration of the chain."""

    def test_a_database_without_it_gains_it_keeping_its_rows(self, tmp_path):
        path = tmp_path / "credits.db"
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(
                    Chain(
                        service=CHAIN.service,
                        command=CHAIN.command,
                        baselines=CHAIN.baselines,
                        migrations=tuple(
                            m for m in CHAIN.migrations if m.id != REPLAY_TABLE_MIGRATION_ID
                        ),
                        floor=CHAIN.floor,
                    ),
                    SqlAlchemyMigrationConnection(connection),
                )
        finally:
            engine.dispose()
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, "
            "updated_at) VALUES ('k1', 'hash', 'active', 42, CURRENT_TIMESTAMP, "
            "CURRENT_TIMESTAMP)",
            "INSERT INTO consumption_events (key_id, amount, idempotency_key, occurred_at) "
            "VALUES ('k1', 3, 'i-1', CURRENT_TIMESTAMP)",
        )

        engine = _engine(path)
        try:
            report = migrate_database(engine)
            compatible = check_database(engine).compatible
        finally:
            engine.dispose()

        assert report.applied == (REPLAY_TABLE_MIGRATION_ID,)
        assert compatible
        assert REPLAY_TABLE in _snapshot(path)["tables"]
        connection = sqlite3.connect(path)
        try:
            assert connection.execute("SELECT key_id, balance FROM api_keys").fetchall() == [("k1", "42")]
            assert connection.execute(
                "SELECT key_id, amount, idempotency_key FROM consumption_events"
            ).fetchall() == [("k1", "3", "i-1")]
        finally:
            connection.close()
        assert _snapshot(path) == _snapshot(_migrated(tmp_path / "fresh.db"))

    def test_a_fresh_database_holds_it_empty(self, tmp_path):
        path = _migrated(tmp_path / "credits.db")

        assert REPLAY_TABLE_MIGRATION_ID in CHAIN.ids
        connection = sqlite3.connect(path)
        try:
            assert connection.execute(f"SELECT COUNT(*) FROM {REPLAY_TABLE}").fetchone() == (0,)
        finally:
            connection.close()


class TestTheActivationDeadline:
    """The site ledger's activation deadline column, added after 0.4.0: a
    release database adopted and brought forward by every other migration, as
    the real upgrade path reaches it."""

    def test_a_reservation_committed_before_it_carries_none(self, tmp_path):
        path = _floor_database(tmp_path / "credits.db")
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(
                    replace(
                        CHAIN,
                        migrations=tuple(
                            m for m in CHAIN.migrations
                            if m is not RESERVATION_ACTIVATION_DEADLINE
                        ),
                    ),
                    SqlAlchemyMigrationConnection(connection),
                )
        finally:
            engine.dispose()
        _execute(
            path,
            "INSERT INTO capacity_reservations (capacity_reservation_id, units, state) "
            "VALUES ('r-1', 1, 'leased')",
        )

        engine = _engine(path)
        try:
            report = migrate_database(engine)
        finally:
            engine.dispose()

        assert report.applied == (RESERVATION_ACTIVATION_DEADLINE.id,)
        connection = sqlite3.connect(path)
        try:
            assert connection.execute(
                "SELECT capacity_reservation_id, state, activation_deadline_utc "
                "FROM capacity_reservations"
            ).fetchall() == [("r-1", "leased", None)]
        finally:
            connection.close()
        assert _snapshot(path) == _snapshot(_migrated(tmp_path / "fresh.db"))


class TestTheExactAmounts:
    """The authority's amounts rebuilt as decimal text: a release database
    adopted and brought forward by every other migration, as the real upgrade
    path reaches it, then holding a key, its grants, a pinned charge and a
    consumption at values an INTEGER column held, before the rebuild."""

    # An INTEGER column's largest value, a quantity past 2^53, and an operator
    # adjustment's negative quantity.
    BALANCE = 2**63 - 1
    QUANTITY = 2**53 + 1
    ADJUSTMENT = -7

    def _released(self, path: Path) -> Path:
        _floor_database(path)
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(
                    replace(
                        CHAIN,
                        migrations=CHAIN.migrations[: CHAIN.migrations.index(EXACT_AMOUNTS)],
                    ),
                    SqlAlchemyMigrationConnection(connection),
                )
        finally:
            engine.dispose()
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            f"VALUES ('k1', 'hash', 'active', {self.BALANCE}, '2026-01-01 00:00:00', "
            "'2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, request_digest, "
            "result_balance, quantity, reason, granted_at) VALUES (1, 'k1', 'f1', 'digest', "
            f"{self.BALANCE}, {self.QUANTITY}, 'purchase', '2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, quantity, reason, granted_at) "
            f"VALUES (2, 'k1', {self.ADJUSTMENT}, 'admin_adjustment', '2026-01-01 00:00:00')",
            "INSERT INTO grant_terms (grant_id, accepted_terms, terms_digest, request_charge) "
            f"VALUES (1, '{{}}', 'sha256:{'a' * 64}', {self.QUANTITY})",
            "INSERT INTO consumption_events (id, key_id, amount, idempotency_key, occurred_at) "
            f"VALUES (1, 'k1', {self.QUANTITY}, 'i-1', '2026-01-01 00:00:00')",
        )
        return path

    def test_every_value_reads_back_unchanged(self, tmp_path):
        path = self._released(tmp_path / "credits.db")

        engine = _engine(path)
        try:
            report = migrate_database(engine)
            assert check_database(engine).compatible
            with Session(engine) as db:
                assert db.get(ApiKey, "k1").balance == self.BALANCE
                grants = db.query(CreditGrant).order_by(CreditGrant.id).all()
                assert [(g.result_balance, g.quantity) for g in grants] == [
                    (self.BALANCE, self.QUANTITY),
                    (None, self.ADJUSTMENT),
                ]
                assert db.get(GrantTerms, 1).request_charge == self.QUANTITY
                assert db.get(ConsumptionEvent, 1).amount == self.QUANTITY
        finally:
            engine.dispose()

        assert report.applied == tuple(m.id for m in CHAIN.migrations[CHAIN.migrations.index(EXACT_AMOUNTS) :])
        connection = sqlite3.connect(path)
        try:
            assert connection.execute(
                "SELECT typeof(balance) FROM api_keys"
            ).fetchall() == [("text",)]
            assert connection.execute(
                "SELECT key_id, request_digest FROM credit_grants ORDER BY id"
            ).fetchall() == [("k1", "digest"), ("k1", None)]
        finally:
            connection.close()
        assert _snapshot(path) == _snapshot(_migrated(tmp_path / "fresh.db"))

    def test_a_balance_beyond_2_63_is_stored_afterwards(self, tmp_path):
        path = _migrated(self._released(tmp_path / "credits.db"))

        engine = _engine(path)
        try:
            with Session(engine) as db:
                db.get(ApiKey, "k1").balance = 10**20 + 1
                db.commit()
            with Session(engine) as db:
                assert db.get(ApiKey, "k1").balance == 10**20 + 1
        finally:
            engine.dispose()


def _released_quota(path: Path) -> Path:
    """A v0.3.0 database brought through the chain, holding quota rows as the
    release's service wrote them: its ledger composed with the site ledger's
    default mirror, ``units``, its storefront declaring a resource's capacity as
    ``{"units": n}``, and its key service claiming ``{"units": quantity}``, one
    purchase committed and one held. The site ledger's writes of a bucket's
    ``capacity`` and ``total_units`` and a reservation's ``dimensions`` and
    ``units`` are the release's, unchanged since; the placement key today's
    ledger requires is cleared, as no release's reserve recorded one."""
    path = _migrated(_floor_database(path))
    engine = _engine(path)
    try:
        initialise_database(engine)
        released = CapacityLedgerService(create_session_factory(engine), pool_facts=ResourcePoolFacts())
        released.register_resource(
            resource_id="svc-quota",
            capacity={"units": 1000},
            resource_type="api_credits",
            pool_id=DEFAULT_POOL_ID,
        )
        for fulfillment, quantity in (("f-committed", 300), ("f-held", 50)):
            held = released.reserve(
                placement_key=f"{fulfillment}:released",
                claim={"offering_mode": "api_credits", "resource_id": "svc-quota", "units": quantity},
                deal_ref={"escrow_uid": fulfillment, "negotiation_id": f"n-{fulfillment}"},
            )
            if fulfillment == "f-committed":
                released.commit(
                    capacity_reservation_id=held["capacity_reservation_id"],
                    lease_end_utc=None,
                    idempotency_ref=fulfillment,
                )
    finally:
        engine.dispose()
    _execute(path, "UPDATE capacity_reservations SET placement_key = NULL, placement_request = NULL")
    return path


class TestTheReleasedQuotaRows:
    """Every quota bucket a released service holds carries its ``capacity`` and
    every reservation its ``dimensions``, so a reader of those alone reads them."""

    def test_each_bucket_carries_capacity_and_each_reservation_dimensions(self, tmp_path):
        path = _released_quota(tmp_path / "credits.db")

        connection = sqlite3.connect(path)
        try:
            buckets = connection.execute(
                "SELECT backing_resource_id, capacity, total_units FROM capacity_buckets"
            ).fetchall()
            reservations = connection.execute(
                "SELECT escrow_uid, state, dimensions, units FROM capacity_reservations ORDER BY escrow_uid"
            ).fetchall()
        finally:
            connection.close()

        assert [(r, json.loads(c), t) for r, c, t in buckets] == [("svc-quota", {"units": 1000}, 1000)]
        assert [(e, s, json.loads(d), u) for e, s, d, u in reservations] == [
            ("f-committed", "leased", {"units": 300}, 300),
            ("f-held", "reserved", {"units": 50}, 50),
        ]

    def test_an_authority_reads_them_from_their_capacity_and_dimensions(self, tmp_path):
        """The root's ledger, which mirrors no credits, reads the bucket's
        capacity and each reservation's held credits unchanged, and its key
        service commits the released hold by the credits it holds."""
        path = _released_quota(tmp_path / "credits.db")
        engine = _engine(path)
        try:
            initialise_database(engine)
            session_factory = create_session_factory(engine)
            ledger = build_capacity_ledger(session_factory)
            keys = KeysService(session_factory=session_factory, capacity_ledger=ledger, config=authority_config)
            [row] = ledger.snapshot()
            held = {
                escrow: ledger.get_reservation_by_escrow(escrow)
                for escrow in ("f-committed", "f-held")
            }
            owner = Identity(scheme=IdentityScheme.EIP191, identifier="0xabcd000000000000000000000000000000000001")
            request = issuance_request(
                ISSUANCE_LABEL,
                negotiation_id="n-f-held",
                owner=owner,
                service="svc",
                resource_id="svc-quota",
                quantity=50,
                key=KeyDisposition(mode="new"),
            )
            issued = keys.issue(
                fulfillment_id=request.fulfillment_id,
                negotiation_id="n-f-held",
                owner_scheme=owner.scheme.value,
                owner_id=owner.identifier,
                service="svc",
                resource_id="svc-quota",
                quantity=50,
                key_mode="new",
                request_digest=request.request_digest,
                capacity_reservation_id=held["f-held"]["capacity_reservation_id"],
            )
            committed = ledger.get_reservation(held["f-held"]["capacity_reservation_id"])
        finally:
            engine.dispose()

        assert (row["capacity"], row["available"]) == ({"units": 1000}, {"units": 650})
        assert {escrow: r["dimensions"] for escrow, r in held.items()} == {
            "f-committed": {"units": 300},
            "f-held": {"units": 50},
        }
        assert issued["capacity_reservation_id"] == committed["capacity_reservation_id"]
        assert (committed["state"], committed["dimensions"]) == ("leased", {"units": 50})


class TestTheGrantCancellations:
    """The grants' cancellations, created over a database marketplace-v0.4.0 ran on."""

    def _released(self, path: Path) -> Path:
        _floor_database(path)
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(
                    replace(
                        CHAIN,
                        migrations=CHAIN.migrations[: CHAIN.migrations.index(EXACT_AMOUNTS)],
                    ),
                    SqlAlchemyMigrationConnection(connection),
                )
        finally:
            engine.dispose()
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            f"VALUES ('k1', 'hash', 'active', {self.BALANCE}, '2026-01-01 00:00:00', "
            "'2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, request_digest, "
            "result_balance, quantity, reason, granted_at) VALUES (1, 'k1', 'f1', 'digest', "
            f"{self.BALANCE}, {self.QUANTITY}, 'purchase', '2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, quantity, reason, granted_at) "
            f"VALUES (2, 'k1', {self.ADJUSTMENT}, 'admin_adjustment', '2026-01-01 00:00:00')",
            "INSERT INTO grant_terms (grant_id, accepted_terms, terms_digest, request_charge) "
            f"VALUES (1, '{{}}', 'sha256:{'a' * 64}', {self.QUANTITY})",
            "INSERT INTO consumption_events (id, key_id, amount, idempotency_key, occurred_at) "
            f"VALUES (1, 'k1', {self.QUANTITY}, 'i-1', '2026-01-01 00:00:00')",
        )
        return path

    def test_every_value_reads_back_unchanged(self, tmp_path):
        path = self._released(tmp_path / "credits.db")

        engine = _engine(path)
        try:
            report = migrate_database(engine)
            assert check_database(engine).compatible
            with Session(engine) as db:
                assert db.get(ApiKey, "k1").balance == self.BALANCE
                grants = db.query(CreditGrant).order_by(CreditGrant.id).all()
                assert [(g.result_balance, g.quantity) for g in grants] == [
                    (self.BALANCE, self.QUANTITY),
                    (None, self.ADJUSTMENT),
                ]
                assert db.get(GrantTerms, 1).request_charge == self.QUANTITY
                assert db.get(ConsumptionEvent, 1).amount == self.QUANTITY
        finally:
            engine.dispose()

        assert report.applied == tuple(m.id for m in CHAIN.migrations[CHAIN.migrations.index(EXACT_AMOUNTS) :])
        connection = sqlite3.connect(path)
        try:
            assert connection.execute(
                "SELECT typeof(balance) FROM api_keys"
            ).fetchall() == [("text",)]
            assert connection.execute(
                "SELECT key_id, request_digest FROM credit_grants ORDER BY id"
            ).fetchall() == [("k1", "digest"), ("k1", None)]
        finally:
            connection.close()
        assert _snapshot(path) == _snapshot(_migrated(tmp_path / "fresh.db"))

    def test_a_balance_beyond_2_63_is_stored_afterwards(self, tmp_path):
        path = _migrated(self._released(tmp_path / "credits.db"))

        engine = _engine(path)
        try:
            with Session(engine) as db:
                db.get(ApiKey, "k1").balance = 10**20 + 1
                db.commit()
            with Session(engine) as db:
                assert db.get(ApiKey, "k1").balance == 10**20 + 1
        finally:
            engine.dispose()


def _released_quota(path: Path) -> Path:
    """A v0.3.0 database brought through the chain, holding quota rows as the
    release's service wrote them: its ledger composed with the site ledger's
    default mirror, ``units``, its storefront declaring a resource's capacity as
    ``{"units": n}``, and its key service claiming ``{"units": quantity}``, one
    purchase committed and one held. The site ledger's writes of a bucket's
    ``capacity`` and ``total_units`` and a reservation's ``dimensions`` and
    ``units`` are the release's, unchanged since; the placement key today's
    ledger requires is cleared, as no release's reserve recorded one."""
    path = _migrated(_floor_database(path))
    engine = _engine(path)
    try:
        initialise_database(engine)
        released = CapacityLedgerService(create_session_factory(engine), pool_facts=ResourcePoolFacts())
        released.register_resource(
            resource_id="svc-quota",
            capacity={"units": 1000},
            resource_type="api_credits",
            pool_id=DEFAULT_POOL_ID,
        )
        for fulfillment, quantity in (("f-committed", 300), ("f-held", 50)):
            held = released.reserve(
                placement_key=f"{fulfillment}:released",
                claim={"offering_mode": "api_credits", "resource_id": "svc-quota", "units": quantity},
                deal_ref={"escrow_uid": fulfillment, "negotiation_id": f"n-{fulfillment}"},
            )
            if fulfillment == "f-committed":
                released.commit(
                    capacity_reservation_id=held["capacity_reservation_id"],
                    lease_end_utc=None,
                    idempotency_ref=fulfillment,
                )
    finally:
        engine.dispose()
    _execute(path, "UPDATE capacity_reservations SET placement_key = NULL, placement_request = NULL")
    return path


class TestTheReleasedQuotaRows:
    """Every quota bucket a released service holds carries its ``capacity`` and
    every reservation its ``dimensions``, so a reader of those alone reads them."""

    def test_each_bucket_carries_capacity_and_each_reservation_dimensions(self, tmp_path):
        path = _released_quota(tmp_path / "credits.db")

        connection = sqlite3.connect(path)
        try:
            buckets = connection.execute(
                "SELECT backing_resource_id, capacity, total_units FROM capacity_buckets"
            ).fetchall()
            reservations = connection.execute(
                "SELECT escrow_uid, state, dimensions, units FROM capacity_reservations ORDER BY escrow_uid"
            ).fetchall()
        finally:
            connection.close()

        assert [(r, json.loads(c), t) for r, c, t in buckets] == [("svc-quota", {"units": 1000}, 1000)]
        assert [(e, s, json.loads(d), u) for e, s, d, u in reservations] == [
            ("f-committed", "leased", {"units": 300}, 300),
            ("f-held", "reserved", {"units": 50}, 50),
        ]

    def test_an_authority_reads_them_from_their_capacity_and_dimensions(self, tmp_path):
        """The root's ledger, which mirrors no credits, reads the bucket's
        capacity and each reservation's held credits unchanged, and its key
        service commits the released hold by the credits it holds."""
        path = _released_quota(tmp_path / "credits.db")
        engine = _engine(path)
        try:
            initialise_database(engine)
            session_factory = create_session_factory(engine)
            ledger = build_capacity_ledger(session_factory)
            keys = KeysService(session_factory=session_factory, capacity_ledger=ledger, config=authority_config)
            [row] = ledger.snapshot()
            held = {
                escrow: ledger.get_reservation_by_escrow(escrow)
                for escrow in ("f-committed", "f-held")
            }
            owner = Identity(scheme=IdentityScheme.EIP191, identifier="0xabcd000000000000000000000000000000000001")
            request = issuance_request(
                ISSUANCE_LABEL,
                negotiation_id="n-f-held",
                owner=owner,
                service="svc",
                resource_id="svc-quota",
                quantity=50,
                key=KeyDisposition(mode="new"),
            )
            issued = keys.issue(
                fulfillment_id=request.fulfillment_id,
                negotiation_id="n-f-held",
                owner_scheme=owner.scheme.value,
                owner_id=owner.identifier,
                service="svc",
                resource_id="svc-quota",
                quantity=50,
                key_mode="new",
                request_digest=request.request_digest,
                capacity_reservation_id=held["f-held"]["capacity_reservation_id"],
            )
            committed = ledger.get_reservation(held["f-held"]["capacity_reservation_id"])
        finally:
            engine.dispose()

        assert (row["capacity"], row["available"]) == ({"units": 1000}, {"units": 650})
        assert {escrow: r["dimensions"] for escrow, r in held.items()} == {
            "f-committed": {"units": 300},
            "f-held": {"units": 50},
        }
        assert issued["capacity_reservation_id"] == committed["capacity_reservation_id"]
        assert (committed["state"], committed["dimensions"]) == ("leased", {"units": 50})


class TestTheGrantCancellations:
    """The grants' cancellations, created over a database marketplace-v0.4.0 ran on."""

    _ROWS = {
        "api_keys": "SELECT key_id, secret_hash, status, balance, created_at, updated_at FROM api_keys",
        "credit_grants": "SELECT id, key_id, fulfillment_id, quantity, result_balance, reason, granted_at FROM credit_grants ORDER BY id",
        "consumption_events": "SELECT key_id, amount, idempotency_key, occurred_at FROM consumption_events",
    }

    def _released(self, path: Path) -> Path:
        """The floor's database as v0.4.0's service migrated it, holding a key bought, topped up, adjusted and spent."""
        _floor_database(path)
        through = tuple(m for m in CHAIN.migrations if m.id in _V0_4_0_LATER)
        assert len(through) == len(_V0_4_0_LATER)
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(replace(CHAIN, migrations=through), SqlAlchemyMigrationConnection(connection))
        finally:
            engine.dispose()
        _execute(
            path,
            "INSERT INTO api_keys VALUES ('k1', 'hash', 'eip191', '0xbuyer', 'active', 11, "
            "'2026-11-01 00:00:00', '2026-11-02 00:00:00')",
            "INSERT INTO credit_grants VALUES "
            "(1, 'k1', 'f1', 'n1', 'svc', 'svc-quota', 'new', NULL, 'eip191', '0xbuyer', 'sha256:1', 'r1', 10, 10, "
            "'issuance', '2026-11-01 00:00:00'), "
            "(2, 'k1', 'f2', 'n2', 'svc', 'svc-quota', 'existing', 'k1', 'eip191', '0xbuyer', 'sha256:2', 'r2', 12, 5, "
            "'issuance', '2026-11-02 00:00:00'), "
            "(3, 'k1', NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, -1, "
            "'admin_adjustment', '2026-11-02 00:00:00')",
            "INSERT INTO consumption_events (key_id, amount, idempotency_key, occurred_at) "
            "VALUES ('k1', 3, 'i-1', '2026-11-01 12:00:00')",
        )
        return path

    def _rows(self, path: Path, columns: dict[str, list[str]]) -> dict[str, list[tuple]]:
        """Every row of ``columns``' tables over those columns, each integer as its decimal text."""
        connection = sqlite3.connect(path)
        try:
            return {
                table: sorted(
                    (
                        tuple(str(value) if isinstance(value, int) else value for value in row)
                        for row in connection.execute(f"SELECT {', '.join(names)} FROM {table}")
                    ),
                    key=repr,
                )
                for table, names in columns.items()
            }
        finally:
            connection.close()

    def _columns(self, path: Path) -> dict[str, list[str]]:
        connection = sqlite3.connect(path)
        try:
            tables = [name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
            return {
                table: [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
                for table in tables
                if table != "schema_migrations"
            }
        finally:
            connection.close()

    def test_a_released_database_keeps_every_row_and_its_grants_are_cancelled_first_in_first_out(self, tmp_path):
        path = self._released(tmp_path / "credits.db")
        columns = self._columns(path)
        released = self._rows(path, columns)

        engine = _engine(path)
        try:
            report = migrate_database(engine)
            assert check_database(engine).compatible
            migrated = self._rows(path, columns)
            session_factory = create_session_factory(engine)
            keys = KeysService(
                session_factory=session_factory,
                capacity_ledger=build_capacity_ledger(session_factory),
                config=authority_config,
            )
            cancelled = {
                grant: keys.cancel_grant(grant, reason="payment_reversed", reference="tx:events:1")["cancelled"]
                for grant in ("f1", "f2")
            }
        finally:
            engine.dispose()

        assert GRANT_CANCELLATIONS.id in report.applied
        assert not set(_V0_4_0_LATER) & set(report.applied)
        # An amount the chain rebuilds as decimal text keeps its value, which is how both sides are read.
        assert migrated == released
        assert {table: len(released[table]) for table in ("api_keys", "credit_grants", "consumption_events")} == {
            "api_keys": 1, "credit_grants": 3, "consumption_events": 1,
        }
        # 11 remain of 10 and 5: the top-up whole, and 6 of the first purchase.
        assert cancelled == {"f1": 6, "f2": 5}


class TestTheReleaseDatabase:
    """A database the v0.3.0 release's service built is adopted."""

    def test_the_chain_floor_is_the_fixture_floor(self):
        assert CHAIN.floor.release == "marketplace 0.3.0"
        assert list(CHAIN.floor.recorded) == list(FLOOR_IDS) == _floor_ids()

    def test_the_baselines_reproduce_the_release_schema_but_for_the_named_index(
        self, tmp_path
    ):
        """The site ledger's baseline names a unique index on a bucket's host,
        which the table's own ``UNIQUE (host_id)`` already enforces and the
        release's models never named; it is the only difference."""
        path = tmp_path / "baselines.db"
        engine = create_engine(f"sqlite:///{path}")
        try:
            with engine.connect() as connection:
                adapter = SqlAlchemyMigrationConnection(connection)
                for baseline in CHAIN.baselines:
                    with adapter.transaction():
                        baseline.apply(connection)
        finally:
            engine.dispose()

        built, release = _snapshot(path), _floor_snapshot()
        indexes = built["tables"]["capacity_buckets"]["indexes"]
        named = [index for index in indexes if index["name"] == _HOST_INDEX]
        assert len(named) == 1
        assert named[0]["unique"] is True
        assert [c["column"] for c in named[0]["columns"]] == ["host_id"]
        without = {
            **built,
            "tables": {
                **built["tables"],
                "capacity_buckets": {
                    **built["tables"]["capacity_buckets"],
                    "indexes": [i for i in indexes if i["name"] != _HOST_INDEX],
                },
            },
        }
        assert without == release

    def test_one_is_adopted_keeping_its_rows_and_ends_as_a_fresh_one(self, tmp_path):
        path = _floor_database(tmp_path / "credits.db")
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, "
            "updated_at) VALUES ('k1', 'hash', 'active', 42, CURRENT_TIMESTAMP, "
            "CURRENT_TIMESTAMP)",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, request_digest, quantity, "
            "reason, granted_at) VALUES (1, 'k1', 'f1', 'digest', 42, 'purchase', "
            "'2026-01-02 03:04:05')",
        )
        later = tuple(migration.id for migration in CHAIN.migrations)

        engine = _engine(path)
        try:
            assert check_database(engine).adopting == CHAIN.baseline_ids
            report = migrate_database(engine)
            assert check_database(engine).compatible
            # Built as the service's container builds its key service.
            session_factory = create_session_factory(engine)
            keys = KeysService(
                session_factory=session_factory,
                capacity_ledger=build_capacity_ledger(session_factory),
                config=authority_config,
            )
            # A v0.3.0 grant has no recorded address.
            assert keys.last_unaddressed_issuance_at() == "2026-01-02T03:04:05+00:00"
        finally:
            engine.dispose()

        assert report.adopted is True
        assert report.applied == later
        assert _HOST_INDEX_REPAIR in report.applied
        connection = sqlite3.connect(path)
        try:
            assert connection.execute("SELECT key_id, balance FROM api_keys").fetchall() == [
                ("k1", "42")
            ]
            assert connection.execute(
                "SELECT key_id, request_digest FROM credit_grants"
            ).fetchall() == [("k1", "digest")]
            # Metering's tables are created, and empty: API credits meters nothing. Nor is any grant cancelled.
            for table in ("usage_holds", "usage_reports", "usage_report_reads", "grant_cancellations"):
                assert connection.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        finally:
            connection.close()
        fresh = _migrated(tmp_path / "fresh.db")
        assert _snapshot(path) == _snapshot(fresh)
        assert sorted(_recorded(path)) == sorted(_recorded(fresh)) == sorted(CHAIN.ids)

    def test_one_carrying_an_earlier_record_and_table_is_adopted(self, tmp_path):
        earlier = "20250101_001_recorded_by_an_earlier_release"
        path = _floor_database(tmp_path / "credits.db", recorded=[*FLOOR_IDS, earlier])
        _execute(
            path,
            "CREATE TABLE earlier_release_extension (id TEXT PRIMARY KEY)",
            "INSERT INTO earlier_release_extension VALUES ('kept')",
        )

        engine = _engine(path)
        try:
            result = check_database(engine)
            assert result.state is CheckState.BEHIND
            assert result.floor == "marketplace 0.3.0"
            assert result.set_aside == (earlier,)
            report = migrate_database(engine)
            assert check_database(engine).compatible
        finally:
            engine.dispose()

        assert report.adopted is True
        assert report.set_aside == (earlier,)
        assert report.applied == tuple(migration.id for migration in CHAIN.migrations)
        assert sorted(_recorded(path)) == sorted(CHAIN.ids)
        connection = sqlite3.connect(path)
        try:
            assert connection.execute(
                "SELECT id FROM earlier_release_extension"
            ).fetchall() == [("kept",)]
        finally:
            connection.close()

    def test_the_index_repair_changes_nothing_on_a_fresh_database(self, tmp_path):
        without_repair = tuple(m for m in CHAIN.migrations if m.id != _HOST_INDEX_REPAIR)
        assert len(without_repair) == len(CHAIN.migrations) - 1
        path = tmp_path / "credits.db"
        engine = _engine(path)
        try:
            with engine.connect() as connection:
                migrate(
                    Chain(
                        service=CHAIN.service,
                        command=CHAIN.command,
                        baselines=CHAIN.baselines,
                        migrations=without_repair,
                        floor=CHAIN.floor,
                    ),
                    SqlAlchemyMigrationConnection(connection),
                )
            before = _snapshot(path)
            report = migrate_database(engine)
        finally:
            engine.dispose()

        assert report.applied == (_HOST_INDEX_REPAIR,)
        assert _snapshot(path) == before


class TestAnExistingDatabase:
    """Any other non-empty database is refused unchanged, by its cause."""

    def test_one_missing_a_floor_id_is_refused_as_older_or_shared(self, tmp_path):
        path = tmp_path / "credits.db"
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        PoolsBase.metadata.create_all(engine)
        SiteBase.metadata.create_all(engine)
        engine.dispose()
        _execute(
            path,
            "CREATE TABLE schema_migrations (id VARCHAR PRIMARY KEY, "
            "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)",
            "INSERT INTO schema_migrations (id) VALUES "
            "('20260731_001_apicredits_schema_baseline')",
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, "
            "updated_at) VALUES ('k1', 'hash', 'active', 42, CURRENT_TIMESTAMP, "
            "CURRENT_TIMESTAMP)",
        )
        before = path.read_bytes()

        engine = _engine(path)
        try:
            result = check_database(engine)
            assert result.state is CheckState.UNSUPPORTED
            assert result.cause is UnsupportedCause.OLDER_OR_SHARED
            assert result.missing == FLOOR_IDS[1:]
            with pytest.raises(MigrationRefused) as refused:
                migrate_database(engine)
            with pytest.raises(IncompatibleDatabase) as startup:
                initialise_database(engine)
        finally:
            engine.dispose()

        for refusal in (refused.value, startup.value):
            assert refusal.result.cause is UnsupportedCause.OLDER_OR_SHARED
            assert f"`{COMMAND}`" in str(refusal)
            assert "upgrade it through marketplace 0.3.0 first" in str(refusal)
            assert "fresh database" not in str(refusal)
        assert path.read_bytes() == before

    def test_a_ledger_recording_none_of_the_floor_is_refused_as_not_the_services(
        self, tmp_path
    ):
        path = _floor_database(tmp_path / "credits.db", recorded=["20250101_001_another"])
        before = path.read_bytes()

        engine = _engine(path)
        try:
            with pytest.raises(MigrationRefused) as refused:
                migrate_database(engine)
        finally:
            engine.dispose()

        assert refused.value.result.cause is UnsupportedCause.NOT_THIS_CHAIN
        assert f"was not built by `{COMMAND}`" in str(refused.value)
        assert "upgrade" not in str(refused.value)
        assert path.read_bytes() == before

    def test_tables_without_a_ledger_are_refused_unchanged(self, tmp_path):
        path = tmp_path / "credits.db"
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        engine.dispose()
        before = path.read_bytes()

        engine = _engine(path)
        try:
            assert check_database(engine).state is CheckState.UNSUPPORTED
            with pytest.raises(MigrationRefused):
                migrate_database(engine)
        finally:
            engine.dispose()

        assert path.read_bytes() == before
        connection = sqlite3.connect(path)
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        finally:
            connection.close()
        assert "schema_migrations" not in tables


class TestTheStartupCheck:
    def test_a_behind_database_is_refused_naming_the_pending_migration(self, tmp_path):
        path = _behind(tmp_path / "credits.db")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            result = check_database(engine)
            with pytest.raises(IncompatibleDatabase) as refused:
                initialise_database(engine)
        finally:
            engine.dispose()

        assert result.state is CheckState.BEHIND
        assert result.pending == tuple(m.id for m in CHAIN.migrations)
        assert f"`{COMMAND}`" in str(refused.value)
        for pending in result.pending:
            assert pending in str(refused.value)
        assert path.read_bytes() == before

    def test_an_ahead_database_is_refused_and_the_command_changes_nothing(self, tmp_path):
        path = _migrated(tmp_path / "credits.db")
        _execute(path, f"INSERT INTO schema_migrations (id) VALUES ('{_UNKNOWN_ID}')")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            assert check_database(engine).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                initialise_database(engine)
            with pytest.raises(MigrationRefused) as command:
                migrate_database(engine)
        finally:
            engine.dispose()

        for message in (str(startup.value), str(command.value)):
            assert _UNKNOWN_ID in message
            assert f"`{COMMAND}`" in message
        assert path.read_bytes() == before

    def test_no_database_is_refused_and_none_is_created(self, tmp_path):
        path = tmp_path / "missing" / "credits.db"

        engine = _engine(path)
        try:
            assert check_database(engine).state is CheckState.ABSENT
            with pytest.raises(IncompatibleDatabase) as refused:
                initialise_database(engine)
        finally:
            engine.dispose()

        assert f"`{COMMAND}`" in str(refused.value)
        assert not path.parent.exists()

    def test_startup_seeds_the_default_pool_once(self, tmp_path):
        path = _migrated(tmp_path / "credits.db")

        engine = _engine(path)
        try:
            initialise_database(engine)
            initialise_database(engine)
            with Session(engine) as session:
                pools = session.query(ResourcePool).all()
        finally:
            engine.dispose()

        assert [pool.id for pool in pools] == [DEFAULT_POOL_ID]


@pytest.fixture
def command(monkeypatch) -> Callable[..., int]:
    """Run ``apicredits-service-migrate`` with ``configuration`` in the service's
    environment layer; the entry point loads its settings when it runs."""

    def run(database: Path, *arguments: str, **configuration: str) -> int:
        monkeypatch.setenv("APICREDITS_DATABASE_URL", f"sqlite:///{database}")
        for name, value in configuration.items():
            monkeypatch.setenv(f"APICREDITS_{name.upper()}", value)
        try:
            migrate_command.main(list(arguments))
        except SystemExit as exit_:
            return int(exit_.code or 0)
        return 0

    return run


class TestTheCommand:
    def test_the_console_script_is_the_command(self):
        """The installed ``apicredits-service-migrate`` runs this entry point."""
        (script,) = entry_points(group="console_scripts", name=COMMAND)
        assert script.load() is migrate_command.main

    def test_check_reports_a_behind_database_and_changes_nothing(
        self, tmp_path, command, capsys,
    ):
        path = _behind(tmp_path / "credits.db")
        before = path.read_bytes()

        assert command(path, "--check") == 1

        output = capsys.readouterr()
        assert "behind" in output.out
        for migration in CHAIN.migrations:
            assert migration.id in output.out
        assert path.read_bytes() == before

    def test_the_command_refuses_a_database_missing_a_floor_id(
        self, tmp_path, command, capsys
    ):
        path = _floor_database(tmp_path / "credits.db", recorded=_floor_ids()[:-1])
        before = path.read_bytes()

        assert command(path) == 1

        error = capsys.readouterr().err
        assert "marketplace 0.3.0" in error
        assert _floor_ids()[-1] in error
        assert path.read_bytes() == before

    def test_check_on_no_database_creates_none(self, tmp_path, command):
        path = tmp_path / "credits.db"

        assert command(path, "--check") == 1

        assert not path.exists()

    def test_check_passes_once_the_command_has_migrated(self, tmp_path, command):
        path = tmp_path / "credits.db"

        assert command(path) == 0
        assert command(path) == 0
        assert command(path, "--check") == 0

    def test_the_command_refuses_an_ahead_database(self, tmp_path, command, capsys):
        path = _migrated(tmp_path / "credits.db")
        _execute(path, f"INSERT INTO schema_migrations (id) VALUES ('{_UNKNOWN_ID}')")
        before = path.read_bytes()

        assert command(path) == 1

        assert _UNKNOWN_ID in capsys.readouterr().err
        assert path.read_bytes() == before

    def test_two_configurations_give_one_schema_and_one_set_of_rows(
        self, tmp_path, command,
    ):
        """Configuration that decides the service's trust and its admin gate
        leaves no trace in what the command migrates."""
        first, second = tmp_path / "first.db", tmp_path / "second.db"

        assert command(first) == 0
        assert command(
            second,
            log_level="debug",
            storefront_admin_key="another-admin-key",
            site_principal="0x0000000000000000000000000000000000000001",
            max_timestamp_skew="5",
        ) == 0

        assert _snapshot(first) == _snapshot(second)
        assert sorted(_recorded(first)) == sorted(_recorded(second))
        for path in (first, second):
            engine = create_engine(f"sqlite:///{path}")
            try:
                with engine.connect() as connection:
                    for table in inspect(engine).get_table_names():
                        if table == "schema_migrations":
                            continue
                        rows = connection.execute(text(f"SELECT * FROM {table}")).all()
                        assert rows == [], table
            finally:
                engine.dispose()

    def test_the_command_runs_without_the_applications_secrets(
        self, tmp_path, command,
    ):
        """The application refuses to load with its admin-key file unreadable;
        the command, which reads no secret, migrates regardless."""
        path = tmp_path / "credits.db"

        assert command(
            path, storefront_admin_key_file=str(tmp_path / "not-mounted"),
        ) == 0

        assert sorted(_recorded(path)) == sorted(CHAIN.ids)


class TestCreateDbEngineIsSqliteOnly:
    def test_raises_for_a_non_sqlite_url(self):
        with pytest.raises(ValueError):
            create_db_engine("postgresql://user:pass@host/db", is_sqlite=False)

    def test_accepts_a_sqlite_url(self):
        engine = create_db_engine("sqlite:///:memory:", is_sqlite=True)
        assert engine is not None
