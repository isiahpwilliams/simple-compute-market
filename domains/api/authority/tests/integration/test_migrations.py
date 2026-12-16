"""The authority's migration chain, its command, and the startup check.

The chain begins at its baselines and, under the example root's floor of
``0.0.0``, adopts no database: a fresh database is migrated, and every
non-empty database it did not build is refused unchanged.
A service root's startup only checks, refusing any database not exactly at the
chain with a message naming the root's migration command.

External boundary: file-backed SQLite in a temp directory, migrated through
the engine as a root's migration command runs it. No application is started.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from market_authenticated_requests.sqlalchemy_support import SQLALCHEMY_REPLAY_TABLE_MIGRATION
from market_resource_pools.db import Base as PoolsBase
from market_schema_migrations import (
    Chain,
    CheckState,
    Migration,
    MigrationRefused,
    migrate,
    schema_snapshot,
)
from market_schema_migrations.sqlalchemy_adapter import SqlAlchemyMigrationConnection
from market_site.db import Base as SiteBase
from market_site.migrations import CAPACITY_BUCKET_HOST_INDEX
from market_site.migrations import MIGRATIONS as SITE_MIGRATIONS
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session

from arkhai_api_authority import (
    IncompatibleDatabase,
    authority_chain,
    check_database,
    create_db_engine,
    migrate_database,
    require_migrated,
)
from arkhai_api_authority import migrate as migrate_command
from arkhai_api_authority.migrations import (
    EXACT_AMOUNTS,
    GRANT_ADDRESSES,
    GRANT_CANCELLATIONS,
    GRANT_TERMS,
    METERING,
    OPTIONAL_REQUEST_CHARGE,
    ROUTES,
    SETTLED_REQUESTS,
    USAGE_REPORT_READS,
)
from arkhai_api_authority.models import ApiKey, Base, CreditGrant

from tests.integration.profiles import CHAIN, COMMAND

_AUTHORITY_TABLES = (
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
    "settled_requests",
    "grant_cancellations",
)
_UNKNOWN_ID = "20991231_001_from_a_newer_image"


def _engine(path: Path) -> Engine:
    return create_db_engine(f"sqlite:///{path}", is_sqlite=True)


def _migrated(path: Path) -> Path:
    engine = _engine(path)
    try:
        migrate_database(engine, CHAIN)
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


class TestTheChain:
    def test_the_site_ledgers_migrations_precede_the_authoritys_own_then_the_replay_table_the_amounts_metering_the_optional_charge_the_report_reads_the_settled_requests_and_the_cancellations(
        self,
    ):
        assert CHAIN.migrations == (
            *SITE_MIGRATIONS,
            CAPACITY_BUCKET_HOST_INDEX,
            GRANT_TERMS,
            ROUTES,
            GRANT_ADDRESSES,
            SQLALCHEMY_REPLAY_TABLE_MIGRATION,
            EXACT_AMOUNTS,
            METERING,
            OPTIONAL_REQUEST_CHARGE,
            USAGE_REPORT_READS,
            SETTLED_REQUESTS,
            GRANT_CANCELLATIONS,
        )

    def test_each_root_names_its_own_service_and_command(self):
        other = authority_chain(
            service="another service", command="another-migrate", floor=CHAIN.floor
        )

        assert (other.service, other.command) == ("another service", "another-migrate")
        assert other.ids == CHAIN.ids


class TestAFreshDatabase:
    def test_migrates_to_the_chain_and_writes_no_row(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")

        assert sorted(_recorded(path)) == sorted(CHAIN.ids)
        engine = _engine(path)
        try:
            assert check_database(engine, CHAIN).compatible
            with engine.connect() as connection:
                for table in inspect(engine).get_table_names():
                    if table == "schema_migrations":
                        continue
                    assert connection.execute(text(f"SELECT * FROM {table}")).all() == [], table
        finally:
            engine.dispose()

    def test_the_chain_reproduces_the_authoritys_own_tables(self, tmp_path):
        """The authority's baseline and migrations build its tables as its models do."""
        migrated = _snapshot(_migrated(tmp_path / "authority.db"))
        modelled = tmp_path / "modelled.db"
        engine = create_engine(f"sqlite:///{modelled}")
        Base.metadata.create_all(engine)
        engine.dispose()

        expected = _snapshot(modelled)
        assert sorted(expected["tables"]) == sorted(_AUTHORITY_TABLES)
        assert {t: migrated["tables"][t] for t in _AUTHORITY_TABLES} == expected["tables"]

    def test_every_mapped_table_and_column_exists(self, tmp_path):
        """Nothing but the chain creates schema, so every table and column the
        three metadata sets map must be one the chain creates."""
        engine = _engine(_migrated(tmp_path / "authority.db"))
        try:
            inspector = inspect(engine)
            for metadata in (Base.metadata, PoolsBase.metadata, SiteBase.metadata):
                for table in metadata.tables.values():
                    columns = {c["name"] for c in inspector.get_columns(table.name)}
                    assert set(table.columns.keys()) <= columns, table.name
        finally:
            engine.dispose()

    def test_a_rerun_changes_nothing(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            report = migrate_database(engine, CHAIN)
        finally:
            engine.dispose()

        assert report.applied == ()
        assert path.read_bytes() == before


class TestAnExistingDatabase:
    """No authority database from before the baseline is supported."""

    def test_one_with_another_migration_history_is_refused_unchanged(self, tmp_path):
        path = tmp_path / "authority.db"
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        PoolsBase.metadata.create_all(engine)
        SiteBase.metadata.create_all(engine)
        engine.dispose()
        _execute(
            path,
            "CREATE TABLE schema_migrations (id VARCHAR PRIMARY KEY, "
            "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)",
            "INSERT INTO schema_migrations (id) VALUES ('another_history_001')",
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, "
            "updated_at) VALUES ('k1', 'hash', 'active', 42, CURRENT_TIMESTAMP, "
            "CURRENT_TIMESTAMP)",
        )
        before = path.read_bytes()

        engine = _engine(path)
        try:
            assert check_database(engine, CHAIN).state is CheckState.UNSUPPORTED
            with pytest.raises(MigrationRefused) as refused:
                migrate_database(engine, CHAIN)
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, CHAIN)
        finally:
            engine.dispose()

        assert f"`{COMMAND}`" in str(refused.value)
        assert "was not built by" in str(refused.value)
        assert f"`{COMMAND}`" in str(startup.value)
        assert path.read_bytes() == before

    def test_tables_without_a_ledger_are_refused_unchanged(self, tmp_path):
        path = tmp_path / "authority.db"
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        engine.dispose()
        before = path.read_bytes()

        engine = _engine(path)
        try:
            assert check_database(engine, CHAIN).state is CheckState.UNSUPPORTED
            with pytest.raises(MigrationRefused):
                migrate_database(engine, CHAIN)
        finally:
            engine.dispose()

        assert path.read_bytes() == before
        assert "schema_migrations" not in _snapshot(path)["tables"]


