"""`market <command> keys` — the buyer's keys at every storefront it bought from.

Each storefront the buyer's delivery runs for the domain record is asked once
for each buyer principal those runs were recorded under, through its buyer key
route, for the keys the domain's authority holds for that principal: each key's
balance, scope, route and recent usage as the authority records them now, and a
metered key's ledger as the storefront holds it. A
storefront the buyer has no delivery run for is never asked: the buyer holds no
principals to trust its answer with, and no key there.

An answer is verified offline against the storefront principals the run
records. One that does not authenticate is read once more after the run's
signed listing refresh, so a storefront that rotated its signing principal
since the purchase is still read. A storefront that cannot be read — its key
authority unavailable, an answer that still does not authenticate, a refresh
that fails, an answer that is not the key read's — is shown from the buyer's
own delivery records instead, marked as not current. No delivered secret is
ever shown: the delivery records hold none, and a legacy record's secret, read
with its run log, is never taken from it.

Reading a metered key also keeps its new usage reports in the buyer's run log
(``usage_reports``), so the buyer holds its evidence before it has a dispute.
A failure to keep them is noted, and the keys are shown all the same.

This module is a command module: its factories are its seams.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, NoReturn, Optional

import httpx
import typer
from arkhai_api_contracts.models import OwnerKey, OwnerKeysResponse
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST
from core_buyer.deal_helpers import load_deal_context
from core_buyer.run_log import RunLogError, assert_migration_resolved, read_run, runs_dir
from market_identity import Identity, Signer, TrustedIdentitySet, principal_text
from pydantic import ValidationError
from rich.console import Console, Group
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from storefront_client import StorefrontClient, StorefrontClientError

from arkhai_api_buying import common, usage_reports
from arkhai_api_buying.contributions import VerifyUsageReport
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition

Runs = Sequence[tuple[str, Sequence[Mapping[str, Any]]]]
"""Run logs by id, each with its events."""

#: The recent usage each key shows in text; ``--json`` carries all the
#: authority answered.
SHOWN_USAGE = 5

#: The seconds one key read waits on a storefront in all, whatever pace it answers at.
READ_SECONDS = 60.0


# --- the typed call ------------------------------------------------------------


async def read_storefront_keys(
    seller_url: str,
    *,
    signer: Signer,
    publishers: TrustedIdentitySet,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = 30.0,
) -> OwnerKeysResponse:
    """The signer's keys at ``seller_url``, through its buyer key route.

    The request is signed as the buyer under the route's shared declaration, and
    the answer is accepted only from ``publishers``. A refusal the storefront
    signed raises ``StorefrontClientError`` carrying its verified body; an answer
    that does not authenticate raises it with none; an authenticated answer that
    is not the key read's raises ``ValidationError``.
    """
    async with StorefrontClient(
        seller_url,
        signer,
        caller_role=BUYER_KEYS_LIST.role,
        expected_publishers=publishers,
        timeout=timeout,
        transport=transport,
    ) as client:
        answer = await client.authenticated_request(
            BUYER_KEYS_LIST.method,
            BUYER_KEYS_LIST.path,
            role=BUYER_KEYS_LIST.role,
            operation=BUYER_KEYS_LIST.operation,
        )
    return OwnerKeysResponse.model_validate(answer)


# --- what the buyer's runs record -----------------------------------------------


@dataclass(frozen=True)
class RecordedKey:
    """A key as the buyer's last delivery of it recorded it."""

    run_id: str
    key_id: str
    base_url: str | None
    balance: int | None


@dataclass(frozen=True)
class RecordedStorefront:
    """A storefront the buyer bought from under one principal, and what those runs record of it.

    ``principal`` is the buyer principal the runs were recorded under, as the
    profile writes it, or ``None`` for runs that record none. ``run_id`` is
    that principal's run whose delivery was recorded last, which gives the
    principals its answer is verified against and the identity it is read as;
    ``keys`` are the deliveries recorded under that principal, the keys the
    read answers for.
    """

    seller_url: str
    principal: str | None
    run_id: str
    publishers: TrustedIdentitySet
    keys: tuple[RecordedKey, ...]


