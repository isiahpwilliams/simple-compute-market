"""Settings, the buyer and each seller's clients, shared by the inference lane's scenarios."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import ExitStack
from typing import Any

import pytest
from arkhai_api_buying.keys import read_storefront_keys
from arkhai_api_client import SyncAuthorityClient
from arkhai_api_contracts.models import OwnerKey
from arkhai_api_gate.client import SettleResult, TokensClient
from arkhai_api_gate.signing import AuthoritySigning
from arkhai_inference.label import INFERENCE_LABEL
from lane_double_controls import ControlClient
from market_identity import Identity, IdentityScheme, TrustedIdentitySet, create_signer
from storefront_client import SyncStorefrontClient

from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import (
    BuyerCli,
    _alkahest_addresses_path,
    _toml_quote,
    create_profiled_buyer_cli,
)
from tests.e2e.roles.helpers import compute_deal
from tests.e2e.roles.helpers.lane_time import (
    lane_time_settings,
    registry_admins_from,
    storefront_admins_from,
)

log = logging.getLogger(__name__)


def lane_setting(name: str) -> str:
    """One inference lane setting, failing the scenario when it is absent.

    The lane supplies its own configuration, so a missing value is a broken
    lane, not a scenario to skip.
    """
    value = str(settings.get(name, "") or "").strip()
    if not value:
        pytest.fail(f"inference lane setting {name} is not configured")
    return value


def _registry_pin(prefix: str) -> tuple[str, dict[str, Any]]:
    url = lane_setting(f"INFERENCE.{prefix}_URL").rstrip("/")
    return url, {
        "authority": lane_setting(f"INFERENCE.{prefix}_AUTHORITY_ID"),
        "identities": [
            {
                "scheme": lane_setting(f"INFERENCE.{prefix}_SCHEME"),
                "identifier": lane_setting(f"INFERENCE.{prefix}_IDENTIFIER"),
            }
        ],
    }


@pytest.fixture(scope="module")
def inference_buyer_cli(buyer_cli_binary, tmp_path_factory) -> BuyerCli:
    """A buyer pinning all three of the lane's registries.

    Discovery is authenticated in both directions, so every registry the buyer
    reads is pinned, though the schema filter routes inference discovery to one.
    """
    rpc_url = lane_setting("BUYER.CHAIN_RPC_URL")
    if rpc_url.startswith("http://"):
        rpc_url = "ws://" + rpc_url[len("http://"):]
    alkahest_path = _alkahest_addresses_path()
    if not alkahest_path:
        pytest.fail("Could not locate alkahest_anvil_addresses.json")
    pins = [_registry_pin(p) for p in ("COMPUTE_REGISTRY", "API_CREDITS_REGISTRY", "REGISTRY")]
    log.info("[inference_buyer_cli] registries=%s rpc=%s", [url for url, _ in pins], rpc_url)
    yield create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("inference_buyer_cli"),
        domain_identity="inference.v1",
        marketplace_scheme=IdentityScheme.EIP191,
        marketplace_credential=lane_setting("BUYER.MARKETPLACE_CREDENTIAL"),
        registries=[url for url, _ in pins],
        registry_authorities=dict(pins),
        credential_variable="ARKHAI_E2E_BUYER_MARKETPLACE_CREDENTIAL",
        toml_sections=(
            "[wallet]",
            f"address = {_toml_quote(lane_setting('BUYER.WALLET_ADDRESS'))}",
            f"private_key = {_toml_quote(lane_setting('BUYER.PRIVATE_KEY'))}",
            "",
            "[chains.anvil]",
            f"rpc_url = {_toml_quote(rpc_url)}",
            "",
            "[Settlement]",
            "schema_version = 1",
            'priority = ["alkahest.v1"]',
            "",
            "[Settlement.alkahest]",
            "enabled = true",
            f"address_books = {{ anvil = {_toml_quote(alkahest_path)} }}",
            'release_models = ["recipient"]',
            "trusted_oracle_addresses = []",
            "",
        ),
    )


def _storefront_admin(url: str, credential: str) -> SyncStorefrontClient:
    """A storefront's administrator over its own principal: its seller, its
    administrator, and what its responses are signed by."""
    signer = create_signer(IdentityScheme.EIP191, credential)
    return SyncStorefrontClient(
        url,
        signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(signer.identity,)),
    )


@pytest.fixture(scope="module")
def inference_storefront_admin():
    """The first seller's storefront administrator, which steps its loops."""
    client = _storefront_admin(
        lane_setting("INFERENCE.STOREFRONT_URL"), lane_setting("INFERENCE.SELLER_MARKETPLACE_CREDENTIAL"),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def second_inference_storefront_admin():
    """The second seller's storefront administrator, which steps its loops."""
    client = _storefront_admin(
        lane_setting("INFERENCE_SECOND.STOREFRONT_URL"),
        lane_setting("INFERENCE_SECOND.SELLER_MARKETPLACE_CREDENTIAL"),
    )
    yield client
    client.close()


def _buyer_keys(url: str, seller_credential: str) -> Callable[[], dict[str, OwnerKey]]:
    """The buyer's keys at one storefront, by key id: each call is one read of its
    key route, signed as the lane's buyer."""
    signer = create_signer(IdentityScheme.EIP191, lane_setting("BUYER.MARKETPLACE_CREDENTIAL"))
    publishers = TrustedIdentitySet(
        identities=(create_signer(IdentityScheme.EIP191, seller_credential).identity,),
    )

    def read() -> dict[str, OwnerKey]:
        answer = asyncio.run(read_storefront_keys(url, signer=signer, publishers=publishers))
        return {key.key_id: key for key in answer.keys}

    return read


@pytest.fixture(scope="module")
def inference_buyer_keys() -> Callable[[], dict[str, OwnerKey]]:
    """The buyer's keys at the first seller's storefront."""
    return _buyer_keys(
        lane_setting("INFERENCE.STOREFRONT_URL"), lane_setting("INFERENCE.SELLER_MARKETPLACE_CREDENTIAL"),
    )


@pytest.fixture(scope="module")
def second_inference_buyer_keys() -> Callable[[], dict[str, OwnerKey]]:
    """The buyer's keys at the second seller's storefront."""
    return _buyer_keys(
        lane_setting("INFERENCE_SECOND.STOREFRONT_URL"),
        lane_setting("INFERENCE_SECOND.SELLER_MARKETPLACE_CREDENTIAL"),
    )


@pytest.fixture(scope="module")
def model_stub():
    """The lane's model stub: its journal of what reached it, and its rules."""
    client = ControlClient(
        lane_setting("INFERENCE.STUB_URL"), token=lane_setting("INFERENCE.STUB_CONTROL_TOKEN"),
    )
    yield client
    client.close()


def _inference_authority() -> TrustedIdentitySet:
    """The principal the inference service signs its answers as."""
    return TrustedIdentitySet(identities=(
        Identity(
            scheme=IdentityScheme.ED25519,
            identifier=lane_setting("INFERENCE.SERVICE_AUTHORITY_IDENTIFIER"),
        ),
    ))


@pytest.fixture(scope="module")
def inference_usage_operator():
    """The authority's usage reports, read as its operator.

    A read as the storefront would acknowledge, on its behalf, the reports
    before it; the operator's acknowledges none."""
    client = SyncAuthorityClient(
        lane_setting("INFERENCE.SERVICE_URL"),
        label=INFERENCE_LABEL,
        signer=create_signer(IdentityScheme.EIP191, lane_setting("INFERENCE.SERVICE_ADMIN_CREDENTIAL")),
        caller_role="admin",
        expected_authorities=_inference_authority(),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def inference_meter_settle() -> Callable[..., SettleResult]:
    """One settle at the authority, sent as the metering service sends its own:
    by the gate's client, signed as the authority's ``service`` principal."""
    client = TokensClient(
        service_url=lane_setting("INFERENCE.SERVICE_URL"),
        signing=AuthoritySigning(
            signer=create_signer(
                IdentityScheme.ED25519, lane_setting("INFERENCE.METER_MARKETPLACE_CREDENTIAL"),
            ),
            expected_authorities=_inference_authority(),
            authority_label="inference-service",
        ),
    )

    def settle(**settlement: Any) -> SettleResult:
        return asyncio.run(client.settle(**settlement))

    return settle


# Module holds of the lane's shared services, each over one of
# `helpers/compute_deal.py`'s hold helpers, which state the module-hold rule. A
# module takes both with `pytest.mark.usefixtures`, listed first, so they are
# released after its other cleanup.


@pytest.fixture(scope="module")
def storefront_loops_held():
    """The lifecycle loops of every storefront the run's ``lane_time`` section
    names, held for the module: in the lane both sellers', whichever of them the
    module deals with. Released in the reverse order.

    A storefront probes its chains, derives its listings and reads its
    authority's usage reports on timers. Held, each happens only when a stage
    steps it.
    """
    with ExitStack() as stack:
        yield [
            stack.enter_context(compute_deal.storefront_loops_held(storefront.client))
            for storefront in storefront_admins_from(lane_time_settings(settings))
        ]


@pytest.fixture(scope="module")
def registry_loops_held():
    """The lifecycle loops of every registry the lane runs, held for the module:
    each registry the run's ``lane_time`` section names, since lane time moves
    every registry's clock. Released in the reverse order."""
    with ExitStack() as stack:
        yield [
            stack.enter_context(compute_deal.registry_loops_held(registry))
            for registry in registry_admins_from(lane_time_settings(settings))
        ]
