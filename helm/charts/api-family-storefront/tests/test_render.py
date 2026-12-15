"""The api-family storefront chart passes its config through and adds only what its release knows.

The chart renders ``config`` as ``storefront.json`` in its ConfigMap, mounted at
/etc/arkhai/ beside the Secret overlay, with its nulls removed; it adds the
port, the Service's URL as ``base_url`` and ``db_path`` under its persistence
mount, the last two only where ``config`` states none, and derives
``ca_bundle_path`` from the CA bundle it mounts. The storefront's migration is
the pod's one init container, and the application states its own command.

Standard library only: values are written as JSON, which is YAML, and the
rendered ``storefront.json`` is read back with ``json``. Set
``APICREDITS_STOREFRONT_PYTHON`` to the API-credit storefront environment's
interpreter to also load a rendered document, and the local release's, with
that storefront's own loader and startup refusal, and
``INFERENCE_STOREFRONT_PYTHON`` to the inference storefront environment's to
load one rendered for it with its own.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import textwrap
from pathlib import Path

CHART = Path(__file__).resolve().parents[1]
UMBRELLA = CHART.parents[1]
RELEASE = "rt"
FULLNAME = f"{RELEASE}-api-family-storefront"
CA_FILE = "/etc/arkhai/ca/ca-bundle.pem"
SELLER_ACCOUNT = "acct-seller"

#: The API-credit storefront as the umbrella's alias states it. Every principal
#: and address is a deterministic development value, never for a public network.
VALUES = {
    "image": {"tag": "apicredits-storefront"},
    "commands": {
        "migrate": ["apicredits-storefront-migrate"],
        "serve": ["apicredits-storefront", "serve", "--host", "0.0.0.0"],
        "checkPayments": ["apicredits-storefront", "check-payments"],
    },
    "port": 8000,
    "databaseFile": "storefront.db",
    "identity": {"credentialSecret": {"name": "storefront-identity", "key": "credential"}},
    "secret": {"secretName": "storefront-runtime"},
    "config": {
        "agent_id": "tokenseller",
        "identity": {"scheme": "eip191", "identifier": "0x90f79bf6eb2c4f870365e785982e1f101e93b906"},
        "credits": {
            "service_url": "http://rt-api-credits-authority:8082",
            "expected_authorities": {"identities": [
                {"scheme": "ed25519", "identifier": "MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c"},
            ]},
        },
        "capacity": {"sites": {"default": {
            "url": "http://rt-api-credits-authority:8082",
            "expected_authorities": {"identities": [
                {"scheme": "ed25519", "identifier": "MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c"},
            ]},
        }}},
        "settlement": {
            "schema_version": 1,
            "priority": ["alkahest.v1"],
            "alkahest": {"enabled": True, "release_models": ["recipient"]},
        },
    },
}

#: The payments section, enabled, as ``PAYMENTS`` and ``PAYMENTS_ONLY`` state it;
#: its key is the overlay's.
PAYMENTS_SECTION = {"enabled": True, "service_url": "https://payments-double:8443"}

#: Payments beside Alkahest, as an overlay of ``VALUES``, the payments mechanism
#: added to the priority the storefront requires every enabled mechanism in.
PAYMENTS = {
    "config": {"settlement": {
        "priority": ["alkahest.v1", "arkhai.payments.v1"],
        "arkhai_payments": PAYMENTS_SECTION,
    }},
}

#: A storefront offering only payments: Wallet, Chains and Alkahest removed by
#: ``null``, so no chain is configured.
PAYMENTS_ONLY = {
    "config": {
        "Wallet": None,
        "Chains": None,
        "settlement": {"priority": ["arkhai.payments.v1"], "alkahest": None, "arkhai_payments": PAYMENTS_SECTION},
    },
}

BUNDLE = {"caBundle": {"configMapName": "payments-ca", "key": "ca.pem"}}
ADDRESS_BOOK = {"alkahestAddressBook": {"configMapName": "alkahest-addresses"}}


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


def _refused(rendered: subprocess.CompletedProcess[str], *names: str) -> None:
    assert rendered.returncode != 0, "render succeeded"
    for name in names:
        assert name in rendered.stderr, f"{name!r} not named in: {rendered.stderr}"


def _refused_at(rendered: subprocess.CompletedProcess[str], pointer: str) -> None:
    """Refused by the values schema at ``pointer``, however Helm words the rest."""
    assert rendered.returncode != 0, f"{pointer} was accepted"
    assert f"at '{pointer}'" in rendered.stderr, rendered.stderr


def _source(manifest: str, path: str) -> str | None:
    for document in manifest.split("\n---\n"):
        if any(line == f"# Source: api-family-storefront/templates/{path}" for line in document.splitlines()):
            return document
    return None


def _config(manifest: str) -> dict:
    configmap = _source(manifest, "configmap.yaml")
    assert configmap is not None, "no ConfigMap rendered"
    lines = []
    for line in configmap.split("\n  storefront.json: |\n", 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return json.loads(textwrap.dedent("\n".join(lines)))


def _deployment(manifest: str) -> str:
    deployment = _source(manifest, "deployment.yaml")
    assert deployment is not None, "no Deployment rendered"
    return deployment


def _containers(document: str, key: str, indent: int = 6) -> list[str]:
    """Each container under the pod spec's ``key``, as its rendered text
    dedented to the Deployment's container depth."""
    pad = " " * indent
    following = document.split(f"\n{pad}{key}:\n", 1)
    assert len(following) == 2, f"no {key}"
    lines = []
    for line in following[1].splitlines():
        if line.strip() and not line.startswith(pad + "  "):
            break
        lines.append(line)
    body = textwrap.indent(textwrap.dedent("\n".join(lines)), " " * 8)
    return ("\n" + body).split("\n        - name: ")[1:]


