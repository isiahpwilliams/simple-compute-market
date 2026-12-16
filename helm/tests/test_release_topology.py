"""The local two-release topology renders as one registry serving two storefronts.

Release 1 is the umbrella as ``make -C helm deploy-local`` installs it; release 2
is the same chart under ``bare-metal-release-values.yaml``: the bare-metal
storefront and its own provisioning service, publishing to release 1's registry.
Release 1 also runs the payments lane double, which both storefronts are
configured to reach through the values a deployment supplies, and the
API-credits and inference domains, which release 2 switches off. Each test renders
both releases with the names ``helm/Makefile``'s topology
targets install them under, and reads the documents the charts render as JSON
back with ``json``. Standard library only.

Set ``BARE_METAL_STOREFRONT_PYTHON`` to the bare-metal storefront environment's
interpreter to also load release 2's rendered document with the storefront's own
configuration loader and publication checks, and ``REGISTRY_PYTHON`` to the
registry environment's to load release 1's rendered registry profile with the
registry's own loader. ``APICREDITS_SERVICE_PYTHON`` derives the API-credits
pins, and ``INFERENCE_SERVICE_PYTHON``, ``INFERENCE_STOREFRONT_PYTHON`` and
``INFERENCE_METER_PYTHON`` read what release 1 renders for each inference
service with its own loader, the first deriving the domain's pins too. Each check without its interpreter says so and
skips.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from pathlib import Path, PurePosixPath

UMBRELLA = Path(__file__).resolve().parents[1]
MAKEFILE = UMBRELLA / "Makefile"


def _make_variable(name: str) -> str:
    """A simple ``NAME := value`` assignment in helm/Makefile."""
    match = re.search(rf"^{name}\s*:?=\s*(\S+)\s*$", MAKEFILE.read_text(), re.MULTILINE)
    assert match, f"{name} not assigned in {MAKEFILE}"
    return match.group(1)


def _make_words(name: str) -> list[str]:
    """The words of a ``NAME := a b \\`` assignment in helm/Makefile, continuation
    lines included."""
    text = MAKEFILE.read_text().replace("\\\n", " ")
    match = re.search(rf"^{name}\s*:?=(.*)$", text, re.MULTILINE)
    assert match, f"{name} not assigned in {MAKEFILE}"
    return match.group(1).split()


RELEASE_ONE = _make_variable("RELEASE")
RELEASE_TWO = _make_variable("TOPOLOGY_RELEASE")
OVERLAY = UMBRELLA / _make_variable("TOPOLOGY_VALUES")
RELEASE_ONE_VALUES = (UMBRELLA / "values.yaml", UMBRELLA / "local-values.yaml")
RELEASE_TWO_VALUES = (*RELEASE_ONE_VALUES, OVERLAY)

# The payments lane double, whose committed fixtures the releases' payments
# values restate, and the script a Compose lane reads them with.
DOUBLE = UMBRELLA.parent / "tools" / "payments-lane-double"
# The lane CA, which the controls project generates for both lane doubles.
LANE_CA = UMBRELLA.parent / "tools" / "lane-double-controls" / "tls" / "lane-ca.pem"
# The mediation lane double's committed fixture, whose identity the release's
# registry recommends.
MEDIATION_AUTHORITY = UMBRELLA.parent / "tools" / "mediation-lane-double" / "fixtures" / "authority.toml"
# Bob's Compose secret overlay, whose dispute credential topology-secrets copies
# into his runtime overlay.
BOB_COMPOSE_SECRETS = UMBRELLA.parent / "dev-env" / "identities" / "bob.storefront.secrets.toml"
_LANE_ENV_SPEC = importlib.util.spec_from_file_location("lane_env", DOUBLE / "scripts" / "lane_env.py")
assert _LANE_ENV_SPEC is not None and _LANE_ENV_SPEC.loader is not None
lane_env = importlib.util.module_from_spec(_LANE_ENV_SPEC)
_LANE_ENV_SPEC.loader.exec_module(lane_env)


def _render(release: str, values: tuple[Path, ...], overlay: dict | None = None) -> subprocess.CompletedProcess[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(overlay or {}, handle)
        handle.flush()
        command = ["helm", "template", release, str(UMBRELLA)]
        for path in (*values, Path(handle.name)):
            command += ["--values", str(path)]
        return subprocess.run(command, check=False, capture_output=True, text=True)


def _ok(rendered: subprocess.CompletedProcess[str]) -> str:
    assert rendered.returncode == 0, rendered.stderr
    return rendered.stdout


def _release_one(overlay: dict | None = None) -> str:
    return _ok(_render(RELEASE_ONE, RELEASE_ONE_VALUES, overlay))


def _release_two(overlay: dict | None = None) -> str:
    return _ok(_render(RELEASE_TWO, RELEASE_TWO_VALUES, overlay))


def _documents(manifest: str) -> list[str]:
    return manifest.split("\n---\n")


def _source(manifest: str, path: str) -> str:
    """The rendered document whose ``# Source:`` ends with ``path``."""
    for document in _documents(manifest):
        if any(line.startswith("# Source: ") and line.endswith(path) for line in document.splitlines()):
            return document
    raise AssertionError(f"{path} not rendered")


def _sources(manifest: str) -> set[str]:
    return {line.removeprefix("# Source: ") for line in manifest.splitlines() if line.startswith("# Source: ")}


def _block(document: str, key: str) -> str:
    """The text of the block scalar ``key: |`` that ``document``'s data holds."""
    marker = f"  {key}: |\n"
    assert marker in document, f"{key} not rendered"
    lines = []
    for line in document.split(marker, 1)[1].splitlines():
        if line and not line.startswith("    "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines))


def _storefront_document(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "bare-metal-storefront/templates/configmap.yaml"), "storefront.json"))


def _provisioning_document(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "provisioning/templates/configmap.yaml"), "config-production.yml"))


def _smoke_profile(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "templates/tests/helm-profile.yaml"), "config-helm.yml"))


def _named(manifest: str, kind: str, name: str) -> str:
    """The rendered ``kind`` named ``name``."""
    for document in _documents(manifest):
        lines = document.splitlines()
        if f"kind: {kind}" in lines and f"  name: {name}" in lines:
            return document
    raise AssertionError(f"no {kind} {name} rendered")


def _service_url(manifest: str, name: str) -> str:
    """``http://<name>:<port>`` for the Service ``name`` renders."""
    service = _named(manifest, "Service", name)
    port = re.search(r"^\s+port: (\d+)$", service, re.MULTILINE)
    assert port, f"Service {name} renders no port"
    return f"http://{name}:{port.group(1)}"


def _labelled(manifest: str, kind: str) -> list[tuple[str, str]]:
    """``(name, app.kubernetes.io/name)`` of every rendered ``kind``."""
    found = []
    for document in _documents(manifest):
        lines = document.splitlines()
        if f"kind: {kind}" not in lines:
            continue
        name = next(line.split(": ", 1)[1] for line in lines if line.startswith("  name: "))
        component = next(line.split(": ", 1)[1] for line in lines if line.startswith("    app.kubernetes.io/name: "))
        found.append((name, component))
    return found


def _env(document: str, name: str) -> str:
    match = re.search(rf"- name: {name}\n\s+value: \"?([^\"\n]+)\"?", document)
    assert match, f"{name} not set"
    return match.group(1)


_PROFILE_LINE = re.compile(r"([A-Z_]+)='((?:\\'|[^'])*)'(?:\n|$)")


def _registry_profile(manifest: str, chart: str = "registry") -> dict[str, str]:
    """The settings a registry chart renders into ``config-production.env``,
    each ``NAME='value'`` line decoded as the registry's dotenv reader decodes a
    single-quoted value, ``\\\\`` and ``\\'`` only. That is its reading of every
    value the chart renders, since the chart refuses the two it would read
    otherwise; the registry's own loader reads one rendered profile in
    ``test_the_rendered_registry_profile_loads_with_the_registry_loader``."""
    text = _block(_source(manifest, f"charts/{chart}/templates/configmap.yaml"), "config-production.env")
    lines = list(_PROFILE_LINE.finditer(text))
    assert "".join(line.group(0) for line in lines) == text, f"{chart} renders a line that is not NAME='value'"
    return {line[1]: re.sub(r"\\([\\'])", r"\1", line[2]) for line in lines}


# --- release 2 ------------------------------------------------------------


def test_release_two_provisioning_admits_and_calls_back_the_bare_metal_storefront() -> None:
    """Release 2's provisioning service trusts the bare-metal storefront's
    signer for its requests and callbacks and calls back its Service, and the
    storefront's `default` site is that provisioning service, trusted under its
    own signer."""
    manifest = _release_two()
    storefront = _storefront_document(manifest)
    provisioning = _provisioning_document(manifest)

    storefront_service = _service_url(manifest, f"{RELEASE_TWO}-bare-metal-storefront")
    provisioning_service = _service_url(manifest, f"{RELEASE_TWO}-provisioning")
    assert provisioning["storefront_identity"] == storefront["Identity"]["principal"]
    assert provisioning["storefront_url"] == storefront_service == storefront["base_url"]
    assert storefront["capacity"]["sites"] == {"default": provisioning_service}
    (peer,) = storefront["Identity"]["service_peers"].values()
    assert peer["role"] == "service" and peer["site_id"] == "default"
    assert peer["principals"] == [provisioning["identity"]]
    # Release 2's provisioning signs as its own principal, not release 1's.
    assert provisioning["identity"] != _provisioning_document(_release_one())["identity"]


def test_release_two_publishes_to_release_ones_registry_under_its_pinned_trust() -> None:
    """The bare-metal storefront's one registry is release 1's Service, its
    trust the principal release 1's registry signs as; its chain and Alkahest
    address book are release 1's dev-env."""
    release_one = _release_one()
    storefront = _storefront_document(_release_two())
    registry = _registry_profile(release_one)

    registry_url = _service_url(release_one, f"{RELEASE_ONE}-registry")
    assert storefront["registry"]["urls"] == [registry_url]
    assert storefront["registry"]["authorities"] == {
        registry_url: {
            "authority": registry["REGISTRY_AUTHORITY_ID"],
            "principals": [
                {
                    "scheme": registry["REGISTRY_AUTHORITY_SCHEME"],
                    "identifier": registry["REGISTRY_AUTHORITY_IDENTIFIER"],
                }
            ],
        }
    }
    chain = _service_url(release_one, f"{RELEASE_ONE}-dev-env")
    assert storefront["Chains"]["anvil"]["rpc_url"] == chain.replace("http://", "ws://", 1)
    address_book = _named(release_one, "ConfigMap", f"{RELEASE_ONE}-dev-env-alkahest-addresses")
    assert "  alkahest_anvil_addresses.json: |" in address_book.splitlines()
    deployment = _source(_release_two(), "bare-metal-storefront/templates/deployment.yaml")
    assert f'name: "{RELEASE_ONE}-dev-env-alkahest-addresses"' in {line.strip() for line in deployment.splitlines()}
    path = "/etc/arkhai/alkahest/alkahest_anvil_addresses.json"
    assert storefront["Settlement"]["alkahest"]["address_books"] == {"anvil": path}
    assert "alkahest_address_config_path" not in storefront["Chains"]["anvil"]
    assert "address_config_path" not in storefront["Settlement"]["alkahest"]


def test_release_two_runs_only_its_storefront_and_provisioning_service() -> None:
    manifest = _release_two()
    charts = {source.split("/")[2] for source in _sources(manifest) if source.split("/")[1] == "charts"}

    assert charts == {"bare-metal-storefront", "provisioning"}
    # Its helm profile names its own provisioning service and no VM agent
    # or registry, which release 2 does not run.
    profile = _smoke_profile(manifest)
    assert sorted(profile) == ["provisioning", "rpc", "settlement"]
    assert profile["provisioning"]["api_url"] == _service_url(manifest, f"{RELEASE_TWO}-provisioning")


def test_release_two_refuses_a_provisioning_service_that_does_not_trust_its_storefront() -> None:
    """With the VM storefront disabled, the helm profile checks the
    bare-metal storefront's signer against provisioning's trust instead."""
    # Bob's principal, Anvil account 2: a well-known development address, never
    # for a public network.
    distrusted = {
        "provisioning": {
            "storefrontIdentity": {
                "principals": [{"scheme": "eip191", "identifier": "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"}]
            }
        }
    }
    refused = _render(RELEASE_TWO, RELEASE_TWO_VALUES, distrusted)

    assert refused.returncode != 0, "render succeeded"
    assert "must include the bare-metal storefront's config.Identity.principal" in refused.stderr


# --- release 1 ------------------------------------------------------------


