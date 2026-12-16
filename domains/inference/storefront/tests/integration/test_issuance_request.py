"""The issuance request the storefront sends carries the accepted terms, their digest and the label, and no charge.

The terms are the selected option's price with the accepted card's attestation;
a key's charges are derived from that price at settle, so none is pinned.
"""

from __future__ import annotations

import pytest
from arkhai_api.issuance import accepted_terms_digest, issuance_request_digest
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.listings import InferenceModelCard, accepted_terms
from market_core.schemas import SettlementOption

from inference_storefront.container import storefront_sqlite_client
from inference_storefront.migrate import CHAIN
from inference_storefront.services.fulfillment_service import fulfill_inference_obligation
from tests.cards import bound_card, escrow_option
from tests.integration.issuance_authority import IssuanceRequest, ScriptedAuthority, evidence


async def test_the_request_pins_the_selected_option_under_the_inference_label(tmp_path):
    card = bound_card()
    selected = escrow_option("3")
    authority = ScriptedAuthority()
    migrate_storefront_database(CHAIN, tmp_path / "storefront.db")

    result = await fulfill_inference_obligation(
        evidence=evidence(card, selected),
        db=storefront_sqlite_client(str(tmp_path / "storefront.db")),
        credits_client=authority.client(),
    )

    assert result["status"] == "fulfilled"
    (body,) = authority.requests
    terms = accepted_terms(InferenceModelCard.model_validate(card), SettlementOption.model_validate(selected))
    assert body["schema"] == INFERENCE_LABEL.issuance_request_schema
    assert body["fulfillment_id"].startswith("inference-fulfillment.v1")
    assert (body["service"], body["resource_id"]) == ("stub-instruct", "svc-quota")
    assert body["accepted_terms"] == terms
    assert body["terms_digest"] == accepted_terms_digest(terms)
    assert "request_charge" not in body
    request = IssuanceRequest.model_validate(body)
    assert body["request_digest"] == issuance_request_digest(INFERENCE_LABEL, request)


async def test_evidence_naming_no_selected_option_issues_nothing(tmp_path):
    # No key may be issued that pins no price, which the meter would have nothing to charge by.
    stored = evidence(bound_card(), escrow_option("3"))
    del stored.evidence["delivery"]["settlement_option"]
    authority = ScriptedAuthority()
    migrate_storefront_database(CHAIN, tmp_path / "storefront.db")

    with pytest.raises(ValueError, match="names no selected settlement option"):
        await fulfill_inference_obligation(
            evidence=stored,
            db=storefront_sqlite_client(str(tmp_path / "storefront.db")),
            credits_client=authority.client(),
        )

    assert authority.requests == []
