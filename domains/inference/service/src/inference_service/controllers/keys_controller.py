"""Keys API bindings: issuance, consume/verify, reserve/settle, the usage reports, and the admin/guard surface.

Each binding maps its route to the authority's route service and a refusal to
its response; the only decision of its own is refusing key access that names
no scope.
"""

from __future__ import annotations

from typing import Callable

from arkhai_api_authority import AuthorityRouteService, RouteRefusal
from arkhai_api_contracts.models import (
    AdjustRequest,
    ConsumeBatchRequest,
    ConsumeBatchResponse,
    ConsumeRequest,
    GrantCancellation,
    GrantCancelRequest,
    GrantListResponse,
    KeyListResponse,
    OwnerKeysResponse,
    ReserveRequest,
    SettleRequest,
    UsageListResponse,
    UsageReportsResponse,
    VerifyRequest,
    issuance_request_model,
    issuance_response_model,
)
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted
from market_authenticated_requests.application import ADMITTED_KEY

from inference_service.config import authority_config

IssuanceRequest = issuance_request_model(authority_config.label)
IssuanceResponse = issuance_response_model(authority_config.label)


SCOPE_REQUIRED = "scope_required"


def _refused(refusal: RouteRefusal) -> JSONResponse:
    return JSONResponse(status_code=refusal.status_code, content=refusal.body)


# Every inference key is scoped to the model it was bought for, so a caller
# naming no scope could verify or debit any key; the family authority keeps
# scope optional only for API credits' recorded unscoped surface.
def _unscoped(*requests: object) -> JSONResponse | None:
    if any(r.service is None or r.resource_id is None for r in requests):
        return JSONResponse(status_code=422, content={"error": SCOPE_REQUIRED})
    return None


