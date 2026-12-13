"""The settlement coordinator verifies, issues and records an API-credit delivery.

Library integration: the settlement coordinator over the storefront's migrated
database, as the composition root builds it, with the escrow verification and
the authority's issuance doubled through the Alkahest stage's seams.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from arkhai_api_selling.issuance import project_progress

from apicredits_storefront.container import SELLING_CONTRIBUTIONS
from tests.unit.test_settlement_fulfillment import (  # noqa: F401 - settled_db is a fixture
    _BUYER_PRINCIPAL,
    _build_settlement_composition,
    _FakeAuthority,
    _fulfilled,
    _issuance_result,
    _settlement_request,
    settled_db,
)


async def test_settlement_coordinator_verifies_issues_and_records_no_secret(settled_db):  # noqa: F811
    db, neg_id = settled_db
    verified = []
    issued = []

    async def verify(**kwargs):
        verified.append(kwargs)
        return 0

    async def issue(request):
        issued.append(request)
        return _issuance_result(request)

    attested = []
    async def attest(payload, escrow_uid):
        attested.append((json.loads(payload), escrow_uid))
        return "0xfulfill"
    client = SimpleNamespace(string_obligation=SimpleNamespace(do_obligation=attest))
    finished = asyncio.get_running_loop().create_future()
    runtime, worker, coordinator = _build_settlement_composition(
        db, verify_escrow=verify, on_completion=finished.set_result,
        credits_client=_FakeAuthority(issue),
    )
    result = await coordinator.start(
        escrow_uid="0xdeal", negotiation_id=neg_id, mechanism_client=client, chain_name="anvil",
        request=_settlement_request(neg_id),
    )
    assert result["status"] == "provisioning"
    await _fulfilled(finished)
    progress = await db.load_issuance_progress(reference="0xdeal")
    assert progress["status"] == "ready"
    projection = await project_progress(SELLING_CONTRIBUTIONS, db, progress, owner=_BUYER_PRINCIPAL)
    assert projection["tenant_credentials"]["key_id"] == "ak_new"
    assert "secret" not in projection["tenant_credentials"]
    assert len(verified) == 1
    # Verified against the plan the negotiation committed at acceptance.
    thread = await db.load_negotiation_thread_row(negotiation_id=neg_id)
    assert verified[0]["settlement_plan"] == thread["settlement_plan"]
    assert verified[0]["escrow_address"] == "0x" + "11" * 20
    assert all(call["escrow_uid"] == "0xdeal" for call in verified)
    assert issued[0].negotiation_id == neg_id
    escrow = await db.load_escrow(escrow_uid="0xdeal")
    assert escrow["tenant_credentials"] is None
    assert "s3cret" not in json.dumps(progress)
    evidence = await db.load_settlement_evidence(negotiation_id=neg_id)
    assert evidence.status == "verified"
    assert "s3cret" not in json.dumps(evidence.to_dict())
    assert b"s3cret" not in Path(db.db_path).read_bytes()
    assert attested[0][0]["body"]["fulfillment_id"] == issued[0].fulfillment_id

    status = await runtime.get_status(neg_id)
    assert status.obligations[0].fulfillment_ref == "0xfulfill"
    assert await worker.run_once() == 1
    serviced = await runtime.get_status(neg_id)
    assert serviced.obligations[0].collection_state == "succeeded"

    again = await coordinator.start(
        escrow_uid="0xdeal", negotiation_id=neg_id, mechanism_client=client, chain_name="anvil",
        request=_settlement_request(neg_id),
    )
    assert again["status"] == "ready"
    assert len(issued) == 1
