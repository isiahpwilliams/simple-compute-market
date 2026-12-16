"""Rendering a stack: what each service is told, what is refused, and what a second run leaves alone."""

from __future__ import annotations

import json
import re
import stat
from importlib.metadata import version
from pathlib import Path

import pytest
import yaml
from arkhai_inference_seller import cli, services
from arkhai_inference_seller.layout import SellerDirectory
from arkhai_inference_seller.stack import packaged_compose
from documents import DOCUMENT, MODEL, REGISTRY_KEY, TOKEN, named, replaced
from market_identity import create_signer
from sellers import ACCOUNT, REGISTRY_TOKEN, WALLET_KEY, seeds, seller, signers, state_overlay
from typer.testing import CliRunner

REPOSITORY = Path(__file__).resolve().parents[5]
NAME = "qwen2.5-7b-instruct"
UPSTREAM = "http://vllm:8000/v1"
VARIABLE = re.compile(r"\$\{([A-Z_]+)")


def _render(monkeypatch, directory: SellerDirectory):
    monkeypatch.chdir(directory.root)
    return CliRunner().invoke(cli.app, ["render"])


@pytest.fixture
def rendered(tmp_path, monkeypatch):
    """A seller whose stack is rendered, and what rendering it said."""
    directory = seller(tmp_path / "seller")
    result = _render(monkeypatch, directory)
    assert result.exit_code == 0, result.output
    return directory, result


