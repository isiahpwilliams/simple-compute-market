"""The inference meter's chart renders its profile, credentials, routes and shutdown.

The chart passes ``config`` through as the meter's profile, mounted under the
configuration directory, and writes into it what it derives: the signing
credential's path, in the authority section, and the routes, from a map keyed by
route identity, each with its model server's credential's path where it names one.
The meter keeps no state, so the pod has no init container and no volume claim.

Standard library only: values are written as JSON, which is YAML, and Helm merges
an overlay into them key by key. Set ``INFERENCE_METER_PYTHON`` to the meter
environment's interpreter to also load a rendered profile with the meter's own
loader.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import threading
import tomllib
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]
#: The inference authority's packaged settings, its default usage hold among them.
AUTHORITY_SETTINGS = UMBRELLA.parent / "domains/inference/service/src/inference_service/settings.toml"
RELEASE = "rt"
FULLNAME = f"{RELEASE}-inference-meter"
SECRETS_DIRECTORY = "/run/secrets/arkhai/inference-meter"
CREDENTIAL_FILE = f"{SECRETS_DIRECTORY}/credential"
PRINCIPAL = {"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}
PLAIN = "stub-embed-quota"
KEYED = "stub-instruct-quota"

#: A release's meter: one route calling its model server with a credential and one
#: without, and a deterministic development principal, never for a public network.
VALUES = {
    "identity": {"credentialSecret": {"name": "meter-identity"}},
    "config": {"authority": {"service_url": "http://authority:8086", "principals": [PRINCIPAL]}},
    "routes": {
        KEYED: {
            "upstream_base_url": "http://model-server:8000/v1",
            "continuous_usage": True,
            "credentialSecret": {"name": "model-server-key", "key": "api-key"},
        },
        PLAIN: {"upstream_base_url": "http://embedder:8000/v1"},
    },
}


def _helm(chart: Path, *values: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(chart)]
        for index, document in enumerate(values):
            path = Path(directory, f"values-{index}.json")
            path.write_text(json.dumps(document), "utf-8")
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _render(*overlays: dict) -> subprocess.CompletedProcess[str]:
    """Render the chart over ``VALUES``, then each overlay in turn."""
    return _helm(CHART, VALUES, *overlays)


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _refused_at(rendered: subprocess.CompletedProcess[str], pointer: str) -> None:
    """Refused by the values schema at ``pointer``, however Helm words the rest."""
    assert rendered.returncode != 0, f"{pointer} was accepted"
    assert f"at '{pointer}'" in rendered.stderr, rendered.stderr


def _refused_saying(rendered: subprocess.CompletedProcess[str], message: str) -> None:
    assert rendered.returncode != 0, f"accepted, not refused with: {message}"
    assert message in rendered.stderr, rendered.stderr


def _source(manifest: str, path: str) -> str:
    """The rendered document whose ``# Source:`` names the chart's ``path``."""
    (document,) = [document for document in manifest.split("\n---\n")
                   if f"# Source: inference-meter/templates/{path}" in document.splitlines()]
    return document


def _scalar(document: str, marker: str) -> str:
    """The block scalar following the line ``marker``, dedented."""
    lines = document.split(f"\n{marker}\n", 1)[1].splitlines()
    depth = len(lines[0]) - len(lines[0].lstrip())
    block = []
    for line in lines:
        if line.strip() and not line.startswith(" " * depth):
            break
        block.append(line)
    return textwrap.dedent("\n".join(block)).strip() + "\n"


def _profile(manifest: str) -> dict:
    return json.loads(_scalar(_source(manifest, "configmap.yaml"), "  config-production.yml: |"))


def _deployment(manifest: str) -> str:
    return _source(manifest, "deployment.yaml")


def _flat(text: str) -> str:
    """``text`` without its comments, every run of whitespace one space."""
    return " ".join(" ".join(line for line in text.splitlines() if not line.lstrip().startswith("#")).split())


