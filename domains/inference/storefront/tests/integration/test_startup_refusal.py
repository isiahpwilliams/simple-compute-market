"""A configuration the storefront cannot honour fails startup, naming the problem."""

from __future__ import annotations

import pytest

from inference_storefront import container
from inference_storefront.retired_settings import RETIRED_SETTINGS_HEADING
from inference_storefront.startup_refusal import (
    AUTHORITY_HEADING,
    CREDITS_HEADING,
    MECHANISM_HEADING,
    StorefrontStartupError,
)
from tests.cards import payment_clause
from tests.integration.conftest import (
    ADMIN_SIGNER,
    AUTHORITY_SIGNER,
    SITE,
    AUTHORITY_URL,
    app,
    offer,
    payments_settlement,
    replaced,
    running,
    settlement,
)


async def _refused(storefront, error: type[Exception] = StorefrontStartupError) -> str:
    served = app()
    with pytest.raises(error) as refused:
        async with served.router.lifespan_context(served):
            pass
    # Refused before the storefront opened its database.
    assert container._sqlite_client is None
    assert not storefront.exists()
    return str(refused.value)


async def test_a_mechanism_the_storefront_does_not_compose_fails_startup_naming_it(storefront):
    with replaced(settlement=settlement("alkahest.v1", "contact")):
        refusal = await _refused(storefront)

    assert MECHANISM_HEADING in refusal
    assert "names 'contact'" in refusal
    assert "settles only through alkahest.v1, arkhai.payments.v1" in refusal


async def test_arkhai_payments_starts_beside_alkahest(storefront, quota_site, monkeypatch):
    with replaced(settlement=payments_settlement()):
        async with running(monkeypatch) as clients:
            status = await clients.admin.get_system_status()

    assert {item["mechanism"] for item in status.settlement if item["enabled"]} == {
        "alkahest.v1", "arkhai.payments.v1",
    }


@pytest.mark.parametrize("stated_in", ["offer", "defaults"])
@pytest.mark.parametrize(
    "clause,term",
    [
        (payment_clause(recurring={"period": "P30D", "reserve_ahead_seconds": 1_800}), "recurring"),
        (
            payment_clause(
                mechanism_input={**payment_clause()["mechanism_input"], "period": "P30D"}
            ),
            "mechanism_input.period",
        ),
    ],
    ids=["recurring", "period"],
)
async def test_a_payment_clause_billing_by_the_period_fails_startup_naming_the_term(
    storefront, clause, term, stated_in
):
    stated = (
        {"offers": [offer(settlement_clauses=[clause])]}
        if stated_in == "offer"
        else {"pricing": {"settlements": [clause]}}
    )
    with replaced(settlement=payments_settlement(), **stated):
        refusal = await _refused(storefront, ValueError)

    assert f"inference payment clause states {term}: a payment is a once-only purchase" in refusal


async def test_a_storefront_without_its_signing_credential_fails_startup(storefront, monkeypatch):
    monkeypatch.delenv("ARKHAI_IDENTITY_CREDENTIAL")

    refusal = await _refused(storefront)

    assert AUTHORITY_HEADING in refusal
    assert "ARKHAI_IDENTITY_CREDENTIAL" in refusal


async def test_a_storefront_without_the_authority_trust_set_fails_startup(storefront):
    with replaced(credits={"service_url": AUTHORITY_URL}):
        refusal = await _refused(storefront)

    assert AUTHORITY_HEADING in refusal
    assert "[credits.expected_authorities]" in refusal


async def test_every_problem_is_reported_together(storefront, monkeypatch):
    monkeypatch.delenv("ARKHAI_IDENTITY_CREDENTIAL")
    with replaced(settlement=settlement("alkahest.v1", "contact")):
        refusal = await _refused(storefront)

    assert MECHANISM_HEADING in refusal
    assert AUTHORITY_HEADING in refusal


async def test_an_unset_authority_url_fails_startup(storefront):
    # The signer, trust set, and capacity are all valid; only the URL is empty.
    with replaced(
        credits={
            "service_url": "",
            "expected_authorities": {
                "identities": [AUTHORITY_SIGNER.identity.model_dump(mode="json")]
            },
        }
    ):
        refusal = await _refused(storefront)

    assert refusal == f"{CREDITS_HEADING}: [credits].service_url is not configured"


@pytest.mark.parametrize(
    "key,value",
    [
        ("fail_on_unreachable", True),
        ("fail_on_unreachable", False),
        ("preflight_timeout", 30),
    ],
)
async def test_a_removed_preflight_setting_fails_startup_naming_it(storefront, key, value):
    with replaced(
        credits={
            "service_url": AUTHORITY_URL,
            key: value,
            "expected_authorities": {
                "identities": [AUTHORITY_SIGNER.identity.model_dump(mode="json")]
            },
        }
    ):
        refusal = await _refused(storefront)

    assert refusal.startswith(f"{RETIRED_SETTINGS_HEADING}: credits.{key} was removed: ")
    assert "starts without waiting for its inference authority" in refusal


@pytest.mark.parametrize(
    "roots,key",
    [
        ({"seed": {"resource_id": "svc-quota", "token": "0x" + "01" * 20}}, "seed"),
        (
            {
                "capacity": {
                    "placement": "fill_first",
                    "seed_site": SITE,
                    "sites": {
                        SITE: {
                            "url": "http://quota-site.invalid:8086",
                            "expected_authorities": {
                                "identities": [ADMIN_SIGNER.identity.model_dump(mode="json")]
                            },
                        }
                    },
                }
            },
            "capacity.seed_site",
        ),
    ],
)
async def test_a_listing_seed_fails_startup_naming_the_offers_and_the_route_definitions(
    storefront, roots, key
):
    with replaced(**roots):
        refusal = await _refused(storefront)

    assert refusal.startswith(f"{RETIRED_SETTINGS_HEADING}: {key} was removed: ")
    assert "[[offers]]" in refusal
    assert "route-definitions document" in refusal
