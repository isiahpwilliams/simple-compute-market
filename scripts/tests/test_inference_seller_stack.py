"""Tests for the script that runs a generated inference seller's stack.

The pin, the order of the stop and the environment are unit tests. A whole run is an
integration test of the script's steps, with Docker, behind its one process
boundary, answered for by a double. What only a real run shows — that the stack
starts, sells, takes a change and stops — is `make test-inference-seller-stack`'s.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import inference_seller_stack as stack


COMMITTED = (stack.INPUTS / "seller.toml").read_text(encoding="utf-8")


# --- the pin ------------------------------------------------------------------------------

PIN = '[registry]\nurl = "http://registry.test"\nauthority = "a-registry"\nprincipals = [{ scheme = "ed25519", identifier = "%s" }]\n'


def test_one_pin_is_accepted_however_each_document_writes_it() -> None:
    created = 'project = "seller-3f9a1c"\n' + PIN % "key"
    committed = (
        '[registry]\nauthority = "a-registry"  # its name\nurl = "http://registry.test"\n'
        '[[registry.principals]]\nidentifier = "key"\nscheme = "ed25519"\n'
    )

    stack.require_same_pin(created, committed)


def test_a_pin_of_another_key_is_refused_naming_both() -> None:
    with pytest.raises(stack.Failed) as refused:
        stack.require_same_pin(PIN % "the-registrys-key", PIN % "the-committed-key")

    assert "the-registrys-key" in str(refused.value) and "the-committed-key" in str(refused.value)


# --- the order of the stop ----------------------------------------------------------------


def _event(service: str, action: str, at: int) -> str:
    """One line of `docker events --format '{{json .}}'`, with the fields an event of a container has."""
    return json.dumps({
        "Type": "container", "Action": action, "scope": "local", "time": at // 10**9, "timeNano": at,
        "Actor": {"ID": "0" * 64, "Attributes": {"com.docker.compose.service": service, "signal": "15"}},
    })


IN_ORDER = [
    _event("inference-storefront", "kill", 1_000),
    _event("inference-meter", "kill", 1_100),
    _event("inference-storefront", "die", 1_200),
    _event("inference-meter", "die", 2_000),
    _event("inference-service", "kill", 2_001),
    _event("inference-service", "die", 3_000),
]


def test_a_meter_that_exited_first_is_in_order() -> None:
    assert stack.stop_order(IN_ORDER) == stack.Stop(meter_exited=2_000, authority_told=2_001)


@pytest.mark.parametrize("told_at", [1_100, 1_999, 2_000])
def test_an_authority_told_before_the_meter_exited_is_refused_with_both_times(told_at: int) -> None:
    """The meter was told first in each, so being told first is not enough."""
    events = [*IN_ORDER[:4], _event("inference-service", "kill", told_at), IN_ORDER[5]]

    with pytest.raises(stack.Failed) as refused:
        stack.stop_order(events)

    assert stack.shown(told_at) in str(refused.value) and stack.shown(2_000) in str(refused.value)


@pytest.mark.parametrize(("unrecorded", "named"), [(3, "the meter's exit"), (4, "the authority's signal")])
def test_an_order_docker_did_not_record_is_not_taken_for_a_good_one(unrecorded: int, named: str) -> None:
    with pytest.raises(stack.Failed, match=named):
        stack.stop_order(event for index, event in enumerate(IN_ORDER) if index != unrecorded)


def test_a_limit_is_stated_in_base_units_for_each_model() -> None:
    document = (
        '[alkahest]\ndecimals = 6\n[[models]]\nserved_model_name = "one"\nsales_limit = "5"\n'
        '[[models]]\nserved_model_name = "two"\nsales_limit = "70"\n'
    )

    assert stack.stated_limits(document) == {"one": 5_000_000, "two": 70_000_000}


def test_a_time_is_shown_to_the_nanosecond() -> None:
    assert stack.shown(1_700_000_000_000_000_007) == "2023-11-14T22:13:20.000000007Z"


# --- a run --------------------------------------------------------------------------------


class Docker:
    """Answers each command as a Docker that does what it is asked, but for one it is told to refuse.

    ``init`` writes the directory the command would, its pin the committed document's.
    Each ``up`` replaces the authority's container, unless ``replaces`` is false, and the
    authority holds the limits ``held``, or those of the document in place. Each reading of
    Docker's clock is a second after the last.
    """

    def __init__(
        self, work: Path, *, refuse: str = "", events: list[str] = IN_ORDER, failed_checks: int = 0,
        replaces: bool = True, held: dict[str, int] | None = None,
    ) -> None:
        self.commands: list[str] = []
        self._work = work
        self._refuse = refuse
        self._events = events
        self._failed_checks = failed_checks
        self._replaces = replaces
        self._held = held
        self._authority = 0
        self.times: list[str] = []

    def __call__(self, command: list[str], **options) -> subprocess.CompletedProcess:
        line = " ".join(command)
        self.commands.append(line)
        if self._refuse and self._refuse in line:
            return subprocess.CompletedProcess(command, 1, "", "refused by the double")
        said = ""
        if " init " in line:
            (self._work / "seller/secrets").mkdir(parents=True)
            (self._work / "seller/seller.toml").write_text(COMMITTED, encoding="utf-8")
        elif " check " in line and self._failed_checks:
            self._failed_checks -= 1
            return subprocess.CompletedProcess(command, 1, "", "nothing is listed yet")
        elif command[:3] == ["docker", "compose", "up"]:
            self._authority += self._replaces
        elif command[:3] == ["docker", "compose", "ps"]:
            said = f"container-{self._authority}\n"
        elif command[:3] == ["docker", "compose", "exec"]:
            document = (self._work / "seller/seller.toml").read_text(encoding="utf-8")
            said = "a line the service logs\n" + json.dumps(self._held or stack.stated_limits(document)) + "\n"
        elif command[:2] == ["docker", "info"]:
            self.times.append(f"2023-11-14T22:13:{20 + len(self.times)}.000000007Z")
            said = self.times[-1] + "\n"
        elif command[:2] == ["docker", "events"]:
            said = "\n".join(self._events)
        elif " logs " in line:
            said = "what the services said"
        return subprocess.CompletedProcess(command, 0, said, "")

    def index(self, part: str) -> int:
        """Where the last command holding ``part`` came."""
        return max(index for index, command in enumerate(self.commands) if part in command)


class Clock:
    """A clock only the script's own waits move."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _proof(docker: Docker, work: Path) -> stack.Proof:
    clock = Clock()
    return stack.Proof(work, run=docker, clock=clock, sleep=clock.sleep)


