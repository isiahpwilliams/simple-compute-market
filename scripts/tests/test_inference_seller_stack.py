"""Tests for the script that runs a generated inference seller's stack.

The pin, the order of the stop, a stream's wholeness and the environment are unit
tests. A whole run is an integration test of the script's steps, with Docker, behind
its one process boundary, answered for by a double. What only a real run shows — that
the stack starts, sells, takes a change, and charges the request it is stopped while
serving — is `make test-inference-seller-stack`'s.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Callable, Iterator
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


# --- a stream ------------------------------------------------------------------------------


def _streamed(prompt: str) -> list[str]:
    """The events a whole stream answers ``prompt`` with, as the buyer's call prints them."""
    pieces = [word if index == 0 else f" {word}" for index, word in enumerate(_reply(prompt).split(" "))]
    chunks = [{"choices": [{"index": 0, "delta": {"content": piece}}]} for piece in pieces]
    return [*(f"data: {json.dumps(chunk)}\n" for chunk in chunks), "data: [DONE]\n"]


def _reply(prompt: str) -> str:
    """The model stub's reply to ``prompt``."""
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    return f"Stub reply {digest[:8]} {digest[8:16]} {digest[16:24]}."


def test_a_stream_that_carries_its_reply_and_its_end_is_whole() -> None:
    stack.require_whole(_streamed("hello"), _reply("hello"))


@pytest.mark.parametrize(("lines", "reason"), [
    (_streamed("hello")[:-1], "broke off after 5 events"),
    ([], "broke off after 0 events"),
    ([*_streamed("hello")[:2], *_streamed("hello")[3:]], "carried 'Stub reply 5fb0a30e"),
])
def test_a_stream_missing_its_end_or_a_piece_is_refused(lines: list[str], reason: str) -> None:
    with pytest.raises(stack.Failed, match=reason):
        stack.require_whole(lines, _reply("hello"))


# --- a run --------------------------------------------------------------------------------

#: What the seller charges the model stub's answer to each prompt, in base units, from the
#: stub's tokens and the committed document's prices:
#: 12 * 10**11 + 5 * 4 * 10**11, and 11 * 10**11 + 7 * 4 * 10**11.
CHARGES = {"hello": 3_200_000_000_000, "count to three": 3_900_000_000_000}
#: What the double notes among its commands as the script reads the meter's signal.
SIGNAL_READ = "(the script reads that the meter was told to stop)"


class Output:
    """What a running command writes, each line made as it is read."""

    def __init__(self, lines: Iterator[str]) -> None:
        self._lines = lines

    def __iter__(self) -> Iterator[str]:
        return self._lines

    def readline(self) -> str:
        return next(self._lines, "")

    def close(self) -> None:
        pass


class Running:
    """A command still running, which ends with ``code``."""

    def __init__(self, lines: Iterator[str], code: int = 0) -> None:
        self.stdout = Output(lines)
        self.returncode = None
        self.killed = False
        self._code = code

    def communicate(self) -> tuple[str, None]:
        self.returncode = self._code
        return "".join(self.stdout), None

    def kill(self) -> None:
        self.killed = True

    def wait(self) -> int:
        return self._code


class Docker:
    """Answers each command as a Docker that does what it is asked, but for one it is told to refuse.

    ``init`` writes the directory the command would, its pin the committed document's.
    Each ``up`` replaces the authority's container, unless ``replaces`` is false, and the
    authority holds the limits ``held``, or those of the document in place. Each reading of
    Docker's clock is a second after the last.

    The buyer's key holds what it bought less ``charges`` for each prompt answered. The model
    stub holds a stream after its first chunk until its rule is deleted, then sends all but
    the last ``cut`` of its events.
    """

    def __init__(
        self, work: Path, *, refuse: str = "", events: list[str] = IN_ORDER, failed_checks: int = 0,
        replaces: bool = True, held: dict[str, int] | None = None,
        charges: dict[str, int] = CHARGES, cut: int = 0,
    ) -> None:
        self.commands: list[str] = []
        self._work = work
        self._refuse = refuse
        self._events = events
        self._failed_checks = failed_checks
        self._replaces = replaces
        self._held = held
        self._charges = charges
        self._cut = cut
        self._balance = 0
        self._holding = False
        self.running: list[Running] = []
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
        elif "/test/rules" in command:
            assert json.loads(command[-1])["match"] == {"stream": "true"}
            self._holding = True
        elif "/test/rules/" in line:
            self._holding = False
        elif " inference buy " in line:
            self._balance = int(command[command.index("--quantity") + 1])
        elif " inference keys " in line:
            said = json.dumps({"storefronts": [{"keys": [{"key_id": "a-key", "balance": str(self._balance)}]}]})
        elif stack.CALL in command:
            said = json.dumps({"choices": [{"message": {"content": self._answer(command[-1])}}]}) + "\n"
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

    def start(self, command: list[str], **options) -> Running:
        line = " ".join(command)
        self.commands.append(line)
        if command[:2] == ["docker", "events"]:
            lines = self._signals()
        elif stack.CALL in command:
            lines = self._held_stream(command[-1])
        else:
            lines = iter(())
        self.running.append(Running(lines, code=int(bool(self._refuse) and self._refuse in line)))
        return self.running[-1]

    def _answer(self, request: str) -> str:
        prompt = json.loads(request)["messages"][0]["content"]
        self._balance -= self._charges[prompt]
        return _reply(prompt)

    def _held_stream(self, request: str) -> Iterator[str]:
        assert self._holding and json.loads(request)["stream"] is True
        self._answer(request)
        first, *rest = _streamed(json.loads(request)["messages"][0]["content"])
        yield first
        assert not self._holding, "the rest of a held stream was read before its release"
        yield from rest[:len(rest) - self._cut]

    def _signals(self) -> Iterator[str]:
        for event in self._events:
            attributes = json.loads(event)["Actor"]["Attributes"]
            if attributes["com.docker.compose.service"] == "inference-meter" and json.loads(event)["Action"] == "kill":
                self.commands.append(SIGNAL_READ)
                yield event + "\n"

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