def _credentials(manifest: str) -> dict[str, tuple[str, str]]:
    """Each file the credentials volume puts in the container, to the Secret and key it holds."""
    deployment = _flat(_deployment(manifest))
    (directory,) = re.findall(r'- name: credentials mountPath: "([^"]+)" readOnly: true', deployment)
    _, volume = deployment.split("- name: credentials projected: sources: ", 1)
    found = re.findall(r'- secret: name: "([^"]+)" items: - key: "([^"]+)" path: (\S+)', volume)
    assert len(found) == volume.count("- secret:"), volume
    return {f"{directory}/{path}": (secret, key) for secret, key, path in found}


def _upstream_file(route_id: str) -> str:
    return f"{SECRETS_DIRECTORY}/upstream/{hashlib.sha256(route_id.encode()).hexdigest()}"


def _assert_credentials(manifest: str, *, signing: tuple[str, str], routes: dict[str, tuple[str, str] | None]) -> None:
    """The profile names the signing credential's file, and each route's where it has
    one, and the mounted volume holds exactly the files the profile names."""
    profile = _profile(manifest)
    expected = {CREDENTIAL_FILE: signing}
    assert profile["authority"]["identity_credential_file"] == CREDENTIAL_FILE
    stated = {route["route_id"]: route for route in profile["routes"]}
    assert list(stated) == sorted(routes)
    for route_id, secret in routes.items():
        assert "credentialSecret" not in stated[route_id]
        if secret is None:
            assert "upstream_credential_file" not in stated[route_id]
            continue
        assert stated[route_id]["upstream_credential_file"] == _upstream_file(route_id)
        expected[_upstream_file(route_id)] = secret
    assert _credentials(manifest) == expected


def _checksum(manifest: str) -> str:
    (line,) = [line for line in _deployment(manifest).splitlines() if "checksum/config:" in line]
    return line.split("checksum/config:", 1)[1].strip()


def _number(deployment: str, name: str) -> int:
    (value,) = re.findall(rf"^\s+{name}: (\S+)$", deployment, re.MULTILINE)
    return int(value)


def _spellings(key: str) -> tuple[str, ...]:
    return (key, key.upper(), key.title())


# --- the pod ----------------------------------------------------------------------


def test_the_pod_keeps_no_state_and_waits_on_nothing() -> None:
    """deployment-state "The inference meter chart renders"."""
    manifest = _ok(_render())
    deployment = _deployment(manifest)

    assert "initContainers" not in deployment and "wait-for-" not in manifest
    assert "PersistentVolumeClaim" not in manifest and "persistentVolumeClaim" not in manifest
    assert "kind: Ingress" not in manifest
    # Kubernetes' default, the rolling update.
    assert "strategy:" not in deployment
    assert "\n      enableServiceLinks: false\n" in deployment
    assert '\n          image: "arkhai:inference-meter"\n' in deployment


def test_the_meter_listens_on_the_port_its_service_exposes() -> None:
    for overlay, port in (({}, 8090), ({"port": 9443}, 9443)):
        manifest = _ok(_render(overlay))
        (command,) = [line.split(":", 1)[1] for line in _deployment(manifest).splitlines()
                      if line.startswith("          command:")]
        assert json.loads(command) == [
            "uvicorn", "--factory", "inference_meter_service.main:configured_app",
            "--host", "0.0.0.0", "--port", str(port),
        ]
        assert f"- name: http containerPort: {port} " in _flat(_deployment(manifest))
        service = _source(manifest, "service.yaml")
        assert f"\n      port: {port}\n      targetPort: http\n" in service
        assert "\n  type: ClusterIP\n" in service


def test_the_environment_holds_only_the_resolver_variables() -> None:
    deployment = _flat(_deployment(_ok(_render())))

    assert ('env: - name: CONFIG_DIRECTORY value: "/app/config" - name: ACTIVE_PROFILES value: production '
            "volumeMounts:") in deployment
    assert "envFrom" not in deployment
    assert ('- name: config mountPath: "/app/config/config-production.yml" subPath: config-production.yml '
            "readOnly: true") in deployment
    assert f'- name: config configMap: name: "{FULLNAME}-config"' in deployment


def test_only_readiness_asks_the_meters_health() -> None:
    """deployment-state "The inference meter starts before its authority": the
    meter's port opens without its authority, and its health answers 503."""
    deployment = _flat(_deployment(_ok(_render())))

    assert "startupProbe: tcpSocket: port: http " in deployment
    assert "livenessProbe: tcpSocket: port: http " in deployment
    assert "readinessProbe: httpGet: path: /health port: http " in deployment
    assert deployment.count("/health") == 1


