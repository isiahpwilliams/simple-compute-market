"""A token-priced option with no request rate is bought, and its key is issued pinned to that price and no charge.

The buyer negotiates, settles, and reads its result through the storefront's
typed client. Beyond the storefront, the chain is scripted at the Alkahest
stage's injected escrow verifier and the attestation client it is handed, and
the inference authority at its HTTP boundary, as ``deal_parties`` composes
them. Every key and address is a deterministic development value, never used
on a public network.
"""

from __future__ import annotations

from storefront_client.settlement_routes import SETTLE

from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    ScriptedChain,
    offered_listing,
    open_negotiation,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority

TOKEN_RATES = {"million_prompt_tokens": "500", "million_completion_tokens": "1500"}


async def test_a_token_priced_option_with_no_request_rate_is_bought(storefront, registries, monkeypatch):
    authority = ScriptedAuthority()
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        listing = await offered_listing(parties, "0", **TOKEN_RATES)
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
        settled = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
        status = await parties.buyer.get_settle_status(ESCROW_UID)

    assert opened["action"] == "accept"
    assert (settled.ready, settled.status, status.status) == (True, "ready", "ready")
    (option,) = listing.extra["settlement_options"]
    (body,) = authority.requests
    assert body["accepted_terms"]["price"] == option["price"]
    assert {"per": "request", "value": "0"} in body["accepted_terms"]["price"]["usage"]
    assert "request_charge" not in body
