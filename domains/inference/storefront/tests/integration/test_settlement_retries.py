"""A settled inference settlement retried after its escrow changed on chain, and
read again by its buyer.

Application integration: the composed storefront through its lifespan and the
typed client, over the deal parties' scripted chain, whose escrow verification
refuses once the escrow has expired, and scripted authority, which rotates an
unused key's secret on each repeat of its grant.
"""

from __future__ import annotations

from typing import Any

import pytest
from market_alkahest.escrow_verification import EscrowVerificationError
from storefront_client import StorefrontClientError
from storefront_client.settlement_routes import SETTLE

from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    ScriptedChain,
    open_negotiation,
    offered_listing,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority


class ExpiringChain(ScriptedChain):
    """An escrow that verifies once, then has expired."""

    async def verify_escrow(self, *, settlement_plan: dict[str, Any], **escrow: Any) -> int:
        if self.verified_against:
            raise EscrowVerificationError("escrow has expired")
        return await super().verify_escrow(settlement_plan=settlement_plan, **escrow)


async def test_a_settle_retried_after_its_escrow_expired_is_answered_with_its_progress(
    storefront, registries, monkeypatch
):
    """A settlement verified and issued is answered from its progress when the
    same settle arrives again after its escrow expired: the expiry governs only
    whether a new settlement may start, so the escrow is not verified again.
    """
    chain = ExpiringChain()
    authority = ScriptedAuthority()
    async with running(monkeypatch, chain, authority) as parties:
        listing = await offered_listing(parties)
        opened = await open_negotiation(parties, listing)

        async def settle() -> dict[str, Any]:
            return await parties.buyer.authenticated_request(
                "POST",
                SETTLE.path(ESCROW_UID),
                role=SETTLE.role,
                operation=SETTLE.operation,
                resource=ESCROW_UID,
                body={
                    "negotiation_id": opened["negotiation_id"],
                    "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
                    "buyer_evm_address": BUYER_WALLET,
                    "chain_name": "anvil",
                },
            )

        await settle()
        settled = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
        again = await settle()

    assert (settled.ready, settled.status) == (True, "ready")
    assert again["status"] == "ready"
    assert len(chain.verified_against) == 1
    assert len(authority.issuances) == 1
    assert chain.attestations == [ESCROW_UID]


async def test_each_buyers_read_carries_the_newest_secret_and_the_storefront_keeps_none(
    storefront, registries, monkeypatch
):
    chain = ScriptedChain()
    authority = ScriptedAuthority()
    async with running(monkeypatch, chain, authority) as parties:
        listing = await offered_listing(parties)
        opened = await open_negotiation(parties, listing)
        await parties.buyer.authenticated_request(
            "POST",
            SETTLE.path(ESCROW_UID),
            role=SETTLE.role,
            operation=SETTLE.operation,
            resource=ESCROW_UID,
            body={
                "negotiation_id": opened["negotiation_id"],
                "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
                "buyer_evm_address": BUYER_WALLET,
                "chain_name": "anvil",
            },
        )
        await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
        first = await parties.buyer.get_settle_status(ESCROW_UID)
        first_secret = first.tenant_credentials["secret"]
        first_accepted = authority.accepts(first_secret)
        second = await parties.buyer.get_settle_status(ESCROW_UID)
        authority.used = True
        after_use = await parties.buyer.get_settle_status(ESCROW_UID)
        authority.unreachable = True
        with pytest.raises(StorefrontClientError) as refused:
            await parties.buyer.get_settle_status(ESCROW_UID)

    assert first_accepted
    second_secret = second.tenant_credentials["secret"]
    assert second_secret != first_secret
    assert authority.accepts(second_secret) and not authority.accepts(first_secret)
    assert "secret" not in after_use.tenant_credentials
    assert after_use.tenant_credentials["key_id"] == "ik_new"
    assert (len(authority.issuances), len(authority.repeats)) == (1, 3)
    assert refused.value.status_code == 503
    assert "key_authority_unavailable" in str(refused.value.body)
    assert b"s3cret" not in storefront.read_bytes()
