"""Metered admission at the inference service: reserve, settle, and the signed usage reports.

Application integration: the service composed with signed authentication, its
issuance and its report read driven through the storefront's typed client.
Reserve and settle are the gated application's calls, which no typed client
sends here, so they are signed requests in the gateway's role, asserting each
status and body.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts import operations
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.usage.evidence import (
    ExpectedInferenceUsageEvidenceV1,
    decode_signed_usage_evidence,
    verify_inference_usage_evidence,
)
from market_identity import Identity
from market_site_client.client import SiteCapacityAdminClient

from tests.integration.signed_service import (
    AUTHORITIES,
    AUTHORITY,
    GATEWAY_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    signed_request,
    unload_service_modules,
)

BASE_URL = "http://inference-service"
SERVED_MODEL = "stub-instruct"
QUOTA = "stub-instruct-quota"
SCOPE = {"service": SERVED_MODEL, "resource_id": QUOTA}
# An inference option's price as a grant pins it: 500 and 1,500 base units per
# million prompt and completion tokens and one per request, paid in credits.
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
# 1,840 prompt and 512 completion tokens at most: 1.688, and 1 per request, held as 3.
BOUND = {"prompt_tokens": 1840, "completion_tokens": 512}
# 1,203 prompt and 311 completion tokens: 1.068, and 1 per request, charged the ceiling, 3.
USAGE = {"prompt_tokens": 1203, "completion_tokens": 311, "outcome": "completed"}
# Deterministic development principal; never used on any network.
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")


@pytest.fixture
async def app(tmp_path: Path, monkeypatch):
    app = load_signed_app(tmp_path, monkeypatch)
    try:
        await SiteCapacityAdminClient(
            BASE_URL,
            signer=OPERATOR_SIGNER,
            expected_authorities=AUTHORITIES,
            transport=httpx.ASGITransport(app=app),
            caller_role="admin",
        ).register_resource(
            QUOTA,
            capacity={"units": 10_000_000},
            resource_type="inference",
            attributes={"service": SERVED_MODEL},
            pool_id="default",
        )
        yield app
    finally:
        unload_service_modules()


def _storefront(app) -> AuthorityClient:
    return AuthorityClient(
        BASE_URL,
        label=INFERENCE_LABEL,
        transport=httpx.ASGITransport(app=app),
        signer=STOREFRONT_SIGNER,
        expected_authorities=AUTHORITIES,
    )


async def _issued(app, quantity: int = 2_000_000):
    return await _storefront(app).submit_issuance(
        issuance_request(
            INFERENCE_LABEL,
            negotiation_id="neg-metered",
            owner=BUYER,
            service=SERVED_MODEL,
            resource_id=QUOTA,
            quantity=quantity,
            key=KeyDisposition(mode="new"),
            accepted_terms=TERMS,
            terms_digest=accepted_terms_digest(TERMS),
            request_charge=1,
        )
    )


async def _gated(app, operation: str, key_id: str, body: dict[str, Any]) -> httpx.Response:
    """A signed request in the gateway's role to ``operation`` on ``key_id``."""
    verb = "reserve" if operation == operations.KEY_RESERVE else "settle"
    headers, content = signed_request(
        signer=GATEWAY_SIGNER, role="service", method="POST", operation=operation, resource=key_id, body=body
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as client:
        return await client.post(f"/api/v1/keys/{key_id}/{verb}", content=content, headers=headers)


async def test_a_request_is_held_settled_and_reported_with_a_signature_the_storefront_verifies(app) -> None:
    issued = await _issued(app)

    held = await _gated(app, operations.KEY_RESERVE, issued.key_id, {"request_id": "req-1", "bound": BOUND, **SCOPE})
    settled = await _gated(app, operations.KEY_SETTLE, issued.key_id, {"request_id": "req-1", "usage": USAGE, **SCOPE})
    page = await _storefront(app).list_usage_reports(after=0)

    assert (held.status_code, held.json()) == (
        200,
        {"ok": True, "held": 3, "balance": 2_000_000, "available": 1_999_997, "hold_seconds": 600},
    )
    assert (settled.status_code, settled.json()) == (
        200,
        {"ok": True, "charge": 3, "debited": 3, "balance": 1_999_997, "position": 1},
    )
    (report,) = page.reports
    assert (report.position, page.next) == (1, 1)
    body = verify_inference_usage_evidence(
        decode_signed_usage_evidence(report.evidence),
        trusted_issuers=AUTHORITIES,
        expected=ExpectedInferenceUsageEvidenceV1(
            grant_id=issued.fulfillment_id,
            fulfillment_id=issued.fulfillment_id,
            request_id="req-1",
            key_id=issued.key_id,
            model_id=SERVED_MODEL,
            price=PRICE,
            issuer=AUTHORITY.identity,
        ),
        now_unix=injected_time.now(),
    )
    assert (body.charge, body.debited, body.record.outcome) == (3, 3, "completed")


async def test_a_settle_repeated_answers_what_it_recorded(app) -> None:
    issued = await _issued(app)
    await _gated(app, operations.KEY_RESERVE, issued.key_id, {"request_id": "req-1", "bound": BOUND, **SCOPE})
    first = await _gated(app, operations.KEY_SETTLE, issued.key_id, {"request_id": "req-1", "usage": USAGE, **SCOPE})

    again = await _gated(app, operations.KEY_SETTLE, issued.key_id, {"request_id": "req-1", "usage": USAGE, **SCOPE})

    assert again.json() == {**first.json(), "duplicate": True}
    assert (await _storefront(app).list_usage_reports(after=0)).next == 1


async def test_a_bound_beyond_the_free_allowance_is_refused_with_what_it_requires(app) -> None:
    issued = await _issued(app, quantity=2)

    refused = await _gated(app, operations.KEY_RESERVE, issued.key_id, {"request_id": "req-1", "bound": BOUND, **SCOPE})

    assert (refused.status_code, refused.json()) == (
        402,
        {"error": "insufficient_credits", "balance": 2, "available": 2, "required": 3},
    )


@pytest.mark.parametrize(
    ("operation", "body"),
    [
        (operations.KEY_RESERVE, {"request_id": "req-1", "bound": BOUND}),
        (operations.KEY_SETTLE, {"request_id": "req-1", "usage": USAGE}),
        (operations.KEY_RESERVE, {"request_id": "req-1", "bound": BOUND, "service": SERVED_MODEL}),
    ],
    ids=["reserve", "settle", "reserve-naming-only-the-service"],
)
async def test_a_caller_naming_no_scope_is_refused(app, operation: str, body: dict) -> None:
    issued = await _issued(app)

    refused = await _gated(app, operation, issued.key_id, body)

    assert (refused.status_code, refused.json()) == (422, {"error": "scope_required"})
    assert (await _storefront(app).get_key(issued.key_id))["balance"] == 2_000_000


async def test_a_bound_the_domain_cannot_read_is_refused(app) -> None:
    issued = await _issued(app)

    refused = await _gated(
        app, operations.KEY_RESERVE, issued.key_id, {"request_id": "req-1", "bound": {"tokens": 5}, **SCOPE}
    )

    assert refused.status_code == 422