def test_a_stopping_pod_drains_before_its_meter_is_told_to_stop() -> None:
    for overlay, drain, grace in (
        ({}, 10, 660),
        ({"drainSeconds": 25, "terminationGracePeriodSeconds": 1275}, 25, 1275),
        ({"drainSeconds": 0}, 0, 660),
    ):
        deployment = _deployment(_ok(_render(overlay)))
        assert f'lifecycle: preStop: exec: command: ["sleep", "{drain}"]' in _flat(deployment)
        assert _number(deployment, "terminationGracePeriodSeconds") == grace


def test_the_default_grace_period_outlasts_the_authoritys_hold_and_the_drain() -> None:
    """A request the meter reserved, and its settle, ends within the hold, which
    the pod's grace period must outlast from when its drain began."""
    hold = tomllib.loads(AUTHORITY_SETTINGS.read_text("utf-8"))["metering"]["hold_seconds"]
    deployment = _deployment(_ok(_render()))
    (drain,) = re.findall(r'\["sleep", "(\d+)"\]', deployment)

    assert _number(deployment, "terminationGracePeriodSeconds") - hold > int(drain)


def test_the_replica_count_may_be_zero() -> None:
    """deployment-state "The meter is drained before its authority restarts"."""
    for count in (0, 1, 3):
        assert _number(_deployment(_ok(_render({"replicaCount": count}))), "replicas") == count
    assert _number(_deployment(_ok(_render())), "replicas") == 1


# --- the profile and the credentials --------------------------------------------------


def test_the_profile_passes_config_through_with_its_nulls_removed() -> None:
    manifest = _ok(_render({"config": {"log_level": "debug", "time": {"source": None},
                                       "market": {"storefront_url": "http://storefront:8000"}}}))

    assert _profile(manifest) == {
        "log_level": "debug",
        "time": {},
        "market": {"storefront_url": "http://storefront:8000"},
        "authority": {**VALUES["config"]["authority"], "identity_credential_file": CREDENTIAL_FILE},
        "routes": [
            {"route_id": PLAIN, "upstream_base_url": "http://embedder:8000/v1"},
            {"route_id": KEYED, "upstream_base_url": "http://model-server:8000/v1", "continuous_usage": True,
             "upstream_credential_file": _upstream_file(KEYED)},
        ],
    }
    # Written as JSON, so a hex identifier stays a string for a YAML loader.
    assert f'"identifier": "{PRINCIPAL["identifier"]}"' in _source(manifest, "configmap.yaml")


def test_each_credential_mounts_where_the_profile_names_it() -> None:
    """deployment-state "A release configures a route with a credential" and "A
    route names no credential"."""
    _assert_credentials(
        _ok(_render()), signing=("meter-identity", "credential"),
        routes={KEYED: ("model-server-key", "api-key"), PLAIN: None},
    )
    _assert_credentials(
        _ok(_render({
            "identity": {"credentialSecret": {"name": "other-identity", "key": "seed"}},
            "routes": {KEYED: {"credentialSecret": None},
                       "another/route": {"upstream_base_url": "http://other:8000/v1",
                                         "credentialSecret": {"name": "other-key", "key": "token"}}},
        })),
        signing=("other-identity", "seed"),
        routes={KEYED: None, PLAIN: None, "another/route": ("other-key", "token")},
    )


def test_the_credentials_path_is_written_in_the_authority_section_as_config_spells_it() -> None:
    """deployment-state "A release spells the authority section otherwise"."""
    for spelled in ("Authority", "AUTHORITY"):
        profile = _profile(_ok(_render({"config": {"authority": None, spelled: VALUES["config"]["authority"]}})))
        assert [key for key in profile if key.lower() == "authority"] == [spelled]
        assert profile[spelled] == {**VALUES["config"]["authority"], "identity_credential_file": CREDENTIAL_FILE}


def test_an_authority_section_stated_in_two_spellings_is_refused() -> None:
    _refused_saying(_render({"config": {"Authority": {"request_timeout_seconds": 5}}}),
                    'inference-meter config states both "Authority" and "authority"; state one')


