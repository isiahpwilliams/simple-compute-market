"""The issuance projection: the served model, its quota, and the terms the key is pinned to."""

from __future__ import annotations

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
    # The charges are derived from the pinned price at settle, the request rate among them.
    assert subject.request_charge is None


def test_a_card_with_no_attestation_pins_none() -> None:
    assert issuance_projection(bound_card(), _selected()).accepted_terms["attestation"] is None


def test_two_options_of_one_listing_pin_their_own_price() -> None:
    card = bound_card()
    one, three = _selected("1"), _selected("3")

    pinned = issuance_projection(card, one), issuance_projection(card, three)

    assert [subject.accepted_terms["price"] for subject in pinned] == [
        one.price.model_dump(mode="json"), three.price.model_dump(mode="json"),
    ]
    assert pinned[0].terms_digest != pinned[1].terms_digest


def test_without_a_selected_option_nothing_is_pinned() -> None:
    # Publication reads only the subject's service and resource.
    subject = issuance_projection(bound_card())

    assert (subject.service, subject.resource_id) == ("stub-instruct", "svc-quota")
    assert (subject.accepted_terms, subject.terms_digest, subject.request_charge) == (None, None, None)


def test_a_token_priced_option_with_no_request_rate_is_pinned_with_no_charge() -> None:
    selected = _selected("0", million_prompt_tokens="500", million_completion_tokens="1500")

    subject = issuance_projection(bound_card(), selected)

    assert subject.accepted_terms["price"] == selected.price.model_dump(mode="json")
    assert subject.request_charge is None


def test_two_listings_of_one_model_under_different_served_names_project_different_services() -> None:
    first = issuance_projection(bound_card(served_model_name="stub-instruct"), _selected())
    second = issuance_projection(bound_card(served_model_name="stub-instruct-long"), _selected())

    assert first.service != second.service
