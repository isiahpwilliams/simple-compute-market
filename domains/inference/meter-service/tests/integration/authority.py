"""The inference service in process as it starts, with the routes and keys the meter is tested against.

The service is composed from its own modules, which resolve configuration at
import, so ``load_authority`` states its environment first: signed
authentication, and a usage hold of ``hold_seconds``.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import sys
from base64 import urlsafe_b64encode
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_authority import create_db_engine, migrate_database
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts.models import RouteDocument
from arkhai_api_contracts.routes import ADMIN_ROLE, SELLER_ROLE
from arkhai_api_gate import TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_trusted_authorities
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.usage import InferenceUsageEvidenceBodyV1, decode_signed_usage_evidence
from market_identity import Ed25519Signer, Identity, TrustedIdentitySet

from inference_meter_service.config import AUTHORITY_LABEL
from tests.market import AUTHORITY, AUTHORITY_SEED, AUTHORITY_URL, METER_SIGNER, TERMS

# Deterministic development seeds and principal for these tests only; never used on any network.
STOREFRONT_SIGNER = Ed25519Signer(b"inference-storefront-seed-32-by!")
OPERATOR_SIGNER = Ed25519Signer(b"inference-operator-seed-32-byte!")
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")
TRUSTED = TrustedIdentitySet(identities=(AUTHORITY.identity,))

_MODULES = (
    "inference_service.main",
    "inference_service.admission",
    "inference_service.identity",
    "inference_service.config",
    "inference_service.container",
    "inference_service.migrate",
)


def load_authority(directory: Path, monkeypatch, *, hold_seconds: int = 600) -> Any:
    """The service trusting the storefront as ``seller``, the meter as ``service`` and the operator as ``admin``."""
    seed_file = directory / "site.ed25519"
    seed_file.write_bytes(urlsafe_b64encode(AUTHORITY_SEED).rstrip(b"=") + b"\n")
    (directory / "config.yml").write_text("")
    monkeypatch.setenv("CONFIG_DIRECTORY", str(directory))
    monkeypatch.setenv("INFERENCE_DATABASE_URL", f"sqlite:///{directory / 'inference.db'}")
    monkeypatch.setenv("INFERENCE_SITE_SIGNING_KEY_FILE", str(seed_file))
    monkeypatch.setenv(
        "INFERENCE_TRUSTED_PRINCIPALS",
        "@json "
        + json.dumps({
            "seller": [STOREFRONT_SIGNER.identity.model_dump(mode="json")],
            "service": [METER_SIGNER.identity.model_dump(mode="json")],
            "admin": [OPERATOR_SIGNER.identity.model_dump(mode="json")],
        }),
    )
    monkeypatch.setenv("INFERENCE_METERING__HOLD_SECONDS", str(hold_seconds))
    unload_authority()
    main = importlib.import_module("inference_service.main")
    _migrate(directory / "inference.db")
    importlib.import_module("inference_service.container").init()
    return main.app


def _migrate(path: Path) -> None:
    """Build the database as the service's migration command does; startup refuses any other."""
    chain = importlib.import_module("inference_service.migrate").CHAIN
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    try:
        migrate_database(engine, chain)
    finally:
        engine.dispose()


def unload_authority() -> None:
    for name in _MODULES:
        sys.modules.pop(name, None)


@contextlib.asynccontextmanager
async def _calling(app: Any, signer: Ed25519Signer, role: str) -> AsyncIterator[AuthorityClient]:
    """The authority's typed client over ``app``, signing as ``signer`` in ``role``."""
    client = AuthorityClient(
        AUTHORITY_URL, label=INFERENCE_LABEL, transport=httpx.ASGITransport(app=app),
        signer=signer, expected_authorities=TRUSTED, caller_role=role,
    )
    try:
        yield client
    finally:
        await client.close()


async def register_route(app: Any, route_id: str, document: RouteDocument) -> None:
    """Register ``route_id`` as the operator does, which declares its quota."""
    async with _calling(app, OPERATOR_SIGNER, ADMIN_ROLE) as operator:
        await operator.register_route(route_id, document)


async def issue(
    app: Any, *, quantity: int, service: str, resource_id: str, negotiation_id: str = "neg-1",
    key: KeyDisposition = KeyDisposition(mode="new"), terms: dict[str, Any] = TERMS,
):
    """A key for ``quantity`` credits, a new one unless ``key`` names another, its grant pinning
    ``terms`` and no request charge, as the storefront issues it."""
    async with _calling(app, STOREFRONT_SIGNER, SELLER_ROLE) as storefront:
        return await storefront.submit_issuance(issuance_request(
            INFERENCE_LABEL,
            negotiation_id=negotiation_id,
            owner=BUYER,
            service=service,
            resource_id=resource_id,
            quantity=quantity,
            key=key,
            accepted_terms=terms,
            terms_digest=accepted_terms_digest(terms),
        ))


async def top_up(app: Any, issued, *, quantity: int, service: str, resource_id: str) -> None:
    """``quantity`` further credits on the issued key, as the storefront issues a purchase into it."""
    await issue(
        app, quantity=quantity, service=service, resource_id=resource_id, negotiation_id="neg-top-up",
        key=KeyDisposition(mode="existing", key_id=issued.key_id),
    )


async def revoke(app: Any, issued) -> None:
    """Revoke the issued key as the storefront does."""
    async with _calling(app, STOREFRONT_SIGNER, SELLER_ROLE) as storefront:
        await storefront.revoke_key(issued.key_id)


async def usage_reports(app: Any, issued) -> list[InferenceUsageEvidenceBodyV1]:
    """What the authority's signed usage reports state of the issued key's requests, in the order
    it settled them, read as the operator."""
    async with _calling(app, OPERATOR_SIGNER, ADMIN_ROLE) as operator:
        reports = (await operator.list_usage_reports()).reports
    bodies = [decode_signed_usage_evidence(report.evidence).body for report in reports]
    return [body for body in bodies if body.record.key_id == issued.key_id]


async def balance(app: Any, issued, *, service: str, resource_id: str) -> int:
    """The key's balance, as a verification in the meter's role reads it."""
    tokens = TokensClient(
        service_url=AUTHORITY_URL,
        http=httpx.AsyncClient(transport=httpx.ASGITransport(app=app)),
        signing=AuthoritySigning(
            authority_label=AUTHORITY_LABEL,
            signer=METER_SIGNER,
            expected_authorities=build_trusted_authorities([AUTHORITY.identity.model_dump(mode="json")]),
        ),
    )
    verified = await tokens.verify(
        key_id=issued.key_id, secret=issued.secret, service=service, resource_id=resource_id,
    )
    return verified.balance


class WatchedAuthority(httpx.AsyncBaseTransport):
    """The authority over ASGI, keeping the path of every call and each settle's usage as the meter sent it."""

    def __init__(self, app: Any) -> None:
        self._inner = httpx.ASGITransport(app=app)
        self.paths: list[str] = []
        self.settled: list[dict[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        response = await self._inner.handle_async_request(request)
        if request.url.path.endswith("/settle"):
            self.settled.append(json.loads(await request.aread())["usage"])
        return response
