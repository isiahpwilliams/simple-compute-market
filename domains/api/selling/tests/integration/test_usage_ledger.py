"""The usage ledger over real SQLite and a stubbed report read, under a neutral domain that meters usage.

Library integration: the storefront's migrated tables, its settlement store
and the ledger's step. The authority's report read is a stub holding the
reports a test planted, and the domain's evidence is plain JSON naming its
issuer, so no signature is exercised here.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Any

import httpx
import pytest
from arkhai_api.issuance import fulfillment_id
from arkhai_api_contracts.models import UsageReport, UsageReportsResponse
from market_core import SettlementEvidence
from market_identity import TrustedIdentitySet

from arkhai_api_selling.contributions import (
    IssuedGrant,
    ReportedRequest,
    UsageReporting,
    UsageReportRefused,
    VerifiedUsage,
)
from arkhai_api_selling.settlement_store import SettlementRepository
from arkhai_api_selling.usage_ledger import (
    LedgerEntry,
    LedgerFigures,
    UsageLedger,
    UsageReportsOutOfOrder,
)
from tests.bundles import BUYER, ISSUER, STRANGER, create_tables, with_terms

KEY = "ek_1"
PURCHASED = 2_000_000
PRICE = 2
TRUSTED = TrustedIdentitySet(identities=(ISSUER.identity,))


def _read(evidence: str) -> ReportedRequest:
    try:
        stated = json.loads(evidence)
        return ReportedRequest(stated["key"], stated["request"], stated["grant"])
    except (KeyError, ValueError) as error:
        raise UsageReportRefused("the report is malformed") from error


def _verify(
    evidence: str, grant: IssuedGrant, /, *, trusted_issuers: TrustedIdentitySet
) -> VerifiedUsage:
    """Charge each unit at the price the grant's accepted terms carry."""
    stated = json.loads(evidence)
    if stated["issuer"] not in [identity.identifier for identity in trusted_issuers.identities]:
        raise UsageReportRefused("the report's issuer is not trusted")
    price = grant.subject.accepted_terms["price"]
    if stated["price"] != price:
        raise UsageReportRefused(f"the report's price {stated['price']} is not the accepted price {price}")
    charge = stated["units"] * price
    if stated["charge"] != charge:
        raise UsageReportRefused(f"the report charges {stated['charge']} where {charge} is derived")
    return VerifiedUsage(derived_charge=charge, debited=stated["debited"])


METERED = replace(
    with_terms({"price": PRICE}, request_charge=1),
    usage_reporting=UsageReporting(read=_read, verify=_verify),
)


def _grant(negotiation_id: str) -> str:
    return fulfillment_id(METERED.label, negotiation_id)


def _report(position: int, request: str, *, charge: int, **stated: Any) -> UsageReport:
    """A report the storefront accepts, unless ``stated`` changes what it says."""
    return UsageReport(position=position, evidence=json.dumps({
        "key": KEY, "request": request, "grant": _grant("neg-1"), "issuer": ISSUER.identity.identifier,
        "price": PRICE, "units": charge // PRICE, "charge": charge, "debited": charge, **stated,
    }))


class StubbedReports:
    """The authority's report read over the reports it holds, recording each position read after."""

    def __init__(self, *reports: UsageReport) -> None:
        self.reports = list(reports)
        self.read_after: list[int] = []
        self.fault: Exception | None = None

    async def list_usage_reports(self, *, after: int = 0, limit: int = 100) -> UsageReportsResponse:
        self.read_after.append(after)
        if self.fault is not None:
            raise self.fault
        page = [report for report in self.reports if report.position > after][:limit]
        return UsageReportsResponse(reports=page, next=page[-1].position if page else after)


@pytest.fixture
def db_path(tmp_path) -> str:
    """A storefront that sold ``PURCHASED`` credits on ``KEY``."""
    path = tmp_path / "storefront.db"
    create_tables(path, METERED)
    _deliver(str(path), "neg-1", quantity=PURCHASED)
    return str(path)


def _deliver(
    db_path: str, negotiation_id: str, *, quantity: int, key_mode: str = "new", status: str = "ready"
) -> None:
    """Record a settled purchase of ``quantity`` credits and its delivery on ``KEY``."""
    repository = SettlementRepository(db_path, METERED)
    repository.store(SettlementEvidence(
        negotiation_id, "opaque.future.v1", f"settlement-{negotiation_id}", "verified",
        {
            "kind": METERED.settlement_evidence_kind, "schema_version": 1, "agreement_digest": "a" * 64,
            "source": {"verified": True},
            "delivery": {
                "owner": BUYER.model_dump(mode="json"),
                "listing_resource": {"product": "alpha", "quota": "quota-a"},
                "quantity": quantity, "key_mode": key_mode,
                "key_id": None if key_mode == "new" else KEY, "listing_id": "L-1",
            },
        },
    ))
    repository.checkpoint(
        negotiation_id, public_ref=f"settlement-{negotiation_id}", status=status,
        public_result={"key_id": KEY},
    )


