"""`market <command> dispute` — the buyer's case about a payment purchase, at its Agreement's dispute authority.

The buyer files from what it holds. The accepted Agreement, the delivery and the
key's usage reports come from its own run logs, and the receipt from the
payments authority. A purchase has one case and no later way to add to it, so a
metered key's newest reports are asked of the storefront before a new filing. The
filing never depends on the answer: a storefront that gives none, or a bad one,
costs the case only the reports the buyer had not yet kept. The authority's
operator rules the case; nothing here computes a remedy.

The command knows no dispute interface. The buyer composing it hands it one
``OpenCaseFiler`` for each interface it can file through, and the Agreement's
authority selects among them.

One purchase has one case. The exact filing is recorded in the purchase's run
log before it is sent, and a repeat sends the same bytes under the same
operation key, so the authority answers a repeat with the case it already
holds. Only a filing whose last answer was a refusal is replaced, and a refusal
does not show that no case is held: an earlier answer may have been lost, or the
credential refused before the filing was looked at. So the authority's own
record is read before any new filing, and a case it holds of the buyer's stands.

This module is a command module: its factories are its seams.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NoReturn, Protocol

import injected_time
import typer
from arkhai_api_buying import keys
from arkhai_api_buying.common import resolve_recovery_buyer_identity
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition
from arkhai_api_buying.usage_reports import KeptReports, kept_reports
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.run_log import RunLog, RunLogError, read_run
from market_arkhai_payments import (
    ARKHAI_PAYMENTS_MECHANISM,
    ArkhaiPaymentsConfig,
    ArkhaiPaymentsConfigurationError,
    ClientForOwner,
    PaymentAdapter,
    PaymentsError,
    PaymentSettlementData,
    SignedReceipt,
    payments_client_for_owner,
    pinned_snapshot_verifier,
)
from market_arkhai_payments.canonical import jcs_bytes, wire_json
from market_config.config_loader import load_user_config
from market_core.schemas import Agreement
from market_deal_lifecycle.adapters import DisputeBinding, InterfaceRequest
from market_deal_lifecycle.configuration import DisputeCredential, dispute_config
from market_deal_lifecycle.operations import OperationKeys
from market_deal_lifecycle.terms import DisputeAuthority, decode_terms
from market_deal_lifecycle_contracts.models import (
    Accepted,
    AuthorityView,
    LifecycleCommand,
    LifecycleOutcome,
    Rejected,
)
from market_identity import Identity, canonical_json, principal_text
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from arkhai_api_buying_arkhai_payments.payments import serviceable_payments_config

#: The run-log events of a purchase's case: the exact filing under its operation
#: key, each time it is sent, and each answer.
FILING_EVENT = "dispute_filing"
SENT_EVENT = "dispute_sent"
ANSWERED_EVENT = "dispute_answered"

#: What the run log keeps of a delivery that the case states. The secret is not
#: among them, so no record a run log holds can carry one into a case.
_DELIVERY_FIELDS = ("key_id", "base_url", "service_name", "balance")


class CaseFiler(Protocol):
    """A dispute interface's adapter, bound to one Agreement and its authority."""

    def effects_request(
        self, effects: Sequence[dict[str, Any]], *, claim: str, items: Sequence[dict[str, Any]]
    ) -> InterfaceRequest:
        """The filing's request, raising ``ValueError`` for one the interface does not admit."""
        ...

    async def read(self) -> AuthorityView:
        """The authority's record of the Agreement; its outcome says whether the record could be read."""
        ...

    async def submit(
        self, command: LifecycleCommand, request: InterfaceRequest | None, keys: OperationKeys
    ) -> LifecycleOutcome: ...


OpenCaseFiler = Callable[
    [DisputeBinding, dict[str, Any], DisputeCredential], AbstractAsyncContextManager[CaseFiler]
]
"""Opens the adapter for one Agreement under the buyer's credential for its authority.

It raises ``ValueError`` or ``OSError`` for a credential it cannot use, before any request.
"""


# --- the command's factories ------------------------------------------------------


