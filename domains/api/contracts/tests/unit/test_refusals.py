"""The consume refusals are the API-credits service's recorded refusal bodies."""

import json
from pathlib import Path

from arkhai_api_contracts.models import ConsumeRefusal
from arkhai_api_contracts.refusals import (
    CONSUME_REFUSALS,
    KEY_OUT_OF_SCOPE,
    METERED_KEY,
    REQUEST_MISMATCH,
    REQUEST_SETTLED,
)

BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "baseline"
REFUSALS = json.loads((BASELINE / "refusals.json").read_text(encoding="utf-8"))
RECORDED = {name: refusal for name, refusal in REFUSALS.items() if name.startswith("consume_")}


def test_every_recorded_consume_refusal_is_a_refusal_body_with_a_declared_reason():
    for name, refusal in RECORDED.items():
        body = refusal["body"]
        assert set(body) == set(ConsumeRefusal.model_fields), name
        assert ConsumeRefusal.model_validate(body).error in CONSUME_REFUSALS, name


def test_every_reason_an_unscoped_caller_can_receive_is_recorded():
    # The baseline records the API-credits service's unscoped surface; only a
    # caller naming a scope can be refused out of scope.
    unscoped = set(CONSUME_REFUSALS) - {KEY_OUT_OF_SCOPE}
    assert sorted(refusal["body"]["error"] for refusal in RECORDED.values()) == sorted(unscoped)


def test_a_metered_keys_refusal_is_of_the_call_not_of_the_key_or_its_credit():
    # A gate answers a refusal outside these as its own call's, never as the
    # key's exhaustion or revocation.
    assert METERED_KEY not in CONSUME_REFUSALS
    assert {REQUEST_MISMATCH, REQUEST_SETTLED}.isdisjoint(CONSUME_REFUSALS)
