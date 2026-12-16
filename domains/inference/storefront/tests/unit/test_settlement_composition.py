"""The storefront composes Alkahest and Arkhai payments, each from the family's distribution for it."""

from __future__ import annotations

from importlib.metadata import requires

from market_alkahest import ALKAHEST_MECHANISM_ID
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from packaging.requirements import Requirement

from inference_storefront.container import ALKAHEST_STAGE, PAYMENTS_STAGE, SELLER_STAGES


def test_the_seller_stage_table_holds_alkahest_and_payments_alone() -> None:
    assert dict(SELLER_STAGES) == {
        ALKAHEST_MECHANISM_ID: ALKAHEST_STAGE,
        ARKHAI_PAYMENTS_MECHANISM: PAYMENTS_STAGE,
    }


def test_the_wheel_requires_each_mechanisms_selling_distribution() -> None:
    names = {Requirement(line).name for line in requires("arkhai-inference-storefront") or ()}

    assert {"arkhai-api-selling-alkahest", "arkhai-api-selling-arkhai-payments"} <= names