def _field(container: str, name: str) -> str:
    (line,) = [line for line in container.splitlines() if line.startswith(f"          {name}:")]
    return line.split(":", 1)[1].strip()


def _block(container: str, name: str) -> str:
    following = container.split(f"\n          {name}:\n", 1)
    if len(following) != 2:
        return ""
    lines = []
    for line in following[1].splitlines():
        if not line.startswith("            "):
            break
        lines.append(line)
    return "\n".join(lines)


def _entries(block: str) -> set[str]:
    return {" ".join(entry.split()) for entry in block.split("- name: ")[1:]}


def _environment(container: str) -> list[str]:
    return [line.strip().removeprefix("- name: ") for line in _block(container, "env").splitlines()
            if line.strip().startswith("- name: ")]


def _volumes(document: str, indent: int = 6) -> set[str]:
    pad = " " * indent
    following = document.split(f"\n{pad}volumes:\n", 1)
    if len(following) != 2:
        return set()
    lines = []
    for line in following[1].splitlines():
        if line.strip() and not line.startswith(pad):
            break
        if line.startswith(pad) and not line.startswith(pad + " ") and not line.startswith(pad + "-"):
            break
        lines.append(line)
    return _entries("\n".join(lines))


def _assert_ca_bundle(manifest: str, *, source: str | None) -> None:
    """The CA bundle's volume, its mount, and the derived ca_bundle_path, all
    present -- from ``source``, ``configMap`` or ``secret`` -- or all absent."""
    (application,) = _containers(_deployment(manifest), "containers")
    mounts = _entries(_block(application, "volumeMounts"))
    volumes = _volumes(_deployment(manifest))
    payments = ((_config(manifest).get("settlement") or {}).get("arkhai_payments") or {})
    mount = 'ca-bundle mountPath: "/etc/arkhai/ca" readOnly: true'
    if source is None:
        assert mount not in mounts
        assert not any(volume.startswith("ca-bundle ") for volume in volumes)
        assert "ca_bundle_path" not in payments
        assert "SSL_CERT_FILE" not in manifest
        return
    assert mount in mounts
    if source == "configMap":
        assert 'ca-bundle configMap: name: "payments-ca" items: - key: "ca.pem" path: ca-bundle.pem' in volumes, volumes
    else:
        assert 'ca-bundle secret: secretName: "payments-ca" items: - key: "ca.pem" path: ca-bundle.pem' in volumes, volumes
    assert payments["ca_bundle_path"] == CA_FILE
    assert "SSL_CERT_FILE" not in manifest


# --- the migration, the command and the pod ------------------------------------


