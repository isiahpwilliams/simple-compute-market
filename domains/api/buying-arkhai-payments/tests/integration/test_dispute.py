"""A buyer files one case about a card purchase, from the evidence its run log holds.

Library integration: the ``dispute`` command over real run logs and the private
credential store, filing through the mediation adapter a buyer composes, against
the mediation kit's contract peer and the payments kit's client double. The
buyer's identity, its configuration and the payments client are the command's
factories, and the adapter is handed to it as a buyer hands its own. The storefront
is a double that signs its answers, reached through the key read's factories.

Every key, account and token is a deterministic development value, never used
on any network.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import httpx
import injected_time
import pytest
import typer
from arkhai_api.purchase import provision_terms_model
from arkhai_api_buying import keys, usage_reports
from arkhai_api_buying.contributions import BuyingContributions, ListingRendering, VerifiedUsageReport
from arkhai_api_buying.credentials import DeliveryRunLog, FileCredentialStore, record_delivery
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition
from core_buyer.run_log import RunLog, read_run, runs_dir
from injected_time import InjectedTime
from market_arkhai_mediation.adapter import MediationAdapter
from market_arkhai_mediation.client import MediationClient, MediationCredential
from market_arkhai_mediation.contract import INTERFACE
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM, ArkhaiPaymentsConfig, PaymentSettlementData
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt, dispute_lifecycle
from market_core import SettlementStageTable
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer, TrustedIdentitySet, sign_market_response, stated_request_binding
from typer.testing import CliRunner

from arkhai_api_buying_arkhai_payments import dispute
from arkhai_api_buying_arkhai_payments.stage import PaymentBuyerStage

NOW = 2_000_000_000
BUYER = Ed25519Signer(bytes.fromhex("41" * 32))
SELLER = Ed25519Signer(bytes.fromhex("42" * 32))
PAYMENTS = Ed25519Signer(bytes.fromhex("43" * 32))
AUTHORITY = Ed25519Signer(bytes.fromhex("44" * 32))
STOREFRONT = "http://storefront.test"
NEGOTIATION = "neg-1"
KEY = "ak_1"
# A canary secret for these tests only; it is not a real key.
SECRET = "sk_canary_never_filed"
CLAIM = "Requests were charged that never completed."
OUTCOME = '{"effects":[{"kind":"reverse","part":0,"amount":"300"}]}'
PAYMENTS_CONFIG = {
    "enabled": True,
    "service_url": "https://payments.example",
    "service_identity": PAYMENTS.identity.model_dump(mode="json"),
    "fee_bps": 250,
    "api_key_env": "ARKHAI_PAYMENTS_API_KEY",
}
CONTRIBUTIONS = BuyingContributions(
    schema_id="example",
    provision_terms=provision_terms_model("example.v1"),
    command="example",
    command_help="Example market.",
    noun="example",
    resource_query_example="product=alpha",
    rendering=ListingRendering(resource=dict, summary_header="Product", summary=str),
)


def _verify_report(evidence: str, trusted: TrustedIdentitySet) -> VerifiedUsageReport:
    """A neutral domain's verifier: every report is the authority's but the one marked altered."""
    if "altered" in evidence:
        raise ValueError("signature is invalid")
    return VerifiedUsageReport(KEY, trusted.identities[0], NOW - 60)


_LEDGER = {"purchased": 1000, "charged": 100, "cancelled": 0, "remaining": 900}


def _key(key_id: str, *, ledger: dict[str, int] | None) -> dict[str, Any]:
    return {
        "key_id": key_id, "status": "active", "balance": 900, "scope": None, "route": None, "recent_usage": [],
        "ledger": ledger,
    }


class Storefront:
    """The seller's storefront: the buyer's one metered key, and the reports its ledger holds of it."""

    def __init__(self) -> None:
        self.reports: list[dict[str, Any]] = []
        self.requests: list[str] = []
        self.signer = SELLER

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request.url.path)
        if request.url.path == "/api/v1/keys":
            return self.answer(request, {"keys": [_key(KEY, ledger=_LEDGER)]})
        after = int(request.url.params["after"])
        page = [report for report in self.reports if report["position"] > after]
        return self.answer(request, {
            "key_id": KEY, "authority": [AUTHORITY.identity.model_dump(mode="json")], "reports": page,
            "next": page[-1]["last_position"] if page else after,
        })

    def answer(self, request: httpx.Request, body: Any, status: int = 200) -> httpx.Response:
        binding = stated_request_binding(method=request.method, headers=request.headers)
        assert binding is not None
        content = body if isinstance(body, bytes) else json.dumps(body).encode()
        signed = sign_market_response(
            signer=self.signer, status=status, body=content, request=binding, created=injected_time.now()
        )
        return httpx.Response(
            status, content=content, headers={"Content-Type": "application/json", **signed.headers}, request=request
        )


class Purchase:
    """A buyer holding one delivered card purchase, its storefront, and the two authorities ``dispute`` reaches."""

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, contributions: BuyingContributions = CONTRIBUTIONS
    ) -> None:
        self.storefront = Storefront()
        self.relay: Any = self.storefront
        monkeypatch.setattr(keys, "run_signer", lambda run_id: BUYER)
        monkeypatch.setattr(keys, "storefront_transport", lambda: httpx.MockTransport(lambda r: self.relay(r)))
        self.mediation = MediationContractFake()
        self.payments = FakePaymentsClient(signer=PAYMENTS, observed_at=NOW)
        self.configuration: dict[str, Any] = {
            "Settlement": {
                "schema_version": 1, "priority": [ARKHAI_PAYMENTS_MECHANISM], "arkhai_payments": PAYMENTS_CONFIG,
            },
            "DisputeCredential": [{
                **{name: self.mediation.authority[name] for name in ("interface", "origin", "account", "record_key")},
                "api_key": "fixture-payer",
            }],
        }
        self.identity = SimpleNamespace(signer=BUYER, profile_id=uuid.uuid4())
        monkeypatch.setattr(dispute, "buyer_identity", lambda run_id: self.identity)
        monkeypatch.setattr(dispute, "buyer_configuration", lambda: self.configuration)
        monkeypatch.setattr(dispute, "payments_clients", lambda config: self.payments)
        self.run_id = self._buy()
        self.group = typer.Typer()
        self.group.callback()(lambda: None)
        dispute.register(self.group, settlement=BuyerSettlementComposition(
            contributions,
            SettlementStageTable({ARKHAI_PAYMENTS_MECHANISM: PaymentBuyerStage(
                "example", dispute_interfaces=frozenset({INTERFACE}),
            )}),
        ), filers={INTERFACE: self._open})

    @asynccontextmanager
    async def _open(self, binding, agreement, credential) -> AsyncIterator[MediationAdapter]:
        async with MediationClient(
            binding.authority, MediationCredential(binding.authority.identity, token=credential.resolve()),
            transport=self.mediation.transport(),
        ) as client:
            yield MediationAdapter(binding, agreement, client)

    def _buy(self) -> str:
        lifecycle = dispute_lifecycle(self.mediation.authority["account"])
        lifecycle["adjudication"]["dispute"] = self.mediation.authority
        terms = {
            "price": {"asset": "USD/2", "rates": []},
            "settlement": {
                "schema": ARKHAI_PAYMENTS_MECHANISM, "payee_account": self.mediation.payee,
                "window": "P7D", "deposit_agreement": False,
            },
            "lifecycle": lifecycle,
        }
        self.agreement = Agreement(
            negotiation_id=NEGOTIATION, listing_id="listing-1", listing_hash="0" * 64,
            buyer=BUYER.identity.model_dump(mode="json"), seller=SELLER.identity.model_dump(mode="json"),
            settlement=SettlementOption(option_id=derive_settlement_option_id(**terms), **terms),
            settlement_params={"payer_account": self.mediation.payer}, amount="1000", asset="USD/2",
            duration_seconds=0, start_utc="2033-05-18T03:33:20Z", accepted_at="2033-05-18T03:33:20Z",
            provision_terms={"kind": "example.v1", "quantity": 1},
        ).model_dump_json(exclude_none=True, indent=1).encode()
        data = PaymentSettlementData.for_agreement(
            json.loads(self.agreement), ArkhaiPaymentsConfig.model_validate_json(json.dumps(PAYMENTS_CONFIG))
        )
        self.receipt = build_signed_receipt(signer=PAYMENTS, mandate=data.mandate, approved_at=NOW)
        self.payments.serve(self.receipt, mandate=data.mandate)
        log = DeliveryRunLog.of(RunLog.start(
            profile_id=self.identity.profile_id, principal=BUYER.identity, command="market example buy",
        ))
        log.event(
            "negotiation_completed", status="agreed", seller_url=STOREFRONT,
            publisher_principals=TrustedIdentitySet(identities=(SELLER.identity,)).model_dump(mode="json"),
            agreement=json.loads(self.agreement), agreement_bytes=base64.b64encode(self.agreement).decode(),
            settlement_data=data.to_wire(),
        )
        record_delivery(
            log,
            {"key_id": KEY, "secret": SECRET, "base_url": "http://gateway.test/v1", "balance": 1000},
            FileCredentialStore(),
            connection_details={"service_name": "model-a"},
        )
        log.end("ready", fulfillment_uid="grant-1")
        return log.run_id

    def keep(self, *reports: dict[str, Any]) -> None:
        """Sync ``reports`` from the storefront into the buyer's run log, as a ``keys`` read does."""
        self.storefront.reports += reports
        notes = usage_reports.sync(
            STOREFRONT, KEY, run_id=self.run_id, runs=keys.delivery_runs(), verify=_verify_report, signer=BUYER,
            publishers=TrustedIdentitySet(identities=(SELLER.identity,)), transport=httpx.MockTransport(self.storefront),
        )
        self.storefront.requests.clear()
        sent = sum(report["status"] != "missing" for report in reports)
        assert notes[0] == f"{KEY}: kept {sent} new usage report{'s' if sent > 1 else ''}"

    def dispute(self, *, claim: str = CLAIM, outcome: str = OUTCOME, negotiation: str = NEGOTIATION):
        return CliRunner().invoke(
            self.group, ["dispute", negotiation, "--claim", claim, "--outcome", outcome, "--json"]
        )

    @property
    def filings(self) -> list[httpx.Request]:
        return [r for r in self.mediation.requests if (r.method, r.url.path) == ("POST", "/cases")]

    def events(self, kind: str) -> list[dict[str, Any]]:
        return [event for event in read_run(self.run_id) if event["event"] == kind]


