"""The values inference contributes to the selling library."""

from __future__ import annotations

from arkhai_api_selling.contributions import ConsumptionRule
from arkhai_api_selling.lifecycle import USAGE_LEDGER, USAGE_LEDGER_ROUTE, loop_controller
from arkhai_inference.routes import INFERENCE_ROUTE_KIND
from arkhai_inference.schema import InferenceListing

from inference_storefront.container import SELLING_CONTRIBUTIONS, STOREFRONT_LOOPS
from inference_storefront.issuance import issuance_projection
from inference_storefront.materialization import public_result_extension
from inference_storefront.model_card import SERVED_FACTS
from inference_storefront.usage_reporting import USAGE_REPORTING
from inference_storefront.utils.config import capacity_poll_interval


def test_the_bundle_carries_inference_values() -> None:
    contributions = SELLING_CONTRIBUTIONS
    assert contributions.label.name == "inference"
    assert contributions.label.fulfillment_id_prefix == "inference-fulfillment.v1"
    assert contributions.kind == "inference.v1"
    assert contributions.offering_mode == "inference"
    assert contributions.contribution_id == "inference"
    assert contributions.table_prefix == "inference"
    assert contributions.listing_schema is InferenceListing
    assert contributions.consumption_rule is ConsumptionRule.FIXED_PER_REQUEST
    assert contributions.refusal_noun == "inference"


def test_the_bundle_composes_the_inference_hooks() -> None:
    contributions = SELLING_CONTRIBUTIONS
    assert contributions.issuance_projection is issuance_projection
    # The option guard reads compiled options, so it wraps the settlement
    # terms rather than standing among the card's publication guards; the
    # derivation's refusals in test_option_guard_refusal show it composed.
    assert contributions.publication_guards == ()
    assert contributions.public_result_extension is public_result_extension
    assert contributions.acceptance_hook is None


def test_the_bundle_derives_its_listings_from_inference_routes() -> None:
    route_publication = SELLING_CONTRIBUTIONS.route_publication
    assert route_publication is not None
    assert route_publication.view_kind == INFERENCE_ROUTE_KIND
    assert route_publication.identity_field == "served_model_name"
    assert route_publication.served_facts == SERVED_FACTS


def test_the_bundle_meters_usage_and_its_ledgers_loop_is_stepped_and_timed_like_the_others() -> None:
    steps, timers = loop_controller(), loop_controller()

    STOREFRONT_LOOPS.register_steps(steps)
    intervals = STOREFRONT_LOOPS.register_loops(timers)

    assert SELLING_CONTRIBUTIONS.usage_reporting is USAGE_REPORTING
    assert steps.step_routes()[USAGE_LEDGER_ROUTE] == USAGE_LEDGER
    assert intervals[USAGE_LEDGER] == capacity_poll_interval()
