"""The inference service's metered routes as its startup composes them: bound, with no usage contribution.

Application integration: the service composed with signed authentication,
driven through the typed clients its callers use — the gate's tokens client
in the meter's `service` role for reserve and settle, the family's authority
client for the usage-report read.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_api_contracts.routes import ADMIN_ROLE, SELLER_ROLE, SERVICE_ROLE
from arkhai_api_gate import TokensClient
from arkhai_api_gate.signing import AuthoritySigning, build_trusted_authorities
from arkhai_inference.label import INFERENCE_LABEL
from market_identity import Identity
from market_site_client.client import SiteCapacityAdminClient

from tests.integration.signed_service import (
    AUTHORITIES,
    AUTHORITY,
    METER_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    unload_service_modules,
)

BASE_URL = "http://inference-service"
SERVED_MODEL = "stub-instruct"
QUOTA = "stub-instruct-quota"
SCOPE = {"service": SERVED_MODEL, "resource_id": QUOTA}
# An inference option's price as a grant pins it, with no request charge.
PRICE = {
    "asset": "0x" + "01" * 20,
    "usage": [
        {"per": "million_prompt_tokens", "value": "500"},
        {"per": "million_completion_tokens", "value": "1500"},
        {"per": "request", "value": "1"},
    ],
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
}
TERMS = {"attestation": None, "price": PRICE}
# Deterministic development principal; never used on any network.
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")


@pytest.fixture
async def app(tmp_path: Path, monkeypatch):
    app = load_signed_app(tmp_path, monkeypatch)
    try:
        await SiteCapacityAdminClient(
            BASE_URL, signer=OPERATOR_SIGNER, expected_authorities=AUTHORITIES,
            transport=httpx.ASGITransport(app=app), caller_role=ADMIN_ROLE,
        ).register_resource(
            QUOTA, capacity={"units": 10_000_000}, resource_type="inference",
            attributes={"service": SERVED_MODEL}, pool_id="default",
        )
        yield app
    finally:
        unload_service_modules()


def _authority_client(app, *, signer, role: str) -> AuthorityClient:
    return AuthorityClient(
        BASE_URL, label=INFERENCE_LABEL, transport=httpx.ASGITransport(app=app),
        signer=signer, expected_authorities=AUTHORITIES, caller_role=role,
    )


def _meter(app) -> TokensClient:
    return TokensClient(
        service_url=BASE_URL,
        http=httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL),
        signing=AuthoritySigning(
            authority_label="inference-service",
            signer=METER_SIGNER,
            expected_authorities=build_trusted_authorities([AUTHORITY.identity.model_dump(mode="json")]),
        ),
    )


async def test_an_authority_composing_no_metering_refuses_reserve_and_settle_and_charges_nothing(app):
    issued = await _authority_client(app, signer=STOREFRONT_SIGNER, role=SELLER_ROLE).submit_issuance(
        issuance_request(
            INFERENCE_LABEL, negotiation_id="neg-metered", owner=BUYER, service=SERVED_MODEL, resource_id=QUOTA,
            quantity=100, key=KeyDisposition(mode="new"), accepted_terms=TERMS,
            terms_digest=accepted_terms_digest(TERMS),
        )
    )
    meter = _meter(app)

    held = await meter.reserve(
        key_id=issued.key_id, metered_request_id="req-1", bound={"prompt_tokens": 10, "completion_tokens": 10},
        **SCOPE,
    )
    settled = await meter.settle(
        key_id=issued.key_id, metered_request_id="req-1",
        usage={"prompt_tokens": 10, "completion_tokens": 10, "outcome": "completed"}, **SCOPE,
    )

    # Refused as calls, not for the key: the same signed client in the same
    # scope verifies the key, its balance untouched.
    assert (held.ok, held.reason, settled.ok, settled.reason) == (False, "call_refused", False, "call_refused")
    verified = await meter.verify(key_id=issued.key_id, secret=issued.secret, **SCOPE)
    assert (verified.valid, verified.balance) == (True, 100)


@pytest.mark.parametrize(("signer", "role"), [(STOREFRONT_SIGNER, SELLER_ROLE), (OPERATOR_SIGNER, ADMIN_ROLE)])
async def test_the_usage_reports_are_read_through_the_family_client(app, signer, role: str):
    page = await _authority_client(app, signer=signer, role=role).list_usage_reports(after=0)

    assert (page.reports, page.next) == ([], 0)


async def test_the_meter_s_role_reads_no_usage_report(app):
    with pytest.raises(AuthorityError) as refused:
        await _authority_client(app, signer=METER_SIGNER, role=SERVICE_ROLE).list_usage_reports(after=0)

    assert refused.value.status_code == 403
