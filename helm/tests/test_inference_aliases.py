"""The umbrella's inference components render nothing by default and their role when enabled.

`inference-registry` instantiates the registry chart for the inference domain,
`inference-authority` and `inference-storefront` the api-family charts, and
`inference-meter` is a chart of its own. The umbrella's defaults leave each off;
each, enabled alone with what a release must state, renders its own role and no
other. Each chart's own render test holds what the chart does with its values;
this one holds what the umbrella states. Standard library only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

UMBRELLA = Path(__file__).resolve().parents[1]
RELEASE = "arkhai-node-operator"
REGISTRY, AUTHORITY, STOREFRONT, METER = (
    "inference-registry", "inference-authority", "inference-storefront", "inference-meter")
#: Each component enabled with what its chart refuses to render without: the
#: meter's credential Secret and a route, and nothing for the others, which still
#: need their own `config` to start.
ENABLED = {
    REGISTRY: {"enabled": True},
    AUTHORITY: {"enabled": True},
    STOREFRONT: {"enabled": True},
    METER: {
        "enabled": True,
        "identity": {"credentialSecret": {"name": "meter-identity"}},
        "routes": {"stub-instruct-quota": {"upstream_base_url": "http://model-server:8000/v1"}},
    },
}


def _helm(values: dict) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory, "values.json")
        path.write_text(json.dumps(values), "utf-8")
        return subprocess.run(["helm", "template", RELEASE, str(UMBRELLA), "--values", str(path)],
                              check=False, capture_output=True, text=True)


def _render(*components: str) -> str:
    """The umbrella rendered with only its defaults and ``components`` enabled."""
    rendered = _helm({name: ENABLED[name] for name in components})
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _documents(manifest: str, component: str) -> dict[str, str]:
    """Each document the component renders, by its template's path under the chart."""
    prefix = f"# Source: {RELEASE}/charts/{component}/templates/"
    return {
        line.removeprefix(prefix): document
        for document in manifest.split("\n---\n")
        for line in document.splitlines() if line.startswith(prefix)
    }


def _components(manifest: str) -> set[str]:
    """The name of every component of the umbrella that renders a document."""
    return set(re.findall(rf"^# Source: {RELEASE}/charts/([^/]+)/", manifest, re.MULTILINE))


