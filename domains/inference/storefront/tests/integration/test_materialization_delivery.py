"""An inference option bought through its escrow, and the public result pinned to it.

The purchases run through the storefront's lifespan and its typed client, the
chain scripted at the Alkahest stage's injected escrow verifier and the
inference authority at its HTTP boundary, as ``deal_parties`` composes them.
The delivery runs the storefront's fulfillment over a migrated database from
verified evidence naming the option the Agreement selected, the authority
scripted at its HTTP boundary, as the issuance request's tests do. Every key and address is a deterministic
development value, never used on a public network.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

import pytest
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_inference.schema import InferenceMaterialization
from market_core.schemas import SettlementOption
from storefront_client import StorefrontClientError

from inference_storefront import container
from inference_storefront.container import storefront_sqlite_client
from inference_storefront.migrate import CHAIN
from inference_storefront.services.fulfillment_service import fulfill_inference_obligation
from tests.cards import bound_card, escrow_option
from tests.integration.deal_parties import (
    ScriptedChain,
    offered_listing,
    open_negotiation,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority, evidence


def _canonical(value: Any) -> Any:
    """``value`` as plain JSON, as the seller encodes the record it hashes."""
    if hasattr(value, "model_dump"):
        return _canonical(value.model_dump(mode="json", exclude_none=True))
    if isinstance(value, dict):
        return {str(key): _canonical(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    return value


def _digest(record: dict[str, Any]) -> str:
    encoded = json.dumps(
        _canonical(record), ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def test_an_inference_option_is_bought_through_its_escrow(storefront, registries, monkeypatch):
    async with running(monkeypatch, ScriptedChain(), ScriptedAuthority()) as parties:
        listing = await offered_listing(parties)
        opened = await open_negotiation(parties, listing)
        stored = await container.resolved_sqlite_client.load_listing(listing_id=listing.listing_id)

    assert opened["action"] == "accept"
    agreement = json.loads(base64.b64decode(opened["agreement_bytes"]))
    (option,) = listing.extra["settlement_options"]
    # The Agreement records the listing's option, its usage rates among its price.
    assert SettlementOption.model_validate(agreement["settlement"]) == SettlementOption.model_validate(option)
    assert {"per": "request", "value": "3"} in agreement["settlement"]["price"]["usage"]
    # The stored listing is the published record, with no escrow of its own,
    # and the Agreement hashes it, not the escrows the seller negotiates against.
    assert not stored.get("accepted_escrows")
    assert not stored.get("demands")
    assert agreement["listing_hash"] == _digest(stored)


async def test_a_proposal_naming_an_escrow_no_option_offers_is_refused_with_nothing_recorded(
    storefront, registries, monkeypatch
):
    async with running(monkeypatch, ScriptedChain(), ScriptedAuthority()) as parties:
        listing = await offered_listing(parties)
        (option,) = listing.extra["settlement_options"]
        escrow = option["settlement"]["accepted_escrow"]
        elsewhere = {
            **option,
            "settlement": {
                **option["settlement"],
                "accepted_escrow": {**escrow, "escrow_address": "0x" + "86" * 20},
            },
        }
        with pytest.raises(StorefrontClientError) as refused:
            await open_negotiation(parties, listing, offered=elsewhere)
        threads = await parties.admin.list_negotiations(listing.listing_id)

    assert "escrow_not_in_accepted_set" in str(refused.value)
    assert threads.negotiations == []


async def test_the_public_result_carries_the_option_the_agreement_selected(tmp_path):
    accepted = escrow_option("3")
    authority = ScriptedAuthority()
    migrate_storefront_database(CHAIN, tmp_path / "storefront.db")

    result = await fulfill_inference_obligation(
        evidence=evidence(bound_card(), accepted),
        db=storefront_sqlite_client(str(tmp_path / "storefront.db")),
        credits_client=authority.client(),
    )

    extension = result["public_extension"]
    materialization = InferenceMaterialization.model_validate(extension["materialization"])
    assert materialization.settlement_option == SettlementOption.model_validate(accepted)
    assert (materialization.mechanism, materialization.escrow_uid) == ("alkahest.v1", ESCROW_UID)
    assert materialization.fulfillment_id == result["fulfillment_uid"]
    assert materialization.key_id == "ik_new"
    assert "s3cret" not in str(extension)
    # The key's charges are derived from the pinned price at settle: no charge is pinned.
    assert "request_charge" not in authority.requests[0]