class TestTheStartupCheck:
    def test_a_behind_database_is_refused_naming_the_pending_migrations(self, tmp_path):
        path = _behind(tmp_path / "authority.db")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            result = check_database(engine, CHAIN)
            with pytest.raises(IncompatibleDatabase) as refused:
                require_migrated(engine, CHAIN)
        finally:
            engine.dispose()

        assert result.state is CheckState.BEHIND
        assert result.pending == tuple(m.id for m in CHAIN.migrations)
        assert f"`{COMMAND}`" in str(refused.value)
        for pending in result.pending:
            assert pending in str(refused.value)
        assert path.read_bytes() == before

    def test_an_ahead_database_is_refused_and_the_command_changes_nothing(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        _execute(path, f"INSERT INTO schema_migrations (id) VALUES ('{_UNKNOWN_ID}')")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            assert check_database(engine, CHAIN).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, CHAIN)
            with pytest.raises(MigrationRefused) as command:
                migrate_database(engine, CHAIN)
        finally:
            engine.dispose()

        for message in (str(startup.value), str(command.value)):
            assert _UNKNOWN_ID in message
            assert f"`{COMMAND}`" in message
        assert path.read_bytes() == before

    def test_no_database_is_refused_and_none_is_created(self, tmp_path):
        path = tmp_path / "missing" / "authority.db"

        engine = _engine(path)
        try:
            assert check_database(engine, CHAIN).state is CheckState.ABSENT
            with pytest.raises(IncompatibleDatabase) as refused:
                require_migrated(engine, CHAIN)
        finally:
            engine.dispose()

        assert f"`{COMMAND}`" in str(refused.value)
        assert not path.parent.exists()

    def test_a_migrated_database_passes_unchanged(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()

        engine = _engine(path)
        try:
            require_migrated(engine, CHAIN)
        finally:
            engine.dispose()

        assert path.read_bytes() == before


@pytest.fixture
def command() -> Callable[..., int]:
    """Run a root's migration command over ``database`` with the settings a root loads."""

    def run(database: Path, *arguments: str) -> int:
        settings = SimpleNamespace(database_url=f"sqlite:///{database}", log_level="info")
        try:
            migrate_command.main(CHAIN, lambda: settings, list(arguments))
        except SystemExit as exit_:
            return int(exit_.code or 0)
        return 0

    return run


class TestTheCommand:
    def test_check_reports_a_behind_database_and_changes_nothing(
        self, tmp_path, command, capsys,
    ):
        path = _behind(tmp_path / "authority.db")
        before = path.read_bytes()

        assert command(path, "--check") == 1

        output = capsys.readouterr()
        assert "behind" in output.out
        for migration in CHAIN.migrations:
            assert migration.id in output.out
        assert path.read_bytes() == before

    def test_check_on_no_database_creates_none(self, tmp_path, command):
        path = tmp_path / "authority.db"

        assert command(path, "--check") == 1

        assert not path.exists()

    def test_check_passes_once_the_command_has_migrated(self, tmp_path, command):
        path = tmp_path / "authority.db"

        assert command(path) == 0
        assert command(path) == 0
        assert command(path, "--check") == 0

    def test_the_command_refuses_an_ahead_database(self, tmp_path, command, capsys):
        path = _migrated(tmp_path / "authority.db")
        _execute(path, f"INSERT INTO schema_migrations (id) VALUES ('{_UNKNOWN_ID}')")
        before = path.read_bytes()

        assert command(path) == 1

        assert _UNKNOWN_ID in capsys.readouterr().err
        assert path.read_bytes() == before


class TestCreateDbEngineIsSqliteOnly:
    def test_raises_for_a_non_sqlite_url(self):
        with pytest.raises(ValueError):
            create_db_engine("postgresql://user:pass@host/db", is_sqlite=False)

    def test_accepts_a_sqlite_url(self):
        engine = create_db_engine("sqlite:///:memory:", is_sqlite=True)
        assert engine is not None


def _before(path: Path, migration: Migration) -> Path:
    """A database the chain built up to, and not including, ``migration``."""
    engine = _engine(path)
    try:
        with engine.connect() as connection:
            migrate(
                Chain(
                    service=CHAIN.service,
                    command=CHAIN.command,
                    baselines=CHAIN.baselines,
                    migrations=CHAIN.migrations[: CHAIN.migrations.index(migration)],
                    floor=CHAIN.floor,
                ),
                SqlAlchemyMigrationConnection(connection),
            )
    finally:
        engine.dispose()
    return path


class TestTheExactAmountsRebuild:
    """Every amount column becomes decimal text, each row's value unchanged."""

    # Values an INTEGER column held: past 2^53, the largest it can, and an
    # operator adjustment's negative quantity.
    BALANCE = 2**63 - 1
    QUANTITY = 2**53 + 1
    ADJUSTMENT = -7

    def _populated(self, path: Path) -> Path:
        _before(path, EXACT_AMOUNTS)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            f"VALUES ('k1', 'hash', 'active', {self.BALANCE}, '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, negotiation_id, result_balance, quantity, "
            f"reason, granted_at) VALUES (1, 'k1', 'f1', 'n1', {self.BALANCE}, {self.QUANTITY}, 'issuance', "
            "'2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, quantity, reason, granted_at) "
            f"VALUES (2, 'k1', {self.ADJUSTMENT}, 'admin_adjustment', '2026-01-01 00:00:00')",
            "INSERT INTO grant_terms (grant_id, accepted_terms, terms_digest, request_charge) "
            f"VALUES (1, '{{}}', 'sha256:{'a' * 64}', {self.QUANTITY})",
            "INSERT INTO grant_addresses (grant_id, base_url) VALUES (1, 'https://api.provider.example')",
            "INSERT INTO consumption_events (id, key_id, amount, idempotency_key, occurred_at) "
            f"VALUES (1, 'k1', {self.QUANTITY}, 'i1', '2026-01-01 00:00:00')",
        )
        return path

    def test_every_value_reads_back_unchanged_as_decimal_text(self, tmp_path):
        path = _migrated(self._populated(tmp_path / "authority.db"))

        connection = sqlite3.connect(path)
        try:
            rows = {
                "balance": connection.execute("SELECT balance, typeof(balance) FROM api_keys").fetchall(),
                "grants": connection.execute(
                    "SELECT id, result_balance, quantity, typeof(quantity) FROM credit_grants ORDER BY id"
                ).fetchall(),
                "charge": connection.execute("SELECT request_charge, typeof(request_charge) FROM grant_terms").fetchall(),
                "amount": connection.execute("SELECT amount, typeof(amount) FROM consumption_events").fetchall(),
                "address": connection.execute("SELECT grant_id FROM grant_addresses").fetchall(),
                "indexes": sorted(
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'ix_%'"
                    )
                ),
            }
        finally:
            connection.close()

        assert rows["balance"] == [(str(self.BALANCE), "text")]
        assert rows["grants"] == [
            (1, str(self.BALANCE), str(self.QUANTITY), "text"),
            (2, None, str(self.ADJUSTMENT), "text"),
        ]
        assert rows["charge"] == [(str(self.QUANTITY), "text")]
        assert rows["amount"] == [(str(self.QUANTITY), "text")]
        assert rows["address"] == [(1,)]
        assert {"ix_credit_grants_key_id", "ix_consumption_events_key_id"} <= set(rows["indexes"])
        assert check_database(_engine(path), CHAIN).compatible

    def test_a_balance_beyond_2_63_is_stored_afterwards(self, tmp_path):
        path = _migrated(self._populated(tmp_path / "authority.db"))
        engine = _engine(path)
        try:
            with Session(engine) as db:
                key = db.get(ApiKey, "k1")
                assert key.balance == self.BALANCE
                key.balance = 10**20 + 1
                db.commit()
            with Session(engine) as db:
                assert db.get(ApiKey, "k1").balance == 10**20 + 1
                assert [grant.quantity for grant in db.query(CreditGrant).order_by(CreditGrant.id)] == [
                    self.QUANTITY,
                    self.ADJUSTMENT,
                ]
        finally:
            engine.dispose()


