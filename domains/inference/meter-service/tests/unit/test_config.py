"""The meter's settings through the shared configuration loader, and the route table they and the authority's routes make."""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_api_contracts.models import Route
from pydantic import ValidationError

from inference_meter_service.config import load_settings, read_secret_file
from inference_meter_service.routes import RoutesRefused, ServedRoute, route_table
from tests.market import (
    AUTHORITY,
    AUTHORITY_URL,
    OTHER_MODEL,
    OTHER_ROUTE,
    OTHER_UPSTREAM,
    REGISTRY_URL,
    STOREFRONT_URL,
    STUB_MODEL,
    STUB_ROUTE,
    STUB_UPSTREAM,
    meter_settings,
    route_document,
)

_STACK_PROFILES = Path(__file__).resolve().parents[5] / "dev-env" / "inference-meter"

CONFIG = f"""
routes:
  - route_id: {STUB_ROUTE}
    upstream_base_url: {STUB_UPSTREAM}/
    upstream_credential_file: /run/secrets/arkhai/stub-model
    continuous_usage: true
  - route_id: {OTHER_ROUTE}
    upstream_base_url: {OTHER_UPSTREAM}
authority:
  service_url: {AUTHORITY_URL}/
  identity_credential_file: /run/secrets/arkhai/identity
  principals:
    - scheme: {AUTHORITY.identity.scheme.value}
      identifier: {AUTHORITY.identity.identifier}
market:
  storefront_url: {STOREFRONT_URL}/
  registry_url: {REGISTRY_URL}
"""


