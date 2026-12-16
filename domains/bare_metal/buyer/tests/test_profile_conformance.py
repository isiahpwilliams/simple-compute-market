"""The bare-metal plugin's commands act as the profile core's shared cases require.

``buy`` makes a purchase and ``access`` recovers it, each run whole: the command
module resolves its own signer, through its ``fresh_identity`` and
``recovery_identity`` factories, and reads the listing through its own registry
client. Configuration is a real file, and the registry and storefront are core's
loopback double, the storefront answering as the run-log recovery tests' seller does.
The one factory replaced is ``payment_approval``: it runs the payments kit's real
approval over that kit's in-memory client, so no payments service is contacted.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_bare_metal_buyer import cli
from core_buyer.fixtures.loopback_market import (
    REGISTRY_AUTHORITY,
    LoopbackMarket,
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
from market_arkhai_payments import PaymentApproval
from market_arkhai_payments.fixtures.payments_client import FakePaymentsClient
from test_run_log_recovery import (
    _LISTING_ID,
    _NEGOTIATION_ID,
    _OPTION,
    _PAYMENTS_SERVICE,
    _REGISTRY,
    _SELLER,
    _config_file,
    _Seller,
)

_LISTING = {
    "listing_id": _LISTING_ID,
    "status": "open",
    "settlement_options": [_OPTION.model_dump(mode="json")],
}


def _storefront(method, path, body):
    try:
        return _Seller().route(method, path, body)
    except LookupError:
        return None


def _payment_approval(config, *, terms_policy=None):
    return PaymentApproval(
        config.arkhai_payments, config.payer_account,
        client_for_owner=FakePaymentsClient(signer=_PAYMENTS_SERVICE), terms_policy=terms_policy,
    )


@pytest.fixture
def market():
    with serving(LoopbackMarket(
        registry=_REGISTRY, seller=_SELLER, listing=_LISTING, storefront=_storefront,
    )) as market:
        yield market


@pytest.fixture
def case(market, monkeypatch):
    monkeypatch.setattr(cli, "payment_approval", _payment_approval)

    def command(prepared, *arguments):
        configuration = Path(prepared.environ["HOME"]) / "bare-metal-buyer.toml"
        if not configuration.exists():
            _config_file(configuration, registry_url=market.url, registry_authority=REGISTRY_AUTHORITY)
        return run_command(
            cli.bare_metal_app, [*arguments, "--config", str(configuration)], market=market, prepared=prepared,
        )

    return ProfileConformanceCase(
        plugin="arkhai-bare-metal-buyer",
        begin=lambda prepared: command(
            prepared, "buy", _LISTING_ID, "--option-id", _OPTION.option_id,
            # A placeholder key, never a credential.
            "--ssh-public-key", "ssh-ed25519 AAAAPLACEHOLDER", "--duration-seconds", "3600",
        ),
        resume=lambda prepared, run_id: command(prepared, "access", "--run-id", run_id),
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


def test_a_recovered_deal_asks_its_seller_for_access(case, market, buyer):
    assert_recovery_signs_as_recorded(case, buyer)
    assert market.requests[-1][:2] == ("GET", f"/api/v1/fulfillments/{_NEGOTIATION_ID}/access")
