"""Reusable checks that a buyer plugin acts as the profile it should.

Core resolves a buyer's signer from its profile store: the selected profile's for
fresh work, and the recorded profile's for a run resumed. A plugin's commands can
still sign as someone else, by resolving at the wrong moment or from the wrong
source, so each plugin's own suite runs these cases through that plugin's commands.

A suite fills in a :class:`ProfileConformanceCase` and gives each function an empty
directory to prepare profiles in. A failed case raises ``AssertionError`` naming
the plugin and the case.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from market_identity import (
    BuyerProfile,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    Identity,
    ProfileRepository,
    ProfileStore,
    add_profile,
    new_profile,
    principal_text,
)

from core_buyer.profile_service import PROFILE_STORE_ENV, BuyerProfileService
from core_buyer.run_log import read_run_identity, runs_dir

# Development seeds for these cases alone, never for a public network. They are
# derived because the credential case searches for them: written out, they would be
# in every wheel and image holding this module.
_SELECTED_SEED = hashlib.sha256(b"profile conformance: selected").digest()
_OTHER_SEED = hashlib.sha256(b"profile conformance: other").digest()
_REPLACEMENT_SEED = hashlib.sha256(b"profile conformance: replacement").digest()


@dataclass(frozen=True)
class PreparedProfiles:
    """Where one case keeps its buyer's state, and the environment naming it."""

    profile_store: Path
    run_logs: Path
    #: What the plugin's process environment must carry: where its commands find both,
    #: and a home directory of the case's own. Whatever else they read or keep, their
    #: configuration among it, belongs there, where the credential case looks.
    environ: Mapping[str, str]


@dataclass(frozen=True)
class PluginRun:
    """What one run of a plugin's command did."""

    #: Whom each request it sent was signed as, in the order they were sent; ``None``
    #: for one unsigned, or whose signature is not that of the principal it states.
    signed_as: tuple[Identity | None, ...]
    #: Whether any of them reached the seller's storefront, and not its registry alone.
    reached_seller: bool
    exit_code: int
    #: Everything it showed: its output, its errors, and what it logged.
    shown: str


@dataclass(frozen=True)
class ProfileConformanceCase:
    """One plugin's commands, as the cases drive them."""

    plugin: str
    #: Begins a purchase far enough to record one run that can be resumed.
    begin: Callable[[PreparedProfiles], PluginRun]
    #: Resumes the run of the given id, far enough to send its seller an authenticated request.
    resume: Callable[[PreparedProfiles, str], PluginRun]


def assert_fresh_signs_as_selected(case: ProfileConformanceCase, directory: Path) -> None:
    """A fresh run signs as the selected profile, and the next as one selected since."""

    buyer = _Buyer(case, "fresh signs as the selected profile", directory)
    for name in ("selected", "other"):
        buyer.service.select(name)
        profile = buyer.store.profile_named(name)
        run_id, run = buyer.begin()
        buyer.require_signed_as(profile, run)
        buyer.require_recorded_as(profile, run_id)


def assert_recovery_signs_as_recorded(case: ProfileConformanceCase, directory: Path) -> None:
    """A resumed run signs as the profile it recorded, though another is selected since."""

    buyer = _Buyer(case, "recovery signs as the recorded profile", directory)
    recorded = buyer.store.profile_named("selected")
    run_id, _ = buyer.begin()
    buyer.service.select("other")
    buyer.require_recovered_as(recorded, run_id)


def assert_recovery_signs_as_retained(case: ProfileConformanceCase, directory: Path) -> None:
    """A resumed run signs as the principal it recorded, though its profile has rotated since."""

    buyer = _Buyer(case, "recovery signs as the retained principal", directory)
    recorded = buyer.store.profile_named("selected")
    run_id, _ = buyer.begin()
    buyer.service.rotate(
        "selected",
        replacement_reference=buyer.credential("replacement", _REPLACEMENT_SEED),
        generate=False,
        overlap_seconds=3600,
    )
    buyer.require_recovered_as(recorded, run_id)