def _url(value: Any) -> str | None:
    return str(value).rstrip("/") if value else None


def _trust(value: Any) -> TrustedIdentitySet | None:
    if value is None:
        return None
    return TrustedIdentitySet.model_validate_json(json.dumps(value))


def run_storefront(events: Sequence[Mapping[str, Any]]) -> tuple[str | None, TrustedIdentitySet | None]:
    """The storefront a run agreed with and the principals it last recorded for it.

    Read as a deal's recovery reads them: a ``negotiate`` run names its
    storefront when it starts, and a ``buy`` run that negotiated with several
    names only the one its agreed attempt was with; the principals are those
    recorded with the start, the agreed attempt or the end, a later
    ``publisher_trust_refreshed`` replacing them.
    """
    seller_url: str | None = None
    publishers: TrustedIdentitySet | None = None
    for event in events:
        kind = event.get("event")
        agreed = kind == "negotiation_completed" and event.get("status") == "agreed"
        if kind == "run_started" or agreed:
            seller_url = _url(event.get("seller_url")) or seller_url
        if kind == "escrow_create_start" and isinstance(event.get("terms"), Mapping):
            seller_url = _url(event["terms"].get("seller_url")) or seller_url
        if kind in ("run_started", "run_ended") or agreed:
            publishers = _trust(event.get("publisher_principals")) or publishers
        if kind == "publisher_trust_refreshed":
            publishers = _trust(event.get("publisher_principals"))
    return seller_url, publishers


def _instant(event: Mapping[str, Any]) -> datetime:
    return datetime.fromisoformat(str(event["ts"]))


def _delivered(run_id: str, event: Mapping[str, Any]) -> RecordedKey | None:
    # A legacy record nests the key under ``credentials``, its secret beside it;
    # only the key's public fields are read from either.
    source = event.get("credentials") if isinstance(event.get("credentials"), Mapping) else event
    key_id = source.get("key_id")
    if not key_id:
        return None
    balance = source.get("balance")
    return RecordedKey(
        run_id=run_id,
        key_id=str(key_id),
        base_url=_url(source.get("base_url")),
        balance=balance if isinstance(balance, int) and not isinstance(balance, bool) else None,
    )


#: The events that record a key the storefront delivered: kept privately, or
#: shown once when the private store refused it.
DELIVERY_EVENTS = ("credentials_delivered", "credentials_unsaved")


@dataclass(frozen=True)
class _DeliveryRun:
    run_id: str
    seller_url: str
    publishers: TrustedIdentitySet
    principal: str | None
    delivered_at: datetime
    deliveries: tuple[Mapping[str, Any], ...]


def started_by(events: Sequence[Mapping[str, Any]], command_path: str) -> Mapping[str, Any] | None:
    """The run's start, when one of ``command_path``'s commands started it."""
    started = next((e for e in events if e.get("event") == "run_started"), None)
    if started is None or not str(started.get("command") or "").startswith(f"{command_path} "):
        return None
    return started


def _delivery_run(
    run_id: str, events: Sequence[Mapping[str, Any]], command_path: str
) -> _DeliveryRun | None:
    started = started_by(events, command_path)
    if started is None:
        return None
    deliveries = tuple(e for e in events if e.get("event") in DELIVERY_EVENTS)
    seller_url, publishers = run_storefront(events)
    if not deliveries or seller_url is None or publishers is None:
        return None
    principal = started.get("buyer_principal")
    return _DeliveryRun(
        run_id=run_id,
        seller_url=seller_url,
        publishers=publishers,
        principal=None if principal is None else principal_text(Identity.model_validate(principal)),
        delivered_at=max(_instant(e) for e in deliveries),
        deliveries=deliveries,
    )


