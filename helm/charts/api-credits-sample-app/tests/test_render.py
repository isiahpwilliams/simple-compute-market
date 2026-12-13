"""The API-credit sample app runs in a local release only, under its fixed Service name.

Each test renders the umbrella with the values a release is installed with and an
overlay, or the chart alone, and asserts on the rendered text. Standard library
only: an overlay is written as JSON, which is YAML.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]
VALUES = UMBRELLA / "values.yaml"
LOCAL = UMBRELLA / "local-values.yaml"
TOPOLOGY = UMBRELLA / "bare-metal-release-values.yaml"
RELEASE = "arkhai-node-operator"
CREDENTIAL_FILE = "/run/secrets/arkhai/api-credits-sample-app/credential"
ADMIN_KEY_FILE = "/run/secrets/arkhai/api-credits-sample-app/admin-key"
SECRET_SETTINGS = (
    "APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL",
    "APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE",
    "APICREDITS_MIDDLEWARE_ADMIN_KEY",
    "APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE",
    "APICREDITS_SAMPLE_APP_CONTROL_TOKEN",
)
# A release enabling the app with its credential Secret and two settings.
ENABLED = {
    "api-credits-sample-app": {
        "enabled": True,
        "identity": {"credentialSecret": {"name": "sample-app-identity"}},
        "settings": {
            "APICREDITS_MIDDLEWARE_SERVICE_URL": "http://authority:8082",
            "APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST": "1",
        },
    },
}


def _command(*overlays: dict, chart: Path, files: tuple[Path, ...] = ()) -> tuple[
        list[str], tempfile.TemporaryDirectory]:
    directory = tempfile.TemporaryDirectory()
    command = ["helm", "template", RELEASE, str(chart)]
    if chart == UMBRELLA:
        for path in (VALUES, *files):
            command += ["--values", str(path)]
    for index, overlay in enumerate(overlays):
        path = Path(directory.name, f"overlay-{index}.json")
        path.write_text(json.dumps(overlay), "utf-8")
        command += ["--values", str(path)]
    return command, directory


def _render(*overlays: dict, chart: Path = UMBRELLA, files: tuple[Path, ...] = ()) -> str:
    command, directory = _command(*overlays, chart=chart, files=files)
    with directory:
        rendered = subprocess.run(command, check=False, capture_output=True, text=True)
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _refusal(*overlays: dict) -> str:
    """Helm's error for an umbrella render that must fail."""
    command, directory = _command(*overlays, chart=UMBRELLA)
    with directory:
        rendered = subprocess.run(command, check=False, capture_output=True, text=True)
    assert rendered.returncode != 0, "the render was not refused"
    return rendered.stderr


def _documents(manifest: str) -> list[str]:
    """The documents the sample app's chart renders, through the umbrella or alone."""
    return [
        document
        for document in manifest.split("\n---\n")
        if any(line.startswith("# Source: ") and "api-credits-sample-app/templates/" in line
               for line in document.splitlines())
    ]


def _kind(documents: list[str], kind: str) -> list[str]:
    return [document for document in documents if f"kind: {kind}" in document.splitlines()]


def _settings(configmap: str) -> dict[str, str]:
    """The ConfigMap's data, each value the JSON string Helm quoted."""
    data = configmap.split("\ndata:\n", 1)[1]
    settings = {}
    for line in data.splitlines():
        name, _, value = line.strip().partition(": ")
        settings[name] = json.loads(value)
    return settings


def _assert_secret_file(deployment: str, settings: dict[str, str], *, setting: str, path: str,
                        secret: str | None, key: str = "") -> None:
    """A secret's setting, its mount and its volume, all present or all absent."""
    volume = "credential" if path == CREDENTIAL_FILE else "admin-key"
    file_name = path.rsplit("/", 1)[1]
    mount = re.search(
        rf"- name: {volume}\n\s+mountPath: \"{re.escape(path)}\"\n"
        rf"\s+subPath: \"{re.escape(file_name)}\"\n\s+readOnly: true",
        deployment,
    )
    source = re.search(
        rf"- name: {volume}\n\s+secret:\n\s+secretName: \"{re.escape(secret or '')}\"\n"
        rf"\s+items:\n\s+- key: \"{re.escape(key)}\"\n\s+path: \"{re.escape(file_name)}\"",
        deployment,
    )
    if secret is None:
        assert setting not in settings, setting
        assert f"- name: {volume}\n" not in deployment, volume
    else:
        assert settings.get(setting) == path, (setting, settings)
        assert mount, f"{volume} is not mounted at {path}"
        assert source, f"{volume} does not read {key} from {secret}"


def test_the_sample_app_is_disabled_by_default() -> None:
    assert not _documents(_render())


def test_an_enabled_release_runs_one_app_behind_the_service_sample_app() -> None:
    documents = _documents(_render(ENABLED))
    (deployment,) = _kind(documents, "Deployment")
    (service,) = _kind(documents, "Service")

    assert "  name: sample-app" in service.splitlines()
    assert "  type: ClusterIP" in service.splitlines()
    # The Service selects the Deployment's pods: its selector is the pod
    # template's labels.
    selector = re.search(r"\n  selector:\n((?:    .+\n)+)", service).group(1)
    template = re.search(r"\n  template:\n    metadata:\n      labels:\n((?:        .+\n)+)", deployment).group(1)
    assert sorted(line.strip() for line in selector.splitlines()) == sorted(
        line.strip() for line in template.splitlines())
    assert re.search(r"^\s+port: 8085\n\s+targetPort: http$", service, re.MULTILINE)
    assert re.search(r"- name: http\n\s+containerPort: 8085\n", deployment)
    assert f"  name: {RELEASE}-api-credits-sample-app" in deployment.splitlines()
    assert 'image: "arkhai:apicredits-sample-app"' in deployment
    assert "replicas: 1" in deployment
    assert "enableServiceLinks: false" in deployment
    assert re.search(r"startupProbe:\n\s+httpGet:\n\s+path: /health\n\s+port: http", deployment)
    # The image's own command serves the app; the chart states none.
    assert "command:" not in deployment
    assert "initContainers:" not in deployment
    assert not _kind(documents, "Ingress")


