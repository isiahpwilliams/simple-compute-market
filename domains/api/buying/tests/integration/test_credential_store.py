"""The file credential store, its per-run lock, and the run log that never records a delivered secret.

Each case runs the store and the run log on the buyer's state directory, a
temporary one per test.
"""

from __future__ import annotations

import io
import json
import os
import select
import stat
import subprocess
import sys
import threading
import uuid
from unittest.mock import MagicMock

import pytest
from core_buyer.run_log import RunLog, RunLogError
from market_identity import Eip191Signer
from rich.console import Console

from arkhai_api_buying.common import waiting_for_run
from arkhai_api_buying.credentials import (
    CredentialStoreError,
    DeliveryRunLog,
    FileCredentialStore,
    SettlementReads,
    end_run,
    record_delivery,
)

# Deterministic development key; never use it on a public network.
_SIGNER = Eip191Signer(bytes.fromhex("11" * 32))
_CREDENTIALS = {"key_id": "ak_1", "secret": "sk_canary", "base_url": "http://api", "balance": 3}


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return tmp_path / "arkhai" / "buy-credentials"


def test_a_saved_credential_is_private_and_loads_by_reference(state):
    store = FileCredentialStore()

    reference = store.save("run-1", _CREDENTIALS)

    assert reference == "file:run-1"
    assert stat.S_IMODE(state.stat().st_mode) == 0o700
    path = state / "run-1.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert store.load(reference) == _CREDENTIALS
    assert [p.name for p in state.iterdir()] == ["run-1.json"]


def test_a_second_save_replaces_the_record(state):
    store = FileCredentialStore()
    store.save("run-1", _CREDENTIALS)
    store.save("run-1", {**_CREDENTIALS, "balance": 1})

    assert store.load("file:run-1")["balance"] == 1


def test_a_loose_directory_is_tightened(state):
    state.mkdir(parents=True, mode=0o755)
    os.chmod(state, 0o755)

    FileCredentialStore().save("run-1", _CREDENTIALS)

    assert stat.S_IMODE(state.stat().st_mode) == 0o700


def test_a_symlinked_directory_is_refused(state, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    state.parent.mkdir(parents=True)
    state.symlink_to(elsewhere)

    with pytest.raises(CredentialStoreError, match="symbolic link"):
        FileCredentialStore().save("run-1", _CREDENTIALS)
    assert list(elsewhere.iterdir()) == []


def test_a_symlinked_file_is_refused_on_write_and_read(state, tmp_path):
    target = tmp_path / "target.json"
    target.write_text(json.dumps({"credentials": _CREDENTIALS}))
    state.mkdir(parents=True)
    (state / "run-1.json").symlink_to(target)
    store = FileCredentialStore()

    with pytest.raises(CredentialStoreError, match="symbolic link"):
        store.save("run-1", _CREDENTIALS)
    with pytest.raises(CredentialStoreError, match="cannot be opened safely"):
        store.load("file:run-1")


@pytest.mark.parametrize("run_id", ["../escape", ".hidden", "a/b", ""])
def test_a_run_id_that_is_not_a_file_name_is_refused(state, run_id):
    with pytest.raises(CredentialStoreError, match="plain file name"):
        FileCredentialStore().save(run_id, _CREDENTIALS)


def test_a_missing_record_loads_as_none_and_a_foreign_scheme_is_refused(state):
    store = FileCredentialStore()

    assert store.load("file:run-1") is None
    with pytest.raises(CredentialStoreError, match="not held by the file store"):
        store.load("keyring:run-1")


def test_the_delivery_run_log_never_writes_the_secret(state):
    log = DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity))

    log.event("settle_status", attempt=1, body={"status": "ready", "tenant_credentials": dict(_CREDENTIALS)})
    log.end("ready")

    text = log.path.read_text()
    assert "sk_canary" not in text
    assert '"key_id":"ak_1"' in text


