"""Hold the Compose file an inference seller runs to what it promises a seller.

`arkhai-inference render` writes that one file, unaltered, for every seller, and
gives its variables their values in the `.env` beside it. Compose itself reads
it here beside a stand-in `.env`; nothing is started. The file is held to the
domain's own stack where the two name one thing, and to the order of stopping,
the bindings, the environments and the volumes a seller's running stack rests
on. See openspec/specs/deployment-state/spec.md.

The market a generated stack is proved in, `compose.inference-seller.yml` over the
domain's stack, is read here too, for the model stub's controls.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGED = REPO_ROOT / "domains/inference/seller/src/arkhai_inference_seller/compose.yml"
AUTHORITY_DEFAULTS = REPO_ROOT / "domains/inference/service/src/inference_service/settings.toml"

AUTHORITY, METER, STOREFRONT = "inference-service", "inference-meter", "inference-storefront"
DIGESTS = {
    AUTHORITY: "SELLER_AUTHORITY_DIGEST",
    METER: "SELLER_METER_DIGEST",
    STOREFRONT: "SELLER_STOREFRONT_DIGEST",
}
#: A stand-in for what `render` writes, every variable of the file among them.
VALUES = {
    "COMPOSE_PROJECT_NAME": "a-seller-3f9a1c",
    "SELLER_AUTHORITY_IMAGE": "images.example/arkhai:inference-service-1.2.3",
    "SELLER_METER_IMAGE": "images.example/arkhai:inference-meter-1.2.3",
    "SELLER_STOREFRONT_IMAGE": "images.example/arkhai:inference-storefront-1.2.3",
    "SELLER_METER_LISTEN": "127.0.0.1:8105",
    "SELLER_STOREFRONT_LISTEN": "127.0.0.1:8103",
    **{name: "0" * 64 for name in DIGESTS.values()},
}


def _compose(directory: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        # CI's packaging job sets COMPOSE_REQUIRED=1, where a skip is a failure.
        if os.environ.get("COMPOSE_REQUIRED") == "1":
            pytest.fail("Docker Compose is required for deployment rendering")
        pytest.skip("Docker Compose is required for deployment rendering")
    # A variable of this process would outrank the file beside the stack.
    environment = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("SELLER_", "COMPOSE_")) and key != "IMAGE_SUFFIX"
    }
    return subprocess.run(
        [*command, *arguments], cwd=directory, env=environment, capture_output=True, text=True, check=False,
    )


def _ok(result: subprocess.CompletedProcess[str]) -> str:
    assert result.returncode == 0, result.stderr
    return result.stdout


def _seller(directory: Path, **changed: str) -> Path:
    """A seller's directory as far as Compose reads it to say what it would run."""
    (directory / "secrets").mkdir(parents=True)
    (directory / "compose.yml").write_bytes(PACKAGED.read_bytes())
    (directory / "secrets/inference-storefront.env").write_text("ARKHAI_IDENTITY_CREDENTIAL=stand-in\n")
    _state(directory, {**VALUES, **changed})
    return directory


def _state(directory: Path, values: dict[str, str]) -> None:
    (directory / ".env").write_text("".join(f"{name}={value}\n" for name, value in values.items()))


def _stack(directory: Path) -> dict:
    return json.loads(_ok(_compose(directory, "config", "--format", "json")))


@pytest.fixture(scope="module")
def stack(tmp_path_factory) -> dict:
    return _stack(_seller(tmp_path_factory.mktemp("sellers") / "seller"))


@pytest.fixture(scope="module")
def domain() -> dict:
    """The domain's own stack with its development overlay, which binds the files its services read."""
    rendered = _compose(
        REPO_ROOT, "-f", "compose.inference.yml", "-f", "compose.inference-local.yml", "config", "--format", "json",
    )
    return json.loads(_ok(rendered))["services"]


def _targets(service: dict) -> dict[str, str]:
    """Each mounted container path, and the named volume there, or "" for a file."""
    return {
        mount["target"]: mount["source"] if mount["type"] == "volume" else "" for mount in service.get("volumes", [])
    }