def recorded_storefronts(
    runs: Iterable[tuple[str, Sequence[Mapping[str, Any]]]], *, command_path: str
) -> list[RecordedStorefront]:
    """Every storefront the domain's delivery runs record, once per URL and buyer principal.

    A delivery run is one ``command_path`` started that records a delivered key.
    Runs recorded under different buyer principals are read apart, each as its
    own principal, so a key bought under any of the buyer's profiles is shown.
    Where several runs of one principal name one storefront, the run whose
    delivery was recorded last gives its principals and the identity it is read
    as. The keys recorded for it are those that principal's runs delivered
    there, each at its last delivery: the keys its read answers for.
    """
    delivery_runs = []
    for run_id, events in runs:
        try:
            run = _delivery_run(run_id, events, command_path)
        except (ValueError, KeyError, TypeError) as exc:
            # A record the buyer's tools did not write as they write it now --
            # a timestamp or principals that do not parse -- skips its run alone.
            typer.secho(
                f"Run {run_id}'s records cannot be read and are skipped: {exc}",
                err=True,
                fg=typer.colors.YELLOW,
            )
            continue
        if run is not None:
            delivery_runs.append(run)
    latest: dict[tuple[str, str], _DeliveryRun] = {}
    for run in delivery_runs:
        # A run that records no principal sorts before every principal's text.
        place = (run.seller_url, run.principal or "")
        if place not in latest or run.delivered_at >= latest[place].delivered_at:
            latest[place] = run
    storefronts = []
    for (url, _principal), chosen in sorted(latest.items()):
        held: dict[str, tuple[datetime, RecordedKey]] = {}
        for run in delivery_runs:
            if run.seller_url != url or run.principal != chosen.principal:
                continue
            for event in run.deliveries:
                key = _delivered(run.run_id, event)
                if key is not None and (key.key_id not in held or _instant(event) >= held[key.key_id][0]):
                    held[key.key_id] = (_instant(event), key)
        storefronts.append(
            RecordedStorefront(
                seller_url=url,
                principal=chosen.principal,
                run_id=chosen.run_id,
                publishers=chosen.publishers,
                keys=tuple(key for _at, key in held.values()),
            )
        )
    return storefronts


# --- the command's factories ------------------------------------------------------


def delivery_runs() -> list[tuple[str, list[dict[str, Any]]]]:
    """Every run log the buyer holds that can be read, with its events.

    A run log that cannot be read is skipped with a warning, so one torn or
    foreign log does not hide every storefront; an incomplete migration still
    blocks the read.
    """
    root = runs_dir()
    if not root.exists():
        return []
    assert_migration_resolved(root)
    runs = []
    for path in sorted(root.glob("*.jsonl")):
        try:
            runs.append((path.stem, read_run(path.stem, directory=root)))
        except RunLogError as exc:
            typer.secho(
                f"Run {path.stem} cannot be read and is skipped: {exc}", err=True, fg=typer.colors.YELLOW
            )
    return runs


def run_signer(run_id: str) -> Signer:
    """The identity a run was recorded under."""
    return common.resolve_recovery_buyer_identity(run_id).signer


def publisher_refresh(run_id: str, signer: Signer) -> Callable[[str, str, str, str], TrustedIdentitySet]:
    """The run's signed listing refresh, pinned to the source it recorded."""
    return common.make_run_publisher_principals_refresh(run_id, signer=signer)


def storefront_transport() -> httpx.AsyncBaseTransport | None:
    """The transport storefronts are reached over; the network's by default."""
    return None


# --- reading one storefront -------------------------------------------------------


@dataclass(frozen=True)
class StorefrontKeys:
    """What one storefront answered.

    ``keys`` is its answer when it was read. Otherwise ``refusal`` is the code
    of a refusal the storefront signed, and ``unreadable`` says why no current
    answer could be read, when the buyer's own record is shown instead.
    """

    storefront: RecordedStorefront
    keys: OwnerKeysResponse | None = None
    refusal: str | None = None
    unreadable: str | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def read(self) -> bool:
        return self.keys is not None