def test_a_failed_replace_keeps_the_old_record_and_leaves_no_temporary(state):
    store = FileCredentialStore()
    store.save("run-1", _CREDENTIALS)

    with pytest.raises(OSError):
        FileCredentialStore(replace=MagicMock(side_effect=OSError("disk full"))).save(
            "run-1", {**_CREDENTIALS, "balance": 0}
        )

    assert store.load("file:run-1") == _CREDENTIALS
    assert [p.name for p in state.iterdir()] == ["run-1.json"]


@pytest.mark.parametrize("content", ["{not json", "{}", '{"credentials": 3}'])
def test_an_unreadable_record_is_refused_without_its_content(state, content):
    state.mkdir(parents=True)
    (state / "run-1.json").write_text(content)

    with pytest.raises(CredentialStoreError, match="unreadable") as refused:
        FileCredentialStore().load("file:run-1")
    assert refused.value.__cause__ is None


def test_a_symlinked_directory_is_refused_on_read(state, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "run-1.json").write_text(json.dumps({"credentials": _CREDENTIALS}))
    state.parent.mkdir(parents=True)
    state.symlink_to(elsewhere)

    with pytest.raises(CredentialStoreError, match="symbolic link"):
        FileCredentialStore().load("file:run-1")


def test_missing_directories_are_created_private(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    FileCredentialStore().save("run-1", _CREDENTIALS)

    for directory in (tmp_path / "state", tmp_path / "state" / "arkhai", tmp_path / "state" / "arkhai" / "buy-credentials"):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700


def test_a_directory_others_can_write_is_refused(tmp_path, monkeypatch):
    shared = tmp_path / "shared"
    shared.mkdir()
    os.chmod(shared, 0o777)
    monkeypatch.setenv("XDG_STATE_HOME", str(shared / "state"))

    with pytest.raises(CredentialStoreError, match="writable by another user"):
        FileCredentialStore().save("run-1", _CREDENTIALS)


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604])
def test_a_record_others_can_read_is_refused(state, mode):
    store = FileCredentialStore()
    store.save("run-1", _CREDENTIALS)
    os.chmod(state / "run-1.json", mode)

    with pytest.raises(CredentialStoreError, match="not private"):
        store.load("file:run-1")


def test_the_store_names_where_a_reference_lives(state):
    store = FileCredentialStore()
    assert store.reference("run-1") == "file:run-1"
    assert store.location("file:run-1") == str(state / "run-1.json")


def test_the_delivery_run_log_redacts_secrets_inside_strings(state):
    log = DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity))

    log.event("settle_status", body={"tenant_credentials": dict(_CREDENTIALS)})
    log.event("settlement_failed", error="seller said sk_canary was already issued")
    log.event("settle_submit_failed", error='{"secret": "sk_other"}')

    text = log.path.read_text()
    assert "sk_canary" not in text and "sk_other" not in text


def _unwritable(log: DeliveryRunLog) -> DeliveryRunLog:
    """``log`` whose path is a directory, which no user's append can open."""
    log.path.unlink()
    log.path.mkdir()
    return log


def test_a_body_carrying_the_key_does_not_stop_the_flow_when_the_log_refuses_it(state):
    log = _unwritable(DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity)))

    log.event("settle_status", body={"tenant_credentials": dict(_CREDENTIALS)})
    log.event("settle_submitted", body={"status": "queued"})

    assert log.failed


def test_a_log_that_refused_an_append_writes_nothing_more(state):
    log = _unwritable(DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity)))

    with pytest.raises(OSError):
        log.event("settle_submitted", body={"status": "queued"})
    log.path.rmdir()
    log.path.write_text("")
    with pytest.raises(RunLogError, match="refused an earlier append"):
        log.event("settle_status", body={"status": "provisioning"})
    assert log.path.read_text() == ""


def test_a_delivery_after_a_refused_append_is_reported_unrecorded(state):
    log = _unwritable(DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity)))
    log.event("settle_status", body={"tenant_credentials": dict(_CREDENTIALS)})

    delivery = record_delivery(log, dict(_CREDENTIALS), FileCredentialStore())

    assert delivery.unrecorded and delivery.reference == f"file:{log.run_id}"