# --- what it runs ------------------------------------------------------------------------


def test_it_runs_the_sellers_three_services_from_the_images_the_domains_stack_runs(stack, domain) -> None:
    assert set(stack["services"]) == {AUTHORITY, METER, STOREFRONT}
    for name, service in stack["services"].items():
        assert domain[name]["image"] == f"arkhai:{name}"
        assert service["image"] == f"images.example/arkhai:{name}-1.2.3"


def test_its_container_ports_and_shared_mount_paths_are_the_domains(stack, domain) -> None:
    shared = {
        AUTHORITY: {
            "/app/data": "inference-service-data",
            "/run/secrets/arkhai/inference-service/credential": "",
            "/etc/arkhai/routes.yaml": "",
        },
        METER: {"/run/secrets/arkhai/meter-identity": ""},
        STOREFRONT: {"/app/data": "inference-storefront-data", "/etc/arkhai/storefront.secrets.toml": ""},
    }
    # What only this file mounts: the profiles and the document `render` writes.
    own = {
        AUTHORITY: {"/app/config/config-production.yml": ""},
        METER: {"/app/config/config-production.yml": ""},
        STOREFRONT: {"/etc/arkhai/storefront.json": ""},
    }
    for name, service in stack["services"].items():
        assert _targets(service) == shared[name] | own[name]
        assert shared[name].items() <= _targets(domain[name]).items()
    for name in (METER, STOREFRONT):
        assert [port["target"] for port in stack["services"][name]["ports"]] == [
            port["target"] for port in domain[name]["ports"]
        ]


def test_every_file_is_mounted_read_only(stack) -> None:
    for service in stack["services"].values():
        for mount in service["volumes"]:
            assert mount["type"] == "volume" or mount["read_only"] is True, mount


def test_a_container_is_given_only_what_selects_its_configuration(stack) -> None:
    resolver = {"CONFIG_DIRECTORY": "/app/config", "ACTIVE_PROFILES": "production"}

    assert {name: service["environment"] for name, service in stack["services"].items()} == {
        AUTHORITY: resolver,
        METER: resolver,
        # Beside its signing credential, which the configuration loader never reads.
        STOREFRONT: {"XDG_CONFIG_HOME": "/etc", "ARKHAI_IDENTITY_CREDENTIAL": "stand-in"},
    }


def test_a_value_the_seller_must_give_has_no_fallback(tmp_path) -> None:
    directory = _seller(tmp_path / "seller")
    read = set(re.findall(r"\$\{([A-Z_]+)", PACKAGED.read_text()))
    assert read == set(VALUES) - {"COMPOSE_PROJECT_NAME"}

    for missing in read:
        _state(directory, {name: value for name, value in VALUES.items() if name != missing})
        refused = _compose(directory, "config", "--quiet")
        assert refused.returncode != 0 and missing in refused.stderr, missing


def test_a_model_server_on_the_host_itself_can_be_named(stack) -> None:
    """The host's own name resolves in the meter's container, where Linux's Docker does not add it."""
    hosts = {name: service.get("extra_hosts", []) for name, service in stack["services"].items()}

    assert hosts == {AUTHORITY: [], METER: ["host.docker.internal=host-gateway"], STOREFRONT: []}


def test_each_service_asks_for_the_platform_its_image_is_built_for(stack) -> None:
    dockerfiles = {AUTHORITY: "service", METER: "meter-service", STOREFRONT: "storefront"}
    for name, project in dockerfiles.items():
        dockerfile = (REPO_ROOT / "domains/inference" / project / "Dockerfile").read_text(encoding="utf-8")
        assert set(re.findall(r"^FROM --platform=(\S+)", dockerfile, re.MULTILINE)) == {
            stack["services"][name]["platform"]
        }


# --- how it stops and changes ------------------------------------------------------------