def _assert_removed(docker: Docker, since: int) -> None:
    """The tool's container, then the seller's project, then the market's, whose network both are on."""
    after = [command for command in docker.commands[since:] if " rm " in command or " down " in command]
    assert [command.split(" down ")[0] for command in after[-3:]] == [
        "docker rm --force inference-seller-tool",
        "docker compose -p inference-seller-stack",
        "docker compose -p inference-seller-market",
    ]
    assert all("--volumes" in command for command in after[-2:])


def test_a_run_waits_for_the_listings_and_puts_the_committed_inputs_in_place(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work, failed_checks=3)

    assert _proof(docker, work).prove() == []

    # Four until the stack first sells, and one once the change is applied.
    assert sum(" check " in command for command in docker.commands) == 5
    for name, place in (stack.PLACES | {stack.CHANGED: "seller.toml"}).items():
        if name != "seller.toml":
            assert (work / "seller" / place).read_bytes() == (stack.INPUTS / name).read_bytes()
    assert docker.index(" render") < docker.index("compose up") < docker.index("compose stop")
    _assert_removed(docker, docker.index("docker events"))
    assert not (work / "logs").exists()


def test_a_change_is_rendered_and_brought_up_once_the_stack_sells(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work)

    assert _proof(docker, work).prove() == []

    steps = [
        next(part for part in (" render", "compose up", " check ") if part in command)
        for command in docker.commands
        if any(part in command for part in (" render", "compose up", " check "))
    ]
    # The market's own `up` names its project, so only the seller's are here.
    assert steps == [" render", "compose up", " check "] * 2


@pytest.mark.parametrize(("docker_options", "reason"), [
    ({"replaces": False}, "the authority's container was not replaced"),
    ({"held": {"stub-instruct": 5000 * 10**18}}, "the authority holds the sales limits"),
])
def test_a_change_that_did_not_reach_the_authority_fails_the_run(tmp_path, docker_options, reason: str) -> None:
    work = tmp_path / "work"

    (problem,) = _proof(Docker(work, **docker_options), work).prove()

    assert problem.startswith(f"apply a changed sales limit: {reason}")


