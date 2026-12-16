#!/usr/bin/env python3
"""Generate an inference seller with the tool a seller installs, and run its stack.

`make test-inference-seller-stack` builds the wheels and images this needs, then runs
it. It proves that a stack generated from one document starts, publishes its models,
takes a change, sells a key a buyer calls the model with, and charges the request it is
stopped while serving, against the development chain, registry and model stub:

1. starts those three alone (`compose.inference.yml`, `compose.inference-seller.yml`);
2. installs `arkhai-inference` from the wheelhouse in a container on their network, so
   an address means the same to the tool as to the services, and runs it as the
   calling user, so the seller's files are that user's; and installs `market` with the
   inference plugin, as a buyer does, in a container of the buyer's own;
3. creates a seller with `init`, requires the registry pin it wrote to be the one the
   committed document states, puts the committed inputs of `dev-env/inference-seller`
   in place, and runs `render`. Only the signing keys `init` made are not committed;
4. starts the stack from this host, as a seller does, and repeats `check` until it
   passes, since a listing is published after the services are healthy;
5. applies the committed document with a higher sales limit, as a seller applies a
   change, and requires that the authority's container was replaced, that the new one
   holds the new limit, and that the stack sells again;
6. buys a key and calls the model with it at the address delivered beside it, and
   requires that the balance the seller's storefront answers fell by the call's charge;
7. has the stub hold a stream the buyer has begun, stops the stack, and releases the
   stream once Docker records that the meter was told to stop. The stream must reach the
   buyer whole;
8. starts the stack again on its volumes, and requires that the balance fell by the
   stream's charge.

Where the authority is replaced and where the stack is stopped, it requires, from
Docker's own record, that the meter had exited before the authority was told to stop.
An authority stopped first cannot take the usage of the requests the meter is
finishing.

However it ends, the containers of the tool and the buyer, and both projects'
containers, networks and volumes, are removed. A failure names its step and leaves each
project's logs, and the seller's directory, in `.inference-seller`, which Git ignores and
the next run replaces. The development stacks share the chain's container name and these
ports, so none may be up.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

Run = Callable[..., subprocess.CompletedProcess]
Start = Callable[..., subprocess.Popen]

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUTS = REPO_ROOT / "dev-env/inference-seller"
WHEELHOUSE = REPO_ROOT / ".dist"
WORK = REPO_ROOT / ".inference-seller"

#: The project the chain, the registry and the model stub run in, and the network
#: compose.inference-seller.yml names for it.
MARKET = "inference-seller-market"
MARKET_FILES = ("compose.inference.yml", "compose.inference-seller.yml")
MARKET_SERVICES = ("anvil", "inference-registry", "model-stub")
MODEL_STUB = "model-stub"
TOOL = "inference-seller-tool"
#: Where `uv tool install` puts the command: the uv image's own place is root's alone.
TOOL_DIRECTORY = "/tmp/bin"
COMMAND = f"{TOOL_DIRECTORY}/arkhai-inference"
BUYER = "inference-seller-buyer"
BUYER_COMMAND = f"{TOOL_DIRECTORY}/market"
#: The platform of the buyer's container: alkahest-py publishes no Linux arm64 wheel.
BUYER_PLATFORM = "linux/amd64"
#: What the buyer's container reads, each at the place its configuration or its profile names.
BUYER_FILES = {
    INPUTS / "buyer.config.toml": "/etc/arkhai/buyer.toml",
    REPO_ROOT / "kit/alkahest/src/market_alkahest/data/alkahest_anvil_addresses.json":
        "/etc/arkhai/alkahest_anvil_addresses.json",
    REPO_ROOT / "dev-env/identities/buyer.eip191": "/run/secrets/arkhai/buyer-credential",
}
#: The buyer's own copy of its credential: `market` reads only a file its user alone may.
BUYER_CREDENTIAL = "/tmp/buyer.eip191"
#: The seller's directory, in WORK here and in the tool's container.
SELLER = "seller"
#: Each committed input, and its place in the directory `init` makes.
PLACES = {
    "seller.toml": "seller.toml",
    "compose.override.yml": "compose.override.yml",
    "storefront.secrets.toml": "secrets/storefront.secrets.toml",
}
#: The committed document with another sales limit, which replaces the first once the stack sells.
CHANGED = "seller.changed.toml"
METER, AUTHORITY, STOREFRONT = "inference-meter", "inference-service", "inference-storefront"
#: Run in the storefront's container, which holds an identity the authority answers: each
#: route's limit, in base units, as the authority holds it.
HELD_LIMITS = """
import asyncio, json
from inference_storefront.services.credits_service_client import get_credits_service_client

