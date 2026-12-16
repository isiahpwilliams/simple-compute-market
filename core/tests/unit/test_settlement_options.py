from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_core.schemas import (
    Agreement,
    PriceBasis,
    RateValue,
    SettlementOption,
    SettlementPrice,
    SettlementSelection,
    UsageRate,
    agreed_price,
    derive_settlement_option_id,
)


def _option() -> SettlementOption:
    rates = [RateValue(field="amount", per="hour", value=125)]
    params = {
        "account_ref": "account-1",
        "funds_flow": "separate_charges_transfers",
        "funding_profile": "card.v1",
        "interaction": "interactive",
        "condition": {"protocol": "arkhai.condition.v1"},
    }
    option_id = derive_settlement_option_id(
        price={"asset": "usd", "rates": rates},
        settlement={"schema": "example.payment.v1", **(params or {})},
    )
    return SettlementOption(
        option_id=option_id,
        price={"asset": "usd", "rates": rates},
        settlement={"schema": "example.payment.v1", **(params or {})},
    )


def test_settlement_option_identity_is_canonical_and_stable() -> None:
    first = _option()
    second = SettlementOption.model_validate(first.model_dump())
    assert first.option_id == second.option_id
    assert first.option_id == first.option_id.lower()
    assert len(first.option_id) == 64


def test_settlement_option_rejects_payload_drift() -> None:
    raw = _option().model_dump()
    raw["price"]["asset"] = "eur"
    with pytest.raises(ValidationError, match="canonical payload"):
        SettlementOption.model_validate(raw)


def _accepted(option: SettlementOption) -> Agreement:
    return Agreement(
        negotiation_id="neg-1", listing_id="listing-1", listing_hash="0" * 64,
        buyer={"scheme": "ed25519", "identifier": "buyer"},
        seller={"scheme": "ed25519", "identifier": "seller"},
        settlement=option, amount=250, asset="usd", duration_seconds=7200,
        start_utc="2026-01-01T00:00:00Z", accepted_at="2026-01-01T00:00:00Z",
    )


def _total(_option: SettlementOption) -> PriceBasis:
    return PriceBasis(unit="total")


def test_an_acceptance_bound_listing_must_hold_the_exact_selected_option() -> None:
    option = _option()
    agreement = _accepted(option)
    listing = {"listing_id": "listing-1", "settlement_options": [option.model_dump(mode="json")]}
    assert agreed_price(agreement, listing, project_billing=_total).amount == 250
    # A registry record names its listing ``id``.
    record = {"id": "listing-1", "settlement_options": listing["settlement_options"]}
    assert agreed_price(agreement, record, project_billing=_total).amount == 250
    with pytest.raises(ValueError, match="identity differs"):
        agreed_price(agreement, {**listing, "listing_id": "listing-2"}, project_billing=_total)
    with pytest.raises(ValueError, match="exact selected option"):
        agreed_price(agreement, {**listing, "settlement_options": []}, project_billing=_total)
    repriced = option.model_dump(mode="json")
    repriced["price"]["rates"][0]["value"] = "126"
    repriced.pop("option_id")
    repriced["option_id"] = derive_settlement_option_id(**repriced)
    with pytest.raises(ValueError, match="exact selected option"):
        agreed_price(agreement, {**listing, "settlement_options": [repriced]}, project_billing=_total)


def test_settlement_selection_is_exact_and_expiry_bounded() -> None:
    option = _option()
    selection = SettlementSelection(
        option_id=option.option_id,
        settlement={"schema": option.settlement_schema},
        expiration_unix=2_000_000_000,
    )
    assert selection.option_id == option.option_id


# The ID ``_option()`` hashed to under the price model ``marketplace-v0.4.0``
# shipped, which had no ``usage`` list, and its serialized form then.
_RELEASED_OPTION_ID = "c4bffde945b87f7418f84881dc5c91548573d86d6f9c28a30bc306191dca4229"
_RELEASED_PRICE = {"asset": "usd", "rates": [{"field": "amount", "per": "hour", "value": "125"}]}

_USAGE = [
    {"per": "million_prompt_tokens", "value": "7.5"},
    {"per": "million_completion_tokens", "value": "150000000000000000"},
]