def _rendered_file(configmap: str, key: str) -> str:
    """The file a ConfigMap holds under ``key``."""
    lines = []
    for line in configmap.split(f"\n  {key}: |\n", 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


def _lines(document: str) -> set[str]:
    return {line.strip() for line in document.splitlines()}


def _assert_one_migration(deployment: str, command: list[str]) -> None:
    """The pod's one init container runs ``command``, and the application its own."""
    init, application = deployment.split("\n      initContainers:\n", 1)[1].split("\n      containers:\n", 1)
    assert [line.strip() for line in init.splitlines() if line.startswith("        - name: ")] == ["- name: migrate"]
    assert f"command: {json.dumps(command, separators=(',', ':'))}" in _lines(init)
    assert json.dumps(command[0]) not in application


def test_the_defaults_render_nothing_of_the_inference_domain() -> None:
    """deployment-state, "An api-family domain deploys from the umbrella chart",
    scenario "The defaults are rendered"."""
    manifest = _render()

    assert not _components(manifest) & set(ENABLED)
    assert f"{RELEASE}-inference-" not in manifest


def test_each_component_enabled_alone_renders_its_own_role_and_no_other() -> None:
    defaults = _components(_render())

    for component in ENABLED:
        assert _components(_render(component)) - defaults == {component}, component


def test_the_authority_alias_enabled_renders_the_inference_service() -> None:
    documents = _documents(_render(AUTHORITY), AUTHORITY)

    assert set(documents) == {"configmap.yaml", "deployment.yaml", "pvc.yaml", "service.yaml",
                              "tests/health-test.yaml"}
    _assert_one_migration(documents["deployment.yaml"], ["inference-service-migrate"])
    deployment = _lines(documents["deployment.yaml"])
    assert f"name: {RELEASE}-inference-authority" in deployment
    assert 'image: "arkhai:inference-service"' in deployment
    assert ('command: ["uvicorn","inference_service.main:app","--host","0.0.0.0","--port","8086"]'
            in deployment)
    assert 'secretName: "arkhai-inference-service-identity"' in deployment
    profile = json.loads(_rendered_file(documents["configmap.yaml"], "config-production.yml"))
    assert profile == {"site_signing_key_file": "/run/secrets/arkhai/inference-authority/credential"}
    assert "port: 8086" in _lines(documents["service.yaml"])


def test_the_storefront_alias_enabled_renders_the_inference_storefront() -> None:
    documents = _documents(_render(STOREFRONT), STOREFRONT)

    assert set(documents) == {"configmap.yaml", "deployment.yaml", "pvc.yaml", "service.yaml",
                              "tests/health-test.yaml"}
    _assert_one_migration(documents["deployment.yaml"], ["inference-storefront-migrate"])
    deployment = _lines(documents["deployment.yaml"])
    assert f"name: {RELEASE}-inference-storefront" in deployment
    assert 'image: "arkhai:inference-storefront"' in deployment
    assert 'command: ["inference-storefront","serve","--host","0.0.0.0","--port","8000"]' in deployment
    assert 'name: "arkhai-inference-identity"' in deployment
    assert json.loads(_rendered_file(documents["configmap.yaml"], "storefront.json")) == {
        "port": 8000,
        "base_url": f"http://{RELEASE}-inference-storefront:8000",
        "db_path": "/app/data/storefront.db",
    }
    assert "port: 8000" in _lines(documents["service.yaml"])


def test_the_storefront_alias_states_no_payments_check() -> None:
    """The storefront's image has no payments check, so a release asking for one
    is refused rather than given a pod that cannot run it."""
    rendered = _helm({STOREFRONT: {
        "enabled": True,
        "tests": {"paymentsAccount": "acct-seller"},
        "config": {"settlement": {"arkhai_payments": {"enabled": True}}},
    }})

    assert rendered.returncode != 0
    assert "inference-storefront commands.checkPayments is required" in rendered.stderr, rendered.stderr


def test_the_registry_alias_enabled_renders_a_registry_over_the_inference_schema() -> None:
    """deployment-state, "Schema-isolated registry composition", scenario "The
    inference registry is enabled"."""
    manifest = _render(REGISTRY)
    documents = _documents(manifest, REGISTRY)
    name = f"{RELEASE}-inference-registry"

    for kind in ("Deployment", "Service", "PersistentVolumeClaim"):
        (document,) = [document for document in documents.values() if f"\nkind: {kind}\n" in document]
        (metadata,) = re.findall(r"^metadata:\n  name: \"?([^\"\n]+)", document, re.MULTILINE)
        assert metadata.startswith(name), (kind, metadata)
    (deployment,) = [document for document in documents.values() if "\nkind: Deployment\n" in document]
    assert re.search(r'secretName: "?arkhai-inference-registry-identity"?\n', deployment)
    settings = _registry_settings(documents)
    assert settings["REGISTRY_FILTER_SPEC_PATH"] == "/app/filter-spec-inference.yaml"
    assert settings["REGISTRY_RFQS_ENABLED"] == "false"
    assert settings["REGISTRY_AUTHORITY_ID"] == "inference-registry"
    # The compute registry beside it keeps its own schema, identity and RFQs.
    compute = _registry_settings(_documents(manifest, "registry"))
    assert compute["REGISTRY_FILTER_SPEC_PATH"] == "/app/filter-spec.yaml"
    assert compute["REGISTRY_RFQS_ENABLED"] == "true"
    assert compute["REGISTRY_AUTHORITY_IDENTIFIER"] != settings["REGISTRY_AUTHORITY_IDENTIFIER"]


def test_the_registry_alias_is_held_to_the_umbrellas_registry_schema() -> None:
    """The registry chart has no schema of its own: the umbrella's types each instance."""
    rendered = _helm({REGISTRY: {"enabled": True, "identity": {"principal": {"scheme": "unknown"}}}})

    assert rendered.returncode != 0
    assert "at '/inference-registry/identity/principal" in rendered.stderr, rendered.stderr


def _registry_settings(documents: dict[str, str]) -> dict[str, str]:
    """A registry's rendered profile, each value without the quotes its file gives it."""
    (configmap,) = [document for document in documents.values() if "config-production.env: |" in document]
    pairs = (line.partition("=") for line in _rendered_file(configmap, "config-production.env").splitlines())
    return {key: value.strip("'\"") for key, equals, value in pairs if equals}


def test_the_domain_enabled_whole_renders_cluster_internal_services_and_no_ingress() -> None:
    """The exposure deployment-state's scenario "An operator installs inference" gives:
    no Ingress, and each role behind a Service inside the cluster."""
    manifest = _render(*ENABLED)

    assert "kind: Ingress" not in manifest
    for component in ENABLED:
        services = [document for document in _documents(manifest, component).values()
                    if "\nkind: Service\n" in document]
        assert len(services) == 1, component
        assert "\n  type: ClusterIP\n" in services[0], component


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
