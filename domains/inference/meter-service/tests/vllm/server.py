"""vLLM's CPU server in a container, as the development stack's ``model-server`` runs it.

The image, command, environment and shared memory are read from the stack's
rendered Compose configuration and stated nowhere here, so the meter is verified
against the build and the model the stack names. The container listens on a
loopback port Docker picks, and is removed with everything it downloaded.

vLLM's readiness is polled within a bound: only its health route states that it
serves, and that route is asked, not waited on.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[5]
STACK = ("compose.inference.yml", "compose.inference-local.yml")
SERVICE = "model-server"
#: What the service's definition may state: each is given to the container, or says
#: nothing of how vLLM runs. Another would leave the container unlike the stack's.
GIVEN = {"image", "command", "environment", "shm_size"}
IMMATERIAL = {"profiles", "networks", "restart"}

#: The start downloads the model, loads it and warms it up.
START_SECONDS = 900
POLL_SECONDS = 1
ANSWER_SECONDS = 120


class Unavailable(Exception):
    """vLLM cannot be run here; the message names what is missing."""


@dataclass(frozen=True)
class Definition:
    """The stack's model server, as Compose renders it."""

    image: str
    command: tuple[str, ...]
    environment: dict[str, str]
    shm_size: str

    def option(self, name: str) -> str:
        """The value the command gives ``name``."""
        return self.command[self.command.index(name) + 1]


@dataclass(frozen=True)
class VllmServer:
    """A running vLLM: its address, the model it serves, and what it was started from."""

    base_url: str
    model: str
    context_length: int
    provenance: str

    def prompt_tokens(self, prompt: str) -> int:
        """What vLLM reports ``prompt`` alone to hold, asked unstreamed and without the meter."""
        answer = httpx.post(
            f"{self.base_url}/completions",
            json={"model": self.model, "prompt": prompt, "max_tokens": 1}, timeout=ANSWER_SECONDS,
        )
        return answer.raise_for_status().json()["usage"]["prompt_tokens"]


def definition() -> Definition:
    """The stack's model server, rendered with no variable or environment file naming another build."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith("VLLM_")}
    files = [argument for name in STACK for argument in ("-f", name)]
    rendered = _run(
        "docker", "compose", "--env-file", os.devnull, "--profile", "vllm", *files,
        "config", "--format", "json", SERVICE,
        missing="Docker Compose cannot render the stack", environment=environment,
    )
    service: dict[str, Any] = json.loads(rendered)["services"][SERVICE]
    stated = {name for name, value in service.items() if value is not None}
    if stated != GIVEN | (stated & IMMATERIAL):
        raise Unavailable(
            f"{SERVICE} states {sorted(stated)}, and this harness gives a container {sorted(GIVEN)}"
        )
    return Definition(
        image=service["image"], command=tuple(service["command"]),
        environment=service["environment"], shm_size=service["shm_size"],
    )


@contextlib.contextmanager
def running() -> Iterator[VllmServer]:
    """The stack's model server, answering; its container removed however the block ends."""
    _run("docker", "version", missing="Docker cannot be reached")
    defined = definition()
    architecture = _architecture(defined.image)
    model = f"{defined.option('--model')} at revision {defined.option('--revision')}"
    name = f"arkhai-meter-vllm-{uuid.uuid4().hex[:12]}"
    port = defined.option("--port")
    variables = [argument for pair in defined.environment.items() for argument in ("--env", "=".join(pair))]
    try:
        _run(
            "docker", "run", "--detach", "--name", name, "--publish", f"127.0.0.1::{port}",
            "--shm-size", defined.shm_size, *variables, defined.image, *defined.command,
            missing=f"the container of {defined.image} cannot be started",
        )
        address = _run("docker", "port", name, f"{port}/tcp", missing="the container publishes no port").strip()
        _await_health(name, f"http://{address}/health", model)
        (served,) = httpx.get(f"http://{address}/v1/models", timeout=ANSWER_SECONDS).raise_for_status().json()["data"]
        yield VllmServer(
            base_url=f"http://{address}/v1", model=served["id"], context_length=served["max_model_len"],
            provenance=f"{defined.image} (linux/{architecture}), serving {model}",
        )
    finally:
        subprocess.run(["docker", "rm", "--force", "--volumes", name], capture_output=True, check=False)


def _architecture(image: str) -> str:
    """The architecture of ``image`` as this host holds it, pulled where it holds none."""
    inspect = ("docker", "image", "inspect", "--format", "{{.Architecture}}", image)
    try:
        return _run(*inspect, missing=image).strip()
    except Unavailable:
        _run("docker", "pull", "--quiet", image, missing=f"the image {image} cannot be had")
        return _run(*inspect, missing=f"the image {image} cannot be read").strip()


def _await_health(name: str, url: str, model: str) -> None:
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        state = _run("docker", "inspect", "--format", "{{.State.Status}}", name, missing="the container is gone").strip()
        if state != "running":
            raise Unavailable(f"vLLM could not serve {model}: its container is {state}\n{_last_lines(name)}")
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(url, timeout=POLL_SECONDS).is_success:
                return
        time.sleep(POLL_SECONDS)
    raise Unavailable(f"vLLM was not serving {model} within {START_SECONDS}s\n{_last_lines(name)}")


def _last_lines(name: str) -> str:
    logs = subprocess.run(["docker", "logs", "--tail", "20", name], capture_output=True, text=True, check=False)
    return logs.stdout + logs.stderr


def _run(*command: str, missing: str, environment: dict[str, str] | None = None) -> str:
    try:
        ended = subprocess.run(command, capture_output=True, text=True, check=False, cwd=REPO_ROOT, env=environment)
    except FileNotFoundError:
        raise Unavailable(f"{missing}: no {command[0]} on the path") from None
    if ended.returncode != 0:
        raise Unavailable(f"{missing}: {ended.stderr.strip()}")
    return ended.stdout