def _loaded(path: Path):
    """A rendered file as YAML, which is how the authority and the meter read theirs."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _principal(identity) -> dict[str, str]:
    return {"scheme": identity.scheme.value, "identifier": identity.identifier}


def _environment(directory: SellerDirectory) -> dict[str, str]:
    lines = directory.environment.read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if not line.startswith("#"))


def _state(directory: SellerDirectory) -> dict[str, tuple[bytes, int, int]]:
    """Every file of the directory: its bytes, its mode and when it was last written."""
    return {
        str(path): (path.read_bytes(), path.stat().st_mode, path.stat().st_mtime_ns)
        for path in directory.root.rglob("*")
        if path.is_file()
    }


# --- what each service is told ----------------------------------------------------------


def test_each_service_is_told_the_other_twos_keys(rendered):
    directory, _ = rendered
    authority, meter, storefront = map(_principal, signers(directory))
    assert len({identity["identifier"] for identity in (authority, meter, storefront)}) == 3

    profile = _loaded(directory.authority_profile)
    assert profile["site_principal"] == authority
    assert profile["trusted_principals"] == {"seller": [storefront], "service": [meter]}
    assert _loaded(directory.meter_profile)["authority"]["principals"] == [authority]
    shop = _loaded(directory.storefront_document)
    assert shop["credits"]["expected_authorities"]["identities"] == [authority]
    assert shop["capacity"]["sites"]["default"]["expected_authorities"]["identities"] == [authority]
    assert shop["identity"] == {**storefront, "admin_principals": {"identities": [storefront]}}


def test_the_storefront_holds_the_registry_to_the_documents_pin(rendered):
    registry = _loaded(rendered[0].storefront_document)["registry"]

    assert registry == {
        "urls": ["https://registry.example"],
        "authorities": {
            "https://registry.example": {
                "authority": "example-registry",
                "identities": [{"scheme": "ed25519", "identifier": REGISTRY_KEY}],
            }
        },
    }


def test_the_storefront_and_the_meter_reach_the_authority_on_the_stacks_network(rendered):
    directory, _ = rendered
    address = "http://inference-service:8086"

    assert _loaded(directory.meter_profile)["authority"]["service_url"] == address
    shop = _loaded(directory.storefront_document)
    assert (shop["credits"]["service_url"], shop["capacity"]["sites"]["default"]["url"]) == (address, address)


def test_the_storefront_states_its_public_address_and_the_chain_it_is_paid_on(rendered):
    shop = _loaded(rendered[0].storefront_document)

    assert shop["base_url"] == "https://market.seller.example"
    assert shop["chains"] == {"base_sepolia": {"rpc_url": "https://rpc.example", "chain_id": 84532}}


def test_a_model_is_one_route_one_meter_entry_and_one_offer(rendered):
    directory, _ = rendered

    (route,) = _loaded(directory.route_definitions)["routes"]
    assert (route["route_id"], route["pool_id"], route["enabled"]) == (NAME, "default", True)
    assert route["capacity"] == {"units": 5_000_000_000}
    assert route["endpoint"] == {"base_url": "https://api.seller.example/v1"}
    assert route["resource"] == {
        "kind": "inference.route.v1",
        "model_id": "qwen/qwen2.5-7b-instruct",
        "served_model_name": NAME,
        "artifact_ref": "hf://Qwen/Qwen2.5-7B-Instruct",
        "api_style": "openai.v1",
        "context_length": 32768,
        "quantization": "none",
        "architecture": {"modality": "text->text", "instruct_type": "chat"},
        "supported_parameters": ["max_tokens", "temperature", "stream"],
        "provenance": "self-hosted",
    }
    assert _loaded(directory.meter_profile)["routes"] == [
        {"route_id": NAME, "upstream_base_url": UPSTREAM, "continuous_usage": True}
    ]
    (offer,) = _loaded(directory.storefront_document)["offers"]
    assert offer["served_model_name"] == NAME
    (clause,) = offer["settlement_clauses"]
    assert (clause["asset"], clause["rate"], clause["per"]) == (TOKEN, "0.000001", "credit")
    assert clause["mechanism_input"]["chain"] == "base_sepolia"


def test_the_meter_names_where_a_buyer_refused_for_credit_buys_more(rendered):
    assert _loaded(rendered[0].meter_profile)["market"] == {
        "storefront_url": "https://market.seller.example",
        "registry_url": "https://registry.example",
    }


@pytest.mark.parametrize(
    ("changes", "usage"),
    [
        ((), {"prompt": "100000", "cached_prompt": "50000", "completion": "400000"}),
        (((' cached_prompt = "0.05",', ""),), {"prompt": "100000", "cached_prompt": "100000", "completion": "400000"}),
        (
            (("decimals = 6", "decimals = 2"), ('prompt = "0.10"', 'prompt = "0.075"')),
            {"prompt": "7.5", "cached_prompt": "5", "completion": "40"},
        ),
    ],
    ids=["stated", "no-cached-price", "finer-than-a-base-unit"],
)
def test_an_offer_prices_each_kind_of_token_in_base_units(tmp_path, monkeypatch, changes, usage):
    directory = seller(tmp_path / "seller", replaced(DOCUMENT, *changes))

    assert _render(monkeypatch, directory).exit_code == 0

    (offer,) = _loaded(directory.storefront_document)["offers"]
    assert {entry["per"]: entry["value"] for entry in offer["settlement_clauses"][0]["usage"]} == {
        f"million_{kind}_tokens": value for kind, value in usage.items()
    }


def test_names_outside_ascii_reach_a_service_as_stated(tmp_path, monkeypatch):
    name = "modèle-\U0001f680 x"
    shown = "Modèle \x7f\x85 ﻿\U0001f680"
    document = replaced(named(name), ('"Qwen2.5 7B Instruct"', json.dumps(shown).replace("\\ud83d\\ude80", "\U0001f680")))
    directory = seller(tmp_path / "seller", DOCUMENT.replace(MODEL, document))

    result = _render(monkeypatch, directory)

    assert result.exit_code == 0, result.output
    assert _loaded(directory.route_definitions)["routes"][0]["resource"]["served_model_name"] == name
    (offer,) = _loaded(directory.storefront_document)["offers"]
    assert (offer["served_model_name"], offer["display_name"]) == (name, shown)


# --- what stays private -----------------------------------------------------------------


def test_no_secret_leaves_the_secrets_directory(rendered):
    directory, result = rendered
    canaries = [*seeds(directory), WALLET_KEY.removeprefix("0x"), REGISTRY_TOKEN]
    held = "".join(path.read_text() for path in directory.secrets.iterdir())
    assert all(canary in held for canary in canaries)

    shown = result.output + "".join(path.read_text() for path in directory.rendered)

    assert not [canary for canary in canaries if canary in shown]


def test_only_the_meter_is_told_where_the_model_server_is(rendered):
    directory, _ = rendered

    assert [path.name for path in directory.rendered if "vllm" in path.read_text()] == [directory.meter_profile.name]
    assert "vllm" in directory.meter_profile.read_text()


@pytest.mark.parametrize("mask", [0o022, 0o077])
def test_the_containers_can_read_what_they_are_given_and_no_one_else_can_reach_the_secrets(
    tmp_path, monkeypatch, umask, mask
):
    directory = seller(tmp_path / "seller")
    # As an editor that replaces the file it saves leaves it, under a closed umask.
    directory.overlay.chmod(0o600)
    directory.secrets.chmod(0o755)
    umask(mask)

    assert _render(monkeypatch, directory).exit_code == 0

    def mode(path: Path) -> int:
        return stat.S_IMODE(path.stat().st_mode)

    given = {*directory.rendered, directory.authority_key, directory.meter_key, directory.overlay}
    assert {mode(path) for path in given} == {0o644}
    assert mode(directory.secrets) == 0o700
    assert mode(directory.storefront_environment) == 0o600


# --- the Compose file and its values ----------------------------------------------------


def test_the_environment_states_exactly_what_the_compose_file_reads(rendered):
    directory, _ = rendered
    assert directory.compose.read_bytes() == packaged_compose()

    read = set(VARIABLE.findall(directory.compose.read_text()))

    assert set(_environment(directory)) == read | {"COMPOSE_PROJECT_NAME"}


def test_the_environment_carries_the_documents_project_images_and_addresses(tmp_path, monkeypatch):
    document = replaced(
        DOCUMENT,
        ('"https://market.seller.example"', '"https://market.seller.example"\nlisten = "[::1]:9000"'),
    )
    directory = seller(tmp_path / "seller", document)
    assert _render(monkeypatch, directory).exit_code == 0

    stated = _environment(directory)

    assert stated["COMPOSE_PROJECT_NAME"] == "my-seller-3f9a1c"
    assert stated["SELLER_STOREFRONT_LISTEN"] == "[::1]:9000"
    assert stated["SELLER_METER_LISTEN"] == "127.0.0.1:8105"
    declared = json.loads((REPOSITORY / "manifests/release-components.json").read_text())["images"]
    images = {value for name, value in stated.items() if name.endswith("_IMAGE")}
    assert images == {
        f"images.example/arkhai:{image['name']}-1.2.3" for image in declared if image["name"].startswith("inference-")
    }


def _digests(directory: SellerDirectory) -> dict[str, str]:
    return {name: value for name, value in _environment(directory).items() if name.endswith("_DIGEST")}


def test_each_service_runs_its_own_image(rendered):
    directory, _ = rendered
    stated = _environment(directory)

    for name, service in yaml.safe_load(directory.compose.read_text())["services"].items():
        (variable,) = VARIABLE.findall(service["image"])
        assert stated[variable] == f"images.example/arkhai:{name}-1.2.3"


@pytest.mark.parametrize(
    ("key", "changed"),
    [
        # The other two services are told whom the authority signs as, and it whom they do.
        ("authority_key", {"AUTHORITY", "METER", "STOREFRONT"}),
        ("meter_key", {"AUTHORITY", "METER"}),
        ("storefront_environment", {"AUTHORITY", "STOREFRONT"}),
    ],
)
def test_a_replaced_signing_key_changes_the_digest_of_every_service_told_of_it(rendered, monkeypatch, key, changed):
    directory, _ = rendered
    before = _digests(directory)
    path = getattr(directory, key)
    old = seeds(directory)[["authority_key", "meter_key", "storefront_environment"].index(key)]

    path.write_text(replaced(path.read_text(), (old, "q" * 42 + "o")))
    assert _render(monkeypatch, directory).exit_code == 0

    after = _digests(directory)
    assert {name for name in after if after[name] != before[name]} == {f"SELLER_{name}_DIGEST" for name in changed}


def test_each_service_is_given_its_own_files_alone_and_its_digest_covers_them(rendered):
    """Each digest is over ``SellerDirectory.given``, so the Compose file may mount nothing else."""
    directory, _ = rendered

    mounted = {
        name: {
            directory.root / source
            for source in [volume.split(":")[0] for volume in service["volumes"]] + service.get("env_file", [])
            if source.startswith("./")
        }
        for name, service in yaml.safe_load(directory.compose.read_text())["services"].items()
    }

    assert mounted == {name: set(paths) for name, paths in directory.given.items()}
    assert len({path for paths in mounted.values() for path in paths}) == sum(map(len, mounted.values()))


@pytest.mark.parametrize(
    ("change", "changed"),
    [
        (('sales_limit          = "5000"', 'sales_limit = "6000"'), "SELLER_AUTHORITY_DIGEST"),
        ((UPSTREAM, "http://other:8000/v1"), "SELLER_METER_DIGEST"),
        (('prompt = "0.10"', 'prompt = "0.20"'), "SELLER_STOREFRONT_DIGEST"),
    ],
)
def test_a_changed_term_changes_only_its_services_digest(rendered, monkeypatch, change, changed):
    directory, _ = rendered
    before = _digests(directory)

    directory.document.write_text(replaced(DOCUMENT, change))
    assert _render(monkeypatch, directory).exit_code == 0

    assert {name for name, value in _digests(directory).items() if value != before[name]} == {changed}


def test_a_changed_wallet_key_changes_the_storefronts_digest_alone(rendered, monkeypatch):
    directory, _ = rendered
    before = _digests(directory)

    state_overlay(directory, "0x" + "cd" * 32)
    assert _render(monkeypatch, directory).exit_code == 0

    assert {name for name, value in _digests(directory).items() if value != before[name]} == {"SELLER_STOREFRONT_DIGEST"}


def test_every_path_a_service_is_configured_with_is_one_it_is_given(rendered):
    mounted = {
        name: {volume.split(":")[1] for volume in service["volumes"]}
        for name, service in yaml.safe_load(rendered[0].compose.read_text())["services"].items()
    }

    assert {services.AUTHORITY_CREDENTIAL, services.ROUTE_DEFINITIONS} <= mounted["inference-service"]
    assert services.METER_CREDENTIAL in mounted["inference-meter"]
    assert str(Path(services.STOREFRONT_DATABASE).parent) in mounted["inference-storefront"]


# --- what it says -----------------------------------------------------------------------


def test_it_reports_the_release_the_account_and_every_amount_in_both_forms(rendered):
    output = rendered[1].output

    assert f"1.2.3, with arkhai-inference {version('arkhai-inference-seller')}" in output
    assert ACCOUNT in output
    for term, amount in {
        "a million prompt tokens": "0.10 = 100000 base units",
        "a million cached prompt tokens": "0.05 = 50000 base units",
        "a million completion tokens": "0.40 = 400000 base units",
        "on sale": "5000 = 5000000000 base units",
    }.items():
        assert re.search(rf"^  {term} +{re.escape(amount)}$", output, re.MULTILINE), output


def test_it_reports_the_rate_of_cached_prompt_tokens_the_document_does_not_price(tmp_path, monkeypatch):
    result = _render(monkeypatch, seller(tmp_path / "seller", replaced(DOCUMENT, (' cached_prompt = "0.05",', ""))))

    assert re.search(r"cached prompt tokens +0\.10 = 100000 base units, the prompt price$", result.output, re.MULTILINE)


# --- repeating and refusing -------------------------------------------------------------


def test_rendering_an_unchanged_document_changes_no_file(rendered, monkeypatch):
    directory, first = rendered
    before = _state(directory)

    second = _render(monkeypatch, directory)

    assert second.output == first.output
    assert _state(directory) == before


def test_the_sellers_own_override_is_never_written(tmp_path, monkeypatch):
    directory = seller(tmp_path / "seller")
    override = directory.root / "compose.override.yml"
    override.write_text("services: {}\n")
    before = _state(directory)[str(override)]

    assert _render(monkeypatch, directory).exit_code == 0

    assert _state(directory)[str(override)] == before


@pytest.mark.parametrize("already_rendered", [False, True])
def test_every_problem_is_named_and_nothing_is_written(tmp_path, monkeypatch, already_rendered):
    directory = seller(tmp_path / "seller")
    if already_rendered:
        assert _render(monkeypatch, directory).exit_code == 0
    directory.document.write_text(
        "[extra]\nkey = 1\n".join(
            replaced(DOCUMENT, ('release = "1.2.3"', 'release = ""'), ('"5000"', '"0.0000001"')).split("[storefront]\n", 1)
        ).replace("key = 1\n", "key = 1\n[storefront]\n")
    )
    state_overlay(directory, "")
    directory.meter_key.write_text("not a key")
    before = _state(directory)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    assert {line.split(": ")[0] for line in result.output.splitlines()} == {
        "extra",
        "release",
        f'[[models]] "{NAME}".sales_limit',
        "secrets/storefront.secrets.toml [wallet].private_key",
        "secrets/inference-meter.ed25519",
    }
    assert _state(directory) == before


@pytest.mark.parametrize(
    ("private_key", "reason"),
    [
        ("", "must not be blank"),
        ("ab" * 31, "must be a private key"),
        ("0x" + "00" * 32, "must be a private key"),
        (f" {WALLET_KEY}", "must be a private key"),
    ],
    ids=["blank", "short", "no-such-account", "padded"],
)
def test_a_wallet_key_no_account_signs_with_is_refused_and_never_shown(tmp_path, monkeypatch, private_key, reason):
    directory = seller(tmp_path / "seller")
    state_overlay(directory, private_key)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    (line,) = result.output.splitlines()
    assert line.startswith(f"secrets/storefront.secrets.toml [wallet].private_key: {reason}")
    assert "abab" not in result.output and "0000" not in result.output
    assert not any(path.exists() for path in directory.rendered)


@pytest.mark.parametrize(
    "overlay", [f"[wallet]\nprivate_key = {WALLET_KEY}oops\n", f"[{WALLET_KEY}]\n[{WALLET_KEY}]\n"], ids=["unquoted", "a-table"]
)
def test_an_overlay_that_is_not_toml_is_refused_without_showing_it(tmp_path, monkeypatch, overlay):
    directory = seller(tmp_path / "seller")
    directory.overlay.write_text(overlay)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    assert result.output.startswith("secrets/storefront.secrets.toml: is not a TOML document, at line 2, column ")
    assert "abab" not in result.output


def test_a_directory_with_no_document_is_refused(tmp_path, monkeypatch):
    result = _render(monkeypatch, SellerDirectory(tmp_path))

    assert result.exit_code == 1
    assert "seller.toml: could not be read here" in result.output
    assert list(tmp_path.iterdir()) == []


# --- the project ------------------------------------------------------------------------


@pytest.mark.parametrize("also_wrong", [(), (('release = "1.2.3"', 'release = ""'),)], ids=["alone", "beside another"])
def test_another_project_is_refused_and_changes_no_file(rendered, monkeypatch, also_wrong):
    directory, _ = rendered
    directory.document.write_text(replaced(DOCUMENT, ("my-seller-3f9a1c", "renamed"), *also_wrong))
    before = _state(directory)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    *rest, line = result.output.splitlines()
    assert len(rest) == len(also_wrong)
    assert line.startswith('project: is "renamed", and this stack was rendered as "my-seller-3f9a1c"')
    assert "every key sold on it stops working" in line and "delete .env" in line
    assert _state(directory) == before


def test_another_project_is_rendered_once_the_environment_is_deleted(rendered, monkeypatch):
    directory, _ = rendered
    directory.document.write_text(replaced(DOCUMENT, ("my-seller-3f9a1c", "renamed")))
    directory.environment.unlink()

    assert _render(monkeypatch, directory).exit_code == 0

    assert _environment(directory)["COMPOSE_PROJECT_NAME"] == "renamed"


# --- models that stop being sold --------------------------------------------------------


OTHER = named("other-model")


@pytest.mark.parametrize(
    ("missing", "subject"),
    [
        ((), '[[models]] "other-model"'),
        (("route_definitions",), '[[models]] the model of route "other-model"'),
    ],
    ids=["known-from-the-routes", "known-from-the-meter"],
)
def test_a_model_rendered_before_cannot_be_dropped(tmp_path, monkeypatch, missing, subject):
    directory = seller(tmp_path / "seller", DOCUMENT + OTHER)
    assert _render(monkeypatch, directory).exit_code == 0
    for name in missing:
        getattr(directory, name).unlink()
    directory.document.write_text(DOCUMENT)
    before = _state(directory)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    (line,) = result.output.splitlines()
    assert line.startswith(subject)
    assert "enabled = false" in line
    assert _state(directory) == before


def test_a_model_renamed_onto_its_own_route_is_told_to_keep_its_name(tmp_path, monkeypatch):
    directory = seller(tmp_path / "seller", DOCUMENT.replace(MODEL, named("org/model")))
    assert _render(monkeypatch, directory).exit_code == 0
    directory.document.write_text(DOCUMENT.replace(MODEL, named("org-model")))

    result = _render(monkeypatch, directory)

    assert result.exit_code == 1
    (line,) = result.output.splitlines()
    assert line.startswith('[[models]] "org/model"') and "under the name it had" in line


def test_the_storefront_key_compose_would_use_is_the_one_the_others_are_told(tmp_path, monkeypatch):
    """Compose gives a container the last of two lines stating one variable."""
    directory = seller(tmp_path / "seller")
    replacement = "q" * 42 + "o"
    with directory.storefront_environment.open("a") as file:
        file.write(f"ARKHAI_IDENTITY_CREDENTIAL={replacement}\n")

    assert _render(monkeypatch, directory).exit_code == 0

    principal = _principal(create_signer("ed25519", replacement).identity)
    assert _loaded(directory.authority_profile)["trusted_principals"]["seller"] == [principal]


def test_where_no_file_names_the_models_rendered_before_it_warns_and_renders(tmp_path, monkeypatch):
    directory = seller(tmp_path / "seller", DOCUMENT + OTHER)
    assert "Warning" not in _render(monkeypatch, directory).output
    directory.route_definitions.unlink()
    directory.meter_profile.unlink()
    directory.document.write_text(DOCUMENT)

    result = _render(monkeypatch, directory)

    assert result.exit_code == 0
    assert "Warning" in result.stderr
    for path in (directory.route_definitions, directory.meter_profile):
        assert str(path.relative_to(directory.root)) in result.stderr
    assert len(_loaded(directory.route_definitions)["routes"]) == 1


def test_a_withdrawn_model_keeps_its_route_disabled_its_meter_entry_and_its_offer(tmp_path, monkeypatch):
    directory = seller(tmp_path / "seller", DOCUMENT + OTHER)
    assert "Withdrawn" not in _render(monkeypatch, directory).output
    directory.document.write_text(DOCUMENT + OTHER + "enabled = false\n")

    result = _render(monkeypatch, directory)

    assert result.exit_code == 0
    routes = {route["route_id"]: route["enabled"] for route in _loaded(directory.route_definitions)["routes"]}
    assert routes == {NAME: True, "other-model": False}
    assert [route["route_id"] for route in _loaded(directory.meter_profile)["routes"]] == [NAME, "other-model"]
    offers = _loaded(directory.storefront_document)["offers"]
    assert [offer["served_model_name"] for offer in offers] == [NAME, "other-model"]
    before, after = result.output.split("\nother-model\n")
    assert "keys already sold on it stop working" in after and "Withdrawn" not in before
