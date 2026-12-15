"""Reading a metered key keeps its usage reports in the buyer's run log.

Library integration: the ``keys`` command over real run logs, reaching a
scripted storefront that signs its answers and pages its reports as a
storefront does. The run's identity and the transport are the command's
factories.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import injected_time
import pytest
from core_buyer.run_log import RunLog
from injected_time import InjectedTime
from market_core import SettlementStageTable
from typer.testing import CliRunner

from arkhai_api_buying import keys, usage_reports
from arkhai_api_buying.commands import command_group
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition
from arkhai_api_buying.usage_reports import KeptReports, kept_reports
from tests.bundles import CONTRIBUTIONS, METERED, signed_report
from tests.storefronts import AUTHORITY, BUYER, SELLER_A, STRANGER, URL_A, Storefront, transport_to, trusting

_NOW = 2_000_000_000
KEY = "ak_metered"


def _charged(position: int, evidence: str) -> dict[str, Any]:
    return {
        "position": position, "last_position": position, "status": "charged", "evidence": evidence, "reason": None,
    }


class MeteringStorefront(Storefront):
    """Serves one metered key, and its ledger's reports after a position, up to the limit asked for."""

    def __init__(self, reports: list[dict[str, Any]]) -> None:
        super().__init__(SELLER_A)
        self.reports = reports
        self.relays = True
        self.ledger_position = 0
        self.page_size: int | None = None
        self.after: list[int] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.status = 200
        if request.url.path == "/api/v1/keys":
            self.body = {"keys": [{
                "key_id": KEY, "status": "active", "balance": 90, "scope": None, "route": None, "recent_usage": [],
                "ledger": {"purchased": 100, "charged": 10, "cancelled": 0, "remaining": 90},
            }]}
            return super().__call__(request)
        assert request.url.path == f"/api/v1/keys/{KEY}/usage-reports"
        after, limit = (int(request.url.params[name]) for name in ("after", "limit"))
        limit = self.page_size or limit
        self.after.append(after)
        page = [report for report in self.reports if report["position"] > after][:limit]
        self.body = {
            "key_id": KEY, "authority": [AUTHORITY.identity.model_dump(mode="json")], "reports": page,
            # A page that reaches the ledger's end answers the ledger's own position.
            "next": page[-1]["last_position"] if len(page) == limit else max(after, self.ledger_position),
        }
        if not self.relays:
            self.status, self.body = 404, {"detail": {"error": "key_not_found"}}
        return super().__call__(request)


@pytest.fixture(autouse=True)
def _buyers_files(monkeypatch, tmp_path) -> Iterator[None]:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(keys, "run_signer", lambda run_id: BUYER)
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=_NOW))
    yield
    injected_time.install(before)


@pytest.fixture
def delivery_run() -> None:
    log = RunLog.start(profile_id=uuid.uuid4(), principal=BUYER.identity, command="market example buy")
    log.event(
        "negotiation_completed", status="agreed", seller_url=URL_A,
        publisher_principals=trusting(SELLER_A).model_dump(mode="json"),
    )
    log.event("credentials_delivered", key_id=KEY, balance=100)
    log.end("ready")


@pytest.fixture
def read_keys(monkeypatch, delivery_run):
    """Run ``keys`` against ``storefront`` and answer its one storefront's JSON entry."""

    def read(storefront: Callable[[httpx.Request], httpx.Response], contributions=METERED) -> dict[str, Any]:
        monkeypatch.setattr(keys, "storefront_transport", lambda: transport_to({URL_A: storefront}))
        group = command_group(BuyerSettlementComposition(contributions, SettlementStageTable({})))
        result = CliRunner().invoke(group, ["keys", "--json"])
        assert result.exit_code == 0, result.output
        (entry,) = json.loads(result.output)["storefronts"]
        return entry

    return read


def _kept() -> KeptReports:
    return kept_reports(keys.delivery_runs(), seller_url=URL_A, key_id=KEY)


