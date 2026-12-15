"""The api-family authority chart renders its profile, credential and routes.

The chart passes ``config`` through as the service's profile, mounted under the
configuration directory, with the two paths it derives from its own mounts: the
signing credential's, always, and the route document's, where there are routes.
Its routes are a map keyed by route identity, rendered into the document's
``routes`` list with each ``capacity.units`` written as a bare integer from the
decimal string the schema admits. The service's migration is the pod's one init
container, and the application states its own command.

Standard library only: values are written as JSON, which is YAML, and Helm
merges an overlay into them key by key. Set ``APICREDITS_SERVICE_PYTHON`` to the
API-credit service environment's interpreter, and ``INFERENCE_SERVICE_PYTHON`` to
the inference service's, to also load a profile and route document rendered for
that service with its own loaders.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import textwrap
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
RELEASE = "rt"
FULLNAME = f"{RELEASE}-api-family-authority"
CREDENTIAL_DIRECTORY = "/run/secrets/arkhai/api-family-authority"
CREDENTIAL_FILE = f"{CREDENTIAL_DIRECTORY}/credential"
ROUTES_FILE = "/etc/arkhai/routes/route-definitions.yaml"
REFUSED = (
    "site_signing_key_file",
    "route_definitions_path",
    "database_url",
    "storefront_admin_key",
    "storefront_admin_key_file",
)
#: A capacity above 2^53, which no float carries exactly.
LARGE_UNITS = "123456789012345678901"

#: The API-credit service as the umbrella's alias states it, with deterministic
#: development principals, never for a public network.
VALUES = {
    "image": {"tag": "apicredits-service"},
    "commands": {
        "migrate": ["apicredits-service-migrate"],
        "serve": ["uvicorn", "apicredits_service.main:app", "--host", "0.0.0.0"],
    },
    "port": 8082,
    "identity": {"credentialSecret": {"name": "authority-identity", "key": "credential"}},
    "config": {
        "trusted_principals": {
            "seller": [{"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}],
            "service": [{"scheme": "ed25519", "identifier": "w75DsOFODAFDR0gVcITNTSeEvG_SRQU9GyTulF2w7IM"}],
        },
    },
}


def _route(units: str = "100", **fields: object) -> dict:
    return {
        "pool_id": "default",
        "capacity": {"units": units},
        "enabled": True,
        "endpoint": {"base_url": "http://sample-app:8085"},
        "resource": {"kind": "api_credits.route.v1", "service": "weather-api"},
        **fields,
    }


def _render(*overlays: dict) -> subprocess.CompletedProcess[str]:
    """Render the chart over ``VALUES``, then each overlay in turn."""
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(CHART)]
        for index, values in enumerate((VALUES, *overlays)):
            path = Path(directory, f"values-{index}.json")
            path.write_text(json.dumps(values), "utf-8")
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _refused_at(rendered: subprocess.CompletedProcess[str], pointer: str) -> None:
    """Refused by the values schema at ``pointer``, however Helm words the rest."""
    assert rendered.returncode != 0, f"{pointer} was accepted"
    assert f"at '{pointer}'" in rendered.stderr, rendered.stderr


def _source(manifest: str, path: str) -> str | None:
    """The rendered document whose ``# Source:`` names the chart's ``path``."""
    for document in manifest.split("\n---\n"):
        if any(line == f"# Source: api-family-authority/templates/{path}" for line in document.splitlines()):
            return document
    return None


def _data(manifest: str, key: str) -> str | None:
    """The block scalar ``key: |`` of the chart's ConfigMap, or ``None``."""
    configmap = _source(manifest, "configmap.yaml")
    assert configmap is not None, "no ConfigMap rendered"
    marker = f"\n  {key}: |\n"
    if marker not in configmap:
        return None
    lines = []
    for line in configmap.split(marker, 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)).strip() + "\n"


def _profile(manifest: str) -> dict:
    profile = _data(manifest, "config-production.yml")
    assert profile is not None, "no profile rendered"
    return json.loads(profile)


def _deployment(manifest: str) -> str:
    deployment = _source(manifest, "deployment.yaml")
    assert deployment is not None, "no Deployment rendered"
    return deployment


