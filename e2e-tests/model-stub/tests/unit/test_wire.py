"""What counts as a JSON body and as a whole number, in every spelling."""

from __future__ import annotations

import pytest

from inference_model_stub.wire import json_body, whole_number


@pytest.mark.parametrize(("raw", "value"), [
    (b'{"a": [1, 2.5, null, "\xc3\xa9"]}', {"a": [1, 2.5, None, "é"]}), (b"[]", []), (b'"text"', "text"), (b"0", 0),
])
def test_a_json_body_is_read_as_its_value(raw, value):
    assert json_body(raw) == value


@pytest.mark.parametrize("raw", [
    b"", b"not json", b'{"a": 1', b"\xff",
    # Python's parser takes these, and no JSON answer can carry what it reads.
    b'{"a": NaN}', b"-Infinity", b"1e999", b'{"a": "\\ud800"}',
])
def test_a_body_no_json_answer_can_carry_is_none(raw):
    assert json_body(raw) is None


@pytest.mark.parametrize(("text", "number"), [("0", 0), ("7", 7), ("007", 7), ("12345678901234567890", 12345678901234567890)])
def test_decimal_digits_are_a_whole_number(text, number):
    assert whole_number(text) == number


@pytest.mark.parametrize("text", ["", "-1", "+1", " 1", "1.5", "1e3", "one", "1_000", "\u0661", "9" * 5000])
def test_any_other_text_is_no_whole_number(text):
    assert whole_number(text) is None
