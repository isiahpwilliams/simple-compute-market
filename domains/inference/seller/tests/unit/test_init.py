"""Creating a seller: the registry's pin, the keys and their modes, and the document to fill in."""

from __future__ import annotations

import re
import stat
import tomllib
from pathlib import Path

import httpx
import pytest
from arkhai_inference_seller import cli
from arkhai_inference_seller.creation import RegistryPin, create_seller, project_name
from arkhai_inference_seller.document import read_document
from arkhai_inference_seller.layout import SellerDirectory
from documents import DOCUMENT, MODEL, TOKEN, replaced
from market_identity import create_signer
from market_identity.fixtures.messages import development_authority, development_signer
from registry_client import SyncRegistryClient
from registry_double import REGISTRY_URL, bootstrap, descriptor
from typer.testing import CliRunner

KEY_FILES = ("inference-service.ed25519", "inference-meter.ed25519")


def _init(monkeypatch, directory: Path, read=None, *options: str, url: str = REGISTRY_URL):
    monkeypatch.setattr(cli, "registry_bootstrap", lambda: read or bootstrap(descriptor()))
    return CliRunner().invoke(cli.app, ["init", str(directory), "--registry", url, *options])


def _seeds(directory: Path) -> list[str]:
    secrets = directory / "secrets"
    name, _, seed = (secrets / "inference-storefront.env").read_text().rstrip("\n").partition("=")
    assert name == "ARKHAI_IDENTITY_CREDENTIAL"
    return [*((secrets / file).read_text() for file in KEY_FILES), seed]


def test_a_seller_is_created_pinning_the_registry_it_was_shown(tmp_path, monkeypatch):
    result = _init(monkeypatch, tmp_path / "seller")

    assert result.exit_code == 0, result.output
    key = development_authority().identity.identifier
    registry = tomllib.loads((tmp_path / "seller/seller.toml").read_text())["registry"]
    assert registry == {
        "url": REGISTRY_URL,
        "authority": "example-registry",
        "principals": [{"scheme": "ed25519", "identifier": key}],
    }
    for shown in ("Example Registry", "Example Operator", key, "need no token"):
        assert shown in result.output


def test_a_registry_whose_writes_are_gated_says_where_the_token_goes(tmp_path, monkeypatch):
    result = _init(monkeypatch, tmp_path / "seller", bootstrap(descriptor(writeAdmission={"gated": True})))

    assert "need a token" in result.output
    assert "secrets/storefront.secrets.toml" in result.output


def test_the_document_created_owes_only_what_the_seller_must_fill(tmp_path, monkeypatch):
    _init(monkeypatch, tmp_path / "seller")

    reading = read_document((tmp_path / "seller/seller.toml").read_text())

    assert {problem.message for problem in reading.problems} == {"must not be blank"}
    model = "[[models]] entry 1"
    assert {problem.subject for problem in reading.problems} == {
        "images",
        "release",
        "[storefront].public_url",
        "[meter].public_url",
        *(f"[alkahest].{key}" for key in ("chain", "chain_id", "rpc_url", "token", "decimals")),
        *(f"{model}.{key}" for key in tomllib.loads(MODEL)["models"][0] if key != "price"),
        f"{model}.price.prompt",
        f"{model}.price.completion",
    }


def test_the_document_created_is_complete_once_its_blanks_are_filled(tmp_path, monkeypatch):
    _init(monkeypatch, tmp_path / "seller")
    text = (tmp_path / "seller/seller.toml").read_text()
    stated = {
        "images": '"images.example/arkhai"',
        "release": '"1.2.3"',
        "chain": '"base_sepolia"',
        "chain_id": "84532",
        "rpc_url": '"https://rpc.example"',
        "token": f'"{TOKEN}"',
        "decimals": "6",
        "served_model_name": '"qwen"',
        "display_name": '"Qwen"',
        "artifact_ref": '"hf://Qwen/Qwen2.5-7B-Instruct"',
        "context_length": "32768",
        "quantization": '"none"',
        "architecture": '{ modality = "text->text" }',
        "supported_parameters": '["stream"]',
        "provenance": '"self-hosted"',
        "upstream_base_url": '"http://host.docker.internal:8000/v1"',
        "continuous_usage": "true",
        "sales_limit": '"5000"',
    }
    for key, value in stated.items():
        text, filled = re.subn(rf'^{key} = ""$', f"{key} = {value}", text, flags=re.M)
        assert filled == 1, key
    text = text.replace('public_url = ""', 'public_url = "https://market.example.com"', 1)
    text = text.replace('public_url = ""', 'public_url = "https://api.example.com/v1"', 1)
    text = text.replace('{ prompt = "", completion = "" }', '{ prompt = "0.10", completion = "0.40" }')

    reading = read_document(text)

    assert reading.problems == ()