def _proof(docker: Docker, work: Path, *, run: Callable | None = None, start: Callable | None = None) -> stack.Proof:
    """A run on ``docker``, or on ``run`` and ``start`` where a test puts its own before the double's."""
    clock = Clock()
    return stack.Proof(work, run=run or docker, start=start or docker.start, clock=clock, sleep=clock.sleep)


def _assert_removed(docker: Docker, since: int) -> None:
    """The buyer's and the tool's containers, then the seller's project, then the market's, whose network all are on."""
    after = [command for command in docker.commands[since:] if " rm " in command or " down " in command]
    assert [command.split(" down ")[0] for command in after[-4:]] == [
        "docker rm --force inference-seller-buyer",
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
    assert docker.index(" render") < docker.index("inference buy") < docker.index("compose stop") < docker.index("compose up")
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
    # The market's own `up` names its project, so only the seller's are here. The last
    # starts the stopped stack again.
    assert steps == [*[" render", "compose up", " check "] * 2, "compose up"]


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

    followed, *_ = [command for command in docker.commands if "docker events" in command and "--until" not in command]
    applied, stopped = [command for command in docker.commands if "docker events" in command and "--until" in command]
    for events, (before, after) in ((applied, docker.times[:2]), (stopped, docker.times[2:])):
        assert f"--since {before} --until {after} " in events
    # The meter's signal is looked for from the same reading, taken before the stop begins.
    assert f"--since {docker.times[2]} " in followed
    reads = [index for index, command in enumerate(docker.commands) if command.startswith("docker info")]
    assert reads[2] < docker.index("docker compose stop") < reads[3]
    assert len(reads) == 4


def test_the_held_stream_is_released_once_docker_records_the_meters_signal(tmp_path) -> None:
    """The double's stream refuses to be read past its first chunk before its release."""
    work = tmp_path / "work"
    docker = Docker(work)

    assert _proof(docker, work).prove() == []

    order = [
        docker.index(part)
        for part in ("POST /test/rules", "docker compose stop", SIGNAL_READ, "DELETE /test/rules/")
    ]
    assert order == sorted(order)
    assert all(running.killed for running in docker.running) and len(docker.running) == 3


@pytest.mark.parametrize(("docker_options", "reason"), [
    ({"cut": 1}, "stop the stack while it serves a request: the stream broke off after 5 events"),
    ({"cut": 3}, "stop the stack while it serves a request: the stream broke off after 3 events"),
    ({"events": [IN_ORDER[0], *IN_ORDER[2:]]},
     "stop the stack while it serves a request: Docker recorded no signal to the meter in 60 seconds"),
    ({"charges": CHARGES | {"hello": 0}},
     "buy a key and call the model: the buyer's keys hold [1000000000000000000] credits, and 999996800000000000 "),
    ({"charges": CHARGES | {"count to three": 0}},
     "start the stack again and read the stream's charge: "
     "the buyer's keys hold [999996800000000000] credits, and 999992900000000000 "),
])
def test_a_sale_or_a_stop_that_went_wrong_fails_naming_its_step(tmp_path, docker_options, reason: str) -> None:
    work = tmp_path / "work"
    docker = Docker(work, **docker_options)

    (problem,) = _proof(docker, work).prove()

    assert problem.startswith(reason)
    assert all(running.killed for running in docker.running)
    _assert_removed(docker, docker.index(" logs "))


def test_a_docker_that_says_nothing_of_the_signal_is_waited_for_no_longer_than_the_bound(tmp_path, monkeypatch) -> None:
    """A real process, the one that shows the bound ends one still running."""
    monkeypatch.setattr(stack, "SIGNAL_SECONDS", 0.1)
    work = tmp_path / "work"
    docker = Docker(work)
    silent: list[subprocess.Popen] = []

    def start(command: list[str], **options):
        if command[:2] != ["docker", "events"]:
            return docker.start(command, **options)
        silent.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], **options))
        return silent[-1]

    (problem,) = _proof(docker, work, start=start).prove()

    assert problem.startswith("stop the stack while it serves a request: Docker recorded no signal")
    assert silent[0].returncode is not None


def test_a_run_starts_nothing_over_what_it_cannot_remove(tmp_path) -> None:
    work = tmp_path / "work"
    docker = Docker(work, refuse="inference-seller-market down")

    first, last = _proof(docker, work).prove()

    assert first == "remove what an interrupted run left: refused by the double"
    assert last == "remove both stacks: refused by the double"
    assert not any(" up " in command for command in docker.commands)


@pytest.mark.parametrize(("refuse", "step"), [
    ("compose.inference-seller.yml", "start the development market"),
    ("arkhai-inference-seller", "install the tool"),
    ("arkhai-inference-buyer", "install the buyer"),
    ("profile create", "install the buyer"),
    (" init ", "create the seller"),
    (" render", "render the stack"),
    ("docker compose up", "start the seller's stack"),
    (" check ", "wait until the stack sells"),
    ("docker compose exec", "apply a changed sales limit"),
    ("inference buy", "buy a key and call the model"),
    ("credentials show", "buy a key and call the model"),
    ("inference keys", "buy a key and call the model"),
    ("/test/rules", "stop the stack while it serves a request"),
    ("docker compose stop", "stop the stack while it serves a request"),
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

    (problem,) = _proof(docker, work, run=stopped_together).prove()

    assert problem.startswith("stop the stack while it serves a request: the authority was told to stop at ")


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