def _refusal_code(exc: StorefrontClientError) -> str:
    body = exc.body if isinstance(exc.body, Mapping) else {}
    detail = body.get("detail")
    if isinstance(detail, Mapping) and detail.get("error"):
        return str(detail["error"])
    for name in ("error", "code"):
        if body.get(name):
            return str(body[name])
    return f"http_{exc.status_code}"


def _refreshed_publishers(run_id: str, signer: Signer) -> TrustedIdentitySet:
    """The run's principals after its signed listing refresh, recorded when they changed."""
    deal = load_deal_context(
        run_id, signer=signer, refresh_publisher_principals=publisher_refresh(run_id, signer)
    )
    return deal.publisher_principals


def _attempt(
    storefront: RecordedStorefront, signer: Signer, publishers: TrustedIdentitySet
) -> OwnerKeysResponse | StorefrontKeys | StorefrontClientError:
    """One read: the answer, a final outcome, or the client's error for the caller to judge."""
    try:
        return asyncio.run(
            asyncio.wait_for(
                read_storefront_keys(
                    storefront.seller_url,
                    signer=signer,
                    publishers=publishers,
                    transport=storefront_transport(),
                ),
                READ_SECONDS,
            )
        )
    except TimeoutError:
        return StorefrontKeys(
            storefront, unreadable=f"the storefront did not answer within {READ_SECONDS:g} seconds"
        )
    except StorefrontClientError as exc:
        if exc.body is None:
            return exc
        code = _refusal_code(exc)
        # A 503 -- the key authority unavailable, or the storefront not yet
        # serving -- says nothing about the keys, so the buyer's record stands
        # in; any other refusal is reported by its code.
        if exc.status_code == 503:
            return StorefrontKeys(storefront, refusal=code, unreadable=f"the storefront answered 503 {code}")
        return StorefrontKeys(storefront, refusal=code)
    except ValidationError:
        return StorefrontKeys(storefront, unreadable="its answer is not the key read's")
    except httpx.HTTPError as exc:
        return StorefrontKeys(storefront, unreadable=f"the storefront could not be reached: {exc}")


def _keep_reports(
    storefront: RecordedStorefront,
    keys: OwnerKeysResponse,
    signer: Signer,
    publishers: TrustedIdentitySet,
    runs: Runs,
    verify: VerifyUsageReport | None,
    only_key: str | None,
) -> tuple[str, ...]:
    """Keep the new reports of each metered key read, answering what the buyer should know of it."""
    if verify is None:
        return ()
    return tuple(
        note
        for key in keys.keys
        if key.ledger is not None and only_key in (None, key.key_id)
        for note in usage_reports.sync(
            storefront.seller_url,
            key.key_id,
            run_id=storefront.run_id,
            runs=runs,
            verify=verify,
            signer=signer,
            publishers=publishers,
            transport=storefront_transport(),
        )
    )