@pytest.fixture
def _buyers_files(monkeypatch, tmp_path) -> Iterator[None]:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    before = injected_time.installed()
    injected_time.install(InjectedTime(start=NOW))
    yield
    injected_time.install(before)


@pytest.fixture
def purchase(monkeypatch, _buyers_files) -> Purchase:
    return Purchase(monkeypatch)


@pytest.fixture
def metered(monkeypatch, _buyers_files) -> Purchase:
    """A purchase in a domain that meters usage, whose storefront relays the key's reports."""
    return Purchase(monkeypatch, replace(CONTRIBUTIONS, verify_usage_report=_verify_report))


def _report(position: int, evidence: str | None, status: str = "charged", **fields: Any) -> dict[str, Any]:
    return {
        "position": position, "last_position": position, "status": status, "evidence": evidence, "reason": None,
        **fields,
    }


def _evidence(filing: httpx.Request) -> list[tuple[str, bytes]]:
    """Each item's kind and exact bytes, its digest checked."""
    items = []
    for item in json.loads(filing.content)["items"]:
        body = base64.urlsafe_b64decode(item["bytes"] + "=" * (-len(item["bytes"]) % 4))
        assert hashlib.sha256(body).hexdigest() == item["sha256"]
        items.append((item["kind"], body))
    return items