def buyer_identity(run_id: str) -> ResolvedBuyerIdentity:
    """The identity the purchase was recorded under."""
    return resolve_recovery_buyer_identity(run_id)


def buyer_configuration() -> Mapping[str, Any]:
    """The buyer's configuration, holding its payments section and dispute credentials."""
    return load_user_config()


def payments_clients(config: ArkhaiPaymentsConfig) -> ClientForOwner:
    """The payments authority's client for an account."""
    return lambda account: payments_client_for_owner(config, account)


# --- the purchase -----------------------------------------------------------------


@dataclass(frozen=True)
class Purchase:
    """A payment purchase as the buyer's run log holds it."""

    run_id: str
    events: Sequence[Mapping[str, Any]]
    agreement_bytes: bytes
    agreement: dict[str, Any]
    accepted_at: int
    data: PaymentSettlementData
    authority: DisputeAuthority

    @property
    def negotiation_id(self) -> str:
        return str(self.agreement["negotiation_id"])

    @property
    def seller(self) -> str:
        return principal_text(Identity.model_validate(self.agreement["seller"]))

    @property
    def buyer(self) -> str:
        return principal_text(Identity.model_validate(self.agreement["buyer"]))


def _instant(event: Mapping[str, Any]) -> int:
    return int(datetime.fromisoformat(str(event["ts"])).timestamp())


def find_purchase(runs: keys.Runs, negotiation_id: str, *, command_path: str) -> Purchase:
    """The payment purchase ``negotiation_id`` agreed; raises ``ValueError`` when there is none to dispute."""
    for run_id, events in runs:
        if keys.started_by(events, command_path) is None:
            continue
        for event in events:
            if not event.get("agreement_bytes"):
                continue
            raw = base64.b64decode(event["agreement_bytes"], validate=True)
            agreement = json.loads(raw)
            if agreement.get("negotiation_id") != negotiation_id:
                continue
            option = Agreement.model_validate(agreement).settlement
            if option is None or option.settlement_schema != ARKHAI_PAYMENTS_MECHANISM:
                raise ValueError(f"negotiation {negotiation_id!r} was not paid through Arkhai payments")
            terms = decode_terms(option.lifecycle)
            if terms is None:
                raise ValueError(f"the Agreement of {negotiation_id!r} names no dispute authority")
            data = PaymentSettlementData.parse(event.get("settlement_data"))
            data.require_bound_to(agreement)
            return Purchase(
                run_id=run_id,
                events=events,
                agreement_bytes=raw,
                agreement=agreement,
                accepted_at=_instant(event),
                data=data,
                authority=terms.adjudication.dispute,
            )
    raise ValueError(f"no run of `{command_path}` records an accepted Agreement for {negotiation_id!r}")


# --- the evidence -----------------------------------------------------------------


def _item(kind: str, body: bytes, *, producer: str, at: int) -> dict[str, Any]:
    return {
        "kind": kind,
        "producer": producer,
        "at": at,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": base64.urlsafe_b64encode(body).decode().rstrip("="),
    }


def _delivery(purchase: Purchase) -> tuple[dict[str, Any], int] | None:
    """The public fields of the purchase's last delivery and when it was recorded; ``None`` before one."""
    delivered = fulfillment = None
    for event in purchase.events:
        if event.get("event") in keys.DELIVERY_EVENTS:
            delivered = event
        if event.get("event") == "run_ended":
            fulfillment = event.get("fulfillment_uid") or fulfillment
    if delivered is None:
        return None
    # A legacy record nests the credential, its secret included, under ``credentials``.
    nested = delivered.get("credentials")
    source = nested if isinstance(nested, Mapping) else delivered
    stated = {name: source[name] for name in _DELIVERY_FIELDS if source.get(name) is not None}
    if fulfillment is not None:
        stated["fulfillment_uid"] = fulfillment
    return {"negotiation_id": purchase.negotiation_id, **stated}, _instant(delivered)


#: The evidence kind of one report the authority signed.
_REPORT_KIND = "arkhai.api.usage-report.v1"


