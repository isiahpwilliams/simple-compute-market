"""A resumed Alkahest settlement reports a seller's refusal once and does not retry it, funds no second escrow, and keeps the newest secret.

The seller calls are doubled at the stage's injected submit and status-poll
collaborators; the chain configuration, the wallet, the registry trust, the
run log, and the credential store are the buyer's real ones.
"""

from __future__ import annotations

import io
import threading
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import typer
from arkhai_api_buying.credentials import FileCredentialStore
from arkhai_api_buying.stages import SettlementResume
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.run_log import RunLog, read_run
from market_identity import Ed25519Signer, Eip191Signer, TrustedIdentitySet
from rich.console import Console

from arkhai_api_buying_alkahest.stage import AlkahestBuyerStage

# Deterministic development keys for these tests only; never used on any network.
_PRIVATE_KEY = "0x" + "11" * 32
_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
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
    store: FileCredentialStore | None = None,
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
        credential_store=store or FileCredentialStore(),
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


def _identity() -> ResolvedBuyerIdentity:
    return ResolvedBuyerIdentity(
        profile_id=uuid.uuid4(), principal=_SIGNER.identity, signer=_SIGNER, source="recovery",
    )


class _KeyAuthority:
    """The seller's issuance authority: each read of an unused key's delivery rotates its secret."""

    def __init__(self) -> None:
        self.reads = 0

    @property
    def current(self) -> str:
        return f"sk_rotated-{self.reads}"

    def read(self) -> dict:
        self.reads += 1
        return {
            "status": "ready",
            "tenant_credentials": {"key_id": "ak_1", "secret": self.current, "base_url": "http://api"},
        }


class _SignallingStore(FileCredentialStore):
    """The buyer's file store, signalling when a command finds the run's lock held."""

    def __init__(self) -> None:
        super().__init__()
        self.waited = threading.Event()

    def lock(self, run_id, *, waiting):
        def signalled() -> None:
            waiting()
            self.waited.set()

        return super().lock(run_id, waiting=signalled)


def test_two_commands_over_one_run_end_holding_the_later_reads_secret(buyer_home):
    identity = _identity()
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    authority = _KeyAuthority()
    store = _SignallingStore()
    first_read, release_first = threading.Event(), threading.Event()

    def first_wait(**_kwargs):
        final = authority.read()
        first_read.set()
        assert release_first.wait(5)
        return final

    commands = {
        "first": AlkahestBuyerStage(submit_settlement=MagicMock(return_value={"status": "queued"}), wait_settlement=first_wait),
        "second": AlkahestBuyerStage(
            submit_settlement=MagicMock(return_value={"status": "queued"}), wait_settlement=lambda **_kw: authority.read(),
        ),
    }
    outputs = {name: io.StringIO() for name in commands}
    errors = []

    def run(name: str) -> None:
        try:
            commands[name].resume(_resume(identity, run_id, Console(file=outputs[name], width=200), store=store))
        except BaseException as exc:
            errors.append((name, exc))

    threads = {name: threading.Thread(target=run, args=(name,)) for name in commands}
    try:
        threads["first"].start()
        assert first_read.wait(5)
        threads["second"].start()
        assert store.waited.wait(5)
        assert authority.reads == 1
    finally:
        release_first.set()
        for thread in threads.values():
            thread.join(5)

    assert errors == []
    assert authority.reads == 2
    assert store.load(store.reference(run_id))["secret"] == authority.current
    assert outputs["second"].getvalue().count(f"Waiting for another command reading run {run_id}") == 1
    assert "Waiting for another command" not in outputs["first"].getvalue()
    assert "The secret saved earlier for this run no longer works" in outputs["second"].getvalue()


def test_a_poll_through_provisioning_to_ready_stores_the_ready_reads_secret(buyer_home):
    identity = _identity()
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    authority = _KeyAuthority()

    def wait(*, on_poll, **_kwargs):
        on_poll(1, {"status": "provisioning"})
        on_poll(2, {"status": "provisioning"})
        return authority.read()

    stage = AlkahestBuyerStage(submit_settlement=MagicMock(return_value={"status": "queued"}), wait_settlement=wait)
    store = FileCredentialStore()

    stage.resume(_resume(identity, run_id, Console(file=io.StringIO(), width=200), store=store))

    assert store.load(store.reference(run_id))["secret"] == authority.current
    events = read_run(run_id, signer=_SIGNER, profile_id=identity.profile_id)
    assert [event["body"]["status"] for event in events if event["event"] == "settle_status"] == [
        "provisioning", "provisioning",
    ]
    assert authority.current not in repr(events)


def test_a_settle_answer_already_ready_is_kept_and_not_read_again(buyer_home):
    # A terminal settle answer is the delivery: the seller is never read
    # again, so the secret that answer carried, which a further read would
    # rotate away, is the one stored.
    identity = _identity()
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    authority = _KeyAuthority()
    wait = MagicMock()
    stage = AlkahestBuyerStage(
        submit_settlement=MagicMock(side_effect=lambda **_kw: authority.read()), wait_settlement=wait,
    )
    store = FileCredentialStore()

    stage.resume(_resume(identity, run_id, Console(file=io.StringIO(), width=200), store=store))

    wait.assert_not_called()
    assert authority.reads == 1
    assert store.load(store.reference(run_id))["secret"] == authority.current
    events = read_run(run_id, signer=_SIGNER, profile_id=identity.profile_id)
    assert authority.current not in repr(events)