def test_the_migration_runs_first_from_the_application_image_over_its_database() -> None:
    """deployment-state "A storefront chart renders", for the api-family chart."""
    for overlay in ({}, PAYMENTS, {"persistence": {"enabled": False}}):
        manifest = _ok(_render(overlay))
        deployment = _deployment(manifest)
        assert "wait-for-" not in manifest
        (migration,) = _containers(deployment, "initContainers")
        (application,) = _containers(deployment, "containers")
        assert migration.startswith("migrate\n"), migration
        assert json.loads(_field(migration, "command")) == ["apicredits-storefront-migrate"]
        assert _field(migration, "image") == _field(application, "image") == '"arkhai:apicredits-storefront"'
        assert _block(migration, "env") == _block(application, "env")
        assert _entries(_block(migration, "volumeMounts")) == _entries(_block(application, "volumeMounts"))
        assert 'data mountPath: "/app/data"' in _entries(_block(application, "volumeMounts"))
        assert json.loads(_field(application, "command")) == [
            "apicredits-storefront", "serve", "--host", "0.0.0.0", "--port", "8000",
        ]
        assert "startupProbe:\n            httpGet:\n              path: /health" in application


def test_the_pod_environment_holds_only_the_two_variables() -> None:
    deployment = _deployment(_ok(_render()))
    for container in (*_containers(deployment, "initContainers"), *_containers(deployment, "containers")):
        assert _environment(container) == ["XDG_CONFIG_HOME", "ARKHAI_IDENTITY_CREDENTIAL"]
        assert 'name: "storefront-identity"' in _block(container, "env")
        assert "envFrom" not in container
    assert "\n      enableServiceLinks: false\n" in deployment
    assert "\n  strategy:\n    type: Recreate\n" in deployment


def test_the_document_and_the_overlay_mount_together() -> None:
    manifest = _ok(_render())
    (application,) = _containers(_deployment(manifest), "containers")
    mounts = _entries(_block(application, "volumeMounts"))
    volumes = _volumes(_deployment(manifest))

    assert "config mountPath: /etc/arkhai/storefront.json subPath: storefront.json readOnly: true" in mounts
    assert "secrets mountPath: /etc/arkhai/storefront.secrets.toml subPath: storefront.secrets.toml readOnly: true" in mounts
    assert f'config configMap: name: "{FULLNAME}-config" items: - key: storefront.json path: storefront.json' in volumes
    assert 'secrets secret: secretName: "storefront-runtime" items: - key: "storefront.secrets.toml" path: storefront.secrets.toml' in volumes

    unmounted = _ok(_render({"secret": {"secretName": ""}}))
    assert "storefront.secrets.toml" not in _deployment(unmounted)


def test_a_value_the_alias_must_state_is_refused_naming_it() -> None:
    for overlay, named in (
        ({"commands": {"migrate": []}}, "commands.migrate"),
        ({"commands": {"serve": []}}, "commands.serve"),
        ({"port": None}, "port"),
        ({"image": {"tag": ""}}, "image.tag"),
        ({"databaseFile": ""}, "databaseFile"),
        ({"identity": {"credentialSecret": {"name": ""}}}, "identity.credentialSecret.name"),
    ):
        _refused(_render(overlay), f"api-family-storefront {named} is required")
    _refused_at(_render({"databaseFile": "data/storefront.db"}), "/databaseFile")


def test_a_chart_level_value_removed_by_null_is_refused_naming_it() -> None:
    """The templates read each of these objects' keys, so a `null` that removes
    one is refused by the schema, naming it, rather than failing in a template."""
    for value in ("image", "identity", "secret", "alkahestAddressBook", "persistence"):
        rendered = _render({value: None})
        _refused_at(rendered, "")
        assert f"missing property '{value}'" in rendered.stderr, rendered.stderr
    rendered = _render({"identity": {"credentialSecret": {"name": None}}})
    _refused_at(rendered, "/identity/credentialSecret")
    assert "missing property 'name'" in rendered.stderr, rendered.stderr


def test_a_value_the_chart_does_not_read_is_refused() -> None:
    for misspelled in ("configs", "persistance"):
        rendered = _render({misspelled: {}})
        _refused_at(rendered, "")
        assert f"'{misspelled}' not allowed" in rendered.stderr, rendered.stderr


# --- the document -------------------------------------------------------------------