def _priced(usage: list[dict[str, str]] | None) -> SettlementOption:
    price: dict[str, object] = {"asset": "usd", "rates": [RateValue(field="amount", per="credit", value=1)]}
    if usage is not None:
        price["usage"] = usage
    settlement = {"schema": "example.payment.v1"}
    return SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement),
        price=price,
        settlement=settlement,
    )


def test_an_option_without_usage_rates_serializes_and_hashes_as_released() -> None:
    option = _option()
    dumped = option.model_dump(mode="json")
    assert option.option_id == _RELEASED_OPTION_ID
    assert dumped["price"] == _RELEASED_PRICE
    assert "usage" not in dumped["price"]
    # An empty list is the same statement as an absent one.
    assert _priced([]).option_id == _priced(None).option_id
    assert "usage" not in _priced([]).model_dump(mode="json")["price"]


def test_usage_rates_are_part_of_the_option_identity() -> None:
    with_usage = _priced(_USAGE)
    assert with_usage.option_id != _priced(None).option_id
    changed = [dict(_USAGE[0]), {**_USAGE[1], "value": "150000000000000001"}]
    assert _priced(changed).option_id != with_usage.option_id
    # The ID hashes the decimal text the seller stated.
    dumped = with_usage.model_dump(mode="json")
    assert dumped["price"]["usage"] == _USAGE
    assert SettlementOption.model_validate(dumped).option_id == with_usage.option_id
    drifted = {**dumped, "price": {**dumped["price"], "usage": changed}}
    with pytest.raises(ValidationError, match="canonical payload"):
        SettlementOption.model_validate(drifted)


def test_a_priced_option_states_usage_rates_inside_its_price() -> None:
    plain = _option()
    body = plain.model_dump(mode="json", exclude={"option_id"})
    body["lifecycle"] = {"delivery_deadline_seconds": 1200}
    without = SettlementOption(option_id=derive_settlement_option_id(**body), **body)
    body["price"]["usage"] = [*_USAGE, {"per": "request", "value": "0"}]
    option = SettlementOption(option_id=derive_settlement_option_id(**body), **body)
    assert option.price is not None
    assert [entry.per for entry in option.price.usage] == [
        "million_prompt_tokens", "million_completion_tokens", "request",
    ]
    assert set(option.model_dump(mode="json")["price"]) == {"asset", "rates", "usage"}
    # Usage rates fill no rate slot, and the settlement and lifecycle read as without them.
    assert option.price_rates == without.price_rates
    assert option.price_asset == without.price_asset
    assert option.settlement_schema == without.settlement_schema
    assert option.settlement_params == without.settlement_params
    assert option.lifecycle == without.lifecycle


@pytest.mark.parametrize(
    "entry",
    [
        {"per": "request", "value": 1},
        {"per": "request", "value": 7.5},
        {"per": "request", "value": "-1"},
        {"per": "request", "value": "+1"},
        {"per": "request", "value": "1e3"},
        {"per": "request", "value": "1E3"},
        {"per": "request", "value": "1."},
        {"per": "request", "value": ".5"},
        {"per": "request", "value": "01"},
        {"per": "request", "value": " 1"},
        {"per": "request", "value": ""},
        {"per": "request", "value": True},
        {"per": "request", "value": None},
        {"per": "Request", "value": "1"},
        {"per": "", "value": "1"},
        {"per": "request", "value": "1", "field": "amount"},
    ],
)
def test_a_malformed_usage_entry_is_refused(entry: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        UsageRate.model_validate(entry)
    with pytest.raises(ValidationError):
        SettlementPrice.model_validate({"asset": "usd", "usage": [entry]})


def test_a_null_usage_list_is_refused() -> None:
    with pytest.raises(ValidationError):
        SettlementPrice.model_validate({"asset": "usd", "usage": None})


def test_a_usage_unit_stated_twice_is_refused() -> None:
    with pytest.raises(ValidationError, match="more than once"):
        SettlementPrice.model_validate(
            {"asset": "usd", "usage": [{"per": "request", "value": "1"}, {"per": "request", "value": "2"}]}
        )
