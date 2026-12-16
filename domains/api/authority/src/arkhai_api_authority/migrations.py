"""The authority's migration chain, composed by each service root.

The chain begins with one baseline per package whose tables the database
holds, each fixed DDL, composed in foreign-key order: the resource pools, the
authority's keys, grants and consumption, and the site ledger it hosts as its
quota ledger. The site ledger's later migrations follow, then its repair of a
bucket's host index, then the authority's own, then the admission core's
replay table, then the rebuild that stores every amount as decimal text, then
the metering tables, then the rebuild making a grant's request charge
optional, then the usage reports' read position, then the settled requests,
then the grants' cancellations. The baselines reproduce the
database the marketplace v0.3.0 release's API-credit service built at startup,
but for that index, which the site ledger's baseline names and that release,
building the ledger from its models, left out; the repair creates it on an
adopted database. Each service root declares its chain's floor: a root whose
service that release shipped names the IDs the release recorded, and a
database recording every one of them is adopted at the baseline without
running it; a root with no earlier history declares ``0.0.0`` and adopts
nothing. A later change to any of these tables is a migration appended to the
chain, never an edit to a baseline.

No migration seeds a row: the profile's pool is configuration, and no schema
constraint requires it, so the service's startup inserts it.
See openspec/specs/deployment-state/spec.md#requirement-service-owned-migration-history.
"""

from __future__ import annotations

from market_authenticated_requests.sqlalchemy_support import SQLALCHEMY_REPLAY_TABLE_MIGRATION
from market_resource_pools.migrations import BASELINE as POOLS_BASELINE
from market_schema_migrations import Chain, Floor, Migration
from market_site.migrations import BASELINE as SITE_BASELINE
from market_site.migrations import CAPACITY_BUCKET_HOST_INDEX
from market_site.migrations import MIGRATIONS as SITE_MIGRATIONS
from sqlalchemy import Connection

_AUTHORITY_BASELINE_DDL = (
    """
    CREATE TABLE api_keys (
        key_id VARCHAR NOT NULL,
        secret_hash VARCHAR NOT NULL,
        owner_scheme VARCHAR,
        owner_id VARCHAR,
        status VARCHAR NOT NULL,
        balance INTEGER NOT NULL,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        PRIMARY KEY (key_id)
    )
    """,
    """
    CREATE TABLE credit_grants (
        id INTEGER NOT NULL,
        key_id VARCHAR NOT NULL,
        fulfillment_id VARCHAR,
        negotiation_id VARCHAR,
        service VARCHAR,
        resource_id VARCHAR,
        key_mode VARCHAR,
        key_target_id VARCHAR,
        owner_scheme VARCHAR,
        owner_id VARCHAR,
        request_digest VARCHAR,
        capacity_reservation_id VARCHAR,
        result_balance INTEGER,
        quantity INTEGER NOT NULL,
        reason VARCHAR NOT NULL,
        granted_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(key_id) REFERENCES api_keys (key_id),
        UNIQUE (fulfillment_id),
        UNIQUE (negotiation_id)
    )
    """,
    "CREATE INDEX ix_credit_grants_key_id ON credit_grants (key_id)",
    """
    CREATE TABLE consumption_events (
        id INTEGER NOT NULL,
        key_id VARCHAR NOT NULL,
        amount INTEGER NOT NULL,
        idempotency_key VARCHAR,
        occurred_at DATETIME NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_consumption_idem UNIQUE (key_id, idempotency_key),
        FOREIGN KEY(key_id) REFERENCES api_keys (key_id)
    )
    """,
    "CREATE INDEX ix_consumption_events_key_id ON consumption_events (key_id)",
)

_GRANT_TERMS_DDL = """
    CREATE TABLE grant_terms (
        grant_id INTEGER NOT NULL,
        accepted_terms TEXT NOT NULL,
        terms_digest VARCHAR NOT NULL,
        request_charge INTEGER NOT NULL,
        PRIMARY KEY (grant_id),
        FOREIGN KEY(grant_id) REFERENCES credit_grants (id)
    )
"""

_ROUTES_DDL = (
    """
    CREATE TABLE route_endpoints (
        route_id VARCHAR NOT NULL,
        base_url VARCHAR NOT NULL,
        PRIMARY KEY (route_id)
    )
    """,
    """
    CREATE TABLE definition_document_imports (
        document_kind VARCHAR NOT NULL,
        digest VARCHAR NOT NULL,
        PRIMARY KEY (document_kind)
    )
    """,
)

_GRANT_ADDRESSES_DDL = """
    CREATE TABLE grant_addresses (
        grant_id INTEGER NOT NULL,
        base_url VARCHAR NOT NULL,
        PRIMARY KEY (grant_id),
        FOREIGN KEY(grant_id) REFERENCES credit_grants (id)
    )
"""


