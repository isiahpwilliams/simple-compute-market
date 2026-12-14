"""A resumed Alkahest settlement reports a seller's refusal once and does not retry it, and funds no second escrow.

The seller calls are doubled at the stage's injected submit and status-poll
collaborators; the chain configuration, the wallet, the registry trust, and the
run log are the buyer's real ones.
"""

from __future__ import annotations

import copy
import io
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import typer
from arkhai_api_buying.buy import select_settlement_for_matches
from arkhai_api_buying.credentials import FileCredentialStore
from arkhai_api_buying.stages import SettlementResume
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.run_log import RunLog, read_run
from market_alkahest.dev_chain import anvil_address_book_path
from market_alkahest.proposals import accepted_escrow_artifacts_from_proposal, escrow_proposal_from_accepted_entry
from market_identity import Ed25519Signer, Eip191Signer, TrustedIdentitySet
from rich.console import Console

from arkhai_api_buying_alkahest.stage import AlkahestBuyerStage

# Deterministic development keys for these tests only; never used on any network.
_PRIVATE_KEY = "0x" + "11" * 32
_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
_SIGNER_ADDRESS = _SIGNER.identity.identifier
_REGISTRY = Ed25519Signer(b"\x05" * 32)
_SELLER = Ed25519Signer(b"\x07" * 32)
_REGISTRY_URL = "http://registry:8000"
_ESCROW_UID = "0x" + "ee" * 32
_REFUSAL = "key_out_of_scope"

# What finishing a settlement reads of a domain's buying contributions.
CONTRIBUTIONS = SimpleNamespace(command_path="market example", rendering=SimpleNamespace(summary_header="Product"))