def test_release_one_runs_bob_on_its_own_provisioning_service() -> None:
    """Release 1 runs the registry, Bob, provisioning, and dev-env, and no
    bare-metal storefront; its provisioning service trusts and calls back Bob,
    and its smoke tests target Bob and the release's registry. These are the
    properties the release keeps; they are not compared with an earlier
    render."""
    manifest = _release_one()
    charts = {source.split("/")[2] for source in _sources(manifest) if source.split("/")[1] == "charts"}
    provisioning = _provisioning_document(manifest)
    bob = json.loads(_block(_source(manifest, "charts/storefront/templates/configmap.yaml"), "storefront.json"))

    assert {"registry", "storefront", "provisioning", "dev-env"} <= charts
    assert "bare-metal-storefront" not in charts
    assert provisioning["storefront_identity"] == bob["Identity"]["principal"]
    assert provisioning["storefront_url"] == _service_url(manifest, f"{RELEASE_ONE}-storefront-bob")
    profile = _smoke_profile(manifest)
    assert profile["seller"]["api_url"] == _service_url(manifest, f"{RELEASE_ONE}-storefront-bob")
    assert profile["registry"]["api_url"] == _service_url(manifest, f"{RELEASE_ONE}-registry")


def _e2e_profile(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "e2e-tests/templates/configmap.yaml"), "config-e2e-tests.yml"))


def test_the_e2e_tests_config_passes_through_whole_to_the_e2e_pods_alone() -> None:
    """Every key of e2e-tests.config is a setting of the e2e-tests profile,
    which the deal and scenarios pods mount and layer between the shared helm
    profile and the e2e-secret one, with no template line per setting; the
    shared profile the other test pods read carries none of it."""
    overlay = {"e2e-tests": {"config": {"pass_through": {"nested": [1, 2], "hex": "0x00ff"}},
                             "scenarios": {"markers": "contracts"}}}
    manifest = _release_one(overlay)

    assert _e2e_profile(manifest)["pass_through"] == {"nested": [1, 2], "hex": "0x00ff"}
    assert "pass_through" not in _smoke_profile(manifest)
    for pod in ("e2e-deal-test.yaml", "e2e-scenarios-test.yaml"):
        document = _source(manifest, f"charts/e2e-tests/templates/tests/{pod}")
        lines = {line.strip() for line in document.splitlines()}
        assert _env(document, "ACTIVE_PROFILES") == "helm,e2e-tests,e2e-secret", pod
        assert {"mountPath: /app/config/config-e2e-tests.yml",
                "subPath: config-e2e-tests.yml",
                f"name: {RELEASE_ONE}-e2e-tests-profile",
                f"name: {RELEASE_ONE}-helm-profile"} <= lines, pod


def test_the_e2e_tests_config_refuses_a_credential_at_any_depth() -> None:
    """The e2e-tests profile is a ConfigMap, so a key naming a credential is
    refused wherever it sits, in any case, since the harness reads a party's
    keys case-blind; a key naming the e2e-secret setting that holds one is
    not."""
    for key, refused in (("admin_credential", {"admin_credential": "x"}),
                         ("admin_key", {"lane_time": {"parties": {"a": {"admin_key": "x"}}}}),
                         ("private_key", {"a": [{"private_key": "x"}]}),
                         ("token", {"control": {"token": "x"}}),
                         ("admin_Credential",
                          {"lane_time": {"parties": {"a": {"admin_Credential": "x"}}}}),
                         ("Api_Token", {"a": [{"Api_Token": "x"}]}),
                         ("Private_KEY", {"a": {"b": {"Private_KEY": "x"}}}),
                         ("client_Secret", {"client_Secret": "x"})):
        rendered = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"e2e-tests": {"config": refused}})
        assert rendered.returncode != 0, refused
        assert f"invalid propertyName '{key}'" in rendered.stderr, (refused, rendered.stderr)
    _release_one({"e2e-tests": {"config": {"a": {"admin_key_setting": "registry.admin_key"}}}})


def _e2e_secret_settings() -> set[str]:
    """The dotted settings the config-e2e-secret.yml topology-secrets writes
    holds: its heredoc's two-level keys."""
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    body = re.search(r'cat >"\$work/config-e2e-secret\.yml" <<EOF\n(.*?)\nEOF', script, re.DOTALL)
    assert body, "topology-secrets writes no config-e2e-secret.yml"
    settings, section = set(), None
    for line in body.group(1).splitlines():
        key = line.strip().split(":", 1)[0]
        if not line.startswith(" "):
            section = key
        else:
            settings.add(f"{section}.{key}")
    return settings


def _dotted(profile: dict, path: str) -> object:
    value: object = profile
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def test_the_local_release_s_lane_time_names_its_services_on_wall_time() -> None:
    """local-values.yaml's lane_time, passed through e2e-tests.config, runs the
    release's scenarios in wall mode and names Bob's storefront, the
    provisioning service, the registry, the API-credits and inference
    storefronts and registries, and the inference authority, stating none of
    their topology or credentials:
    each URL and pin is named by a setting of the profiles the scenario pods
    layer before the secret one -- the shared helm profile the chart derives, or
    the e2e-tests profile's api_credits or inference section -- and each
    credential by the e2e-secret profile's key. The doubles, the sample app, the
    inference meter and the API-credits authority are not named."""
    manifest = _release_one()
    profile = _smoke_profile(manifest)
    e2e = _e2e_profile(manifest)
    lane_time = e2e["lane_time"]
    parties = lane_time["parties"]
    secrets = _e2e_secret_settings()

    def setting(path: str) -> object:
        return _dotted(profile, path) or _dotted(e2e, path)

    assert "lane_time" not in profile
    assert lane_time["mode"] == "wall" and lane_time["target"]
    assert {name: party["kind"] for name, party in parties.items()} == {
        "bob-storefront": "storefront", "provisioning": "provisioning", "registry": "registry",
        "api-credits-storefront": "storefront", "api-credits-registry": "registry",
        "inference-storefront": "storefront", "inference-registry": "registry",
        "inference-authority": "inference"}
    for party in parties.values():
        assert not any(key.endswith(("url", "_identifier", "_id", "_credential", "_key"))
                       for key in party), party
        for key, path in party.items():
            if not key.endswith("_setting"):
                continue
            if key.endswith(("_credential_setting", "_key_setting")):
                assert path in secrets, (key, path, secrets)
            else:
                assert setting(path), (key, path)
    resolved = {name: {key.removesuffix("_setting"): setting(path)
                       for key, path in party.items() if key.endswith("_setting")}
                for name, party in parties.items()}
    assert resolved["bob-storefront"]["url"] == _service_url(manifest, f"{RELEASE_ONE}-storefront-bob")
    assert resolved["provisioning"]["url"] == _service_url(manifest, f"{RELEASE_ONE}-provisioning")
    assert resolved["registry"]["url"] == _service_url(manifest, f"{RELEASE_ONE}-registry")
    assert resolved["api-credits-storefront"]["url"] == _service_url(
        manifest, f"{RELEASE_ONE}-api-credits-storefront")
    assert resolved["api-credits-registry"]["url"] == _service_url(manifest, f"{RELEASE_ONE}-api-credits-registry")
    bob = json.loads(_block(_source(manifest, "charts/storefront/templates/configmap.yaml"), "storefront.json"))
    assert resolved["bob-storefront"]["publisher_scheme"] == bob["Identity"]["principal"]["scheme"]
    assert resolved["bob-storefront"]["publisher_identifier"] == bob["Identity"]["principal"]["identifier"]
    credits = _api_credits_storefront_document(manifest)
    assert resolved["api-credits-storefront"]["publisher_identifier"] == credits["identity"]["identifier"]
    inference = _inference_storefront_document(manifest)["identity"]
    party = resolved["inference-storefront"]
    assert party["url"] == _service_url(manifest, f"{RELEASE_ONE}-inference-storefront")
    assert (party["publisher_scheme"], party["publisher_identifier"]) == (inference["scheme"], inference["identifier"])
    assert resolved["inference-registry"]["url"] == _service_url(manifest, f"{RELEASE_ONE}-inference-registry")
    # The meter pins the principal the authority signs its status as, and the
    # authority trusts the operator's scheme as its administrator's.
    authority, party = parties["inference-authority"], resolved["inference-authority"]
    assert party["url"] == _service_url(manifest, f"{RELEASE_ONE}-inference-authority")
    assert [{"scheme": authority["authority_scheme"], "identifier": party["authority_identifier"]}] == (
        _inference_meter_profile(manifest)["authority"]["principals"])
    (operator,) = json.loads(_inference_authority_files(manifest)[0])["trusted_principals"]["admin"]
    assert authority["admin_scheme"] == operator["scheme"]
    assert authority["admin_credential_setting"] == "inference.service_admin_credential"
    for name in ("api-credits-registry", "inference-registry"):
        alias = _registry_profile(manifest, name)
        assert (resolved[name]["authority_id"], parties[name]["authority_scheme"],
                resolved[name]["authority_identifier"]) == (
            alias["REGISTRY_AUTHORITY_ID"], alias["REGISTRY_AUTHORITY_SCHEME"],
            alias["REGISTRY_AUTHORITY_IDENTIFIER"]), name
        # The alias reads the registry's administrator key from the same secret
        # profile.
        assert parties[name]["admin_key_setting"] == parties["registry"]["admin_key_setting"], name
        deployment = _source(manifest, f"charts/{name}/templates/deployment.yaml")
        assert _resolver_environment(deployment)["ACTIVE_PROFILES"] == "production,admin", name
        assert 'secretName: "arkhai-registry-runtime"' in deployment, name
    # The registry's administrator key, which its status route takes, arrives
    # in the secret profile topology-secrets writes.
    registry = _source(manifest, "charts/registry/templates/deployment.yaml")
    assert _resolver_environment(registry)["ACTIVE_PROFILES"] == "production,admin"
    assert 'secretName: "arkhai-registry-runtime"' in registry


def test_release_ones_smoke_profile_carries_the_pins_and_wallets_the_release_states() -> None:
    """The registry pins are the registry the release's clients
    trust, which is the identity release 1's registry signs as; contract
    validation's wallets are the e2e-tests chart's buyer and Bob's
    `[Wallet].address`; the registry smoke test's buyer credential comes from
    the e2e-tests chart's Secret, layered as its `e2e-secret` profile."""
    manifest = _release_one()
    profile = _smoke_profile(manifest)
    registry = _registry_profile(manifest)
    bob = json.loads(_block(_source(manifest, "charts/storefront/templates/configmap.yaml"), "storefront.json"))

    assert profile["registry"]["authority_id"] == registry["REGISTRY_AUTHORITY_ID"]
    assert profile["registry"]["identifier"] == registry["REGISTRY_AUTHORITY_IDENTIFIER"]
    # The e2e-tests chart's buyer, Anvil account 1: a well-known development
    # address, never for a public network.
    assert profile["buyer"]["wallet_address"] == "0x70997970c51812dc3a010c7d01b50e0d17dc79c8"
    assert profile["seller"]["wallet_address"] == bob["Wallet"]["address"]
    assert "marketplace_credential" not in profile["buyer"]

    smoke = _source(manifest, "charts/registry/templates/tests/registry-environment-test.yaml")
    deal = _source(manifest, "charts/e2e-tests/templates/tests/e2e-deal-test.yaml")
    secret = re.search(r"secretName: \"([^\"]+)\"", smoke)
    assert secret and secret.group(1) == "arkhai-e2e-credentials" in _make_words("TEST_SECRETS")
    assert f"secretName: {secret.group(1)}" in {line.strip() for line in deal.splitlines()}
    assert _env(smoke, "ACTIVE_PROFILES") == "helm,registry,e2e-secret"
    assert "mountPath: /app/config/config-e2e-secret.yml" in {line.strip() for line in smoke.splitlines()}


def test_each_registrys_smoke_test_reads_its_own_registry() -> None:
    """deployment-state, "Schema-isolated registry composition", scenario "A
    registry's smoke test runs in a release of several": the profile each
    instance's test layers over the release's states that instance's Service and
    the identity it signs as, an Ed25519 one among them, and the Secret holding
    the development buyer's credential is mounted as the profile after it."""
    manifest = _release_one()
    schemes = set()
    for chart in ("registry", "api-credits-registry", "inference-registry"):
        smoke = _source(manifest, f"charts/{chart}/templates/tests/registry-environment-test.yaml")
        mount = re.search(r"- name: (\S+)\n\s+mountPath: /app/config/config-registry\.yml\n", smoke)
        assert mount, f"{chart}'s smoke test mounts no registry profile"
        configmap = re.search(rf"- name: {mount.group(1)}\n\s+configMap:\n\s+name: (\S+)\n", smoke)
        assert configmap, f"{chart}'s smoke test mounts its registry profile from no ConfigMap"
        profile = json.loads(_block(_named(manifest, "ConfigMap", configmap.group(1)), "config-registry.yml"))
        signs = _registry_profile(manifest, chart)

        assert profile == {"registry": {
            "api_url": _service_url(manifest, f"{RELEASE_ONE}-{chart}"),
            "authority_id": signs["REGISTRY_AUTHORITY_ID"],
            "authority_scheme": signs["REGISTRY_AUTHORITY_SCHEME"],
            "identifier": signs["REGISTRY_AUTHORITY_IDENTIFIER"],
        }}
        assert _env(smoke, "ACTIVE_PROFILES") == "helm,registry,e2e-secret", chart
        assert re.search(r"- name: credential-profile\n\s+mountPath: /app/config/config-e2e-secret\.yml\n", smoke), chart
        assert re.search(r'- name: credential-profile\n\s+secret:\n\s+secretName: "arkhai-e2e-credentials"\n', smoke), chart
        schemes.add(profile["registry"]["authority_scheme"])
    assert schemes == {"eip191", "ed25519"}


