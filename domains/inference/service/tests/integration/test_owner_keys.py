"""An owner's keys at the inference service: who may read them, and what a read answers.

Application integration: the service composed with signed authentication and
driven through the family's typed client in the storefront's, the operator's,
the gateway's and a buyer's roles. The owner a typed client cannot write — one
not written as the profile writes a principal — is a raw request on a
rejection path, asserting its status.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from arkhai_api.issuance import KeyDisposition, issuance_request
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_inference.label import INFERENCE_LABEL
from market_identity import Ed25519Signer, Identity

from tests.integration.signed_service import (
    AUTHORITIES,
    GATEWAY_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    signed_request,
    unload_service_modules,
)
from tests.integration.test_routes import ADDRESS, document

BASE_URL = "http://inference-service"
# Development principals never used on any network; the service trusts the buyer in no role.
OWNER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")
BUYER_SIGNER = Ed25519Signer(b"inference-buyer-seed-32-bytes!!!")


def client(app, signer: Ed25519Signer, role: str) -> AuthorityClient:
    return AuthorityClient(
        BASE_URL,
        label=INFERENCE_LABEL,
        transport=httpx.ASGITransport(app=app),
        signer=signer,
        expected_authorities=AUTHORITIES,
        caller_role=role,
        result_versions=(1, 2),
    )


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    try:
        yield load_signed_app(tmp_path, monkeypatch)
    finally:
        unload_service_modules()


async def _issued(app) -> str:
    await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())
    issued = await client(app, STOREFRONT_SIGNER, "seller").submit_issuance(
        issuance_request(
            INFERENCE_LABEL, negotiation_id="neg-owner", owner=OWNER, service="llama-3.1-8b",
            resource_id="llama", quantity=5, key=KeyDisposition(mode="new"),
        )
    )
    return issued.key_id


async def test_the_storefront_reads_an_owners_keys_with_their_route(app) -> None:
    key_id = await _issued(app)

    (key,) = (await client(app, STOREFRONT_SIGNER, "seller").list_owner_keys(OWNER)).keys

    assert (key.key_id, key.status, key.balance, key.recent_usage) == (key_id, "active", 5, [])
    assert (key.scope.service, key.scope.resource_id) == ("llama-3.1-8b", "llama")
    assert (key.route.base_url, key.route.enabled) == (ADDRESS, True)


async def test_the_operator_reads_an_owners_keys(app) -> None:
    key_id = await _issued(app)

    answered = await client(app, OPERATOR_SIGNER, "admin").list_owner_keys(OWNER)

    assert [key.key_id for key in answered.keys] == [key_id]


@pytest.mark.parametrize(
    ("signer", "role"),
    [(BUYER_SIGNER, "buyer"), (BUYER_SIGNER, "seller"), (GATEWAY_SIGNER, "service")],
    ids=["buyer", "buyer-as-seller", "gateway"],
)
async def test_a_buyer_and_the_gateway_are_refused_the_owner_read(app, signer, role) -> None:
    await _issued(app)

    with pytest.raises(AuthorityError) as refused:
        await client(app, signer, role).list_owner_keys(OWNER)

    assert refused.value.status_code == 403


@pytest.mark.parametrize(
    "owner",
    ["eip191:0xABCDEF0000000000000000000000000000000001", "unknown:0xabcdef0000000000000000000000000000000001"],
    ids=["non-canonical", "unknown-scheme"],
)
async def test_an_owner_not_written_as_a_principal_is_refused_400(app, owner: str) -> None:
    """Rejection path: the typed client writes only a canonical principal. The
    same request naming the canonical owner is admitted, so the refusal is the
    owner's."""

    async def read(named: str) -> int:
        headers, _ = signed_request(
            signer=STOREFRONT_SIGNER, role="seller", method="GET", operation="owner_keys_list", resource=named
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as raw:
            response = await raw.get(f"/api/v1/owners/{quote(named, safe='')}/keys", headers=headers)
        return response.status_code

    assert (await read(owner), await read(f"eip191:{OWNER.identifier}")) == (400, 200)