def _containers(deployment: str, key: str) -> list[str]:
    """Each container under the pod spec's ``key``, as its rendered text."""
    following = deployment.split(f"\n      {key}:\n", 1)
    assert len(following) == 2, f"the Deployment renders no {key}"
    lines = []
    for line in following[1].splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line)
    return ("\n" + "\n".join(lines)).split("\n        - name: ")[1:]


def _field(container: str, name: str) -> str:
    (line,) = [line for line in container.splitlines() if line.startswith(f"          {name}:")]
    return line.split(":", 1)[1].strip()


def _block(container: str, name: str) -> str:
    """The text of the container's ``name:`` list, without its key line."""
    following = container.split(f"\n          {name}:\n", 1)
    if len(following) != 2:
        return ""
    lines = []
    for line in following[1].splitlines():
        if not line.startswith("            "):
            break
        lines.append(line)
    return "\n".join(lines)


def _mounts(container: str) -> set[str]:
    return {" ".join(entry.split()) for entry in _block(container, "volumeMounts").split("- name: ")[1:]}


def _environment(container: str) -> list[str]:
    return [line.strip().removeprefix("- name: ") for line in _block(container, "env").splitlines()
            if line.strip().startswith("- name: ")]


def _assert_credential(manifest: str, *, secret: str, key: str) -> None:
    """The credential's Secret volume, its mount, and the derived setting, together."""
    deployment = _deployment(manifest)
    (application,) = _containers(deployment, "containers")
    assert f'credential mountPath: "{CREDENTIAL_DIRECTORY}" readOnly: true' in _mounts(application)
    volumes = " ".join(deployment.split("\n      volumes:\n", 1)[1].split())
    assert (
        f'- name: credential secret: secretName: "{secret}" items: - key: "{key}" path: credential'
        in volumes
    ), volumes
    assert _profile(manifest)["site_signing_key_file"] == CREDENTIAL_FILE


def _assert_routes(manifest: str, routes: list[dict] | None) -> None:
    """The route document, its mount, and the derived path: all three present,
    the document holding exactly ``routes``, or all three absent."""
    document = _data(manifest, "route-definitions.yaml")
    mount = f'config mountPath: "{ROUTES_FILE}" subPath: route-definitions.yaml readOnly: true'
    deployment = _deployment(manifest)
    (migration,) = _containers(deployment, "initContainers")
    (application,) = _containers(deployment, "containers")
    profile = _profile(manifest)
    if routes is None:
        assert document is None
        assert mount not in _mounts(application) and mount not in _mounts(migration)
        assert "route_definitions_path" not in profile
        return
    assert document is not None
    assert mount in _mounts(application) and mount in _mounts(migration)
    assert profile["route_definitions_path"] == ROUTES_FILE
    head, *entries = document.splitlines()
    assert head == "routes:"
    assert [json.loads(entry.removeprefix("  - ")) for entry in entries] == routes


def _checksum(manifest: str) -> str:
    (line,) = [line for line in _deployment(manifest).splitlines() if "checksum/config:" in line]
    return line.split("checksum/config:", 1)[1].strip()


# --- the migration, the command and the pod ------------------------------------


def test_the_migration_runs_first_from_the_application_image_over_its_database() -> None:
    """deployment-state "The api-family authority chart renders"."""
    for overlay in ({}, {"routes": {"weather-quota": _route()}}, {"persistence": {"enabled": False}}):
        manifest = _ok(_render(overlay))
        deployment = _deployment(manifest)
        assert "wait-for-" not in manifest
        assert deployment.index("\n      initContainers:\n") < deployment.index("\n      containers:\n")
        (migration,) = _containers(deployment, "initContainers")
        (application,) = _containers(deployment, "containers")
        assert migration.startswith("migrate\n"), migration
        assert json.loads(_field(migration, "command")) == ["apicredits-service-migrate"]
        assert _field(migration, "image") == _field(application, "image") == '"arkhai:apicredits-service"'
        assert _field(migration, "imagePullPolicy") == _field(application, "imagePullPolicy")
        assert _block(migration, "env") == _block(application, "env")
        # The data volume at the application's path and every configuration file
        # the application reads; the credential, which the migration does not read.
        assert "data mountPath: /app/data" in _mounts(migration) & _mounts(application)
        assert _mounts(migration) == {m for m in _mounts(application) if not m.startswith("credential ")}
        # The application states its own command, on the chart's port, so it
        # does not migrate again.
        assert json.loads(_field(application, "command")) == [
            "uvicorn", "apicredits_service.main:app", "--host", "0.0.0.0", "--port", "8082",
        ]
        assert "startupProbe:\n            httpGet:\n              path: /health" in application