def test_the_smoke_profile_pins_each_releases_provisioning_signer() -> None:
    """The provisioning smoke test verifies the service's responses against
    `provisioning.authority_scheme` and `authority_identifier`: each release's
    profile carries the signer its provisioning service renders, its own
    global.provisioningIdentity, whatever its scheme, and never the
    administrator credential, which is signing material."""
    ed25519 = _ok(_render(RELEASE_ONE, (UMBRELLA / "values.yaml", UMBRELLA / "fixtures/payments-ed25519-values.yaml")))
    for manifest in (_release_one(), _release_two(), ed25519):
        signer = _provisioning_document(manifest)["identity"]
        profile = _smoke_profile(manifest)["provisioning"]
        assert {"scheme": profile["authority_scheme"], "identifier": profile["authority_identifier"]} == signer
        assert "admin_credential" not in profile
    assert _smoke_profile(_release_two())["provisioning"]["authority_identifier"] != (
        _smoke_profile(_release_one())["provisioning"]["authority_identifier"]
    )


def test_each_registry_keeps_its_database_on_its_volume() -> None:
    """Release 1's registry, and the API-credits registry where it is enabled,
    keep their SQLite database under the mount of the PersistentVolumeClaim
    their chart renders, so a replaced registry pod -- `topology-up` restarts
    the registry on every run -- keeps its listings."""
    manifest = _release_one({"api-credits-registry": {"enabled": True}})
    for chart in ("registry", "api-credits-registry"):
        deployment = _source(manifest, f"charts/{chart}/templates/deployment.yaml")
        url = _registry_profile(manifest, chart)["DATABASE_URL"]
        assert url.startswith("sqlite:///"), url
        database = PurePosixPath(url.removeprefix("sqlite:///"))
        mount = re.search(r'- name: arkhai-data\n\s+mountPath: "?([^"\n]+)"?', deployment)
        claim = re.search(r'- name: arkhai-data\n\s+persistentVolumeClaim:\n\s+claimName: "?([^"\n]+)"?', deployment)
        assert mount and claim, f"{chart} mounts no claim as arkhai-data"
        assert database.is_absolute() and PurePosixPath(mount.group(1)) in database.parents, (chart, url, mount.group(1))
        _named(manifest, "PersistentVolumeClaim", claim.group(1))


def test_the_registry_smoke_test_appends_its_own_and_its_credential_profile_once() -> None:
    """The registry's own profile and then the credential profile follow the
    test's profiles whether the chart states them or global.smokeTests derives
    them, and neither is listed twice."""
    def profiles(active: str) -> str:
        overlay = {"registry": {"tests": {"activeProfiles": active}}}
        smoke = _source(_release_one(overlay), "charts/registry/templates/tests/registry-environment-test.yaml")
        return _env(smoke, "ACTIVE_PROFILES")

    assert profiles("helm,extra") == "helm,extra,registry,e2e-secret"
    assert profiles("e2e-secret,helm") == "e2e-secret,helm,registry"


def test_a_smoke_profile_named_as_the_registrys_own_is_refused() -> None:
    """It would be mounted at the own profile's path, or layered before the
    release's, whose registry the test would then read."""
    for overlay in (
        {"registry": {"tests": {"activeProfiles": "registry,helm"}}},
        {"registry": {"tests": {"credentialProfile": {"profile": "registry"}}}},
        {"global": {"smokeTests": {"config": {"profile": "registry"}}}},
    ):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, overlay)
        assert refused.returncode != 0, overlay
        assert "must name no profile registry" in refused.stderr, refused.stderr


def test_the_smoke_profile_carries_only_what_the_release_states() -> None:
    """A wallet is carried only where the release states it, and registry pins
    only for the release's own EIP-191 registry; the chart defaults mount no
    credential profile."""
    defaults = _ok(_render(RELEASE_ONE, (UMBRELLA / "values.yaml",)))
    profile = _smoke_profile(defaults)
    assert "wallet_address" not in profile["seller"]
    assert profile["registry"]["authority_id"] == "registry-a"
    smoke = _source(defaults, "charts/registry/templates/tests/registry-environment-test.yaml")
    assert "credential-profile" not in smoke and _env(smoke, "ACTIVE_PROFILES") == "helm,registry"

    # These pins carry no scheme, so an ed25519 registry identity is not pinned.
    ed25519 = _ok(_render(RELEASE_ONE, (UMBRELLA / "values.yaml", UMBRELLA / "fixtures/payments-ed25519-values.yaml")))
    registry = _smoke_profile(ed25519)["registry"]
    assert registry["authorities"] and "authority_id" not in registry and "identifier" not in registry

    # A buyer of another development account flows through; without the
    # e2e-tests chart there is no development buyer. Anvil account 3: a
    # well-known development address, never for a public network.
    other = "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
    buyer = {"e2e-tests": {"buyer": {"identity": {"identifier": other}}}}
    assert _smoke_profile(_release_one(buyer))["buyer"]["wallet_address"] == other
    without = _smoke_profile(_release_one({"e2e-tests": {"enabled": False}}))
    assert "wallet_address" not in without["buyer"]

    # A registry Bob names in registry.urls is not the release's, so the
    # profile carries its trust but no pins of the release's registry.
    external = "https://registry.example.com"  # placeholder on a reserved domain
    trust = {"authority": "registry-a", "principals": [{"scheme": "eip191", "identifier": other}]}
    elsewhere = {
        "storefront": {
            "agents": {
                "bob": {
                    "internalRegistryTrust": None,
                    "config": {"registry": {"urls": [external], "authorities": {external: trust}}},
                }
            }
        }
    }
    registry = _smoke_profile(_release_one(elsewhere))["registry"]
    assert registry["api_url"] == external and registry["authorities"] == {external: trust}
    assert "authority_id" not in registry and "identifier" not in registry


def test_a_registry_signing_as_another_identity_than_its_clients_trust_is_refused() -> None:
    """The pins are what the release's clients trust; the registry the release
    runs must sign as that identity."""
    # Anvil account 4: a well-known development address, never for a public network.
    other = {"registry": {"identity": {"principal": {"identifier": "0x15d34aaf54267db7d7c367839aaf71a00a2c6a65"}}}}
    refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, other)

    assert refused.returncode != 0, "render succeeded"
    assert "global.registryIdentity, the registry the release's clients trust, must equal registry.identity" in refused.stderr
    # Release 2 runs no registry, so it is not checked there.
    _release_two(other)


def test_topology_up_restarts_every_deployment_but_the_chain() -> None:
    """`topology-up`'s restart order is the component of every Deployment either
    release renders, in dependency order, except dev-env's: Anvil reloads its
    state file, so the contracts survive, but a restart loses every transaction
    since start-up that the other releases' volumes still refer to."""
    order = _make_words("TOPOLOGY_ROLLOUT_ORDER")
    deployments = _labelled(_release_one(), "Deployment") + _labelled(_release_two(), "Deployment")
    components = {component for _, component in deployments}

    assert order == ["registry", "api-credits-registry", "inference-registry", "provisioning", "storefront",
                     "bare-metal-storefront", "api-credits-storefront", "inference-storefront",
                     "api-credits-authority", "inference-authority", "api-credits-sample-app",
                     "inference-model-stub", "inference-meter"]
    # An api-family storefront is never ordered after its authority: it starts
    # and serves while the authority is absent.
    for domain in ("api-credits", "inference"):
        assert order.index(f"{domain}-storefront") < order.index(f"{domain}-authority")
    # The meter is ready only once it has read its authority's routes.
    assert order.index("inference-authority") < order.index("inference-meter")
    # The lane doubles are left out for the same reason as the chain: they keep
    # every payment and case in memory, which a restart loses.
    assert components == {*order, "dev-env", "payments-lane-double", "mediation-lane-double"}


# --- the API-credits domain -------------------------------------------------

_API_CREDITS = ("api-credits-registry", "api-credits-authority", "api-credits-storefront", "api-credits-sample-app")


def test_release_one_runs_the_api_credits_domain_and_release_two_none_of_it() -> None:
    """Release 1 runs each API-credits component and its Helm tests: the
    registry alias's smoke test, the authority's and the storefront's health
    tests, and the storefront's payments check. Release 2 layers the same local
    values and switches every one off, since the sample app's Service is not
    release-scoped."""
    release_one, release_two = _release_one(), _release_two()

    assert {component for _, component in _labelled(release_one, "Deployment")} >= set(_API_CREDITS)
    tests = {name for name in _test_templates(release_one) if "-api-credits-" in name}
    assert tests == {
        f"{RELEASE_ONE}-api-credits-registry-smoke-test",
        f"{RELEASE_ONE}-api-credits-authority-health-test",
        f"{RELEASE_ONE}-api-credits-storefront-health-test",
        f"{RELEASE_ONE}-api-credits-storefront-payments-check",
    }, sorted(tests)
    assert not {source for source in _sources(release_two) if "/charts/api-credits-" in source}
    assert "api-credits" not in release_two and "sample-app" not in release_two


def _api_credits_storefront_document(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "charts/api-credits-storefront/templates/configmap.yaml"),
                             "storefront.json"))


def test_release_ones_api_credits_components_name_each_other_by_service() -> None:
    """The storefront reaches the registry alias and the authority, and the
    sample app the authority, by the Services the release renders; the
    authority's route registers the sample app's fixed Service; and each pin is
    the principal the other side signs as."""
    manifest = _release_one()
    storefront = _api_credits_storefront_document(manifest)
    authority = json.loads(_block(_source(manifest, "charts/api-credits-authority/templates/configmap.yaml"),
                                  "config-production.yml"))
    routes = _block(_source(manifest, "charts/api-credits-authority/templates/configmap.yaml"), "route-definitions.yaml")
    sample_app = _source(manifest, "charts/api-credits-sample-app/templates/configmap.yaml")
    registry_url = _service_url(manifest, f"{RELEASE_ONE}-api-credits-registry")
    authority_url = _service_url(manifest, f"{RELEASE_ONE}-api-credits-authority")
    storefront_url = _service_url(manifest, f"{RELEASE_ONE}-api-credits-storefront")
    registry = _registry_profile(manifest, "api-credits-registry")

    assert storefront["registry"]["urls"] == [registry_url]
    assert storefront["registry"]["authorities"] == {registry_url: {
        "authority": registry["REGISTRY_AUTHORITY_ID"],
        "identities": [{"scheme": registry["REGISTRY_AUTHORITY_SCHEME"],
                        "identifier": registry["REGISTRY_AUTHORITY_IDENTIFIER"]}],
    }}
    assert storefront["credits"]["service_url"] == authority_url
    assert storefront["capacity"]["sites"]["default"]["url"] == authority_url
    assert storefront["base_url"] == storefront_url
    # The storefront signs as the seller the authority trusts.
    assert authority["trusted_principals"]["seller"] == [
        {"scheme": storefront["identity"]["scheme"], "identifier": storefront["identity"]["identifier"]}]
    assert f"APICREDITS_MIDDLEWARE_SERVICE_URL: {json.dumps(authority_url)}" in sample_app
    assert f"APICREDITS_MIDDLEWARE_PURCHASE_STOREFRONT_URL: {json.dumps(storefront_url)}" in sample_app
    assert f"APICREDITS_MIDDLEWARE_PURCHASE_REGISTRY_URL: {json.dumps(registry_url)}" in sample_app
    sample_app_url = _service_url(manifest, "sample-app")
    assert sample_app_url == "http://sample-app:8085"
    assert f'"endpoint":{{"base_url":"{sample_app_url}"}}' in routes
    assert '"route_id":"weather-quota","capacity":{"units":100}' in routes


_CREDITS_SCENARIO = UMBRELLA.parent / "e2e-tests" / "tests" / "e2e" / "roles" / "scenarios" / "apicredits"


def _api_credits_settings_read() -> set[str]:
    """The ``API_CREDITS`` settings the API-credit scenarios read, in lower
    case: each name a ``lane_setting`` call states whole, and each a registry
    pin builds from its prefix."""
    names: set[str] = set()
    for source in _CREDITS_SCENARIO.glob("*.py"):
        text = source.read_text()
        names |= set(re.findall(r'"API_CREDITS\.([A-Z_]+)"', text))
        suffixes = re.findall(r'"API_CREDITS\.\{prefix\}_([A-Z_]+)"', text)
        for prefix in re.findall(r'_registry_pin\("([A-Z_]+)"\)', text):
            names |= {f"{prefix}_{suffix}" for suffix in suffixes}
    return {name.lower() for name in names}


