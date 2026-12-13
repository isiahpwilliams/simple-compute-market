"""A resumed payment holds the run's lock from its first settlement read until it has saved what the read delivered.

The payment's approval and its seller calls are doubled at the stage's
injected ``settle_payment``, whose double takes the hold where the real one
does, before its first read: these cases show the stage's lock and save, not
``settle_payment``'s own placement of the hold. The buyer configuration, the
run log, and the credential store are the buyer's real ones, under a
temporary state directory.
"""

import io
import threading
import uuid
from types import SimpleNamespace

import pytest
from arkhai_api_buying.credentials import FileCredentialStore
from arkhai_api_buying.stages import SettlementResume
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.run_log import RunLog, read_run
from market_identity import Ed25519Signer, Eip191Signer, TrustedIdentitySet
from rich.console import Console

from arkhai_api_buying_arkhai_payments.stage import PaymentBuyerStage

# Deterministic development keys for these tests only; never used on any network.
_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
_REGISTRY = Ed25519Signer(b"\x05" * 32)
_SELLER = Ed25519Signer(b"\x07" * 32)
_REGISTRY_URL = "http://registry:8000"
_PAYER = "00000000-0000-4000-8000-000000000011"
_CONTRIBUTIONS = SimpleNamespace(command_path="market example", rendering=SimpleNamespace(summary_header="Product"))


@pytest.fixture
def buyer_home(tmp_path, monkeypatch):
    """A buyer configuration naming the pinned registry, and an empty state directory."""
    config = tmp_path / "config" / "arkhai"
    config.mkdir(parents=True)
    registry = _REGISTRY.identity.model_dump(mode="json")
    (config / "buyer.toml").write_text(
        f'[registry]\nurls = ["{_REGISTRY_URL}"]\n\n'
        f'[registry.authorities."{_REGISTRY_URL}"]\nauthority = "registry"\n'
        f'identities = [{{ scheme = "{registry['scheme']}", identifier = "{registry['identifier']}" }}]\n'
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def _identity() -> ResolvedBuyerIdentity:
    return ResolvedBuyerIdentity(
        profile_id=uuid.uuid4(), principal=_SIGNER.identity, signer=_SIGNER, source="recovery",
    )


def _resume(identity, run_id, console, store) -> SettlementResume:
    deal = SimpleNamespace(
        agreement={"listing_id": "lst-1"},
        agreement_bytes="e30=",
        settlement_selection=None,
        settlement_data=None,
        seller_url="http://seller:8002",
        listing_id="lst-1",
        publisher_id="pub-1",
        publisher_principals=TrustedIdentitySet(identities=(_SELLER.identity,)),
        source_registry_url=_REGISTRY_URL,
        source_registry_authority="registry",
        negotiation_id="neg-1",
        agreed_amount=300,
    )
    return SettlementResume(
        contributions=_CONTRIBUTIONS,
        run_id=run_id,
        deal=deal,
        identity=identity,
        settlement_config=lambda: None,
        options={},
        poll_interval=0.0,
        settlement_timeout=1.0,
        console=console,
        credential_store=store,
    )


def _stage(settle_payment) -> PaymentBuyerStage:
    return PaymentBuyerStage(
        "example", dispute_interfaces=frozenset(),
        load_config=lambda: {"example": {"payer_account": _PAYER}}, settle_payment=settle_payment,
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

    def first(*, hold_reads, **_kwargs):
        hold_reads()
        final = authority.read()
        first_read.set()
        assert release_first.wait(5)
        return "tx-1", final

    def second(*, hold_reads, **_kwargs):
        hold_reads()
        return "tx-1", authority.read()

    commands = {"first": _stage(first), "second": _stage(second)}
    outputs = {name: io.StringIO() for name in commands}
    errors = []

    def run(name: str) -> None:
        try:
            commands[name].resume(_resume(identity, run_id, Console(file=outputs[name], width=200), store))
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


def test_a_resumed_payment_saves_its_ready_reads_secret_and_logs_its_polls_without_one(buyer_home):
    identity = _identity()
    run_id = RunLog.start(profile_id=identity.profile_id, principal=identity.principal).run_id
    authority = _KeyAuthority()

    def settle(*, hold_reads, on_event, **_kwargs):
        hold_reads()
        for attempt in (1, 2):
            on_event("settlement_poll", {"attempt": attempt, "body": {"status": "provisioning"}})
        return "tx-1", authority.read()

    store = FileCredentialStore()

    _stage(settle).resume(_resume(identity, run_id, Console(file=io.StringIO(), width=200), store))

    assert store.load(store.reference(run_id))["secret"] == authority.current
    events = read_run(run_id, signer=_SIGNER, profile_id=identity.profile_id)
    assert [event["body"]["status"] for event in events if event["event"] == "settlement_poll"] == [
        "provisioning", "provisioning",
    ]
    assert authority.current not in repr(events)