def read_storefront(
    storefront: RecordedStorefront,
    *,
    runs: Runs = (),
    verify_usage_report: VerifyUsageReport | None = None,
    only_key: str | None = None,
) -> StorefrontKeys:
    """Ask one storefront for the buyer's keys, refreshing its principals at most once.

    Only an answer with no verified body -- one that did not authenticate --
    is read again, after the run's signed listing refresh. A domain that meters
    usage gives ``verify_usage_report``, and each metered key's reports past
    those ``runs`` keep are then kept too, or ``only_key``'s alone.
    """
    try:
        signer = run_signer(storefront.run_id)
    except (RunLogError, RuntimeError, ValueError, typer.BadParameter) as exc:
        return StorefrontKeys(
            storefront, unreadable=f"run {storefront.run_id}'s identity is unavailable: {exc}"
        )
    first = _attempt(storefront, signer, storefront.publishers)
    if isinstance(first, OwnerKeysResponse):
        return StorefrontKeys(
            storefront,
            keys=first,
            notes=_keep_reports(storefront, first, signer, storefront.publishers, runs, verify_usage_report, only_key),
        )
    if isinstance(first, StorefrontKeys):
        return first
    try:
        refreshed = _refreshed_publishers(storefront.run_id, signer)
    except (RunLogError, OSError, RuntimeError, ValueError, typer.BadParameter) as exc:
        return StorefrontKeys(
            storefront, unreadable=f"its answer did not authenticate and the refresh failed: {exc}"
        )
    notes = (
        ("the storefront's principals changed; the refreshed principals are recorded",)
        if refreshed != storefront.publishers
        else ()
    )
    second = _attempt(storefront, signer, refreshed)
    if isinstance(second, OwnerKeysResponse):
        kept = _keep_reports(storefront, second, signer, refreshed, runs, verify_usage_report, only_key)
        return StorefrontKeys(storefront, keys=second, notes=(*notes, *kept))
    if isinstance(second, StorefrontKeys):
        return replace(second, notes=notes)
    return StorefrontKeys(storefront, unreadable="its answer did not authenticate after a refresh")


# --- output -----------------------------------------------------------------------


def _scope(key: Any) -> str:
    return "-" if key.scope is None else f"{key.scope.service} / {key.scope.resource_id}"


def _route(key: Any) -> str:
    if key.route is None:
        return "-"
    return key.route.base_url if key.route.enabled else f"{key.route.base_url} (withdrawn)"


def _ledger(key: OwnerKey) -> tuple[tuple[str, str], ...]:
    """The storefront's ledger of a metered key; no row for a key that states none."""
    if key.ledger is None:
        return ()
    ledger = key.ledger
    return (
        (
            "Ledger",
            f"{ledger.remaining} remaining of {ledger.purchased} purchased, "
            f"{ledger.charged} charged, {ledger.cancelled} cancelled",
        ),
    )


def _usage(key: Any) -> str:
    shown = [f"{use.amount} at {use.occurred_at}" for use in key.recent_usage[:SHOWN_USAGE]]
    if len(key.recent_usage) > SHOWN_USAGE:
        shown.append(f"… {len(key.recent_usage) - SHOWN_USAGE} more")
    return "\n".join(shown) or "-"


def _grid(rows: Sequence[tuple[str, str]]) -> Table:
    # Every value is the storefront's or the run log's text, shown as written.
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold")
    table.add_column()
    for label, value in rows:
        table.add_row(label, escape(value))
    return table


def _current(keys: OwnerKeysResponse) -> Group | str:
    if not keys.keys:
        return "No keys."
    return Group(
        *(
            _grid(
                (
                    ("Key ID", key.key_id),
                    ("Status", key.status),
                    ("Balance", str(key.balance)),
                    *_ledger(key),
                    ("Scope", _scope(key)),
                    ("Route", _route(key)),
                    ("Recent usage", _usage(key)),
                )
            )
            for key in keys.keys
        )
    )


def _recorded(storefront: RecordedStorefront, reason: str) -> Group:
    return Group(
        f"[yellow]The buyer's record, not current: {escape(reason)}.[/yellow]",
        *(
            _grid(
                (
                    ("Key ID", key.key_id),
                    ("Delivered address", key.base_url or "-"),
                    ("Balance at delivery", "-" if key.balance is None else str(key.balance)),
                    ("Run", key.run_id),
                )
            )
            for key in storefront.keys
        ),
    )


