"""The family's storefront chain and the command a storefront root runs it through.

Library integration: real SQLite files migrated through the chain's engine
under a neutral table prefix; no application is started.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

import pytest
from market_schema_migrations import CheckState, MigrationRefused

from arkhai_api_selling import migrate as migrate_command
from arkhai_api_selling.migrations import (
    PAYMENT_REVERSALS_MIGRATION_ID,
    USAGE_LEDGER_MIGRATION_ID,
    IncompatibleStorefrontDatabase,
    baseline_tables,
    check_storefront_database,
    migrate_storefront_database,
    require_compatible_storefront_database,
)
from tests.bundles import EXAMPLE, example_chain

CHAIN = example_chain()


def _tables(path) -> set[str]:
    connection = sqlite3.connect(path)
    try:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        connection.close()


def test_a_fresh_database_gets_the_whole_chain_and_a_rerun_changes_nothing(tmp_path):
    path = tmp_path / "storefront.db"

    report = migrate_storefront_database(CHAIN, path)

    assert report.applied == CHAIN.ids
    assert baseline_tables("example") <= _tables(path)
    before = path.read_bytes()
    assert migrate_storefront_database(CHAIN, path).applied == ()
    assert path.read_bytes() == before
    assert check_storefront_database(CHAIN, path).compatible


def _before(migration_id: str):
    """The chain as it stood before ``migration_id``."""
    ids = [migration.id for migration in CHAIN.migrations]
    return replace(CHAIN, migrations=CHAIN.migrations[: ids.index(migration_id)])


def _since(migration_id: str) -> tuple[str, ...]:
    """``migration_id`` and every later ID of the chain."""
    ids = tuple(migration.id for migration in CHAIN.migrations)
    return ids[ids.index(migration_id) :]


def test_the_usage_ledger_is_added_to_a_database_holding_deliveries(tmp_path):
    """The ledger starts empty under the domain's prefix, and the deliveries recorded stay."""
    path = tmp_path / "storefront.db"
    migrate_storefront_database(_before(USAGE_LEDGER_MIGRATION_ID), path)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO example_issuance_progress"
            "(negotiation_id, public_ref, status, public_result, created_at, updated_at) "
            "VALUES ('neg-1', 'ref-1', 'ready', '{\"key_id\": \"ek_1\"}', 't', 't')"
        )
    connection.close()
    assert "example_usage_ledger" not in _tables(path)

    report = migrate_storefront_database(CHAIN, path)

    assert report.applied == _since(USAGE_LEDGER_MIGRATION_ID)
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT COUNT(*) FROM example_usage_ledger").fetchone() == (0,)
        assert connection.execute(
            "SELECT negotiation_id FROM example_issuance_progress "
            "WHERE json_extract(public_result, '$.key_id') = 'ek_1'"
        ).fetchall() == [("neg-1",)]
    finally:
        connection.close()


def test_a_refund_already_recorded_is_closed_to_the_reversal_record_and_every_other_purchase_open(tmp_path):
    """Each purchase's evidence stays as it was; only one refunded, or being refunded, is not read again."""
    path = tmp_path / "storefront.db"
    migrate_storefront_database(_before(PAYMENT_REVERSALS_MIGRATION_ID), path)
    statuses = ("pending", "verified", "failed", "refunding", "refunded")
    columns = "negotiation_id, mechanism, agreement_digest, settlement_ref, status, evidence"
    rows = [(f"neg-{status}", "opaque.v1", "a" * 64, f"ref-{status}", status, "{}") for status in statuses]
    connection = sqlite3.connect(path)
    with connection:
        connection.executemany(
            f"INSERT INTO example_settlement_evidence({columns}) VALUES (?, ?, ?, ?, ?, ?)", rows
        )
    connection.close()

    report = migrate_storefront_database(CHAIN, path)

    assert report.applied == _since(PAYMENT_REVERSALS_MIGRATION_ID)
    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            f"SELECT {columns} FROM example_settlement_evidence ORDER BY rowid"
        ).fetchall() == rows
        assert dict(
            connection.execute("SELECT status, reversals_open FROM example_settlement_evidence")
        ) == {"pending": 1, "verified": 1, "failed": 1, "refunding": 0, "refunded": 0}
        assert connection.execute("SELECT COUNT(*) FROM example_payment_reversals").fetchone() == (0,)
    finally:
        connection.close()


def test_a_database_the_chain_did_not_build_is_refused_and_unchanged(tmp_path):
    path = tmp_path / "unledgered.db"
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("CREATE TABLE listings (listing_id TEXT PRIMARY KEY)")
    connection.close()
    before = path.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_storefront_database(CHAIN, path)

    assert refused.value.result.state is CheckState.UNSUPPORTED
    assert CHAIN.command in str(refused.value)
    assert path.read_bytes() == before


def test_the_startup_check_refuses_no_database_naming_the_command_and_creates_none(tmp_path):
    path = tmp_path / "missing" / "storefront.db"

    with pytest.raises(IncompatibleStorefrontDatabase) as refused:
        require_compatible_storefront_database(CHAIN, path)

    assert f"`{CHAIN.command}`" in str(refused.value)
    assert not path.parent.exists()


def test_a_database_built_under_another_prefix_and_baseline_is_refused(tmp_path):
    path = tmp_path / "storefront.db"
    migrate_storefront_database(CHAIN, path)
    other = example_chain(
        replace(EXAMPLE, table_prefix="other"), baseline_id="v0_3_0_baseline_other_storefront"
    )
    before = path.read_bytes()

    assert not check_storefront_database(other, path).compatible
    with pytest.raises(IncompatibleStorefrontDatabase) as refused:
        require_compatible_storefront_database(other, path)

    assert f"`{other.command}`" in str(refused.value)
    assert path.read_bytes() == before
    assert check_storefront_database(CHAIN, path).compatible


def _run(path, *arguments: str, **settings: str) -> int:
    try:
        migrate_command.main(CHAIN, lambda: {"db_path": str(path), **settings}, list(arguments))
    except SystemExit as exit_:
        return int(exit_.code or 0)
    return 0


def test_the_command_migrates_and_its_check_changes_nothing(tmp_path, capsys):
    path = tmp_path / "storefront.db"

    assert _run(path, "--check") == 1
    assert not path.exists()
    assert CHAIN.command in capsys.readouterr().err

    assert _run(path) == 0
    assert _run(path) == 0
    assert _run(path, "--check") == 0


def test_a_configuration_naming_no_database_is_refused(tmp_path, capsys):
    assert _run("") == 1

    assert "db_path" in capsys.readouterr().err