routes = asyncio.run(get_credits_service_client().list_routes())
print(json.dumps({route.resource["served_model_name"]: int(route.capacity.units) for route in routes}))
"""

#: The key's credits, each a base unit of the development token: one whole token of its 18 decimals.
BOUGHT = 10**18
#: Run in the buyer's container: keeps the key its one purchase delivered there, for CALL.
KEEP_KEY = f"""
umask 077
run=$(basename "$HOME"/.local/state/arkhai/buy-runs/*.jsonl .jsonl)
{BUYER_COMMAND} inference credentials show --from "$run" --json > "$HOME/key.json"
"""
#: Run in the buyer's container: posts a chat request with the key, at the address delivered
#: beside it, and prints each line of the answer as it arrives.
CALL = """
import json, pathlib, sys, urllib.error, urllib.request

key = json.loads(pathlib.Path.home().joinpath("key.json").read_text())
request = urllib.request.Request(
    key["base_url"].rstrip("/") + "/chat/completions", data=sys.argv[1].encode(),
    headers={"Authorization": "Bearer " + key["secret"], "Content-Type": "application/json"},
)
try:
    answer = urllib.request.urlopen(request, timeout=300)
except urllib.error.HTTPError as refused:
    sys.exit(f"answered {refused.code}: {refused.read().decode()}")
for line in answer:
    if line.strip():
        print(line.decode().strip(), flush=True)
"""
#: Run in the model stub's container, which holds the token its controls take.
CONTROL = """
import os, pathlib, sys, urllib.request

method, path, *body = sys.argv[1:]
token = pathlib.Path(os.environ["MODEL_STUB_CONTROL_TOKEN_FILE"]).read_text().strip()
urllib.request.urlopen(urllib.request.Request(
    "http://localhost:8000" + path, method=method, data=body[0].encode() if body else None,
    headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
), timeout=30).read()
"""
#: The rule that holds each stream at the stub once its first chunk is sent. Deleting it releases them.
HOLD = {"rule_id": "held-through-the-stop", "match": {"stream": "true"}, "hold_stream_after_chunks": 1}

#: The request the buyer makes while the stack serves, and the one it is stopped while serving.
CALLED = {"model": "stub-instruct", "max_tokens": 8, "messages": [{"role": "user", "content": "hello"}]}
HELD = CALLED | {"stream": True, "messages": [{"role": "user", "content": "count to three"}]}
#: The stub's reply to each: a digest of its prompt (e2e-tests/model-stub, `reply_to`).
CALLED_REPLY = "Stub reply 2cf24dba 5fb0a30e 26e83b2a."
HELD_REPLY = "Stub reply 84b44ef0 b8e5494b ea9ecdd8."
# seller.toml's prices are whole tokens of 18 decimals a million model tokens: "0.10" is
# 100000000000 base units a prompt token, and "0.40" 400000000000 a completion token. The
# stub answers "hello" with 12 prompt and 5 completion tokens, and "count to three" with 11
# and 7 (`TOKEN_TABLE`):
#: 12 * 100000000000 + 5 * 400000000000 = 1200000000000 + 2000000000000.
CALLED_CHARGE = 3_200_000_000_000
#: 11 * 100000000000 + 7 * 400000000000 = 1100000000000 + 2800000000000.
HELD_CHARGE = 3_900_000_000_000

#: How long Docker has to record that the meter was told to stop, once the stop is begun.
SIGNAL_SECONDS = 60
#: How long the stack has, once healthy, to read its routes and publish its listings.
SELLING_SECONDS = 300
POLL_SECONDS = 5
#: Longer than a stop, which gives the meter 660 seconds. A command still running is hung.
COMMAND_SECONDS = 900


class Failed(RuntimeError):
    """A step did not do what it must, and names why."""


@dataclass(frozen=True)
class Stop:
    """When each service did what the order rests on as the authority stopped, in nanoseconds since the epoch."""

    meter_exited: int
    authority_told: int


def require_same_pin(created: str, committed: str) -> None:
    """Refuse unless the document `init` wrote and the committed one pin one registry."""
    wrote, states = (tomllib.loads(text)["registry"] for text in (created, committed))
    if wrote != states:
        raise Failed(f"`init` pinned the registry as {wrote}, and the committed document states {states}")


def stop_order(events: Iterable[str]) -> Stop:
    """When the meter exited and the authority was told to stop, from Docker's events, refusing any other order."""
    exited: list[int] = []
    told: list[int] = []
    for line in events:
        event = json.loads(line)
        service = event["Actor"]["Attributes"].get("com.docker.compose.service")
        if (service, event["Action"]) == (METER, "die"):
            exited.append(event["timeNano"])
        elif (service, event["Action"]) == (AUTHORITY, "kill"):
            told.append(event["timeNano"])
    if not exited or not told:
        missing = " and ".join(
            name for name, found in (("the meter's exit", exited), ("the authority's signal", told)) if not found
        )
        raise Failed(f"Docker recorded no event for {missing}")
    stop = Stop(meter_exited=max(exited), authority_told=min(told))
    if stop.meter_exited >= stop.authority_told:
        raise Failed(
            f"the authority was told to stop at {shown(stop.authority_told)}, before the meter exited at "
            f"{shown(stop.meter_exited)}"
        )
    return stop


def require_whole(lines: Iterable[str], reply: str) -> None:
    """Refuse unless a stream's lines carry the whole reply and its end."""
    sent = [line.strip().removeprefix("data: ") for line in lines]
    if sent[-1:] != ["[DONE]"]:
        raise Failed(f"the stream broke off after {len(sent)} events, the last of them {sent[-1:]}")
    said = "".join(
        choice["delta"].get("content", "")
        for event in map(json.loads, sent[:-1]) for choice in event.get("choices", [])
    )
    if said != reply:
        raise Failed(f"the stream carried {said!r}, and the model server sent {reply!r}")


def stated_limits(document: str) -> dict[str, int]:
    """Each model's sales limit in base units, as a seller's document states it."""
    stated = tomllib.loads(document)
    return {
        model["served_model_name"]: int(model["sales_limit"]) * 10 ** stated["alkahest"]["decimals"]
        for model in stated["models"]
    }


def shown(nanoseconds: int) -> str:
    seconds, rest = divmod(nanoseconds, 1_000_000_000)
    return f"{datetime.fromtimestamp(seconds, UTC):%Y-%m-%dT%H:%M:%S}.{rest:09d}Z"


def host_environment() -> dict[str, str]:
    """This process's environment without the variables that would outrank the stacks' own files."""
    return {
        name: value for name, value in os.environ.items()
        if not name.startswith(("COMPOSE_", "SELLER_")) and name != "IMAGE_SUFFIX"
    }


def tool_image() -> str:
    """uv's image for the Python version the repository declares."""
    version = (REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip()
    return f"ghcr.io/astral-sh/uv:python{version}-bookworm-slim"


def _labelled(project: str) -> tuple[str, ...]:
    return "docker", "compose", "-p", project


class Proof:
    """One run.

    ``run`` and ``start`` are what it does to the world, and ``clock`` and ``sleep`` how it
    waits for `check` to pass.
    """

    def __init__(
        self, work: Path = WORK, *, run: Run = subprocess.run, start: Start = subprocess.Popen,
        clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._work = work
        self._seller = work / SELLER
        self._run = run
        self._start = start
        self._clock = clock
        self._sleep = sleep
        self._document = (INPUTS / "seller.toml").read_text(encoding="utf-8")
        stated = tomllib.loads(self._document)
        self._project: str = stated["project"]
        self._registry: str = stated["registry"]["url"]

    def prove(self) -> list[str]:
        """Run every step until one fails, remove everything, and say what went wrong, each problem under its step."""
        steps: tuple[tuple[str, Callable[[], None]], ...] = (
            ("remove what an interrupted run left", self._clear),
            ("start the development market", self._start_market),
            ("install the tool", self._install_tool),
            ("install the buyer", self._install_buyer),
            ("create the seller", self._create),
            ("render the stack", self._render),
            ("start the seller's stack", self._start_seller),
            ("wait until the stack sells", self._wait_until_selling),
            ("apply a changed sales limit", self._apply_change),
            ("buy a key and call the model", self._buy),
            ("stop the stack while it serves a request", self._stop),
            ("start the stack again and read the stream's charge", self._start_again),
        )
        problems: list[str] = []
        try:
            for name, step in steps:
                print(f"\n== {name}", flush=True)
                try:
                    step()
                except (Failed, OSError, subprocess.SubprocessError) as exc:
                    problems.append(f"{name}: {exc}")
                    self._keep_logs()
                    break
        finally:
            print("\n== remove both stacks", flush=True)
            problems += [f"remove both stacks: {left}" for left in self._remove()]
        return problems

    def _clear(self) -> None:
        if left := self._remove():
            raise Failed("; ".join(left))

    def _start_market(self) -> None:
        self._do("docker", "compose", "version")
        shutil.rmtree(self._work, ignore_errors=True)
        self._work.mkdir()
        files = [argument for name in MARKET_FILES for argument in ("-f", name)]
        self._do("docker", "compose", "-p", MARKET, *files, "up", "-d", "--wait", *MARKET_SERVICES, cwd=REPO_ROOT)

    def _install_tool(self) -> None:
        self._start_container(TOOL, "--volume", f"{self._work}:/work")
        self._in_container("/work", "uv", "tool", "install", "--find-links", "/wheels", "arkhai-inference-seller")
        self._in_container("/work", COMMAND, "--version")

    def _install_buyer(self) -> None:
        mounts = [
            argument for source, place in BUYER_FILES.items() for argument in ("--volume", f"{source}:{place}:ro")
        ]
        self._start_container(BUYER, "--platform", BUYER_PLATFORM, "--env", "XDG_CONFIG_HOME=/etc", *mounts)
        self._as_buyer(
            "uv", "tool", "install", "--find-links", "/wheels", "arkhai-core-buyer", "--with", "arkhai-inference-buyer",
        )
        self._as_buyer("install", "-m", "600", "/run/secrets/arkhai/buyer-credential", BUYER_CREDENTIAL)
        self._as_buyer(
            BUYER_COMMAND, "profile", "create", "development", "--provider", "secret_file.v1",
            "--reference", BUYER_CREDENTIAL, "--scheme", "eip191", "--select",
        )

    def _start_container(self, name: str, *options: str) -> None:
        """A container on the market's network that installs from the wheelhouse as the calling user."""
        self._do(
            "docker", "run", "--detach", "--name", name, "--network", MARKET,
            "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
            "--env", f"UV_TOOL_BIN_DIR={TOOL_DIRECTORY}",
            # Named alone, so the container takes the caller's value where there is one.
            "--env", "UV_HTTP_RETRIES",
            "--volume", f"{WHEELHOUSE}:/wheels:ro", *options,
            "--entrypoint", "sleep", tool_image(), "infinity",
        )

    def _create(self) -> None:
        self._in_container("/work", COMMAND, "init", SELLER, "--registry", self._registry, "--allow-insecure-http")
        require_same_pin((self._seller / "seller.toml").read_text(encoding="utf-8"), self._document)
        for name, place in PLACES.items():
            shutil.copyfile(INPUTS / name, self._seller / place)

    def _render(self) -> None:
        self._in_container(f"/work/{SELLER}", COMMAND, "render")

    def _start_seller(self) -> None:
        self._do("docker", "compose", "up", "-d", "--wait", cwd=self._seller)

    def _wait_until_selling(self) -> None:
        deadline = self._clock() + SELLING_SECONDS
        while True:
            checked = self._command(
                "docker", "exec", "--workdir", f"/work/{SELLER}", TOOL,
                COMMAND, "check", "--allow-private-addresses", capture=True,
            )
            if checked.returncode == 0:
                print(checked.stdout, flush=True)
                return
            if self._clock() >= deadline:
                raise Failed(f"`check` still fails after {SELLING_SECONDS} seconds:\n{checked.stderr}{checked.stdout}")
            self._sleep(POLL_SECONDS)

    def _apply_change(self) -> None:
        document = (INPUTS / CHANGED).read_text(encoding="utf-8")
        first = self._authority_container()
        (self._seller / "seller.toml").write_text(document, encoding="utf-8")
        self._render()
        since = self._daemon_time()
        self._start_seller()
        self._require_order(since)
        if self._authority_container() == first:
            raise Failed("the authority's container was not replaced")
        said = self._do(
            "docker", "compose", "exec", "-T", STOREFRONT, "python", "-c", HELD_LIMITS, cwd=self._seller, capture=True
        )
        held, stated = json.loads(said.splitlines()[-1]), stated_limits(document)
        if held != stated:
            raise Failed(f"the authority holds the sales limits {held}, and the document states {stated}")
        print(f"The authority holds the new limit: {held}")
        self._wait_until_selling()

    def _authority_container(self) -> str:
        return self._do("docker", "compose", "ps", "--quiet", AUTHORITY, cwd=self._seller, capture=True).strip()

    def _buy(self) -> None:
        # Captured, since it shows the key: a failed purchase's output alone is printed, of a stack then removed.
        self._as_buyer(
            BUYER_COMMAND, "inference", "buy", "--new-key", "--quantity", str(BOUGHT),
            "--resource", 'model_id="arkhai/stub-instruct"', "--poll-interval", "1", "--yes", capture=True,
        )
        self._as_buyer("sh", "-euc", KEEP_KEY)
        self._require_balance(BOUGHT)
        answer = json.loads(self._as_buyer("python3", "-c", CALL, json.dumps(CALLED), capture=True))
        if (said := answer["choices"][0]["message"]["content"]) != CALLED_REPLY:
            raise Failed(f"the model answered {said!r}, and the model server sent {CALLED_REPLY!r}")
        self._require_balance(BOUGHT - CALLED_CHARGE)

    def _stop(self) -> None:
        since = self._daemon_time()
        self._control_stub("POST", "/test/rules", json.dumps(HOLD))
        with self._following(
            "docker", "exec", BUYER, "python3", "-c", CALL, json.dumps(HELD), seconds=COMMAND_SECONDS,
        ) as stream:
            # The stub counts a stream as held before it sends the last chunk it may.
            if not (first := stream.stdout.readline()):
                raise Failed("the stream ended before its first chunk")
            with self._following("docker", "compose", "stop", seconds=COMMAND_SECONDS, cwd=self._seller) as stopping:
                told = self._meter_told(since)
                # Not before: the request is then in flight at the meter as the stop begins, in every run.
                self._control_stub("DELETE", f"/test/rules/{HOLD['rule_id']}")
                require_whole([first, *stream.stdout], HELD_REPLY)
                stopping.communicate()
                if stopping.returncode != 0:
                    raise Failed(f"`docker compose stop` exited {stopping.returncode}")
        print(f"The meter was told to stop at     {shown(told)}")
        self._require_order(since)

    def _meter_told(self, since: str) -> int:
        """When the meter was told to stop, read from Docker's events as Docker records it."""
        with self._following(
            "docker", "events", "--since", since, "--format", "{{json .}}",
            "--filter", "type=container", "--filter", "event=kill",
            "--filter", f"label=com.docker.compose.project={self._project}",
            "--filter", f"label=com.docker.compose.service={METER}", seconds=SIGNAL_SECONDS,
        ) as events:
            if not (event := events.stdout.readline()):
                raise Failed(f"Docker recorded no signal to the meter in {SIGNAL_SECONDS} seconds")
        return json.loads(event)["timeNano"]

    def _start_again(self) -> None:
        self._start_seller()
        self._require_balance(BOUGHT - CALLED_CHARGE - HELD_CHARGE)

    def _require_balance(self, expected: int) -> None:
        """Refuse unless the buyer's one key holds ``expected`` credits, as the seller's storefront answers."""
        said = self._as_buyer(BUYER_COMMAND, "inference", "keys", "--json", capture=True)
        # A balance is written as a decimal string, since many are past what a JSON number holds.
        held = [int(key["balance"]) for storefront in json.loads(said)["storefronts"] for key in storefront["keys"]]
        if held != [expected]:
            raise Failed(f"the buyer's keys hold {held} credits, and {expected} should be left of one key's {BOUGHT}")
        print(f"The key holds {expected} credits, {BOUGHT - expected} of them charged")

    def _control_stub(self, *request: str) -> None:
        self._do(*_labelled(MARKET), "exec", "-T", MODEL_STUB, "python", "-c", CONTROL, *request)

    def _require_order(self, since: str) -> None:
        """Require that the meter exited before the authority was told to stop, both of them after ``since``."""
        recorded = self._do(
            "docker", "events", "--since", since, "--until", self._daemon_time(), "--format", "{{json .}}",
            "--filter", "type=container", "--filter", "event=die", "--filter", "event=kill",
            "--filter", f"label=com.docker.compose.project={self._project}", capture=True,
        )
        stop = stop_order(recorded.splitlines())
        print(f"The meter exited at               {shown(stop.meter_exited)}")
        print(f"The authority was told to stop at {shown(stop.authority_told)}")

    def _daemon_time(self) -> str:
        """Docker's own clock, which is not this host's where Docker runs in a virtual machine."""
        return self._do("docker", "info", "--format", "{{.SystemTime}}", capture=True).strip()

    def _keep_logs(self) -> None:
        directory = self._work / "logs"
        directory.mkdir(parents=True, exist_ok=True)
        for project in (MARKET, self._project):
            (directory / f"{project}.log").write_text(
                self._attempt(*_labelled(project), "logs", "--no-color", "--timestamps")[1], encoding="utf-8"
            )
        print(f"The services' logs are in {directory}", file=sys.stderr, flush=True)

    def _remove(self) -> list[str]:
        """Remove everything a run makes, in the order the network allows, and give what each removal that failed said."""
        removals = [self._attempt("docker", "rm", "--force", container) for container in (BUYER, TOOL)]
        for project in (self._project, MARKET):
            # The run is over, so no meter has a charge to finish.
            removals.append(self._attempt(*_labelled(project), "down", "--volumes", "--remove-orphans", "--timeout", "10"))
        return [said.strip() for removed, said in removals if not removed]

    def _attempt(self, *command: str) -> tuple[bool, str]:
        """Whether a command succeeded and what it said, never raising, so that the next is tried."""
        try:
            # From a directory with no Compose file in or above it, Compose finds a project by
            # its labels, so one a step left half made is found whole.
            result = self._command(*command, cwd=Path("/"), capture=True)
        except (OSError, subprocess.SubprocessError) as exc:
            return False, str(exc)
        return result.returncode == 0, result.stdout + result.stderr

    def _in_container(self, directory: str, *command: str) -> None:
        self._do("docker", "exec", "--workdir", directory, TOOL, *command)

    def _as_buyer(self, *command: str, capture: bool = False) -> str:
        return self._do("docker", "exec", BUYER, *command, capture=capture)

    def _do(self, *command: str, cwd: Path = REPO_ROOT, capture: bool = False) -> str:
        result = self._command(*command, cwd=cwd, capture=capture)
        if result.returncode != 0:
            said = f": {result.stderr}{result.stdout}" if capture else ""
            raise Failed(f"`{shlex.join(command)}` exited {result.returncode}{said}")
        return result.stdout if capture else ""

    def _command(self, *command: str, cwd: Path = REPO_ROOT, capture: bool = False) -> subprocess.CompletedProcess:
        return self._run(
            list(command), cwd=cwd, env=host_environment(), text=True, capture_output=capture, check=False,
            timeout=COMMAND_SECONDS,
        )

    @contextmanager
    def _following(self, *command: str, seconds: float, cwd: Path = REPO_ROOT) -> Iterator[subprocess.Popen]:
        """A command read while it runs, killed as the block ends, or after ``seconds``, where its output ends."""
        process = self._start(list(command), cwd=cwd, env=host_environment(), text=True, stdout=subprocess.PIPE)
        limit = threading.Timer(seconds, process.kill)
        limit.daemon = True
        limit.start()
        try:
            yield process
        finally:
            limit.cancel()
            process.kill()
            process.stdout.close()
            process.wait()


def main(argv: Sequence[str] | None = None) -> int:
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    ).parse_args(argv)
    # A terminated run unwinds as an interrupted one does, and so removes what it made.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    problems = Proof().prove()
    for problem in problems:
        print(f"\nfailed: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("\nThe generated stack started, published its models, took a change, sold a key, charged a call,\n"
          "and stopped in order while serving a stream, which it finished and charged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
