from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_alkahest.schemas import (
    EscrowProposal,
    accepted_demands,
    match_accepted_escrow,
    normalize_proposal_against_accepted_escrows,
    primary_rate_value,
)
from market_core.schemas import SettlementOption, derive_settlement_option_id


_ESCROW = "0x" + "11" * 20
_OTHER_ESCROW = "0x" + "22" * 20
_TOKEN = "0x" + "aa" * 20


def _proposal(**overrides) -> EscrowProposal:
    data = {
        "chain_name": "anvil",
        "escrow_address": _ESCROW,
        "fields": {"amount": 100},
        "expiration_unix": 1_800_000_000,
    }
    data.update(overrides)
    return EscrowProposal(**data)


def test_match_accepted_escrow_matches_chain_and_address_case_insensitively() -> None:
    accepted = [
        {"chain_name": "base", "escrow_address": _ESCROW},
        {"chain_name": "anvil", "escrow_address": _ESCROW.upper()},
    ]

    assert match_accepted_escrow(accepted, _proposal()) is accepted[1]


def test_match_accepted_escrow_returns_none_when_no_shape_matches() -> None:
    accepted = [{"chain_name": "anvil", "escrow_address": _OTHER_ESCROW}]

    assert match_accepted_escrow(accepted, _proposal()) is None


def test_normalize_merges_listing_literals_and_rates() -> None:
    accepted = [{
        "chain_name": "anvil",
        "escrow_address": _ESCROW,
        "literal_fields": {"token": _TOKEN, "recipient": "0xSeller"},
        "rates": [{"field": "amount", "per": "hour", "value": "500"}],
    }]
    proposal = _proposal(literal_fields={"recipient": "0xOverride"})

    normalized = normalize_proposal_against_accepted_escrows(
        proposal=proposal,
        accepted_escrows=accepted,
    )

    assert normalized is not None
    assert normalized.literal_fields == {
        "token": _TOKEN,
        "recipient": "0xOverride",
    }
    assert [rate.model_dump() for rate in normalized.rates or []] == [
        {"field": "amount", "per": "hour", "value": "500"}
    ]


def test_normalize_preserves_proposal_rates_when_present() -> None:
    accepted = [{
        "chain_name": "anvil",
        "escrow_address": _ESCROW,
        "literal_fields": {"token": _TOKEN},
        "rates": [{"field": "amount", "per": "hour", "value": "500"}],
    }]
    proposal = _proposal(rates=[{"field": "amount", "per": "hour", "value": "100"}])

    normalized = normalize_proposal_against_accepted_escrows(
        proposal=proposal,
        accepted_escrows=accepted,
    )

    assert normalized is not None
    assert [rate.model_dump() for rate in normalized.rates or []] == [
        {"field": "amount", "per": "hour", "value": "100"}
    ]


def test_normalize_returns_original_proposal_when_no_match() -> None:
    proposal = _proposal()

    assert normalize_proposal_against_accepted_escrows(
        proposal=proposal,
        accepted_escrows=[{"chain_name": "anvil", "escrow_address": _OTHER_ESCROW}],
    ) is proposal


def test_proposal_uses_singular_selected_demand() -> None:
    demand = {"arbiter": "0x" + "33" * 20, "demand_data": {"recipient": _TOKEN}}

    proposal = _proposal(demand=demand)

    assert accepted_demands(proposal) == [demand]


def test_deprecated_proposal_demands_alias_allows_one_item() -> None:
    demand = {"arbiter": "0x" + "33" * 20, "demand_data": {"recipient": _TOKEN}}

    proposal = _proposal(demands=[demand])

    assert accepted_demands(proposal) == [demand]


def test_deprecated_proposal_demands_alias_rejects_multiple_items() -> None:
    demand = {"arbiter": "0x" + "33" * 20, "demand_data": {"recipient": _TOKEN}}

    with pytest.raises(ValidationError, match="at most one selected demand"):
        _proposal(demands=[demand, demand])


def _option_with_usage() -> SettlementOption:
    escrow = {
        "chain_name": "anvil",
        "escrow_address": _ESCROW,
        "literal_fields": {"token": _TOKEN},
        "rates": [{"field": "amount", "per": "credit", "value": "1"}],
    }
    body = {
        "price": {
            "asset": _TOKEN,
            "rates": [{"field": "amount", "per": "credit", "value": "1"}],
            "usage": [
                {"per": "million_prompt_tokens", "value": "150000000000000000"},
                {"per": "request", "value": "7.5"},
            ],
        },
        "settlement": {"schema": "alkahest.v1", "accepted_escrow": escrow},
    }
    return SettlementOption(option_id=derive_settlement_option_id(**body), **body)


def test_an_option_s_rate_is_read_from_its_rates_beside_usage_rates() -> None:
    # The rate reader an option reaches is the one primary_rate_value and
    # normalization share; a usage entry is not among the rates it reads.
    option = _option_with_usage()
    assert primary_rate_value(option) == 1
    assert primary_rate_value(option.model_dump(mode="json")) == 1
    rateless = {**option.model_dump(mode="json")}
    rateless["price"] = {"asset": _TOKEN, "usage": rateless["price"]["usage"]}
    assert primary_rate_value(rateless) is None
