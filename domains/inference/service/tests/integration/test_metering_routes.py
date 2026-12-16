"""Metered admission at the inference service: reserve, settle, the signed usage reports, and a grant cancelled meanwhile.

Application integration: the service composed as it starts, with signed
authentication, driven through the typed clients its callers use — the gate's
tokens client in the meter's `service` role for reserve and settle, the
family's authority client for issuance, a cancellation and the report read.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from arkhai_api.issuance import KeyDisposition, accepted_terms_digest, issuance_request
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_api_contracts.routes import ADMIN_ROLE, SELLER_ROLE, SERVICE_ROLE
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.usage.evidence import (
    ExpectedInferenceUsageEvidenceV1,
    decode_signed_usage_evidence,
    verify_inference_usage_evidence,
)
from injected_time import InjectedTime
from market_identity import Identity
from market_site_client.client import SiteCapacityAdminClient

from tests.integration.signed_service import (
    AUTHORITIES,
    AUTHORITY,
    METER_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    meter_client,
    unload_service_modules,
)

BASE_URL = "http://inference-service"
SERVED_MODEL = "stub-instruct"
QUOTA = "stub-instruct-quota"
SCOPE = {"service": SERVED_MODEL, "resource_id": QUOTA}
START = 1_794_822_300
DAY = 86_400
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
# At most 1,840 prompt and 512 completion tokens: 1.688, and 1 per request, held as 3.
BOUND = {"prompt_tokens": 1840, "completion_tokens": 512}
# 203 prompt and 311 completion tokens: 0.568, and 1 per request, charged as 2.
USAGE = {"prompt_tokens": 203, "completion_tokens": 311, "outcome": "completed"}
# Deterministic development principal; never used on any network.
BUYER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")


@pytest.fixture
def compose(tmp_path: Path, monkeypatch):
    """Compose the service under injected time at ``START`` with its quota declared, restoring the process source."""
    before = injected_time.installed()

    async def composed() -> Any:
        app = load_signed_app(tmp_path, monkeypatch)
        injected_time.install(InjectedTime(START))
        await SiteCapacityAdminClient(
            BASE_URL, signer=OPERATOR_SIGNER, expected_authorities=AUTHORITIES,
            transport=httpx.ASGITransport(app=app), caller_role=ADMIN_ROLE,
        ).register_resource(
            QUOTA, capacity={"units": 10_000_000}, resource_type="inference",
            attributes={"service": SERVED_MODEL}, pool_id="default",
        )
        return app

    yield composed
    unload_service_modules()
    injected_time.install(before)


@pytest.fixture
async def app(compose):
    return await compose()


def _authority_client(app, *, signer=STOREFRONT_SIGNER, role: str = SELLER_ROLE) -> AuthorityClient:
    return AuthorityClient(
        BASE_URL, label=INFERENCE_LABEL, transport=httpx.ASGITransport(app=app),
        signer=signer, expected_authorities=AUTHORITIES, caller_role=role,
    )


async def _issued(app, quantity: int = 100):
    return await _authority_client(app).submit_issuance(
        issuance_request(
            INFERENCE_LABEL, negotiation_id="neg-metered", owner=BUYER, service=SERVED_MODEL, resource_id=QUOTA,
            quantity=quantity, key=KeyDisposition(mode="new"), accepted_terms=TERMS,
            terms_digest=accepted_terms_digest(TERMS),
        )
    )


async def _settled(app, issued, request: str) -> None:
    settled = await meter_client(app).settle(key_id=issued.key_id, metered_request_id=request, usage=USAGE, **SCOPE)
    assert settled.ok


def _holds(directory: Path) -> int:
    with sqlite3.connect(directory / "inference.db") as connection:
        return connection.execute("SELECT count(*) FROM usage_holds").fetchone()[0]


async def test_a_grant_is_cancelled_around_a_request_in_flight(app):
    """Of 100 bought, 3 are held: the rest is cancelled once, and the request settles from its hold."""
    issued = await _issued(app)
    await meter_client(app).reserve(key_id=issued.key_id, metered_request_id="req-1", bound=BOUND, **SCOPE)
    storefront = _authority_client(app)
    reversal = {"reason": "payment_reversed", "reference": "tx-1:events:7"}

    cancelled = (await storefront.cancel_grant(issued.fulfillment_id, **reversal)).cancellation
    await _settled(app, issued, "req-1")
    repeated = (await storefront.cancel_grant(issued.fulfillment_id, **reversal)).cancellation

    assert (cancelled.key_id, cancelled.cancelled, cancelled.balance) == (issued.key_id, 97, 3)
    assert (repeated.cancelled, repeated.balance) == (97, 1)
    with pytest.raises(AuthorityError, match="grant_not_found"):
        await storefront.cancel_grant("f-unknown", **reversal)


async def test_a_request_is_held_settled_and_reported_under_the_service_s_signature(app):
    issued = await _issued(app)
    meter = meter_client(app)

    held = await meter.reserve(key_id=issued.key_id, metered_request_id="req-1", bound=BOUND, **SCOPE)
    settled = await meter.settle(key_id=issued.key_id, metered_request_id="req-1", usage=USAGE, **SCOPE)
    page = await _authority_client(app).list_usage_reports(after=0)

    assert (held.ok, held.held, held.balance, held.available, held.hold_seconds) == (True, 3, 100, 97, 600)
    assert (settled.ok, settled.charge, settled.debited, settled.balance, settled.position) == (True, 2, 2, 98, 1)
    (report,) = page.reports
    assert (report.position, page.next) == (1, 1)
    body = verify_inference_usage_evidence(
        decode_signed_usage_evidence(report.evidence),
        trusted_issuers=AUTHORITIES,
        expected=ExpectedInferenceUsageEvidenceV1(
            grant_id=issued.fulfillment_id, fulfillment_id=issued.fulfillment_id, request_id="req-1",
            key_id=issued.key_id, model_id=SERVED_MODEL, price=PRICE, issuer=AUTHORITY.identity,
        ),
    )
    assert (body.charge, body.debited, body.record.outcome) == (2, 2, "completed")


async def test_a_bound_beyond_the_free_allowance_is_refused_with_what_it_requires(app):
    issued = await _issued(app, quantity=5)
    meter = meter_client(app)
    await meter.reserve(key_id=issued.key_id, metered_request_id="req-1", bound=BOUND, **SCOPE)

    refused = await meter.reserve(key_id=issued.key_id, metered_request_id="req-2", bound=BOUND, **SCOPE)

    assert (refused.ok, refused.reason) == (False, "insufficient_credits")
    assert (refused.balance, refused.available, refused.required) == (5, 2, 3)


@pytest.mark.parametrize("scope", [{}, {"service": SERVED_MODEL}, {"resource_id": QUOTA}], ids=lambda s: "-".join(s) or "none")
async def test_a_caller_naming_no_scope_neither_holds_nor_settles(app, tmp_path: Path, scope: dict[str, str]):
    issued = await _issued(app)
    meter = meter_client(app)

    held = await meter.reserve(key_id=issued.key_id, metered_request_id="req-1", bound=BOUND, **scope)
    settled = await meter.settle(key_id=issued.key_id, metered_request_id="req-1", usage=USAGE, **scope)

    assert (held.ok, held.reason, settled.ok, settled.reason) == (False, "scope_required", False, "scope_required")
    assert _holds(tmp_path) == 0
    assert (await meter.verify(key_id=issued.key_id, secret=issued.secret, **SCOPE)).balance == 100


class _StatusRecording(httpx.ASGITransport):
    """The application's transport, keeping each answer's status, which the tokens client does not report."""

    def __init__(self, app: Any) -> None:
        super().__init__(app=app)
        self.statuses: list[int] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        self.statuses.append(response.status_code)
        return response


async def test_a_request_identity_no_usage_record_can_carry_is_refused_with_nothing_held(app, tmp_path: Path):
    issued = await _issued(app)
    transport = _StatusRecording(app)
    meter = meter_client(app, transport=transport)
    unsafe = "not a reference"

    held = await meter.reserve(key_id=issued.key_id, metered_request_id=unsafe, bound=BOUND, **SCOPE)
    settled = await meter.settle(key_id=issued.key_id, metered_request_id=unsafe, usage=USAGE, **SCOPE)

    assert (held.ok, settled.ok) == (False, False)
    assert transport.statuses == [422, 422]
    assert _holds(tmp_path) == 0
    assert (await _authority_client(app).list_usage_reports(after=0)).reports == []
    assert (await meter_client(app).verify(key_id=issued.key_id, secret=issued.secret, **SCOPE)).balance == 100


@pytest.mark.parametrize(
    ("signer", "role", "kept"),
    [(OPERATOR_SIGNER, ADMIN_ROLE, [1, 2]), (STOREFRONT_SIGNER, SELLER_ROLE, [2])],
    ids=["operator", "storefront"],
)
async def test_only_the_storefront_s_read_lets_a_report_be_pruned_past_its_retention(
    compose, monkeypatch, signer, role: str, kept: list[int],
):
    monkeypatch.setenv("INFERENCE_METERING__REPORT_RETENTION_DAYS", "1")
    app = await compose()
    issued = await _issued(app)
    await _settled(app, issued, "req-1")

    # A read after position 1 acknowledges the report at 1, in the storefront's role alone.
    await _authority_client(app, signer=signer, role=role).list_usage_reports(after=1)
    injected_time.installed().set(START + 2 * DAY)
    await _settled(app, issued, "req-2")

    page = await _authority_client(app, signer=OPERATOR_SIGNER, role=ADMIN_ROLE).list_usage_reports(after=0)
    assert [report.position for report in page.reports] == kept


async def test_the_meter_s_role_reads_no_usage_report(app):
    with pytest.raises(AuthorityError) as refused:
        await _authority_client(app, signer=METER_SIGNER, role=SERVICE_ROLE).list_usage_reports(after=0)

    assert refused.value.status_code == 403
