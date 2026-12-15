"""The inference deployment of the family authority: label, profile, key namespace, distribution, metering."""

from __future__ import annotations

import pytest
from arkhai_inference.label import INFERENCE_LABEL
from dynaconf import Dynaconf
from market_resource_pools_contracts import BACKED
from market_resource_pools_contracts.hints import resolve_pool_declarations
from pydantic import ValidationError

from inference_service.config import CAPACITY_PROFILE, ISSUANCE_LABEL, MeteringSettings, Settings, authority_config
from inference_service.settings_source import load_settings_source

HOLD = "INFERENCE_METERING__HOLD_SECONDS"
RETENTION = "INFERENCE_METERING__REPORT_RETENTION_DAYS"


def test_the_label_is_the_domain_label_with_the_default_fulfilment_prefix():
    assert ISSUANCE_LABEL is INFERENCE_LABEL
    assert ISSUANCE_LABEL.name == "inference"
    assert ISSUANCE_LABEL.fulfillment_id_prefix == "inference-fulfillment.v1"
    assert ISSUANCE_LABEL.issuance_request_schema == "arkhai.inference.issuance-request.v1"


def test_the_profile_serves_one_inference_pool_backed_by_its_quota():
    assert (
        CAPACITY_PROFILE.offering_mode,
        CAPACITY_PROFILE.pool_provider,
        CAPACITY_PROFILE.pool_id,
        CAPACITY_PROFILE.deliverable_modes,
        CAPACITY_PROFILE.advertisable_modes,
        CAPACITY_PROFILE.backing,
    ) == ("inference", "inference", "default", {"inference"}, {"inference"}, BACKED)


def test_the_pool_policy_tags_resolve_to_the_profiles_declarations():
    tags = CAPACITY_PROFILE.pool_policy_tags()
    assert tags["deliverable_modes"] == ["inference"]
    declarations = resolve_pool_declarations(tags)
    assert declarations.advertisable_modes == frozenset({"inference"})
    assert declarations.backing == BACKED


def test_the_authority_config_names_this_distribution_and_the_ik_prefix():
    assert authority_config.label is ISSUANCE_LABEL
    assert authority_config.profile is CAPACITY_PROFILE
    assert authority_config.distribution == "arkhai-inference-service"
    assert authority_config.key_prefix == "ik"


def _loaded(monkeypatch: pytest.MonkeyPatch, tmp_path, **environment: str) -> Settings:
    """The settings the service's loader resolves, the committed defaults included."""
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))
    monkeypatch.delenv("ACTIVE_PROFILES", raising=False)
    for name in (HOLD, RETENTION):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    return Settings(load_settings_source())


def test_metering_holds_for_ten_minutes_and_keeps_every_report_when_no_layer_states_otherwise(
    monkeypatch, tmp_path
) -> None:
    metering = _loaded(monkeypatch, tmp_path).metering

    assert (metering.hold_seconds, metering.report_retention_days) == (600, None)


def test_metering_is_read_as_the_environment_states_it(monkeypatch, tmp_path) -> None:
    metering = _loaded(monkeypatch, tmp_path, **{HOLD: "900", RETENTION: "30"}).metering

    assert metering == MeteringSettings(hold_seconds=900, report_retention_days=30)


def test_metering_is_read_as_a_configuration_layer_states_it() -> None:
    source = Dynaconf(environments=False)
    source.set("metering", {"hold_seconds": 120, "report_retention_days": 7})

    metering = Settings(source).metering

    assert metering == MeteringSettings(hold_seconds=120, report_retention_days=7)


@pytest.mark.parametrize(
    ("name", "key"), [(HOLD, "hold_seconds"), (RETENTION, "report_retention_days")]
)
@pytest.mark.parametrize("value", ["0", "-1", "1.5", "true", "a-day"])
def test_a_metering_value_that_is_not_a_positive_whole_number_is_refused_naming_the_key(
    monkeypatch, tmp_path, name: str, key: str, value: str
) -> None:
    settings = _loaded(monkeypatch, tmp_path, **{name: value})

    with pytest.raises(ValidationError) as refused:
        settings.metering

    assert key in str(refused.value)


def test_a_metering_key_the_section_does_not_name_is_refused() -> None:
    source = Dynaconf(environments=False)
    source.set("metering", {"hold_second": 600})

    with pytest.raises(ValidationError) as refused:
        Settings(source).metering

    assert "hold_second" in str(refused.value)