def test_a_derived_or_secret_setting_is_refused_in_any_spelling_and_as_null() -> None:
    """deployment-state "A release states a derived or secret setting"."""
    for value in ("/somewhere", None):
        for spelled in _spellings("routes"):
            _refused_at(_render({"config": {spelled: value}}), f"/config/{spelled}")
        for section, key in (("authority", "identity_credential_file"), ("time", "control_token")):
            for spelled in _spellings(key):
                _refused_at(_render({"config": {section: {spelled: value}}}), f"/config/{section}/{spelled}")
            _refused_at(_render({"config": {section.upper(): {key: value}}}), f"/config/{section.upper()}/{key}")
            # The meter's loader reads a key joined by either as the nested setting.
            for joined in (f"{section}.{key}", f"{section}__{key}", f"{section}__{key}".upper()):
                _refused_at(_render({"config": {joined: value}}), f"/config/{joined}")
        for key in ("route_id", "upstream_credential_file"):
            for spelled in _spellings(key):
                _refused_at(_render({"routes": {PLAIN: {spelled: value}}}), f"/routes/{PLAIN}/{spelled}")


def test_a_release_naming_no_credential_secret_is_refused_naming_the_value() -> None:
    """deployment-state "The meter names no credential or no route"."""
    _refused_saying(_render({"identity": {"credentialSecret": {"name": ""}}}),
                    "inference-meter identity.credentialSecret.name is required")


# --- the routes --------------------------------------------------------------------


def test_a_release_stating_no_route_is_refused_naming_the_value() -> None:
    """deployment-state "The meter names no credential or no route"."""
    _refused_saying(_render({"routes": {KEYED: None, PLAIN: None}}), "inference-meter routes is required")
    _refused_saying(_helm(CHART, {**VALUES, "routes": {}}), "inference-meter routes is required")


def test_an_overlay_changes_one_route_and_leaves_every_other_as_it_was() -> None:
    """deployment-state "An overlay changes one route"."""
    before = {route["route_id"]: route for route in _profile(_ok(_render()))["routes"]}
    manifest = _ok(_render({"routes": {KEYED: {"upstream_base_url": "http://moved:8000/v1"}}}))
    after = {route["route_id"]: route for route in _profile(manifest)["routes"]}

    assert after == {**before, KEYED: {**before[KEYED], "upstream_base_url": "http://moved:8000/v1"}}


def test_an_overlay_setting_a_route_to_null_removes_it_and_its_credential() -> None:
    """deployment-state "An overlay removes a route"."""
    before = _profile(_ok(_render()))["routes"]
    manifest = _ok(_render({"routes": {KEYED: None}}))

    assert _profile(manifest)["routes"] == [route for route in before if route["route_id"] != KEYED]
    _assert_credentials(manifest, signing=("meter-identity", "credential"), routes={PLAIN: None})


def test_an_incomplete_route_credential_is_refused_naming_the_route() -> None:
    """deployment-state "A route's Secret reference is incomplete"."""
    complete = {"name": "model-server-key", "key": "api-key"}
    for field in complete:
        for reference in ({key: value for key, value in complete.items() if key != field},
                          {**complete, field: ""}, {**complete, field: None}):
            _refused_saying(_render({"routes": {PLAIN: {"credentialSecret": reference}}}),
                            f"inference-meter routes.{PLAIN}.credentialSecret.{field} is required")
    _refused_saying(_render({"routes": {PLAIN: {"credentialSecret": {}}}}),
                    f"inference-meter routes.{PLAIN}.credentialSecret.name is required")


def test_a_changed_route_changes_the_deployments_checksum() -> None:
    changed = _render({"routes": {PLAIN: {"upstream_base_url": "http://moved:8000/v1"}}})

    assert _checksum(_ok(_render())) == _checksum(_ok(_render({"replicaCount": 2})))
    assert _checksum(_ok(changed)) != _checksum(_ok(_render()))


# --- the values and the umbrella ---------------------------------------------------


