"""The inference model stub runs only where a release enables it, with its settings from its ConfigMap.

Each test renders the umbrella with its defaults and an overlay, and asserts on
the rendered text. Standard library only: an overlay is written as JSON, which is
YAML.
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
RELEASE = "arkhai-node-operator"
FULLNAME = f"{RELEASE}-inference-model-stub"
SETTINGS = {"MODEL_STUB_MODEL": "served-model"}
CONTROL_TOKEN_FILE = "/run/secrets/arkhai/inference-model-stub/control-token"
ENABLED = {"inference-model-stub": {"enabled": True, "settings": SETTINGS}}


def _template(*overlays: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(UMBRELLA), "--values", str(VALUES)]
        for index, overlay in enumerate(overlays):
            path = Path(directory, f"overlay-{index}.json")
            path.write_text(json.dumps(overlay), "utf-8")
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _documents(*overlays: dict) -> list[str]:
    """The documents the stub's chart renders through the umbrella."""
    rendered = _template(*overlays)
    assert rendered.returncode == 0, rendered.stderr
    return [
        document
        for document in rendered.stdout.split("\n---\n")
        if any(line.startswith("# Source: ") and "inference-model-stub/templates/" in line
               for line in document.splitlines())
    ]


def _kind(documents: list[str], kind: str) -> str:
    (document,) = [document for document in documents if f"kind: {kind}" in document.splitlines()]
    return document


def _settings(documents: list[str]) -> dict[str, str]:
    """The ConfigMap's data, each value the JSON string Helm quoted."""
    _, _, data = _kind(documents, "ConfigMap").partition("\ndata:\n")
    entries = (line.strip().partition(": ") for line in data.splitlines() if line.strip())
    return {name: json.loads(value) for name, _, value in entries}


def _assert_control_token(documents: list[str], *, secret: str | None, key: str = "control-token") -> None:
    """The control token's setting, its mount and its volume, all present or all absent."""
    deployment = _kind(documents, "Deployment")
    setting = _settings(documents).get("MODEL_STUB_CONTROL_TOKEN_FILE")
    if secret is None:
        assert setting is None, setting
        assert "volumeMounts:" not in deployment and "volumes:" not in deployment, deployment
        return
    directory, _, file_name = CONTROL_TOKEN_FILE.rpartition("/")
    assert setting == CONTROL_TOKEN_FILE
    assert re.search(
        rf'\n          volumeMounts:\n\s+- name: control-token\n\s+mountPath: "{directory}"\n\s+readOnly: true\n',
        deployment), f"the token is not mounted at {directory}"
    assert re.search(
        rf'\n      volumes:\n\s+- name: control-token\n\s+secret:\n\s+secretName: "{secret}"\n'
        rf'\s+items:\n\s+- key: "{key}"\n\s+path: "{file_name}"\n',
        deployment + "\n"), f"the volume does not read {key} from {secret}"


def _checksum(documents: list[str]) -> str:
    """The settings' checksum in the pod template's annotations, where a change rolls the pod."""
    template = _kind(documents, "Deployment").split("\n  template:\n", 1)[1]
    return re.search(r"\n      annotations:\n        checksum/config: ([0-9a-f]{64})\n", template).group(1)


def test_nothing_renders_by_default() -> None:
    assert not _documents()


def test_an_enabled_release_runs_one_stub_behind_its_service() -> None:
    documents = _documents(ENABLED)
    deployment = _kind(documents, "Deployment")
    service = _kind(documents, "Service")

    assert len(documents) == 3, documents
    assert f"  name: {FULLNAME}" in service.splitlines()
    assert "  type: ClusterIP" in service.splitlines()
    # The Service selects the Deployment's pods: its selector is the pod
    # template's labels.
    selector = re.search(r"\n  selector:\n((?:    .+\n)+)", service).group(1)
    template = re.search(r"\n  template:\n    metadata:\n      labels:\n((?:        .+\n)+)", deployment).group(1)
    assert sorted(line.strip() for line in selector.splitlines()) == sorted(
        line.strip() for line in template.splitlines())
    assert re.search(r"^\s+port: 8000\n\s+targetPort: http$", service, re.MULTILINE)
    assert re.search(r"- name: http\n\s+containerPort: 8000\n", deployment)
    assert 'image: "arkhai:inference-model-stub"' in deployment
    assert "replicas: 1" in deployment
    assert "enableServiceLinks: false" in deployment
    for probe in ("startupProbe", "livenessProbe", "readinessProbe"):
        assert re.search(rf"{probe}:\n\s+httpGet:\n\s+path: /health\n\s+port: http\n", deployment), probe


def test_the_settings_reach_the_container_through_its_configmap() -> None:
    documents = _documents(ENABLED)
    deployment = _kind(documents, "Deployment")

    assert _settings(documents) == SETTINGS
    assert f"  name: {FULLNAME}-settings" in _kind(documents, "ConfigMap").splitlines()
    assert re.search(rf"envFrom:\n\s+- configMapRef:\n\s+name: {FULLNAME}-settings\n", deployment)
    # The ConfigMap is the container's only configuration: no `env` entry.
    assert "\n          env:\n" not in deployment


def test_a_changed_setting_rolls_the_pod() -> None:
    changed = {"inference-model-stub": {"settings": {"MODEL_STUB_MODEL": "another-model"}}}

    assert _checksum(_documents(ENABLED)) != _checksum(_documents(ENABLED, changed))


def test_a_null_setting_is_removed() -> None:
    removed = {"inference-model-stub": {"settings": {"MODEL_STUB_MODEL": None}}}

    assert _settings(_documents(ENABLED, removed)) == {}


def test_a_named_secret_is_the_control_token_file_the_stub_reads() -> None:
    named = {"inference-model-stub": {"controlTokenSecret": {"name": "stub-controls"}}}
    other_key = {"inference-model-stub": {"controlTokenSecret": {"key": "token"}}}

    _assert_control_token(_documents(ENABLED, named), secret="stub-controls")
    _assert_control_token(_documents(ENABLED, named, other_key), secret="stub-controls", key="token")


def test_a_release_naming_no_secret_gives_the_stub_no_control_token() -> None:
    _assert_control_token(_documents(ENABLED), secret=None)


def test_a_setting_the_chart_derives_or_has_retired_is_refused() -> None:
    for name in ("MODEL_STUB_CONTROL_TOKEN_FILE", "MODEL_STUB_CHUNK_DELAY_SECONDS"):
        refused = _template(ENABLED, {"inference-model-stub": {"settings": {name: "x"}}})
        assert refused.returncode != 0, f"{name} was not refused"
        assert f"/settings/{name}': false schema" in refused.stderr, refused.stderr


def test_a_setting_outside_the_stubs_prefix_is_refused() -> None:
    refused = _template(ENABLED, {"inference-model-stub": {"settings": {"PATH": "/usr/bin"}}})

    assert refused.returncode != 0, "the render was not refused"
    assert "'PATH' does not match pattern" in refused.stderr, refused.stderr


def test_a_value_the_chart_does_not_read_is_refused() -> None:
    for values, key in (({"controlToken": "x"}, "controlToken"), ({"controlTokenSecret": {"value": "x"}}, "value")):
        refused = _template(ENABLED, {"inference-model-stub": values})
        assert refused.returncode != 0, f"{key} was not refused"
        assert f"additional properties '{key}' not allowed" in refused.stderr, refused.stderr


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