def _case(result: Any) -> str:
    assert result.exit_code == 0, result.output
    answer = json.loads(result.output)
    assert (answer["negotiation_id"], answer["status"]) == (NEGOTIATION, "accepted")
    return answer["case_ref"]


# --- what a case carries ----------------------------------------------------------


def test_a_metered_charge_is_disputed_with_everything_the_buyer_holds(purchase):
    purchase.keep(
        _report(3, '{"signed":"report-3"}'),
        _report(5, '{"signed":"report-5"}', "refused", reason="price differs"),
        _report(6, None, "missing", last_position=8),
        _report(9, '{"altered":"report-9"}'),
    )

    case_ref = _case(purchase.dispute())

    assert list(purchase.mediation.cases) == [case_ref]
    (filing,) = purchase.filings
    filed = json.loads(filing.content)
    assert (filed["claim"], filed["request"]) == (CLAIM, {"kind": "effects", **json.loads(OUTCOME)})
    agreement, receipt, delivery, *signed, account = _evidence(filing)
    assert agreement == ("arkhai.agreement.v1", purchase.agreement)
    assert receipt[0] == "arkhai.payments.receipt.v1"
    assert json.loads(receipt[1]) == purchase.receipt.model_dump(mode="json", by_alias=True, exclude_none=True)
    assert delivery[0] == "arkhai.api.delivery.v1"
    assert json.loads(delivery[1]) == {
        "negotiation_id": NEGOTIATION, "key_id": KEY, "base_url": "http://gateway.test/v1",
        "service_name": "model-a", "balance": 1000, "fulfillment_uid": "grant-1",
    }
    # Byte for byte as kept, the refused one included. This verifier stands for a
    # domain's: checking a real signature is the report sync's own test.
    assert signed == [
        ("arkhai.api.usage-report.v1", b'{"signed":"report-3"}'),
        ("arkhai.api.usage-report.v1", b'{"signed":"report-5"}'),
    ]
    assert account[0] == "arkhai.api.usage-report-positions.v1"
    assert [
        (p["position"], p["last_position"], p["status"], p["reason"], p.get("unverified"), p.get("evidence"))
        for p in json.loads(account[1])["positions"]
    ] == [
        (3, 3, "charged", None, None, None),
        (5, 5, "refused", "price differs", None, None),
        (6, 8, "missing", None, None, None),
        (9, 9, "charged", None, "signature is invalid", '{"altered":"report-9"}'),
    ]
    producers = {item["kind"]: item["producer"] for item in filed["items"]}
    assert producers["arkhai.api.usage-report.v1"] == f"ed25519:{AUTHORITY.identity.identifier}"