def test_the_document_names_the_overlay_for_a_node_address_that_carries_a_key(tmp_path, monkeypatch):
    _init(monkeypatch, tmp_path / "seller")

    above = (tmp_path / "seller/seller.toml").read_text().split("\nrpc_url = ")[0].splitlines()[-3:]

    assert all(line.startswith("# ") for line in above)
    assert "carries a key" in " ".join(above) and "secrets/storefront.secrets.toml" in above[-1]


@pytest.mark.parametrize("mask", [0o022, 0o077])
def test_the_keys_are_in_a_closed_directory_whatever_the_umask(tmp_path, monkeypatch, umask, mask):
    umask(mask)

    assert _init(monkeypatch, tmp_path / "seller").exit_code == 0

    secrets = tmp_path / "seller/secrets"
    modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in secrets.iterdir()}
    assert stat.S_IMODE(secrets.stat().st_mode) == 0o700
    assert modes == {
        "inference-service.ed25519": 0o644,
        "inference-meter.ed25519": 0o644,
        "inference-storefront.env": 0o600,
        "storefront.secrets.toml": 0o644,
    }


def test_each_service_has_a_key_of_its_own_and_none_is_shown(tmp_path, monkeypatch):
    result = _init(monkeypatch, tmp_path / "seller")

    seeds = _seeds(tmp_path / "seller")
    assert len({create_signer("ed25519", seed).identity.identifier for seed in seeds}) == 3
    for seed in seeds:
        assert seed not in result.output
        assert seed not in (tmp_path / "seller/seller.toml").read_text()


def test_the_overlay_leaves_the_wallet_blank_and_the_token_and_the_node_commented(tmp_path, monkeypatch):
    _init(monkeypatch, tmp_path / "seller")

    text = (tmp_path / "seller/secrets/storefront.secrets.toml").read_text()

    assert tomllib.loads(text) == {"wallet": {"private_key": ""}}
    stated = text.replace("# [registry.auth]", "[registry.auth]").replace(
        f'# "{REGISTRY_URL}" = ""', f'"{REGISTRY_URL}" = "a-token"'
    )
    assert tomllib.loads(stated)["registry"] == {"auth": {REGISTRY_URL: "a-token"}}
    stated = text.replace("# [chains.base_sepolia]", "[chains.base_sepolia]").replace('# rpc_url = ""', 'rpc_url = "a-node"')
    assert tomllib.loads(stated)["chains"] == {"base_sepolia": {"rpc_url": "a-node"}}


def test_a_creation_that_fails_part_way_leaves_nothing(tmp_path):
    # An address no file can encode fails as the overlay is written, after the keys.
    pin = RegistryPin("https://\ud800.example", "example-registry", (development_authority().identity,))

    with pytest.raises(UnicodeEncodeError):
        create_seller(SellerDirectory(tmp_path / "seller"), pin)

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("existing", ["directory", "file", "dangling link"])
def test_a_directory_that_exists_is_refused_unchanged(tmp_path, monkeypatch, existing):
    target = tmp_path / "seller"
    if existing == "directory":
        target.mkdir()
        (target / "kept").write_text("kept")
    elif existing == "file":
        target.write_text("kept")
    else:
        target.symlink_to(tmp_path / "nowhere")

    before = _contents(tmp_path)

    result = _init(monkeypatch, target)

    assert result.exit_code == 1
    assert f"{target} exists" in result.output
    assert _contents(tmp_path) == before


def test_a_place_the_seller_cannot_write_is_refused_by_name(tmp_path, monkeypatch):
    (tmp_path / "file").write_text("")

    result = _init(monkeypatch, tmp_path / "file/seller")

    assert result.exit_code == 1
    assert f"{tmp_path / 'file/seller'} could not be created" in result.output


def _contents(directory: Path) -> dict[str, str]:
    """What each path below ``directory`` holds: a link's target, a file's text, or that it is a directory."""
    return {
        str(path.relative_to(directory)): f"link to {path.readlink()}"
        if path.is_symlink()
        else "directory" if path.is_dir() else path.read_text()
        for path in directory.rglob("*")
    }


