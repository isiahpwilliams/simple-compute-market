"""The authority's signed routes as plain data.

Each declaration is what request authentication and the typed client both
read: ``method``, ``path`` (a regular expression the whole path must match),
``operation``, ``roles``, the resource the signature covers, named by
``path_resource`` or ``body_resource``, and ``exact_retry``, how an exact retry
of a request the authority has seen is resolved. Adjust applies a relative
delta its domain cannot recognise as applied, so it is ``recorded``. Consume
and consume-batch carry a required idempotency key, a recorded key answered as
a duplicate before the key's status; issuance is keyed by its fulfillment and
request digest, a re-run superseding an unused key's secret rather than
recording it; reserve and settle are keyed by their request identity on the
key, a repeat answered from the hold or the report it recorded; a grant's
cancellation is keyed by the grant, a repeat answered from the cancellation it
recorded; revoke only moves forward, as the time-set does; the rest are reads. Each of those is
``rerun``. Registering a route, alone or by a
route-definitions document, replaces the route whole, so a repeat after a
later registration would restore the earlier one; both are ``recorded``.

Two caller roles: ``seller`` is the storefront, which issues against settled
deals, cancels what a reversed deal left unspent, administers keys and reads the
usage reports; ``service`` is the gated
application, or whatever admits its requests for it, which only spends and
checks, so a compromised one cannot mint grants or revoke keys.
Request authentication admits ``admin``, the operator, on every route whatever
its declaration names, so the status and time-setting routes, a route's
registration and the routes' export, which name no role, admit the operator
alone.
"""

from __future__ import annotations

from market_identity import ExactRetry

from arkhai_api_contracts import operations

SELLER_ROLE = "seller"
SERVICE_ROLE = "service"

ADMIN_ROLE = "admin"

_SELLER = (SELLER_ROLE,)
_GATED = (SERVICE_ROLE,)
_SELLER_OR_GATED = (SELLER_ROLE, SERVICE_ROLE)
_ADMIN_ONLY: tuple[str, ...] = ()

_RERUN = ExactRetry.RERUN
_RECORDED = ExactRetry.RECORDED

AUTHORITY_ROUTES: tuple[dict, ...] = (
    {
        "method": "POST",
        "path": r"/api/v1/issuance",
        "operation": operations.ISSUE,
        "roles": _SELLER,
        "body_resource": "fulfillment_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/issuance/(?P<fulfillment_id>[^/]+)",
        "operation": operations.ISSUANCE_GET,
        "roles": _SELLER,
        "path_resource": "fulfillment_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/consume-batch",
        "operation": operations.KEY_CONSUME_BATCH,
        "roles": _GATED,
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/consume",
        "operation": operations.KEY_CONSUME,
        "roles": _GATED,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/verify",
        "operation": operations.KEY_VERIFY,
        "roles": _SELLER_OR_GATED,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    # A metered domain's admission: a request's bound held before it is
    # served, and its measured usage settled after.
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/reserve",
        "operation": operations.KEY_RESERVE,
        "roles": _GATED,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/settle",
        "operation": operations.KEY_SETTLE,
        "roles": _GATED,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/usage-reports",
        "operation": operations.USAGE_REPORTS_LIST,
        "roles": _SELLER,
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/revoke",
        "operation": operations.KEY_REVOKE,
        "roles": _SELLER,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/adjust",
        "operation": operations.KEY_ADJUST,
        "roles": _SELLER,
        "path_resource": "key_id",
        "exact_retry": _RECORDED,
    },
    {
        "method": "POST",
        "path": r"/api/v1/grants/(?P<fulfillment_id>[^/]+)/cancel",
        "operation": operations.GRANT_CANCEL,
        "roles": _SELLER,
        "path_resource": "fulfillment_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/grants",
        "operation": operations.KEY_GRANTS_LIST,
        "roles": _SELLER,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)/usage",
        "operation": operations.KEY_USAGE_LIST,
        "roles": _SELLER,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/keys",
        "operation": operations.KEYS_LIST,
        "roles": _SELLER,
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/keys/(?P<key_id>[^/]+)",
        "operation": operations.KEY_GET,
        "roles": _SELLER,
        "path_resource": "key_id",
        "exact_retry": _RERUN,
    },
    # The owner is one segment, ``<scheme>:<identifier>``, so the signed
    # resource is the whole principal: a request signs its resource and never
    # its path, and two segments would sign the identifier alone.
    {
        "method": "GET",
        "path": r"/api/v1/owners/(?P<owner>[^/]+)/keys",
        "operation": operations.OWNER_KEYS_LIST,
        "roles": _SELLER,
        "path_resource": "owner",
        "exact_retry": _RERUN,
    },
    {
        "method": "POST",
        "path": r"/api/v1/routes/definitions/import",
        "operation": operations.ROUTE_DEFINITIONS_IMPORT,
        "roles": _ADMIN_ONLY,
        "exact_retry": _RECORDED,
    },
    {
        "method": "GET",
        "path": r"/api/v1/routes/definitions/export",
        "operation": operations.ROUTE_DEFINITIONS_EXPORT,
        "roles": _ADMIN_ONLY,
        "exact_retry": _RERUN,
    },
    {
        "method": "PUT",
        "path": r"/api/v1/routes/(?P<route_id>[^/]+)",
        "operation": operations.ROUTE_PUT,
        "roles": _ADMIN_ONLY,
        "path_resource": "route_id",
        "exact_retry": _RECORDED,
    },
    {
        "method": "GET",
        "path": r"/api/v1/routes",
        "operation": operations.ROUTES_LIST,
        "roles": _SELLER_OR_GATED,
        "exact_retry": _RERUN,
    },
    {
        "method": "GET",
        "path": r"/api/v1/system/status",
        "operation": operations.SYSTEM_STATUS,
        "roles": _ADMIN_ONLY,
        "exact_retry": _RERUN,
    },
    # Mounted only under injected time; a wall-time authority serves no such
    # route. Its requests alone are verified without their timestamp's freshness.
    {
        "method": "POST",
        "path": r"/api/v1/system/time",
        "operation": operations.SYSTEM_TIME,
        "roles": _ADMIN_ONLY,
        "exact_retry": _RERUN,
    },
)


def route(operation: str) -> dict:
    """The declaration of one authority route, by its signed operation."""

    for declaration in AUTHORITY_ROUTES:
        if declaration["operation"] == operation:
            return declaration
    raise KeyError(operation)
