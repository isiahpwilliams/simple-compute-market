"""A rule programmed at the model stub is deleted however its stage ends, and a key's usage reports are read through every page."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from arkhai_api_client import SyncAuthorityClient
from arkhai_api_contracts.models import UsageReport, UsageReportsResponse
from arkhai_inference.usage import signed_usage_report
from lane_double_controls import ControlClient, Rule, RuleList, RuleView
from market_identity import Ed25519Signer

from tests.e2e.roles.helpers.inference_lane import key_usage_reports, programmed

RULE = Rule(rule_id="held", match={"stream": "true"}, hold_stream_after_chunks=1)


def _stub(*listed: RuleView) -> MagicMock:
    stub = MagicMock(spec=ControlClient)
    stub.rules.return_value = RuleList(rules=list(listed))
    return stub


def test_a_failing_stage_s_rule_is_deleted_and_its_failure_kept() -> None:
    stub = _stub()

    with pytest.raises(RuntimeError, match="the stage failed"):
        with programmed(stub, RULE):
            stub.delete_rule.assert_not_called()
            raise RuntimeError("the stage failed")

    stub.install_rule.assert_called_once_with(RULE)
    stub.delete_rule.assert_called_once_with("held")


def test_a_stage_reads_its_own_rule_s_counts() -> None:
    other = RuleView(rule=RULE.model_copy(update={"rule_id": "other"}), matched=4, waiting=3)

    with programmed(_stub(other, RuleView(rule=RULE, matched=1, waiting=1)), RULE) as view:
        assert (view().matched, view().waiting) == (1, 1)


def test_a_rule_the_stub_refused_is_not_deleted() -> None:
    stub = _stub()
    stub.install_rule.side_effect = RuntimeError("refused")

    with pytest.raises(RuntimeError, match="refused"), programmed(stub, RULE):
        pass

    stub.delete_rule.assert_not_called()


PRICE = {
    "asset": "0x" + "01" * 20,
    "rates": [{"field": "amount", "per": "credit", "value": "1"}],
    "usage": [
        {"per": "million_prompt_tokens", "value": "1000000"},
        {"per": "million_completion_tokens", "value": "1000000"},
    ],
}


def _report(position: int, key_id: str) -> UsageReport:
    return UsageReport(position=position, evidence=signed_usage_report(
        {"prompt_tokens": 1, "completion_tokens": 0, "outcome": "completed"}, {"price": PRICE},
        model_id="stub", key_id=key_id, request_id=f"req-{position}", debited=1,
        grant_id="grant", fulfillment_id="grant", recorded_at_unix=0,
        signer=Ed25519Signer(bytes([9]) * 32),
    ))


def test_a_key_s_reports_are_read_through_every_page_in_order() -> None:
    """An authority answering two reports a page, the key's on either side of another's."""
    stored = [_report(1, "ours"), _report(2, "other"), _report(3, "ours")]
    operator = MagicMock(spec=SyncAuthorityClient)
    operator.list_usage_reports.side_effect = lambda *, after, limit: UsageReportsResponse(
        reports=stored[after : after + 2], next=min(after + 2, len(stored)),
    )

    assert [body.record.request_id for body in key_usage_reports(operator, "ours")] == ["req-1", "req-3"]
    assert key_usage_reports(operator, "none") == []