def assert_missing_profile_refused(case: ProfileConformanceCase, directory: Path) -> None:
    """With no profile to act as, a fresh run and a resumed one send nothing."""

    buyer = _Buyer(case, "a missing profile is refused", directory)
    run_id, _ = buyer.begin()
    buyer.replace_store(buyer.profile("other", _OTHER_SEED))
    buyer.require_refused(buyer.resume(run_id), "a resumed run")
    buyer.replace_store()
    runs = buyer.runs()
    buyer.require_refused(case.begin(buyer.prepared), "a fresh run")
    buyer.require(buyer.runs() == runs, "a fresh run recorded a run it had no profile for")


def assert_mismatched_profile_refused(case: ProfileConformanceCase, directory: Path) -> None:
    """A recorded profile that now holds another principal is refused, sending nothing."""

    buyer = _Buyer(case, "a mismatched profile is refused", directory)
    run_id, _ = buyer.begin()
    recorded = buyer.store.profile_named("selected").profile_id
    buyer.replace_store(buyer.profile("selected", _OTHER_SEED).model_copy(update={"profile_id": recorded}))
    buyer.require_refused(buyer.resume(run_id), "a resumed run")


def assert_credential_absent(case: ProfileConformanceCase, directory: Path) -> None:
    """The credential appears in nothing a run, a resumed run, or a refusal leaves."""

    buyer = _Buyer(case, "the credential is written nowhere", directory)
    run_id, fresh = buyer.begin()
    resumed = buyer.resume(run_id)
    # A credential file holding another key than its profile's: the refusal has a
    # secret in hand, where an error is likeliest to show it.
    buyer.keep_credential("selected", _OTHER_SEED)
    refused = buyer.resume(run_id)
    buyer.require_refused(refused, "a run resumed on another key")
    texts = []
    for what, run in (("a fresh run", fresh), ("a resumed run", resumed), ("a refusal", refused)):
        # Every command shows something, so nothing shown is output not captured.
        buyer.require(bool(run.shown.strip()), f"{what} showed nothing to read for the credential")
        texts.append((f"what {what} showed", run.shown.encode()))
    texts += [(str(path), path.read_bytes()) for path in buyer.kept()]
    for seed in (_SELECTED_SEED, _OTHER_SEED):
        for where, text in texts:
            buyer.require(not _holds(text, seed), f"the credential is in {where}")