def test_release_ones_api_credit_deal_settings_are_the_release_s_own() -> None:
    """Every API_CREDITS setting the API-credit deal reads is in release 1's
    e2e-tests profile or, a credential, in the e2e-secret profile
    topology-secrets writes; each URL is a Service the release renders, and
    each pin the identity its component signs as."""
    manifest = _release_one()
    settings = _e2e_profile(manifest)["api_credits"]
    secrets = {path.split(".", 1)[1] for path in _e2e_secret_settings() if path.startswith("api_credits.")}
    storefront = _api_credits_storefront_document(manifest)
    alias = _registry_profile(manifest, "api-credits-registry")
    compute = _registry_profile(manifest)
    read = _api_credits_settings_read()

    assert "storefront_url" in read and "compute_registry_identifier" in read, read
    assert read <= set(settings) | secrets, sorted(read - set(settings) - secrets)
    assert secrets == {"storefront_admin_credential"}
    assert not set(settings) & secrets
    assert settings["storefront_url"] == _service_url(manifest, f"{RELEASE_ONE}-api-credits-storefront")
    assert settings["registry_url"] == _service_url(manifest, f"{RELEASE_ONE}-api-credits-registry")
    assert settings["compute_registry_url"] == _service_url(manifest, f"{RELEASE_ONE}-registry")
    assert (settings["storefront_scheme"], settings["storefront_identifier"]) == (
        storefront["identity"]["scheme"], storefront["identity"]["identifier"])
    assert {"scheme": settings["storefront_admin_scheme"], "identifier": storefront["identity"]["identifier"]} in (
        storefront["identity"]["admin_principals"]["identities"])
    for prefix, registry in (("registry", alias), ("compute_registry", compute)):
        assert (settings[f"{prefix}_authority_id"], settings[f"{prefix}_scheme"],
                settings[f"{prefix}_identifier"]) == (
            registry["REGISTRY_AUTHORITY_ID"], registry["REGISTRY_AUTHORITY_SCHEME"],
            registry["REGISTRY_AUTHORITY_IDENTIFIER"]), prefix


_PUBLIC_HALVES = """
import json
import sys
from market_identity import create_signer

print(json.dumps([create_signer("ed25519", open(path).read().strip()).identity.identifier for path in sys.argv[1:]]))
"""


def test_the_api_credits_pins_are_the_committed_development_identities() -> None:
    """The authority's own principal, which the storefront and the sample app
    pin, and the sample app's, which the authority trusts, are the public halves
    of the committed credentials `topology-secrets` mounts, derived through the
    interpreter ``APICREDITS_SERVICE_PYTHON`` names; without it this reports a
    skip."""
    python = os.environ.get("APICREDITS_SERVICE_PYTHON")
    if not python:
        print("skip: APICREDITS_SERVICE_PYTHON unset; the API-credits pins were not derived")
        return
    identities = UMBRELLA.parent / "dev-env" / "identities"
    derived = subprocess.run(
        [python, "-I", "-c", _PUBLIC_HALVES, str(identities / "api-credits-service.ed25519"),
         str(identities / "api-credits-gated-app.ed25519")],
        capture_output=True, text=True, timeout=120, check=False,
    )
    assert derived.returncode == 0, derived.stderr
    service, gated_app = json.loads(derived.stdout)
    manifest = _release_one()
    storefront = _api_credits_storefront_document(manifest)
    authority = json.loads(_block(_source(manifest, "charts/api-credits-authority/templates/configmap.yaml"),
                                  "config-production.yml"))
    sample_app = _source(manifest, "charts/api-credits-sample-app/templates/configmap.yaml")
    service_pin = [{"scheme": "ed25519", "identifier": service}]

    assert storefront["credits"]["expected_authorities"]["identities"] == service_pin
    assert storefront["capacity"]["sites"]["default"]["expected_authorities"]["identities"] == service_pin
    assert json.dumps(json.dumps(service_pin, separators=(",", ":"))) in sample_app
    assert authority["trusted_principals"]["service"] == [{"scheme": "ed25519", "identifier": gated_app}]


# --- the inference domain ---------------------------------------------------

_INFERENCE = ("inference-registry", "inference-authority", "inference-storefront", "inference-meter",
              "inference-model-stub")
_INFERENCE_LANE = UMBRELLA.parent / "domains" / "inference"
_LANE_ROUTES = _INFERENCE_LANE / "routes.inference.lane.yaml"
_LANE_STOREFRONT = _INFERENCE_LANE / "storefront" / "storefront.inference.lane.toml"
_INFERENCE_SCENARIO = _CREDITS_SCENARIO.parent / "inference"


def _inference_storefront_document(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "charts/inference-storefront/templates/configmap.yaml"),
                             "storefront.json"))


def _inference_authority_files(manifest: str) -> tuple[str, str]:
    """The authority's rendered profile and route document."""
    configmap = _source(manifest, "charts/inference-authority/templates/configmap.yaml")
    return _block(configmap, "config-production.yml"), _block(configmap, "route-definitions.yaml")


def _inference_meter_profile(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "charts/inference-meter/templates/configmap.yaml"),
                             "config-production.yml"))


def _model_stub_settings(manifest: str) -> dict[str, str]:
    data = _source(manifest, "charts/inference-model-stub/templates/configmap.yaml").split("\ndata:\n", 1)[1]
    return {name: json.loads(value) for name, value in re.findall(r"^  (\w+): (.+)$", data, re.MULTILINE)}


def _rendered_routes(document: str) -> list[dict]:
    """The routes of a rendered route document, which holds each on a line of its
    own as JSON, so a capacity keeps every digit."""
    header, *lines = document.splitlines()
    assert header == "routes:", header
    return [json.loads(line.removeprefix("  - ")) for line in lines]


def _lane_routes() -> list[dict]:
    """The lane's routes. Helm reads the YAML, since the standard library does not;
    each capacity is quoted first, because Helm passes a number through a float."""
    quoted, units = re.subn(r"(units: )(\d+)", r'\1"\2"', _LANE_ROUTES.read_text("utf-8"))
    with tempfile.TemporaryDirectory() as directory:
        chart = Path(directory)
        (chart / "templates").mkdir()
        (chart / "Chart.yaml").write_text("apiVersion: v2\nname: lane-routes\nversion: 0.1.0\n", "utf-8")
        (chart / "values.yaml").write_text(quoted, "utf-8")
        (chart / "templates" / "routes.yaml").write_text("read: {{ toJson .Values.routes }}\n", "utf-8")
        read = _ok(subprocess.run(["helm", "template", "lane", directory], check=False, capture_output=True, text=True))
    (routes,) = [json.loads(line.removeprefix("read: ")) for line in read.splitlines() if line.startswith("read: ")]
    assert units == len(routes), (units, routes)
    for route in routes:
        route["capacity"]["units"] = int(route["capacity"]["units"])
    return routes


def test_release_one_runs_the_inference_domain_and_release_two_none_of_it() -> None:
    """Release 1 runs each inference component and its Helm tests: the registry
    alias's smoke test and the authority's, the storefront's and the meter's
    health tests; no payments check, and none for the stub. Release 2 layers the
    same local values and switches every one off."""
    release_one, release_two = _release_one(), _release_two()

    assert {component for _, component in _labelled(release_one, "Deployment")} >= set(_INFERENCE)
    tests = {name for name in _test_templates(release_one) if "-inference-" in name}
    assert tests == {
        f"{RELEASE_ONE}-inference-registry-smoke-test",
        f"{RELEASE_ONE}-inference-authority-health-test",
        f"{RELEASE_ONE}-inference-storefront-health-test",
        f"{RELEASE_ONE}-inference-meter-health-test",
    }, sorted(tests)
    assert "inference" not in release_two


def test_release_ones_inference_components_name_each_other_by_service() -> None:
    """The storefront reaches the registry alias and the authority, the meter the
    authority and the model stub, by the Services the release renders; every
    route registers the meter's address, and a refusal for credit names the
    storefront and the registry. The storefront pins the registry's identity and
    the authority trusts the storefront's, each as its holder states it, and the
    meter pins the authority as the storefront does. The authority's and the
    meter's own identities are stated nowhere in the release, only held in the
    credentials it mounts, which
    ``test_the_inference_pins_are_the_committed_development_identities`` derives
    them from."""
    manifest = _release_one()
    storefront = _inference_storefront_document(manifest)
    profile, routes = _inference_authority_files(manifest)
    trusted = json.loads(profile)["trusted_principals"]
    meter = _inference_meter_profile(manifest)
    registry = _registry_profile(manifest, "inference-registry")
    url = {name: _service_url(manifest, f"{RELEASE_ONE}-{name}") for name in _INFERENCE}

    assert storefront["registry"]["urls"] == [url["inference-registry"]]
    assert storefront["registry"]["authorities"] == {url["inference-registry"]: {
        "authority": registry["REGISTRY_AUTHORITY_ID"],
        "identities": [{"scheme": registry["REGISTRY_AUTHORITY_SCHEME"],
                        "identifier": registry["REGISTRY_AUTHORITY_IDENTIFIER"]}],
    }}
    assert storefront["credits"]["service_url"] == url["inference-authority"]
    assert storefront["capacity"]["sites"]["default"]["url"] == url["inference-authority"]
    assert storefront["base_url"] == url["inference-storefront"]
    principal = {"scheme": storefront["identity"]["scheme"], "identifier": storefront["identity"]["identifier"]}
    assert trusted["seller"] == storefront["identity"]["admin_principals"]["identities"] == [principal]
    assert storefront["wallet"]["address"] == principal["identifier"]
    assert meter["authority"]["service_url"] == url["inference-authority"]
    assert meter["authority"]["principals"] == storefront["credits"]["expected_authorities"]["identities"]
    assert meter["market"] == {"storefront_url": url["inference-storefront"],
                               "registry_url": url["inference-registry"]}
    assert [route["upstream_base_url"] for route in meter["routes"]] == [f"{url['inference-model-stub']}/v1"]
    assert {route["endpoint"]["base_url"] for route in _rendered_routes(routes)} == {f"{url['inference-meter']}/v1"}
    chain = _service_url(manifest, f"{RELEASE_ONE}-dev-env")
    assert storefront["chains"]["anvil"]["rpc_url"] == chain.replace("http://", "ws://", 1)
    # The address book is the release's chain's, at the path its mount gives it.
    (book,) = storefront["settlement"]["alkahest"]["address_books"].values()
    deployment = _source(manifest, "charts/inference-storefront/templates/deployment.yaml")
    assert f'name: "{RELEASE_ONE}-dev-env-alkahest-addresses"' in {line.strip() for line in deployment.splitlines()}
    assert f'mountPath: "{PurePosixPath(book).parent}"' in deployment
    _named(manifest, "ConfigMap", f"{RELEASE_ONE}-dev-env-alkahest-addresses")


def test_release_ones_inference_storefront_settles_through_alkahest_alone() -> None:
    """The deployment-state scenario "The local release runs a storefront without
    payments": no payments section, CA bundle or payments check, beside the
    API-credits storefront, which has each. That its overlay holds no seller token
    is scripts/tests/test_change_build_and_helm_targets.py's, which reads back
    what `topology-secrets` writes."""
    manifest = _release_one()
    storefront = _inference_storefront_document(manifest)

    assert storefront["settlement"]["priority"] == ["alkahest.v1"]
    assert set(storefront["settlement"]) == {"schema_version", "priority", "alkahest"}
    for domain, composes in (("inference", False), ("api-credits", True)):
        documents = "\n".join(document for document in _documents(manifest)
                              if f"/charts/{domain}-storefront/templates/" in document)
        assert ("arkhai_payments" in documents) is composes, domain
        assert ("payments-ca-bundle" in documents) is composes, domain
        assert ("payments-check" in documents) is composes, domain


def test_release_one_sells_the_inference_lanes_routes_and_offers() -> None:
    """The release's routes are the inference end-to-end lane's but for the
    address each registers, its offers the lane's whole, and the model stub's
    settings the lane's, so the deal scenario reads one set of rates, models and
    capacities in both. The meter serves the first route alone, under the model
    its Helm test requires and the stub serves."""
    manifest = _release_one()
    lane = _lane_routes()
    storefront = tomllib.loads(_LANE_STOREFRONT.read_text("utf-8"))
    rendered = {route["route_id"]: route for route in _rendered_routes(_inference_authority_files(manifest)[1])}
    addressed = {route["route_id"]: {**route, "endpoint": rendered[route["route_id"]]["endpoint"]} for route in lane}

    assert len(lane) == 2 and rendered == addressed
    assert _inference_storefront_document(manifest)["offers"] == storefront["offers"]
    first = lane[0]
    served = first["resource"]["served_model_name"]
    assert [route["route_id"] for route in _inference_meter_profile(manifest)["routes"]] == [first["route_id"]]
    check = _source(manifest, "charts/inference-meter/templates/tests/health-test.yaml")
    assert json.dumps([_service_url(manifest, f"{RELEASE_ONE}-inference-meter"), served],
                      separators=(",", ":")) in check
    # The stack's Compose file states the stub's model, and the lane's the file its
    # control token is mounted as, which each stack names for itself.
    stub = dict(
        re.findall(r"- (MODEL_STUB_\w+)=(\S+)",
                   (_INFERENCE_LANE / "compose.yml").read_text("utf-8")
                   + (UMBRELLA.parent / "compose.inference-lane.yml").read_text("utf-8")))
    assert set(stub) == {"MODEL_STUB_MODEL", "MODEL_STUB_CONTROL_TOKEN_FILE"}, stub
    assert stub["MODEL_STUB_MODEL"] == served
    settings = _model_stub_settings(manifest)
    assert settings == {**stub, "MODEL_STUB_CONTROL_TOKEN_FILE": settings.get("MODEL_STUB_CONTROL_TOKEN_FILE")}