def render(console: Console, answers: Sequence[StorefrontKeys], *, label: str) -> None:
    for answer in answers:
        reader = answer.storefront.principal
        title = escape(
            f"{label} keys — {answer.storefront.seller_url}" + (f" — as {reader}" if reader else "")
        )
        if answer.read:
            assert answer.keys is not None
            console.print(Panel(_current(answer.keys), title=title, border_style="green"))
        elif answer.unreadable is not None:
            console.print(
                Panel(_recorded(answer.storefront, answer.unreadable), title=title, border_style="yellow")
            )
        else:
            refused = f"[red]Refused: {escape(str(answer.refusal))}.[/red]"
            console.print(Panel(refused, title=title, border_style="red"))
        for note in answer.notes:
            console.print(f"[dim]{escape(note)}[/dim]")


def as_json(answers: Sequence[StorefrontKeys]) -> dict[str, Any]:
    storefronts = []
    for answer in answers:
        entry: dict[str, Any] = {"seller_url": answer.storefront.seller_url}
        if answer.storefront.principal is not None:
            entry["buyer_principal"] = answer.storefront.principal
        if answer.read:
            assert answer.keys is not None
            entry.update(answer.keys.model_dump(mode="json"))
        else:
            if answer.refusal is not None:
                entry["refusal"] = answer.refusal
            if answer.unreadable is not None:
                entry["unreadable"] = answer.unreadable
                entry["recorded"] = [
                    {"run_id": k.run_id, "key_id": k.key_id, "base_url": k.base_url, "balance": k.balance}
                    for k in answer.storefront.keys
                ]
        if answer.notes:
            entry["notes"] = list(answer.notes)
        storefronts.append(entry)
    return {"storefronts": storefronts}


# --- the command --------------------------------------------------------------------


def _refuse(message: str) -> NoReturn:
    typer.secho(message, err=True, fg=typer.colors.RED)
    raise typer.Exit(1)


def register(group: typer.Typer, *, settlement: BuyerSettlementComposition) -> None:
    """Register the group's `keys` command."""
    contributions = settlement.contributions

    def keys(
        seller_url: Optional[str] = typer.Option(
            None,
            "--seller-url",
            help="Read only this storefront, one a delivery run records, as each principal recorded there.",
        ),
        as_json_output: bool = typer.Option(False, "--json", help="Emit each storefront's answer as JSON."),
    ) -> None:
        """Show each key's current balance, ledger, scope, route and recent usage.

        A metered key shows the storefront's ledger beside the balance: what
        was purchased, what reported usage was charged, what a reversed
        payment cancelled, and what remains. Its new usage reports are kept in
        the buyer's run log, where `dispute` finds them.

        Asks every storefront this domain's delivery runs record, once for
        each buyer principal they were recorded under. A storefront that
        cannot be read is shown from the buyer's own delivery records, marked
        as not current, and the command exits non-zero unless every storefront
        asked was read.
        """
        try:
            runs = delivery_runs()
        except (RunLogError, OSError) as exc:
            _refuse(f"The buyer's run logs cannot be read: {exc}")
        storefronts = recorded_storefronts(runs, command_path=contributions.command_path)
        if seller_url is not None:
            wanted = seller_url.rstrip("/")
            storefronts = [s for s in storefronts if s.seller_url == wanted]
            if not storefronts:
                _refuse(f"No {contributions.noun} delivery run records the storefront {seller_url!r}.")
        answers = [
            read_storefront(storefront, runs=runs, verify_usage_report=contributions.verify_usage_report)
            for storefront in storefronts
        ]
        if as_json_output:
            typer.echo(json.dumps(as_json(answers), separators=(",", ":"), sort_keys=True))
        elif not answers:
            Console().print(f"No {contributions.noun} delivery run records a storefront.")
        else:
            render(Console(), answers, label=contributions.noun)
        if not all(answer.read for answer in answers):
            raise typer.Exit(1)

    group.command("keys")(keys)


__all__ = [
    "RecordedKey",
    "RecordedStorefront",
    "StorefrontKeys",
    "read_storefront_keys",
    "recorded_storefronts",
    "register",
    "run_storefront",
    "started_by",
]
