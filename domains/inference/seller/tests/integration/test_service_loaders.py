"""Each service's own loader reads the files a seller's stack gives it.

A service resolves its configuration as it is imported, so each is loaded in a
process of its own, given the variables the packaged Compose file sets. A path
a container would mount is put under a directory of the test's, and a setting
naming one is read as naming it there.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml
from arkhai_inference_seller.layout import SellerDirectory
from arkhai_inference_seller.stack import render_stack
from documents import DOCUMENT, REGISTRY_KEY, TOKEN, named
from sellers import ACCOUNT, REGISTRY_TOKEN, seller, signers

NAME = "qwen2.5-7b-instruct"
WITHDRAWN = "withdrawn-model"


@dataclass(frozen=True)
class Container:
    """What the packaged Compose file gives one service: its variables, and its files under ``root``."""

    root: Path
    environment: dict[str, str]

    def load(self, program: str) -> subprocess.CompletedProcess[str]:
        """Run ``program`` as the service's process, with no variable of this one."""
        return subprocess.run(
            [sys.executable, "-c", program],
            cwd=self.root,
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def read(self, program: str) -> dict:
        loaded = self.load(program)
        assert loaded.returncode == 0, loaded.stderr
        return json.loads(loaded.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def directory(tmp_path_factory) -> SellerDirectory:
    """A rendered stack of one model on sale and one withdrawn."""
    document = DOCUMENT + named(WITHDRAWN) + "enabled = false\n"
    made = seller(tmp_path_factory.mktemp("sellers") / "seller", document)
    render_stack(made)
    return made


def _container(directory: SellerDirectory, service: str, root: Path) -> Container:
    """``service``'s files where its container has them, below ``root``, each container path it reads by name rewritten."""
    stated = yaml.safe_load(directory.compose.read_text())["services"][service]
    files = dict(volume.split(":")[:2] for volume in stated["volumes"] if volume.startswith("./"))
    for source, target in files.items():
        text = (directory.root / source).read_text(encoding="utf-8")
        for path in files.values():
            text = text.replace(json.dumps(path), json.dumps(f"{root}{path}"))
        placed = Path(f"{root}{target}")
        placed.parent.mkdir(parents=True, exist_ok=True)
        placed.write_text(text, encoding="utf-8")
    environment = {
        name: f"{root}{value}" if value.startswith("/") else value for name, value in stated["environment"].items()
    }
    for file in stated.get("env_file", []):
        environment |= dict(
            line.split("=", 1) for line in (directory.root / file).read_text().splitlines() if line
        )
    return Container(root, environment)


AUTHORITY = """
import json
from arkhai_api_authority.routes import parse_route_definitions
from inference_service.config import CAPACITY_PROFILE, settings
from inference_service.identity import require_signer, signed_authentication_enabled, trust

assert signed_authentication_enabled()
routes, problems = parse_route_definitions(settings.resolved_route_definitions_path.read_text(encoding="utf-8"))
print(json.dumps({
    "signs_as": require_signer().identity.identifier,
    "trusts": {role: [identity.identifier for identity in trust(role).identities] for role in ("seller", "service")},
    "problems": [str(problem) for problem in problems],
    "routes": {
        route.route_id: [
            route.enabled,
            int(route.capacity.units),
            route.endpoint.base_url,
            CAPACITY_PROFILE.route_resource.model_validate(route.resource, strict=True).service_identity,
        ]
        for route in routes
    },
}))
"""


def test_the_authority_reads_its_profile_its_key_and_every_route(directory, tmp_path):
    authority, meter, storefront = (identity.identifier for identity in signers(directory))

    read = _container(directory, "inference-service", tmp_path).read(AUTHORITY)

    assert read == {
        "signs_as": authority,
        "trusts": {"seller": [storefront], "service": [meter]},
        "problems": [],
        "routes": {
            NAME: [True, 5_000_000_000, "https://api.seller.example/v1", NAME],
            WITHDRAWN: [False, 5_000_000_000, "https://api.seller.example/v1", WITHDRAWN],
        },
    }


METER = """
import json
from inference_meter_service.config import load_settings, read_secret_file
from market_identity import create_signer

settings = load_settings()
authority = settings.authority
credential = read_secret_file(authority.identity_credential_file, "authority.identity_credential_file")
print(json.dumps({
    "signs_as": create_signer(authority.identity_scheme, credential).identity.identifier,
    "authority": [authority.service_url, [principal["identifier"] for principal in authority.principals]],
    "market": [settings.market.storefront_url, settings.market.registry_url],
    "routes": [[route.route_id, route.upstream_base_url, route.continuous_usage] for route in settings.routes],
}))
"""


def test_the_meter_reads_its_authority_its_key_its_routes_and_where_credit_is_sold(directory, tmp_path):
    authority, meter, _ = (identity.identifier for identity in signers(directory))

    read = _container(directory, "inference-meter", tmp_path).read(METER)

    assert read == {
        "signs_as": meter,
        "authority": ["http://inference-service:8086", [authority]],
        "market": ["https://market.seller.example", "https://registry.example"],
        "routes": [[NAME, "http://vllm:8000/v1", True], [WITHDRAWN, "http://vllm:8000/v1", True]],
    }


STOREFRONT = """
import json
from inference_storefront.container import SELLING_CONTRIBUTIONS
from inference_storefront.settlement_composition import (
    build_storefront_settlement_registry,
    validate_mechanism_configuration,
)
from inference_storefront.startup_refusal import require_startable_storefront
from inference_storefront.utils import config
from arkhai_api_selling.offers import read_offers
from market_settlement_runtime import compile_settlement_publication_clause

require_startable_storefront()
validate_mechanism_configuration()
registry = build_storefront_settlement_registry()
settlement = registry.resolve(config.settlement_config_mapping(), role="seller")
offers = read_offers(config.offers_settings(), SELLING_CONTRIBUTIONS.route_publication)
assert not offers.problems, offers.problems
clauses = {
    name: [
        compile_settlement_publication_clause(clause, registry=registry, config=settlement, role="seller")
        for clause in offer.settlement_clauses
    ]
    for name, offer in offers.by_identity.items()
}
print(json.dumps({
    "signs_as": config.resolve_identity_signer().identity.identifier,
    "administrators": [identity.identifier for identity in config.resolve_admin_identities().identities],
    "sells_for": [config.credits_service_url(),
                  [identity.identifier for identity in config.credits_expected_authorities().identities]],
    "sites": {name: [site.url, [identity.identifier for identity in site.expected_authorities.identities]]
              for name, site in config.capacity_sites()[0].items()},
    "registries": {url: [trust.authority, [identity.identifier for identity in trust.principals.identities]]
                   for url, trust in config.resolve_registry_authorities().items()},
    "registry_tokens": dict(config.system_settings().registry_auth),
    "wallet": config.seller_wallet_address().lower(),
    "chains": {name: [chain.rpc_url, chain.chain_id] for name, chain in config.CHAINS.items()},
    "address": config.BASE_URL_OVERRIDE,
    "database": config.settings.get("db_path"),
    "port": config.settings.get("port"),
    "offers": {name: [[clause.mechanism, clause.asset, clause.rate, clause.per,
                       {rate.per: rate.value for rate in clause.usage}] for clause in stated]
               for name, stated in clauses.items()},
}))
"""


def test_the_storefront_starts_from_its_document_and_overlay_and_reads_every_offer(directory, tmp_path):
    authority, _, storefront = (identity.identifier for identity in signers(directory))

    read = _container(directory, "inference-storefront", tmp_path).read(STOREFRONT)

    usage = {
        "million_prompt_tokens": "100000",
        "million_cached_prompt_tokens": "50000",
        "million_completion_tokens": "400000",
    }
    terms = [["alkahest.v1", TOKEN, "0.000001", "credit", usage]]
    assert read == {
        "signs_as": storefront,
        "administrators": [storefront],
        "sells_for": ["http://inference-service:8086", [authority]],
        "sites": {"default": ["http://inference-service:8086", [authority]]},
        "registries": {"https://registry.example": ["example-registry", [REGISTRY_KEY]]},
        "registry_tokens": {"https://registry.example": REGISTRY_TOKEN},
        "wallet": ACCOUNT,
        "chains": {"base_sepolia": ["https://rpc.example", 84532]},
        "address": "https://market.seller.example",
        "database": "/app/data/storefront.db",
        "port": 8000,
        "offers": {NAME: terms, WITHDRAWN: terms},
    }


def test_the_storefront_uses_the_node_address_its_overlay_states(tmp_path):
    """A node address carrying a key is stated there, and no rendered file holds it."""
    keyed = "https://rpc.example/v2/node-key-canary"
    made = seller(tmp_path / "seller")
    made.overlay.write_text(f'{made.overlay.read_text()}\n[chains.base_sepolia]\nrpc_url = "{keyed}"\n', encoding="utf-8")
    render_stack(made)

    read = _container(made, "inference-storefront", tmp_path / "container").read(STOREFRONT)

    assert read["chains"] == {"base_sepolia": [keyed, 84532]}
    assert not [path for path in made.rendered if "node-key-canary" in path.read_text()]
