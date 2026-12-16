"""The profile cases pass on a buyer that behaves, and each fails on a buyer wrong in its one way."""

from __future__ import annotations

import base64
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from core_buyer.buyer_config import BuyerProfileResolver, ResolvedBuyerIdentity
from core_buyer.profile_conformance import (
    PluginRun,
    PreparedProfiles,
    ProfileConformanceCase,
    assert_credential_absent,
    assert_fresh_signs_as_selected,
    assert_mismatched_profile_refused,
    assert_missing_profile_refused,
    assert_recovery_signs_as_recorded,
    assert_recovery_signs_as_retained,
)
from core_buyer.profile_service import BuyerProfileService
from core_buyer.run_log import RunLog, read_run_identity
from market_identity import Identity

FRESH = (assert_fresh_signs_as_selected, "fresh signs as the selected profile")
RECOVERY = (assert_recovery_signs_as_recorded, "recovery signs as the recorded profile")
RETAINED = (assert_recovery_signs_as_retained, "recovery signs as the retained principal")
MISSING = (assert_missing_profile_refused, "a missing profile is refused")
MISMATCHED = (assert_mismatched_profile_refused, "a mismatched profile is refused")
CREDENTIAL = (assert_credential_absent, "the credential is written nowhere")


@dataclass
class Buyer:
    """A buyer command reduced to whom it acts as, what it keeps, and how it refuses."""

    service: BuyerProfileService

    def fresh(self) -> ResolvedBuyerIdentity:
        return BuyerProfileResolver(self.service).fresh()

    def recovered(self, run_id: str) -> ResolvedBuyerIdentity:
        return BuyerProfileResolver(self.service).recovery(run_id)

    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        return repr(identity)

    def noted(self, identity: ResolvedBuyerIdentity) -> str:
        return repr(identity)

    def recorded_as(self, identity: ResolvedBuyerIdentity) -> tuple[object, Identity]:
        return identity.profile_id, identity.principal

    def refused(self, exc: Exception) -> PluginRun:
        return PluginRun(signed_as=(), reached_seller=False, exit_code=2, shown=str(exc))

    def _acting(self, resolve: Callable[[], ResolvedBuyerIdentity]) -> PluginRun:
        try:
            identity = resolve()
        except Exception as exc:  # a command reports every refusal alike
            return self.refused(exc)
        profile_id, principal = self.recorded_as(identity)
        RunLog.start(profile_id=profile_id, principal=principal).event("noted", text=self.noted(identity))
        return PluginRun(
            signed_as=(identity.signer.identity,), reached_seller=True, exit_code=0, shown=self.printed(identity),
        )

    def begin(self) -> PluginRun:
        return self._acting(self.fresh)

    def resume(self, run_id: str) -> PluginRun:
        return self._acting(lambda: self.recovered(run_id))


def _seed(identity: ResolvedBuyerIdentity, buyer: Buyer) -> str:
    """The text of the credential ``identity`` signs with."""

    profile = buyer.service.repository.load().profile(identity.profile_id)
    entry = profile.history_entry(identity.principal)
    return Path(entry.credential_reference.locator).read_text()


def _key(identity: ResolvedBuyerIdentity, buyer: Buyer) -> bytes:
    return base64.urlsafe_b64decode(_seed(identity, buyer) + "=")


class ActsAsTheFirstProfileItResolved(Buyer):
    first: ResolvedBuyerIdentity | None = None

    def fresh(self) -> ResolvedBuyerIdentity:
        self.first = self.first or super().fresh()
        return self.first


class RecordsAnotherPrincipal(Buyer):
    def recorded_as(self, identity: ResolvedBuyerIdentity) -> tuple[object, Identity]:
        other = self.service.repository.load().profile_named("other")
        return other.profile_id, other.primary_principal


class ResumesAsTheSelectedProfile(Buyer):
    def recovered(self, run_id: str) -> ResolvedBuyerIdentity:
        return self.fresh()


class RecordsAResumeAsTheSelectedProfile(Buyer):
    def recorded_as(self, identity: ResolvedBuyerIdentity) -> tuple[object, Identity]:
        selected = self.service.repository.load().selected()
        return selected.profile_id, selected.primary_principal


class SendsBeforeItRefuses(Buyer):
    """Refuses, once it has sent a request it had no valid signature for."""

    def refused(self, exc: Exception) -> PluginRun:
        return replace(super().refused(exc), signed_as=(None,))


class SignsAnywayWithNoProfile(Buyer):
    last: ResolvedBuyerIdentity | None = None

    def fresh(self) -> ResolvedBuyerIdentity:
        try:
            self.last = super().fresh()
        except Exception:
            assert self.last is not None
        return self.last


class RefusesAsThoughItSucceeded(Buyer):
    def refused(self, exc: Exception) -> PluginRun:
        return PluginRun(signed_as=(), reached_seller=False, exit_code=0, shown=str(exc))


class ResumesAsWhomeverTheProfileHoldsNow(Buyer):
    def recovered(self, run_id: str) -> ResolvedBuyerIdentity:
        recorded = read_run_identity(run_id, directory=self.service.run_logs_directory)
        now = self.service.repository.load().profile(recorded.profile_id).primary_principal
        profile, signer = self.service.resolve_recovery_signer(profile_id=recorded.profile_id, principal=now)
        return ResolvedBuyerIdentity(
            profile_id=profile.profile_id, principal=now, signer=signer, source="recovery",
        )


class RefusesARetainedPrincipal(Buyer):
    def recovered(self, run_id: str) -> ResolvedBuyerIdentity:
        identity = super().recovered(run_id)
        if identity.principal != self.service.repository.load().profile(identity.profile_id).primary_principal:
            raise LookupError("the recorded principal is not the profile's own")
        return identity


