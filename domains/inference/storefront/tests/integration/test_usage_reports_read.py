"""A key's owner reads its usage reports through the storefront, exactly as the inference service signed them.

The storefront runs through its lifespan and the inference service by its own
container, as ``test_usage_ledger.py`` composes them: a buyer purchases a key,
the meter settles requests at the service, and the administrator runs the
ledger's loop. The buyer reads through the buying library's typed call. Every
key and address is a deterministic development value.
"""

from __future__ import annotations

import httpx
import pytest
from arkhai_api_buying.usage_reports import read_key_usage_reports
from arkhai_api_contracts.models import KeyUsageReportsResponse
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client.client import StorefrontClientError

from tests.integration.conftest import AUTHORITY_SIGNER, SELLER_SIGNER
from tests.integration.deal_parties import (
    BUYER_SIGNER,
    Parties,
    ScriptedChain,
    offered_listing,
    open_negotiation,
    running,
    settle,
)
from tests.integration.issuance_authority import ESCROW_UID
from tests.integration.running_authority import RunningAuthority

# A deterministic development key for this test only; never used on any network.
OTHER_SIGNER = Ed25519Signer(bytes.fromhex("12" * 32))
USAGE = {"prompt_tokens": 2_000, "completion_tokens": 4_000, "outcome": "completed"}


@pytest.fixture
def authority(tmp_path, monkeypatch):
    with RunningAuthority.composed(tmp_path, monkeypatch) as composed:
        yield composed


async def _metered_key(parties: Parties, authority: RunningAuthority) -> str:
    """A purchased key with two requests metered at the service and read into the ledger."""
    listing = await offered_listing(parties, "0", million_prompt_tokens="500", million_completion_tokens="1500")
    await settle(parties, await open_negotiation(parties, listing))
    key_id = (await parties.buyer.get_settle_status(ESCROW_UID)).tenant_credentials["key_id"]
    for request_id in ("req-1", "req-2"):
        await authority.meter(
            key_id, request_id, USAGE, scope={"service": "stub-instruct", "resource_id": "svc-quota"}
        )
    await parties.admin.admin_run_lifecycle_cycle("usage-ledger")
    return key_id


async def _read(
    parties: Parties, key_id: str, *, signer: Ed25519Signer = BUYER_SIGNER, **page: int
) -> KeyUsageReportsResponse:
    return await read_key_usage_reports(
        "http://seller", key_id, signer=signer,
        publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=parties.app), **page,
    )


async def test_a_keys_owner_reads_its_reports_byte_for_byte_by_position(
    storefront, registries, authority, monkeypatch
):
    await authority.register_route("svc-quota")
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        key_id = await _metered_key(parties, authority)
        signed = await authority.client().list_usage_reports()
        whole = await _read(parties, key_id)
        first = await _read(parties, key_id, limit=1)
        second = await _read(parties, key_id, after=first.next, limit=1)
        after_all = await _read(parties, key_id, after=second.next)

    assert [(held.position, held.status, held.evidence) for held in whole.reports] == [
        (report.position, "charged", report.evidence) for report in signed.reports
    ]
    assert len(signed.reports) == 2
    assert (whole.key_id, whole.authority) == (key_id, [AUTHORITY_SIGNER.identity])
    assert [*first.reports, *second.reports] == whole.reports
    assert (after_all.reports, after_all.next) == ([], whole.next)


async def test_another_principal_is_refused_a_keys_reports(storefront, registries, authority, monkeypatch):
    """Spec scenario "Another principal reads a key's reports"."""
    await authority.register_route("svc-quota")
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        key_id = await _metered_key(parties, authority)
        with pytest.raises(StorefrontClientError) as refused:
            await _read(parties, key_id, signer=OTHER_SIGNER)
        with pytest.raises(StorefrontClientError) as unknown:
            await _read(parties, "inf_no_such_key", signer=OTHER_SIGNER)

    assert (refused.value.status_code, refused.value.body["detail"]["error"]) == (404, "key_not_found")
    # A key that exists is not told apart from one that does not.
    assert unknown.value.body["detail"] == refused.value.body["detail"]


async def test_a_position_no_ledger_holds_is_refused_before_the_ledger_is_read(
    storefront, registries, authority, monkeypatch
):
    await authority.register_route("svc-quota")
    async with running(monkeypatch, ScriptedChain(), authority) as parties:
        key_id = await _metered_key(parties, authority)
        with pytest.raises(StorefrontClientError) as refused:
            await _read(parties, key_id, after=2**63)

    assert refused.value.status_code == 422
