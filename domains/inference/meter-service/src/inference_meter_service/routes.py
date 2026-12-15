"""The routes a meter serves: its configured routes as the authority registers them.

The authority holds each route's served facts — the model name a key is
scoped to, its context and completion limits — and whether it is enabled; the
meter's configuration holds where its model server is. A request names a
model, so the table is keyed by served model name, and holds only the enabled
routes the meter is configured for.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from arkhai_api_contracts.models import Route
from arkhai_inference.routes import InferenceRouteResource
from pydantic import ValidationError

from inference_meter_service.config import RouteSettings

logger = logging.getLogger(__name__)


class RoutesRefused(ValueError):
    """The authority's routes and the configuration cannot both be served; the message names why."""


@dataclass(frozen=True)
class ServedRoute:
    """One route the meter admits requests to, with what its gate, bound and forward need."""

    route_id: str
    served_model_name: str
    context_length: int
    max_completion_tokens: int | None
    upstream_base_url: str
    upstream_credential: str | None
    continuous_usage: bool


def route_table(
    registered: Iterable[Route],
    configured: Iterable[RouteSettings],
    credentials: Mapping[str, str],
    *,
    serving: Mapping[str, ServedRoute] | None = None,
) -> dict[str, ServedRoute]:
    """The enabled configured routes by served model name.

    A configured route the authority does not register, or registers with a
    resource that is not an inference route, is not served. ``credentials``
    holds each route's upstream credential by route identity, where it has one.

    Two configured routes registered under one served model name clash, enabled
    or not, since a request naming it could reach either. ``serving`` is the
    table a running meter serves, none before its first. Without one a clash is
    refused. With one, the name stays with the route serving it while that
    route is enabled and is otherwise not served, so a clash neither stops the
    keys sold on that route nor holds back another route's change.
    """
    by_id = {route.route_id: route for route in registered}
    claims: dict[str, list[tuple[RouteSettings, Route, InferenceRouteResource]]] = {}
    for settings in configured:
        route = by_id.get(settings.route_id)
        if route is None:
            continue
        try:
            resource = InferenceRouteResource.model_validate(route.resource)
        except ValidationError:
            continue
        claims.setdefault(resource.served_model_name, []).append((settings, route, resource))
    served: dict[str, ServedRoute] = {}
    for name, claimants in claims.items():
        if len(claimants) > 1:
            clash = (
                f"routes {' and '.join(settings.route_id for settings, _, _ in claimants)} both serve {name}; "
                "a meter serves a model by one route"
            )
            if serving is None:
                raise RoutesRefused(clash)
            holder = serving[name].route_id if name in serving else None
            logger.error("%s: %s", clash, f"it stays with {holder} while enabled" if holder else "it is not served")
            claimants = [claimant for claimant in claimants if claimant[0].route_id == holder]
        for settings, route, resource in claimants:
            if route.enabled:
                served[name] = ServedRoute(
                    route_id=settings.route_id,
                    served_model_name=name,
                    context_length=resource.context_length,
                    max_completion_tokens=resource.max_completion_tokens,
                    upstream_base_url=settings.upstream_base_url,
                    upstream_credential=credentials.get(settings.route_id),
                    continuous_usage=settings.continuous_usage,
                )
    return served
