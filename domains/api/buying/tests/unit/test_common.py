"""The unit price a listing advertises, the key disposition a buy states, and the delivered-credential panel."""

from __future__ import annotations

import io

import pytest
import typer
from rich.console import Console

from arkhai_api_buying.common import render_credentials, resolve_key_disposition
from arkhai_api_buying.credentials import Delivery
from arkhai_api_buying.listing import format_unit_price, shorten


# Deterministic development addresses for these tests only; never used on any network.
def _escrow(rates):
    return {
        "chain_name": "anvil",
        "escrow_address": "0x" + "cd" * 20,
        "literal_fields": {"token": "0x" + "ab" * 20},
        "rates": rates,
    }


def test_unit_price_reads_the_advertised_rate_and_renders_a_hidden_reserve_unpriced():
    assert format_unit_price(
        {"accepted_escrows": [_escrow([{"field": "amount", "per": "token", "value": 3}])]}
    ) == "3 / token"
    assert format_unit_price({"accepted_escrows": [_escrow([])]}) == "-"


def test_shorten_keeps_short_text_and_ellipsizes_long_text():
    assert shorten("abc", 5) == "abc"
    assert shorten("abcdef", 5) == "abcd…"


def test_key_disposition_flags():
    assert resolve_key_disposition(new_key=False, key_id=None) == ("new", None)
    assert resolve_key_disposition(new_key=True, key_id=None) == ("new", None)
    assert resolve_key_disposition(new_key=False, key_id="ak_1") == ("existing", "ak_1")
    with pytest.raises(typer.Exit):
        resolve_key_disposition(new_key=True, key_id="ak_1")


_SHOW = "`market example credentials show --from run-1`"


def _rendered(delivery: Delivery) -> str:
    output = io.StringIO()
    render_credentials(
        Console(file=output, width=200), delivery,
        run_id="run-1", command_path="market example", service_label="Product",
    )
    return output.getvalue()


def test_a_secret_replacing_a_stored_one_says_the_earlier_no_longer_works():
    shown = _rendered(Delivery(
        {"key_id": "ak_1", "secret": "sk_new"}, "file:run-1", "/state/run-1.json", replaced=True,
    ))

    assert "The secret saved earlier for this run no longer works" in shown
    assert shown.count(_SHOW) == 2
    assert shown.count("sk_new") == 1


def test_a_new_key_read_without_a_secret_names_the_stored_copy_not_a_missing_secret():
    shown = _rendered(Delivery({"key_id": "ak_1", "balance": 3}, None, "/state/run-1.json", stored=True))

    assert "your stored copy is the credential" in shown
    assert "the secret saved at /state/run-1.json is the credential" in shown
    assert _SHOW in shown
    assert "no secret returned" not in shown


def test_a_top_up_says_no_secret_was_returned():
    shown = _rendered(Delivery({"key_id": "ak_existing", "balance": 9}, None))

    assert "API key delivered — no secret returned" in shown
    assert "credentials show" not in shown and "no longer works" not in shown
