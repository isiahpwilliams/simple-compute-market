#!/usr/bin/env python3
"""Generate an inference seller with the tool a seller installs, and run its stack.

`make test-inference-seller-stack` builds the wheels and images this needs, then runs
it. It proves that a stack generated from one document starts, publishes its models,
takes a change and stops in order, against the development chain, registry and model
stub:

1. starts those three alone (`compose.inference.yml`, `compose.inference-seller.yml`);
2. installs `arkhai-inference` from the wheelhouse in a container on their network, so
   an address means the same to the tool as to the services, and runs it as the
   calling user, so the seller's files are that user's;
3. creates a seller with `init`, requires the registry pin it wrote to be the one the
   committed document states, puts the committed inputs of `dev-env/inference-seller`
   in place, and runs `render`. Only the signing keys `init` made are not committed;
4. starts the stack from this host, as a seller does, and repeats `check` until it
   passes, since a listing is published after the services are healthy;
5. applies the committed document with a higher sales limit, as a seller applies a
   change, and requires that the authority's container was replaced, that the new one
   holds the new limit, and that the stack sells again;
6. stops the stack.

Where the authority is replaced and where the stack is stopped, it requires, from
Docker's own record, that the meter had exited before the authority was told to stop.
An authority stopped first cannot take the usage of the requests the meter is
finishing.

However it ends, both projects' containers, networks and volumes are removed. A
failure names its step and leaves each project's logs, and the seller's directory, in
`.inference-seller`, which Git ignores and the next run replaces. The development
stacks share the chain's container name and these ports, so none may be up.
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
import time
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

Run = Callable[..., subprocess.CompletedProcess]

REPO_ROOT = Path(__file__).resolve().parents[1]
INPUTS = REPO_ROOT / "dev-env/inference-seller"
WHEELHOUSE = REPO_ROOT / ".dist"
WORK = REPO_ROOT / ".inference-seller"

#: The project the chain, the registry and the model stub run in, and the network
#: compose.inference-seller.yml names for it.
MARKET = "inference-seller-market"
MARKET_FILES = ("compose.inference.yml", "compose.inference-seller.yml")
MARKET_SERVICES = ("anvil", "inference-registry", "model-stub")
TOOL = "inference-seller-tool"
#: Where `uv tool install` puts the command: the uv image's own place is root's alone.
TOOL_DIRECTORY = "/tmp/bin"
COMMAND = f"{TOOL_DIRECTORY}/arkhai-inference"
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
    """One run. ``run``, ``clock`` and ``sleep`` are what it does to the world and how long it waits."""

    def __init__(
        self, work: Path = WORK, *, run: Run = subprocess.run,
        clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._work = work
        self._seller = work / SELLER
        self._run = run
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
            ("create the seller", self._create),
            ("render the stack", self._render),
            ("start the seller's stack", self._start_seller),
            ("wait until the stack sells", self._wait_until_selling),
            ("apply a changed sales limit", self._apply_change),
            ("stop the stack in order", self._stop),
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
        self._do(
            "docker", "run", "--detach", "--name", TOOL, "--network", MARKET,
            "--user", f"{os.getuid()}:{os.getgid()}", "--env", "HOME=/tmp",
            "--env", f"UV_TOOL_BIN_DIR={TOOL_DIRECTORY}",
            # Named alone, so the container takes the caller's value where there is one.
            "--env", "UV_HTTP_RETRIES",
            "--volume", f"{self._work}:/work", "--volume", f"{WHEELHOUSE}:/wheels:ro",
            "--entrypoint", "sleep", tool_image(), "infinity",
        )
        self._in_container("/work", "uv", "tool", "install", "--find-links", "/wheels", "arkhai-inference-seller")
        self._in_container("/work", COMMAND, "--version")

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
        self._in_order("docker", "compose", "up", "-d", "--wait")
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

    def _stop(self) -> None:
        self._in_order("docker", "compose", "stop")

    def _in_order(self, *command: str) -> None:
        """Run a command that stops the authority, and require that the meter exited first."""
        # Docker's own clock, which is not this host's where Docker runs in a virtual machine.
        since = self._daemon_time()
        self._do(*command, cwd=self._seller)
        recorded = self._do(
            "docker", "events", "--since", since, "--until", self._daemon_time(), "--format", "{{json .}}",
            "--filter", "type=container", "--filter", "event=die", "--filter", "event=kill",
            "--filter", f"label=com.docker.compose.project={self._project}", capture=True,
        )
        stop = stop_order(recorded.splitlines())
        print(f"The meter exited at              {shown(stop.meter_exited)}")
        print(f"The authority was told to stop at {shown(stop.authority_told)}")

    def _daemon_time(self) -> str:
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
        removals = [self._attempt("docker", "rm", "--force", TOOL)]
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

    def _do(self, *command: str, cwd: Path = REPO_ROOT, capture: bool = False) -> str:
        result = self._command(*command, cwd=cwd, capture=capture)
        if result.returncode != 0:
            raise Failed(f"`{shlex.join(command)}` exited {result.returncode}" + (f": {result.stderr}" if capture else ""))
        return result.stdout if capture else ""

    def _command(self, *command: str, cwd: Path = REPO_ROOT, capture: bool = False) -> subprocess.CompletedProcess:
        return self._run(
            list(command), cwd=cwd, env=host_environment(), text=True, capture_output=capture, check=False,
            timeout=COMMAND_SECONDS,
        )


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
    print("\nThe generated stack started, published its models, took a change and stopped in order.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