def test_a_group_writable_arkhai_directory_is_refused(state):
    state.parent.mkdir(parents=True)
    os.chmod(state.parent, 0o775)

    with pytest.raises(CredentialStoreError, match="writable by another user"):
        FileCredentialStore().save("run-1", _CREDENTIALS)
    assert stat.S_IMODE(state.parent.stat().st_mode) == 0o775


def test_a_save_sweeps_temporaries_an_interrupted_save_left(state):
    store = FileCredentialStore()
    store.save("run-1", _CREDENTIALS)
    (state / ".run-1.json.abcdef.tmp").write_text("{}")

    store.save("run-1", _CREDENTIALS)

    assert sorted(p.name for p in state.iterdir()) == ["run-1.json"]


def test_a_failed_directory_sync_after_the_rename_still_counts_as_saved(state):
    def fsync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError("fsync failed")
        os.fsync(fd)

    assert FileCredentialStore(fsync=MagicMock(side_effect=fsync)).save("run-1", _CREDENTIALS) == "file:run-1"
    assert FileCredentialStore().load("file:run-1") == _CREDENTIALS


def test_a_directory_that_cannot_be_opened_is_a_store_refusal(state):
    FileCredentialStore().save("run-1", _CREDENTIALS)

    def refuse(path, flags, *args, **kwargs):
        if path == "buy-credentials":
            raise PermissionError(13, "Permission denied")
        return os.open(path, flags, *args, **kwargs)

    with pytest.raises(CredentialStoreError, match="cannot be opened"):
        FileCredentialStore(open=MagicMock(side_effect=refuse)).load("file:run-1")


def test_concurrent_saves_of_one_run_never_remove_each_others_temporary(state):
    paused, resume = threading.Event(), threading.Event()
    errors = []

    def replace(src, dst, **kwargs):
        if threading.current_thread().name == "second":
            paused.set()
            resume.wait(5)
        return os.replace(src, dst, **kwargs)

    store = FileCredentialStore(replace=MagicMock(side_effect=replace))
    store.save("same-run", _CREDENTIALS)

    def save(secret):
        try:
            store.save("same-run", {**_CREDENTIALS, "secret": secret})
        except Exception as exc:
            errors.append((threading.current_thread().name, type(exc).__name__))

    second = threading.Thread(target=save, args=("B",), name="second")
    first = threading.Thread(target=save, args=("A",), name="first")
    second.start()
    assert paused.wait(5)
    first.start()
    first.join(0.5)
    resume.set()
    second.join(5)
    first.join(5)

    assert errors == []
    assert store.load("file:same-run")["secret"] in {"A", "B"}
    assert sorted(p.name for p in state.iterdir()) == ["same-run.json"]


# Holds the run's lock in a process of its own until a line arrives on its input.
_HOLDER = """
import sys
from arkhai_api_buying.credentials import FileCredentialStore

with FileCredentialStore().lock(sys.argv[1], waiting=lambda: None):
    print("held", flush=True)
    sys.stdin.readline()
"""


class _Contended(Exception):
    """Raised by a ``waiting`` callback, so a lock found held is reported without blocking on it."""


def _contended() -> None:
    raise _Contended


def _never() -> None:
    raise AssertionError("the lock was held by another holder")