def test_the_pod_environment_holds_only_the_resolver_variables() -> None:
    deployment = _deployment(_ok(_render()))
    for container in (*_containers(deployment, "initContainers"), *_containers(deployment, "containers")):
        assert _environment(container) == ["CONFIG_DIRECTORY", "ACTIVE_PROFILES"]
        assert "envFrom" not in container
    assert "\n      enableServiceLinks: false\n" in deployment
    assert "\n  strategy:\n    type: Recreate\n" in deployment


def test_a_command_or_port_the_alias_does_not_state_is_refused_naming_it() -> None:
    for overlay, named in (
        ({"commands": {"migrate": []}}, "commands.migrate"),
        ({"commands": {"serve": []}}, "commands.serve"),
        ({"port": None}, "port"),
        ({"image": {"tag": ""}}, "image.tag"),
    ):
        rendered = _render(overlay)
        assert rendered.returncode != 0, overlay
        assert f"api-family-authority {named} is required" in rendered.stderr, rendered.stderr


def test_a_chart_level_value_removed_by_null_is_refused_naming_it() -> None:
    """The templates read each of these objects' keys, so a `null` that removes
    one is refused by the schema, naming it, rather than failing in a template."""
    for value in ("image", "identity", "service", "persistence"):
        rendered = _render({value: None})
        _refused_at(rendered, "")
        assert f"missing property '{value}'" in rendered.stderr, rendered.stderr
    rendered = _render({"identity": {"credentialSecret": {"name": None}}})
    _refused_at(rendered, "/identity/credentialSecret")
    assert "missing property 'name'" in rendered.stderr, rendered.stderr


def test_a_value_the_chart_does_not_read_is_refused() -> None:
    """A misspelled value would otherwise be dropped silently: `route` renders
    no document, `persistance` leaves the defaults."""
    for misspelled in ("route", "persistance"):
        rendered = _render({misspelled: {}})
        _refused_at(rendered, "")
        assert f"'{misspelled}' not allowed" in rendered.stderr, rendered.stderr


# --- the profile and the credential ----------------------------------------------


def test_the_profile_passes_config_through_with_its_nulls_removed() -> None:
    manifest = _ok(_render({"config": {"log_level": "debug", "time": {"source": None}}}))
    profile = _profile(manifest)

    assert profile == {
        **VALUES["config"],
        "log_level": "debug",
        "time": {},
        "site_signing_key_file": CREDENTIAL_FILE,
    }
    # Written as JSON, so a hex identifier stays a string for a YAML loader.
    assert '"identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"' in _data(manifest, "config-production.yml")


def test_the_credential_mounts_from_its_secret_and_names_its_file() -> None:
    _assert_credential(_ok(_render()), secret="authority-identity", key="credential")
    _assert_credential(
        _ok(_render({"identity": {"credentialSecret": {"name": "other-identity", "key": "seed"}}})),
        secret="other-identity",
        key="seed",
    )


def test_a_release_naming_no_credential_secret_is_refused_naming_the_value() -> None:
    rendered = _render({"identity": {"credentialSecret": {"name": ""}}})

    assert rendered.returncode != 0
    assert "api-family-authority identity.credentialSecret.name is required" in rendered.stderr, rendered.stderr


def test_each_refused_key_is_refused_in_any_spelling_and_as_null() -> None:
    """deployment-state "Authority configuration states a derived key"."""
    for key in REFUSED:
        for spelled in (key, key.upper(), key.title()):
            for value in ("/somewhere", None):
                _refused_at(_render({"config": {spelled: value}}), f"/config/{spelled}")


# --- the routes ---------------------------------------------------------------------


def test_a_route_renders_the_document_its_mount_and_its_path() -> None:
    """deployment-state "A release registers a route"."""
    manifest = _ok(_render({"routes": {"weather-quota": _route()}}))

    _assert_routes(manifest, [{"route_id": "weather-quota", **_route(), "capacity": {"units": 100}}])


def test_an_empty_route_map_renders_no_document_mount_or_path() -> None:
    """deployment-state "A release has no routes"."""
    _assert_routes(_ok(_render()), None)
    _assert_routes(_ok(_render({"routes": {}})), None)


