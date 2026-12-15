"""The api family's storefront routes that its selling and buying sides share.

Each route's method, path, signed operation, and the caller role it admits are
declared once here: a storefront binds the route at its path and admits it
under its operation, and a buyer signs its request from the same declaration.
The selling library's admission row for each operation states the roles it
admits, and its tests hold that row to the declaration's role. These are
storefront routes, never the authority's: no declaration here is one of
``AUTHORITY_ROUTES``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Role = Literal["buyer"]


@dataclass(frozen=True)
class StorefrontRoute:
    method: str
    path: str
    operation: str
    role: Role


#: A buyer reads the keys the domain's authority holds for its own principal,
#: answered as ``OwnerKeysResponse``. The signer is the owner, so the route acts
#: on no other object and its request binds no resource.
BUYER_KEYS_LIST = StorefrontRoute("GET", "/api/v1/keys", "buyer_keys_list", "buyer")

#: A key's owner reads the usage reports its storefront's commercial ledger
#: holds, answered as ``KeyUsageReportsResponse``; ``key_id`` is the resource
#: the request binds. Only a storefront whose domain meters usage serves it.
BUYER_USAGE_REPORTS_LIST = StorefrontRoute(
    "GET", "/api/v1/keys/{key_id}/usage-reports", "buyer_usage_reports_list", "buyer"
)

#: The refusals both buyer reads share, each the ``error`` of its body: no readable
#: answer from the key authority (``503``), and the authority refusing the
#: storefront's own read (``502``). A buyer tells a passing outage from a
#: refusal only its seller can resolve by them.
KEY_AUTHORITY_UNAVAILABLE = "key_authority_unavailable"
KEY_AUTHORITY_REFUSED = "key_authority_refused"

STOREFRONT_ROUTES: tuple[StorefrontRoute, ...] = (BUYER_KEYS_LIST, BUYER_USAGE_REPORTS_LIST)

__all__ = [
    "BUYER_KEYS_LIST",
    "BUYER_USAGE_REPORTS_LIST",
    "KEY_AUTHORITY_REFUSED",
    "KEY_AUTHORITY_UNAVAILABLE",
    "STOREFRONT_ROUTES",
    "Role",
    "StorefrontRoute",
]