def _ledger(db_path: str, reports: StubbedReports, **options: Any) -> UsageLedger:
    return UsageLedger(
        METERED, database_path=lambda: db_path, authority=lambda: reports,
        trusted_issuers=lambda: TRUSTED, **options,
    )


async def test_a_report_is_priced_into_the_ledger(db_path):
    report = _report(1, "req-1", charge=762)
    ledger = _ledger(db_path, StubbedReports(report))

    answer = await ledger.step()

    assert answer == {"charged": 1, "refused": 0, "gaps": 0, "position": 1}
    assert ledger.repository().entries() == [LedgerEntry(
        1, 1, "charged", key_id=KEY, request_id="req-1", grant_id=_grant("neg-1"),
        charged=762, derived_charge=762, provider_loss=0, report=report.evidence,
    )]
    figures = ledger.repository().figures(KEY)
    assert (figures.purchased, figures.charged, figures.remaining) == (PURCHASED, 762, 1_999_238)


@pytest.mark.parametrize(
    ("stated", "reason"),
    [
        ({"price": 3}, "price 3 is not the accepted price 2"),
        ({"units": 1}, "charges 4 where 2 is derived"),
        ({"issuer": STRANGER.identifier}, "issuer is not trusted"),
        ({"grant": _grant("neg-unsold")}, "issued no grant"),
        ({"key": "ek_unsold"}, "issued no grant"),
        ({"debited": 5}, "debited 5, more than the 4 derived"),
    ],
)
async def test_a_report_the_storefront_does_not_accept_is_refused_and_charges_nothing(
    db_path, stated, reason
):
    report = _report(1, "req-1", charge=4, **stated)
    ledger = _ledger(db_path, StubbedReports(report))

    assert await ledger.step() == {"charged": 0, "refused": 1, "gaps": 0, "position": 1}

    (entry,) = ledger.repository().entries()
    assert (entry.position, entry.status, entry.charged) == (1, "refused", 0)
    assert reason in entry.reason
    assert (entry.request_id, entry.report) == ("req-1", report.evidence)
    assert ledger.repository().figures(KEY) == LedgerFigures(purchased=PURCHASED, charged=0, cancelled=0)


async def test_a_malformed_report_is_refused_naming_no_request(db_path):
    ledger = _ledger(db_path, StubbedReports(UsageReport(position=1, evidence="{}")))

    await ledger.step()

    (entry,) = ledger.repository().entries()
    assert (entry.status, entry.key_id, entry.request_id) == ("refused", None, None)
    assert (entry.reason, entry.report) == ("the report is malformed", "{}")


async def test_a_debit_short_of_the_derived_charge_records_the_providers_loss(db_path):
    ledger = _ledger(
        db_path, StubbedReports(_report(1, "req-1", charge=6, debited=4), _report(2, "req-2", charge=10))
    )

    await ledger.step()

    short, whole = ledger.repository().entries()
    assert (short.charged, short.derived_charge, short.provider_loss) == (4, 6, 2)
    assert (whole.charged, whole.provider_loss) == (10, 0)
    assert ledger.repository().figures(KEY).remaining == PURCHASED - 14


async def test_a_refused_report_leaves_the_ledger_above_the_balance_by_its_debit(db_path):
    ledger = _ledger(db_path, StubbedReports(
        _report(1, "req-1", charge=10), _report(2, "req-2", charge=4, price=9),
    ))

    await ledger.step()

    balance = PURCHASED - 10 - 4
    assert ledger.repository().figures(KEY).remaining == balance + 4
    refused = ledger.repository().entries()[1]
    assert (refused.position, refused.status) == (2, "refused")
    assert "accepted price" in refused.reason