def test_release_ones_model_stub_reads_its_control_token_from_the_secret_topology_secrets_writes() -> None:
    """The stub's control token file is the one key of the Secret
    `topology-secrets` writes the committed token into, at the path its setting
    names, and the end-to-end session's copy is the same file's."""
    manifest = _release_one()
    deployment = _source(manifest, "charts/inference-model-stub/templates/deployment.yaml")
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    token_file = PurePosixPath(_model_stub_settings(manifest)["MODEL_STUB_CONTROL_TOKEN_FILE"])

    assert re.search(rf'- name: control-token\n\s+mountPath: "{token_file.parent}"\n', deployment), deployment
    source = re.search(
        rf'- name: control-token\n\s+secret:\n\s+secretName: "([^"]+)"\n\s+items:\n'
        rf'\s+- key: "([^"]+)"\n\s+path: "{token_file.name}"', deployment)
    assert source, deployment
    secret, key = source.groups()
    assert f'apply {secret} "{key}=$MODEL_STUB_CONTROL_TOKEN_FILE"' in script.splitlines()
    assert '  stub_control_token: "$(<"$MODEL_STUB_CONTROL_TOKEN_FILE")"' in script.splitlines()
    committed = (UMBRELLA / _make_variable("MODEL_STUB_CONTROL_TOKEN_FILE")).resolve()
    assert committed == UMBRELLA.parent / "dev-env" / "identities" / "model-stub-control-token"
    assert committed.is_file()


def _inference_settings_read() -> set[str]:
    """The ``INFERENCE`` settings the inference scenario reads, in lower case:
    each name a ``lane_setting`` call states whole, and each a registry pin
    builds from the prefixes its fixture lists."""
    names: set[str] = set()
    for source in _INFERENCE_SCENARIO.glob("*.py"):
        text = source.read_text()
        names |= set(re.findall(r'"INFERENCE\.([A-Z_]+)"', text))
        suffixes = re.findall(r'"INFERENCE\.\{prefix\}_([A-Z_]+)"', text)
        for listed in re.findall(r"_registry_pin\(p\) for p in \(([^)]*)\)", text):
            names |= {f"{prefix}_{suffix}" for prefix in re.findall(r'"([A-Z_]+)"', listed) for suffix in suffixes}
    return {name.lower() for name in names}


def test_release_ones_inference_deal_settings_are_the_release_s_own() -> None:
    """Every INFERENCE setting the inference deal reads is in release 1's
    e2e-tests profile or, a credential, in the e2e-secret profile
    topology-secrets writes; each URL is a Service the release renders, each pin
    the identity its component signs as, and the model the stub's. The
    meter names the same storefront and registry, since the deal holds a refusal
    for credit to the addresses it bought at."""
    manifest = _release_one()
    settings = _e2e_profile(manifest)["inference"]
    secrets = {path.split(".", 1)[1] for path in _e2e_secret_settings() if path.startswith("inference.")}
    read = _inference_settings_read()

    assert {"meter_url", "registry_identifier", "compute_registry_url", "api_credits_registry_scheme"} <= read, read
    assert read <= set(settings) | secrets, sorted(read - set(settings) - secrets)
    assert secrets == {"seller_marketplace_credential", "service_admin_credential",
                       "meter_marketplace_credential", "stub_control_token"}
    assert not set(settings) & secrets
    for setting, service in (("meter_url", "inference-meter"), ("storefront_url", "inference-storefront"),
                             ("service_url", "inference-authority"), ("stub_url", "inference-model-stub"),
                             ("registry_url", "inference-registry"), ("compute_registry_url", "registry"),
                             ("api_credits_registry_url", "api-credits-registry")):
        assert settings[setting] == _service_url(manifest, f"{RELEASE_ONE}-{service}"), setting
    for prefix, chart in (("registry", "inference-registry"), ("compute_registry", "registry"),
                          ("api_credits_registry", "api-credits-registry")):
        registry = _registry_profile(manifest, chart)
        assert (settings[f"{prefix}_authority_id"], settings[f"{prefix}_scheme"],
                settings[f"{prefix}_identifier"]) == (
            registry["REGISTRY_AUTHORITY_ID"], registry["REGISTRY_AUTHORITY_SCHEME"],
            registry["REGISTRY_AUTHORITY_IDENTIFIER"]), prefix
    storefront = _inference_storefront_document(manifest)["identity"]
    assert (settings["storefront_scheme"], settings["storefront_identifier"]) == (
        storefront["scheme"], storefront["identifier"])
    meter = _inference_meter_profile(manifest)
    assert [principal["identifier"] for principal in meter["authority"]["principals"]] == [
        settings["service_authority_identifier"]]
    market = meter["market"]
    assert market["storefront_url"] == settings["storefront_url"]
    assert market["registry_url"] == settings["registry_url"]
    assert _model_stub_settings(manifest)["MODEL_STUB_MODEL"] == settings["served_model_name"]


def test_the_inference_storefronts_account_is_no_other_components_signer() -> None:
    """Two senders on one account race on its nonces, so the inference
    storefront's principal and wallet appear in no other component of either
    release but its authority, which trusts it as the seller, and the
    end-to-end tests, which pin it and sign administrator requests as it but
    send no transaction, and `topology-secrets` derives no other key at its
    index."""
    release_one = _release_one()
    account = _inference_storefront_document(release_one)["identity"]["identifier"]
    naming = {line.split("/")[2] for manifest in (release_one, _release_two())
              for document in _documents(manifest) if account in document.lower()
              for line in document.splitlines() if line.startswith("# Source: ")}
    accounts = dict(re.findall(r"^DEV_ACCOUNT_(\w+)\s*:= (\d+)$", MAKEFILE.read_text(), re.MULTILINE))

    assert naming == {"inference-storefront", "inference-authority", "e2e-tests"}, naming
    index = accounts.pop("INFERENCE_STOREFRONT")
    assert index not in accounts.values(), accounts


_DEVELOPMENT_ADDRESS = """
import json
import sys
from eth_account import Account

Account.enable_unaudited_hdwallet_features()
mnemonic, index = sys.argv[1:]
print(json.dumps(Account.from_mnemonic(mnemonic, account_path=f"m/44'/60'/0'/0/{index}").address.lower()))
"""


def test_the_inference_authoritys_one_administrator_is_the_operator_topology_secrets_derives() -> None:
    """The authority trusts one `admin`, the operator, whose account nothing else
    in either release signs as: `topology-secrets` derives the end-to-end
    session's operator credential at its index and no other key there, and no
    other component names it. That the index derives the principal is read
    through the interpreter ``INFERENCE_SERVICE_PYTHON`` names; without it that
    check reports a skip."""
    release_one = _release_one()
    trusted = json.loads(_inference_authority_files(release_one)[0])["trusted_principals"]
    (operator,) = trusted["admin"]
    makefile = MAKEFILE.read_text()
    accounts = dict(re.findall(r"^DEV_ACCOUNT_(\w+)\s*:= (\d+)$", makefile, re.MULTILINE))
    index = accounts.pop("INFERENCE_OPERATOR")
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    naming = {line.split("/")[2] for manifest in (release_one, _release_two())
              for document in _documents(manifest) if operator["identifier"] in document.lower()
              for line in document.splitlines() if line.startswith("# Source: ")}

    assert operator["scheme"] == "eip191" and operator not in (*trusted["seller"], *trusted["service"])
    assert index not in accounts.values(), accounts
    assert naming == {"inference-authority"}, naming
    assert '  service_admin_credential: "$(key "$DEV_ACCOUNT_INFERENCE_OPERATOR")"' in script.splitlines()
    mnemonic = re.search(r"^DEV_MNEMONIC := (.+)$", makefile, re.MULTILINE).group(1)
    derived = _read_with("INFERENCE_SERVICE_PYTHON", _DEVELOPMENT_ADDRESS, mnemonic, index)
    if derived is not None:
        assert derived == operator["identifier"]


def _read_with(variable: str, probe: str, *arguments: str, stdin: str = "",
               environment: dict[str, str] | None = None) -> object | None:
    """What ``probe`` prints as JSON under the interpreter ``variable`` names, with
    only PATH and ``environment`` in its environment, so no setting of this
    process's reaches a loader; None, saying so, without that interpreter."""
    python = os.environ.get(variable)
    if not python:
        print(f"skip: {variable} unset; release 1's inference configuration was not read through it")
        return None
    with tempfile.TemporaryDirectory() as directory:
        read = subprocess.run(
            [python, "-c", probe, *arguments], input=stdin, cwd=directory,
            env={"PATH": os.environ.get("PATH", ""), **(environment or {})},
            capture_output=True, text=True, timeout=120, check=False,
        )
    assert read.returncode == 0, read.stderr
    return json.loads(read.stdout.strip().splitlines()[-1])


def test_the_inference_pins_are_the_committed_development_identities() -> None:
    """The registry's, the authority's and the meter's principals, each pinned by
    the components that answer to it, are the public halves of the committed
    credentials `topology-secrets` mounts, derived through the interpreter
    ``INFERENCE_SERVICE_PYTHON`` names; without it this reports a skip."""
    files = [UMBRELLA / _make_variable(f"INFERENCE_{role}_CREDENTIAL_FILE") for role in ("REGISTRY", "SERVICE", "METER")]
    assert [path.resolve().parent for path in files] == [UMBRELLA.parent / "dev-env" / "identities"] * 3
    derived = _read_with("INFERENCE_SERVICE_PYTHON", _PUBLIC_HALVES, *(str(path.resolve()) for path in files))
    if derived is None:
        return
    registry, service, meter = ([{"scheme": "ed25519", "identifier": identifier}] for identifier in derived)
    manifest = _release_one()
    storefront = _inference_storefront_document(manifest)
    (trust,) = storefront["registry"]["authorities"].values()

    assert trust["identities"] == registry
    assert storefront["credits"]["expected_authorities"]["identities"] == service
    assert storefront["capacity"]["sites"]["default"]["expected_authorities"]["identities"] == service
    assert _inference_meter_profile(manifest)["authority"]["principals"] == service
    assert json.loads(_inference_authority_files(manifest)[0])["trusted_principals"]["service"] == meter


_INFERENCE_SERVICE_PROBE = """
import json, os, sys
from pathlib import Path

profile, document = json.loads(sys.stdin.read())
Path("config-production.yml").write_text(profile)
os.environ.update(CONFIG_DIRECTORY=os.getcwd(), ACTIVE_PROFILES="production")
from arkhai_api_authority.routes import parse_route_definitions
from inference_service.config import CAPACITY_PROFILE, settings
from market_site.identity import resolve_trusted_principals

routes, problems = parse_route_definitions(document)
print(json.dumps({
    "problems": [str(problem) for problem in problems],
    "principals": {role: [identity.identifier for identity in trusted.identities]
                   for role, trusted in resolve_trusted_principals(settings.trusted_principals).items()},
    "routes": {route.route_id: [route.capacity.units,
                                CAPACITY_PROFILE.route_resource.model_validate(route.resource).served_model_name]
               for route in routes},
}))
"""


def test_the_inference_service_reads_release_ones_profile_and_routes() -> None:
    """The service's configuration module reads the profile the release renders,
    the family's parser its route document, and the domain's model each route's
    resource, every capacity to the unit."""
    manifest = _release_one()
    profile, routes = _inference_authority_files(manifest)
    read = _read_with("INFERENCE_SERVICE_PYTHON", _INFERENCE_SERVICE_PROBE, stdin=json.dumps([profile, routes]))
    if read is None:
        return

    assert read == {
        "problems": [],
        "principals": {role: [identity["identifier"] for identity in identities]
                       for role, identities in json.loads(profile)["trusted_principals"].items()},
        "routes": {route["route_id"]: [route["capacity"]["units"], route["resource"]["served_model_name"]]
                   for route in _lane_routes()},
    }


_INFERENCE_STOREFRONT_PROBE = """
import json, os, sys
from pathlib import Path

Path("arkhai").mkdir()
Path("arkhai", "storefront.json").write_text(sys.stdin.read())
os.environ["XDG_CONFIG_HOME"] = os.getcwd()
from inference_storefront.settlement_composition import validate_mechanism_configuration
from inference_storefront.startup_refusal import require_startable_storefront
from inference_storefront.utils import config

require_startable_storefront()
validate_mechanism_configuration()
print(json.dumps({
    "base_url": config.settings.get("base_url"),
    "credits": config.credits_service_url(),
    "registries": sorted(config.resolve_registry_authorities()),
    "sites": sorted(config.configured_site_ids()),
    "mechanisms": config.settlement_config_mapping()["priority"],
}))
"""