def _report_items(kept: KeptReports, *, key_id: str, buyer: str) -> list[dict[str, Any]]:
    """Each report the authority signed, byte for byte, then the buyer's account of every position it kept.

    The account carries what the signed bytes cannot: the storefront's refusals
    and missing positions, and a report that did not verify, which no signer is
    named for.
    """
    if not kept.reports:
        return []
    signed = [
        _item(
            _REPORT_KIND,
            report.evidence.encode(),
            producer=principal_text(report.issuer),
            at=report.recorded_at,
        )
        for report in kept.reports
        if report.evidence is not None and report.issuer is not None and report.recorded_at is not None
    ]
    account = {
        "key_id": key_id,
        "authority": [principal_text(named) for named in kept.authority],
        "positions": [
            {
                "position": report.position,
                "last_position": report.last_position,
                "status": report.status,
                "reason": report.reason,
                **(
                    {"unverified": report.unverified, "evidence": report.evidence}
                    if report.unverified is not None
                    else {}
                ),
            }
            for report in kept.reports
        ],
    }
    return [
        *signed,
        _item(
            "arkhai.api.usage-report-positions.v1",
            canonical_json(account),
            producer=buyer,
            at=injected_time.now(),
        ),
    ]


def evidence(purchase: Purchase, receipt: SignedReceipt, runs: keys.Runs) -> list[dict[str, Any]]:
    """The case's evidence: the Agreement, the receipt, the public delivery and the kept usage reports."""
    items = [
        _item(
            "arkhai.agreement.v1", purchase.agreement_bytes, producer=purchase.seller, at=purchase.accepted_at
        ),
        _item(
            "arkhai.payments.receipt.v1",
            jcs_bytes(wire_json(receipt)),
            producer=principal_text(Identity.model_validate(wire_json(receipt)["receipt"]["issuer"])),
            at=receipt.receipt.approvedAt,
        ),
    ]
    delivery = _delivery(purchase)
    if delivery is None:
        return items
    stated, at = delivery
    items.append(_item("arkhai.api.delivery.v1", canonical_json(stated), producer=purchase.buyer, at=at))
    seller_url, _publishers = keys.run_storefront(purchase.events)
    if seller_url is not None and stated.get("key_id"):
        key_id = str(stated["key_id"])
        kept = kept_reports(runs, seller_url=seller_url, key_id=key_id)
        items += _report_items(kept, key_id=key_id, buyer=purchase.buyer)
    return items


def sync_reports(purchase: Purchase, runs: keys.Runs, settlement: BuyerSettlementComposition) -> tuple[str, ...]:
    """Keep the purchased key's newest reports as `keys` keeps them; answers what the buyer should know of it.

    It never raises for what the storefront does: the seller is the other party
    to the case, and its answer must not decide whether the case is filed.
    """
    verify = settlement.contributions.verify_usage_report
    delivery = _delivery(purchase)
    if verify is None or delivery is None:
        return ()
    key_id = delivery[0].get("key_id")
    seller_url, _publishers = keys.run_storefront(purchase.events)
    storefront = next(
        (
            recorded
            for recorded in keys.recorded_storefronts(runs, command_path=settlement.contributions.command_path)
            if recorded.seller_url == seller_url and key_id in {key.key_id for key in recorded.keys}
        ),
        None,
    )
    unread = f"{key_id}: the newest usage reports could not be read"
    if storefront is None:
        return (f"{unread}: no run records a storefront to ask",)
    try:
        answer = keys.read_storefront(storefront, runs=runs, verify_usage_report=verify, only_key=key_id)
    except Exception as exc:  # whatever the other party answered, the case is filed
        return (f"{unread}: the storefront's answer could not be read: {type(exc).__name__}",)
    if answer.keys is None:
        return (*answer.notes, f"{unread}: {answer.unreadable or f'the storefront refused: {answer.refusal}'}")
    if not any(key.key_id == key_id and key.ledger is not None for key in answer.keys.keys):
        return (*answer.notes, f"{unread}: the storefront answered no ledger of the key")
    return answer.notes or (f"{key_id}: the storefront relayed no newer usage reports",)