def test_the_filed_delivery_carries_no_secret(purchase):
    _case(purchase.dispute())

    (filing,) = purchase.filings
    assert FileCredentialStore().load(f"file:{purchase.run_id}")["secret"] == SECRET
    assert SECRET.encode() not in filing.content
    assert all(SECRET.encode() not in body for _kind, body in _evidence(filing))


def test_a_purchase_whose_key_has_no_reports_is_filed_with_the_rest(purchase):
    _case(purchase.dispute())

    (filing,) = purchase.filings
    assert [kind for kind, _body in _evidence(filing)] == [
        "arkhai.agreement.v1", "arkhai.payments.receipt.v1", "arkhai.api.delivery.v1",
    ]


def _signed_reports(filing: httpx.Request) -> list[bytes]:
    return [body for kind, body in _evidence(filing) if kind == "arkhai.api.usage-report.v1"]


def test_a_new_filing_first_keeps_the_keys_newest_reports(metered):
    metered.keep(_report(1, "report-1"))
    metered.storefront.reports.append(_report(2, "report-2"))

    result = metered.dispute()

    _case(result)
    (filing,) = metered.filings
    assert _signed_reports(filing) == [b"report-1", b"report-2"]
    answer = json.loads(result.output)
    assert (answer["reports"], answer["notes"]) == (2, [f"{KEY}: kept 1 new usage report"])


def test_a_repeated_filing_asks_the_storefront_nothing(metered):
    metered.storefront.reports.append(_report(1, "report-1"))
    metered.mediation.lose_next_response = True
    metered.dispute()
    metered.storefront.reports.append(_report(2, "report-2"))
    metered.storefront.requests.clear()

    repeated, recorded = metered.dispute(), metered.dispute()

    assert _case(repeated) == _case(recorded)
    first, second = metered.filings
    assert first.content == second.content
    assert metered.storefront.requests == []
    assert [json.loads(result.output)["reports"] for result in (repeated, recorded)] == [1, 1]


def test_a_domain_that_meters_nothing_asks_the_storefront_nothing(purchase):
    result = purchase.dispute()

    _case(result)
    assert purchase.storefront.requests == []
    assert json.loads(result.output)["reports"] == 0