class _Buyer:
    """One case's buyer: two profiles, ``selected`` selected, each on a credential file."""

    def __init__(self, case: ProfileConformanceCase, name: str, directory: Path) -> None:
        self._case = case
        self._name = name
        self._directory = directory.absolute()
        self._credentials = self._directory / "credentials"
        self._credentials.mkdir(mode=0o700)
        home = self._directory / "home"
        home.mkdir()
        environ = {
            PROFILE_STORE_ENV: str(self._directory / "profiles.json"),
            "HOME": str(home),
            **{f"XDG_{kind}_HOME": str(home / kind.lower()) for kind in ("STATE", "DATA", "CACHE", "CONFIG")},
        }
        self.prepared = PreparedProfiles(
            profile_store=Path(environ[PROFILE_STORE_ENV]), run_logs=runs_dir(environ), environ=environ,
        )
        self._repository = ProfileRepository(self.prepared.profile_store)
        self.service = BuyerProfileService(self._repository, environ=environ)
        self.replace_store(self.profile("selected", _SELECTED_SEED), self.profile("other", _OTHER_SEED))

    @property
    def store(self) -> ProfileStore:
        return self._repository.load()

    def keep_credential(self, name: str, seed: bytes) -> Path:
        path = self._credentials / f"{name}.ed25519"
        path.touch(mode=0o600)
        path.write_text(base64.urlsafe_b64encode(seed).rstrip(b"=").decode("ascii"))
        return path

    def credential(self, name: str, seed: bytes) -> CredentialReference:
        return CredentialReference(
            provider=CredentialProviderKind.SECRET_FILE, locator=str(self.keep_credential(name, seed)),
        )

    def profile(self, name: str, seed: bytes) -> BuyerProfile:
        return new_profile(
            name=name,
            principal=Ed25519Signer(seed).identity,
            credential_reference=self.credential(name, seed),
        )

    def replace_store(self, *profiles: BuyerProfile) -> None:
        """Hold exactly ``profiles``, the first selected, whatever runs still name."""

        store = ProfileStore.empty()
        for profile in profiles:
            store = add_profile(store, profile, select=not store.profiles)
        revision = self._repository.load().revision
        self._repository.replace(store.model_copy(update={"revision": revision + 1}), expected_revision=revision)

    def runs(self) -> set[str]:
        return {path.stem for path in self.prepared.run_logs.glob("*.jsonl")}

    def kept(self) -> list[Path]:
        """Every file the case's buyer holds but the credential files themselves."""

        return sorted(
            path for path in self._directory.rglob("*")
            if path.is_file() and not path.is_relative_to(self._credentials)
        )

    def begin(self) -> tuple[str, PluginRun]:
        before = self.runs()
        run = self._case.begin(self.prepared)
        recorded = self.runs() - before
        self.require(
            len(recorded) == 1,
            f"a fresh run recorded {len(recorded)} runs, not one: {_outcome(run)}",
        )
        return recorded.pop(), run

    def resume(self, run_id: str) -> PluginRun:
        return self._case.resume(self.prepared, run_id)

    def require(self, holds: bool, otherwise: str) -> None:
        if not holds:
            raise AssertionError(f"{self._case.plugin}: {self._name}: {otherwise}")

    def require_recovered_as(self, profile: BuyerProfile, run_id: str) -> None:
        """Resuming ``run_id`` reaches its seller, signing as ``profile`` as it stood then.

        A run the resume goes on in is recorded under that principal too, or resuming
        that one would sign as another.
        """

        before = self.runs()
        resumed = self.resume(run_id)
        self.require_signed_as(profile, resumed)
        for continued in sorted(self.runs() - before):
            self.require_recorded_as(profile, continued)
        # Last, so that failing it alone says every request was signed as it should be.
        self.require(resumed.reached_seller, f"no request reached the seller: {_outcome(resumed)}")

    def require_signed_as(self, profile: BuyerProfile, run: PluginRun) -> None:
        expected = profile.primary_principal
        self.require(bool(run.signed_as), f"no request was sent: {_outcome(run)}")
        self.require(
            set(run.signed_as) == {expected},
            f"requests were signed as {_signers(run)}, not {principal_text(expected)} alone",
        )

    def require_recorded_as(self, profile: BuyerProfile, run_id: str) -> None:
        recorded = read_run_identity(run_id, directory=self.prepared.run_logs)
        self.require(
            (recorded.profile_id, recorded.principal) == (profile.profile_id, profile.primary_principal),
            f"run {run_id} recorded {principal_text(recorded.principal)}, "
            f"not the {profile.name} profile's {principal_text(profile.primary_principal)}",
        )

    def require_refused(self, run: PluginRun, what: str) -> None:
        self.require(
            not run.signed_as, f"{what} sent a request signed as {_signers(run)}",
        )
        self.require(run.exit_code != 0, f"{what} ended as though it had succeeded")


def _outcome(run: PluginRun) -> str:
    return f"exit {run.exit_code}, {run.shown}"


def _signers(run: PluginRun) -> str:
    return ", ".join(sorted({"nobody" if signer is None else principal_text(signer) for signer in run.signed_as}))


def _holds(text: bytes, seed: bytes) -> bool:
    """Whether ``text`` has ``seed``, as itself or as a Python literal, hex or base64.

    Only letters, digits and base64's own signs are compared, so a spelling still
    counts where a terminal wrapped it, a table ruled it, or JSON escaped it.
    """

    spellings = (
        repr(seed)[2:-1].encode(),
        seed.hex().encode(),
        seed.hex().upper().encode(),
        base64.b64encode(seed).rstrip(b"="),
        base64.urlsafe_b64encode(seed).rstrip(b"="),
    )
    return seed in text or any(_run_together(spelling) in _run_together(text) for spelling in spellings)


def _run_together(text: bytes) -> bytes:
    return re.sub(rb"[^0-9A-Za-z+/_-]", b"", text)
