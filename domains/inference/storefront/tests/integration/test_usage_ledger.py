"""The storefront's ledger reads the reports a running inference service signs.

Application integration: the storefront through its lifespan, its timers not
started, and the inference service composed by its own container, the
storefront reaching the service through its own authority client. A buyer purchases a key through the storefront, the meter's requests
are reserved and settled through the gate's client, and the administrator runs
the ledger's loop one cycle. Only the chain, the quota site and the registries
are scripted, as ``deal_parties`` composes them.
"""

from __future__ import annotations

import pytest
from arkhai_api_selling.usage_ledger import LedgerFigures

from inference_storefront import container
from tests.integration.deal_parties import (
    BUYER_SIGNER,
    QUANTITY,
    Parties,
    ScriptedChain,
    offered_listing,
    open_negotiation,
    running,
    settle,
)
from tests.integration.issuance_authority import ESCROW_UID
from tests.integration.running_authority import RunningAuthority

TOKEN_RATES = {"million_prompt_tokens": "500", "million_completion_tokens": "1500"}
SCOPE = {"service": "stub-instruct", "resource_id": "svc-quota"}
# 1 for its prompt and 6 for its completion under those rates.
USAGE = {"prompt_tokens": 2_000, "completion_tokens": 4_000, "outcome": "completed"}


@pytest.fixture
def authority(tmp_path, monkeypatch):
    directory = tmp_path / "authority"
    directory.mkdir()
    yield RunningAuthority(directory, monkeypatch)
    RunningAuthority.unload()


async def _bought_key(parties: Parties) -> str:
    """The key of a purchase of ``QUANTITY`` credits, as its buyer reads it."""
    opened = await open_negotiation(parties, await offered_listing(parties, "0", **TOKEN_RATES))
    await settle(parties, opened)
    status = await parties.buyer.get_settle_status(ESCROW_UID)
    return status.tenant_credentials["key_id"]


async def test_a_running_services_reports_are_read_into_the_ledger(
    storefront, registries, authority, monkeypatch
):
    await authority.register_route("svc-quota")
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        key_id = await _bought_key(parties)
        before = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
        debited = [await authority.meter(key_id, f"req-{n}", USAGE, scope=SCOPE) for n in (1, 2)]

        read = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
        again = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")

        ledger = container.USAGE_LEDGER.repository()
        figures, entries = ledger.figures(key_id), ledger.entries()
        (key,) = await authority.keys(BUYER_SIGNER.identity)

    assert debited == [7, 7]
    assert (before["charged"], before["position"]) == (0, 0)
    assert (read["charged"], read["refused"], read["gaps"], read["position"]) == (2, 0, 0, 2)
    assert (again["charged"], again["position"]) == (0, 2)
    assert figures == LedgerFigures(purchased=QUANTITY, charged=14)
    assert [(entry.request_id, entry.charged, entry.derived_charge) for entry in entries] == [
        ("req-1", 7, 7), ("req-2", 7, 7),
    ]
    # With every report read and none refused, the two parties agree.
    assert figures.remaining == key.balance
