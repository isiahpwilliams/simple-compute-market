"""The family's payment clause check: what bills by the period is refused, naming the term."""

from __future__ import annotations

import pytest
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM

from arkhai_api_selling_arkhai_payments.validators import validate_payment_publication_clause

ONCE = {
    "mechanism": ARKHAI_PAYMENTS_MECHANISM, "asset": "USD/2", "rate": "1", "per": "credit",
    # A placeholder account for these tests only.
    "mechanism_input": {"payee_account": "22222222-2222-4222-8222-222222222222", "asset": "USD/2",
                        "window": "P7D", "dispute_window_seconds": 1_296_000},
}


def test_a_once_only_clause_is_admitted():
    admitted = validate_payment_publication_clause(ONCE, noun="Example")

    assert (admitted.rate, admitted.mechanism_input) == ("1", ONCE["mechanism_input"])


def test_a_compiled_clauses_unset_periodic_inputs_are_not_stated_terms():
    """Compiling a clause fills its input's every field, each periodic one with None."""
    compiled = {**ONCE, "mechanism_input": {**ONCE["mechanism_input"], "period": None, "setup_amount": None}}

    assert validate_payment_publication_clause(compiled, noun="Example").rate == "1"


def test_a_recurring_preset_is_refused_naming_it():
    recurring = {**ONCE, "recurring": {"period": "PT1H", "reserve_ahead_seconds": 3600}}

    with pytest.raises(ValueError, match="^Example payment clause states recurring: "):
        validate_payment_publication_clause(recurring, noun="Example")


@pytest.mark.parametrize(
    ("term", "value"), [("period", "PT1H"), ("reserve_ahead_seconds", 3600), ("setup_amount", "100")]
)
def test_a_periodic_input_is_refused_naming_it(term, value):
    periodic = {**ONCE, "mechanism_input": {**ONCE["mechanism_input"], term: value}}

    with pytest.raises(ValueError, match=f"^Example payment clause states mechanism_input.{term}: "):
        validate_payment_publication_clause(periodic, noun="Example")