class TestTheMeteringTables:
    """Metering adds the hold and report tables, empty, beside every existing row."""

    def test_a_database_with_keys_gains_both_tables_empty(self, tmp_path):
        path = _before(tmp_path / "authority.db", METERING)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            "VALUES ('k1', 'hash', 'active', '5', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
        )

        _migrated(path)

        connection = sqlite3.connect(path)
        try:
            counts = {
                table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("usage_holds", "usage_reports")
            }
            balance = connection.execute("SELECT balance FROM api_keys").fetchall()
        finally:
            connection.close()
        assert counts == {"usage_holds": 0, "usage_reports": 0}
        assert balance == [("5",)]
        assert check_database(_engine(path), CHAIN).compatible
        assert METERING.id in _recorded(path)

    def test_an_image_without_them_refuses_the_database_as_ahead(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()
        earlier = Chain(
            service=CHAIN.service,
            command=CHAIN.command,
            baselines=CHAIN.baselines,
            migrations=CHAIN.migrations[: CHAIN.migrations.index(METERING)],
            floor=CHAIN.floor,
        )

        engine = _engine(path)
        try:
            assert check_database(engine, earlier).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, earlier)
        finally:
            engine.dispose()

        assert METERING.id in str(startup.value)
        assert path.read_bytes() == before