def read_receipt(purchase: Purchase, config: ArkhaiPaymentsConfig) -> SignedReceipt:
    """The purchase's signed receipt, from the payments authority's verified record."""
    payments = PaymentAdapter(
        purchase.agreement,
        purchase.data,
        account=purchase.data.mandate.from_.root,
        client_for_owner=payments_clients(config),
        verify_snapshot=pinned_snapshot_verifier(purchase.agreement, purchase.data, config),
    )
    return payments.snapshots.now().snapshot.receipt


# --- the filing -------------------------------------------------------------------


@dataclass(frozen=True)
class Filing:
    """One recorded filing, and every send and answer of it in the order they were recorded."""

    operation_key: str
    claim: str
    effects: list[dict[str, Any]]
    request: dict[str, Any]
    reports: int
    exchanges: tuple[Mapping[str, Any], ...]

    @property
    def asks(self) -> tuple[str, list[dict[str, Any]]]:
        """The claim and the outcome it asks for."""
        return self.claim, self.effects

    @property
    def accepted(self) -> Mapping[str, Any] | None:
        return next((event for event in self.exchanges if event.get("status") == "accepted"), None)

    @property
    def refused(self) -> bool:
        """Whether its last send was answered by a refusal, rather than by a case or not at all."""
        return (
            self.accepted is None and bool(self.exchanges) and self.exchanges[-1].get("status") == "rejected"
        )


def recorded_filings(events: Sequence[Mapping[str, Any]]) -> list[Filing]:
    """Every filing recorded for the purchase, in order; only the last may still be sent.

    Two commands filing at once may record the same operation key; the first
    record is the filing, so both send one content under it.
    """
    recorded: dict[str, Mapping[str, Any]] = {}
    for event in events:
        if event.get("event") == FILING_EVENT:
            recorded.setdefault(event["operation_key"], event)
    return [
        Filing(
            operation_key=key,
            claim=filing["claim"],
            effects=filing["effects"],
            request=filing["request"],
            reports=filing["reports"],
            exchanges=tuple(
                event
                for event in events
                if event.get("event") in (SENT_EVENT, ANSWERED_EVENT) and event["operation_key"] == key
            ),
        )
        for key, filing in recorded.items()
    ]


def _answer(outcome: LifecycleOutcome) -> dict[str, Any]:
    if isinstance(outcome, Accepted) and outcome.filing is not None:
        return {
            "status": "accepted",
            "case_ref": outcome.filing.case_ref,
            "parts": [part.model_dump(mode="json") for part in outcome.filing.parts],
        }
    if isinstance(outcome, Rejected):
        return {"status": "rejected", "reason": outcome.reason}
    # Pending and unknown alike: the authority may hold the case, so the same
    # filing is sent again rather than replaced.
    return {"status": "unresolved", "reason": getattr(outcome, "reason", "the authority gave no case")}


async def _held_case(filer: CaseFiler, purchase: Purchase) -> str | None:
    """The case the authority's record shows the buyer filed on the purchase; ``None`` when it shows none."""
    view = await filer.read()
    if not isinstance(view.outcome, Accepted):
        reason = getattr(view.outcome, "reason", "it gave no answer")
        raise ValueError(f"the dispute authority's record of this purchase cannot be read: {reason}")
    payer = purchase.data.mandate.from_.root
    return next((event.case_ref for event in view.disputes if event.kind == "filed" and event.actor == payer), None)


def _record_answer(log: RunLog, filing: Filing, answer: Mapping[str, Any]) -> None:
    try:
        log.event(ANSWERED_EVENT, operation_key=filing.operation_key, **answer)
    except (RunLogError, OSError) as exc:
        # The authority has answered, which a failing disk must not hide; a
        # repeat finds the same case.
        typer.secho(f"The run log could not record this answer: {exc}", err=True, fg=typer.colors.YELLOW)