async def test_a_report_read_twice_is_recorded_once(db_path):
    """Two steps that both read after the same position, as the loop's timer
    and an operator's step may, each hand the ledger the same report."""
    reports = StubbedReports(_report(1, "req-1", charge=10))
    ledger = _ledger(db_path, reports)
    other = _ledger(db_path, reports)
    overlapped: list[dict[str, Any]] = []
    read = reports.list_usage_reports

    async def read_while_the_other_steps(**arguments: Any) -> UsageReportsResponse:
        page = await read(**arguments)
        if not overlapped:
            reports.list_usage_reports = read
            overlapped.append(await other.step())
        return page

    reports.list_usage_reports = read_while_the_other_steps

    assert (await ledger.step())["charged"] == 0

    assert overlapped == [{"charged": 1, "refused": 0, "gaps": 0, "position": 1}]
    assert reports.read_after == [0, 0]
    assert len(ledger.repository().entries()) == 1
    assert (await ledger.step())["charged"] == 0
    assert ledger.repository().figures(KEY).charged == 10


async def test_a_request_reported_at_a_second_position_is_charged_once(db_path):
    ledger = _ledger(
        db_path, StubbedReports(_report(1, "req-1", charge=10), _report(2, "req-1", charge=10))
    )

    assert await ledger.step() == {"charged": 1, "refused": 1, "gaps": 0, "position": 2}

    second = ledger.repository().entries()[1]
    assert (second.charged, second.reason) == (0, "the request is already charged at position 1")
    assert ledger.repository().figures(KEY).charged == 10


async def test_missing_positions_are_recorded_as_a_gap_naming_them(db_path):
    ledger = _ledger(
        db_path,
        StubbedReports(_report(3, "req-3", charge=2), _report(4, "req-4", charge=2), _report(6, "req-6", charge=2)),
    )

    assert await ledger.step() == {"charged": 3, "refused": 0, "gaps": 2, "position": 6}

    entries = ledger.repository().entries()
    assert [(e.position, e.last_position, e.status) for e in entries] == [
        (1, 2, "gap"), (3, 3, "charged"), (4, 4, "charged"), (5, 5, "gap"), (6, 6, "charged"),
    ]
    assert entries[0].charged == 0
    assert ledger.repository().figures(KEY).charged == 6


async def test_each_page_is_recorded_before_the_next_is_read(db_path):
    """Reading after a position acknowledges every report up to it, so the
    ledger never reads after one it has not recorded."""
    recorded_at_each_read: list[int] = []

    class Watched(StubbedReports):
        async def list_usage_reports(self, **arguments: Any) -> UsageReportsResponse:
            recorded_at_each_read.append(len(ledger.repository().entries()))
            return await super().list_usage_reports(**arguments)

    reports = Watched(*(_report(position, f"req-{position}", charge=2) for position in range(1, 6)))
    ledger = _ledger(db_path, reports, reports_per_read=2)

    assert (await ledger.step())["position"] == 5

    assert reports.read_after == recorded_at_each_read == [0, 2, 4]
    assert ledger.repository().figures(KEY).charged == 10


async def test_an_unread_authority_leaves_the_ledger_and_its_position_as_they_were(db_path):
    reports = StubbedReports(_report(1, "req-1", charge=10))
    ledger = _ledger(db_path, reports)
    await ledger.step()
    before = ledger.repository().entries()
    reports.reports.append(_report(2, "req-2", charge=10))
    reports.fault = httpx.ConnectError("no route to the authority")

    with pytest.raises(httpx.ConnectError):
        await ledger.step()

    assert ledger.repository().entries() == before
    reports.fault = None
    assert (await ledger.step())["position"] == 2


async def test_reports_out_of_order_record_nothing(db_path):
    class OutOfOrder(StubbedReports):
        async def list_usage_reports(self, **_: Any) -> UsageReportsResponse:
            return UsageReportsResponse(reports=self.reports, next=1)

    ledger = _ledger(db_path, OutOfOrder(_report(2, "req-2", charge=2), _report(1, "req-1", charge=2)))

    with pytest.raises(UsageReportsOutOfOrder, match="position 1 where 3"):
        await ledger.step()

    assert ledger.repository().entries() == []


async def test_a_keys_purchases_count_each_delivery_but_a_failed_one(db_path):
    """A top-up adds to what the key was sold, a delivery still open among
    them; reports name the key's first grant whichever purchase they spend."""
    _deliver(db_path, "neg-2", quantity=500, key_mode="existing", status="provisioning")
    _deliver(db_path, "neg-3", quantity=900, key_mode="existing", status="failed")
    ledger = _ledger(db_path, StubbedReports(_report(1, "req-1", charge=10)))

    await ledger.step()

    assert ledger.repository().figures(KEY) == LedgerFigures(purchased=PURCHASED + 500, charged=10, cancelled=0)


