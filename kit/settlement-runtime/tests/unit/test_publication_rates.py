"""Exact conversion of a publication rate to base units, and the usage rates a
clause carries to the option its mechanism compiles."""

from __future__ import annotations

import json

import pytest
import tomllib
from market_settlement_runtime import (
    SettlementConfigurationError,
    SettlementConfigurationRegistry,
    SettlementPublicationClause,
    compile_settlement_publication_clause,
    decimal_rate_to_base_units,
)

from test_configuration import _registration


def test_display_rate_scales_by_the_asset_exponent() -> None:
    assert decimal_rate_to_base_units("174.4", 18) == 174_400_000_000_000_000_000
    assert decimal_rate_to_base_units("2", 2) == 200
    assert decimal_rate_to_base_units("2", 6) == 2_000_000


def test_trailing_zeros_beyond_the_exponent_are_exact() -> None:
    assert decimal_rate_to_base_units("1.2300", 2) == 123


def test_a_rate_longer_than_a_decimal_context_converts_exactly() -> None:
    # 40 significant digits: a 28-digit Decimal context would round this.
    rate = "1234567890123456789012.123456789012345678"
    assert decimal_rate_to_base_units(rate, 18) == int(
        "1234567890123456789012123456789012345678"
    )


def test_a_long_rate_that_is_not_whole_is_refused_rather_than_rounded() -> None:
    rate = "1234567890123456789012.1234567890123456789"  # 19 decimal places
    with pytest.raises(ValueError, match="more than 18 decimal places"):
        decimal_rate_to_base_units(rate, 18)


def test_the_uint256_bound_is_enforced() -> None:
    top = 2**256 - 1
    assert decimal_rate_to_base_units(str(top), 0) == top
    with pytest.raises(ValueError, match="uint256"):
        decimal_rate_to_base_units(str(top + 1), 0)


@pytest.mark.parametrize("rate", ["0", "0.000", "-1", "1e3", "1.", ".5", " 1", "01"])
def test_non_positive_or_non_plain_text_is_refused(rate: str) -> None:
    with pytest.raises(ValueError):
        decimal_rate_to_base_units(rate, 18)


@pytest.mark.parametrize("value", [1.5, 2, None])
def test_non_text_rates_are_refused(value: object) -> None:
    with pytest.raises(ValueError, match="plain decimal text"):
        decimal_rate_to_base_units(value, 18)  # type: ignore[arg-type]


@pytest.mark.parametrize("exponent", [-1, True, 1.0])
def test_exponent_must_be_a_non_negative_integer(exponent: object) -> None:
    with pytest.raises(ValueError, match="exponent"):
        decimal_rate_to_base_units("1", exponent)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# A clause's usage rates
# ---------------------------------------------------------------------------

USAGE = [
    {"per": "million_prompt_tokens", "value": "7.5"},
    {"per": "request", "value": "10000000000000000"},
]


def _compile(value: object) -> SettlementPublicationClause:
    registry = SettlementConfigurationRegistry([_registration()])
    config = registry.resolve({"priority": ["demo.pay.v1"], "demo": {"enabled": True}}, role="seller")
    return compile_settlement_publication_clause(value, registry=registry, config=config, role="seller")


def test_a_clause_with_usage_rates_round_trips_through_each_form() -> None:
    clause = _compile({"mechanism": "demo.pay.v1", "asset": "usd", "rate": "1", "per": "credit", "usage": USAGE})
    assert [entry.model_dump() for entry in clause.usage] == USAGE
    dumped = clause.model_dump(mode="json")
    assert dumped["usage"] == USAGE
    assert _compile(json.loads(json.dumps(dumped))) == clause
    assert _compile(clause) == clause
    table = tomllib.loads(
        """
[[settlements]]
mechanism = "demo.pay.v1"
asset = "usd"
rate = "1"
per = "credit"
usage = [{ per = "million_prompt_tokens", value = "7.5" }, { per = "request", value = "10000000000000000" }]
"""
    )["settlements"][0]
    assert _compile(table) == clause
    dsl = "mechanism=demo asset=usd rate=1/credit usage.million_prompt_tokens=7.5 usage.request=10000000000000000"
    assert _compile(dsl) == clause


def test_a_clause_without_usage_rates_serializes_as_before() -> None:
    clause = _compile("mechanism=demo asset=usd rate=2.50/hour")
    assert clause.usage == []
    assert "usage" not in clause.model_dump(mode="json")


@pytest.mark.parametrize(
    ("usage", "named"),
    [
        ([{"per": "request", "value": 1}], "usage value"),
        ([{"per": "request", "value": "1e3"}], "usage value"),
        ([{"per": "request", "value": "-1"}], "usage value"),
        ([{"per": "Request", "value": "1"}], "usage per"),
        ([{"per": "request", "value": "1"}, {"per": "request", "value": "2"}], "usage per 'request' appears more than once"),
    ],
    ids=["number", "exponent", "sign", "unit", "twice"],
)
def test_a_malformed_usage_entry_is_refused_naming_it(usage: list, named: str) -> None:
    with pytest.raises(SettlementConfigurationError, match=named):
        _compile({"mechanism": "demo.pay.v1", "asset": "usd", "usage": usage})


def test_a_malformed_dsl_usage_term_is_refused_naming_it() -> None:
    with pytest.raises(SettlementConfigurationError, match="usage value"):
        _compile("mechanism=demo asset=usd usage.request=1e3")
