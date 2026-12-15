"""The storefront's ledger reads the reports a running inference service signs.

Application integration: the storefront through its lifespan, its timers not
started, and the inference service composed by its own container, the
storefront reaching the service through its own authority client. A buyer purchases a key through the storefront, the meter's requests
are reserved and settled through the gate's client, the administrator runs the
ledger's loop one cycle, and the buyer reads its key before and after. Only the chain, the quota site and the registries
are scripted, as ``deal_parties`` composes them.
"""

from __future__ import annotations

import injected_time
import pytest
from arkhai_api_contracts.models import KeyLedger
from injected_time import InjectedTime

from inference_storefront import container
from tests.integration.deal_parties import (
    QUANTITY,
    Parties,
    ScriptedChain,
    offered_listing,
    open_negotiation,
    read_keys,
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

        (unread,) = (await read_keys(parties)).keys
        read = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
        (key,) = (await read_keys(parties)).keys
        again = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")

        ledger = container.USAGE_LEDGER.repository()
        entries = ledger.entries()

    assert debited == [7, 7]
    assert (before["charged"], before["position"]) == (0, 0)
    assert (read["charged"], read["refused"], read["gaps"], read["position"]) == (2, 0, 0, 2)
    assert (again["charged"], again["position"]) == (0, 2)
    assert [(entry.request_id, entry.charged, entry.derived_charge) for entry in entries] == [
        ("req-1", 7, 7), ("req-2", 7, 7),
    ]
    # The buyer reads the authority's balance at once, and the ledger as the
    # storefront last read the reports; with every report read and none
    # refused, the two parties agree.
    assert (unread.balance, unread.ledger) == (
        QUANTITY - 14, KeyLedger(purchased=QUANTITY, charged=0, remaining=QUANTITY)
    )
    assert key.ledger == KeyLedger(purchased=QUANTITY, charged=14, remaining=QUANTITY - 14)
    assert (key.key_id, key.balance) == (key_id, key.ledger.remaining)


async def test_a_report_recorded_ahead_of_the_storefronts_clock_is_charged(
    storefront, registries, authority, monkeypatch
):
    """The service settles with its clock two minutes ahead, within the skew a signed answer is allowed."""
    source = injected_time.installed()
    await authority.register_route("svc-quota")
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        key_id = await _bought_key(parties)
        injected_time.install(InjectedTime(source.now() + 120))
        try:
            await authority.meter(key_id, "req-1", USAGE, scope=SCOPE)
        finally:
            injected_time.install(source)

        read = await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
        (key,) = (await read_keys(parties)).keys

    assert (read["charged"], read["refused"]) == (1, 0)
    assert key.balance == key.ledger.remaining == QUANTITY - 7
