"""The escrow's negotiation parts: the opening's proposal step, the accepted artifacts, and an options-only listing's view."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from market_alkahest import ALKAHEST_MECHANISM_ID
from market_alkahest.alkahest import get_recipient_arbiter
from market_alkahest.dev_chain import anvil_address_book_path
from market_alkahest.proposals import ReleaseConditionError
from market_core.schemas import derive_settlement_option_id
from market_negotiation_runtime import OfferUnfulfillableError

from arkhai_api_selling_alkahest.listing_view import (
    UnbuyablePair,
    negotiation_listing,
    unbuyable_option_pairs,
)
from arkhai_api_selling_alkahest.negotiation import (
    AlkahestEscrowAcceptance,
    accepted_escrow_artifacts,
    accepted_escrow_proposal,
)
from tests.bundles import BUYER, SELLER

# Placeholder development addresses, never used on a public network.
TOKEN = "0x" + "01" * 20
ESCROW = "0x" + "11" * 20
SELLER_WALLET = "0x" + "33" * 20
PATHS = {"anvil": str(anvil_address_book_path())}
CONDITION = {
    "chain_name": "anvil",
    "arbiter": get_recipient_arbiter("anvil", config_path=PATHS["anvil"]),
    "demand_data": {"recipient": SELLER_WALLET},
}
ACCEPTED_ESCROWS = [{
    "chain_name": "anvil", "escrow_address": ESCROW, "literal_fields": {"token": TOKEN},
    "rates": [{"field": "amount", "per": "token", "value": "100"}],
}]


def _proposal(**overrides):
    return {
        "chain_name": "anvil", "escrow_address": ESCROW, "fields": {"token": TOKEN, "amount": 300},
        "literal_fields": {"token": TOKEN}, "rates": [{"field": "amount", "per": "token", "value": "100"}],
        "demand": CONDITION, "expiration_unix": 1_800_000_000, **overrides,
    }


def test_the_opening_proposal_is_canonicalized_against_the_listings_escrows():
    canonical = accepted_escrow_proposal(_proposal(), ACCEPTED_ESCROWS)

    assert canonical["escrow_address"] == ESCROW
    assert canonical["fields"]["token"] == TOKEN


def test_the_accepted_artifacts_settle_under_the_listings_condition_between_the_parties():
    artifacts = accepted_escrow_artifacts(
        buyer_principal=BUYER, seller_principal=SELLER.identity, proposal=_proposal(),
        listing={"accepted_escrows": ACCEPTED_ESCROWS, "demands": [CONDITION]},
        agreed_amount=300, chain_config_paths=PATHS,
    )

    plan = artifacts["settlement_plan"]
    assert plan["buyer_principal"] == BUYER.model_dump(mode="json")
    assert plan["seller_principal"] == SELLER.identity.model_dump(mode="json")
    assert all(
        obligation["payer_principal"] == BUYER.model_dump(mode="json")
        and obligation["claimant_principal"] == SELLER.identity.model_dump(mode="json")
        for obligation in plan["obligations"]
    )
    assert artifacts["settlement_selection"]["settlement"] == {"schema": ALKAHEST_MECHANISM_ID}
    assert artifacts["_agreement_settlement_option"]["price"]["asset"] == TOKEN


def test_the_accepted_artifacts_refuse_a_listing_authorizing_no_condition():
    with pytest.raises(ReleaseConditionError, match="release_condition_not_advertised"):
        accepted_escrow_artifacts(
            buyer_principal=BUYER, seller_principal=SELLER.identity, proposal=_proposal(),
            listing={"accepted_escrows": ACCEPTED_ESCROWS, "demands": []},
            agreed_amount=300, chain_config_paths=PATHS,
        )


def test_an_acceptance_the_kit_refuses_is_unfulfillable_before_anything_is_recorded():
    acceptance = SimpleNamespace(
        buyer_principal=BUYER, seller_principal=SELLER.identity, pinned_proposal=_proposal(),
        negotiated_scalar=300, uses_scalar_amount=True,
        listing_record={"accepted_escrows": ACCEPTED_ESCROWS, "demands": []},
    )
    escrow = AlkahestEscrowAcceptance(lambda: PATHS)

    with pytest.raises(OfferUnfulfillableError):
        escrow.accept(acceptance)
    with pytest.raises(OfferUnfulfillableError):
        escrow.offer(acceptance)


_OPTIONS_ONLY = json.loads(
    (Path(__file__).parents[3] / "tests" / "fixtures" / "alkahest" / "options_only_listing.json").read_text()
)


def _options_only() -> dict:
    return copy.deepcopy(_OPTIONS_ONLY["listing"])


def _alkahest_option(listing: dict, index: int) -> dict:
    return [o for o in listing["settlement_options"] if o["settlement"]["schema"] == ALKAHEST_MECHANISM_ID][index]


def _proposal_for(entry: dict, *, demand: dict | None = None) -> dict:
    return {
        "chain_name": entry["chain_name"], "escrow_address": entry["escrow_address"],
        "fields": {"token": entry["literal_fields"]["token"], "amount": 3},
        "literal_fields": entry["literal_fields"], "rates": entry["rates"],
        "demand": demand or entry["demand"], "expiration_unix": 1_800_000_000,
    }


def _acceptance(listing: dict, proposal: dict) -> SimpleNamespace:
    return SimpleNamespace(
        buyer_principal=BUYER, seller_principal=SELLER.identity, pinned_proposal=proposal,
        negotiated_scalar=3, uses_scalar_amount=True, listing_record=listing,
    )


def test_the_view_of_an_options_only_listing_is_the_fixtures():
    assert negotiation_listing(_options_only()) == _OPTIONS_ONLY["view"]


def test_the_view_reads_a_stored_listing_and_an_absent_escrow_list():
    stored = {
        **_options_only(),
        "accepted_escrows": "[]",
        "settlement_options": json.dumps(_OPTIONS_ONLY["listing"]["settlement_options"]),
    }
    absent = _options_only()
    del absent["accepted_escrows"]

    assert negotiation_listing(stored)["accepted_escrows"] == _OPTIONS_ONLY["view"]["accepted_escrows"]
    assert negotiation_listing(stored)["demands"] == _OPTIONS_ONLY["view"]["demands"]
    assert negotiation_listing(absent)["accepted_escrows"] == _OPTIONS_ONLY["view"]["accepted_escrows"]


def test_a_listing_with_accepted_escrows_is_its_own_view():
    listing = {"accepted_escrows": ACCEPTED_ESCROWS, "demands": [CONDITION]}
    view = _OPTIONS_ONLY["view"]

    assert negotiation_listing(listing) is listing
    assert negotiation_listing(view) is view
    assert AlkahestEscrowAcceptance(lambda: PATHS).negotiation_listing(listing) is listing


def test_an_inference_option_is_bought_through_its_escrow():
    listing = _options_only()
    option = _alkahest_option(listing, 1)

    artifacts = AlkahestEscrowAcceptance(lambda: PATHS).accept(
        _acceptance(listing, _proposal_for(option["settlement"]["accepted_escrow"]))
    )

    # The plan releases under that option's own release condition: its
    # arbiter, and its recipient encoded as the escrow's demand.
    demand = option["settlement"]["accepted_escrow"]["demand"]
    (obligation,) = artifacts["settlement_plan"]["obligations"]
    data = obligation["params"]["obligation_data"]
    assert data["arbiter"] == demand["arbiter"]
    assert data["demand"] == "0x" + demand["demand_data"]["recipient"][2:].rjust(64, "0")
    # The Agreement's settlement is the listing's option, usage rates and all.
    assert artifacts["_agreement_settlement_option"] == option
    assert artifacts["settlement_selection"]["option_id"] == option["option_id"]
    # The record the acceptance was handed is unchanged.
    assert listing == _OPTIONS_ONLY["listing"]


def test_two_options_differing_only_in_release_condition_are_matched_apart():
    listing = _options_only()
    first, second = _alkahest_option(listing, 0), _alkahest_option(listing, 1)
    escrow = AlkahestEscrowAcceptance(lambda: PATHS)

    for option in (first, second):
        artifacts = escrow.accept(_acceptance(listing, _proposal_for(option["settlement"]["accepted_escrow"])))
        assert artifacts["_agreement_settlement_option"]["option_id"] == option["option_id"]


def test_a_proposal_matching_two_options_is_refused_before_anything_is_recorded():
    listing = _options_only()
    twin = copy.deepcopy(_alkahest_option(listing, 0))
    twin["price"]["usage"][2]["value"] = "7"
    twin["option_id"] = derive_settlement_option_id(price=twin["price"], settlement=twin["settlement"])
    listing["settlement_options"].append(twin)

    with pytest.raises(OfferUnfulfillableError, match="escrow_option_ambiguous"):
        AlkahestEscrowAcceptance(lambda: PATHS).accept(
            _acceptance(listing, _proposal_for(twin["settlement"]["accepted_escrow"]))
        )


def test_an_escrow_under_another_options_release_condition_is_refused():
    listing = _options_only()
    other_contract = _alkahest_option(listing, 2)["settlement"]["accepted_escrow"]
    other_condition = _alkahest_option(listing, 1)["settlement"]["accepted_escrow"]["demand"]

    with pytest.raises(OfferUnfulfillableError, match="escrow_not_in_accepted_set"):
        AlkahestEscrowAcceptance(lambda: PATHS).accept(
            _acceptance(listing, _proposal_for(other_contract, demand=other_condition))
        )


def test_with_accepted_escrows_the_agreement_records_the_option_built_from_the_proposal():
    listing = {"accepted_escrows": ACCEPTED_ESCROWS, "demands": [CONDITION]}

    artifacts = AlkahestEscrowAcceptance(lambda: PATHS).accept(_acceptance(listing, _proposal()))

    option = artifacts["_agreement_settlement_option"]
    assert option["price"] == {"asset": TOKEN, "rates": []}
    assert option["settlement"]["accepted_escrow"] == artifacts["accepted_escrow_proposal"]


def _entry_option(*, chain: str = "anvil", escrow: str = ESCROW, token: str = TOKEN, demand: dict = CONDITION, request: str = "1") -> dict:
    price = {"asset": token, "rates": [{"field": "amount", "per": "credit", "value": "1"}], "usage": [{"per": "request", "value": request}]}
    settlement = {"schema": ALKAHEST_MECHANISM_ID, "accepted_escrow": {
        "chain_name": chain, "escrow_address": escrow, "literal_fields": {"token": token},
        "rates": price["rates"], "demand": {**demand, "chain_name": chain},
    }}
    return {"option_id": derive_settlement_option_id(price=price, settlement=settlement), "price": price, "settlement": settlement}


def test_the_unbuyable_pairs_are_named_and_buyable_options_pass():
    other_token = "0x" + "02" * 20
    other_recipient = {**CONDITION, "demand_data": {"recipient": "0x" + "44" * 20}}
    shared_contract = (_entry_option(), _entry_option(token=other_token))
    indistinguishable = (_entry_option(request="1"), _entry_option(request="3"))

    assert unbuyable_option_pairs(shared_contract) == [
        UnbuyablePair(shared_contract[0]["option_id"], shared_contract[1]["option_id"], "escrow_contract_shared")
    ]
    assert unbuyable_option_pairs(indistinguishable) == [
        UnbuyablePair(indistinguishable[0]["option_id"], indistinguishable[1]["option_id"], "escrow_indistinguishable")
    ]
    # Release models on one clause, one token on two chains, and the fixture's options.
    other_arbiter = {**CONDITION, "arbiter": "0x" + "55" * 20}
    assert unbuyable_option_pairs((_entry_option(), _entry_option(demand=other_recipient))) == []
    assert unbuyable_option_pairs((_entry_option(), _entry_option(demand=other_arbiter))) == []
    assert unbuyable_option_pairs((_entry_option(), _entry_option(chain="devnet"))) == []
    assert unbuyable_option_pairs(_OPTIONS_ONLY["listing"]["settlement_options"]) == []
