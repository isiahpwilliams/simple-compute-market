"""The VM plugin's commands act as the profile core's shared cases require.

``market negotiate`` runs whole: its configuration is a real file, and its registry
and storefront are core's loopback double, so nothing inside the plugin is
replaced. The storefront counters the opening and answers nothing after, which
leaves the run open for ``--from`` to resume.
"""

from __future__ import annotations

import pytest
from arkhai_vms_buyer.cli import app
from core_buyer.fixtures.loopback_market import (
    NEGOTIATION_ID,
    LoopbackMarket,
    configure,
    countering_storefront,
    run_command,
    serving,
)
from core_buyer.profile_conformance import (
    ProfileConformanceCase,
    assert_credential_absent,
    assert_fresh_signs_as_selected,
    assert_mismatched_profile_refused,
    assert_missing_profile_refused,
    assert_recovery_signs_as_recorded,
)
from market_core.schemas import derive_settlement_option_id
from market_identity import Ed25519Signer

# Deterministic development keys for this test only; never used on any network.
_REGISTRY = Ed25519Signer(b"\x05" * 32)
_SELLER = Ed25519Signer(b"\x07" * 32)
_DISPUTE = {
    "interface": "arkhai.mediation.v1",
    "origin": "https://dispute.example",
    "account": "33333333-3333-4333-8333-333333333333",
    "record_key": "example-record-key",
    "params": {},
}
_OPTION = {
    "price": {"asset": "USD", "rates": [{"field": "amount", "per": "hour", "value": "100"}]},
    "settlement": {"schema": "arkhai.payments.v1", "payee_account": "22222222-2222-4222-8222-222222222222"},
    "lifecycle": {
        "adjudication": {
            "version": 1, "dispute": _DISPUTE, "dispute_window_seconds": 120, "case_hold_max_seconds": None,
        },
        "delivery_deadline_seconds": 60,
    },
}
_LISTING = {
    "listing_id": "vm-1",
    "status": "open",
    "settlement_options": [{"option_id": derive_settlement_option_id(**_OPTION), **_OPTION}],
}
_CONFIG = f"""
[Settlement]
schema_version = 1
priority = ["arkhai.payments.v1"]

[Settlement.arkhai_payments]
enabled = true

[vms]
payer_account = "11111111-1111-4111-8111-111111111111"

[[Dispute]]
interface = "{_DISPUTE['interface']}"
origin = "{_DISPUTE['origin']}"
account = "{_DISPUTE['account']}"
record_key = "{_DISPUTE['record_key']}"
params = {{}}

[Dispute.advertisement]
mechanisms = ["arkhai.payments.v1"]
minimum_dispute_window_seconds = 60
"""


@pytest.fixture
def market():
    with serving(LoopbackMarket(
        registry=_REGISTRY, seller=_SELLER, listing=_LISTING, storefront=countering_storefront(_SELLER),
    )) as market:
        yield market


@pytest.fixture
def case(market):
    def negotiate(prepared, *arguments):
        configure(prepared, market.registry_toml() + _CONFIG)
        return run_command(app, ["negotiate", "--yes", *arguments], market=market, prepared=prepared)

    return ProfileConformanceCase(
        plugin="arkhai-vms-buyer",
        begin=lambda prepared: negotiate(
            prepared,
            "--listing-id", "vm-1", "--duration-hours", "1",
            # A placeholder key, never a credential.
            "--ssh-public-key", "ssh-ed25519 AAAAPLACEHOLDER",
        ),
        resume=lambda prepared, run_id: negotiate(prepared, "--from", run_id),
    )


@pytest.fixture
def buyer(tmp_path):
    directory = tmp_path / "buyer"
    directory.mkdir()
    return directory


@pytest.mark.parametrize("check", [
    assert_fresh_signs_as_selected,
    assert_recovery_signs_as_recorded,
    assert_missing_profile_refused,
    assert_mismatched_profile_refused,
    assert_credential_absent,
])
def test_the_plugin_acts_as_the_profile_it_should(check, case, buyer):
    check(case, buyer)


def test_a_resumed_run_sends_its_seller_the_next_round(case, market, buyer):
    assert_recovery_signs_as_recorded(case, buyer)
    assert market.requests[-1][:2] == ("POST", f"/api/v1/negotiate/{NEGOTIATION_ID}")