def test_the_inference_storefront_reads_release_ones_document() -> None:
    """The storefront's startup refusal and mechanism validation accept the
    document the release renders, given the signing credential of the account it
    states, which its startup refusal resolves its signer from."""
    manifest = _release_one()
    document = _inference_storefront_document(manifest)
    read = _read_with(
        "INFERENCE_STOREFRONT_PYTHON", _INFERENCE_STOREFRONT_PROBE, stdin=json.dumps(document),
        # Anvil account 7's published key, never for a public network.
        environment={"ARKHAI_IDENTITY_CREDENTIAL":
                     "0x4bbbf85ce3377467afe5d46f804f221813b2bb87f24d81f60f1fcdbf7cbf4356"},
    )
    if read is None:
        return

    assert read == {
        "base_url": _service_url(manifest, f"{RELEASE_ONE}-inference-storefront"),
        "credits": _service_url(manifest, f"{RELEASE_ONE}-inference-authority"),
        "registries": [_service_url(manifest, f"{RELEASE_ONE}-inference-registry")],
        "sites": ["default"],
        "mechanisms": ["alkahest.v1"],
    }


_INFERENCE_METER_PROBE = """
import os, sys
from pathlib import Path

Path("config-production.yml").write_text(sys.stdin.read())
os.environ.update(CONFIG_DIRECTORY=os.getcwd(), ACTIVE_PROFILES="production")
from inference_meter_service.config import load_settings

print(load_settings().model_dump_json())
"""


def test_the_inference_meter_reads_release_ones_profile() -> None:
    """The meter's loader, which refuses an unknown key, accepts the profile the
    release renders, on wall time as the release runs."""
    profile = _inference_meter_profile(_release_one())
    read = _read_with("INFERENCE_METER_PYTHON", _INFERENCE_METER_PROBE, stdin=json.dumps(profile))
    if read is None:
        return

    assert isinstance(read, dict)
    for section in ("authority", "market"):
        assert {key: read[section][key] for key in profile[section]} == profile[section], section
    assert [{key: route[key] for key in stated} for route, stated in zip(read["routes"], profile["routes"], strict=True)
            ] == profile["routes"]
    assert read["time"] == {"source": "wall", "control_token": None}


def _mapping_under(lines: list[str], header: str) -> dict[str, str]:
    """The ``key: value`` lines nested under the first line equal to ``header``,
    at the next indentation, with any quotes around a value removed."""
    start = lines.index(header)
    indent = " " * (len(header) - len(header.lstrip()) + 2)
    mapping = {}
    for line in lines[start + 1 :]:
        if not line.startswith(indent) or line.startswith(indent + " "):
            break
        key, value = line.strip().split(": ", 1)
        mapping[key.strip('"')] = value.strip('"')
    return mapping


_TEST_HOOK = re.compile(r'^\s+"?helm\.sh/hook"?: "?test"?$', re.MULTILINE)


def _selectors_and_test_pods(
    manifest: str,
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Every rendered Deployment's ``spec.selector.matchLabels`` and Service's
    ``spec.selector``, each by its kind and name, and every Pod annotated
    ``helm.sh/hook: test``'s labels, by its name."""
    selectors, test_pods = {}, {}
    for document in _documents(manifest):
        lines = document.splitlines()
        deployment = "kind: Deployment" in lines
        service = "kind: Service" in lines and "  selector:" in lines
        test_pod = "kind: Pod" in lines and _TEST_HOOK.search(document) is not None
        if not (deployment or service or test_pod):
            continue
        name = next(line.split(": ", 1)[1].strip('"') for line in lines if line.startswith("  name: "))
        if deployment:
            selectors[f"Deployment/{name}"] = _mapping_under(lines, "    matchLabels:")
        elif service:
            selectors[f"Service/{name}"] = _mapping_under(lines, "  selector:")
        else:
            test_pods[name] = _mapping_under(lines, "  labels:")
    return selectors, test_pods


def _test_templates(manifest: str) -> dict[str, str]:
    """Every Pod rendered from a chart's ``templates/tests/``: its name, and
    the template it was rendered from, from ``templates/tests/`` on."""
    templates = {}
    for document in _documents(manifest):
        lines = document.splitlines()
        source = next(
            (line for line in lines if line.startswith("# Source: ") and "/templates/tests/" in line),
            None,
        )
        if "kind: Pod" in lines and source is not None:
            name = next(line.split(": ", 1)[1].strip('"') for line in lines if line.startswith("  name: "))
            templates[name] = source[source.index("templates/tests/") :]
    return templates


#: The test templates each topology release renders a Pod from, so a test pod
#: that stops rendering fails here rather than leaving nothing to check.
_EXPECTED_TEST_TEMPLATES = {
    RELEASE_ONE: {
        "templates/tests/registry-environment-test.yaml",
        "templates/tests/storefront-environment-test.yaml",
        "templates/tests/provisioning-smoke-test.yaml",
        "templates/tests/e2e-deal-test.yaml",
        "templates/tests/chain-environment-test.yaml",
        "templates/tests/payments-check-test.yaml",
        "templates/tests/mediation-check-test.yaml",
        "templates/tests/health-test.yaml",
    },
    RELEASE_TWO: {
        "templates/tests/provisioning-smoke-test.yaml",
        "templates/tests/health-test.yaml",
        "templates/tests/payments-check-test.yaml",
    },
}


def test_no_test_pod_carries_a_workload_selector() -> None:
    """The deployment-state scenario "Both topology releases are rendered", a
    static stand-in for selecting a workload's pods in a cluster: no Helm test
    pod carries all of any Deployment's or Service's selector, since every test
    pod lacks ``app.kubernetes.io/name``, which every selector requires, and
    each carries its release's instance label and ``component: test``."""
    for release_name, release in ((RELEASE_ONE, _release_one()), (RELEASE_TWO, _release_two())):
        selectors, test_pods = _selectors_and_test_pods(release)
        templates = _test_templates(release)
        # Every test template's Pod is read as a test pod, so none escapes the
        # checks below by a hook annotation spelled some other way.
        assert set(test_pods) == set(templates), (sorted(test_pods), release_name)
        assert set(templates.values()) == _EXPECTED_TEST_TEMPLATES[release_name], (
            sorted(templates.values()),
            release_name,
        )
        assert any(key.startswith("Service/") for key in selectors), (sorted(selectors), release_name)
        assert selectors and test_pods, (sorted(selectors), sorted(test_pods))
        assert all("app.kubernetes.io/name" in selector for selector in selectors.values()), selectors
        for pod, labels in test_pods.items():
            assert labels.get("app.kubernetes.io/component") == "test", (pod, labels)
            assert labels.get("app.kubernetes.io/instance") == release_name, (pod, labels)
            assert "app.kubernetes.io/name" not in labels, (pod, labels)
            for deployment, selector in selectors.items():
                assert not selector.items() <= labels.items(), (pod, deployment)


def _secret_references(manifest: str) -> set[str]:
    named = re.findall(r'secretName: "?([^"\s]+)"?', manifest)
    keyed = re.findall(r'secretKeyRef:\n\s+name: "?([^"\s]+)"?', manifest)
    # A source of a projected volume, as the inference meter mounts its
    # credentials.
    projected = re.findall(r'- secret:\n\s+name: "?([^"\s]+)"?', manifest)
    return {*named, *keyed, *projected}


def test_topology_secrets_creates_every_secret_both_releases_read() -> None:
    """`topology-secrets` creates exactly the Secrets the two releases'
    workloads and Helm tests reference, which are the ones the topology
    targets check for."""
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    created = set(re.findall(r"^(?:credential|apply) (\S+)", script, re.MULTILINE))
    referenced = _secret_references(_release_one()) | _secret_references(_release_two())
    checked = {*_make_words("LOCAL_SECRETS"), *_make_words("TOPOLOGY_SECRETS"), *_make_words("TEST_SECRETS")}

    assert created == referenced == checked, (created, referenced, checked)


def _container_env_names(document: str) -> list[str]:
    """The variable names of the first container ``env`` block in ``document``:
    the list items nested under its ``env:`` line."""
    lines = document.splitlines()
    start = next(index for index, line in enumerate(lines) if line.strip() == "env:")
    indent = len(lines[start]) - len(lines[start].lstrip())
    names = []
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        match = re.fullmatch(r"\s*- name: \"?([^\"]+)\"?", line)
        if match:
            names.append(match.group(1))
    return names


def _configmap_references(manifest: str) -> set[str]:
    return set(re.findall(r'configMap:\n\s+name: "?([^"\s]+)"?', manifest))


def _rendered_names(manifest: str, kind: str) -> set[str]:
    names = set()
    for document in _documents(manifest):
        lines = document.splitlines()
        if f"kind: {kind}" in lines:
            names.add(next(line.split(": ", 1)[1].strip('"') for line in lines if line.startswith("  name: ")))
    return names


def test_topology_secrets_creates_every_configmap_the_releases_read_and_no_chart_renders() -> None:
    """The one such ConfigMap is the storefronts' CA bundle, created from the
    lane doubles' committed lane CA under the key both storefronts
    mount; `check-local-secrets` checks for it. Neither storefront reads a
    payments key from a Secret key: the key is in the runtime Secret's overlay
    each mounts (scripts/tests/test_change_build_and_helm_targets.py runs the
    script and reads the overlays it writes)."""
    release_one, release_two = _release_one(), _release_two()
    referenced = _configmap_references(release_one) | _configmap_references(release_two)
    rendered = _rendered_names(release_one, "ConfigMap") | _rendered_names(release_two, "ConfigMap")
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    created = set(re.findall(r"kubectl create configmap (\S+)", script))

    assert referenced - rendered == created == set(_make_words("LOCAL_CONFIGMAPS")) == {"payments-ca-bundle"}
    assert '"--from-file=ca-bundle.pem=$PAYMENTS_LANE_CA_FILE"' in script
    assert (UMBRELLA / _make_variable("PAYMENTS_LANE_CA_FILE")).resolve() == LANE_CA
    assert (UMBRELLA / _make_variable("PAYMENTS_LANE_ENV")).resolve() == DOUBLE / "scripts" / "lane_env.py"
    for manifest, chart, runtime in (
        (release_one, "storefront", "arkhai-bob-runtime"),
        (release_two, "bare-metal-storefront", "arkhai-bare-metal-storefront-runtime"),
    ):
        for path in ("templates/deployment.yaml", "templates/tests/payments-check-test.yaml"):
            document = _source(manifest, f"charts/{chart}/{path}")
            assert re.search(r'configMap:\n\s+name: "payments-ca-bundle"\n\s+items:\n\s+- key: "ca-bundle.pem"', document)
            assert re.search(rf'secret:\n\s+secretName: "{runtime}"\n\s+items:\n\s+- key: "?storefront\.secrets\.toml"?', document)
            # The configuration directory and the signing credential, and no
            # payments variable.
            assert _container_env_names(document) == ["XDG_CONFIG_HOME", "ARKHAI_IDENTITY_CREDENTIAL"], (chart, path)


# --- the payments rehearsal -------------------------------------------------


def _fixture(name: str) -> dict:
    with (DOUBLE / "fixtures" / name).open("rb") as handle:
        return tomllib.load(handle)


def _recommended_mediation_double() -> dict:
    """The mediation double's identity, params and advertisement, as a registry
    recommends it, from its committed fixture."""
    with MEDIATION_AUTHORITY.open("rb") as handle:
        authority = tomllib.load(handle)
    return {key: authority[key] for key in
            ("interface", "origin", "account", "record_key", "params", "advertisement")}


def _lane_runner_payments() -> dict:
    """The lanes' shared runner profile's `payments` mapping. Each top-level
    section is one flat mapping of JSON scalars, quoted strings, numbers and
    booleans, read here line by line because this suite has no YAML parser."""
    path = UMBRELLA.parent / "e2e-tests" / "config" / "config-payments-lane.yml"
    values = {}
    section = None
    for line in path.read_text(encoding="utf-8").splitlines():
        heading = re.fullmatch(r"([a-z_]+):", line)
        if heading:
            section = heading[1]
            continue
        match = re.fullmatch(r"  ([a-z_]+): (.+)", line)
        if match and section == "payments":
            values[match[1]] = json.loads(match[2])
    return values


def _bob_document(manifest: str) -> dict:
    return json.loads(_block(_source(manifest, "charts/storefront/templates/configmap.yaml"), "storefront.json"))


def test_the_two_releases_run_one_payments_double_and_both_storefronts_reach_it() -> None:
    """Release 1 runs the double; release 2 runs none and its storefront reaches
    release 1's by the Service name, `payments-double`, that is the same in every
    release and is the name the double's certificate covers."""
    release_one, release_two = _release_one(), _release_two()

    deployments = [name for name, component in _labelled(release_one, "Deployment") if component == "payments-lane-double"]
    assert deployments == [f"{RELEASE_ONE}-payments-lane-double"]
    assert not any("/charts/payments-lane-double/" in source for source in _sources(release_two))
    service = _named(release_one, "Service", "payments-double")
    port = re.search(r"^\s+port: (\d+)$", service, re.MULTILINE)
    assert port, "Service payments-double renders no port"
    url = f"https://payments-double:{port.group(1)}"
    assert url == lane_env.SERVICE_URL
    for document in (_bob_document(release_one), _storefront_document(release_two)):
        assert document["Settlement"]["arkhai_payments"]["service_url"] == url


def _recommended_dispute_authorities(manifest: str) -> list:
    profile = _registry_profile(manifest)
    assert "REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES" in profile, "the registry recommends no dispute authority"
    return json.loads(profile["REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES"])


def test_the_local_payments_values_are_the_payments_doubles_committed_fixtures() -> None:
    """Each payments value the two releases state restates the double's
    fixtures: the receipt identity and fee each storefront pins -- Bob, the
    API-credits storefront, and release 2's -- the seller account each payments
    check reads, and the e2e-tests chart's PAYMENTS
    settings, which are the ones a Compose lane's runner receives. The registry
    recommends the mediation double, restating its fixture. No storefront uses
    development authentication."""
    accounts = _fixture("accounts.toml")
    release_one, release_two = _release_one(), _release_two()
    seller = accounts["accounts"]["seller"]["account"]

    for manifest, document, settlement, check in (
        (release_one, _bob_document(release_one), "Settlement", "charts/storefront/templates/tests/payments-check-test.yaml"),
        (release_one, _api_credits_storefront_document(release_one), "settlement",
         "charts/api-credits-storefront/templates/tests/payments-check-test.yaml"),
        (release_two, _storefront_document(release_two), "Settlement",
         "charts/bare-metal-storefront/templates/tests/payments-check-test.yaml"),
    ):
        payments = document[settlement]["arkhai_payments"]
        assert payments["enabled"] is True
        assert payments["service_identity"] == accounts["receipt_identity"]
        assert payments["fee_bps"] == accounts["fee_bps"]
        assert payments["livemode"] is False
        # Trust through the chart's derived path to the mounted lane CA; the key
        # is in the runtime overlay, never named or stated in the public document.
        assert payments["ca_bundle_path"] == "/etc/arkhai/ca/ca-bundle.pem"
        assert not {"api_key", "api_key_env", "development_auth"} & set(payments)
        assert "arkhai.payments.v1" in document[settlement]["priority"]
        # The compute charts list the check's command one argument a line; the
        # api-family chart writes it as one JSON list.
        command = _source(manifest, check)
        assert f'- "{seller}"' in {line.strip() for line in command.splitlines()} or (
            f'"--account","{seller}"]' in command), check
        assert "development_auth" not in manifest

    assert _recommended_dispute_authorities(release_one) == [_recommended_mediation_double()]

    # The release's runner profile states the lanes' public payments settings, as
    # the lanes' committed runner profile does, which test_lane_env.py holds to
    # the same fixtures.
    profile = _smoke_profile(release_one)["payments"]
    assert profile == {
        "service_url": lane_env.SERVICE_URL,
        "service_identity": accounts["receipt_identity"]["identifier"],
        "fee_bps": accounts["fee_bps"],
        "livemode": False,
        "lane_owned": True,
        "api_key_env": _lane_runner_payments()["api_key_env"],
        "buyer_account": accounts["accounts"]["buyer"]["account"],
        "seller_account": seller,
    }
    lane = _lane_runner_payments()
    assert {key: lane[key] for key in profile} == profile
    assert "payments" not in _smoke_profile(release_two)


def test_bobs_mediation_check_reads_the_mediation_double_his_credential_names() -> None:
    """Release 1 runs the mediation double behind `mediation-double`, the name
    its leaf covers, and release 2 runs none. Bob's mediation check names the
    origin that Service answers, which is the double's fixture origin and the
    origin of the dispute credential his runtime overlay copies from his Compose
    overlay, so the check selects that credential."""
    release_one, release_two = _release_one(), _release_two()

    deployments = [name for name, component in _labelled(release_one, "Deployment")
                   if component == "mediation-lane-double"]
    assert deployments == [f"{RELEASE_ONE}-mediation-lane-double"]
    assert not any("/charts/mediation-lane-double/" in source for source in _sources(release_two))
    service = _named(release_one, "Service", "mediation-double")
    port = re.search(r"^\s+port: (\d+)$", service, re.MULTILINE)
    assert port, "Service mediation-double renders no port"
    origin = f"https://mediation-double:{port.group(1)}"

    check = _source(release_one, "charts/storefront/templates/tests/mediation-check-test.yaml")
    assert f'- "{origin}"' in {line.strip() for line in check.splitlines()}
    assert _recommended_mediation_double()["origin"] == origin
    with BOB_COMPOSE_SECRETS.open("rb") as handle:
        (credential,) = tomllib.load(handle)["DisputeCredential"]
    assert credential["origin"] == origin


def test_the_e2e_tests_chart_refuses_a_payments_credential() -> None:
    """The PAYMENTS settings render into a ConfigMap, so the parties'
    marketplace credentials and development authentication are refused."""
    for key, value in (
        ("buyer_marketplace_credential", "x"),
        ("seller_marketplace_credential", "x"),
        ("development_auth", True),
    ):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"e2e-tests": {"payments": {key: value}}})
        assert refused.returncode != 0, key
        assert key in refused.stderr, refused.stderr


