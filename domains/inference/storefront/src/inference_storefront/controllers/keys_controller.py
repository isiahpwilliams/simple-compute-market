"""The buyer's reads of its own keys, relayed from the domain's key authority, and of their usage reports."""

from __future__ import annotations

from arkhai_api_contracts.models import KeyUsageReportsResponse, OwnerKeysResponse
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST, BUYER_USAGE_REPORTS_LIST
from fastapi import APIRouter, Query
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted

import inference_storefront.container as _container
from inference_storefront.controllers.binding import serve

router = APIRouter(tags=["keys"])
admission = _container.ADMISSION.admission


@cbv(router)
class KeysController:
    @router.get(
        BUYER_KEYS_LIST.path,
        response_model=OwnerKeysResponse,
        summary="Read the signer's keys",
        description=(
            "Buyer-facing. Requires the buyer's marketplace request signature, "
            "version 3. Answers every key the key authority holds for the signer, "
            "each with the authority's balance at this read, its scope, its route "
            "and its recent usage; 503 key_authority_unavailable when the authority "
            "gives no readable answer, 502 key_authority_refused when it refuses "
            "the storefront's read."
        ),
    )
    async def list_keys(
        self, admitted: Admitted = admission(BUYER_KEYS_LIST.operation)
    ) -> OwnerKeysResponse:
        return await serve(_container.KEY_ROUTES.list(admitted.request.principal))

    @router.get(
        BUYER_USAGE_REPORTS_LIST.path,
        response_model=KeyUsageReportsResponse,
        summary="Read the usage reports of one of the signer's keys",
        description=(
            "Buyer-facing. Requires the buyer's marketplace request signature, "
            "version 3. Answers what the storefront's commercial ledger holds of the "
            "key's usage after a position: each report exactly as the key authority "
            "signed it, the refused ones and the missing positions marked, and the "
            "principals to verify them against. 404 key_not_found for a key the "
            "signer does not own; 503 key_authority_unavailable and 502 "
            "key_authority_refused as the key read answers them."
        ),
    )
    async def list_usage_reports(
        self,
        key_id: str,
        # A position is a 64-bit integer in the ledger's database.
        after: int = Query(default=0, ge=0, lt=2**63, description="The position an earlier answer's next gave."),
        limit: int = Query(default=100, ge=1, le=1000),
        admitted: Admitted = admission(BUYER_USAGE_REPORTS_LIST.operation),
    ) -> KeyUsageReportsResponse:
        return await serve(
            _container.KEY_USAGE_REPORT_ROUTES.list(
                admitted.request.principal, key_id, after=after, limit=limit
            )
        )