def test_a_value_the_chart_does_not_read_or_cannot_lack_is_refused() -> None:
    rendered = _render({"route": {}})
    _refused_at(rendered, "")
    assert "'route' not allowed" in rendered.stderr, rendered.stderr
    for value in ("image", "replicaCount", "port", "drainSeconds", "terminationGracePeriodSeconds",
                  "identity", "service", "tests"):
        rendered = _render({value: None})
        _refused_at(rendered, "")
        assert f"missing property '{value}'" in rendered.stderr, rendered.stderr


def test_a_mapping_the_chart_reads_is_held_to_its_form() -> None:
    """The chart writes into `authority`, and a misspelled field of a route's Secret
    reference would otherwise be dropped silently."""
    _refused_at(_render({"config": {"authority": "http://authority:8086"}}), "/config/authority")
    rendered = _render({"routes": {KEYED: {"credentialSecret": {"secretKey": "api-key"}}}})
    _refused_at(rendered, f"/routes/{KEYED}/credentialSecret")
    assert "'secretKey' not allowed" in rendered.stderr, rendered.stderr


def test_the_umbrella_renders_the_meter_only_where_a_release_enables_it() -> None:
    marker = "charts/inference-meter/templates/"

    assert marker not in _ok(_helm(UMBRELLA))
    enabled = _ok(_helm(UMBRELLA, {"inference-meter": {**VALUES, "enabled": True}}))
    assert f"# Source: arkhai-node-operator/{marker}deployment.yaml" in enabled
    _refused_saying(_helm(UMBRELLA, {"inference-meter": {"enabled": True}}), "inference-meter routes is required")
    _refused_saying(_helm(UMBRELLA, {"inference-meter": {"enabled": True, "routes": VALUES["routes"]}}),
                    "inference-meter identity.credentialSecret.name is required")


# --- the Helm test -----------------------------------------------------------------


class _Meter(BaseHTTPRequestHandler):
    """Answers the two paths the check reads as the meter does, its routes read; any other path is 404."""

    ANSWERS = {
        "/health": {"status": "ok"},
        "/v1/models": {"object": "list", "data": [{"id": "stub-instruct", "object": "model"},
                                                  {"id": "stub-embed", "object": "model"}]},
    }

    def answer(self) -> tuple[int, dict]:
        return (200, self.ANSWERS[self.path]) if self.path in self.ANSWERS else (404, {"detail": "Not Found"})

    def do_GET(self) -> None:
        status, body = self.answer()
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_: object) -> None:
        pass


class _UnreadyMeter(_Meter):
    """Answers every path as the meter does until its routes are read."""

    def answer(self) -> tuple[int, dict]:
        return 503, {"status": "not_ready", "reason": "the authority is unreachable"}


@contextlib.contextmanager
def _serving(handler: type[BaseHTTPRequestHandler]) -> Iterator[str]:
    with HTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def _helm_test(handler: type[BaseHTTPRequestHandler], *served: str) -> subprocess.CompletedProcess[str]:
    """Run the check the Helm test pod renders for ``served``, against ``handler``."""
    pod = _source(_ok(_render({"tests": {"servedModels": list(served)}})), "tests/health-test.yaml")
    assert "command: - python - -c - | " in _flat(pod)
    (line,) = [line for line in pod.splitlines() if line.startswith("      args:")]
    service, *required = json.loads(line.split(":", 1)[1])
    assert service == f"http://{FULLNAME}:8090"
    assert required == list(served)
    with _serving(handler) as address:
        return subprocess.run([sys.executable, "-c", _scalar(pod, "        - |"), address, *required],
                              check=False, capture_output=True, text=True, timeout=60)


def test_the_helm_test_requires_the_meters_health_and_each_named_model() -> None:
    """deployment-state "A meter's route is not registered"."""
    for served in ((), ("stub-instruct",), ("stub-embed", "stub-instruct")):
        checked = _helm_test(_Meter, *served)
        assert checked.returncode == 0, checked.stderr
    checked = _helm_test(_Meter, "mistyped", "stub-instruct", "other")
    assert checked.returncode != 0
    assert "/v1/models does not list: mistyped, other" in checked.stderr, checked.stderr
    checked = _helm_test(_UnreadyMeter)
    assert checked.returncode != 0
    assert "/health: HTTP Error 503" in checked.stderr, checked.stderr