async def _file(
    settlement: BuyerSettlementComposition,
    purchase: Purchase,
    runs: keys.Runs,
    open_filer: OpenCaseFiler,
    *,
    claim: str,
    effects: list[dict[str, Any]],
    filings: Sequence[Filing],
) -> dict[str, Any]:
    document = buyer_configuration()
    credential = dispute_config(document, role="buyer").credential_for(purchase.authority)
    if credential is None:
        raise ValueError(f"no dispute credential is configured for the authority at {purchase.authority.origin}")
    identity = buyer_identity(purchase.run_id)
    log = RunLog.open(purchase.run_id, signer=identity.signer, profile_id=identity.profile_id)
    binding = DisputeBinding(purchase.negotiation_id, purchase.data.transaction_id, purchase.authority)
    async with open_filer(binding, purchase.agreement, credential) as filer:
        filing = filings[-1] if filings else None
        if filing is None or filing.refused:
            held = await _held_case(filer, purchase)
            if held is not None:
                # Any filing recorded may be the one it holds, so the case is
                # this claim's only when every one of them made this claim.
                if filing is None or any(earlier.asks != (claim, effects) for earlier in filings):
                    raise ValueError(f"the dispute authority already holds case {held} of yours on this purchase")
                answer = {"status": "accepted", "case_ref": held, "parts": []}
                _record_answer(log, filing, answer)
                return answer
            config = serviceable_payments_config(settlement.resolve_policy(document).config)
            items = evidence(purchase, read_receipt(purchase, config), runs)
            request = filer.effects_request(effects, claim=claim, items=items)
            log.event(
                FILING_EVENT,
                operation_key=f"dispute:{len(filings) + 1}",
                claim=claim,
                effects=effects,
                request=request.model_dump(mode="json"),
                reports=sum(item["kind"] == _REPORT_KIND for item in items),
            )
            filing = recorded_filings(read_run(purchase.run_id, signer=identity.signer))[-1]
            if filing.asks != (claim, effects):
                raise ValueError("another command recorded a different filing for this purchase at the same time")
        log.event(SENT_EVENT, operation_key=filing.operation_key)
        answer = _answer(
            await filer.submit(
                LifecycleCommand(
                    negotiation_id=purchase.negotiation_id, kind="dispute", operation_key=filing.operation_key
                ),
                InterfaceRequest.model_validate(filing.request),
                OperationKeys(purchase.negotiation_id, filing.operation_key),
            )
        )
    answer["reports"] = filing.reports
    _record_answer(log, filing, answer)
    return answer


def file_case(
    settlement: BuyerSettlementComposition,
    filers: Mapping[str, OpenCaseFiler],
    negotiation_id: str,
    *,
    claim: str,
    effects: list[dict[str, Any]],
) -> dict[str, Any]:
    """File the purchase's one case, or send again the filing whose answer was lost, and record the answer.

    The answer states how many signed usage reports the filing carries as
    ``reports``, but for a case found in the authority's record, which any
    earlier filing may have opened. A new filing's ``notes`` say what came of
    reading the key's newest reports first. Raises ``ValueError`` for what
    cannot be filed, before anything is sent.
    """
    runs = keys.delivery_runs()
    purchase = find_purchase(runs, negotiation_id, command_path=settlement.contributions.command_path)
    open_filer = filers.get(purchase.authority.interface)
    if open_filer is None:
        raise ValueError(f"this buyer files no case through {purchase.authority.interface!r}")
    filings = recorded_filings(purchase.events)
    filing = filings[-1] if filings else None
    if filing is not None and not filing.refused and filing.asks != (claim, effects):
        case = filing.accepted
        raise ValueError(
            f"case {case['case_ref']} is already filed for this purchase, with another claim or outcome"
            if case is not None
            else "a filing with another claim or outcome was already recorded and its answer is unknown; "
            f"repeat it: --claim {filing.claim!r} --outcome {json.dumps({'effects': filing.effects})!r}"
        )
    if filing is not None and filing.accepted is not None:
        case = filing.accepted
        return {name: case[name] for name in ("status", "case_ref", "parts", "reports") if name in case}
    notes: tuple[str, ...] = ()
    if filing is None or filing.refused:
        notes = sync_reports(purchase, runs, settlement)
        runs = keys.delivery_runs()
    answer = asyncio.run(
        _file(
            settlement, purchase, runs, open_filer,
            claim=claim, effects=effects, filings=filings,
        )
    )
    return {**answer, "notes": list(notes)} if notes else answer