class RefusesAResumeBeforeItsSeller(Buyer):
    def resume(self, run_id: str) -> PluginRun:
        return replace(super().resume(run_id), reached_seller=False)


class PrintsItsCredential(Buyer):
    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        return f"signing with {_seed(identity, self)}"


class PrintsItsCredentialInHex(Buyer):
    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        return _key(identity, self).hex()


class RecordsItsCredential(Buyer):
    def noted(self, identity: ResolvedBuyerIdentity) -> str:
        return _seed(identity, self)


class KeepsItsCredentialBesideItsRuns(Buyer):
    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        (self.service.run_logs_directory.parent / "evidence").write_text(_seed(identity, self))
        return super().printed(identity)


class NamesItsCredentialAsItRefuses(Buyer):
    def refused(self, exc: Exception) -> PluginRun:
        held = self.service.repository.load().selected().principal_history[0].credential_reference
        shown = f"{exc}: {Path(held.locator).read_text()}"
        return replace(super().refused(exc), shown=shown)


class WrapsItsCredentialInATable(Buyer):
    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        key = _key(identity, self).hex()
        return f"\u2502 Key  {key[:40]} \u2502\n\u2502      {key[40:]} \u2502"


class ConfiguresItsCredential(Buyer):
    def printed(self, identity: ResolvedBuyerIdentity) -> str:
        Path(os.environ["XDG_CONFIG_HOME"], "buyer.secrets.toml").write_text(_seed(identity, self))
        return super().printed(identity)


class RecordsItsCredentialAsALiteral(Buyer):
    def noted(self, identity: ResolvedBuyerIdentity) -> str:
        return repr(_key(identity, self))


class RefusesInSilence(Buyer):
    def refused(self, exc: Exception) -> PluginRun:
        return replace(super().refused(exc), shown="")


def _case(buyer: type[Buyer], monkeypatch: pytest.MonkeyPatch) -> ProfileConformanceCase:
    made: list[Buyer] = []

    def prepare(prepared: PreparedProfiles) -> Buyer:
        if not made:
            for name, value in prepared.environ.items():
                monkeypatch.setenv(name, value)
            Path(prepared.environ["XDG_CONFIG_HOME"]).mkdir()
            made.append(buyer(BuyerProfileService()))
        return made[0]

    return ProfileConformanceCase(
        plugin="example",
        begin=lambda prepared: prepare(prepared).begin(),
        resume=lambda prepared, run_id: prepare(prepared).resume(run_id),
    )


@pytest.mark.parametrize("check", [FRESH, RECOVERY, RETAINED, MISSING, MISMATCHED, CREDENTIAL], ids=lambda check: check[1])
def test_a_buyer_that_behaves_passes(check, monkeypatch, tmp_path) -> None:
    check[0](_case(Buyer, monkeypatch), tmp_path)


@pytest.mark.parametrize("wrong,check,reason", [
    (ActsAsTheFirstProfileItResolved, FRESH, "requests were signed as"),
    (RecordsAnotherPrincipal, FRESH, "not the selected profile"),
    (ResumesAsTheSelectedProfile, RECOVERY, "requests were signed as"),
    (RecordsAResumeAsTheSelectedProfile, RECOVERY, "not the selected profile"),
    (RefusesAResumeBeforeItsSeller, RECOVERY, "no request reached the seller"),
    (RefusesARetainedPrincipal, RETAINED, "no request was sent"),
    (ResumesAsWhomeverTheProfileHoldsNow, RETAINED, "requests were signed as"),
    (RecordsAResumeAsTheSelectedProfile, RETAINED, "not the selected profile"),
    (RefusesAResumeBeforeItsSeller, RETAINED, "no request reached the seller"),
    (SendsBeforeItRefuses, MISSING, "a resumed run sent a request signed as nobody"),
    (SendsBeforeItRefuses, MISMATCHED, "a resumed run sent a request signed as nobody"),
    (SignsAnywayWithNoProfile, MISSING, "a fresh run sent a request signed as"),
    (RefusesAsThoughItSucceeded, MISSING, "ended as though it had succeeded"),
    (ResumesAsWhomeverTheProfileHoldsNow, MISMATCHED, "a resumed run sent a request signed as"),
    (PrintsItsCredential, CREDENTIAL, "in what a fresh run showed"),
    (PrintsItsCredentialInHex, CREDENTIAL, "in what a fresh run showed"),
    (WrapsItsCredentialInATable, CREDENTIAL, "in what a fresh run showed"),
    (ConfiguresItsCredential, CREDENTIAL, "buyer.secrets.toml"),
    (RecordsItsCredential, CREDENTIAL, ".jsonl"),
    (RecordsItsCredentialAsALiteral, CREDENTIAL, ".jsonl"),
    (KeepsItsCredentialBesideItsRuns, CREDENTIAL, "/evidence"),
    (NamesItsCredentialAsItRefuses, CREDENTIAL, "in what a refusal showed"),
    (RefusesInSilence, CREDENTIAL, "a refusal showed nothing"),
], ids=lambda value: getattr(value, "__name__", None))
def test_a_buyer_wrong_in_one_way_fails_that_case_by_name(wrong, check, reason, monkeypatch, tmp_path) -> None:
    assertion, name = check
    with pytest.raises(AssertionError) as failed:
        assertion(_case(wrong, monkeypatch), tmp_path)
    assert str(failed.value).startswith(f"example: {name}: ")
    assert reason in str(failed.value)
