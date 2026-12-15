"""The capacity declaration model: its fields' rules, in one place."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from market_site import CapacityDeclaration


def _declaration(**overrides) -> CapacityDeclaration:
    fields = {
        "resource_id": "r1",
        "pool_id": "default",
        "resource_type": "compute.gpu",
        "capacity": {"gpu_count": 8},
    }
    fields.update(overrides)
    return CapacityDeclaration(**fields)


def test_capacity_is_stored_as_exact_decimals_and_compares_by_value():
    declaration = _declaration(capacity={"gpu_count": 8, "ram_gb": 0.5})

    assert declaration.capacity == {"gpu_count": Decimal("8"), "ram_gb": Decimal("0.5")}
    assert _declaration(capacity={"gpu_count": 8.0}) == _declaration()


@pytest.mark.parametrize("amount", [-1, True, "8", float("inf"), float("nan"), None])
def test_a_dimension_must_be_a_finite_non_negative_number(amount):
    with pytest.raises(ValidationError, match="non-negative number"):
        _declaration(capacity={"gpu_count": amount})


@pytest.mark.parametrize(
    "amount", [2**300, Decimal("1E+79"), 1e-90, Decimal("1E-19")],
    ids=["integer-past-78-digits", "exponent-past-78-integer-digits",
         "float-past-18-fractional-digits", "exponent-past-18-fractional-digits"],
)
def test_a_dimension_beyond_the_bound_is_refused(amount):
    with pytest.raises(ValidationError, match="78 integer digits and 18 fractional digits"):
        _declaration(capacity={"tokens": amount})


@pytest.mark.parametrize(
    "amount", [2**256 - 1, Decimal("1E-18"), Decimal("1.000000000000000000000000")],
)
def test_a_dimension_within_the_bound_is_declared(amount):
    assert _declaration(capacity={"tokens": amount}).capacity == {"tokens": Decimal(amount)}


def test_a_declaration_names_at_least_one_dimension():
    with pytest.raises(ValidationError):
        _declaration(capacity={})


@pytest.mark.parametrize("key", sorted(CapacityDeclaration.IDENTITY_FIELDS))
def test_an_attribute_may_not_restate_an_identity_field(key):
    with pytest.raises(ValidationError, match=key):
        _declaration(attributes={key: "x", "gpu_model": "H200"})


def test_the_identity_fields_are_declaration_fields():
    """The reserved attribute names are exactly fields the model declares."""
    assert CapacityDeclaration.IDENTITY_FIELDS <= set(CapacityDeclaration.model_fields)


def test_unknown_fields_are_refused():
    with pytest.raises(ValidationError, match="total_units"):
        _declaration(total_units=8)


def test_a_declaration_is_immutable():
    with pytest.raises(ValidationError):
        _declaration().pool_id = "elsewhere"