def test_config_passes_through_and_the_chart_adds_only_what_the_release_knows() -> None:
    config = _config(_ok(_render({"config": {"pricing": {"default_min_price": "1"}, "negotiation": None}})))

    assert config == {
        **VALUES["config"],
        "pricing": {"default_min_price": "1"},
        "port": 8000,
        "base_url": f"http://{FULLNAME}:8000",
        "db_path": "/app/data/storefront.db",
    }


def test_a_null_at_any_depth_removes_its_key_and_a_removed_release_value_is_the_releases() -> None:
    """deployment-state, "An overlay removes a value the release knows": a
    `null` removes its key at every depth, inside list elements too, and a
    removed `port`, `base_url` or `db_path` renders as the release's, as when
    `config` omits it."""
    config = _config(_ok(_render({"config": {
        "port": None,
        "base_url": None,
        "db_path": None,
        "credits": {"expected_authorities": None},
        "pricing": {"tiers": [{"name": "small", "note": None}], "default_min_price": None, "floor": "1"},
    }})))

    assert config["port"] == 8000
    assert config["base_url"] == f"http://{FULLNAME}:8000"
    assert config["db_path"] == "/app/data/storefront.db"
    assert config["credits"] == {"service_url": "http://rt-api-credits-authority:8082"}
    assert config["pricing"] == {"tiers": [{"name": "small"}], "floor": "1"}


def test_base_url_and_db_path_render_as_stated_where_config_states_them() -> None:
    config = _config(_ok(_render({"config": {"Base_URL": "https://credits.example.com", "DB_PATH": "/app/data/other.db"}})))

    assert config["Base_URL"] == "https://credits.example.com" and "base_url" not in config
    assert config["DB_PATH"] == "/app/data/other.db" and "db_path" not in config
    assert _config(_ok(_render({"persistence": {"mountPath": "/data"}})))["db_path"] == "/data/storefront.db"


def test_the_port_is_the_charts_and_a_different_one_is_refused() -> None:
    assert _config(_ok(_render({"config": {"Port": 8000}})))["Port"] == 8000
    _refused(_render({"config": {"port": 9000}}), "config.port", "9000", "8000")
    _refused(_render({"config": {"PORT": "8000"}}), "config.PORT must be a number")


def test_a_key_stated_in_two_spellings_is_refused() -> None:
    _refused(_render({"config": {"credits": {"Service_URL": "http://other:8082"}}}), "config.credits", "service_url", "Service_URL")


def test_each_secret_setting_in_public_config_is_refused_in_any_spelling_and_as_null() -> None:
    """deployment-state "Public storefront configuration states a secret"."""
    for value in ("development-secret", None):
        for overlay, pointer in (
            ({"settlement": {"arkhai_payments": {"api_key": value}}}, "/config/settlement/arkhai_payments/api_key"),
            ({"Settlement": {"Arkhai_Payments": {"API_KEY_ENV": value}}}, "/config/Settlement/Arkhai_Payments/API_KEY_ENV"),
            ({"DisputeCredential": [] if value else None}, "/config/DisputeCredential"),
            ({"disputecredential": [{"authority": "x"}]}, "/config/disputecredential"),
            ({"Wallet": {"Private_Key": value}}, "/config/Wallet/Private_Key"),
            ({"wallet": {"private_key": value}}, "/config/wallet/private_key"),
            ({"Credits": {"ADMIN_KEY": value}}, "/config/Credits/ADMIN_KEY"),
        ):
            _refused_at(_render({"config": overlay}), pointer)


# --- the CA bundle and the payments check -------------------------------------------


def test_the_ca_bundle_mounts_from_a_config_map_or_a_secret_and_derives_its_path() -> None:
    """deployment-state, "A storefront chart trusts a deployment-supplied CA
    bundle": its scenarios for this chart."""
    _assert_ca_bundle(_ok(_render(PAYMENTS)), source=None)
    _assert_ca_bundle(_ok(_render(PAYMENTS, BUNDLE)), source="configMap")
    _assert_ca_bundle(
        _ok(_render(PAYMENTS, {"caBundle": {"secretName": "payments-ca", "key": "ca.pem"}})), source="secret",
    )
    stated = {"config": {"settlement": {"arkhai_payments": {"ca_bundle_path": CA_FILE}}}}
    _assert_ca_bundle(_ok(_render(PAYMENTS, stated, BUNDLE)), source="configMap")
    # An overlay moves the bundle from a ConfigMap to a Secret by removing the first.
    _assert_ca_bundle(
        _ok(_render(PAYMENTS, BUNDLE, {"caBundle": {"configMapName": None, "secretName": "payments-ca"}})),
        source="secret",
    )