def test_each_read_keeps_the_new_reports_and_marks_the_refused_and_missing_ones(read_keys):
    first, refused = (signed_report(AUTHORITY, KEY, f"req-{n}", at=_NOW - 10 + n) for n in (1, 2))
    storefront = MeteringStorefront([
        _charged(2, first),
        {"position": 4, "last_position": 4, "status": "refused", "evidence": refused, "reason": "price differs"},
        {"position": 5, "last_position": 7, "status": "missing", "evidence": None, "reason": None},
    ])

    entry = read_keys(storefront)

    assert entry["notes"] == [
        f"{KEY}: kept 2 new usage reports",
        f"{KEY}: the storefront refused the reports at positions 4",
        f"{KEY}: the storefront says no report is held at positions 5 to 7; later reads go on after them",
    ]
    kept = _kept()
    assert (kept.last_position, kept.authority) == (7, (AUTHORITY.identity,))
    assert [(r.position, r.last_position, r.status, r.evidence, r.reason) for r in kept.reports] == [
        (2, 2, "charged", first, None),
        (4, 4, "refused", refused, "price differs"),
        (5, 7, "missing", None, None),
    ]
    assert [(r.issuer, r.recorded_at, r.unverified) for r in kept.reports] == [
        (AUTHORITY.identity, _NOW - 9, None), (AUTHORITY.identity, _NOW - 8, None), (None, None, None),
    ]

    later = signed_report(AUTHORITY, KEY, "req-3", at=_NOW)
    storefront.reports.append(_charged(9, later))
    storefront.after.clear()

    assert read_keys(storefront)["notes"] == [f"{KEY}: kept 1 new usage report"]
    assert storefront.after[0] == 7
    assert [report.position for report in _kept().reports] == [2, 4, 5, 9]


def test_a_storefront_that_stops_relaying_costs_only_the_reports_not_yet_read(read_keys):
    held = signed_report(AUTHORITY, KEY, "req-1", at=_NOW)
    storefront = MeteringStorefront([_charged(1, held)])
    read_keys(storefront)
    storefront.reports.append(_charged(2, signed_report(AUTHORITY, KEY, "req-2", at=_NOW)))
    storefront.relays = False

    entry = read_keys(storefront)

    # The keys are still shown, and what was kept before the refusal stands.
    assert entry["keys"][0]["balance"] == 90
    assert entry["notes"] == [
        f"{KEY}: its later usage reports were not kept: the storefront refused with 404"
    ]
    assert [report.evidence for report in _kept().reports] == [held]


def test_more_reports_than_one_page_are_all_kept(read_keys):
    storefront = MeteringStorefront([
        _charged(n, signed_report(AUTHORITY, KEY, f"req-{n}", at=_NOW)) for n in range(1, 102)
    ])

    read_keys(storefront)

    assert storefront.after == [0, 100, 101]
    assert len(_kept().reports) == 101


def test_one_read_takes_a_bounded_number_of_pages_and_the_next_goes_on(read_keys, monkeypatch):
    monkeypatch.setattr(usage_reports, "PAGES_PER_SYNC", 2)
    storefront = MeteringStorefront([
        _charged(n, signed_report(AUTHORITY, KEY, f"req-{n}", at=_NOW)) for n in range(1, 4)
    ])
    storefront.page_size = 1

    assert read_keys(storefront)["notes"] == [
        f"{KEY}: kept 2 new usage reports",
        f"{KEY}: its later usage reports were not kept: one read takes no more, and the next `keys` goes on from there",
    ]
    assert read_keys(storefront)["notes"] == [f"{KEY}: kept 1 new usage report"]
    assert [report.position for report in _kept().reports] == [1, 2, 3]


def test_a_position_named_past_the_reports_sent_skips_none_of_them(read_keys):
    storefront = MeteringStorefront([_charged(1, signed_report(AUTHORITY, KEY, "req-1", at=_NOW))])
    storefront.ledger_position = 50
    read_keys(storefront)
    storefront.reports.append(_charged(2, signed_report(AUTHORITY, KEY, "req-2", at=_NOW)))

    read_keys(storefront)

    assert [report.position for report in _kept().reports] == [1, 2]


def test_a_long_missing_run_is_named_to_the_buyer(read_keys):
    """A run's end is the storefront's word and the next read starts after it, so the buyer is told of it."""
    storefront = MeteringStorefront([
        {"position": 1, "last_position": 10**12, "status": "missing", "evidence": None, "reason": None},
    ])

    assert read_keys(storefront)["notes"] == [
        f"{KEY}: the storefront says no report is held at positions 1 to 1000000000000; later reads go on after them"
    ]


def test_a_report_that_does_not_verify_is_kept_as_unverified_and_named(read_keys):
    sound = signed_report(AUTHORITY, KEY, "req-1", at=_NOW)
    altered = sound.replace("req-1", "req-9")
    untrusted = signed_report(STRANGER, KEY, "req-2", at=_NOW)
    anothers = signed_report(AUTHORITY, "ak_another", "req-3", at=_NOW)
    storefront = MeteringStorefront(
        [_charged(n, evidence) for n, evidence in enumerate((sound, altered, untrusted, anothers), start=1)]
    )

    entry = read_keys(storefront)

    assert entry["notes"] == [
        f"{KEY}: kept 4 new usage reports",
        f"{KEY}: the reports at positions 2, 3, 4 do not verify against the authority "
        "the storefront names, and are kept as unverified",
    ]
    assert [(r.evidence, r.issuer, r.unverified) for r in _kept().reports] == [
        (sound, AUTHORITY.identity, None),
        (altered, None, "signature is invalid"),
        (untrusted, None, "issuer is not trusted"),
        (anothers, None, "the report charges another key"),
    ]