class TestTheOptionalRequestCharge:
    """A grant's request charge becomes optional, every stored charge unchanged."""

    CHARGE = 2**63 - 1
    DIGEST = "sha256:" + "a" * 64

    def _with_pinned_terms(self, path: Path) -> Path:
        _before(path, OPTIONAL_REQUEST_CHARGE)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            "VALUES ('k1', 'hash', 'active', '5', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, negotiation_id, quantity, reason, granted_at) "
            "VALUES (1, 'k1', 'f1', 'n1', '5', 'issuance', '2026-01-01 00:00:00')",
            "INSERT INTO grant_terms (grant_id, accepted_terms, terms_digest, request_charge) "
            f"VALUES (1, '{{}}', '{self.DIGEST}', '{self.CHARGE}')",
        )
        return path

    def test_a_database_holding_pinned_terms_keeps_their_charges(self, tmp_path):
        path = _migrated(self._with_pinned_terms(tmp_path / "authority.db"))

        connection = sqlite3.connect(path)
        try:
            rows = connection.execute(
                "SELECT grant_id, accepted_terms, terms_digest, request_charge, typeof(request_charge) "
                "FROM grant_terms"
            ).fetchall()
        finally:
            connection.close()
        assert rows == [(1, "{}", self.DIGEST, str(self.CHARGE), "text")]
        assert check_database(_engine(path), CHAIN).compatible
        assert OPTIONAL_REQUEST_CHARGE.id in _recorded(path)

    def test_terms_with_no_charge_are_stored_afterwards(self, tmp_path):
        path = _migrated(self._with_pinned_terms(tmp_path / "authority.db"))
        _execute(
            path,
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, negotiation_id, quantity, reason, granted_at) "
            "VALUES (2, 'k1', 'f2', 'n2', '5', 'issuance', '2026-01-01 00:00:00')",
            f"INSERT INTO grant_terms (grant_id, accepted_terms, terms_digest) VALUES (2, '{{}}', '{self.DIGEST}')",
        )

        connection = sqlite3.connect(path)
        try:
            charges = connection.execute("SELECT grant_id, request_charge FROM grant_terms ORDER BY grant_id").fetchall()
        finally:
            connection.close()
        assert charges == [(1, str(self.CHARGE)), (2, None)]

    def test_an_image_without_it_refuses_the_database_as_ahead(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()
        earlier = Chain(
            service=CHAIN.service,
            command=CHAIN.command,
            baselines=CHAIN.baselines,
            migrations=CHAIN.migrations[: CHAIN.migrations.index(OPTIONAL_REQUEST_CHARGE)],
            floor=CHAIN.floor,
        )

        engine = _engine(path)
        try:
            assert check_database(engine, earlier).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, earlier)
        finally:
            engine.dispose()

        assert OPTIONAL_REQUEST_CHARGE.id in str(startup.value)
        assert path.read_bytes() == before


