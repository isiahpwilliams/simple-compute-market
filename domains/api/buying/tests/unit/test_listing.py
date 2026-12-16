"""The listing view's rows of each option's usage rates."""

from __future__ import annotations

import json

from arkhai_api_buying.listing import usage_rows

ASSET = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"


def _option(option_id: str, usage: list[dict[str, str]] | None) -> dict:
    price = {"asset": ASSET, "rates": [{"field": "amount", "per": "credit", "value": "1"}]}
    if usage is not None:
        price["usage"] = usage
    return {"option_id": option_id, "price": price}


def test_each_option_stating_usage_rates_gets_a_row_of_them_exactly():
    listing = {
        "settlement_options": [
            _option("a" * 64, [{"per": "million_prompt_tokens", "value": "7.5"}, {"per": "request", "value": "1"}]),
            _option("b" * 64, [{"per": "request", "value": "100000000000000000000"}]),
        ]
    }

    assert usage_rows(listing) == [
        ("Usage rates (aaaaaaaaaaa…)", f"7.5 per million_prompt_tokens, 1 per request, in {ASSET}"),
        ("Usage rates (bbbbbbbbbbb…)", f"100000000000000000000 per request, in {ASSET}"),
    ]


def test_an_option_without_usage_rates_and_a_listing_without_options_show_none():
    assert usage_rows({"settlement_options": [_option("c" * 64, None)]}) == []
    assert usage_rows({}) == []


def test_options_stored_as_text_are_read():
    listing = {"settlement_options": json.dumps([_option("d" * 64, [{"per": "request", "value": "2"}])])}

    assert usage_rows(listing) == [("Usage rates (ddddddddddd…)", f"2 per request, in {ASSET}")]
