"""An owner's keys at the credits service: who may read them, and what a read answers.

Application integration: the service composed under injected time, driven
through the family's typed client in the storefront's, the operator's, the
gated application's and a buyer's roles. The owner a typed client cannot
write — one not written as the profile writes a principal — is a raw request
on a rejection path, asserting its status and the answer's signature.
"""

from __future__ import annotations

from urllib.parse import quote

import pytest
from arkhai_api_client import AuthorityError
from market_identity import Ed25519Signer, Identity

from .composition import (
    BUYER,
    GATED_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    STRANGER,
    Service,
    credit_request,
    seed_quota,
    send_signed,
    seller_client,
)

OWNER = Identity(scheme="eip191", identifier=BUYER)
# A buyer's development principal, never used on any network: the authority trusts it in no role.
BUYER_SIGNER = Ed25519Signer(b"credits-buyer-seed-32-bytes!!!!!")


async def _issued(service: Service) -> str:
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_issuance(credit_request("neg-owner", 5))
    await seller_client(service.app).submit_issuance(credit_request("neg-stranger", 2, owner=STRANGER))
    return issued.key_id


async def test_the_storefront_reads_an_owners_keys(service: Service) -> None:
    key_id = await _issued(service)

    answered = await seller_client(service.app).list_owner_keys(OWNER)

    (key,) = answered.keys
    assert (key.key_id, key.status, key.balance, key.recent_usage) == (key_id, "active", 5, [])
    assert (key.scope.service, key.scope.resource_id) == ("weather-api", "svc-quota")
    # The quota was declared as capacity, never registered as a route.
    assert key.route is None


async def test_the_operator_reads_an_owners_keys(service: Service) -> None:
    key_id = await _issued(service)

    answered = await seller_client(service.app, signer=OPERATOR_SIGNER, role="admin").list_owner_keys(OWNER)

    assert [key.key_id for key in answered.keys] == [key_id]


@pytest.mark.parametrize(
    ("signer", "role"),
    [(BUYER_SIGNER, "buyer"), (BUYER_SIGNER, "seller"), (GATED_SIGNER, "service")],
    ids=["buyer", "buyer-as-seller", "gated-application"],
)
async def test_a_buyer_and_the_gated_application_are_refused_the_owner_read(service: Service, signer, role) -> None:
    await _issued(service)

    with pytest.raises(AuthorityError) as refused:
        await seller_client(service.app, signer=signer, role=role).list_owner_keys(OWNER)

    assert refused.value.status_code == 403


@pytest.mark.parametrize(
    "owner",
    [f"eip191:{BUYER.upper().replace('0X', '0x')}", f"unknown:{BUYER}"],
    ids=["non-canonical", "unknown-scheme"],
)
async def test_an_owner_not_written_as_a_principal_is_refused_400(service: Service, owner: str) -> None:
    """Rejection path: the typed client writes only a canonical principal. The
    same request naming the canonical owner is admitted, so the refusal is the
    owner's."""

    async def read(named: str):
        return await send_signed(
            service.app, method="GET", path=f"/api/v1/owners/{quote(named, safe='')}/keys",
            operation="owner_keys_list", resource=named, signer=STOREFRONT_SIGNER, role="seller",
            request_id=f"raw-{named}",
        )

    refused, admitted = await read(owner), await read(f"eip191:{BUYER}")

    assert (refused.status, admitted.status) == (400, 200)
    assert refused.signed