def test_the_settings_reach_the_container_through_its_configmap() -> None:
    documents = _documents(_render(ENABLED))
    (deployment,) = _kind(documents, "Deployment")
    (configmap,) = _kind(documents, "ConfigMap")

    assert re.search(
        rf"envFrom:\n\s+- configMapRef:\n\s+name: {RELEASE}-api-credits-sample-app-settings\n", deployment)
    assert f"  name: {RELEASE}-api-credits-sample-app-settings" in configmap.splitlines()
    # The ConfigMap is the container's only configuration: no `env` entry.
    assert "\n          env:\n" not in deployment
    assert "checksum/config: " in deployment
    assert _settings(configmap) == {
        "APICREDITS_MIDDLEWARE_SERVICE_URL": "http://authority:8082",
        "APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST": "1",
        "APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE": CREDENTIAL_FILE,
    }


def test_each_file_setting_names_its_mounted_secret() -> None:
    overlay = {"api-credits-sample-app": {"adminKeySecret": {"name": "sample-app-admin"}}}
    documents = _documents(_render(ENABLED, overlay))
    (deployment,) = _kind(documents, "Deployment")
    (configmap,) = _kind(documents, "ConfigMap")
    settings = _settings(configmap)

    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE",
                        path=CREDENTIAL_FILE, secret="sample-app-identity", key="credential")
    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE",
                        path=ADMIN_KEY_FILE, secret="sample-app-admin", key="admin-key")


def test_a_release_naming_no_admin_key_secret_mounts_none() -> None:
    documents = _documents(_render(ENABLED))
    (deployment,) = _kind(documents, "Deployment")
    (configmap,) = _kind(documents, "ConfigMap")
    settings = _settings(configmap)

    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE",
                        path=CREDENTIAL_FILE, secret="sample-app-identity", key="credential")
    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE",
                        path=ADMIN_KEY_FILE, secret=None)


def test_no_secret_value_reaches_the_configmap() -> None:
    """Each secret setting, and the port the Service fixes, is refused naming it,
    so none can be rendered into the ConfigMap; the secrets are mounted files."""
    for setting in (*SECRET_SETTINGS, "APICREDITS_SAMPLE_APP_PORT"):
        refusal = _refusal(ENABLED, {"api-credits-sample-app": {"settings": {setting: "forbidden"}}})
        assert f"at '/settings/{setting}': false schema" in refusal, (setting, refusal)


def test_the_time_source_is_refused() -> None:
    """The chart mounts no control token, which an injected time source requires,
    so the app runs on wall time."""
    overlay = {"api-credits-sample-app": {"settings": {"APICREDITS_SAMPLE_APP_TIME_SOURCE": "injected"}}}

    assert "at '/settings/APICREDITS_SAMPLE_APP_TIME_SOURCE': false schema" in _refusal(ENABLED, overlay)


def test_a_setting_outside_the_apps_prefixes_is_refused() -> None:
    refusal = _refusal(ENABLED, {"api-credits-sample-app": {"settings": {"PATH": "/usr/bin"}}})

    assert "'PATH' does not match pattern" in refusal, refusal


def test_a_null_setting_is_removed() -> None:
    overlay = {"api-credits-sample-app": {"settings": {"APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST": None}}}
    (configmap,) = _kind(_documents(_render(ENABLED, overlay)), "ConfigMap")

    assert "APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST" not in _settings(configmap)


def test_a_release_naming_no_credential_secret_is_refused() -> None:
    refusal = _refusal({"api-credits-sample-app": {"enabled": True}})

    assert "api-credits-sample-app identity.credentialSecret.name is required" in refusal, refusal


def test_the_local_release_runs_the_sample_app_with_its_credential() -> None:
    documents = _documents(_render(files=(LOCAL,)))
    (deployment,) = _kind(documents, "Deployment")
    (configmap,) = _kind(documents, "ConfigMap")
    settings = _settings(configmap)

    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE",
                        path=CREDENTIAL_FILE, secret="arkhai-api-credits-sample-app", key="credential")
    _assert_secret_file(deployment, settings, setting="APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE",
                        path=ADMIN_KEY_FILE, secret=None)
    # The gate verifies the authority's signed responses, and re-verifies a key
    # at every request, so a top-up is seen at once.
    assert settings["APICREDITS_MIDDLEWARE_SERVICE_URL"] == f"http://{RELEASE}-api-credits-authority:8082"
    assert settings["APICREDITS_MIDDLEWARE_AUTHORITY_PRINCIPALS"]
    assert settings["APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS"] == "0"


def test_the_bare_metal_release_runs_no_sample_app() -> None:
    """The Service name is not release-scoped, so the namespace's second release
    runs none."""
    assert not _documents(_render(files=(LOCAL, TOPOLOGY)))


def test_the_chart_alone_names_its_service_sample_app() -> None:
    overlay = {"identity": {"credentialSecret": {"name": "sample-app-identity"}}}
    (service,) = _kind(_documents(_render(overlay, chart=CHART)), "Service")

    assert "  name: sample-app" in service.splitlines()


def main() -> int:
    failures = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print(f"ok    {name}")
            except Exception as exc:  # noqa: BLE001 - every error is a failed test
                failures += 1
                print(f"FAIL  {name}: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