def test_an_overlay_withdrawing_one_route_leaves_every_other_as_it_was() -> None:
    """deployment-state "An overlay withdraws one route"."""
    routes = {"weather-quota": _route(), "news-quota": _route("50", resource={"kind": "api_credits.route.v1", "service": "news-api"})}
    manifest = _ok(_render({"routes": routes}, {"routes": {"weather-quota": {"enabled": False}}}))

    _assert_routes(manifest, [
        {"route_id": "news-quota", **routes["news-quota"], "capacity": {"units": 50}},
        {"route_id": "weather-quota", **_route(), "capacity": {"units": 100}, "enabled": False},
    ])


def test_an_overlay_setting_a_route_to_null_drops_it_from_the_document() -> None:
    """deployment-state "An overlay sets a route to null": the document stops
    naming it, so the authority keeps it as it was."""
    routes = {"weather-quota": _route(), "news-quota": _route("50")}
    manifest = _ok(_render({"routes": routes}, {"routes": {"news-quota": None}}))
    _assert_routes(manifest, [{"route_id": "weather-quota", **_route(), "capacity": {"units": 100}}])

    only = _ok(_render({"routes": {"weather-quota": _route()}}, {"routes": {"weather-quota": None}}))
    _assert_routes(only, None)


def test_units_are_written_as_bare_integers_with_every_digit() -> None:
    """deployment-state "A route's capacity exceeds 2^53": the exact digits,
    unquoted, and a small one an integer, never a float."""
    manifest = _ok(_render({"routes": {"large": _route(LARGE_UNITS), "small": _route("100")}}))
    document = _data(manifest, "route-definitions.yaml")

    assert f'"capacity":{{"units":{LARGE_UNITS}}}' in document
    assert '"capacity":{"units":100}' in document
    assert "100.0" not in document and "e+" not in document
    _assert_routes(manifest, [
        {"route_id": "large", **_route(), "capacity": {"units": int(LARGE_UNITS)}},
        {"route_id": "small", **_route(), "capacity": {"units": 100}},
    ])


def test_units_that_are_not_a_decimal_string_are_refused() -> None:
    """deployment-state "A route's units is not a decimal string"; a leading
    zero is refused too, which a YAML loader may read as octal."""
    for units in (100, "1e3", "12a", "-1", " 7", "", "007"):
        _refused_at(_render({"routes": {"weather-quota": _route(units)}}), "/routes/weather-quota/capacity/units")


def test_a_route_stating_its_own_route_id_is_refused() -> None:
    """A route's identity is its key, so an entry stating another is refused
    rather than silently replaced."""
    _refused_at(_render({"routes": {"weather-quota": _route(route_id="other")}}), "/routes/weather-quota/route_id")


def test_editing_one_route_changes_the_deployments_checksum() -> None:
    """deployment-state "A release edits one route": the pod is replaced, and
    the authority applies the edited document at its start."""
    before = _ok(_render({"routes": {"weather-quota": _route()}}))
    after = _ok(_render({"routes": {"weather-quota": _route("200")}}))

    assert _checksum(before) != _checksum(after)


# --- the Service, the volume, and the test --------------------------------------------


def test_the_service_is_cluster_internal_and_no_ingress_renders() -> None:
    manifest = _ok(_render())
    service = _source(manifest, "service.yaml")

    assert service is not None and "\n  type: ClusterIP\n" in service
    assert "\n      port: 8082\n" in service
    assert "kind: Ingress" not in manifest
    assert "\n  type: NodePort\n" in _source(_ok(_render({"service": {"type": "NodePort"}})), "service.yaml")


def test_the_data_volume_honours_persistence() -> None:
    retained = _ok(_render())
    assert "helm.sh/resource-policy: keep" in _source(retained, "pvc.yaml")
    assert f'claimName: "{FULLNAME}-data"' in _deployment(retained)

    released = _ok(_render({"persistence": {"retainOnUninstall": False}}))
    assert "helm.sh/resource-policy" not in _source(released, "pvc.yaml")

    claimed = _ok(_render({"persistence": {"existingClaim": "authority-data"}}))
    assert _source(claimed, "pvc.yaml") is None
    assert 'claimName: "authority-data"' in _deployment(claimed)

    ephemeral = _ok(_render({"persistence": {"enabled": False}}))
    assert _source(ephemeral, "pvc.yaml") is None
    assert "emptyDir: {}" in _deployment(ephemeral)