# Each table holding an amount, rebuilt with that column as decimal-digit
# text: its columns as the models declare them, in order, the amounts cast
# from the INTEGER the earlier schema stored. SQLite changes no column's type
# in place, so each table is created under a staging name, filled, and
# renamed over the old one, whose indexes are then recreated. Parents are
# rebuilt before the tables referencing them; foreign keys name tables, which
# the rename restores. The migration runs in the engine's transaction, so a
# failure leaves every table as it was.
_EXACT_AMOUNT_TABLES = (
    (
        "api_keys",
        """
        CREATE TABLE api_keys__exact (
            key_id VARCHAR NOT NULL,
            secret_hash VARCHAR NOT NULL,
            owner_scheme VARCHAR,
            owner_id VARCHAR,
            status VARCHAR NOT NULL,
            balance TEXT NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL,
            PRIMARY KEY (key_id)
        )
        """,
        "key_id, secret_hash, owner_scheme, owner_id, status, CAST(balance AS TEXT), created_at, updated_at",
        (),
    ),
    (
        "credit_grants",
        """
        CREATE TABLE credit_grants__exact (
            id INTEGER NOT NULL,
            key_id VARCHAR NOT NULL,
            fulfillment_id VARCHAR,
            negotiation_id VARCHAR,
            service VARCHAR,
            resource_id VARCHAR,
            key_mode VARCHAR,
            key_target_id VARCHAR,
            owner_scheme VARCHAR,
            owner_id VARCHAR,
            request_digest VARCHAR,
            capacity_reservation_id VARCHAR,
            result_balance TEXT,
            quantity TEXT NOT NULL,
            reason VARCHAR NOT NULL,
            granted_at DATETIME NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(key_id) REFERENCES api_keys (key_id),
            UNIQUE (fulfillment_id),
            UNIQUE (negotiation_id)
        )
        """,
        "id, key_id, fulfillment_id, negotiation_id, service, resource_id, key_mode, key_target_id, "
        "owner_scheme, owner_id, request_digest, capacity_reservation_id, CAST(result_balance AS TEXT), "
        "CAST(quantity AS TEXT), reason, granted_at",
        ("CREATE INDEX ix_credit_grants_key_id ON credit_grants (key_id)",),
    ),
    (
        "consumption_events",
        """
        CREATE TABLE consumption_events__exact (
            id INTEGER NOT NULL,
            key_id VARCHAR NOT NULL,
            amount TEXT NOT NULL,
            idempotency_key VARCHAR,
            occurred_at DATETIME NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT uq_consumption_idem UNIQUE (key_id, idempotency_key),
            FOREIGN KEY(key_id) REFERENCES api_keys (key_id)
        )
        """,
        "id, key_id, CAST(amount AS TEXT), idempotency_key, occurred_at",
        ("CREATE INDEX ix_consumption_events_key_id ON consumption_events (key_id)",),
    ),
    (
        "grant_terms",
        """
        CREATE TABLE grant_terms__exact (
            grant_id INTEGER NOT NULL,
            accepted_terms TEXT NOT NULL,
            terms_digest VARCHAR NOT NULL,
            request_charge TEXT NOT NULL,
            PRIMARY KEY (grant_id),
            FOREIGN KEY(grant_id) REFERENCES credit_grants (id)
        )
        """,
        "grant_id, accepted_terms, terms_digest, CAST(request_charge AS TEXT)",
        (),
    ),
)


# A metering domain's usage holds and usage reports, amounts as decimal text as the
# rebuild before them stores every other amount. An authority whose root
# composes no metering keeps both empty.
_METERING_DDL = (
    """
    CREATE TABLE usage_holds (
        key_id VARCHAR NOT NULL,
        request_id VARCHAR NOT NULL,
        service VARCHAR,
        resource_id VARCHAR,
        bound TEXT NOT NULL,
        amount TEXT NOT NULL,
        deadline_unix INTEGER NOT NULL,
        PRIMARY KEY (key_id, request_id),
        FOREIGN KEY(key_id) REFERENCES api_keys (key_id)
    )
    """,
    """
    CREATE TABLE usage_reports (
        position INTEGER NOT NULL,
        key_id VARCHAR NOT NULL,
        request_id VARCHAR NOT NULL,
        service VARCHAR,
        resource_id VARCHAR,
        usage TEXT NOT NULL,
        charge TEXT NOT NULL,
        debited TEXT NOT NULL,
        evidence TEXT NOT NULL,
        recorded_at_unix INTEGER NOT NULL,
        PRIMARY KEY (position),
        CONSTRAINT uq_usage_report_request UNIQUE (key_id, request_id),
        FOREIGN KEY(key_id) REFERENCES api_keys (key_id)
    )
    """,
)


