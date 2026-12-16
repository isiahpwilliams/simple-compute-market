"""The storefront's commercial ledger of the usage its authority reports.

The ledger reads the authority's signed usage reports by position, verifies
each with its domain's verifier against the grant this storefront issued and
the price recorded at acceptance, and charges what the authority says it
debited, never more. The domain's own derived charge is recorded beside it:
where it exceeds the debit, the difference is the provider's loss, charged to
no one. A report it does not accept is recorded as refused with its reason, and
a position missing from the run as a gap, each charging nothing. Every entry is
kept, its report exactly as the authority signed it, so a key's owner can be
given what was read of its usage.

What a key's purchases and their cancellations came to is read from the
settlement records that hold them: each delivery's quantity, and the amount the
authority answered it cancelled of a reversed purchase.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import injected_time
from arkhai_api.issuance import fulfillment_id
from arkhai_api_client import AuthorityClient
from arkhai_api_contracts.models import UsageReport
from market_identity import Identity, TrustedIdentitySet
from market_storefront_kit import LifecycleRouteError

from arkhai_api_selling.contributions import (
    IssuedGrant,
    ReportedRequest,
    SellingContributions,
    UsageReporting,
    UsageReportRefused,
)
from arkhai_api_selling.issuance import Delivery, delivery, issuance_subject
from arkhai_api_selling.migrations import USAGE_LEDGER_TABLE
from arkhai_api_selling.settlement_store import SettlementRepository

logger = logging.getLogger(__name__)

CHARGED = "charged"
REFUSED = "refused"
GAP = "gap"

#: How many reports one read asks the authority for.
REPORTS_PER_READ = 100


class UsageReportsOutOfOrder(RuntimeError):
    """The authority answered reports at or before the position read after, or out of order."""


@dataclass(frozen=True)
class LedgerEntry:
    """What the ledger records at ``position``: a charge, a refusal, or a gap ending at ``last_position``."""

    position: int
    last_position: int
    status: str
    key_id: str | None = None
    request_id: str | None = None
    grant_id: str | None = None
    charged: int = 0
    derived_charge: int | None = None
    provider_loss: int | None = None
    reason: str | None = None
    report: str | None = None


@dataclass(frozen=True)
class LedgerFigures:
    """One key's figures in base units: what its purchases placed on it, what reported usage was charged,
    and what the authority cancelled of its reversed purchases.

    Nothing remains of a key charged more than it was sold, as one an operator
    raised the balance of can be: an adjustment is no purchase.
    """

    purchased: int
    charged: int
    cancelled: int

    @property
    def remaining(self) -> int:
        return max(self.purchased - self.charged - self.cancelled, 0)


@dataclass(frozen=True)
class KeyReports:
    """One page of a key's entries, and the position the next page reads after."""

    entries: tuple[LedgerEntry, ...]
    next: int