def test_each_steps_events_are_read_between_two_readings_of_dockers_own_clock(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work)

    assert _proof(docker, work).prove() == []

    events = [command for command in docker.commands if command.startswith("docker events")]
    reads = [index for index, command in enumerate(docker.commands) if command.startswith("docker info")]
    for step, acts in enumerate(("docker compose up", "docker compose stop")):
        before, after = docker.times[2 * step:2 * step + 2]
        assert f"--since {before} --until {after} " in events[step]
        assert reads[2 * step] < docker.index(acts) < reads[2 * step + 1]
    assert (len(events), len(reads)) == (2, 4)


def test_a_run_starts_nothing_over_what_it_cannot_remove(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work, refuse="inference-seller-market down")

    first, last = _proof(docker, work).prove()

    assert first == "remove what an interrupted run left: refused by the double"
    assert last == "remove both stacks: refused by the double"
    assert not any(" up " in command for command in docker.commands)


@pytest.mark.parametrize(("refuse", "step"), [
    ("compose.inference-seller.yml", "start the development market"),
    ("uv tool install", "install the tool"),
    (" init ", "create the seller"),
    (" render", "render the stack"),
    ("docker compose up", "start the seller's stack"),
    (" check ", "wait until the stack sells"),
    ("docker compose exec", "apply a changed sales limit"),
    ("docker compose stop", "stop the stack in order"),
])
def test_a_failed_step_is_named_keeps_the_logs_and_leaves_nothing_running(tmp_path, refuse: str, step: str) -> None:
    work = tmp_path / "work"
    docker = Docker(work, refuse=refuse)

    (problem,) = _proof(docker, work).prove()

    assert problem.startswith(f"{step}: ")
    for project in ("inference-seller-market", "inference-seller-stack"):
        assert (work / f"logs/{project}.log").read_text(encoding="utf-8") == "what the services said"
    _assert_removed(docker, docker.index(refuse))
    assert docker.index(" logs ") < docker.index(" down ")


def test_an_authority_replaced_out_of_order_fails_the_run(tmp_path) -> None:
    work = tmp_path / "work"
    events = [*IN_ORDER[:4], _event("inference-service", "kill", 1_100)]

    (problem,) = _proof(Docker(work, events=events), work).prove()

    assert problem.startswith("apply a changed sales limit: the authority was told to stop at ")


def test_a_stack_stopped_out_of_order_fails_the_run(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work)

    def stopped_together(command: list[str], **options) -> subprocess.CompletedProcess:
        result = docker(command, **options)
        if command[:2] == ["docker", "events"] and any("compose stop" in line for line in docker.commands):
            result.stdout = "\n".join([*IN_ORDER[:4], _event("inference-service", "kill", 1_100)])
        return result

    (problem,) = _proof(stopped_together, work).prove()

    assert problem.startswith("stop the stack in order: the authority was told to stop at ")


def test_an_interrupted_run_still_removes_everything(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work)

    def interrupted(command: list[str], **options) -> subprocess.CompletedProcess:
        if command[:3] == ["docker", "compose", "up"]:
            raise KeyboardInterrupt
        return docker(command, **options)

    with pytest.raises(KeyboardInterrupt):
        stack.Proof(work, run=interrupted).prove()

    _assert_removed(docker, docker.index(" render"))


def test_what_could_not_be_removed_is_reported_and_the_rest_is_still_tried(tmp_path) -> None:
    """Beside the step that failed, whose report it must not replace."""
    work = tmp_path / "work"
    docker = Docker(work)

    def one_left(command: list[str], **options) -> subprocess.CompletedProcess:
        result = docker(command, **options)
        rendered = any(" render" in command for command in docker.commands)
        if rendered and ("up" in command or ("down" in command and "inference-seller-stack" in command)):
            return subprocess.CompletedProcess(command, 1, "", "a volume is in use")
        return result

    started, removed = stack.Proof(work, run=one_left).prove()

    assert started.startswith("start the seller's stack: ")
    assert removed == "remove both stacks: a volume is in use"
    _assert_removed(docker, docker.index(" render"))


def test_a_variable_of_this_process_never_outranks_the_stacks_files(monkeypatch) -> None:
    for name in ("COMPOSE_PROJECT_NAME", "COMPOSE_FILE", "SELLER_METER_LISTEN", "IMAGE_SUFFIX"):
        monkeypatch.setenv(name, "elsewhere")
    monkeypatch.setenv("UV_HTTP_RETRIES", "10")

    environment = stack.host_environment()

    assert "elsewhere" not in environment.values()
    assert environment["UV_HTTP_RETRIES"] == "10"