# ``grant_terms`` with its request charge optional: a grant may pin its
# accepted terms and no per-request charge, as a metering domain's grant does.
# SQLite drops no NOT NULL
# in place, so the table is rebuilt under a staging name and renamed over the
# old one, each row copied unchanged.
_OPTIONAL_REQUEST_CHARGE_DDL = """
    CREATE TABLE grant_terms__optional_charge (
        grant_id INTEGER NOT NULL,
        accepted_terms TEXT NOT NULL,
        terms_digest VARCHAR NOT NULL,
        request_charge TEXT,
        PRIMARY KEY (grant_id),
        FOREIGN KEY(grant_id) REFERENCES credit_grants (id)
    )
"""


# The position the storefront has read the usage reports through, so a report
# past its retention is pruned only once the storefront has read it. No row
# until the storefront first reads, so an authority whose storefront never
# reads prunes none.
_USAGE_REPORT_READS_DDL = """
    CREATE TABLE usage_report_reads (
        reader VARCHAR NOT NULL,
        read_through INTEGER NOT NULL,
        PRIMARY KEY (reader)
    )
"""


# Every settled request's identity, kept after the retention prunes its
# report, so a request is settled once whatever it debited. Filled from the
# reports still held and from the consumption event each settle that debited
# anything recorded under ``settle:<request>``, the record that stood for a
# pruned report before this table.
_SETTLED_REQUESTS_DDL = """
    CREATE TABLE settled_requests (
        key_id VARCHAR NOT NULL,
        request_id VARCHAR NOT NULL,
        PRIMARY KEY (key_id, request_id),
        FOREIGN KEY(key_id) REFERENCES api_keys (key_id)
    )
"""

_SETTLED_REQUESTS_FILL = """
    INSERT INTO settled_requests (key_id, request_id)
    SELECT key_id, request_id FROM usage_reports
    UNION
    SELECT key_id, substr(idempotency_key, length('settle:') + 1) FROM consumption_events
    WHERE substr(idempotency_key, 1, length('settle:')) = 'settle:'
"""

# One cancellation per grant, its amount decimal text as every other amount is.
_GRANT_CANCELLATIONS_DDL = """
    CREATE TABLE grant_cancellations (
        grant_id INTEGER NOT NULL,
        reason VARCHAR NOT NULL,
        reference VARCHAR NOT NULL,
        cancelled TEXT NOT NULL,
        cancelled_at DATETIME NOT NULL,
        PRIMARY KEY (grant_id),
        FOREIGN KEY(grant_id) REFERENCES credit_grants (id)
    )
"""


def _create_authority_baseline(connection: Connection) -> None:
    for statement in _AUTHORITY_BASELINE_DDL:
        connection.exec_driver_sql(statement)


def _create_grant_terms(connection: Connection) -> None:
    """Create ``grant_terms``; a grant without a row reads as unpinned."""
    connection.exec_driver_sql(_GRANT_TERMS_DDL)


def _create_routes(connection: Connection) -> None:
    """Create ``route_endpoints`` and the applied-document digests; a stored
    declaration without an endpoint row stays a declaration and no route."""
    for statement in _ROUTES_DDL:
        connection.exec_driver_sql(statement)


def _create_grant_addresses(connection: Connection) -> None:
    """Create ``grant_addresses``; a grant without a row was issued with no address."""
    connection.exec_driver_sql(_GRANT_ADDRESSES_DDL)


def _create_metering(connection: Connection) -> None:
    """Create ``usage_holds`` and ``usage_reports``, empty; a key with no usage hold holds nothing."""
    for statement in _METERING_DDL:
        connection.exec_driver_sql(statement)


def _make_request_charge_optional(connection: Connection) -> None:
    """Rebuild ``grant_terms`` with ``request_charge`` nullable, every row unchanged."""
    connection.exec_driver_sql(_OPTIONAL_REQUEST_CHARGE_DDL)
    connection.exec_driver_sql(
        "INSERT INTO grant_terms__optional_charge "
        "SELECT grant_id, accepted_terms, terms_digest, request_charge FROM grant_terms"
    )
    connection.exec_driver_sql("DROP TABLE grant_terms")
    connection.exec_driver_sql("ALTER TABLE grant_terms__optional_charge RENAME TO grant_terms")


def _create_usage_report_reads(connection: Connection) -> None:
    """Create ``usage_report_reads``, empty; with no row, no report has been read."""
    connection.exec_driver_sql(_USAGE_REPORT_READS_DDL)