def test_the_ca_bundle_refuses_another_stated_path_and_a_missing_section() -> None:
    bundle = BUNDLE
    other = {"config": {"settlement": {"arkhai_payments": {"CA_Bundle_Path": "/elsewhere.pem"}}}}
    _refused(_render(PAYMENTS, other, bundle), "/elsewhere.pem", CA_FILE)
    _refused(_render(bundle), "Settlement.arkhai_payments")
    _refused(_render({"config": {"settlement": {"arkhai_payments": {}}}}, bundle), "Settlement.arkhai_payments")
    _refused(_render(PAYMENTS, {"caBundle": {"configMapName": "a", "secretName": "b"}}), "name one")


def test_the_payments_check_pod_renders_only_with_a_section_and_an_account() -> None:
    account = {"tests": {"paymentsAccount": SELLER_ACCOUNT}}
    assert _source(_ok(_render(account)), "tests/payments-check-test.yaml") is None
    assert _source(_ok(_render(PAYMENTS)), "tests/payments-check-test.yaml") is None

    _refused(_render(PAYMENTS, account, {"commands": {"checkPayments": []}}),
             "api-family-storefront commands.checkPayments is required")

    manifest = _ok(_render(PAYMENTS, account, BUNDLE, ADDRESS_BOOK))
    pod = _source(manifest, "tests/payments-check-test.yaml")
    assert pod is not None
    (check,) = _containers(pod, "containers", indent=2)
    (application,) = _containers(_deployment(manifest), "containers")

    assert json.loads(_field(check, "command")) == [
        "apicredits-storefront", "check-payments", "--account", SELLER_ACCOUNT,
    ]
    assert _field(check, "image") == _field(application, "image")
    assert _block(check, "env") == _block(application, "env")
    # The Deployment's configuration, overlay, address-book and CA mounts and
    # volumes, less the data volume; no probe.
    application_mounts = _entries(_block(application, "volumeMounts"))
    assert _entries(_block(check, "volumeMounts")) == {m for m in application_mounts if not m.startswith("data ")}
    for name in ("ca-bundle ", "secrets ", "alkahest-address-book "):
        assert any(m.startswith(name) for m in application_mounts), name
    assert _volumes(pod, indent=2) == {v for v in _volumes(_deployment(manifest)) if not v.startswith("data ")}
    assert "Probe" not in pod and "/app/data" not in pod
    assert '"helm.sh/hook": test' in pod and "app.kubernetes.io/component: test" in pod
    assert "app.kubernetes.io/name" not in pod
    assert "enableServiceLinks: false" in pod


def test_an_alkahest_address_book_mounts_read_only_when_named() -> None:
    assert "alkahest-address-book" not in _ok(_render())
    deployment = _deployment(_ok(_render(ADDRESS_BOOK)))
    for container in (*_containers(deployment, "initContainers"), *_containers(deployment, "containers")):
        assert 'alkahest-address-book mountPath: "/etc/arkhai/alkahest" readOnly: true' in _entries(
            _block(container, "volumeMounts"))
    assert ('alkahest-address-book configMap: name: "alkahest-addresses" items: - key: "alkahest_addresses.json" '
            'path: "alkahest_addresses.json"') in _volumes(deployment)


# --- the Service, the volume, and the health test ------------------------------------


def test_the_service_is_cluster_internal_and_no_ingress_renders() -> None:
    manifest = _ok(_render())
    service = _source(manifest, "service.yaml")

    assert service is not None and "\n  type: ClusterIP\n" in service
    assert "\n      port: 8000\n" in service
    assert "kind: Ingress" not in manifest
    assert "\n  type: LoadBalancer\n" in _source(_ok(_render({"service": {"type": "LoadBalancer"}})), "service.yaml")


