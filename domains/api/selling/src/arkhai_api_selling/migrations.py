"""A quota-backed storefront's migration chain.

The chain composes core storefront's baseline, the settlement runtime's, and
the family's own, in that order, followed by core storefront's later
migrations, the family's own, and the admission core's replay table. The family's tables are named from the domain's table prefix, a
constant of the composing storefront and not a setting, so one storefront's
database migrates to one schema under any configuration. The composing
storefront also names the family baseline's identifier: compatibility is the
exact set of recorded identifiers, so two storefronts whose prefixes differ
must record different ones for each to refuse the other's database. The
composing storefront declares the chain's floor too: one whose storefront a
release shipped names the IDs that release recorded, and a database recording
every one of them is adopted at the baseline without running it; one with no
earlier history declares ``0.0.0`` and adopts nothing. A later change to the
family's tables is a migration appended to :func:`storefront_migrations`, never
an edit to the baseline.
See openspec/specs/deployment-state/spec.md.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

from core_storefront import migrations as core_migrations
from market_schema_migrations import (
    Chain,
    CheckResult,
    Floor,
    MigrateReport,
    Migration,
    SqliteMigrationConnection,
    check_sqlite_file,
    migrate,
    refusal_message,
)
from market_settlement_runtime import migrations as settlement_migrations

from arkhai_api_selling.contributions import family_table

#: The purchase terms recorded for each thread: quantity and key target. The
#: terms are the vocabulary's shape, the same for every domain, so the table
#: carries no prefix.
TERMS_TABLE = "credit_deal_terms"

#: The ledger of reported usage, under the domain's prefix.
USAGE_LEDGER_TABLE = "usage_ledger"
USAGE_LEDGER_MIGRATION_ID = "20261214_001_usage_ledger"

#: The payment reversals acted on, under the domain's prefix.
PAYMENT_REVERSALS_TABLE = "payment_reversals"
PAYMENT_REVERSALS_MIGRATION_ID = "20261215_001_payment_reversals"

_PREFIXED_TABLES = (
    "settlement_evidence",
    "issuance_progress",
    "issuance_evidence",
    "private_results",
)


def _baseline_ddl(table_prefix: str) -> tuple[str, ...]:
    evidence = family_table(table_prefix, "settlement_evidence")
    progress = family_table(table_prefix, "issuance_progress")
    issuance_evidence = family_table(table_prefix, "issuance_evidence")
    private_results = family_table(table_prefix, "private_results")
    return (
        f"""
        CREATE TABLE {TERMS_TABLE} (
          negotiation_id TEXT PRIMARY KEY,
          quantity INTEGER NOT NULL,
          key_mode TEXT NOT NULL DEFAULT 'new',
          key_id TEXT,
          created_at TEXT NOT NULL DEFAULT (STRFTIME('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """,
        # Each public settlement job is bound to its exact accepted obligation;
        # core's escrows table carries no obligation identity of its own.
        "ALTER TABLE escrows ADD COLUMN obligation_ref TEXT",
        "ALTER TABLE escrows ADD COLUMN obligation_index INTEGER",
        "CREATE UNIQUE INDEX idx_credit_escrows_obligation_ref"
        " ON escrows(obligation_ref) WHERE obligation_ref IS NOT NULL",
        "CREATE INDEX idx_credit_escrows_negotiation_obligation"
        " ON escrows(negotiation_id, obligation_index)",
        f"""
        CREATE TABLE {evidence} (
          negotiation_id TEXT PRIMARY KEY,
          mechanism TEXT NOT NULL,
          agreement_digest TEXT NOT NULL,
          settlement_ref TEXT UNIQUE,
          status TEXT NOT NULL CHECK(status IN ('pending', 'verified', 'failed', 'refunding', 'refunded')),
          evidence TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE {progress} (
          negotiation_id TEXT PRIMARY KEY,
          public_ref TEXT NOT NULL UNIQUE,
          status TEXT NOT NULL CHECK(status IN ('provisioning', 'ready', 'failed')),
          fulfillment_uid TEXT,
          public_result TEXT NOT NULL DEFAULT '{{}}',
          credentials_ref TEXT,
          reason TEXT,
          delivery_started_at TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE {issuance_evidence} (
          evidence_digest TEXT PRIMARY KEY,
          fulfillment_id TEXT NOT NULL UNIQUE,
          signed_evidence TEXT NOT NULL,
          created_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE {private_results} (
          credentials_ref TEXT PRIMARY KEY,
          fulfillment_id TEXT NOT NULL UNIQUE,
          owner_scheme TEXT NOT NULL,
          owner_id TEXT NOT NULL,
          key_id TEXT NOT NULL,
          secret TEXT NOT NULL,
          created_at TEXT NOT NULL
        )
        """,
        f"CREATE INDEX idx_{table_prefix}_private_result_owner"
        f" ON {private_results}(owner_scheme, owner_id, credentials_ref)",
    )


def baseline_tables(table_prefix: str) -> frozenset[str]:
    """The tables the family baseline creates; it also adds the obligation
    columns and indexes to core's ``escrows``."""
    return frozenset(
        {TERMS_TABLE, *(family_table(table_prefix, name) for name in _PREFIXED_TABLES)}
    )


def storefront_baseline(
    table_prefix: str, *, baseline_id: str
) -> Migration[sqlite3.Connection]:
    """The family's tables under ``table_prefix``: accepted purchase terms,
    settlement evidence, issuance progress and evidence, and private results.

    ``baseline_id`` is the storefront's own and permanent once a database
    records it.
    """
    ddl = _baseline_ddl(table_prefix)

    def _create(connection: sqlite3.Connection) -> None:
        for statement in ddl:
            connection.execute(statement)

    return Migration(baseline_id, _create)


def _usage_ledger_ddl(table_prefix: str) -> tuple[str, ...]:
    ledger = family_table(table_prefix, USAGE_LEDGER_TABLE)
    progress = family_table(table_prefix, "issuance_progress")
    return (
        # One entry for each position, or run of missing positions, of the
        # authority's usage reports. Amounts are uint256 decimal text, which
        # SQLite's integers cannot hold.
        f"""
        CREATE TABLE {ledger} (
          position INTEGER PRIMARY KEY,
          last_position INTEGER NOT NULL CHECK(last_position >= position),
          status TEXT NOT NULL CHECK(status IN ('charged', 'refused', 'gap')),
          key_id TEXT,
          request_id TEXT,
          grant_id TEXT,
          charged TEXT NOT NULL,
          derived_charge TEXT,
          provider_loss TEXT,
          reason TEXT,
          report TEXT,
          recorded_at TEXT NOT NULL
        )
        """,
        f"CREATE UNIQUE INDEX idx_{table_prefix}_usage_ledger_request"
        f" ON {ledger}(key_id, request_id) WHERE status = 'charged'",
        # A report names its key, whose deliveries are found by the key their
        # public results carry.
        f"CREATE INDEX idx_{table_prefix}_issuance_progress_key"
        f" ON {progress}(json_extract(public_result, '$.key_id'))",
    )


def _payment_reversals_ddl(table_prefix: str) -> tuple[str, ...]:
    evidence = family_table(table_prefix, "settlement_evidence")
    reversals = family_table(table_prefix, PAYMENT_REVERSALS_TABLE)
    return (
        # When a purchase's reversals were last read at the payment authority,
        # and whether any is still to be read.
        f"ALTER TABLE {evidence} ADD COLUMN reversals_read_at TEXT",
        f"ALTER TABLE {evidence} ADD COLUMN reversals_open INTEGER NOT NULL DEFAULT 1",
        # A refund recorded before this table stands beside its allowance: its
        # reversal is never read, so nothing is cancelled for it.
        f"UPDATE {evidence} SET reversals_open = 0 WHERE status IN ('refunding', 'refunded')",
        # One whole reversal per purchase. ``cancelled`` is uint256 decimal text,
        # and the answer is the authority's signed values and its exact body.
        f"""
        CREATE TABLE {reversals} (
          negotiation_id TEXT PRIMARY KEY,
          reference TEXT NOT NULL,
          observed_at TEXT NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('observed', 'cancelled', 'nothing_issued')),
          cancelled TEXT,
          answer_record TEXT,
          answer_body BLOB,
          resolved_at TEXT,
          CHECK((state = 'cancelled') = (cancelled IS NOT NULL)),
          CHECK((state = 'observed') = (resolved_at IS NULL))
        )
        """,
    )


def storefront_migrations(table_prefix: str) -> tuple[Migration[sqlite3.Connection], ...]:
    """The family's migrations after its baseline, under ``table_prefix``, in the order they apply."""
    return (
        Migration(USAGE_LEDGER_MIGRATION_ID, _executing(_usage_ledger_ddl(table_prefix))),
        Migration(PAYMENT_REVERSALS_MIGRATION_ID, _executing(_payment_reversals_ddl(table_prefix))),
    )


def _executing(statements: tuple[str, ...]) -> Callable[[sqlite3.Connection], None]:
    def _execute(connection: sqlite3.Connection) -> None:
        for statement in statements:
            connection.execute(statement)

    return _execute


def storefront_chain(
    table_prefix: str, *, baseline_id: str, service: str, command: str, floor: Floor
) -> Chain[sqlite3.Connection]:
    """The chain a storefront whose bundle names ``table_prefix`` migrates and
    checks, named for that storefront and its migration command in every refusal.

    ``baseline_id`` identifies the family baseline in this storefront's
    databases; a storefront with another prefix names another, so neither
    reads the other's database as compatible. ``floor`` is the release the
    storefront is supported from. The chain takes constants alone,
    so a migration command builds it without composing the storefront's bundle
    or resolving its settings.
    """
    return Chain(
        service=service,
        command=command,
        baselines=(
            core_migrations.BASELINE,
            settlement_migrations.BASELINE,
            storefront_baseline(table_prefix, baseline_id=baseline_id),
        ),
        migrations=(
            *core_migrations.MIGRATIONS,
            *storefront_migrations(table_prefix),
            *core_migrations.ADMISSION_MIGRATIONS,
        ),
        floor=floor,
    )


def migrate_storefront_database(
    chain: Chain[sqlite3.Connection], db_path: str | Path
) -> MigrateReport:
    """Apply ``chain`` to the database at ``db_path``, creating it if absent.

    Refuses an ahead or unsupported database applying nothing
    (``MigrationRefused``), every database it did not build among them; a
    failing migration leaves the ones before it recorded (``MigrationFailed``).
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        return migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()


class IncompatibleStorefrontDatabase(RuntimeError):
    """The database is not exactly at the chain this image carries."""

    def __init__(self, chain: Chain[sqlite3.Connection], result: CheckResult) -> None:
        super().__init__(
            refusal_message(result, service=chain.service, command=chain.command)
        )
        self.result = result


def check_storefront_database(
    chain: Chain[sqlite3.Connection], db_path: str | Path
) -> CheckResult:
    """The database's state against ``chain``, read without changing it.

    The file is opened read-only, so a missing database is *absent* and is not
    created.
    """
    return check_sqlite_file(chain, db_path)


def require_compatible_storefront_database(
    chain: Chain[sqlite3.Connection], db_path: str | Path
) -> None:
    """Refuse to serve a database not exactly at ``chain``, naming the command."""
    result = check_storefront_database(chain, db_path)
    if not result.compatible:
        raise IncompatibleStorefrontDatabase(chain, result)


__all__ = [
    "PAYMENT_REVERSALS_MIGRATION_ID",
    "PAYMENT_REVERSALS_TABLE",
    "TERMS_TABLE",
    "USAGE_LEDGER_MIGRATION_ID",
    "USAGE_LEDGER_TABLE",
    "IncompatibleStorefrontDatabase",
    "baseline_tables",
    "check_storefront_database",
    "migrate_storefront_database",
    "require_compatible_storefront_database",
    "storefront_baseline",
    "storefront_chain",
    "storefront_migrations",
]