def _unreachable(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no route", request=request)


def _refusing(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    return purchase.storefront.answer(request, {"error": "forbidden"}, 403)


def _relay_refused(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/v1/keys":
        return purchase.storefront(request)
    return purchase.storefront.answer(request, {"error": "key_not_found"}, 404)


async def _never(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    await asyncio.sleep(3600)
    raise AssertionError("unreachable")


def _answering_keys(*keys_listed: dict[str, Any]):
    def answer(purchase: Purchase, request: httpx.Request) -> httpx.Response:
        return purchase.storefront.answer(request, {"keys": list(keys_listed)})

    return answer


def _unstatable(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    """A report under a reason that canonical JSON, and so a case, cannot carry."""
    purchase.storefront.reports[-1]["reason"] = "\ud800"
    return purchase.storefront(request)


def _nested_past_reading(purchase: Purchase, request: httpx.Request) -> httpx.Response:
    return purchase.storefront.answer(request, b"[" * 200_000 + b"]" * 200_000)


@pytest.mark.parametrize(
    ("failing", "why"),
    [
        (_unreachable, "could not be reached"),
        (_refusing, "the storefront refused: forbidden"),
        (_relay_refused, "the storefront refused with 404"),
        (_never, "did not answer within"),
        (_nested_past_reading, "answer could not be read"),
        (_answering_keys(), "no ledger of the key"),
        (_answering_keys(_key("ak_another", ledger=_LEDGER)), "no ledger of the key"),
        (_answering_keys(_key(KEY, ledger=None)), "no ledger of the key"),
        (_unstatable, "a value no case could state"),
    ],
)
def test_a_storefront_that_gives_no_reports_does_not_stop_the_filing(metered, monkeypatch, failing, why):
    metered.keep(_report(1, "report-1"))
    metered.storefront.reports.append(_report(2, "report-2"))
    monkeypatch.setattr(keys, "READ_SECONDS", 0.05)
    metered.relay = lambda request: failing(metered, request)

    result = metered.dispute()

    _case(result)
    (filing,) = metered.filings
    assert _signed_reports(filing) == [b"report-1"]
    answer = json.loads(result.output)
    (note,) = answer["notes"]
    assert (answer["reports"], why in note) == (1, True), note


def test_a_storefront_that_relays_nothing_newer_is_named(metered):
    metered.keep(_report(1, "report-1"))

    result = metered.dispute()

    _case(result)
    answer = json.loads(result.output)
    assert (answer["reports"], answer["notes"]) == (
        1, [f"{KEY}: the storefront relayed no newer usage reports"],
    )


def test_a_filing_whose_answer_is_lost_still_shows_how_many_reports_it_carries(metered):
    metered.storefront.reports.append(_report(1, "report-1"))
    metered.mediation.lose_next_response = True

    shown = CliRunner().invoke(metered.group, ["dispute", NEGOTIATION, "--claim", CLAIM, "--outcome", OUTCOME])

    assert (shown.exit_code, "1 signed by the key's authority" in shown.output) == (1, True), shown.output


# --- one case ---------------------------------------------------------------------


def test_a_dispute_repeated_after_a_lost_answer_files_one_case(purchase):
    purchase.keep(_report(1, '{"signed":"report-1"}'))
    purchase.mediation.lose_next_response = True
    lost = purchase.dispute()
    assert (lost.exit_code, json.loads(lost.output)["status"]) == (1, "unresolved")
    # What the buyer would gather now differs, and the receipt cannot be read.
    purchase.keep(_report(2, '{"signed":"report-2"}'))
    purchase.payments.unavailable = True

    case_ref = _case(purchase.dispute())

    assert list(purchase.mediation.cases) == [case_ref]
    first, second = purchase.filings
    assert first.content == second.content
    assert first.headers["Idempotency-Key"] == second.headers["Idempotency-Key"]


def test_a_filed_case_is_answered_from_the_run_log(purchase):
    case_ref = _case(purchase.dispute())
    sent = len(purchase.mediation.requests)

    assert _case(purchase.dispute()) == case_ref
    assert len(purchase.mediation.requests) == sent


def test_another_claim_about_a_filed_purchase_is_refused(purchase):
    case_ref = _case(purchase.dispute())

    refused = purchase.dispute(claim="Something else.")

    assert refused.exit_code == 1
    assert case_ref in refused.output
    assert len(purchase.filings) == 1


def test_a_refused_filing_is_replaced_by_the_next_one(purchase):
    purchase.mediation.next_filing_answer = {
        "status": "rejected", "reason": "storefront_not_approved", "message": "refused",
    }
    refused = purchase.dispute()
    assert (refused.exit_code, json.loads(refused.output)["status"]) == (1, "rejected")

    case_ref = _case(purchase.dispute(claim="Corrected."))

    assert list(purchase.mediation.cases) == [case_ref]
    assert [event["operation_key"] for event in purchase.events("dispute_filing")] == ["dispute:1", "dispute:2"]


def test_a_refusal_whose_answer_was_lost_does_not_hold_the_purchase(purchase):
    """The repeat learns of the refusal, and the authority's record shows no case to keep to."""
    purchase.mediation.next_filing_answer = {
        "status": "rejected", "reason": "storefront_not_approved", "message": "refused",
    }
    purchase.mediation.lose_next_response = True
    assert json.loads(purchase.dispute().output)["status"] == "unresolved"
    assert json.loads(purchase.dispute().output)["status"] == "rejected"

    case_ref = _case(purchase.dispute(claim="Corrected."))

    assert list(purchase.mediation.cases) == [case_ref]


@pytest.fixture
def refused_after_a_lost_case(purchase) -> Purchase:
    """The authority holds a case whose answer was lost, and refused the repeat for its credential."""
    purchase.mediation.lose_next_response = True
    purchase.dispute()
    tokens, purchase.mediation.tokens = purchase.mediation.tokens, {}
    assert json.loads(purchase.dispute().output)["status"] == "rejected"
    # Nothing is filed while the record cannot show whether a case is held.
    unread = purchase.dispute(claim="Something else.")
    assert (unread.exit_code, "record of this purchase cannot be read" in unread.output) == (1, True)
    purchase.mediation.tokens = tokens
    return purchase


def test_a_case_whose_answer_was_lost_is_adopted_from_the_record(refused_after_a_lost_case):
    purchase = refused_after_a_lost_case
    filed = len(purchase.filings)

    adopted, recorded = purchase.dispute(), purchase.dispute()

    case_ref = _case(adopted)
    assert (_case(recorded), list(purchase.mediation.cases)) == (case_ref, [case_ref])
    assert len(purchase.filings) == filed
    # Which filing opened the case is not known, so neither answer counts its reports.
    assert ["reports" in json.loads(result.output) for result in (adopted, recorded)] == [False, False]


def test_another_claim_never_files_beside_a_case_whose_answer_was_lost(refused_after_a_lost_case):
    purchase = refused_after_a_lost_case
    (case_ref,) = purchase.mediation.cases

    other = purchase.dispute(claim="Something else.")

    assert other.exit_code == 1
    assert case_ref in other.output
    assert list(purchase.mediation.cases) == [case_ref]


def test_a_held_case_is_not_the_answer_to_a_claim_made_after_it(refused_after_a_lost_case):
    """A credential of another account reads a held case as none, so a second filing was recorded."""
    purchase = refused_after_a_lost_case
    (case_ref,) = purchase.mediation.cases
    tokens, purchase.mediation.tokens = purchase.mediation.tokens, {"fixture-payer": "another-account"}
    entries, purchase.mediation.entries = purchase.mediation.entries, []
    purchase.mediation.next_filing_answer = {
        "status": "rejected", "reason": "filer_not_party", "message": "refused",
    }
    assert json.loads(purchase.dispute(claim="Something else.").output)["status"] == "rejected"
    purchase.mediation.tokens, purchase.mediation.entries = tokens, entries

    other = purchase.dispute(claim="Something else.")

    assert other.exit_code == 1
    assert case_ref in other.output


def test_a_case_the_run_log_does_not_hold_is_named_rather_than_filed_again(purchase):
    case_ref = _case(purchase.dispute())
    path = runs_dir() / f"{purchase.run_id}.jsonl"
    kept = [line for line in path.read_text().splitlines(keepends=True) if '"event":"dispute_' not in line]
    path.write_text("".join(kept))

    refused = purchase.dispute()

    assert refused.exit_code == 1
    assert case_ref in refused.output
    assert list(purchase.mediation.cases) == [case_ref]


# --- what stops a filing ------------------------------------------------------------


def _no_credential(purchase: Purchase) -> None:
    purchase.configuration["DisputeCredential"] = []


def _no_receipt(purchase: Purchase) -> None:
    purchase.payments.unavailable = True


@pytest.mark.parametrize(
    ("missing", "named"),
    [(_no_credential, "no dispute credential is configured"), (_no_receipt, "receipt cannot be read")],
)
def test_nothing_is_recorded_or_sent_without_the_credential_or_the_receipt(purchase, missing, named):
    missing(purchase)

    refused = purchase.dispute()

    assert refused.exit_code == 1
    assert named in refused.output
    assert (purchase.filings, purchase.events("dispute_filing")) == ([], [])


@pytest.mark.parametrize(
    ("arguments", "named"),
    [
        ({"negotiation": "neg-unknown"}, "no run of `market example` records an accepted Agreement"),
        ({"outcome": "refund me"}, "--outcome is not JSON"),
        ({"outcome": '{"amount": "300"}'}, '"effects"'),
        ({"outcome": '{"effects": [{"kind": "reverse", "part": 0, "amount": 300}]}'}, "invalid mediation request"),
    ],
)
def test_a_dispute_that_names_no_purchase_or_no_admissible_outcome_is_refused(purchase, arguments, named):
    refused = purchase.dispute(**arguments)

    assert refused.exit_code == 1
    assert named in refused.output
    assert purchase.filings == []
