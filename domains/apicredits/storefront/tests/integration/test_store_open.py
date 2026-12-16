"""What starting the API-credit storefront changes, and what it refuses to start under.

The real app and lifespan compose the storefront from configuration over a
database its chain migrated, with the seams ``test_alkahest_release_conditions``
supplies for what lies beyond the storefront: the database client and every
store the service composition opens. That fixture replaces the startup tasks,
which preflight the credits service and start the timer loops, so a store only
a loop's step opens is not exercised here. The database's tables, columns,
indexes, and triggers are the same before and after. Over a database the chain
has not migrated, the same startup refuses before opening it, and so it does
under a payment clause billed by the period.

Every key, address, and principal here is a deterministic development value,
never used on a public network.
"""

from __future__ import annotations

import sqlite3

import pytest
from market_schema_migrations import schema_snapshot

from arkhai_api_selling.migrations import (
    IncompatibleStorefrontDatabase,
    migrate_storefront_database,
)

from apicredits_storefront.migrate import CHAIN
from tests.integration.test_alkahest_release_conditions import (  # noqa: F401  (fixture)
    _app,
    _offer,
    _replaced,
    _settlement,
    _started,
    storefront,
)


def _snapshot(path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return schema_snapshot(connection)
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_starting_the_storefront_and_opening_its_stores_changes_no_schema(storefront):
    migrate_storefront_database(CHAIN, storefront)
    migrated = _snapshot(storefront)

    async with _started(_settlement()) as (_listings, public, _admin):
        health = await public.get_health()

    assert health.checks["database"] == "ok"
    assert _snapshot(storefront) == migrated


@pytest.mark.asyncio
async def test_the_storefront_refuses_to_start_on_a_database_it_has_not_migrated(storefront):
    """Startup checks the database before anything opens it: with none migrated
    it refuses, naming the migration command, and creates no file."""
    app = _app()

    with _replaced(settlement=_settlement()):
        with pytest.raises(IncompatibleStorefrontDatabase) as refused:
            async with app.router.lifespan_context(app):
                pass

    assert "`apicredits-storefront-migrate`" in str(refused.value)
    assert not storefront.exists()


PAYMENT_CLAUSE = {
    "mechanism": "arkhai.payments.v1", "asset": "USD/2", "rate": "100", "per": "credit",
    # A placeholder account, opened at no payments service.
    "mechanism_input": {"payee_account": "22222222-2222-4222-8222-222222222222", "asset": "USD/2",
                        "window": "P7D", "dispute_window_seconds": 1_296_000},
}
PERIODIC_CLAUSES = {
    "recurring": {**PAYMENT_CLAUSE, "recurring": {"period": "PT1H", "reserve_ahead_seconds": 3600}},
    "mechanism_input.period": {
        **PAYMENT_CLAUSE, "mechanism_input": {**PAYMENT_CLAUSE["mechanism_input"], "period": "PT1H"},
    },
}


def _configured(where: str, clause: dict) -> dict:
    """``clause`` as one offer's own, or as the default an offer stating none publishes under."""
    if where == "offer":
        return {"offers": [_offer(settlement_clauses=[clause])]}
    return {"offers": [_offer(minimum=1)], "pricing": {"settlements": [clause]}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("term", "where"),
    [("recurring", "offer"), ("mechanism_input.period", "offer"), ("recurring", "default")],
)
async def test_a_payment_clause_billed_by_the_period_refuses_startup_naming_the_term(storefront, term, where):
    """Refused before the storefront opens its database, so no request is ever served."""
    app = _app()
    with _replaced(settlement=_settlement(), **_configured(where, PERIODIC_CLAUSES[term])):
        with pytest.raises(ValueError, match=f"payment clause states {term}: "):
            async with app.router.lifespan_context(app):
                pass

    assert not storefront.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("where", ["offer", "default"])
async def test_a_once_only_payment_clause_starts(storefront, where):
    """What the refusals above stop, with the periodic term alone taken away."""
    with _replaced(**_configured(where, PAYMENT_CLAUSE)):
        async with _started(_settlement()) as (_listings, public, _admin):
            health = await public.get_health()

    assert health.checks["database"] == "ok"