def _create_settled_requests(connection: Connection) -> None:
    """Create ``settled_requests``, holding every request a stored report or settle debit shows settled."""
    connection.exec_driver_sql(_SETTLED_REQUESTS_DDL)
    connection.exec_driver_sql(_SETTLED_REQUESTS_FILL)


def _create_grant_cancellations(connection: Connection) -> None:
    """Create ``grant_cancellations``, empty; a grant without a row was never cancelled."""
    connection.exec_driver_sql(_GRANT_CANCELLATIONS_DDL)


def _store_amounts_exactly(connection: Connection) -> None:
    """Rebuild every amount column as decimal-digit text, each row's value unchanged."""
    for table, create, select, indexes in _EXACT_AMOUNT_TABLES:
        connection.exec_driver_sql(create)
        connection.exec_driver_sql(f"INSERT INTO {table}__exact SELECT {select} FROM {table}")
        connection.exec_driver_sql(f"DROP TABLE {table}")
        connection.exec_driver_sql(f"ALTER TABLE {table}__exact RENAME TO {table}")
        for statement in indexes:
            connection.exec_driver_sql(statement)


AUTHORITY_BASELINE: Migration[Connection] = Migration(
    "v0_3_0_baseline_apicredits_service", _create_authority_baseline
)
"""The authority's keys, credit grants, and consumption events."""

GRANT_TERMS: Migration[Connection] = Migration(
    "20261109_001_grant_terms", _create_grant_terms
)

ROUTES: Migration[Connection] = Migration("20261206_001_routes", _create_routes)

GRANT_ADDRESSES: Migration[Connection] = Migration(
    "20261206_002_grant_addresses", _create_grant_addresses
)

MIGRATIONS: tuple[Migration[Connection], ...] = (GRANT_TERMS, ROUTES, GRANT_ADDRESSES)
"""The authority's own migrations after :data:`AUTHORITY_BASELINE`, in order."""

EXACT_AMOUNTS: Migration[Connection] = Migration(
    "20261213_001_exact_amounts", _store_amounts_exactly
)
"""The rebuild storing every balance, quantity, consumed amount and pinned
charge as decimal text, last in the chain. It is not additive: it runs once,
on a database no other version of the service has open, and fails forward,
with the backup every upgrade takes before it (``migrations.md``, "No two
versions share a database" and "Migrations fail forward", under
``docs/guidance/engineering/``)."""


METERING: Migration[Connection] = Migration("20261214_001_metering", _create_metering)
"""The usage holds and usage reports a metering domain's admission keeps, additive."""

OPTIONAL_REQUEST_CHARGE: Migration[Connection] = Migration(
    "20261214_002_optional_request_charge", _make_request_charge_optional
)
"""``grant_terms`` rebuilt with ``request_charge`` nullable, so a grant pins terms
without a charge; every row is copied unchanged, so every pinned charge stays as
it was. Like the amounts rebuild, it runs on a database no other version of the
service has open."""

USAGE_REPORT_READS: Migration[Connection] = Migration(
    "20261214_003_usage_report_reads", _create_usage_report_reads
)
"""The position the usage reports' reader has read through, additive and empty."""

SETTLED_REQUESTS: Migration[Connection] = Migration(
    "20261214_004_settled_requests", _create_settled_requests
)
"""Every settled request's identity, additive, filled from the reports held and
the settles' consumption events, so a request whose report is pruned stays
settled whatever it debited."""


GRANT_CANCELLATIONS: Migration[Connection] = Migration(
    "20261215_001_grant_cancellations", _create_grant_cancellations
)
"""What each cancelled grant's unused allowance came to, additive and empty."""


def authority_chain(*, service: str, command: str, floor: Floor) -> Chain[Connection]:
    """The chain for one service root; refusals name ``service`` and ``command``.

    ``floor`` is the root's: the release its service is supported from, with
    the IDs that release recorded, or ``Floor("0.0.0")`` for a service no
    release shipped.
    """
    return Chain(
        service=service,
        command=command,
        baselines=(POOLS_BASELINE, AUTHORITY_BASELINE, SITE_BASELINE),
        migrations=(
            *SITE_MIGRATIONS,
            CAPACITY_BUCKET_HOST_INDEX,
            *MIGRATIONS,
            SQLALCHEMY_REPLAY_TABLE_MIGRATION,
            EXACT_AMOUNTS,
            METERING,
            OPTIONAL_REQUEST_CHARGE,
            USAGE_REPORT_READS,
            SETTLED_REQUESTS,
            GRANT_CANCELLATIONS,
        ),
        floor=floor,
    )