def test_a_second_holder_in_another_process_waits_until_the_first_releases_and_says_so_once(state):
    holder = subprocess.Popen(
        [sys.executable, "-c", _HOLDER, "run-1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert select.select([holder.stdout], [], [], 5)[0], "the holder never took the lock"
        assert holder.stdout.readline() == "held\n"
        output = io.StringIO()
        say = waiting_for_run(Console(file=output, width=200), "run-1")
        waited, acquired = threading.Event(), threading.Event()

        def waiting() -> None:
            say()
            waited.set()

        def second() -> None:
            with FileCredentialStore().lock("run-1", waiting=waiting):
                acquired.set()

        thread = threading.Thread(target=second)
        thread.start()
        assert waited.wait(5)
        assert not acquired.is_set()
        holder.stdin.write("\n")
        holder.stdin.flush()
        assert acquired.wait(5)
        thread.join(5)
        assert output.getvalue().count("Waiting for another command reading run run-1") == 1
    finally:
        holder.kill()
        holder.wait(5)


def test_the_lock_file_is_created_private_beside_the_record(state):
    with FileCredentialStore().lock("run-1", waiting=_never):
        assert stat.S_IMODE((state / "run-1.lock").stat().st_mode) == 0o600
    assert stat.S_IMODE(state.stat().st_mode) == 0o700


def test_a_lock_file_that_is_a_symbolic_link_is_refused(state, tmp_path):
    target = tmp_path / "elsewhere.lock"
    state.mkdir(parents=True)
    (state / "run-1.lock").symlink_to(target)

    with pytest.raises(CredentialStoreError, match="symbolic link"):
        with FileCredentialStore().lock("run-1", waiting=_never):
            pass
    assert not target.exists()


def test_a_lock_file_that_is_not_a_regular_file_is_refused(state):
    state.mkdir(parents=True)
    os.mkfifo(state / "run-1.lock", 0o600)

    with pytest.raises(CredentialStoreError, match="not a file of this user's"):
        with FileCredentialStore().lock("run-1", waiting=_never):
            pass


def test_a_commands_reads_take_the_runs_lock_once_and_release_it_when_closed(state):
    store = FileCredentialStore()

    with SettlementReads(store, "run-1", waiting=_never) as reads:
        reads.hold()
        reads.hold()
        with pytest.raises(_Contended):
            with store.lock("run-1", waiting=_contended):
                pass

    with store.lock("run-1", waiting=_never):
        pass


def _delivery_log() -> DeliveryRunLog:
    return DeliveryRunLog.of(RunLog.start(profile_id=uuid.uuid4(), principal=_SIGNER.identity))


def _events(log: DeliveryRunLog) -> list[dict]:
    return [json.loads(line) for line in log.path.read_text().splitlines()]


def test_a_read_whose_secret_replaces_a_different_stored_secret_is_marked_replaced(state):
    store = FileCredentialStore()
    log = _delivery_log()
    store.save(log.run_id, _CREDENTIALS)

    again = record_delivery(log, dict(_CREDENTIALS), store)
    rotated = record_delivery(log, {**_CREDENTIALS, "secret": "sk_rotated"}, store)

    assert not again.replaced
    assert rotated.replaced and rotated.reference == f"file:{log.run_id}"
    assert store.load(rotated.reference)["secret"] == "sk_rotated"


def test_a_new_key_read_without_a_secret_keeps_the_stored_copy_and_records_no_reference(state):
    store = FileCredentialStore()
    log = _delivery_log()
    store.save(log.run_id, _CREDENTIALS)
    record = state / f"{log.run_id}.json"
    before = record.read_bytes()

    delivery = record_delivery(log, {"key_id": "ak_1", "base_url": "http://api", "balance": 3}, store)

    assert delivery.stored and not delivery.replaced
    assert delivery.reference is None and delivery.location == str(record)
    assert record.read_bytes() == before
    delivered = [event for event in _events(log) if event["event"] == "credentials_delivered"]
    assert len(delivered) == 1
    assert delivered[0]["key_id"] == "ak_1" and "delivery_ref" not in delivered[0]


def test_a_top_up_carries_no_secret_and_is_neither_stored_nor_replaced(state):
    log = _delivery_log()

    delivery = record_delivery(log, {"key_id": "ak_existing", "balance": 9}, FileCredentialStore())

    assert not (delivery.stored or delivery.replaced) and delivery.location is None
    assert not state.exists() or not any(state.iterdir())


def test_a_replaced_secret_whose_run_end_the_log_refuses_is_still_reported_replaced(state):
    store = FileCredentialStore()
    log = _delivery_log()
    store.save(log.run_id, _CREDENTIALS)
    delivery = record_delivery(log, {**_CREDENTIALS, "secret": "sk_rotated"}, store)
    _unwritable(log)

    ended = end_run(log, delivery, "ready")

    assert ended.unrecorded and ended.replaced and ended.reference == delivery.reference