def test_the_data_volume_honours_persistence() -> None:
    retained = _ok(_render())
    assert "helm.sh/resource-policy: keep" in _source(retained, "pvc.yaml")
    assert f'claimName: "{FULLNAME}-data"' in _deployment(retained)
    assert "helm.sh/resource-policy" not in _source(_ok(_render({"persistence": {"retainOnUninstall": False}})), "pvc.yaml")
    claimed = _ok(_render({"persistence": {"existingClaim": "storefront-data"}}))
    assert _source(claimed, "pvc.yaml") is None and 'claimName: "storefront-data"' in _deployment(claimed)
    ephemeral = _ok(_render({"persistence": {"enabled": False}}))
    assert _source(ephemeral, "pvc.yaml") is None and "emptyDir: {}" in _deployment(ephemeral)


def test_the_health_test_pod_carries_no_workload_selector_label() -> None:
    test = _source(_ok(_render()), "tests/health-test.yaml")

    assert test is not None
    assert "app.kubernetes.io/component: test" in test and "app.kubernetes.io/name" not in test
    assert f'"http://{FULLNAME}:8000/health"' in test


# --- the storefront's own loader -----------------------------------------------------

_PROBE = """
import json
from apicredits_storefront.settlement_composition import validate_mechanism_configuration
from apicredits_storefront.startup_refusal import require_startable_storefront
from apicredits_storefront.utils import config

require_startable_storefront()
validate_mechanism_configuration()
settings = config.settings
print(json.dumps({
    "port": settings.get("port"),
    "base_url": settings.get("base_url"),
    "db_path": settings.get("db_path"),
    "credits": config.credits_service_url(),
    "sites": sorted(config.configured_site_ids()),
    "payments": config.settlement_config_mapping().get("arkhai_payments", {}).get("ca_bundle_path"),
}))
"""


#: What the local release's storefront reads beyond ``_PROBE``: the pins and
#: accessors its server resolves before it serves.
_RELEASE_PROBE = _PROBE.replace("print(json.dumps({", """print(json.dumps({
    "registries": {
        url: [trust.authority, [[str(principal.scheme.value), principal.identifier]
                                for principal in trust.principals.identities]]
        for url, trust in config.resolve_registry_authorities().items()
    },
    "credits_authorities": [principal.identifier for principal in config.credits_expected_authorities().identities],
    "admins": [principal.identifier for principal in config.resolve_admin_identities().identities],
    "address_books": config.chain_address_books(),
    "wallet": config.seller_wallet_address(),""")


def _loaded(rendered: dict, probe: str = _PROBE) -> dict | None:
    """What the storefront's own loader reads from ``rendered``, written where
    the pod reads it, once its startup refusal and its mechanism validation
    accept it; None, saying so, without the storefront's interpreter."""
    python = os.environ.get("APICREDITS_STOREFRONT_PYTHON")
    if not python:
        print("skip: APICREDITS_STOREFRONT_PYTHON unset; the storefront loader check did not run")
        return None
    # The probe reads only the rendered document: the loader's override layer
    # would also read any APICREDITS_STOREFRONT_ variable this process carries.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("APICREDITS_STOREFRONT_")}
    with tempfile.TemporaryDirectory() as home:
        Path(home, "arkhai").mkdir()
        Path(home, "arkhai", "storefront.json").write_text(json.dumps(rendered), "utf-8")
        loaded = subprocess.run(
            [python, "-c", probe], env={**environment, "XDG_CONFIG_HOME": home}, cwd=home,
            capture_output=True, text=True, timeout=120, check=False,
        )
    assert loaded.returncode == 0, loaded.stderr
    return json.loads(loaded.stdout.strip().splitlines()[-1])


def test_the_rendered_document_loads_with_the_storefront_loader() -> None:
    """deployment-state "A storefront's rendered configuration is loaded": the
    storefront's own loader reads the rendered document where the pod reads it,
    and the two checks the storefront runs over its configuration before it
    resolves its signer -- its startup refusal and its mechanism validation --
    accept it. The signer and the database need the credential and the overlay,
    which no render mounts."""
    read = _loaded(_config(_ok(_render(PAYMENTS, BUNDLE))))
    if read is None:
        return

    assert read == {
        "port": 8000,
        "base_url": f"http://{FULLNAME}:8000",
        "db_path": "/app/data/storefront.db",
        "credits": "http://rt-api-credits-authority:8082",
        "sites": ["default"],
        "payments": CA_FILE,
    }