@pytest.fixture
def buyer_home(tmp_path, monkeypatch):
    """A buyer configuration naming the anvil chain, the wallet, and the pinned registry, and an empty state directory."""
    config = tmp_path / "config" / "arkhai"
    config.mkdir(parents=True)
    registry = _REGISTRY.identity.model_dump(mode="json")
    (config / "buyer.toml").write_text(
        '[chains.anvil]\nrpc_url = "http://anvil:8545"\nchain_id = 31337\n\n'
        f'[wallet]\nprivate_key = "{_PRIVATE_KEY}"\n\n'
        f'[registry]\nurls = ["{_REGISTRY_URL}"]\n\n'
        f'[registry.authorities."{_REGISTRY_URL}"]\nauthority = "registry"\n'
        f'identities = [{{ scheme = "{registry['scheme']}", identifier = "{registry['identifier']}" }}]\n'
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def _resume(
    identity: ResolvedBuyerIdentity, run_id: str, console: Console, *, escrow_uid: str | None = _ESCROW_UID,
) -> SettlementResume:
    deal = SimpleNamespace(
        accepted_escrow_proposal={"chain_name": "anvil"},
        escrow_uid=escrow_uid,
        seller_url="http://seller:8002",
        listing_id="lst-1",
        publisher_id="pub-1",
        publisher_principals=TrustedIdentitySet(identities=(_SELLER.identity,)),
        source_registry_url=_REGISTRY_URL,
        source_registry_authority="registry",
        negotiation_id="neg-1",
        agreed_amount=300,
        buyer_principal=_SIGNER.identity,
    )
    return SettlementResume(
        contributions=CONTRIBUTIONS,
        run_id=run_id,
        deal=deal,
        identity=identity,
        settlement_config=lambda: None,
        options={},
        poll_interval=0.0,
        settlement_timeout=1.0,
        console=console,
        credential_store=FileCredentialStore(),
    )


def test_a_settlement_the_seller_refuses_is_reported_once_and_not_retried(buyer_home):
    identity = ResolvedBuyerIdentity(
        profile_id=uuid.uuid4(), principal=_SIGNER.identity, signer=_SIGNER, source="recovery",
    )
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    submit = MagicMock(return_value={"status": "queued"})
    wait = MagicMock(return_value={"status": "failed", "reason": _REFUSAL})
    stage = AlkahestBuyerStage(submit_settlement=submit, wait_settlement=wait)
    output = io.StringIO()

    with pytest.raises(typer.Exit) as exited:
        stage.resume(_resume(identity, run_id, Console(file=output, width=200)))

    assert exited.value.exit_code == 7
    assert output.getvalue().count(_REFUSAL) == 1
    assert (submit.call_count, wait.call_count) == (1, 1)
    assert submit.call_args.kwargs["escrow_uid"] == _ESCROW_UID
    assert submit.call_args.kwargs["payload"]["chain_name"] == "anvil"
    events = read_run(run_id, signer=_SIGNER, profile_id=identity.profile_id)
    names = [event["event"] for event in events]
    assert names.index("settle_resumed") < names.index("settle_submitted") < names.index("settle_terminal")
    assert events[-1]["event"] == "run_ended"
    assert events[-1]["status"] == "failed"


def test_a_creation_whose_outcome_was_never_recorded_funds_no_second_escrow(buyer_home):
    identity = ResolvedBuyerIdentity(
        profile_id=uuid.uuid4(), principal=_SIGNER.identity, signer=_SIGNER, source="recovery",
    )
    log = RunLog.start(profile_id=identity.profile_id, principal=identity.principal)
    log.event("escrow_create_start", terms={"negotiation_id": "neg-1"})
    submit = MagicMock()
    stage = AlkahestBuyerStage(submit_settlement=submit, wait_settlement=MagicMock())
    output = io.StringIO()

    with pytest.raises(typer.Exit) as exited:
        stage.resume(_resume(identity, log.run_id, Console(file=output, width=200), escrow_uid=None))

    assert exited.value.exit_code == 4
    submit.assert_not_called()
    events = read_run(log.run_id, signer=_SIGNER, profile_id=identity.profile_id)
    names = [event["event"] for event in events]
    assert names.count("escrow_create_start") == 1
    assert names[-2:] == ["escrow_create_refused", "run_ended"]
    assert events[-1]["status"] == "error"


_OPTIONS_ONLY = json.loads(
    (Path(__file__).parents[3] / "tests" / "fixtures" / "alkahest" / "options_only_listing.json").read_text()
)


def test_a_buyer_resumes_an_options_only_purchase(buyer_home, tmp_path):
    """The run records the release conditions the listing's options advertise, and its escrow is the seller's plan."""
    book = str(anvil_address_book_path())
    with (tmp_path / "config" / "arkhai" / "buyer.toml").open("a") as config:
        config.write(f'\n[Settlement.alkahest.address_books]\nanvil = "{book}"\n')
    stage = AlkahestBuyerStage(
        wallet=lambda: (_SIGNER_ADDRESS, _PRIVATE_KEY),
        submit_settlement=MagicMock(return_value={"status": "queued"}),
        wait_settlement=MagicMock(return_value={"status": "failed", "reason": _REFUSAL}),
        create_escrow=lambda **_chain: created.append,
    )
    created: list = []
    option = _OPTIONS_ONLY["listing"]["settlement_options"][1]
    entry = option["settlement"]["accepted_escrow"]
    proposal = escrow_proposal_from_accepted_entry(
        listing=stage.negotiation_listing(_OPTIONS_ONLY["listing"]), entry=entry, expiration_unix=1_900_000_000,
    ).model_dump(mode="json")
    (kept,) = select_settlement_for_matches(
        [copy.deepcopy(_OPTIONS_ONLY["listing"])],
        lambda _match: proposal,
        encode_escrow_proposal=dict,
        limit=1,
        negotiation_listing=stage.negotiation_listing,
    )
    # What the seller accepts and plans against the view of the listing it published.
    seller = accepted_escrow_artifacts_from_proposal(
        proposal=proposal, listing=_OPTIONS_ONLY["view"], agreed_amount=3, duration_seconds=0,
        chain_config_paths={"anvil": book},
    )
    identity = ResolvedBuyerIdentity(
        profile_id=uuid.uuid4(), principal=_SIGNER.identity, signer=_SIGNER, source="recovery",
    )
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    resume = _resume(identity, run_id, Console(file=io.StringIO(), width=200), escrow_uid=None)
    resume.deal.accepted_escrow_proposal = seller["accepted_escrow_proposal"]
    resume.deal.settlement_plan = seller["settlement_plan"]
    resume.deal.listing_record = stage.listing_record(kept)
    resume.deal.agreed_amount = 3
    resume.deal.agreement = None

    with pytest.raises(typer.Exit):
        stage.resume(resume)

    assert entry["demand"] in resume.deal.listing_record["release_conditions"]
    # The funded escrow releases under the option's condition, the seller's
    # plan's: the plan carries its amount as text, the escrow as an integer.
    ((terms,),) = created
    (obligation,) = seller["settlement_plan"]["obligations"]
    funded = dict(terms.obligation_data)
    assert {**funded, "amount": str(funded["amount"])} == obligation["params"]["obligation_data"]
    assert funded["demand"] == "0x" + entry["demand"]["demand_data"]["recipient"][2:].rjust(64, "0")