async def test_nothing_remains_of_a_key_charged_past_its_purchases(db_path):
    """An operator's adjustment lets a key spend more than it was sold, and is no purchase."""
    ledger = _ledger(db_path, StubbedReports(_report(1, "req-1", charge=PURCHASED + 10)))

    await ledger.step()

    figures = (await ledger.figures([KEY, "ek_unsold"]))
    assert (figures[KEY].charged, figures[KEY].remaining) == (PURCHASED + 10, 0)
    assert figures["ek_unsold"] == LedgerFigures(purchased=0, charged=0, cancelled=0)


def _cancel(db_path: str, negotiation_id: str, amount: int) -> None:
    """Record a whole reversal of one purchase, and what the authority answered it cancelled of it."""
    repository = SettlementRepository(db_path, METERED)
    repository.record_reversal(negotiation_id, reference="events:7")
    repository.record_cancellation(negotiation_id, cancelled=amount, answer_record=None, answer_body=None)


async def test_a_reversed_purchases_cancellation_is_taken_from_what_remains(db_path):
    """Spec scenario "A metered key's purchase is reversed"."""
    ledger = _ledger(db_path, StubbedReports(_report(1, "req-1", charge=1_700_000)))
    await ledger.step()

    _cancel(db_path, "neg-1", 300_000)

    figures = ledger.repository().figures(KEY)
    assert figures == LedgerFigures(purchased=PURCHASED, charged=1_700_000, cancelled=300_000)
    assert figures.remaining == 0


async def test_each_purchase_is_cancelled_apart_and_one_only_observed_cancels_nothing(db_path):
    _deliver(db_path, "neg-2", quantity=2**200, key_mode="existing")
    _deliver(db_path, "neg-3", quantity=500, key_mode="existing")
    _cancel(db_path, "neg-1", 7)
    _cancel(db_path, "neg-2", 2**200)
    SettlementRepository(db_path, METERED).record_reversal("neg-3", reference="events:9")

    figures = _ledger(db_path, StubbedReports()).repository().figures(KEY)

    assert figures == LedgerFigures(
        purchased=PURCHASED + 2**200 + 500, charged=0, cancelled=2**200 + 7
    )
    assert figures.remaining == PURCHASED + 500 - 7


async def test_a_keys_reports_are_read_by_position_with_every_entry_that_may_be_its(db_path):
    """Another key's entries are passed over; a gap and a report naming no key are not."""
    unreadable = UsageReport(position=4, evidence="not a report")
    other = _report(5, "req-5", charge=2, key="ek_other")
    ledger = _ledger(db_path, StubbedReports(
        _report(1, "req-1", charge=2), unreadable, other, _report(6, "req-6", charge=4, price=3),
    ))
    await ledger.step()

    first = await ledger.reports(KEY, after=0, limit=3)
    rest = await ledger.reports(KEY, after=first.next, limit=3)
    again = await ledger.reports(KEY, after=rest.next, limit=3)

    assert [(entry.position, entry.last_position, entry.status) for entry in first.entries] == [
        (1, 1, "charged"), (2, 3, "gap"), (4, 4, "refused"),
    ]
    assert first.next == 4
    assert [(entry.position, entry.status) for entry in rest.entries] == [(6, "refused")]
    assert (rest.next, again.entries, again.next) == (6, (), 6)


async def test_a_page_holding_nothing_more_of_a_key_answers_the_ledgers_position(db_path):
    ledger = _ledger(db_path, StubbedReports(
        _report(1, "req-1", charge=2), _report(2, "req-2", charge=2, key="ek_other"),
    ))
    await ledger.step()

    assert (await ledger.reports(KEY, after=0, limit=10)).next == 2
    assert (await ledger.reports(KEY, after=0, limit=1)).next == 1


async def test_amounts_past_64_bits_are_summed_exactly(db_path):
    large = 2 * (2**200 + 1)
    ledger = _ledger(
        db_path, StubbedReports(_report(1, "req-1", charge=large), _report(2, "req-2", charge=large))
    )

    await ledger.step()

    assert ledger.repository().figures(KEY).charged == 2 * large


def test_the_table_itself_charges_a_request_once(db_path):
    """The schema's own index holds the rule the repository applies."""
    insert = (
        "INSERT INTO example_usage_ledger(position, last_position, status, key_id, request_id, charged, recorded_at) "
        "VALUES (?, ?, 'charged', 'ek_1', 'req-1', '1', 't')"
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute(insert, (1, 1))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(insert, (2, 2))