def test_the_health_test_pod_carries_no_workload_selector_label() -> None:
    test = _source(_ok(_render()), "tests/health-test.yaml")

    assert test is not None
    assert '"helm.sh/hook": test' in test
    assert "app.kubernetes.io/component: test" in test
    assert "app.kubernetes.io/name" not in test
    assert f'"http://{FULLNAME}:8082/health"' in test


# --- the service's own loaders --------------------------------------------------------

_LOAD = """
import json, os, sys, tempfile
from pathlib import Path

profile, document, large = json.loads(sys.stdin.read())
for name in [name for name in os.environ if name.startswith("APICREDITS_")]:
    del os.environ[name]
with tempfile.TemporaryDirectory() as directory:
    Path(directory, "config-production.yml").write_text(profile)
    os.environ["CONFIG_DIRECTORY"] = directory
    os.environ["ACTIVE_PROFILES"] = "production"
    os.chdir(directory)
    from apicredits_service.config import settings
    from market_site.identity import resolve_trusted_principals

    assert settings.site_signing_key_file == "{credential}", settings.site_signing_key_file
    assert settings.resolved_route_definitions_path == Path("{routes}").resolve()
    assert settings.authenticated_requests.recorded_outcome_retention_seconds == 86400
    assert settings.configured_time_source is None
    trusted = resolve_trusted_principals(settings.trusted_principals)
    assert sorted(trusted) == ["seller", "service"], trusted
    seller = trusted["seller"].identities[0].identifier
    assert seller == "0x90f79bf6eb2c4f870365e785982e1f101e93b906", seller

from arkhai_api_authority.routes import parse_route_definitions

routes, problems = parse_route_definitions(document)
assert not problems, problems
assert [route.route_id for route in routes] == ["large", "weather-quota"]
assert routes[0].capacity.units == int(large), routes[0].capacity.units
assert routes[1].capacity.units == 100 and routes[1].enabled is True
""".replace("{credential}", CREDENTIAL_FILE).replace("{routes}", ROUTES_FILE)


def test_the_service_loads_the_rendered_profile_and_route_document() -> None:
    """The render proves the chart emits what it was given; the service's own
    configuration module, which resolves its settings and their typed
    accessors, and its route parser, which validates each route strictly,
    prove the service reads it, the large capacity as that exact integer. The
    credential the profile names is not read: no Secret is mounted here."""
    manifest = _ok(_render({"routes": {"weather-quota": _route(), "large": _route(LARGE_UNITS)}}))
    python = os.environ.get("APICREDITS_SERVICE_PYTHON")
    if not python:
        print("skip: APICREDITS_SERVICE_PYTHON unset; the API-credit service's loaders did not run")
        return
    payload = json.dumps([_data(manifest, "config-production.yml"), _data(manifest, "route-definitions.yaml"), LARGE_UNITS])
    loaded = subprocess.run(
        [python, "-I", "-c", _LOAD], input=payload, capture_output=True, text=True, timeout=60, check=False,
    )
    assert loaded.returncode == 0, loaded.stderr


