"""A seller reprices between acceptance and fulfillment; the key carries the terms the buyer accepted.

The buyer negotiates, settles, and reads its result through the storefront's
typed client, and the seller reprices through its own. Beyond the storefront,
the chain is scripted at the Alkahest stage's injected escrow verifier and the
attestation client it is handed, and the inference authority at its HTTP
boundary; the quota site and registries are the other integration tests'.
Every key and address is a deterministic development value, never used on a
public network.
"""

from __future__ import annotations

from arkhai_api.issuance import accepted_terms_digest
from arkhai_inference.listings import InferenceModelCard, accepted_terms
from arkhai_inference.schema import InferenceMaterialization
from market_core.schemas import SettlementOption
from storefront_client.settlement_routes import SETTLE

from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    QUANTITY,
    ScriptedChain,
    open_negotiation,
    offered_listing,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority


async def test_the_key_is_issued_on_the_accepted_terms_after_the_seller_reprices(
    storefront, registries, monkeypatch
):
    chain = ScriptedChain()
    authority = ScriptedAuthority()
    async with running(monkeypatch, chain, authority) as parties:
        accepted_listing = await offered_listing(parties)
        opened = await open_negotiation(parties, accepted_listing)
        assert opened["action"] == "accept"

        # The seller reprices through its offer: the next derivation pass
        # republishes the listing's option at the new request rate, so only
        # the Agreement still holds 3.
        repriced = await offered_listing(parties, "9")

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

    assert (settled.ready, settled.status) == (True, "ready")
    (accepted_option,) = accepted_listing.extra["settlement_options"]
    (repriced_option,) = repriced.extra["settlement_options"]
    assert {"per": "request", "value": "9"} in repriced_option["price"]["usage"]
    assert repriced_option["option_id"] != accepted_option["option_id"]
    assert repriced.listing_id == accepted_listing.listing_id
    # Verified against the plan committed at acceptance, which the reprice
    # does not touch.
    (verified,) = chain.verified_against
    assert verified["obligations"]
    (body,) = authority.requests
    selected = SettlementOption.model_validate(accepted_option)
    terms = accepted_terms(InferenceModelCard.model_validate(accepted_listing.listing_resource), selected)
    assert body["accepted_terms"] == terms
    assert body["terms_digest"] == accepted_terms_digest(terms)
    assert "request_charge" not in body
    assert body["quantity"] == QUANTITY
    assert chain.attestations == [ESCROW_UID]
    assert status.status == "ready"
    materialization = InferenceMaterialization.model_validate(
        status.tenant_credentials["materialization"]
    )
    assert materialization.settlement_option == selected
    assert materialization.listing_resource.model_dump(mode="json") == accepted_listing.listing_resource