def test_the_helm_test_pod_carries_no_workload_selector_label() -> None:
    pod = _source(_ok(_render()), "tests/health-test.yaml")

    assert '"helm.sh/hook": test' in pod
    assert "app.kubernetes.io/component: test" in pod
    assert "app.kubernetes.io/name" not in pod


# --- the meter's own loader ------------------------------------------------------------

_LOAD = """
import json, os, sys, tempfile
from pathlib import Path

for name in [name for name in os.environ if name.startswith("INFERENCE_METER")]:
    del os.environ[name]
with tempfile.TemporaryDirectory() as directory:
    Path(directory, "config-production.yml").write_text(sys.stdin.read())
    os.environ["CONFIG_DIRECTORY"] = directory
    os.environ["ACTIVE_PROFILES"] = "production"
    os.chdir(directory)
    from inference_meter_service.config import load_settings

    print(load_settings().model_dump_json())
"""


def test_the_meter_loads_the_rendered_profile() -> None:
    """deployment-state "The meter's rendered configuration is loaded". The render
    proves the chart emits what it was given; the meter's loader, which refuses an
    unknown key, proves the meter reads it. The credentials the profile names are
    not read: no Secret is mounted here."""
    manifests = [_ok(_render(overlay)) for overlay in (
        {}, {"config": {"authority": None, "Authority": VALUES["config"]["authority"]}})]
    python = os.environ.get("INFERENCE_METER_PYTHON")
    if not python:
        print("skip: INFERENCE_METER_PYTHON unset; the inference meter's loader did not run")
        return
    for manifest in manifests:
        profile = _scalar(_source(manifest, "configmap.yaml"), "  config-production.yml: |")
        loaded = subprocess.run([python, "-I", "-c", _LOAD], input=profile, capture_output=True, text=True,
                                timeout=60, check=False)
        assert loaded.returncode == 0, loaded.stderr
        settings = json.loads(loaded.stdout)
        assert settings["authority"]["service_url"] == "http://authority:8086"
        assert settings["authority"]["principals"] == [PRINCIPAL]
        assert settings["authority"]["identity_credential_file"] == CREDENTIAL_FILE
        assert settings["routes"] == [
            {"route_id": PLAIN, "upstream_base_url": "http://embedder:8000/v1",
             "upstream_credential_file": None, "continuous_usage": False},
            {"route_id": KEYED, "upstream_base_url": "http://model-server:8000/v1",
             "upstream_credential_file": _upstream_file(KEYED), "continuous_usage": True},
        ]


if __name__ == "__main__":
    test_the_pod_keeps_no_state_and_waits_on_nothing()
    test_the_meter_listens_on_the_port_its_service_exposes()
    test_the_environment_holds_only_the_resolver_variables()
    test_only_readiness_asks_the_meters_health()
    test_a_stopping_pod_drains_before_its_meter_is_told_to_stop()
    test_the_default_grace_period_outlasts_the_authoritys_hold_and_the_drain()
    test_the_replica_count_may_be_zero()
    test_the_profile_passes_config_through_with_its_nulls_removed()
    test_each_credential_mounts_where_the_profile_names_it()
    test_the_credentials_path_is_written_in_the_authority_section_as_config_spells_it()
    test_an_authority_section_stated_in_two_spellings_is_refused()
    test_a_derived_or_secret_setting_is_refused_in_any_spelling_and_as_null()
    test_a_release_naming_no_credential_secret_is_refused_naming_the_value()
    test_a_release_stating_no_route_is_refused_naming_the_value()
    test_an_overlay_changes_one_route_and_leaves_every_other_as_it_was()
    test_an_overlay_setting_a_route_to_null_removes_it_and_its_credential()
    test_an_incomplete_route_credential_is_refused_naming_the_route()
    test_a_changed_route_changes_the_deployments_checksum()
    test_a_value_the_chart_does_not_read_or_cannot_lack_is_refused()
    test_a_mapping_the_chart_reads_is_held_to_its_form()
    test_the_umbrella_renders_the_meter_only_where_a_release_enables_it()
    test_the_helm_test_requires_the_meters_health_and_each_named_model()
    test_the_helm_test_pod_carries_no_workload_selector_label()
    test_the_meter_loads_the_rendered_profile()
    print("inference meter chart render checks passed")
