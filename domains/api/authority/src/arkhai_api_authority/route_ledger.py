"""The site ledger an authority hosts, whose capacity declaration leaves a route's alone.

The site's capacity resource declaration replaces a declaration whole: its
attributes, its enablement and its pool. A route's declaration carries the
route's served facts, and one enabled route per service identity is judged
when a route is registered, so a declaration written any other way would
change a route unjudged. This ledger guards `register_resource`, the one
method the site's capacity route writes through: it refuses, as a conflict, a
resource that has an endpoint record, and declares any other as the site does,
but for the legacy scalar below.
The ledger's in-session writers are not guarded. The route registry writes a
route's declaration through them, and a service root serves no other caller of
them, so the guard covers every declaration write a root serves.

Credits are held only in the ledger's dimension maps, which carry any
magnitude exactly. The ledger's scalar mirrors, a bucket's ``total_units`` and
a reservation's ``units``, are ``INTEGER`` columns, so this ledger mirrors a
dimension no route declares and no claim names: a route's bucket carries no
``total_units``, a purchase's reservation no mirrored units, and a snapshot row
no ``available_units``; credits are read from ``capacity``, ``dimensions`` and
``available`` under the vocabulary's credit dimension. The legacy scalar
``total_units`` a declaration through `register_resource` may name counts
credits: alone it declares that many, and beside a ``capacity`` it must agree
with the credits that ``capacity`` names.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from arkhai_api.purchase import CREDIT_DIMENSION
from market_site.ledger import CapacityConflictError, CapacityLedgerService
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority.keys_service import MUTATION_LOCK
from arkhai_api_authority.models import RouteEndpointRecord


#: The dimension the ledger's scalar mirrors follow, which no route declares.
UNDECLARED_MIRROR_DIMENSION = "unmirrored"


def _credits_declared(capacity: Mapping[str, Any] | None, total_units: int) -> Mapping[str, Any]:
    """The capacity a declaration naming the legacy scalar declares."""
    if not capacity:
        return {CREDIT_DIMENSION: total_units}
    declared = capacity.get(CREDIT_DIMENSION)
    if declared is not None and Decimal(str(declared)) != total_units:
        raise ValueError(
            f"capacity[{CREDIT_DIMENSION!r}]={declared} disagrees with "
            f"total_units={total_units}; pass one consistent value"
        )
    return capacity


class RouteLedger(CapacityLedgerService):
    """A capacity ledger that declares no resource a route is registered under, and mirrors no credits."""

    def __init__(self, session_factory: sessionmaker[Session], **composition: Any) -> None:
        super().__init__(
            session_factory, mirror_dimension=UNDECLARED_MIRROR_DIMENSION, **composition
        )
        self._route_sessions = session_factory
        self._route_lock = MUTATION_LOCK

    def register_resource(self, *, resource_id: str, **declaration: Any) -> dict[str, Any]:
        # The lock a registration holds, taken before the ledger's
        # serialization as a registration takes them, so a route registered
        # meanwhile is seen and none is registered between the check and the write.
        with self._route_lock, self.serialized():
            with self._route_sessions() as db:
                is_route = db.get(RouteEndpointRecord, resource_id) is not None
            if is_route:
                raise CapacityConflictError(
                    f"resource {resource_id!r} is a route, and a route's declaration is "
                    "written only by registering the route"
                )
            total_units = declaration.pop("total_units", None)
            if total_units is not None:
                declaration["capacity"] = _credits_declared(declaration.get("capacity"), int(total_units))
            return super().register_resource(resource_id=resource_id, **declaration)