class UsageLedgerRepository:
    """The ledger's entries in the domain's table, and the deliveries a key's grants came from."""

    def __init__(self, db_path: str, contributions: SellingContributions) -> None:
        self._db_path = db_path
        self._contributions = contributions
        self._table = contributions.table(USAGE_LEDGER_TABLE)
        self._settlement = SettlementRepository(db_path, contributions)

    def position(self) -> int:
        """The last position the ledger accounts for; 0 before it has read any report."""
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            return self._position(conn)
        finally:
            conn.close()

    def _position(self, conn: sqlite3.Connection) -> int:
        # Entries never overlap, so the highest position's entry ends last, and
        # the primary key finds it without reading the rest of the ledger.
        last = conn.execute(
            f"SELECT last_position FROM {self._table} ORDER BY position DESC LIMIT 1"
        ).fetchone()
        return 0 if last is None else int(last[0])

    def issued_grant(self, request: ReportedRequest) -> IssuedGrant | None:
        """The grant ``request`` names, where this storefront issued it on the key it names."""
        for negotiation_id, accepted in self._deliveries(request.key_id):
            if fulfillment_id(self._contributions.label, negotiation_id) == request.grant_id:
                return IssuedGrant(
                    grant_id=request.grant_id,
                    key_id=request.key_id,
                    subject=issuance_subject(
                        self._contributions,
                        accepted.listing_resource,
                        listing_id=accepted.listing_id,
                        settlement_option=accepted.settlement_option,
                    ),
                )
        return None

    def figures(self, key_id: str) -> LedgerFigures:
        """``key_id``'s purchases, charges and cancellations, summed exactly outside SQLite, whose integers hold 64 bits."""
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            charges = conn.execute(
                f"SELECT charged FROM {self._table} WHERE key_id = ? AND status = '{CHARGED}'", (key_id,)
            ).fetchall()
        finally:
            conn.close()
        deliveries = self._deliveries(key_id)
        return LedgerFigures(
            purchased=sum(accepted.quantity for _, accepted in deliveries),
            charged=sum(int(charged) for (charged,) in charges),
            cancelled=sum(self._cancelled(negotiation_id) for negotiation_id, _ in deliveries),
        )

    def _cancelled(self, negotiation_id: str) -> int:
        """What the authority answered it cancelled of one purchase; 0 where nothing of it is cancelled."""
        reversal = self._settlement.reversal(negotiation_id)
        return 0 if reversal is None or reversal["cancelled"] is None else reversal["cancelled"]

    def entries(self) -> list[LedgerEntry]:
        """Every entry, in order of position."""
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            rows = conn.execute(f"SELECT {_ENTRY_COLUMNS} FROM {self._table} ORDER BY position").fetchall()
        finally:
            conn.close()
        return [_entry_of(row) for row in rows]

    def reports(self, key_id: str, *, after: int, limit: int) -> KeyReports:
        """``key_id``'s entries after a position an earlier page answered, or 0, at most ``limit`` of them.

        An entry that names no key, a gap or a report that could not be read,
        may be any key's and is among them. A page that holds every entry there
        is answers the ledger's own position, so the next one reads past the
        entries of other keys.
        """
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            # One snapshot, so no entry recorded between the two reads is passed over.
            conn.execute("BEGIN")
            rows = conn.execute(
                f"SELECT {_ENTRY_COLUMNS} FROM {self._table} "
                "WHERE position > ? AND (key_id = ? OR key_id IS NULL) ORDER BY position LIMIT ?",
                (after, key_id, limit),
            ).fetchall()
            position = self._position(conn)
        finally:
            conn.close()
        entries = tuple(_entry_of(row) for row in rows)
        if len(entries) == limit:
            return KeyReports(entries, entries[-1].last_position)
        return KeyReports(entries, max(after, position))

    def record(self, entries: Sequence[LedgerEntry]) -> list[LedgerEntry]:
        """Record, in one transaction, the entries past the ledger's position; return those recorded.

        A position already accounted for records nothing more, so a run read
        twice, by a step beside the loop's timer say, is recorded once. A
        request already charged at an earlier position is recorded as refused:
        each key and request is charged once.
        """
        recorded: list[LedgerEntry] = []
        now = injected_time.now_datetime().isoformat()
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            conn.execute("BEGIN IMMEDIATE")
            position = self._position(conn)
            for entry in entries:
                if entry.last_position <= position:
                    continue
                if entry.status == CHARGED:
                    entry = self._charged_once(conn, entry)
                conn.execute(
                    f"INSERT INTO {self._table}"
                    "(position, last_position, status, key_id, request_id, grant_id, charged, "
                    " derived_charge, provider_loss, reason, report, recorded_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        entry.position, entry.last_position, entry.status, entry.key_id,
                        entry.request_id, entry.grant_id, str(entry.charged),
                        _text(entry.derived_charge), _text(entry.provider_loss),
                        entry.reason, entry.report, now,
                    ),
                )
                recorded.append(entry)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
        return recorded

    def _charged_once(self, conn: sqlite3.Connection, entry: LedgerEntry) -> LedgerEntry:
        earlier = conn.execute(
            f"SELECT position FROM {self._table} "
            f"WHERE key_id = ? AND request_id = ? AND status = '{CHARGED}'",
            (entry.key_id, entry.request_id),
        ).fetchone()
        if earlier is None:
            return entry
        return _refused(
            entry.position,
            entry.report,
            f"the request is already charged at position {earlier[0]}",
            ReportedRequest(entry.key_id, entry.request_id, entry.grant_id),
        )

    def _deliveries(self, key_id: str) -> list[tuple[str, Delivery]]:
        return [
            (evidence.negotiation_id, delivery(self._contributions, evidence, require_verified=False))
            for evidence in self._settlement.issued_to_key(key_id)
        ]


_ENTRY_COLUMNS = (
    "position, last_position, status, key_id, request_id, grant_id, charged, "
    "derived_charge, provider_loss, reason, report"
)


def _entry_of(row: Sequence[Any]) -> LedgerEntry:
    return LedgerEntry(*row[:6], int(row[6]), _amount(row[7]), _amount(row[8]), *row[9:])


def _text(amount: int | None) -> str | None:
    return None if amount is None else str(amount)


def _amount(text: str | None) -> int | None:
    return None if text is None else int(text)


def _refused(
    position: int, report: str | None, reason: str, request: ReportedRequest | None = None
) -> LedgerEntry:
    return LedgerEntry(
        position,
        position,
        REFUSED,
        key_id=request.key_id if request else None,
        request_id=request.request_id if request else None,
        grant_id=request.grant_id if request else None,
        reason=reason,
        report=report,
    )


