"""The purchase-time hook runs before either mechanism's stage proposes.

The hook's own cases replace the library's methods with recorders. The card
purchases' proposals come from the library's own payment stage.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from arkhai_api_buying.settlement_composition import BuyerSettlementComposition
from arkhai_api_buying.stages import BuyRequest
from arkhai_api_buying_alkahest.stage import AlkahestBuyerStage, AlkahestBuySession
from arkhai_api_buying_arkhai_payments.stage import PaymentBuyerStage, PaymentBuySession
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments.fixtures import dispute_lifecycle
from market_core import SettlementStageTable
from market_core.schemas import SettlementOption, derive_settlement_option_id
from market_identity import Ed25519Signer

from arkhai_inference_buyer.cli import CONTRIBUTIONS
from arkhai_inference_buyer.verification import VerifyingAlkahestStage, VerifyingPaymentsStage, admit_all

ENVELOPE = {"kind": "example-proof", "schema_version": 1, "payload": {"claim": "x"}}
LISTING = {"listing_id": "lst-1", "listing_resource": {"model_id": "arkhai/stub", "attestation": ENVELOPE}}
PROPOSAL = object()
PAYER = "11111111-1111-4111-8111-111111111111"
PAYMENTS = "arkhai.payments.v1"


def alkahest(**verify):
    return VerifyingAlkahestStage(**verify)


def payments(**verify):
    return VerifyingPaymentsStage(
        payer_section="inference", dispute_interfaces=frozenset({MEDIATION_INTERFACE}),
        load_config=lambda: {"inference": {"payer_account": PAYER}}, **verify,
    )


@pytest.fixture(params=[alkahest, payments])
def stage_of(request):
    """Builds one mechanism's verifying stage."""
    return request.param


@pytest.fixture
def library(monkeypatch):
    calls: list[str] = []

    def propose(self, listing, *, expiration_unix):
        calls.append("propose")
        return PROPOSAL

    def prepare_selection(self, selected, *, listing, **kwargs):
        calls.append("prepare_selection")
        return selected

    for session, stage in ((AlkahestBuySession, AlkahestBuyerStage), (PaymentBuySession, PaymentBuyerStage)):
        monkeypatch.setattr(session, "propose", propose)
        monkeypatch.setattr(stage, "prepare_selection", prepare_selection)
    return calls


def _request() -> BuyRequest:
    return BuyRequest(
        identity=None, settlement=None, policy=None, enabled=True,
        options=SimpleNamespace(), assume_yes=True, console=None,
    )


def _recording_hook(answer):
    seen: list = []

    def hook(attestation):
        seen.append(attestation)
        return answer

    return hook, seen


def test_the_hook_sees_the_listings_envelope_before_the_proposal(library, stage_of):
    hook, seen = _recording_hook(None)
    session = stage_of(verify=hook).open_buy(_request())

    assert session.propose(LISTING, expiration_unix=1) is PROPOSAL
    assert seen == [ENVELOPE]
    assert library == ["propose"]


def test_a_refusal_stops_the_proposal_and_names_the_listing(library, stage_of, capsys):
    hook, _seen = _recording_hook("proof does not verify")
    stage = stage_of(verify=hook)

    assert stage.open_buy(_request()).propose(LISTING, expiration_unix=1) is None
    assert "'lst-1' refused before settlement: proof does not verify" in capsys.readouterr().err
    with pytest.raises(ValueError, match="proof does not verify"):
        stage.prepare_selection(object(), listing=LISTING, settlement_policy=None)
    assert library == []


def test_a_listing_without_an_envelope_reaches_the_hook_as_none(library, stage_of):
    hook, seen = _recording_hook(None)
    stage_of(verify=hook).open_buy(_request()).propose(
        {"listing_id": "lst-2", "listing_resource": {"model_id": "arkhai/stub"}}, expiration_unix=1
    )
    assert seen == [None]


def test_the_default_admits_an_envelope_no_proof_format_reads(library, stage_of):
    malformed = {"listing_id": "lst-3", "listing_resource": {"attestation": {"kind": ""}}}
    assert stage_of().open_buy(_request()).propose(malformed, expiration_unix=1) is PROPOSAL
    assert library == ["propose"]


def test_the_default_admits_so_the_stage_behaves_as_the_unwrapped_one(library, stage_of):
    stage = stage_of()
    assert stage.verify is admit_all
    selected = object()

    assert stage.open_buy(_request()).propose(LISTING, expiration_unix=1) is PROPOSAL
    assert stage.prepare_selection(selected, listing=LISTING, settlement_policy=None) is selected
    assert library == ["propose", "prepare_selection"]


def _dispute_lifecycle() -> dict:
    terms = dispute_lifecycle("33333333-3333-4333-8333-333333333333")
    terms["adjudication"]["dispute"]["interface"] = MEDIATION_INTERFACE
    return terms


def _payment_listing() -> dict:
    price = {"asset": "USD/2", "rates": [{"field": "amount", "per": "credit", "value": "1"}]}
    settlement = {"schema": PAYMENTS, "payee_account": "22222222-2222-4222-8222-222222222222"}
    terms = _dispute_lifecycle()
    option = SettlementOption(
        option_id=derive_settlement_option_id(price=price, settlement=settlement, lifecycle=terms),
        price=price, settlement=settlement, lifecycle=terms,
    )
    return {**LISTING, "settlement_options": [option.model_dump(mode="json")]}


def _payment_purchase(hook):
    """What a buyer whose policy prefers payments proposes for a listing sold by card."""
    composition = BuyerSettlementComposition(
        CONTRIBUTIONS, SettlementStageTable({PAYMENTS: payments(verify=hook)}),
    )
    policy = composition.resolve_policy({
        "Settlement": {
            "schema_version": 1,
            "priority": [PAYMENTS],
            "arkhai_payments": {
                "enabled": True,
                "service_url": "https://payments.example",
                "service_identity": Ed25519Signer(bytes(range(32))).identity.model_dump(mode="json"),
                "fee_bps": 250,
                "api_key_env": "ARKHAI_PAYMENTS_API_KEY",
            },
        },
        "Dispute": [{
            **_dispute_lifecycle()["adjudication"]["dispute"],
            "advertisement": {
                "mechanisms": [PAYMENTS],
                "minimum_dispute_window_seconds": 0,
                "minimum_case_hold_seconds": None,
            },
        }],
    })
    session = composition.stages[PAYMENTS].open_buy(BuyRequest(
        identity=None, settlement=policy, policy=None, enabled=True,
        options=SimpleNamespace(), assume_yes=True, console=None,
    ))
    return composition.select_proposal(
        policy, _payment_listing(), {PAYMENTS: session}, expiration_unix=1_900_000_000,
    )


def test_an_admitted_card_purchase_proposes_the_option_paid_from_the_configured_account():
    proposal = _payment_purchase(admit_all)

    assert proposal.settlement_schema == PAYMENTS
    assert proposal.settlement_params == {"payer_account": PAYER}


def test_a_refused_attestation_proposes_no_card_purchase():
    """Without a proposal the library opens no negotiation, so no Agreement and no
    mandate to approve ever exists."""
    hook, seen = _recording_hook("proof does not verify")

    assert _payment_purchase(hook) is None
    assert seen == [ENVELOPE]