def make_keys_router(get_service: Callable[[], AuthorityRouteService]) -> APIRouter:
    router = APIRouter(tags=["keys"])

    @router.post(
        "/issuance",
        response_model=IssuanceResponse,
        summary="Fulfill a deal: quota commit + key + credit grant",
    )
    def issue(
        body: IssuanceRequest,
        service: AuthorityRouteService = Depends(get_service),
    ) -> IssuanceResponse:
        """Commit or replay one immutable fulfillment grant."""
        try:
            return IssuanceResponse(**service.issue(body))
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.get(
        "/issuance/{fulfillment_id}",
        response_model=IssuanceResponse,
        summary="Resolve a committed grant without bearer material",
    )
    def get_issuance(
        fulfillment_id: str,
        result_versions: list[int] | None = Query(
            default=None,
            description="The result versions the caller accepts, repeated; the first is answered when unset.",
        ),
        service: AuthorityRouteService = Depends(get_service),
    ) -> IssuanceResponse:
        try:
            return IssuanceResponse(**service.get_issuance(fulfillment_id, result_versions=result_versions))
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/keys/{key_id}/consume",
        summary="Decrement credits; refused on a metered key, which settle alone debits",
    )
    def consume(
        key_id: str,
        body: ConsumeRequest,
        service: AuthorityRouteService = Depends(get_service),
    ):
        if (refused := _unscoped(body)) is not None:
            return refused
        try:
            return service.consume(
                key_id,
                amount=body.amount,
                idempotency_key=body.idempotency_key,
                service=body.service,
                resource_id=body.resource_id,
            )
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/keys/{key_id}/reserve",
        summary="Hold a request's bound against the key's free allowance (402 when it does not fit)",
    )
    def reserve(
        key_id: str,
        body: ReserveRequest,
        service: AuthorityRouteService = Depends(get_service),
    ):
        if (refused := _unscoped(body)) is not None:
            return refused
        try:
            return service.reserve(
                key_id,
                request_id=body.request_id,
                bound=body.bound,
                service=body.service,
                resource_id=body.resource_id,
            )
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/keys/{key_id}/settle",
        summary="Debit a held request's measured usage and sign its report",
    )
    def settle(
        key_id: str,
        body: SettleRequest,
        service: AuthorityRouteService = Depends(get_service),
    ):
        if (refused := _unscoped(body)) is not None:
            return refused
        try:
            return service.settle(
                key_id,
                request_id=body.request_id,
                usage=body.usage,
                service=body.service,
                resource_id=body.resource_id,
            )
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.get(
        "/usage-reports",
        response_model=UsageReportsResponse,
        summary="The signed usage reports after a position, a page at a time",
    )
    def list_usage_reports(
        request: Request,
        after: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=1000),
        service: AuthorityRouteService = Depends(get_service),
    ) -> UsageReportsResponse:
        """The storefront's read acknowledges the reports up to ``after``; an
        operator, whom authentication admits on every route, reads them
        acknowledging none, so the caller's admitted role is passed on."""
        admitted: Admitted = getattr(request.state, ADMITTED_KEY)
        return UsageReportsResponse(
            **service.list_usage_reports(reader=admitted.request.role, after=after, limit=limit)
        )

    @router.post(
        "/keys/consume-batch",
        response_model=ConsumeBatchResponse,
        summary="Apply a flush of consume items, each refused on a metered key",
    )
    def consume_batch(
        body: ConsumeBatchRequest,
        service: AuthorityRouteService = Depends(get_service),
    ) -> ConsumeBatchResponse:
        """Items are independent; per-item outcomes return in order with
        a 200 overall (a failed item is not an HTTP failure)."""
        scoped = [_unscoped(item) is None for item in body.items]
        applied = iter(service.consume_batch(
            [item.model_dump() for item, ok in zip(body.items, scoped) if ok]
        )["results"])
        return ConsumeBatchResponse(results=[
            next(applied) if ok else {"ok": False, "reason": SCOPE_REQUIRED, "balance": 0}
            for ok in scoped
        ])

    @router.post(
        "/keys/{key_id}/verify",
        summary="Verify a presented bearer secret",
    )
    def verify(
        key_id: str,
        body: VerifyRequest,
        service: AuthorityRouteService = Depends(get_service),
    ):
        """POST (not GET) so the secret rides the body, never a URL."""
        if (refused := _unscoped(body)) is not None:
            return refused
        return service.verify(
            key_id, secret=body.secret, service=body.service, resource_id=body.resource_id
        )

    @router.get(
        "/keys",
        response_model=KeyListResponse,
        summary="List keys (no secrets)",
    )
    def list_keys(
        status: str | None = Query(default=None),
        owner_id: str | None = Query(default=None),
        service: AuthorityRouteService = Depends(get_service),
    ) -> KeyListResponse:
        return KeyListResponse(**service.list_keys(status=status, owner_id=owner_id))

    @router.get(
        "/owners/{owner}/keys",
        response_model=OwnerKeysResponse,
        summary="Every key an owner holds, with its balance, scope, route and recent usage",
    )
    def list_owner_keys(
        owner: str,
        service: AuthorityRouteService = Depends(get_service),
    ) -> OwnerKeysResponse:
        """``owner`` is the principal as the identity profile writes it,
        ``<scheme>:<identifier>``; any other is refused 400."""
        try:
            return OwnerKeysResponse(**service.list_owner_keys(owner))
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.get(
        "/keys/{key_id}",
        summary="Key detail — status, ownership claim, balance",
    )
    def get_key(
        key_id: str,
        service: AuthorityRouteService = Depends(get_service),
    ) -> dict:
        """The negotiation guards' key→owner lookup rides this endpoint."""
        try:
            return service.get_key(key_id)
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/keys/{key_id}/revoke",
        summary="Revoke a key (idempotent)",
    )
    def revoke(
        key_id: str,
        service: AuthorityRouteService = Depends(get_service),
    ) -> dict:
        try:
            return service.revoke(key_id)
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/keys/{key_id}/adjust",
        summary="Operator credit adjustment (recorded as a grant)",
    )
    def adjust(
        key_id: str,
        body: AdjustRequest,
        service: AuthorityRouteService = Depends(get_service),
    ) -> dict:
        try:
            return service.adjust(key_id, delta=body.delta, reason=body.reason)
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.post(
        "/grants/{fulfillment_id}/cancel",
        response_model=GrantCancellation,
        summary="Cancel a grant's unused allowance, once",
    )
    def cancel_grant(
        fulfillment_id: str,
        body: GrantCancelRequest,
        service: AuthorityRouteService = Depends(get_service),
    ) -> GrantCancellation:
        try:
            return GrantCancellation(
                **service.cancel_grant(fulfillment_id, reason=body.reason, reference=body.reference)
            )
        except RouteRefusal as refusal:
            return _refused(refusal)

    @router.get(
        "/keys/{key_id}/grants",
        response_model=GrantListResponse,
        summary="Credit grants for a key",
    )
    def list_grants(
        key_id: str,
        service: AuthorityRouteService = Depends(get_service),
    ) -> GrantListResponse:
        return GrantListResponse(**service.list_grants(key_id))

    @router.get(
        "/keys/{key_id}/usage",
        response_model=UsageListResponse,
        summary="Consumption log for a key (paged by event id)",
    )
    def list_usage(
        key_id: str,
        after_id: int = Query(default=0, ge=0),
        limit: int = Query(default=500, ge=1, le=5000),
        service: AuthorityRouteService = Depends(get_service),
    ) -> UsageListResponse:
        return UsageListResponse(**service.list_usage(key_id, after_id=after_id, limit=limit))

    return router
