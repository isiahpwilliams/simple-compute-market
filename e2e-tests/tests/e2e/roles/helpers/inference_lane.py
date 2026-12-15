"""What the inference scenario programs at its model stub and reads of its usage reports.

A stage installs a rule at the stub only through ``programmed``, which deletes it
however the stage ends. The payments and mediation doubles' rules are deleted when
their module ends (``lane_doubles.lane_double_rules``); the stub's match any chat
request, so one left to the module's end would hold or refuse the requests of the
stages after its own. Nothing here reads the lane's settings.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from arkhai_api_client import SyncAuthorityClient
from arkhai_inference.usage import InferenceUsageEvidenceBodyV1, decode_signed_usage_evidence
from lane_double_controls import ControlClient, Rule, RuleView

#: The most reports the authority answers in one page.
REPORTS_PAGE = 1000


@contextmanager
def programmed(stub: ControlClient, rule: Rule) -> Iterator[Callable[[], RuleView]]:
    """``rule`` on the model stub for the block, yielding a read of its matched and waiting counts.

    Deleted as the block ends, whatever its outcome, which also releases any
    stream it still holds.
    """

    def view() -> RuleView:
        listed = [view for view in stub.rules().rules if view.rule.rule_id == rule.rule_id]
        assert len(listed) == 1, f"the model stub lists rule {rule.rule_id} {len(listed)} times"
        return listed[0]

    stub.install_rule(rule)
    try:
        yield view
    finally:
        stub.delete_rule(rule.rule_id)


def key_usage_reports(seller: SyncAuthorityClient, key_id: str) -> list[InferenceUsageEvidenceBodyV1]:
    """What the authority's signed usage reports state of ``key_id``'s requests, oldest first.

    Every page is read, since a report names its key only inside its evidence.
    The seller's read of a page acknowledges the reports before it, which lets
    the authority's retention prune them; a lane's authority sets none.
    """
    bodies, after = [], 0
    while reports := seller.list_usage_reports(after=after, limit=REPORTS_PAGE).reports:
        bodies += [decode_signed_usage_evidence(report.evidence).body for report in reports]
        after = reports[-1].position
    return [body for body in bodies if body.record.key_id == key_id]
