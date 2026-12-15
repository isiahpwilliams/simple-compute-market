"""The buyer's own copy of a metered key's signed usage reports.

A storefront relays the reports its ledger keeps of a key to the key's owner.
The buyer keeps each in a run log as it reads the key, rather than when it has
a dispute: a storefront that later refuses to relay them costs the buyer only
the reports it had not yet read. A refused report and a missing position are
kept as the storefront marked them. A report whose signature does not verify
against the authority the storefront names is kept too, marked unverified: it
is the storefront's word, not the authority's.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
from arkhai_api_contracts.models import KeyUsageReport, KeyUsageReportsResponse
from arkhai_api_contracts.storefront_routes import BUYER_USAGE_REPORTS_LIST
from core_buyer.run_log import RunLog, RunLogError, read_run_identity
from market_identity import CanonicalizationError, Identity, Signer, TrustedIdentitySet, canonical_json
from pydantic import ValidationError
from storefront_client import StorefrontClient, StorefrontClientError

from arkhai_api_buying.contributions import VerifyUsageReport

#: The run-log event that keeps one page of a key's reports.
KEPT_EVENT = "usage_reports_kept"

#: The pages one sync reads. A storefront decides how few reports a page holds
#: and whether there is another, so without a bound it could keep the buyer reading.
PAGES_PER_SYNC = 100

#: The seconds one sync waits on the storefront in all. The client's own timeout
#: bounds each step of an answer, so a storefront sending one slowly enough would
#: hold the buyer, and a dispute that syncs before it files, for as long as it liked.
SYNC_SECONDS = 60.0


async def read_key_usage_reports(
    seller_url: str,
    key_id: str,
    *,
    signer: Signer,
    publishers: TrustedIdentitySet,
    after: int = 0,
    limit: int = 100,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = 30.0,
) -> KeyUsageReportsResponse:
    """The usage reports ``seller_url`` holds of one of the signer's keys, after a position.

    Signed, verified and refused as the key read is. A storefront
    whose domain meters nothing serves no such read and answers 404.
    """
    async with StorefrontClient(
        seller_url,
        signer,
        caller_role=BUYER_USAGE_REPORTS_LIST.role,
        expected_publishers=publishers,
        timeout=timeout,
        transport=transport,
    ) as client:
        answer = await client.authenticated_request(
            BUYER_USAGE_REPORTS_LIST.method,
            BUYER_USAGE_REPORTS_LIST.path.format(key_id=quote(key_id, safe="")),
            role=BUYER_USAGE_REPORTS_LIST.role,
            operation=BUYER_USAGE_REPORTS_LIST.operation,
            resource=key_id,
            params={"after": after, "limit": limit},
        )
    return KeyUsageReportsResponse.model_validate(answer)


# --- what the buyer holds --------------------------------------------------------


@dataclass(frozen=True)
class KeptReport:
    """One position, or run of missing positions, as the storefront relayed it and the buyer judged it.

    ``issuer`` and ``recorded_at`` are the signer's and its instant, for a
    report whose signature verified; ``unverified`` says why one did not.
    """

    position: int
    last_position: int
    status: str
    evidence: str | None
    reason: str | None
    issuer: Identity | None
    recorded_at: int | None
    unverified: str | None


@dataclass(frozen=True)
class KeptReports:
    """Every report the buyer keeps of one key, in position order.

    ``authority`` is the principals the storefront has named as the reports' signers.
    """

    authority: tuple[Identity, ...]
    reports: tuple[KeptReport, ...]

    @property
    def last_position(self) -> int:
        """The last position kept, which the next read starts after; 0 before any."""
        return max((report.last_position for report in self.reports), default=0)


def kept_reports(
    runs: Iterable[tuple[str, Sequence[Mapping[str, Any]]]], *, seller_url: str, key_id: str
) -> KeptReports:
    """What ``runs`` keep of ``key_id`` at ``seller_url``, from whichever run a page was kept in.

    Two commands reading one key at once may each keep a page, so a position is
    taken once.
    """
    authority: dict[Identity, None] = {}
    reports: dict[int, KeptReport] = {}
    for _run_id, events in runs:
        for event in events:
            if event.get("event") != KEPT_EVENT:
                continue
            if (event["seller_url"], event["key_id"]) != (seller_url, key_id):
                continue
            authority.update(dict.fromkeys(Identity.model_validate(named) for named in event["authority"]))
            for kept in event["reports"]:
                issuer = kept["issuer"]
                reports.setdefault(
                    kept["position"],
                    KeptReport(**{**kept, "issuer": None if issuer is None else Identity.model_validate(issuer)}),
                )
    return KeptReports(
        authority=tuple(authority),
        reports=tuple(reports[position] for position in sorted(reports)),
    )


# --- keeping new reports -----------------------------------------------------------


def _judged(
    report: KeyUsageReport, key_id: str, trusted: TrustedIdentitySet, verify: VerifyUsageReport
) -> dict[str, Any]:
    record = {**report.model_dump(mode="json"), "issuer": None, "recorded_at": None, "unverified": None}
    if report.evidence is None:
        return record
    try:
        verified = verify(report.evidence, trusted)
        if verified.key_id != key_id:
            raise ValueError("the report charges another key")
    except ValueError as exc:
        return {**record, "unverified": str(exc)}
    return {**record, "issuer": verified.issuer.model_dump(mode="json"), "recorded_at": verified.recorded_at}


def _in_order(page: KeyUsageReportsResponse, key_id: str, after: int) -> bool:
    """Whether the page is of ``key_id`` and every position moves past the last one kept.

    The page's own ``next`` is not read: a storefront naming one past the
    reports it sent would have the buyer skip those it left out.
    """
    last = after
    for report in page.reports:
        if report.position <= last or report.last_position < report.position:
            return False
        last = report.last_position
    return page.key_id == key_id


def _span(report: KeyUsageReport) -> str:
    if report.last_position == report.position:
        return str(report.position)
    return f"{report.position} to {report.last_position}"


def sync(
    seller_url: str,
    key_id: str,
    *,
    run_id: str,
    runs: Iterable[tuple[str, Sequence[Mapping[str, Any]]]],
    verify: VerifyUsageReport,
    signer: Signer,
    publishers: TrustedIdentitySet,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, ...]:
    """Keep the key's reports past the last position ``runs`` keep, in ``run_id``'s log.

    Each page is kept before the next is read, so an interrupted read loses
    none it was answered, and the next sync goes on from there. Answers what the
    buyer should know: how many reports were kept, which the storefront refused
    or says are missing, which did not verify, and why a read stopped early. A
    missing run's end is the storefront's word and the next sync starts after
    it, so a run named too long would otherwise end the buyer's record unseen.
    """
    after = kept_reports(runs, seller_url=seller_url, key_id=key_id).last_position
    kept = 0
    refused: list[int] = []
    missing: list[str] = []
    unverified: list[int] = []
    stopped: str | None = None
    deadline = time.monotonic() + SYNC_SECONDS
    try:
        log = RunLog.open(run_id, signer=signer, profile_id=read_run_identity(run_id).profile_id)
        for _page in range(PAGES_PER_SYNC):
            page = asyncio.run(
                asyncio.wait_for(
                    read_key_usage_reports(
                        seller_url, key_id, signer=signer, publishers=publishers, after=after, transport=transport
                    ),
                    deadline - time.monotonic(),
                )
            )
            if not _in_order(page, key_id, after):
                stopped = "the storefront's answer is not the key's reports in order"
                break
            if not page.reports:
                break
            trusted = TrustedIdentitySet(identities=tuple(page.authority))
            judged = [_judged(report, key_id, trusted, verify) for report in page.reports]
            try:
                canonical_json(judged)
            except CanonicalizationError:
                # A case states every position kept, in canonical JSON, so one kept
                # entry that has no such form would stop every case about the key.
                stopped = "the storefront's answer holds a value no case could state"
                break
            log.event(
                KEPT_EVENT,
                seller_url=seller_url,
                key_id=key_id,
                authority=[named.model_dump(mode="json") for named in page.authority],
                after=after,
                reports=judged,
            )
            kept += sum(report.status != "missing" for report in page.reports)
            refused += [report.position for report in page.reports if report.status == "refused"]
            missing += [_span(report) for report in page.reports if report.status == "missing"]
            unverified += [record["position"] for record in judged if record["unverified"] is not None]
            after = page.reports[-1].last_position
        else:
            stopped = "one read takes no more, and the next `keys` goes on from there"
    except TimeoutError:
        stopped = f"the storefront did not answer within {SYNC_SECONDS:g} seconds"
    except StorefrontClientError as exc:
        stopped = (
            "the storefront's answer did not authenticate"
            if exc.body is None
            else f"the storefront refused with {exc.status_code}"
        )
    except httpx.HTTPError as exc:
        stopped = f"the storefront could not be reached: {exc}"
    except ValidationError:
        stopped = "the storefront's answer is not the usage-report read's"
    except (RunLogError, OSError) as exc:
        stopped = f"the run log refused them: {exc}"
    notes = []
    if kept:
        notes.append(f"{key_id}: kept {kept} new usage report{'' if kept == 1 else 's'}")
    if refused:
        positions = ", ".join(str(position) for position in refused)
        notes.append(f"{key_id}: the storefront refused the reports at positions {positions}")
    if missing:
        notes.append(
            f"{key_id}: the storefront says no report is held at positions {', '.join(missing)}; "
            "later reads go on after them"
        )
    if unverified:
        positions = ", ".join(str(position) for position in unverified)
        notes.append(
            f"{key_id}: the reports at positions {positions} do not verify against the authority "
            "the storefront names, and are kept as unverified"
        )
    if stopped is not None:
        notes.append(f"{key_id}: its later usage reports were not kept: {stopped}")
    return tuple(notes)


__all__ = [
    "KEPT_EVENT",
    "KeptReport",
    "KeptReports",
    "kept_reports",
    "read_key_usage_reports",
    "sync",
]
