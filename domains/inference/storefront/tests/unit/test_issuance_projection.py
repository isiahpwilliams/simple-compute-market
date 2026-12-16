"""The issuance projection: the served model, its quota, and the terms the key is pinned to."""

from __future__ import annotations

import pytest
from arkhai_api.issuance import accepted_terms_digest
from market_core.schemas import SettlementOption

from inference_storefront.issuance import issuance_projection
from tests.cards import bound_card, option

ATTESTATION = {"kind": "example.v1", "schema_version": 1, "payload": {"claim": "x"}}


def _selected(request: str = "3", **rates: str) -> SettlementOption:
    return SettlementOption.model_validate(option(request, **rates))


def test_the_subject_names_the_served_model_and_its_quota_and_no_address() -> None:
    subject = issuance_projection(bound_card(), _selected())

    assert subject.service == "stub-instruct"
    assert subject.resource_id == "svc-quota"
    assert not hasattr(subject, "endpoint")


def test_the_accepted_terms_are_the_selected_options_price_and_the_cards_attestation() -> None:
    selected = _selected()

    subject = issuance_projection(bound_card(attestation=ATTESTATION), selected)

    assert subject.accepted_terms == {
        "price": selected.price.model_dump(mode="json"),
        "attestation": ATTESTATION,
    }
    assert subject.terms_digest == accepted_terms_digest(dict(subject.accepted_terms))
    assert subject.request_charge == 3


def test_a_card_with_no_attestation_pins_none() -> None:
    assert issuance_projection(bound_card(), _selected()).accepted_terms["attestation"] is None


def test_two_options_of_one_listing_pin_their_own_price_and_request_rate() -> None:
    card = bound_card()

    one, three = issuance_projection(card, _selected("1")), issuance_projection(card, _selected("3"))

    assert (one.request_charge, three.request_charge) == (1, 3)
    assert one.accepted_terms["price"] != three.accepted_terms["price"]
    assert one.terms_digest != three.terms_digest


def test_a_request_rate_beyond_the_json_safe_range_is_pinned_exactly() -> None:
    assert issuance_projection(bound_card(), _selected(str(10**16))).request_charge == 10**16


def test_without_a_selected_option_nothing_is_pinned() -> None:
    # Publication reads only the subject's service and resource.
    subject = issuance_projection(bound_card())

    assert (subject.service, subject.resource_id) == ("stub-instruct", "svc-quota")
    assert (subject.accepted_terms, subject.terms_digest, subject.request_charge) == (None, None, None)


def test_an_option_that_is_not_request_priced_is_not_pinned() -> None:
    with pytest.raises(ValueError, match="million_completion_tokens"):
        issuance_projection(bound_card(), _selected("1", million_completion_tokens="2"))


def test_two_listings_of_one_model_under_different_served_names_project_different_services() -> None:
    first = issuance_projection(bound_card(served_model_name="stub-instruct"), _selected())
    second = issuance_projection(bound_card(served_model_name="stub-instruct-long"), _selected())

    assert first.service != second.service