#: The inference service as the umbrella's alias states it, over ``VALUES``, with
#: the storefront and the meter its trusted principals; development values.
INFERENCE = {
    "image": {"tag": "inference-service"},
    "commands": {
        "migrate": ["inference-service-migrate"],
        "serve": ["uvicorn", "inference_service.main:app", "--host", "0.0.0.0"],
    },
    "port": 8086,
    "config": {
        "trusted_principals": {
            "seller": [{"scheme": "eip191", "identifier": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"}],
            "service": [{"scheme": "ed25519", "identifier": "GcnG2XF1S1o-Pg8sUvaKY6tliGFrTjRMCQj1-Ew8-U8"}],
        },
        "metering": {"hold_seconds": 900},
    },
    "routes": {"stub-instruct-quota": _route(
        LARGE_UNITS,
        endpoint={"base_url": "https://inference.example/v1"},
        resource={
            "kind": "inference.route.v1", "model_id": "arkhai/stub-instruct",
            "served_model_name": "stub-instruct", "artifact_ref": "dev://arkhai/stub-instruct",
            "api_style": "openai.v1", "context_length": 8192, "quantization": "none",
            "architecture": {"modality": "text->text", "instruct_type": "chat"},
            "supported_parameters": ["max_tokens", "stream"], "provenance": "self-hosted",
        },
    )},
}

_LOAD_INFERENCE = """
import json, os, sys, tempfile
from pathlib import Path

profile, document = json.loads(sys.stdin.read())
for name in [name for name in os.environ if name.startswith("INFERENCE_")]:
    del os.environ[name]
with tempfile.TemporaryDirectory() as directory:
    Path(directory, "config-production.yml").write_text(profile)
    os.environ["CONFIG_DIRECTORY"] = directory
    os.environ["ACTIVE_PROFILES"] = "production"
    os.chdir(directory)
    from arkhai_api_authority.routes import parse_route_definitions
    from inference_service.config import CAPACITY_PROFILE, settings
    from market_site.identity import resolve_trusted_principals

    routes, problems = parse_route_definitions(document)
    print(json.dumps({
        "credential": settings.site_signing_key_file,
        "routes_file": settings.route_definitions_path,
        "hold_seconds": settings.metering.hold_seconds,
        "principals": {role: [identity.identifier for identity in trusted.identities]
                       for role, trusted in resolve_trusted_principals(settings.trusted_principals).items()},
        "problems": [str(problem) for problem in problems],
        "routes": [[route.route_id, str(route.capacity.units),
                    CAPACITY_PROFILE.route_resource.model_validate(route.resource).served_model_name]
                   for route in routes],
    }))
"""


def test_the_inference_service_loads_the_profile_and_route_document_rendered_for_it() -> None:
    """The inference service's configuration module reads the profile, its typed
    metering section included; the family's route parser, and the inference
    domain's own model of a route's resource, read the document. The credential
    the profile names is not read: no Secret is mounted here."""
    manifest = _ok(_render(INFERENCE))
    python = os.environ.get("INFERENCE_SERVICE_PYTHON")
    if not python:
        print("skip: INFERENCE_SERVICE_PYTHON unset; the inference service's loaders did not run")
        return
    loaded = subprocess.run(
        [python, "-I", "-c", _LOAD_INFERENCE],
        input=json.dumps([_data(manifest, "config-production.yml"), _data(manifest, "route-definitions.yaml")]),
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert loaded.returncode == 0, loaded.stderr
    trusted = INFERENCE["config"]["trusted_principals"]
    assert json.loads(loaded.stdout.splitlines()[-1]) == {
        "credential": CREDENTIAL_FILE,
        "routes_file": ROUTES_FILE,
        "hold_seconds": 900,
        "principals": {role: [identity["identifier"] for identity in trusted[role]] for role in trusted},
        "problems": [],
        "routes": [["stub-instruct-quota", LARGE_UNITS, "stub-instruct"]],
    }


if __name__ == "__main__":
    test_the_migration_runs_first_from_the_application_image_over_its_database()
    test_the_pod_environment_holds_only_the_resolver_variables()
    test_a_command_or_port_the_alias_does_not_state_is_refused_naming_it()
    test_a_chart_level_value_removed_by_null_is_refused_naming_it()
    test_a_value_the_chart_does_not_read_is_refused()
    test_the_profile_passes_config_through_with_its_nulls_removed()
    test_the_credential_mounts_from_its_secret_and_names_its_file()
    test_a_release_naming_no_credential_secret_is_refused_naming_the_value()
    test_each_refused_key_is_refused_in_any_spelling_and_as_null()
    test_a_route_renders_the_document_its_mount_and_its_path()
    test_an_empty_route_map_renders_no_document_mount_or_path()
    test_an_overlay_withdrawing_one_route_leaves_every_other_as_it_was()
    test_an_overlay_setting_a_route_to_null_drops_it_from_the_document()
    test_units_are_written_as_bare_integers_with_every_digit()
    test_units_that_are_not_a_decimal_string_are_refused()
    test_a_route_stating_its_own_route_id_is_refused()
    test_editing_one_route_changes_the_deployments_checksum()
    test_the_service_is_cluster_internal_and_no_ingress_renders()
    test_the_data_volume_honours_persistence()
    test_the_health_test_pod_carries_no_workload_selector_label()
    test_the_service_loads_the_rendered_profile_and_route_document()
    test_the_inference_service_loads_the_profile_and_route_document_rendered_for_it()
    print("api-family authority chart render checks passed")