# --- the command --------------------------------------------------------------------


def requested_effects(outcome: str) -> list[dict[str, Any]]:
    """The effects ``--outcome`` asks for; the authority's contract judges each one."""
    try:
        stated = json.loads(outcome)
    except ValueError as exc:
        raise ValueError(f"--outcome is not JSON: {exc}") from exc
    if not isinstance(stated, dict) or set(stated) != {"effects"} or not isinstance(stated["effects"], list):
        raise ValueError('--outcome must be a JSON object holding exactly "effects", a list')
    return stated["effects"]


def _refuse(message: str) -> NoReturn:
    typer.secho(message, err=True, fg=typer.colors.RED)
    raise typer.Exit(1)


def _render(negotiation_id: str, answer: Mapping[str, Any]) -> None:
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    table.add_row("Negotiation", escape(negotiation_id))
    if answer["status"] == "accepted":
        table.add_row("Case", escape(answer["case_ref"]))
        for part in answer["parts"]:
            held = part["status"] == "held"
            shown = "held for the case" if held else f"not held: {part['reason']}"
            table.add_row(f"Part {part['part']}", escape(shown))
        title, border = "Case filed", "green"
    elif answer["status"] == "rejected":
        table.add_row("Reason", escape(answer["reason"]))
        title, border = "The dispute authority refused the filing", "red"
    else:
        table.add_row("Reason", escape(answer["reason"]))
        table.add_row("Next", "Run the same command again: it sends this filing, not a second one.")
        title, border = "The filing's answer is not known", "yellow"
    if "reports" in answer:
        table.add_row("Usage reports", f"{answer['reports']} signed by the key's authority")
    console = Console()
    console.print(Panel(table, title=title, border_style=border))
    for note in answer.get("notes", ()):
        console.print(f"[dim]{escape(note)}[/dim]")


def register(
    group: typer.Typer, *, settlement: BuyerSettlementComposition, filers: Mapping[str, OpenCaseFiler]
) -> None:
    """Register the group's `dispute` command, filing through ``filers`` by dispute interface."""

    def dispute(
        negotiation_id: str = typer.Argument(..., help="The negotiation that agreed the purchase."),
        claim: str = typer.Option(..., "--claim", help="What went wrong, in your own words."),
        outcome: str = typer.Option(
            ...,
            "--outcome",
            help="The outcome you ask for, as JSON: "
            '\'{"effects":[{"kind":"reverse","part":0,"amount":"300"}]}\', in the asset\'s minor units.',
        ),
        as_json: bool = typer.Option(False, "--json", help="Emit the authority's answer as JSON."),
    ) -> None:
        """File a case about a card purchase at its Agreement's dispute authority.

        The case carries your claim, the outcome you ask for, and the evidence
        you hold: the exact Agreement, the payment receipt, what was delivered
        without the key's secret, and the key's usage reports. Those `keys` kept
        are joined by any newer ones the storefront still relays; if it gives
        none, the case is filed all the same and the command says so. An
        operator rules it.

        A purchase has one case. Run the same command again after a lost
        answer, and it sends the same filing. Exits non-zero unless the
        authority holds the case.
        """
        try:
            answer = file_case(
                settlement, filers, negotiation_id, claim=claim, effects=requested_effects(outcome)
            )
        except (PaymentsError, ArkhaiPaymentsConfigurationError) as exc:
            _refuse(f"Not filed: the payment receipt cannot be read: {exc}")
        except (RunLogError, OSError, RuntimeError, ValueError, typer.BadParameter) as exc:
            _refuse(f"Not filed: {exc}")
        if as_json:
            typer.echo(
                json.dumps({"negotiation_id": negotiation_id, **answer}, separators=(",", ":"), sort_keys=True)
            )
        else:
            _render(negotiation_id, answer)
        if answer["status"] != "accepted":
            raise typer.Exit(1)

    group.command("dispute")(dispute)


__all__ = ["CaseFiler", "Filing", "OpenCaseFiler", "Purchase", "file_case", "find_purchase", "register"]