def test_topology_secrets_creates_the_volume_the_deal_test_mounts() -> None:
    """The claim `topology-secrets` creates, and `topology-check` checks for, is
    the one release 1's deal test mounts; release 2 runs no deal test."""
    deal = _source(_release_one(), "charts/e2e-tests/templates/tests/e2e-deal-test.yaml")
    mounted = set(re.findall(r'claimName: "?([^"\s]+)"?', deal))
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()

    assert mounted == set(_make_words("TEST_VOLUMES")) == {"arkhai-buyer-profiles"}
    assert "for claim in $TEST_VOLUMES; do" in script
    assert not any("/charts/e2e-tests/" in source for source in _sources(_release_two()))


def test_release_one_still_refuses_a_provisioning_service_that_does_not_trust_bob() -> None:
    # The bare-metal storefront's principal, Anvil account 8: a well-known
    # development address, never for a public network.
    distrusted = {
        "provisioning": {
            "storefrontIdentity": {
                "principals": [{"scheme": "eip191", "identifier": "0x23618e81e3f5cdf7f54c3d65f7fbc0abf5b21e8f"}]
            }
        }
    }
    refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, distrusted)

    assert refused.returncode != 0, "render succeeded"
    assert "must include the active storefront signer principal" in refused.stderr


def test_one_release_running_both_storefronts_on_its_provisioning_service_is_refused() -> None:
    """The release's provisioning service trusts and calls back one storefront,
    so a bare-metal storefront bound to it beside Bob is refused, naming the
    second release that runs it; bound to a site of its own it is not."""
    both = {"bare-metal-storefront": {"enabled": True}}
    refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, both)

    assert refused.returncode != 0, "render succeeded"
    assert "run the bare-metal storefront as a second release" in refused.stderr
    assert OVERLAY.name in refused.stderr and "make helm-topology-up" in refused.stderr
    own_site = {
        "bare-metal-storefront": {
            "enabled": True,
            "internalRegistryTrust": None,
            "config": {
                # Placeholder URLs on a reserved domain.
                "registry": {"urls": ["https://registry.example.com"]},
                "capacity": {"sites": {"site-a": "https://site-a.example.com"}},
            },
        }
    }
    _ok(_render(RELEASE_ONE, RELEASE_ONE_VALUES, own_site))

    # A later values file removing those sites leaves the derived `default` site on
    # the release's provisioning service, which the release refuses again: the
    # check reads the bare-metal config with its nulls removed.
    with tempfile.NamedTemporaryFile("w", suffix=".json") as stated:
        json.dump(own_site, stated)
        stated.flush()
        removed = _render(
            RELEASE_ONE,
            (*RELEASE_ONE_VALUES, Path(stated.name)),
            {"bare-metal-storefront": {"config": {"capacity": {"sites": None}}}},
        )
    assert removed.returncode != 0, "render succeeded"
    assert "run the bare-metal storefront as a second release" in removed.stderr, removed.stderr


# --- the registry's profile -------------------------------------------------


def _resolver_environment(deployment: str) -> dict[str, str]:
    """The registry container's whole ``env`` block, as name and value.

    The application container's, after the migration init container's, which
    the registry chart's own render test holds equal to it."""
    application = deployment.split("\n      containers:\n", 1)[1]
    block = application.split("          env:\n", 1)[1].split("          volumeMounts:\n", 1)[0]
    pairs = re.findall(r'- name: (\S+)\n\s+value: "?([^"\n]*)"?', block)
    assert len(pairs) == block.count("- name: "), f"an env entry is not a plain value: {block}"
    return dict(pairs)


_REGISTRY_SETTINGS = {
    "REGISTRY_AUTHORITY_ID",
    "REGISTRY_AUTHORITY_SCHEME",
    "REGISTRY_AUTHORITY_IDENTIFIER",
    "REGISTRY_AUTHORITY_CREDENTIAL_FILE",
    "REGISTRY_FILTER_SPEC_PATH",
    "REGISTRY_ACCOUNT_ISSUERS",
    "REGISTRY_DESCRIPTOR_BASE_URL",
    "REGISTRY_DESCRIPTOR_DISPLAY_NAME",
    "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY",
    "DATABASE_URL",
    "PORT",
    "HOST",
    "LOG_LEVEL",
    "ROOT_PATH",
    "REGISTRY_REQUIRE_READ_API_KEY",
    "REGISTRY_REQUIRE_WRITE_API_KEY",
    "REGISTRY_RFQS_ENABLED",
}


def test_each_registry_renders_its_settings_as_a_profile_and_sets_only_the_resolver_variables() -> None:
    """The deployment-state scenario "The registry chart renders a release",
    without a secret profile: each registry, the default and the API-credit
    alias, renders its identity, descriptor, settings, port and filter
    specification into its own `config-production.env`, mounted under the
    configuration directory, and its pod environment holds only the two
    resolver variables. The settings nothing reads are not rendered. The local
    release's own secret profile, its administrator key and custody's keyset, is
    cleared here."""
    manifest = _release_one({"api-credits-registry": {"enabled": True, "secretProfile": {"secretName": "", "profile": ""}},
                             "registry": {"secretProfile": {"secretName": "", "profile": ""}}})
    expected = {
        "registry": {
            "REGISTRY_AUTHORITY_ID": "registry-a",
            "REGISTRY_FILTER_SPEC_PATH": "/app/filter-spec.yaml",
            "REGISTRY_DESCRIPTOR_DISPLAY_NAME": "Local VM Compute Registry",
        },
        "api-credits-registry": {
            "REGISTRY_AUTHORITY_ID": "registry-api-credits",
            "REGISTRY_FILTER_SPEC_PATH": "/app/filter-spec-apicredits.yaml",
            "REGISTRY_DESCRIPTOR_DISPLAY_NAME": "Local API Credits Registry",
        },
    }
    for chart, own in expected.items():
        profile = _registry_profile(manifest, chart)
        deployment = _source(manifest, f"charts/{chart}/templates/deployment.yaml")
        name = f"{RELEASE_ONE}-{chart}"

        # Release 1's registry alone recommends the mediation double.
        recommends = {"REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES"} if chart == "registry" else set()
        assert set(profile) == _REGISTRY_SETTINGS | recommends, sorted(profile)
        assert {key: profile[key] for key in own} == own
        assert profile["PORT"] == _service_url(manifest, name).rsplit(":", 1)[1]
        assert profile["REGISTRY_REQUIRE_READ_API_KEY"] == profile["REGISTRY_REQUIRE_WRITE_API_KEY"] == "false"
        assert profile["ROOT_PATH"] == "" and profile["HOST"] == "0.0.0.0" and profile["LOG_LEVEL"] == "info"
        assert profile["REGISTRY_ACCOUNT_ISSUERS"] == "[]"
        # The credential file the profile names is the Secret key the pod mounts.
        mount = re.search(r'- name: registry-identity\n\s+mountPath: "?([^"\n]+)"?', deployment)
        item = re.search(r"- name: registry-identity\n\s+secret:\n.*?\n\s+path: \"?([^\"\n]+)\"?", deployment, re.DOTALL)
        assert mount and item, f"{chart} mounts no signer credential"
        assert profile["REGISTRY_AUTHORITY_CREDENTIAL_FILE"] == f"{mount.group(1)}/{item.group(1)}"
        # RFQs on, the keyset arriving in the secret profile, so the pod mounts
        # nothing for it.
        assert profile["REGISTRY_RFQS_ENABLED"] == "true"
        assert "custody" not in deployment, f"{chart} mounts something for introduction custody"

        assert _resolver_environment(deployment) == {"CONFIG_DIRECTORY": "/app/config", "ACTIVE_PROFILES": "production"}
        lines = {line.strip() for line in deployment.splitlines()}
        assert {"mountPath: /app/config/config-production.env", "subPath: config-production.env"} <= lines
        assert f'name: "{name}-config"' in lines
        assert "secret-profile" not in deployment
        _named(manifest, "ConfigMap", f"{name}-config")


