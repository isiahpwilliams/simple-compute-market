"""A grant's cancellation at the credits service: who may ask for it, and what it answers.

Application integration: the service composed under injected time, driven
through the family's typed client in the storefront's, the operator's, the
gated application's and a buyer's roles.
"""

from __future__ import annotations

import pytest
from arkhai_api_client import AuthorityError, CancelledGrant
from market_identity import Ed25519Signer, verify_response_evidence

from .composition import (
    AUTHORITY,
    GATED_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    Service,
    credit_request,
    gated_client,
    seed_quota,
    seller_client,
)

# A buyer's development principal, never used on any network: the authority trusts it in no role.
BUYER_SIGNER = Ed25519Signer(b"credits-buyer-seed-32-bytes!!!!!")


async def _purchases(service: Service) -> tuple[str, str, str]:
    """A key bought with 10 and topped up with 5, of which 12 are spent: the key, and each grant."""
    await seed_quota(service.app)
    seller = seller_client(service.app)
    first = await seller.submit_issuance(credit_request("neg-first", 10))
    second = await seller.submit_issuance(credit_request("neg-second", 5, existing_key=first.key_id))
    await gated_client(service.app).consume(key_id=first.key_id, amount=12, idempotency_key="spent")
    return first.key_id, first.fulfillment_id, second.fulfillment_id


async def _cancel(service: Service, grant: str, *, signer=STOREFRONT_SIGNER, role: str = "seller") -> CancelledGrant:
    return await seller_client(service.app, signer=signer, role=role).cancel_grant(
        grant, reason="payment_reversed", reference="tx-1:events:7"
    )


async def test_the_storefront_cancels_a_grant_and_keeps_the_signed_answer(service: Service) -> None:
    key_id, _, grant = await _purchases(service)

    cancelled = await _cancel(service, grant)

    assert cancelled.cancellation.model_dump() == {
        "key_id": key_id, "fulfillment_id": grant, "cancelled": 3, "balance": 0,
    }
    assert verify_response_evidence(
        cancelled.answer.record, body=cancelled.answer.body, trusted=AUTHORITY,
        expected_operation="credits_grant_cancel", expected_resource=grant,
    ).verified
    assert (await seller_client(service.app).get_key(key_id))["balance"] == 0
    refused = await gated_client(service.app).consume(key_id=key_id, amount=1, idempotency_key="after")
    assert refused.reason == "insufficient_credits"


async def test_a_repeat_answers_the_same_cancellation(service: Service) -> None:
    _, _, grant = await _purchases(service)

    first, repeated = await _cancel(service, grant), await _cancel(service, grant)

    assert repeated.cancellation == first.cancellation
    assert service.rows("SELECT cancelled FROM grant_cancellations") == [("3",)]


async def test_a_grant_never_issued_is_refused_by_name(service: Service) -> None:
    key_id, _, _ = await _purchases(service)

    with pytest.raises(AuthorityError) as refused:
        await _cancel(service, "f-unknown")

    assert (refused.value.status_code, refused.value.reason) == (404, "grant_not_found")
    assert (await seller_client(service.app).get_key(key_id))["balance"] == 3


async def test_the_operator_cancels_a_grant(service: Service) -> None:
    _, _, grant = await _purchases(service)

    assert (await _cancel(service, grant, signer=OPERATOR_SIGNER, role="admin")).cancellation.cancelled == 3


@pytest.mark.parametrize(
    ("signer", "role"),
    [(BUYER_SIGNER, "buyer"), (BUYER_SIGNER, "seller"), (GATED_SIGNER, "service")],
    ids=["buyer", "buyer-as-seller", "gated-application"],
)
async def test_a_buyer_and_the_gated_application_are_refused(service: Service, signer, role) -> None:
    key_id, _, grant = await _purchases(service)

    with pytest.raises(AuthorityError) as refused:
        await _cancel(service, grant, signer=signer, role=role)

    assert refused.value.status_code == 403
    assert (await seller_client(service.app).get_key(key_id))["balance"] == 3