def test_the_local_releases_document_loads_with_the_storefront_loader() -> None:
    """The API-credits storefront's document as release 1 renders it, through
    the umbrella's alias and helm/local-values.yaml, is accepted by the
    storefront's startup refusal and mechanism validation, and its loader
    resolves the release's registry, authority and chain from it."""
    rendered = subprocess.run(
        ["helm", "template", "arkhai-node-operator", str(UMBRELLA), "--values", str(UMBRELLA / "values.yaml"),
         "--values", str(UMBRELLA / "local-values.yaml")],
        check=False, capture_output=True, text=True,
    )
    manifest = _ok(rendered)
    prefix = "# Source: arkhai-node-operator/charts/api-credits-storefront/templates/"
    alias = "\n---\n".join(
        document.replace(prefix, "# Source: api-family-storefront/templates/")
        for document in manifest.split("\n---\n") if prefix in document
    )
    read = _loaded(_config(alias), _RELEASE_PROBE)
    if read is None:
        return

    service = "http://arkhai-node-operator-api-credits-authority:8082"
    registry = "http://arkhai-node-operator-api-credits-registry:8080"
    storefront_principal = "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
    assert read == {
        "registries": {registry: ["registry-api-credits", [["eip191", "0x15d34aaf54267db7d7c367839aaf71a00a2c6a65"]]]},
        "credits_authorities": ["MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c"],
        "admins": [storefront_principal],
        "address_books": {"anvil": "/etc/arkhai/alkahest/alkahest_anvil_addresses.json"},
        "wallet": storefront_principal,
        "port": 8000,
        "base_url": "http://arkhai-node-operator-api-credits-storefront:8000",
        "db_path": "/app/data/storefront.db",
        "credits": service,
        "sites": ["default"],
        "payments": CA_FILE,
    }


def test_a_storefront_offering_only_payments_renders_its_payments_access_and_nothing_removed() -> None:
    """deployment-state, "A storefront offers only payments", for this chart."""
    manifest = _ok(_render(PAYMENTS_ONLY, BUNDLE))
    config = _config(manifest)

    assert "Wallet" not in config and "Chains" not in config
    assert config["settlement"] == {
        "schema_version": 1,
        "priority": ["arkhai.payments.v1"],
        "arkhai_payments": {**PAYMENTS_SECTION, "ca_bundle_path": CA_FILE},
    }
    _assert_ca_bundle(manifest, source="configMap")
    assert not re.search(r"rpc_url|chain_id|RPC_URL|CHAIN_ID", _deployment(manifest) + json.dumps(config))
    read = _loaded(config)
    assert read is None or read["payments"] == CA_FILE


# --- the inference storefront's own loader -------------------------------------------

#: The committed development identity of the inference stack's storefront, Anvil
#: account 0, whose credential its startup refusal resolves its signer from.
INFERENCE_IDENTITY = UMBRELLA.parent / "dev-env/identities/inference.identity.env"
_INFERENCE_AUTHORITY = {
    "url": "http://rt-inference-authority:8086",
    "expected_authorities": {"identities": [
        {"scheme": "ed25519", "identifier": "nS5GC-Q7uZtXKg2sep2iHsmiDYQEx6KdmME6c4-ah6A"},
    ]},
}

#: The inference storefront as the umbrella's alias states it, over ``VALUES``.
INFERENCE = {
    "image": {"tag": "inference-storefront"},
    "commands": {
        "migrate": ["inference-storefront-migrate"],
        "serve": ["inference-storefront", "serve", "--host", "0.0.0.0"],
        "checkPayments": None,
    },
    "config": {
        "agent_id": "inferenceseller",
        "identity": {"scheme": "eip191", "identifier": "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"},
        "credits": {"service_url": _INFERENCE_AUTHORITY["url"],
                    "expected_authorities": _INFERENCE_AUTHORITY["expected_authorities"]},
        "capacity": {"sites": {"default": _INFERENCE_AUTHORITY}},
        "offers": [{"served_model_name": "stub-instruct", "settlement_clauses": []}],
    },
}

_INFERENCE_PROBE = """
import json
from inference_storefront.settlement_composition import validate_mechanism_configuration
from inference_storefront.startup_refusal import require_startable_storefront
from inference_storefront.utils import config

require_startable_storefront()
validate_mechanism_configuration()
print(json.dumps({
    "port": config.settings.get("port"),
    "base_url": config.settings.get("base_url"),
    "db_path": config.settings.get("db_path"),
    "credits": config.credits_service_url(),
    "authority": [identity.identifier for identity in config.credits_expected_authorities().identities],
    "sites": sorted(config.configured_site_ids()),
    "mechanisms": config.settlement_config_mapping()["priority"],
}))
"""


