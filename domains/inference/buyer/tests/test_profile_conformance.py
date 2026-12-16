"""The inference plugin's commands act as the profile core's shared cases require.

``market inference negotiate`` runs whole: its configuration is a real file, and its
registry and storefront are core's loopback double, so nothing inside the plugin is
replaced. The storefront counters the opening and answers nothing after, which
leaves the run open for ``--from`` to resume. That resume signs a read of the run's
publisher at the registry, then refuses the run, so no request reaches its seller: both
recovery cases are expected failures at that check alone, having required the read to be
signed as the run's principal, and the resumed run the credential case reads is a
refusal. No round of a negotiation reaches a chain, so the one the configuration names
is never contacted.
"""

from __future__ import annotations

import pytest
from arkhai_inference_buyer.cli import app
from core_buyer.fixtures.loopback_market import (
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
    assert_recovery_signs_as_retained,
)
from market_core.schemas import derive_settlement_option_id
from market_identity import Ed25519Signer

# Deterministic development keys for this test only; never used on any network.
_REGISTRY = Ed25519Signer(b"\x05" * 32)
_SELLER = Ed25519Signer(b"\x07" * 32)
_TOKEN = "0x" + "ab" * 20
_OPTION = {
    "price": {"asset": _TOKEN, "rates": [{"field": "amount", "per": "token", "value": "1"}]},
    "settlement": {
        "schema": "alkahest.v1",
        "accepted_escrow": {
            "chain_name": "anvil",
            "escrow_address": "0x" + "cd" * 20,
            "literal_fields": {"token": _TOKEN},
            "rates": [{"field": "amount", "per": "token", "value": "1"}],
            "demand": {
                "chain_name": "anvil",
                "arbiter": "0x" + "ef" * 20,
                "demand_data": {"recipient": "0x" + "33" * 20},
            },
        },
    },
}
_LISTING = {
    "listing_id": "inference-1",
    "status": "open",
    "settlement_options": [{"option_id": derive_settlement_option_id(**_OPTION), **_OPTION}],
}
_CONFIG = """
[Settlement]
schema_version = 1
priority = ["alkahest.v1"]

[Settlement.alkahest]
enabled = true

[chains.anvil]
rpc_url = "http://127.0.0.1:9"
chain_id = 31337

[wallet]
address = "0x1111111111111111111111111111111111111111"
"""

# Matched to the cases' last check, so that a resume signed as anyone else still fails.
_STOPS_AT_THE_REGISTRY = pytest.mark.xfail(
    strict=True,
    raises=pytest.RaisesExc(AssertionError, match="no request reached the seller"),
    reason=(
        "negotiate --from refuses an open Alkahest run, which records an escrow proposal and no "
        "settlement selection, once it has read the run's publisher"
    ),
)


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
        return run_command(app, ["inference", "negotiate", "--yes", *arguments], market=market, prepared=prepared)

    return ProfileConformanceCase(
        plugin="arkhai-inference-buyer",
        begin=lambda prepared: negotiate(prepared, "--listing-id", "inference-1", "--quantity", "4"),
        resume=lambda prepared, run_id: negotiate(prepared, "--from", run_id),
    )


@pytest.fixture
def buyer(tmp_path):
    directory = tmp_path / "buyer"
    directory.mkdir()
    return directory


@pytest.mark.parametrize("check", [
    assert_fresh_signs_as_selected,
    pytest.param(assert_recovery_signs_as_recorded, marks=_STOPS_AT_THE_REGISTRY),
    pytest.param(assert_recovery_signs_as_retained, marks=_STOPS_AT_THE_REGISTRY),
    assert_missing_profile_refused,
    assert_mismatched_profile_refused,
    assert_credential_absent,
])
def test_the_plugin_acts_as_the_profile_it_should(check, case, buyer):
    check(case, buyer)
