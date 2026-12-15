"""Settings, clients and calls shared by the inference lane's scenarios."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

import httpx
import pytest
from market_identity import IdentityScheme, TrustedIdentitySet, create_signer
from storefront_client import SyncStorefrontClient

from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import (
    BuyerCli,
    _alkahest_addresses_path,
    _toml_quote,
    create_profiled_buyer_cli,
)
from tests.e2e.roles.helpers import compute_deal
from tests.e2e.roles.helpers.domain_deal import assert_market_run_succeeded

#: The second model the lane's routes register, which its meter does not serve.
OTHER_MODEL = "other-instruct"
PROMPT = "hello"
MAX_TOKENS = 8
#: The usage the model stub reports for every answer, which its option's rates charge.
STUB_USAGE = {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17}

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


def chat_body(model: str, *, stream: bool = False) -> bytes:
    return json.dumps({
        "model": model, "stream": stream, "max_tokens": MAX_TOKENS,
        "messages": [{"role": "user", "content": PROMPT}],
    }).encode()


def chat(base_url: str, secret: str, *, model: str) -> httpx.Response:
    """One completion asked of the meter under a key's secret, as a client of the served model asks."""
    with httpx.Client(timeout=15) as client:
        return client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
            content=chat_body(model),
        )


def stub_reply(prompt: str) -> str:
    """The model stub's reply to ``prompt``: a digest of it, so any change shows."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"Stub reply {digest[:8]} {digest[8:16]} {digest[16:24]}."


def assert_answered(response: httpx.Response) -> None:
    assert response.status_code == 200, f"{response.status_code}: {response.text}"
    answer = response.json()
    assert answer["choices"][0]["message"]["content"] == stub_reply(PROMPT)
    assert answer["usage"] == STUB_USAGE


def buy_credits(cli: BuyerCli, *key: str, quantity: int, query: str) -> Any:
    """One `market inference buy` of ``quantity`` credits, into the key its flags name."""
    run = cli.run([
        "inference", "buy",
        "--quantity", str(quantity),
        *key,
        "--resource", query,
        "--max-matches", "5",
        "--max-rounds", "10",
        "--poll-interval", "1.0",
        "--settlement-timeout", "300",
        "--expiration", "3600",
        "--yes",
    ], timeout=320.0)
    assert_market_run_succeeded(run, command=f"market inference buy {' '.join(key)}")
    return run


def derive_lane_listings(inference_storefront_admin) -> None:
    """Step the storefront's chain probe and then a derivation pass, so discovery
    reads the listings derived from the lane's two routes instead of racing the
    derivation's timer."""
    compute_deal.advance_storefront(inference_storefront_admin, "alkahest-chain-probe")
    compute_deal.advance_storefront(inference_storefront_admin, "listing-derivation")
    listings = inference_storefront_admin.list_listings(status="open").listings
    served = sorted(listing.listing_resource.get("served_model_name") for listing in listings)
    assert served == [OTHER_MODEL, lane_setting("INFERENCE.SERVED_MODEL_NAME")], listings
    assert not any("endpoint" in listing.listing_resource for listing in listings)


def lane_registry_pins() -> list[tuple[str, dict[str, Any]]]:
    """The lane's three registries, the two no inference listing is in among them.

    Discovery is authenticated in both directions, so every registry a buyer
    reads is pinned, though the schema filter routes inference discovery to one.
    """
    return [_registry_pin(prefix) for prefix in ("COMPUTE_REGISTRY", "API_CREDITS_REGISTRY", "REGISTRY")]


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
    """A buyer paying from a wallet, pinning all three of the lane's registries."""
    rpc_url = lane_setting("BUYER.CHAIN_RPC_URL")
    if rpc_url.startswith("http://"):
        rpc_url = "ws://" + rpc_url[len("http://"):]
    alkahest_path = _alkahest_addresses_path()
    if not alkahest_path:
        pytest.fail("Could not locate alkahest_anvil_addresses.json")
    pins = lane_registry_pins()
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


@pytest.fixture(scope="module")
def inference_storefront_admin():
    """The inference storefront's administrator, its seller principal, which
    steps its loops and signs its responses."""
    signer = create_signer(IdentityScheme.EIP191, lane_setting("INFERENCE.SELLER_MARKETPLACE_CREDENTIAL"))
    client = SyncStorefrontClient(
        lane_setting("INFERENCE.STOREFRONT_URL"),
        signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(signer.identity,)),
    )
    yield client
    client.close()


@pytest.fixture(scope="module")
def storefront_loops_held(inference_storefront_admin):
    """The inference storefront's lifecycle loops, held for the module, which
    steps each cycle whose effect it reads."""
    with compute_deal.storefront_loops_held(inference_storefront_admin) as held:
        yield held
