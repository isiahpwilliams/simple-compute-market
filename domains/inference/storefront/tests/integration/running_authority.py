"""The inference service composed in process by its own container, behind the storefront's real authority client.

The service is composed from its own modules, which resolve configuration at
import, so ``RunningAuthority`` states its environment first: the storefront
under test trusted as ``seller``, a meter as ``service`` and an operator as
``admin``. Every key is a deterministic development value, never used on any
network.
"""

from __future__ import annotations

import importlib
import json
import sys
from base64 import urlsafe_b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
from arkhai_api_authority import create_db_engine, migrate_database
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts.models import RouteDocument
from arkhai_api_contracts.routes import ADMIN_ROLE, SELLER_ROLE
from arkhai_api_gate.client import TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_trusted_authorities
from arkhai_inference.label import INFERENCE_LABEL
from market_identity import Ed25519Signer, TrustedIdentitySet

from tests.cards import route_view
from tests.integration.conftest import AUTHORITY_SEED, AUTHORITY_SIGNER, AUTHORITY_URL, SELLER_SIGNER

METER_SIGNER = Ed25519Signer(b"\x77" * 32)
OPERATOR_SIGNER = Ed25519Signer(b"\x88" * 32)
TRUSTED = TrustedIdentitySet(identities=(AUTHORITY_SIGNER.identity,))

_MODULES = (
    "inference_service.main",
    "inference_service.admission",
    "inference_service.identity",
    "inference_service.config",
    "inference_service.container",
    "inference_service.migrate",
)


class RunningAuthority:
    """The service composed over a database in ``directory``, reached by each caller through its typed client."""

    def __init__(self, directory: Path, monkeypatch) -> None:
        seed_file = directory / "site.ed25519"
        seed_file.write_bytes(urlsafe_b64encode(AUTHORITY_SEED).rstrip(b"=") + b"\n")
        (directory / "config.yml").write_text("")
        monkeypatch.setenv("CONFIG_DIRECTORY", str(directory))
        monkeypatch.setenv("INFERENCE_DATABASE_URL", f"sqlite:///{directory / 'inference.db'}")
        monkeypatch.setenv("INFERENCE_SITE_SIGNING_KEY_FILE", str(seed_file))
        monkeypatch.setenv("INFERENCE_TRUSTED_PRINCIPALS", "@json " + json.dumps({
            "seller": [SELLER_SIGNER.identity.model_dump(mode="json")],
            "service": [METER_SIGNER.identity.model_dump(mode="json")],
            "admin": [OPERATOR_SIGNER.identity.model_dump(mode="json")],
        }))
        self.unload()
        main = importlib.import_module("inference_service.main")
        _migrate(directory / "inference.db")
        importlib.import_module("inference_service.container").init()
        self._app: Any = main.app

    @classmethod
    @contextmanager
    def composed(cls, tmp_path: Path, monkeypatch) -> Iterator[RunningAuthority]:
        """The service over a directory of its own under ``tmp_path``, its modules unloaded after."""
        directory = tmp_path / "authority"
        directory.mkdir()
        try:
            yield cls(directory, monkeypatch)
        finally:
            cls.unload()

    @staticmethod
    def unload() -> None:
        for name in _MODULES:
            sys.modules.pop(name, None)

    def client(self, signer: Ed25519Signer = SELLER_SIGNER, role: str = SELLER_ROLE) -> AuthorityClient:
        """The authority client as the storefront composes it, over the application itself."""
        return AuthorityClient(
            AUTHORITY_URL, label=INFERENCE_LABEL, transport=httpx.ASGITransport(app=self._app),
            signer=signer, expected_authorities=TRUSTED, caller_role=role,
        )

    async def register_route(self, route_id: str) -> None:
        """Register the route the storefront's listing sells, as the operator does, which declares its quota."""
        operator = self.client(OPERATOR_SIGNER, ADMIN_ROLE)
        try:
            await operator.register_route(route_id, RouteDocument(
                pool_id="default", capacity={"units": 10_000_000},
                endpoint={"base_url": "http://inference-meter.test:8090/v1"}, resource=route_view(),
            ))
        finally:
            await operator.close()

    async def meter(self, key_id: str, request_id: str, usage: dict[str, Any], *, scope: dict[str, str]) -> int:
        """Reserve and settle one request as the meter does; the amount debited."""
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self._app)) as http:
            tokens = TokensClient(
                service_url=AUTHORITY_URL, http=http,
                signing=AuthoritySigning(
                    authority_label="inference-service", signer=METER_SIGNER,
                    expected_authorities=build_trusted_authorities(
                        [AUTHORITY_SIGNER.identity.model_dump(mode="json")]
                    ),
                ),
            )
            bound = {name: count for name, count in usage.items() if name != "outcome"}
            held = await tokens.reserve(key_id=key_id, metered_request_id=request_id, bound=bound, **scope)
            assert held.ok, held
            settled = await tokens.settle(key_id=key_id, metered_request_id=request_id, usage=usage, **scope)
            assert settled.ok, settled
            return settled.debited


def _migrate(path: Path) -> None:
    """Build the database as the service's migration command does; startup refuses any other."""
    chain = importlib.import_module("inference_service.migrate").CHAIN
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    try:
        migrate_database(engine, chain)
    finally:
        engine.dispose()