class TestTheUsageReportReads:
    """The usage reports' read position is a table of its own, empty beside every existing row."""

    def test_a_database_with_reports_gains_the_table_empty(self, tmp_path):
        path = _before(tmp_path / "authority.db", USAGE_REPORT_READS)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            "VALUES ('k1', 'hash', 'active', '5', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
            "INSERT INTO usage_reports (position, key_id, request_id, usage, charge, debited, evidence, recorded_at_unix) "
            "VALUES (1, 'k1', 'req-1', '{}', '1', '1', '{}', 0)",
        )

        _migrated(path)

        connection = sqlite3.connect(path)
        try:
            reads = connection.execute("SELECT count(*) FROM usage_report_reads").fetchone()
            reports = connection.execute("SELECT position, request_id FROM usage_reports").fetchall()
        finally:
            connection.close()
        assert reads == (0,)
        assert reports == [(1, "req-1")]
        assert check_database(_engine(path), CHAIN).compatible
        assert USAGE_REPORT_READS.id in _recorded(path)

    def test_an_image_without_it_refuses_the_database_as_ahead(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()
        earlier = Chain(
            service=CHAIN.service,
            command=CHAIN.command,
            baselines=CHAIN.baselines,
            migrations=CHAIN.migrations[: CHAIN.migrations.index(USAGE_REPORT_READS)],
            floor=CHAIN.floor,
        )

        engine = _engine(path)
        try:
            assert check_database(engine, earlier).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, earlier)
        finally:
            engine.dispose()

        assert USAGE_REPORT_READS.id in str(startup.value)
        assert path.read_bytes() == before


