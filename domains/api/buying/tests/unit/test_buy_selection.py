"""The buy command chooses settlement per listing before capping its tries.

`--max-matches` counts sellers the buyer can settle with: a listing with no
usable settlement choice is skipped without using a try, and selection stops
once the limit is reached, so no listing past it is evaluated.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from market_core.schemas import (
    RateValue,
    SettlementOption,
    SettlementSelection,
    derive_settlement_option_id,
)

from arkhai_api_buying.buy import select_settlement_for_matches

_PARAMS = {"payee_account": "22222222-2222-4222-8222-222222222222"}


def _option(rate: int) -> SettlementOption:
    rates = [RateValue(field="amount", per="unit", value=rate)]
    return SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": "USD/2", "rates": rates},
            settlement={"schema": "arkhai.payments.v1", **(_PARAMS or {})},
        ),
        price={"asset": "USD/2", "rates": rates},
        settlement={"schema": "arkhai.payments.v1", **(dict(_PARAMS) or {})},
    )


def _listing(listing_id: str, option: SettlementOption | None) -> dict[str, Any]:
    return {
        "listing_id": listing_id,
        "accepted_escrows": [{"chain_name": "anvil", "price": "999"}],
        "settlement_options": [option.model_dump(mode="json")] if option else [],
    }


def _selection(option: SettlementOption) -> SettlementSelection:
    return SettlementSelection(
        option_id=option.option_id, settlement={"schema": option.settlement_schema}
    )


def test_unusable_listings_take_no_try_and_selection_stops_at_the_limit() -> None:
    options = {name: _option(rate) for name, rate in (("A", 100), ("B", 200), ("C", 300))}
    stale = _option(400)  # selected, but not what its listing advertises
    listings = [
        _listing("no-option", None),
        _listing("A", options["A"]),
        _listing("stale", options["B"]),
        _listing("B", options["B"]),
        _listing("C", options["C"]),
    ]
    proposals = {
        "no-option": None,
        "A": _selection(options["A"]),
        "stale": _selection(stale),
        "B": _selection(options["B"]),
        "C": _selection(options["C"]),
    }
    evaluated: list[str] = []

    def build(match: dict[str, Any]) -> SettlementSelection | None:
        evaluated.append(match["listing_id"])
        return proposals[match["listing_id"]]

    selected = select_settlement_for_matches(
        listings,
        build,
        encode_escrow_proposal=lambda _proposal: {},
        limit=2,
    )

    assert evaluated == ["no-option", "A", "stale", "B"]
    assert [match["listing_id"] for match in selected] == ["A", "B"]
    for match in selected:
        option = options[match["listing_id"]]
        # Pricing reads only the selected option, not the escrow beside it.
        assert match["settlement_options"] == [option.model_dump(mode="json")]
        assert match["accepted_escrows"] == []
        assert match["_selected_buyer_proposal"] == _selection(option)
    assert listings[1]["accepted_escrows"] == [{"chain_name": "anvil", "price": "999"}]


_OPTIONS_ONLY = json.loads(
    (Path(__file__).parents[3] / "tests" / "fixtures" / "alkahest" / "options_only_listing.json").read_text()
)


def _escrow_wire(entry: dict[str, Any]) -> dict[str, Any]:
    """An escrow proposal for ``entry``, as a buyer's escrow codec encodes one."""
    return {
        "chain_name": entry["chain_name"], "escrow_address": entry["escrow_address"],
        "literal_fields": entry["literal_fields"], "fields": {"token": entry["literal_fields"]["token"]},
        "rates": entry["rates"], "demand": entry["demand"], "expiration_unix": 1_800_000_000,
    }


def test_the_buy_command_selects_an_options_only_inference_listing() -> None:
    listing = copy.deepcopy(_OPTIONS_ONLY["listing"])
    view = _OPTIONS_ONLY["view"]
    # The option on an escrow contract no other option names.
    entry = listing["settlement_options"][3]["settlement"]["accepted_escrow"]
    proposal = object()

    def negotiation_listing(match: dict[str, Any]) -> dict[str, Any]:
        assert match == _OPTIONS_ONLY["listing"]
        return copy.deepcopy(view)

    (kept,) = select_settlement_for_matches(
        [listing],
        lambda _match: proposal,
        encode_escrow_proposal=lambda _proposal: _escrow_wire(entry),
        limit=1,
        negotiation_listing=negotiation_listing,
    )

    # The proposal resolves to its option's escrow, and the kept listing is the
    # escrow path's, carrying every option's release condition for a resume.
    assert kept["accepted_escrows"] == [entry]
    assert kept["demands"] == view["demands"]
    assert kept["_selected_buyer_proposal"] is proposal
    assert kept["settlement_options"] == listing["settlement_options"]


def test_without_the_escrow_paths_listing_an_options_only_listing_is_skipped() -> None:
    entry = _OPTIONS_ONLY["listing"]["settlement_options"][1]["settlement"]["accepted_escrow"]

    assert select_settlement_for_matches(
        [copy.deepcopy(_OPTIONS_ONLY["listing"])],
        lambda _match: object(),
        encode_escrow_proposal=lambda _proposal: _escrow_wire(entry),
        limit=1,
    ) == []


def test_a_listing_with_accepted_escrows_selects_and_keeps_as_before() -> None:
    view = copy.deepcopy(_OPTIONS_ONLY["view"])
    entry = view["accepted_escrows"][0]
    proposal = object()

    (kept,) = select_settlement_for_matches(
        [view],
        lambda _match: proposal,
        encode_escrow_proposal=lambda _proposal: _escrow_wire(entry),
        limit=1,
        negotiation_listing=lambda match: match,
    )

    assert kept == {**_OPTIONS_ONLY["view"], "accepted_escrows": [entry], "_selected_buyer_proposal": proposal}