def test_every_local_registry_offering_rfqs_layers_the_secret_profile_carrying_the_keyset() -> None:
    """Each registry of the local release, the API-credit alias where enabled,
    offers RFQs and layers the secret profile `topology-secrets` writes with
    introduction custody's keyset line, so none starts without one."""
    manifest = _release_one({"api-credits-registry": {"enabled": True}})
    script = (UMBRELLA / "scripts" / "topology-secrets.sh").read_text()
    assert "REGISTRY_INTRODUCTION_CUSTODY_KEYSET" in script
    assert 'apply arkhai-registry-runtime "config-admin.env=' in script
    for chart in ("registry", "api-credits-registry"):
        assert _registry_profile(manifest, chart)["REGISTRY_RFQS_ENABLED"] == "true"
        deployment = _source(manifest, f"charts/{chart}/templates/deployment.yaml")
        assert _resolver_environment(deployment)["ACTIVE_PROFILES"] == "production,admin", chart
        assert re.search(
            r'- name: secret-profile\n\s+secret:\n\s+secretName: "arkhai-registry-runtime"\n\s+items:\n'
            r'\s+- key: "config-admin\.env"',
            deployment,
        ), chart


def test_a_values_file_stating_settings_nothing_reads_renders() -> None:
    """A values file stating the settings the registry does not read renders,
    and they reach neither its profile nor its environment; so does one
    stating the key Secrets with no name."""
    stated = {
        "registry": {
            "config": {"enableHealthChecks": True, "healthCheckInterval": 60, "endpointCheckTimeout": 10, "heartbeatTtlSecs": 60},
            "auth": {"bootstrapKeySecret": {"name": "", "key": ""}, "adminKeySecret": {"name": "", "key": ""}},
        }
    }
    manifest = _release_one(stated)
    assert set(_registry_profile(manifest)) == _REGISTRY_SETTINGS | {"REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES"}
    assert not re.search(r"ENABLE_HEALTH_CHECKS|HEALTH_CHECK_INTERVAL|ENDPOINT_CHECK_TIMEOUT|HEARTBEAT_TTL_SECS", manifest)


def test_a_registry_secret_profile_is_mounted_beside_the_rendered_one_and_layered_after_it() -> None:
    """The deployment-state scenario "The registry chart renders a release": a
    `secretProfile` mounts the named Secret's `config-<profile>.env` under the
    configuration directory and appends the profile to ACTIVE_PROFILES, and
    the pod environment still holds only the two resolver variables."""
    overlay = {"registry": {"secretProfile": {"secretName": "registry-keys", "profile": "keys"}}}
    deployment = _source(_release_one(overlay), "charts/registry/templates/deployment.yaml")

    assert _resolver_environment(deployment) == {"CONFIG_DIRECTORY": "/app/config", "ACTIVE_PROFILES": "production,keys"}
    assert re.search(
        r'- name: secret-profile\n\s+mountPath: "/app/config/config-keys\.env"\n\s+subPath: "config-keys\.env"\n\s+readOnly: true',
        deployment,
    )
    assert re.search(
        r'- name: secret-profile\n\s+secret:\n\s+secretName: "registry-keys"\n\s+items:\n'
        r'\s+- key: "config-keys\.env"\n\s+path: "config-keys\.env"',
        deployment,
    )
    assert "subPath: config-production.env" in deployment

    for secret_profile, refusal in (
        ({"secretName": "registry-keys", "profile": ""}, "registry secretProfile.profile is required with its secretName"),
        ({"secretName": "registry-keys", "profile": "production"}, "registry secretProfile.profile must not be production"),
        # A comma would split ACTIVE_PROFILES; the values schema refuses it.
        ({"secretName": "registry-keys", "profile": "keys,more"}, "secretProfile"),
        ({"secretName": "registry-keys", "profile": "keys", "key": "x"}, "secretProfile"),
    ):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"registry": {"secretProfile": secret_profile}})
        assert refused.returncode != 0, secret_profile
        assert refusal in refused.stderr, refused.stderr


def test_a_retired_registry_key_secret_is_refused_naming_secret_profile() -> None:
    """The deployment-state scenario "A values file uses a retired key Secret"."""
    for key in ("bootstrapKeySecret", "adminKeySecret"):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"registry": {"auth": {key: {"name": "registry-keys", "key": "api-key"}}}})
        assert refused.returncode != 0, key
        assert f"registry auth.{key} is retired" in refused.stderr and "secretProfile" in refused.stderr, refused.stderr


def test_a_registry_setting_its_profile_cannot_carry_is_refused() -> None:
    """A value ending in a backslash, which the dotenv reader would take as an
    escaped closing quote, and one holding `${`, which it would expand as a
    variable, are refused naming the setting."""
    for descriptor, refusal in (
        ({"displayName": "Local registry \\"}, "registry setting REGISTRY_DESCRIPTOR_DISPLAY_NAME must not end in a backslash"),
        ({"operatorIdentity": "Operator ${HOME}"}, "registry setting REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY must not contain ${"),
    ):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"registry": {"descriptor": descriptor}})
        assert refused.returncode != 0, descriptor
        assert refusal in refused.stderr, refused.stderr


def test_the_registry_posture_checks_refuse_a_mismatched_descriptor() -> None:
    """A key-gated registry needs an access acquisition pointer and a public one
    must not state one."""
    for overlay, refusal in (
        ({"config": {"requireReadApiKey": True}}, "key-gated registry descriptor requires an access acquisition pointer"),
        (
            {"descriptor": {"accessAcquisitionPointer": "https://registry.example/access"}},
            "public registry descriptor must not configure an access acquisition pointer",
        ),
    ):
        refused = _render(RELEASE_ONE, RELEASE_ONE_VALUES, {"registry": overlay})
        assert refused.returncode != 0, overlay
        assert refusal in refused.stderr, refused.stderr
    gated = {
        "registry": {
            "config": {"requireReadApiKey": True},
            "descriptor": {"accessAcquisitionPointer": "https://registry.example/access"},
        }
    }
    profile = _registry_profile(_release_one(gated))
    assert profile["REGISTRY_REQUIRE_READ_API_KEY"] == "true"
    assert profile["REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER"] == "https://registry.example/access"


_REGISTRY_PROBE = """
import json, sys
from core_registry.config import load_settings
from core_registry.settings_source import load_database_settings
resolver = {"CONFIG_DIRECTORY": sys.argv[1], "ACTIVE_PROFILES": sys.argv[2]}
settings = load_settings(resolver).model_dump(mode="json")
settings["migration"] = load_database_settings(resolver).model_dump(mode="json")
print(json.dumps(settings))
"""


# The identity kit's development account issuer, as an operator pins it with a
# bound of the minimum: a public development fixture, never for a public network.
_ACCOUNT_ISSUER = {
    "issuer": "https://accounts.example.net",
    "audience": "urn:arkhai:market",
    "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "development-2026-12-a",
              "x": "KC3b4dm2N575QvchJOvTJlCX_RAwpMGXVXGsfKjsMcg"}],
    "max_lifetime_seconds": 2100,
}


#: The registry's introduction custody keyset line, as the Compose stacks'
#: development secret profile states it; a public value, never for a public network.
_DEVELOPMENT_KEYSET_LINE = next(
    line
    for line in (Path(__file__).resolve().parents[2] / "dev-env/registry/config-introduction-custody.env")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.startswith("REGISTRY_INTRODUCTION_CUSTODY_KEYSET=")
)


def test_the_rendered_registry_profile_loads_with_the_registry_loader() -> None:
    """Release 1's rendered profile, and a secret profile after it, read by the
    registry's own loader. Every rendered setting differs from the registry's
    default, so a line it dropped would show; the display name holds a newline
    and the sequences a single-quoted dotenv value decodes, a backslash pair and
    a backslashed quote. Each value arrives as given, the dispute authorities and
    the account issuers each as the list, and the secret profile both adds a key and overrides one the
    rendered profile states. RFQs render on, and the secret profile carries the
    keyset they need, as the Compose stacks' development secret profile states
    it. The migration's loader reads the same database URL and log level from
    them."""
    python = os.environ.get("REGISTRY_PYTHON")
    if not python:
        print("skip: REGISTRY_PYTHON unset; the registry loader check did not run")
        return
    awkward = "Bob's \\\\ registry\n\\' here"
    overlay = {
        "registry": {
            "descriptor": {"displayName": awkward, "accessAcquisitionPointer": "https://registry.example/access"},
            "service": {"port": 8081},
            "config": {
                "rootPath": "/registry", "logLevel": "debug", "requireReadApiKey": True, "requireWriteApiKey": True,
                "accountIssuers": {
                    _ACCOUNT_ISSUER["issuer"]: {key: value for key, value in _ACCOUNT_ISSUER.items() if key != "issuer"},
                },
            },
        }
    }
    manifest = _release_one(overlay)
    text = _block(_source(manifest, "charts/registry/templates/configmap.yaml"), "config-production.env")
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "config-production.env").write_text(text + "\n", encoding="utf-8")
        # A placeholder key, never a real one, and the public development keyset.
        Path(directory, "config-keys.env").write_text(
            f"REGISTRY_ADMIN_API_KEY='placeholder-admin-key'\nLOG_LEVEL='warning'\n{_DEVELOPMENT_KEYSET_LINE}\n",
            encoding="utf-8",
        )
        loaded = subprocess.run(
            [python, "-c", _REGISTRY_PROBE, directory, "production,keys"],
            # An empty working directory and environment, so no default dotenv
            # file or process variable reaches the loader.
            cwd=directory,
            env={"PATH": os.environ.get("PATH", "")},
            check=True,
            capture_output=True,
            text=True,
        )
    settings = json.loads(loaded.stdout.strip().splitlines()[-1])
    profile = _registry_profile(manifest)

    assert settings["registry_descriptor_display_name"] == awkward
    assert settings["registry_descriptor_recommended_dispute_authorities"] == [_recommended_mediation_double()]
    for setting, line in (
        ("registry_authority_id", "REGISTRY_AUTHORITY_ID"),
        ("registry_authority_scheme", "REGISTRY_AUTHORITY_SCHEME"),
        ("registry_authority_identifier", "REGISTRY_AUTHORITY_IDENTIFIER"),
        ("registry_authority_credential_file", "REGISTRY_AUTHORITY_CREDENTIAL_FILE"),
        ("registry_filter_spec_path", "REGISTRY_FILTER_SPEC_PATH"),
        ("registry_descriptor_base_url", "REGISTRY_DESCRIPTOR_BASE_URL"),
        ("registry_descriptor_operator_identity", "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY"),
        ("database_url", "DATABASE_URL"),
        ("host", "HOST"),
    ):
        assert settings[setting] == profile[line], setting
    assert settings["registry_descriptor_access_acquisition_pointer"] == "https://registry.example/access"
    assert settings["port"] == 8081 and settings["root_path"] == "/registry"
    assert settings["require_read_api_key"] is True and settings["require_write_api_key"] is True
    assert settings["account_issuers"] == [_ACCOUNT_ISSUER]
    # The secret profile, layered after the rendered one, adds the key and wins
    # on the setting both state.
    assert profile["LOG_LEVEL"] == "debug" and settings["log_level"] == "warning"
    assert settings["admin_api_key"] == "placeholder-admin-key"
    assert profile["REGISTRY_RFQS_ENABLED"] == "true" and settings["rfqs_enabled"] is True
    assert settings["introduction_custody_keyset"] == _DEVELOPMENT_KEYSET_LINE.split("=", 1)[1][1:-1]
    # The migration init container reads the same profiles through its own
    # loader, and finds the database the application serves.
    assert settings["migration"] == {"database_url": profile["DATABASE_URL"], "log_level": "warning"}


# --- the storefront's own loader -----------------------------------------


_PROBE = """
import json, warnings; warnings.simplefilter('ignore')
from arkhai_bare_metal_storefront.config import load_storefront_settings
from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.site_clients import parse_site_bindings
from arkhai_bare_metal_storefront.startup_refusal import publication_startup_problems
settings = load_storefront_settings()
problems = publication_startup_problems(settings)
report = {"problems": problems, "registries": sorted(settings.registry_authorities())}
if not problems:
    report["clauses"] = len(compile_publication_clauses(settings.pricing.settlements))
    report["sites"] = [
        [binding.site_id, binding.service_peer]
        for binding in parse_site_bindings(settings.capacity.sites, settings.service_peer_configs())
    ]
print(json.dumps(report))
"""


def test_release_twos_document_loads_with_the_storefront_loader() -> None:
    """Release 2's rendered document is one the storefront could publish under
    (publishable, not startable: composing the runtime also needs the
    credential, the overlay's wallet key, a writable database, and the chain)."""
    python = os.environ.get("BARE_METAL_STOREFRONT_PYTHON")
    if not python:
        print("skip: BARE_METAL_STOREFRONT_PYTHON unset; the storefront loader check did not run")
        return
    config = _storefront_document(_release_two())
    # The probe reads only the rendered document: the loader's override layer
    # would also read any STOREFRONT_ variable this process carries.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("STOREFRONT_")}
    with tempfile.TemporaryDirectory() as home:
        directory = Path(home) / "arkhai"
        directory.mkdir()
        (directory / "storefront.json").write_text(json.dumps(config))
        loaded = subprocess.run(
            [python, "-c", _PROBE],
            env={**environment, "XDG_CONFIG_HOME": home},
            check=True,
            capture_output=True,
            text=True,
        )
    report = json.loads(loaded.stdout.strip().splitlines()[-1])

    assert report["problems"] == [], report["problems"]
    assert report["registries"] == config["registry"]["urls"]
    assert report["clauses"] == 1
    assert report["sites"] == [["default", "provisioning_default"]]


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