def test_only_the_meter_depends_on_a_service_and_waits_for_no_readiness(stack) -> None:
    depends = {name: service.get("depends_on", {}) for name, service in stack["services"].items()}

    assert depends == {
        AUTHORITY: {},
        # Compose stops a dependent first, and with `restart` when it replaces what it depends on too.
        METER: {AUTHORITY: {"condition": "service_started", "restart": True, "required": True}},
        STOREFRONT: {},
    }


def test_a_stopping_meter_outlasts_the_authoritys_usage_hold(stack) -> None:
    hold = tomllib.loads(AUTHORITY_DEFAULTS.read_text(encoding="utf-8"))["metering"]["hold_seconds"]
    (minutes, seconds) = re.fullmatch(
        r"(?:(\d+)m)?(?:(\d+)s)?", stack["services"][METER]["stop_grace_period"]
    ).groups(default="0")

    assert 60 * int(minutes) + int(seconds) > hold


def _hashes(directory: Path) -> dict[str, str]:
    """What Compose compares with a running container's to decide whether to replace it."""
    return dict(line.split() for line in _ok(_compose(directory, "config", "--hash", "*")).splitlines())


@pytest.mark.parametrize("service", sorted(DIGESTS))
def test_a_changed_configuration_replaces_its_services_container_and_no_other(tmp_path, service) -> None:
    directory = _seller(tmp_path / "seller")
    before = _hashes(directory)
    assert set(before) == {AUTHORITY, METER, STOREFRONT}

    _state(directory, {**VALUES, DIGESTS[service]: "1" * 64})

    after = _hashes(directory)
    assert {name for name in after if after[name] != before[name]} == {service}


# --- where it answers, and where it keeps its databases ----------------------------------


def _bindings(stack: dict) -> dict[str, list[tuple[str | None, str]]]:
    return {
        name: [(port.get("host_ip"), port["published"]) for port in service.get("ports", [])]
        for name, service in stack["services"].items()
    }


def test_the_storefront_and_the_meter_answer_on_the_stated_address_alone(stack, tmp_path) -> None:
    assert _bindings(stack) == {
        AUTHORITY: [],
        METER: [("127.0.0.1", "8105")],
        STOREFRONT: [("127.0.0.1", "8103")],
    }

    stated = _seller(tmp_path / "seller", SELLER_STOREFRONT_LISTEN="[::1]:9000", SELLER_METER_LISTEN="192.0.2.1:9001")

    assert _bindings(_stack(stated)) == {
        AUTHORITY: [],
        METER: [("192.0.2.1", "9001")],
        STOREFRONT: [("::1", "9000")],
    }


def test_the_databases_are_the_projects_and_not_the_directorys(stack, tmp_path) -> None:
    def volumes(rendered: dict) -> set[str]:
        return {volume["name"] for volume in rendered["volumes"].values()}

    directory = _seller(tmp_path / "before")
    assert volumes(_stack(directory)) == volumes(stack)
    assert len(volumes(stack)) == 2

    renamed = _stack(directory.rename(tmp_path / "elsewhere"))
    another = _stack(_seller(tmp_path / "another", COMPOSE_PROJECT_NAME="a-seller-77c0de"))

    assert volumes(renamed) == volumes(stack)
    assert volumes(another).isdisjoint(volumes(stack))


# --- the market it is proved in ----------------------------------------------------------


def test_the_market_gives_the_model_stub_the_committed_control_token() -> None:
    """The stub serves the controls that hold a stream only where it is given their token."""
    rendered = _compose(
        REPO_ROOT, "-f", "compose.inference.yml", "-f", "compose.inference-seller.yml", "config", "--format", "json",
    )
    stub = json.loads(_ok(rendered))["services"]["model-stub"]

    assert set(stub["environment"]) == {"MODEL_STUB_MODEL", "MODEL_STUB_CONTROL_TOKEN_FILE"}
    (bind,) = stub["volumes"]
    assert bind["target"] == stub["environment"]["MODEL_STUB_CONTROL_TOKEN_FILE"]
    assert bind["source"] == str(REPO_ROOT / "dev-env/identities/model-stub-control-token")
    assert bind["read_only"] is True
