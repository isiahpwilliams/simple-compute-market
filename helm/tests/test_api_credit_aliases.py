"""The umbrella's API-credit aliases render nothing by default and their role when enabled.

`api-credits-authority` and `api-credits-storefront` instantiate the api-family
charts for the API-credit domain. The umbrella's defaults leave both off; each,
enabled with nothing but the umbrella's values, renders its role from the
umbrella's image, commands, port and credential Secret, named for its alias.
Each chart's own render test holds what the chart does with those values; this
one holds that the umbrella states them. Standard library only.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

UMBRELLA = Path(__file__).resolve().parents[1]
RELEASE = "arkhai-node-operator"
ALIASES = ("api-credits-authority", "api-credits-storefront")


def _render(*overlays: dict) -> str:
    with tempfile.TemporaryDirectory() as directory:
        command = ["helm", "template", RELEASE, str(UMBRELLA)]
        for index, values in enumerate(overlays):
            path = Path(directory, f"values-{index}.json")
            path.write_text(json.dumps(values), "utf-8")
            command += ["--values", str(path)]
        rendered = subprocess.run(command, check=False, capture_output=True, text=True)
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _documents(manifest: str, alias: str) -> dict[str, str]:
    """Each document the alias renders, by its template's path under the chart."""
    prefix = f"# Source: {RELEASE}/charts/{alias}/templates/"
    found = {}
    for document in manifest.split("\n---\n"):
        for line in document.splitlines():
            if line.startswith(prefix):
                found[line.removeprefix(prefix)] = document
    return found


def _rendered_file(configmap: str, key: str) -> dict:
    """The JSON document a ConfigMap holds under ``key``."""
    lines = []
    for line in configmap.split(f"\n  {key}: |\n", 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return json.loads(textwrap.dedent("\n".join(lines)))


def _lines(document: str) -> set[str]:
    return {line.strip() for line in document.splitlines()}


def test_the_defaults_render_nothing_of_either_alias() -> None:
    """deployment-state, "An api-family domain deploys from the umbrella chart",
    scenario "The defaults are rendered"."""
    manifest = _render()

    for alias in ALIASES:
        assert _documents(manifest, alias) == {}, alias
        assert f"{RELEASE}-{alias}" not in manifest, alias


def test_the_authority_alias_enabled_renders_the_api_credit_service() -> None:
    documents = _documents(_render({"api-credits-authority": {"enabled": True}}), "api-credits-authority")

    assert set(documents) == {"configmap.yaml", "deployment.yaml", "pvc.yaml", "service.yaml",
                              "tests/health-test.yaml"}
    deployment = _lines(documents["deployment.yaml"])
    assert f"name: {RELEASE}-api-credits-authority" in deployment
    assert 'image: "arkhai:apicredits-service"' in deployment
    assert 'command: ["apicredits-service-migrate"]' in deployment
    assert ('command: ["uvicorn","apicredits_service.main:app","--host","0.0.0.0","--port","8082"]'
            in deployment)
    assert 'secretName: "arkhai-api-credits-service-identity"' in deployment
    assert 'mountPath: "/run/secrets/arkhai/api-credits-authority"' in deployment
    profile = _rendered_file(documents["configmap.yaml"], "config-production.yml")
    assert profile["site_signing_key_file"] == "/run/secrets/arkhai/api-credits-authority/credential"
    assert "port: 8082" in _lines(documents["service.yaml"])


def test_the_storefront_alias_enabled_renders_the_api_credit_storefront() -> None:
    documents = _documents(_render({"api-credits-storefront": {"enabled": True}}), "api-credits-storefront")

    assert set(documents) == {"configmap.yaml", "deployment.yaml", "pvc.yaml", "service.yaml",
                              "tests/health-test.yaml"}
    deployment = _lines(documents["deployment.yaml"])
    assert f"name: {RELEASE}-api-credits-storefront" in deployment
    assert 'image: "arkhai:apicredits-storefront"' in deployment
    assert 'command: ["apicredits-storefront-migrate"]' in deployment
    assert 'command: ["apicredits-storefront","serve","--host","0.0.0.0","--port","8000"]' in deployment
    assert 'name: "arkhai-api-credits-identity"' in deployment
    config = _rendered_file(documents["configmap.yaml"], "storefront.json")
    assert config == {
        "port": 8000,
        "base_url": f"http://{RELEASE}-api-credits-storefront:8000",
        "db_path": "/app/data/storefront.db",
    }
    assert "port: 8000" in _lines(documents["service.yaml"])


def test_the_storefront_alias_states_its_payments_check() -> None:
    documents = _documents(_render({"api-credits-storefront": {
        "enabled": True,
        "tests": {"paymentsAccount": "acct-seller"},
        "config": {"settlement": {"arkhai_payments": {"enabled": True}}},
    }}), "api-credits-storefront")

    assert ('command: ["apicredits-storefront","check-payments","--account","acct-seller"]'
            in _lines(documents["tests/payments-check-test.yaml"]))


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
