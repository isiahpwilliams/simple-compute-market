"""The plugin composes the verifying Alkahest and Arkhai payments entries into one buyer stage table."""

from __future__ import annotations

from importlib.metadata import requires

import pytest
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_settlement_runtime.configuration import SettlementConfigurationError
from packaging.requirements import Requirement

from arkhai_inference_buyer.cli import SETTLEMENT
from arkhai_inference_buyer.verification import VerifyingAlkahestStage, VerifyingPaymentsStage


def test_the_stage_table_holds_the_verifying_stage_of_each_mechanism():
    assert {mechanism: type(stage) for mechanism, stage in SETTLEMENT.stages.items()} == {
        "alkahest.v1": VerifyingAlkahestStage,
        "arkhai.payments.v1": VerifyingPaymentsStage,
    }
    assert {item.mechanism_id for item in SETTLEMENT.registry().registrations} == {
        "alkahest.v1", "arkhai.payments.v1",
    }


def test_payments_takes_its_payer_from_the_inference_section_and_follows_mediation_cases():
    stage = SETTLEMENT.stages["arkhai.payments.v1"]

    assert stage.payer_section == "inference"
    assert stage.dispute_interfaces == frozenset({MEDIATION_INTERFACE})


def test_the_plugin_requires_each_mechanisms_buying_distribution():
    names = {Requirement(line).name for line in requires("arkhai-inference-buyer") or ()}
    assert {"arkhai-api-buying-alkahest", "arkhai-api-buying-arkhai-payments"} <= names


def test_a_buyer_configuration_naming_another_mechanism_is_refused():
    with pytest.raises(SettlementConfigurationError, match="contact"):
        SETTLEMENT.resolve_policy({"Settlement": {"schema_version": 1, "priority": ["contact"]}})