@pytest.fixture
def configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A configuration directory holding ``CONFIG``, resolved as the image resolves it."""
    (tmp_path / "config.yml").write_text(CONFIG)
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))
    monkeypatch.delenv("ACTIVE_PROFILES", raising=False)
    return tmp_path


def test_the_settings_resolve_the_configuration_over_the_defaults(configured: Path):
    settings = load_settings()

    assert [(route.route_id, route.upstream_base_url, route.continuous_usage) for route in settings.routes] == [
        (STUB_ROUTE, STUB_UPSTREAM, True), (OTHER_ROUTE, OTHER_UPSTREAM, False),
    ]
    assert settings.routes[0].upstream_credential_file == Path("/run/secrets/arkhai/stub-model")
    assert settings.routes[1].upstream_credential_file is None
    assert (settings.authority.service_url, settings.authority.settle_attempts) == (AUTHORITY_URL, 3)
    assert (settings.market.storefront_url, settings.market.registry_url) == (STOREFRONT_URL, REGISTRY_URL)
    assert (settings.time.source, settings.time.control_token) == ("wall", None)


def test_a_secret_profile_supplies_the_control_token(configured: Path, monkeypatch: pytest.MonkeyPatch):
    (configured / "config-time-secret.yml").write_text("time:\n  source: injected\n  control_token: a-control-token\n")
    monkeypatch.setenv("ACTIVE_PROFILES", "time-secret")

    settings = load_settings()

    assert (settings.time.source, settings.time.control_token) == ("injected", "a-control-token")
    assert len(settings.routes) == 2


def test_a_profile_s_routes_are_added_to_the_configuration_s(configured: Path, monkeypatch: pytest.MonkeyPatch):
    (configured / "config-third.yml").write_text(
        "routes:\n  - route_id: third-instruct-quota\n    upstream_base_url: http://third-model.test/v1\n"
    )
    monkeypatch.setenv("ACTIVE_PROFILES", "third")

    assert [route.route_id for route in load_settings().routes] == [STUB_ROUTE, OTHER_ROUTE, "third-instruct-quota"]


@pytest.mark.parametrize(
    ("profiles", "upstream", "continuous_usage", "time"),
    [
        ("inference-stack,model-stub", "http://model-stub:8000/v1", False, ("wall", False)),
        ("inference-stack,model-server", "http://model-server:8000/v1", True, ("wall", False)),
        ("inference-stack,model-stub,lane-time,lane-control", "http://model-stub:8000/v1", False, ("injected", True)),
    ],
    ids=["stack", "stack-on-the-model-server", "lane"],
)
def test_the_local_stacks_committed_profiles_resolve(
    monkeypatch: pytest.MonkeyPatch, profiles: str, upstream: str, continuous_usage: bool, time: tuple[str, bool],
):
    """Each profile list the Compose overlays select gives settings that validate."""
    monkeypatch.setenv("CONFIG_DIRECTORY", str(_STACK_PROFILES))
    monkeypatch.setenv("ACTIVE_PROFILES", profiles)

    settings = load_settings()

    assert [(route.upstream_base_url, route.continuous_usage) for route in settings.routes] == [
        (upstream, continuous_usage),
    ]
    assert (settings.time.source, settings.time.control_token is not None) == time


def test_an_environment_variable_overrides_a_file(configured: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("INFERENCE_METER_AUTHORITY__ROUTES_REFRESH_SECONDS", "7.5")

    assert load_settings().authority.routes_refresh_seconds == 7.5


def test_a_meter_configured_for_no_route_refuses_to_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "config.yml").write_text(CONFIG[CONFIG.index("authority:"):])
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))

    with pytest.raises(ValidationError, match="routes"):
        load_settings()


def test_two_entries_for_one_route_are_refused(tmp_path: Path):
    routes = [
        {"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM},
        {"route_id": STUB_ROUTE, "upstream_base_url": OTHER_UPSTREAM},
    ]

    with pytest.raises(ValidationError, match=f"routes names {STUB_ROUTE} more than once"):
        meter_settings(tmp_path, routes=routes)


@pytest.mark.parametrize("url", [
    "model.test/v1", "ftp://model.test/v1", "http://user:pass@model.test/v1", "http://model.test/v1?x=1",
    "http://model.test:99999/v1",
])
def test_an_upstream_address_every_forward_would_fail_on_is_refused(tmp_path: Path, url: str):
    with pytest.raises(ValidationError, match="upstream_base_url"):
        meter_settings(tmp_path, routes=[{"route_id": STUB_ROUTE, "upstream_base_url": url}])


def test_continuous_usage_is_a_boolean_not_a_string(tmp_path: Path):
    with pytest.raises(ValidationError, match="continuous_usage"):
        meter_settings(tmp_path, routes=[
            {"route_id": STUB_ROUTE, "upstream_base_url": STUB_UPSTREAM, "continuous_usage": "yes"},
        ])


@pytest.mark.parametrize("principals", [[], [AUTHORITY.identity.model_dump(mode="json")] * 3])
def test_the_authority_s_principals_are_one_or_two(tmp_path: Path, principals: list):
    with pytest.raises(ValidationError, match="principals"):
        meter_settings(tmp_path, authority={"principals": principals})


def test_an_unknown_setting_is_refused(tmp_path: Path):
    with pytest.raises(ValidationError, match="listing_id"):
        meter_settings(tmp_path, market={"listing_id": "lst-1"})


def test_a_secret_file_is_read_stripped(tmp_path: Path):
    secret = tmp_path / "secret"
    secret.write_text("  a-credential\n")

    assert read_secret_file(secret, "the setting") == "a-credential"


@pytest.mark.parametrize("content", [None, ""])
def test_a_missing_or_empty_secret_file_names_its_setting(tmp_path: Path, content: str | None):
    secret = tmp_path / "secret"
    if content is not None:
        secret.write_text(content)

    with pytest.raises(ValueError, match="^the setting names"):
        read_secret_file(secret, "the setting")


def _registered(route_id: str, model: str, *, enabled: bool = True, **resource) -> Route:
    return Route(route_id=route_id, **route_document(model, enabled=enabled, **resource).model_dump())


def test_the_route_table_holds_the_configured_enabled_routes_by_model(tmp_path: Path):
    settings = meter_settings(tmp_path)
    registered = [
        _registered(STUB_ROUTE, STUB_MODEL, max_completion_tokens=2048),
        _registered(OTHER_ROUTE, OTHER_MODEL, enabled=False),
        _registered("unconfigured-quota", "unconfigured-instruct"),
    ]

    table = route_table(registered, settings.routes, {STUB_ROUTE: "route-credential"})

    assert table == {
        STUB_MODEL: ServedRoute(
            route_id=STUB_ROUTE, served_model_name=STUB_MODEL, context_length=8192, max_completion_tokens=2048,
            upstream_base_url=STUB_UPSTREAM, upstream_credential="route-credential", continuous_usage=False,
        ),
    }


def test_a_configured_route_the_authority_does_not_register_as_an_inference_route_is_not_served(tmp_path: Path):
    settings = meter_settings(tmp_path)
    foreign = Route(route_id=OTHER_ROUTE, **{**route_document(OTHER_MODEL).model_dump(), "resource": {"kind": "other.v1"}})

    assert route_table([foreign], settings.routes, {}) == {}


@pytest.mark.parametrize("enabled", [True, False])
def test_two_configured_routes_serving_one_model_are_refused(tmp_path: Path, enabled: bool):
    settings = meter_settings(tmp_path)
    registered = [_registered(STUB_ROUTE, STUB_MODEL), _registered(OTHER_ROUTE, STUB_MODEL, enabled=enabled)]

    with pytest.raises(RoutesRefused, match=f"{STUB_ROUTE} and {OTHER_ROUTE} both serve {STUB_MODEL}"):
        route_table(registered, settings.routes, {})


@pytest.mark.parametrize("twin_enabled", [True, False])
def test_a_clash_on_a_running_meter_leaves_the_name_with_its_route_and_applies_every_other_change(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, twin_enabled: bool
):
    """The twin is registered, and another route withdrawn, since the table the meter serves was read."""
    routes = [
        {"route_id": route_id, "upstream_base_url": STUB_UPSTREAM}
        for route_id in ("twin-instruct-quota", STUB_ROUTE, OTHER_ROUTE)
    ]
    settings = meter_settings(tmp_path, routes=routes)
    stub, twin = _registered(STUB_ROUTE, STUB_MODEL), _registered("twin-instruct-quota", STUB_MODEL, enabled=twin_enabled)
    serving = route_table([stub, _registered(OTHER_ROUTE, OTHER_MODEL)], settings.routes, {})

    table = route_table(
        [stub, twin, _registered(OTHER_ROUTE, OTHER_MODEL, enabled=False)], settings.routes, {}, serving=serving
    )
    withdrawn = route_table(
        [_registered(STUB_ROUTE, STUB_MODEL, enabled=False), twin], settings.routes, {}, serving=table
    )
    enabled_again = route_table([stub, twin], settings.routes, {}, serving=withdrawn)

    assert {name: route.route_id for name, route in table.items()} == {STUB_MODEL: STUB_ROUTE}
    assert (withdrawn, enabled_again) == ({}, {})
    assert [record.levelname for record in caplog.records] == ["ERROR"] * 3
    assert f"twin-instruct-quota and {STUB_ROUTE} both serve {STUB_MODEL}" in caplog.text


def test_a_name_no_route_serves_is_not_served_while_two_routes_claim_it(tmp_path: Path):
    settings = meter_settings(tmp_path)
    registered = [_registered(STUB_ROUTE, STUB_MODEL), _registered(OTHER_ROUTE, STUB_MODEL)]

    assert route_table(registered, settings.routes, {}, serving={}) == {}