def _inference_storefront(rendered: dict) -> subprocess.CompletedProcess[str] | None:
    """``_INFERENCE_PROBE`` over ``rendered``, written where the pod reads it, in
    the pod's environment; None, saying so, without the storefront's interpreter."""
    python = os.environ.get("INFERENCE_STOREFRONT_PYTHON")
    if not python:
        print("skip: INFERENCE_STOREFRONT_PYTHON unset; the inference storefront loader check did not run")
        return None
    (credential,) = re.findall(r"^ARKHAI_IDENTITY_CREDENTIAL=(\S+)$", INFERENCE_IDENTITY.read_text("utf-8"),
                               re.MULTILINE)
    environment = {key: value for key, value in os.environ.items() if not key.startswith("INFERENCE_STOREFRONT_")}
    with tempfile.TemporaryDirectory() as home:
        Path(home, "arkhai").mkdir()
        Path(home, "arkhai", "storefront.json").write_text(json.dumps(rendered), "utf-8")
        return subprocess.run(
            [python, "-c", _INFERENCE_PROBE], cwd=home,
            env={**environment, "XDG_CONFIG_HOME": home, "ARKHAI_IDENTITY_CREDENTIAL": credential},
            capture_output=True, text=True, timeout=120, check=False,
        )


def test_the_inference_storefront_loads_the_document_rendered_for_it() -> None:
    """deployment-state "A storefront's rendered configuration is loaded", for
    the inference storefront: its startup refusal, which resolves its signer too,
    and its mechanism validation accept the render, and refuse one without the
    capacity sites."""
    accepted = _inference_storefront(_config(_ok(_render(INFERENCE))))
    refused = _inference_storefront(_config(_ok(_render(INFERENCE, {"config": {"capacity": None}}))))
    if accepted is None or refused is None:
        return

    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout.strip().splitlines()[-1]) == {
        "port": 8000,
        "base_url": f"http://{FULLNAME}:8000",
        "db_path": "/app/data/storefront.db",
        "credits": "http://rt-inference-authority:8086",
        "authority": ["nS5GC-Q7uZtXKg2sep2iHsmiDYQEx6KdmME6c4-ah6A"],
        "sites": ["default"],
        "mechanisms": ["alkahest.v1"],
    }
    assert refused.returncode != 0
    assert "the storefront cannot read its capacity configuration" in refused.stderr, refused.stderr


if __name__ == "__main__":
    test_the_migration_runs_first_from_the_application_image_over_its_database()
    test_the_pod_environment_holds_only_the_two_variables()
    test_the_document_and_the_overlay_mount_together()
    test_a_value_the_alias_must_state_is_refused_naming_it()
    test_a_chart_level_value_removed_by_null_is_refused_naming_it()
    test_a_value_the_chart_does_not_read_is_refused()
    test_config_passes_through_and_the_chart_adds_only_what_the_release_knows()
    test_a_null_at_any_depth_removes_its_key_and_a_removed_release_value_is_the_releases()
    test_base_url_and_db_path_render_as_stated_where_config_states_them()
    test_the_port_is_the_charts_and_a_different_one_is_refused()
    test_a_key_stated_in_two_spellings_is_refused()
    test_each_secret_setting_in_public_config_is_refused_in_any_spelling_and_as_null()
    test_the_ca_bundle_mounts_from_a_config_map_or_a_secret_and_derives_its_path()
    test_the_ca_bundle_refuses_another_stated_path_and_a_missing_section()
    test_the_payments_check_pod_renders_only_with_a_section_and_an_account()
    test_an_alkahest_address_book_mounts_read_only_when_named()
    test_the_service_is_cluster_internal_and_no_ingress_renders()
    test_the_data_volume_honours_persistence()
    test_the_health_test_pod_carries_no_workload_selector_label()
    test_the_rendered_document_loads_with_the_storefront_loader()
    test_the_local_releases_document_loads_with_the_storefront_loader()
    test_a_storefront_offering_only_payments_renders_its_payments_access_and_nothing_removed()
    test_the_inference_storefront_loads_the_document_rendered_for_it()
    print("api-family storefront chart render checks passed")
