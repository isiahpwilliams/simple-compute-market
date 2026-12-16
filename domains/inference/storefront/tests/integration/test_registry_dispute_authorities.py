"""A payment option names the dispute authority the seller's registry recommends.

The real app and lifespan compose the storefront from configuration, with Arkhai
payments beside Alkahest and no local dispute entry, so its payment option relies
on the registry's recommendation alone. The registry is a double standing where
``MultiRegistryClient`` wraps it, which serves the descriptor a verified read
returns. Every key and address is a deterministic development value, never used
on a public network.
"""

from __future__ import annotations

from typing import Any

import pytest
from market_core import RegistryDescriptor
from market_identity import Ed25519Signer

from inference_storefront import container
from tests.cards import DISPUTE_ACCOUNT, payment_clause
from tests.integration.conftest import (
    Registries,
    derive,
    dispute_authority,
    offer,
    open_listing,
    payments_settlement,
    replaced,
    running,
)

REGISTRY_SIGNER = Ed25519Signer(b"\x5c" * 32)
# A reserved name that resolves nowhere; the double stands where its client would.
REGISTRY_URL = "http://registry.invalid"


def _descriptor() -> RegistryDescriptor:
    """The registry's descriptor, recommending the payments' dispute authority."""
    return RegistryDescriptor.model_validate({
        "access": {"posture": "public"},
        "authority": {
            "name": "registry",
            "principals": [REGISTRY_SIGNER.identity.model_dump(mode="json")],
        },
        "baseUrl": REGISTRY_URL,
        "displayName": "Test Registry",
        "operatorIdentity": "Test Operator",
        "schema": {"id": "inference.market", "version": "1"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": False},
        "recommendedDisputeAuthorities": [dispute_authority()],
    })


class _DescribedRegistry(Registries):
    """A publication registry that also serves its descriptor, recording each read."""

    urls = (REGISTRY_URL,)

    def __init__(self) -> None:
        super().__init__()
        self.descriptor_reads: list[list[str]] = []

    def __call__(self, *_args: Any, **_kwargs: Any) -> "_DescribedRegistry":
        return self

    async def get_descriptors(self, registries: Any = None) -> dict[str, RegistryDescriptor]:
        selected = [url for url in self.urls if registries is None or url in registries]
        self.descriptor_reads.append(selected)
        return {url: _descriptor() for url in selected}


@pytest.fixture
def described_registry(monkeypatch: pytest.MonkeyPatch) -> _DescribedRegistry:
    registry = _DescribedRegistry()
    monkeypatch.setattr(container, "MultiRegistryClient", registry)
    return registry


async def test_startup_reads_the_registrys_authority_and_the_payment_option_names_it(
    storefront, quota_site, described_registry, monkeypatch
):
    with replaced(
        settlement=payments_settlement(),
        offers=[offer(settlement_clauses=[payment_clause()])],
        enable_registry_discovery=True,
        registry={
            "urls": [REGISTRY_URL],
            "authorities": {REGISTRY_URL: {
                "authority": "registry",
                "identities": [REGISTRY_SIGNER.identity.model_dump(mode="json")],
            }},
            "discovery_timeout": 1.0,
            "auth": {},
        },
    ):
        async with running(monkeypatch) as clients:
            read_at_startup = list(described_registry.descriptor_reads)
            await derive(clients.admin)
            listing = await open_listing(clients.public)

    assert read_at_startup == [[REGISTRY_URL]]
    (option,) = listing.extra["settlement_options"]
    assert option["settlement"]["schema"] == "arkhai.payments.v1"
    assert option["lifecycle"]["adjudication"]["dispute"]["account"] == DISPUTE_ACCOUNT
