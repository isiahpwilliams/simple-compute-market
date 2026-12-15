"""The buyer opens the mediation adapter for an Agreement's authority under its own credential.

The adapter runs against the mediation kit's contract peer, which refuses a
token it does not know. What a filing carries is proven with the command, in
the payments buying library.
"""

from __future__ import annotations

import asyncio

import pytest
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_deal_lifecycle.adapters import DisputeBinding
from market_deal_lifecycle.configuration import DisputeCredential
from market_deal_lifecycle.terms import DisputeAuthority
from market_deal_lifecycle_contracts.models import Accepted, Rejected

from arkhai_apicredits_buyer.disputes import open_mediation


def _read(token: dict[str, str]):
    """What the authority answers a read of the Agreement's record under ``token``."""
    peer = MediationContractFake()
    binding = DisputeBinding("neg-1", "a" * 64, DisputeAuthority.model_validate(peer.authority))
    agreement = {"settlement": {"lifecycle": {"adjudication": {"dispute": peer.authority}}}}
    identity = {name: peer.authority[name] for name in ("interface", "origin", "account", "record_key")}

    async def read():
        credential = DisputeCredential(**identity, **token)
        async with open_mediation(binding, agreement, credential, transport=peer.transport()) as adapter:
            return (await adapter.read()).outcome

    return asyncio.run(read())


def test_the_authority_is_read_under_the_credentials_token():
    assert isinstance(_read({"api_key": "fixture-payer"}), Accepted)
    assert isinstance(_read({"api_key": "another-token"}), Rejected)


def test_a_credential_whose_variable_is_unset_opens_nothing(monkeypatch):
    monkeypatch.delenv("EXAMPLE_DISPUTE_KEY", raising=False)

    with pytest.raises(ValueError, match="EXAMPLE_DISPUTE_KEY"):
        _read({"api_key_env": "EXAMPLE_DISPUTE_KEY"})