class TestTheSettledRequests:
    """Every settled request's identity is a table of its own, filled from what the database shows settled."""

    def test_a_database_with_settles_records_each_reported_or_debited_request(self, tmp_path):
        path = _before(tmp_path / "authority.db", SETTLED_REQUESTS)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            "VALUES ('k1', 'hash', 'active', '5', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
            # A report still held, settled for nothing.
            "INSERT INTO usage_reports (position, key_id, request_id, usage, charge, debited, evidence, recorded_at_unix) "
            "VALUES (2, 'k1', 'req-free', '{}', '0', '0', '{}', 0)",
            # A report still held whose settle debited.
            "INSERT INTO usage_reports (position, key_id, request_id, usage, charge, debited, evidence, recorded_at_unix) "
            "VALUES (3, 'k1', 'req-held', '{}', '1', '1', '{}', 0)",
            "INSERT INTO consumption_events (key_id, amount, idempotency_key, occurred_at) "
            "VALUES ('k1', '1', 'settle:req-held', '2026-01-01 00:00:00')",
            # A debit whose report the retention pruned.
            "INSERT INTO consumption_events (key_id, amount, idempotency_key, occurred_at) "
            "VALUES ('k1', '2', 'settle:req-pruned', '2026-01-01 00:00:00')",
            # A consume, no settle.
            "INSERT INTO consumption_events (key_id, amount, idempotency_key, occurred_at) "
            "VALUES ('k1', '1', 'consume-1', '2026-01-01 00:00:00')",
        )

        _migrated(path)

        connection = sqlite3.connect(path)
        try:
            settled = connection.execute(
                "SELECT key_id, request_id FROM settled_requests ORDER BY request_id"
            ).fetchall()
        finally:
            connection.close()
        assert settled == [("k1", "req-free"), ("k1", "req-held"), ("k1", "req-pruned")]
        assert check_database(_engine(path), CHAIN).compatible
        assert SETTLED_REQUESTS.id in _recorded(path)

    def test_an_image_without_it_refuses_the_database_as_ahead(self, tmp_path):
        path = _migrated(tmp_path / "authority.db")
        before = path.read_bytes()
        earlier = Chain(
            service=CHAIN.service,
            command=CHAIN.command,
            baselines=CHAIN.baselines,
            migrations=CHAIN.migrations[: CHAIN.migrations.index(SETTLED_REQUESTS)],
            floor=CHAIN.floor,
        )

        engine = _engine(path)
        try:
            assert check_database(engine, earlier).state is CheckState.AHEAD
            with pytest.raises(IncompatibleDatabase) as startup:
                require_migrated(engine, earlier)
        finally:
            engine.dispose()

        assert SETTLED_REQUESTS.id in str(startup.value)
        assert path.read_bytes() == before


class TestTheGrantCancellations:
    """A grant's cancellation is a table of its own, empty beside every existing grant."""

    def test_a_database_with_grants_gains_the_table_empty(self, tmp_path):
        path = _before(tmp_path / "authority.db", GRANT_CANCELLATIONS)
        _execute(
            path,
            "INSERT INTO api_keys (key_id, secret_hash, status, balance, created_at, updated_at) "
            "VALUES ('k1', 'hash', 'active', '5', '2026-01-01 00:00:00', '2026-01-01 00:00:00')",
            "INSERT INTO credit_grants (id, key_id, fulfillment_id, negotiation_id, quantity, reason, granted_at) "
            "VALUES (1, 'k1', 'f1', 'n1', '5', 'issuance', '2026-01-01 00:00:00')",
        )

        _migrated(path)

        connection = sqlite3.connect(path)
        try:
            cancelled = connection.execute("SELECT count(*) FROM grant_cancellations").fetchone()
            grants = connection.execute("SELECT id, fulfillment_id, quantity FROM credit_grants").fetchall()
            balances = connection.execute("SELECT key_id, balance FROM api_keys").fetchall()
        finally:
            connection.close()
        assert cancelled == (0,)
        assert (grants, balances) == ([(1, "f1", "5")], [("k1", "5")])
        assert check_database(_engine(path), CHAIN).compatible
        assert GRANT_CANCELLATIONS.id in _recorded(path)