class UsageLedger:
    """One storefront's ledger, read from its authority a step at a time.

    Each collaborator is read when a step runs, and a step taken before the
    storefront has composed one is refused.
    """

    def __init__(
        self,
        contributions: SellingContributions,
        *,
        database_path: Callable[[], str | None],
        authority: Callable[[], AuthorityClient | None],
        trusted_issuers: Callable[[], TrustedIdentitySet | None],
        reports_per_read: int = REPORTS_PER_READ,
    ) -> None:
        if contributions.usage_reporting is None:
            raise ValueError("a usage ledger needs the domain's usage reporting")
        self._contributions = contributions
        self._reporting: UsageReporting = contributions.usage_reporting
        self._database_path = database_path
        self._authority = authority
        self._trusted_issuers = trusted_issuers
        self._reports_per_read = reports_per_read

    def repository(self) -> UsageLedgerRepository:
        path = self._database_path()
        if path is None:
            raise LifecycleRouteError(503, "storefront persistence is not initialized")
        return UsageLedgerRepository(path, self._contributions)

    async def figures(self, key_ids: Sequence[str]) -> dict[str, LedgerFigures]:
        """Each key's figures as the ledger stands, read without asking the authority."""
        repository = self.repository()
        return await asyncio.to_thread(lambda: {key_id: repository.figures(key_id) for key_id in key_ids})

    async def reports(self, key_id: str, *, after: int, limit: int) -> KeyReports:
        """One page of a key's entries as the ledger stands, read without asking the authority."""
        return await asyncio.to_thread(self.repository().reports, key_id, after=after, limit=limit)

    def authority_principals(self) -> tuple[Identity, ...]:
        """The principals this ledger verifies the authority's reports against."""
        trusted = self._trusted_issuers()
        if trusted is None:
            raise LifecycleRouteError(503, "the authority client is not composed")
        return trusted.identities

    async def step(self) -> Mapping[str, Any]:
        """Read every report after the ledger's position and record each, a page at a time.

        A page is recorded, its position with it, before the next is read,
        since reading after a position tells the authority every report up to it
        was received and may be pruned. A read that fails raises, leaving the
        ledger at the last page recorded.
        """
        repository = self.repository()
        authority, trusted = self._authority(), self._trusted_issuers()
        if authority is None or trusted is None:
            raise LifecycleRouteError(503, "the authority client is not composed")
        recorded: Counter[str] = Counter()
        while True:
            after = await asyncio.to_thread(repository.position)
            page = await authority.list_usage_reports(after=after, limit=self._reports_per_read)
            if page.reports:
                recorded.update(
                    await asyncio.to_thread(self._record, repository, after, page.reports, trusted)
                )
            if len(page.reports) < self._reports_per_read:
                break
        return {
            CHARGED: recorded[CHARGED],
            REFUSED: recorded[REFUSED],
            "gaps": recorded[GAP],
            "position": await asyncio.to_thread(repository.position),
        }

    def _record(
        self,
        repository: UsageLedgerRepository,
        after: int,
        reports: Sequence[UsageReport],
        trusted: TrustedIdentitySet,
    ) -> list[str]:
        entries: list[LedgerEntry] = []
        expected = after + 1
        for report in reports:
            if report.position < expected:
                raise UsageReportsOutOfOrder(
                    f"the authority answered position {report.position} where {expected} or later was due"
                )
            if report.position > expected:
                entries.append(
                    LedgerEntry(
                        expected,
                        report.position - 1,
                        GAP,
                        reason="the authority holds no report at these positions",
                    )
                )
            entries.append(self._entry(repository, report, trusted))
            expected = report.position + 1
        recorded = repository.record(entries)
        for entry in recorded:
            if entry.status != CHARGED:
                logger.warning(
                    "[USAGE_LEDGER] %s at positions %d to %d charges nothing: %s",
                    entry.status, entry.position, entry.last_position, entry.reason,
                )
        return [entry.status for entry in recorded]

    def _entry(
        self, repository: UsageLedgerRepository, report: UsageReport, trusted: TrustedIdentitySet
    ) -> LedgerEntry:
        request: ReportedRequest | None = None
        try:
            request = self._reporting.read(report.evidence)
            grant = repository.issued_grant(request)
            if grant is None:
                raise UsageReportRefused(
                    f"this storefront issued no grant {request.grant_id} on key {request.key_id}"
                )
            verified = self._reporting.verify(report.evidence, grant, trusted_issuers=trusted)
            if verified.debited > verified.derived_charge:
                raise UsageReportRefused(
                    f"the authority debited {verified.debited}, more than the {verified.derived_charge} derived"
                )
        except UsageReportRefused as refusal:
            return _refused(report.position, report.evidence, str(refusal), request)
        return LedgerEntry(
            report.position,
            report.position,
            CHARGED,
            key_id=request.key_id,
            request_id=request.request_id,
            grant_id=request.grant_id,
            charged=verified.debited,
            derived_charge=verified.derived_charge,
            provider_loss=verified.derived_charge - verified.debited,
            report=report.evidence,
        )