def _unanswered(_request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused")


def _named(authority: str) -> dict:
    wire = descriptor()
    return {**wire, "authority": {**wire["authority"], "name": authority}}


@pytest.mark.parametrize(
    ("read", "message"),
    [
        (bootstrap(_unanswered), "could not be read: connection refused"),
        (bootstrap(lambda _request: httpx.Response(200, json=descriptor())), "can be trusted: invalid registry response: unsupported_version"),
        (bootstrap(lambda _request: httpx.Response(200, text="<html>")), "can be trusted: registry descriptor is not"),
        (bootstrap(descriptor(), signer=development_signer(index=7)), "can be trusted: invalid registry response: wrong_principal"),
        (bootstrap(descriptor(baseUrl="https://elsewhere.example")), "names base URL https://elsewhere.example"),
        (bootstrap(descriptor(schema={"id": "compute", "version": "1"})), "lists the compute schema"),
        (bootstrap(_named(" padded")), "[registry].authority: must have no surrounding whitespace"),
    ],
    ids=["unreachable", "unsigned", "unreadable", "another signer", "another address", "another schema", "unusable name"],
)
def test_a_registry_that_cannot_be_pinned_creates_nothing(tmp_path, monkeypatch, read, message):
    result = _init(monkeypatch, tmp_path / "seller", read)

    assert result.exit_code == 1
    assert message in result.output
    assert list(tmp_path.iterdir()) == []


def test_another_schema_is_refused_naming_both(tmp_path, monkeypatch):
    result = _init(monkeypatch, tmp_path / "seller", bootstrap(descriptor(schema={"id": "compute", "version": "1"})))

    assert "compute" in result.output and "needs inference" in result.output


def test_plain_http_is_read_only_where_the_seller_allows_it(tmp_path, monkeypatch):
    url = "http://registry.example"
    read = bootstrap(descriptor(baseUrl=url))

    refused = _init(monkeypatch, tmp_path / "refused", read, url=url)
    allowed = _init(monkeypatch, tmp_path / "allowed", read, "--allow-insecure-http", url=url)

    assert refused.exit_code == 1 and "--allow-insecure-http" in refused.output
    assert allowed.exit_code == 0, allowed.output
    # The permission was for that read: the document still has to state its own.
    assert sorted(path.name for path in tmp_path.iterdir()) == ["allowed"]
    text = (tmp_path / "allowed/seller.toml").read_text()
    assert "allow_insecure_http" not in tomllib.loads(text)
    assert "[registry].url" in {problem.subject for problem in read_document(text).problems}
    permitted = text.replace("# allow_insecure_http = true", "allow_insecure_http = true")
    assert "[registry].url" not in {problem.subject for problem in read_document(permitted).problems}


@pytest.mark.parametrize("url", ["https://a..b", "https://☃☃.-x"])
def test_an_address_naming_no_host_is_refused_by_name(tmp_path, monkeypatch, url):
    result = _init(monkeypatch, tmp_path / "seller", SyncRegistryClient.bootstrap_registry_descriptor, url=url)

    assert result.exit_code == 1
    assert f"{url} could not be read" in result.output


def test_a_registry_option_that_is_no_address_is_refused_before_any_read(tmp_path, monkeypatch):
    def unread(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent")

    result = _init(monkeypatch, tmp_path / "seller", bootstrap(unread), url="registry.example")

    assert result.exit_code == 1
    assert "--registry must be an absolute http or https URL" in result.output


FORGED = "x\nKey        ed25519 forged\x07"


@pytest.mark.parametrize(
    "changes",
    [{"displayName": FORGED}, {"operatorIdentity": FORGED}, {"schema": {"id": FORGED, "version": "1"}}],
    ids=["name", "operator", "schema"],
)
def test_a_registry_cannot_draw_a_line_of_its_own(tmp_path, monkeypatch, changes):
    result = _init(monkeypatch, tmp_path / "seller", bootstrap(descriptor(**changes)))

    assert "forged" in result.output
    assert not [line for line in result.output.splitlines() if line.startswith("Key") and "forged" in line]
    # A bell, which the test runner does not strip as it does an escape sequence.
    assert "\x07" not in result.output


def test_a_registry_rotating_its_key_is_pinned_and_shown_under_both(tmp_path, monkeypatch):
    wire = descriptor()
    second = development_signer(index=7).identity
    principals = [*wire["authority"]["principals"], second.model_dump(mode="json")]

    result = _init(
        monkeypatch,
        tmp_path / "seller",
        bootstrap({**wire, "authority": {**wire["authority"], "principals": principals}}),
    )

    registry = tomllib.loads((tmp_path / "seller/seller.toml").read_text())["registry"]
    assert registry["principals"] == principals
    assert len([line for line in result.output.splitlines() if line.startswith("Key")]) == 2


def test_an_authority_name_is_quoted_as_the_document_reads_it(tmp_path, monkeypatch):
    name = 'a\x7f"\\b'

    _init(monkeypatch, tmp_path / "seller", bootstrap(_named(name)))

    assert tomllib.loads((tmp_path / "seller/seller.toml").read_text())["registry"]["authority"] == name


@pytest.mark.parametrize(
    ("directory", "readable"),
    [("my-seller", "my-seller"), ("My Seller (EU)", "my-seller-eu"), ("_x", "x"), ("模型", "seller")],
)
def test_a_project_is_named_for_its_directory_as_compose_accepts(directory, readable):
    name = project_name(directory)

    assert re.fullmatch(rf"{readable}-[0-9a-f]{{6}}", name)
    stated = read_document(replaced(DOCUMENT, ("my-seller-3f9a1c", name))).document
    assert stated is not None and stated.header.project == name


def test_two_sellers_of_one_directory_name_get_two_projects(tmp_path, monkeypatch):
    for place in ("a", "b"):
        assert _init(monkeypatch, tmp_path / place / "My Seller").exit_code == 0

    first, second = (
        tomllib.loads((tmp_path / place / "My Seller/seller.toml").read_text())["project"] for place in ("a", "b")
    )
    assert first.startswith("my-seller-") and second.startswith("my-seller-")
    assert first != second
