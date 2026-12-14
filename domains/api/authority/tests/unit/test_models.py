"""The authority's exact amount column: decimal-digit text holding a Python integer."""

from __future__ import annotations

import pytest
from sqlalchemy.dialects import sqlite

from arkhai_api_authority.models import ExactInteger

DIALECT = sqlite.dialect()


@pytest.mark.parametrize("value", [0, 7, -7, 2**63, 2**256 - 1])
def test_an_integer_is_stored_as_its_digits_and_read_back(value):
    column = ExactInteger()
    stored = column.process_bind_param(value, DIALECT)
    assert stored == str(value)
    assert column.process_result_value(stored, DIALECT) == value


def test_none_is_stored_and_read_as_none():
    column = ExactInteger()
    assert column.process_bind_param(None, DIALECT) is None
    assert column.process_result_value(None, DIALECT) is None


@pytest.mark.parametrize("value", [True, 1.0, "1"])
def test_a_value_that_is_not_an_integer_is_refused(value):
    with pytest.raises(TypeError):
        ExactInteger().process_bind_param(value, DIALECT)
