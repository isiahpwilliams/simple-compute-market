"""The buyer's read of its own keys, relayed from the domain's key authority."""

from __future__ import annotations

from arkhai_api_contracts.models import OwnerKeysResponse
from arkhai_api_contracts.storefront_routes import BUYER_KEYS_LIST
from fastapi import APIRouter
from fastapi_utils.cbv import cbv
from market_authenticated_requests import Admitted

import apicredits_storefront.container as _container
from apicredits_storefront.controllers.binding import serve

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