def _unreachable(storefront: MeteringStorefront, request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no route", request=request)


def _signed_by_another(storefront: MeteringStorefront, request: httpx.Request) -> httpx.Response:
    storefront.signer = STRANGER
    return storefront(request)


def _malformed(storefront: MeteringStorefront, request: httpx.Request) -> httpx.Response:
    storefront.reports = [{**storefront.reports[0], "status": "unheard of"}]
    return storefront(request)


@pytest.mark.parametrize(
    ("failing", "why"),
    [
        (_unreachable, "could not be reached"),
        (_signed_by_another, "did not authenticate"),
        (_malformed, "is not the usage-report read's"),
    ],
)
def test_a_relay_that_fails_leaves_the_keys_shown_and_says_why(read_keys, failing, why):
    storefront = MeteringStorefront([_charged(1, signed_report(AUTHORITY, KEY, "req-1", at=_NOW))])

    def answer(request: httpx.Request) -> httpx.Response:
        relay = request.url.path.endswith("/usage-reports")
        return failing(storefront, request) if relay else storefront(request)

    entry = read_keys(answer)

    assert entry["keys"][0]["balance"] == 90
    (note,) = entry["notes"]
    assert why in note
    assert _kept().reports == ()


@pytest.mark.parametrize(
    "positions",
    [[(3, 3), (3, 3)], [(3, 3), (2, 2)], [(3, 2)], [(2, 4), (3, 3)]],
    ids=["repeated", "descending", "ends before it starts", "within the one before"],
)
def test_an_answer_whose_positions_do_not_advance_is_not_kept(read_keys, positions):
    report = signed_report(AUTHORITY, KEY, "req-1", at=_NOW)

    entry = read_keys(MeteringStorefront(
        [{**_charged(first, report), "last_position": last} for first, last in positions]
    ))

    assert "not the key's reports in order" in entry["notes"][0]
    assert _kept().reports == ()


@pytest.mark.parametrize(
    "unstatable",
    [
        {"position": 2, "last_position": 10**30, "status": "missing", "evidence": None, "reason": None},
        {"position": 2, "last_position": 2, "status": "refused", "evidence": None, "reason": "\ud800"},
        _charged(2, "\ud800"),
    ],
    ids=["a position past what JSON numbers carry", "a reason that is no text", "evidence that is no text"],
)
def test_a_value_no_case_could_state_is_not_kept(read_keys, unstatable):
    """A case carries every position kept, so one that cannot be stated would stop every case."""
    storefront = MeteringStorefront([_charged(1, signed_report(AUTHORITY, KEY, "req-1", at=_NOW)), unstatable])
    storefront.page_size = 1

    assert read_keys(storefront)["notes"] == [
        f"{KEY}: kept 1 new usage report",
        f"{KEY}: its later usage reports were not kept: the storefront's answer holds a value no case could state",
    ]
    assert [report.position for report in _kept().reports] == [1]


async def _never(request: httpx.Request) -> httpx.Response:
    await asyncio.sleep(3600)
    raise AssertionError("unreachable")


def test_a_relay_that_never_answers_holds_the_buyer_no_longer_than_one_sync(read_keys, monkeypatch):
    """The buyer's bound is on the whole sync: the client's own timeout is on each step of an answer."""
    monkeypatch.setattr(usage_reports, "SYNC_SECONDS", 0.05)
    storefront = MeteringStorefront([])

    def answer(request: httpx.Request) -> Any:
        return _never(request) if request.url.path.endswith("/usage-reports") else storefront(request)

    entry = read_keys(answer)

    assert entry["keys"][0]["balance"] == 90
    assert entry["notes"] == [
        f"{KEY}: its later usage reports were not kept: the storefront did not answer within 0.05 seconds"
    ]


def test_a_domain_that_verifies_no_reports_reads_none(read_keys):
    storefront = MeteringStorefront([_charged(1, signed_report(AUTHORITY, KEY, "req-1", at=_NOW))])

    entry = read_keys(storefront, contributions=CONTRIBUTIONS)

    assert "notes" not in entry
    assert storefront.after == []
