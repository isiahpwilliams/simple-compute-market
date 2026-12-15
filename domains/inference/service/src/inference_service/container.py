"""Composition root: ``init()`` runs once in the FastAPI lifespan; routers and the admission core read the singletons per request."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from arkhai_api_authority import (
    AuthorityRouteService,
    KeysService,
    Metering,
    ProviderRouteService,
    RouteLedger,
    RouteRegistry,
    SystemRouteService,
    create_db_engine,
    create_session_factory,
    initialize,
    replay_store,
    require_migrated,
)
from arkhai_inference.usage import price_bound, price_usage, signed_usage_report
from market_identity import Signer
from market_resource_pools import ResourcePoolFacts
from market_site.ledger import CapacityLedgerService
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from inference_service.config import MeteringSettings, authority_config, settings
from inference_service.identity import require_signer
from inference_service.migrate import CHAIN

if TYPE_CHECKING:
    from request_replay import ReplayStore

resolved_session_factory: "sessionmaker[Session] | None" = None
resolved_capacity_ledger_service: "CapacityLedgerService | None" = None
resolved_keys_service: "KeysService | None" = None
resolved_route_service: "AuthorityRouteService | None" = None
resolved_system_service: "SystemRouteService | None" = None
resolved_route_registry: "RouteRegistry | None" = None
resolved_provider_route_service: "ProviderRouteService | None" = None
resolved_replay_store: "ReplayStore | None" = None


def initialise_database(engine: Engine) -> None:
    """Refuse a database ``inference-service-migrate`` has not migrated, then seed and check the profile's pool."""
    require_migrated(engine, CHAIN)
    initialize(engine, authority_config.profile)


@dataclass(frozen=True)
class InferenceUsage:
    """The inference domain's usage contribution, its reports signed by the signer it is built with.

    A bound and a usage are token and image-unit counts, priced over the
    price a key's grant pinned; the report is the domain's signed usage
    evidence, whose issuer is that signer's principal.
    """

    signer: Signer

    def price_bound(self, bound: Mapping[str, Any], accepted_terms: Mapping[str, Any]) -> int:
        return price_bound(bound, accepted_terms)

    def price_usage(
        self,
        usage: Mapping[str, Any],
        accepted_terms: Mapping[str, Any],
        *,
        model_id: str,
        key_id: str,
        request_id: str,
    ) -> int:
        return price_usage(usage, accepted_terms, model_id=model_id, key_id=key_id, request_id=request_id)

    def signed_report(
        self,
        usage: Mapping[str, Any],
        accepted_terms: Mapping[str, Any],
        *,
        model_id: str,
        key_id: str,
        request_id: str,
        debited: int,
        grant_id: str,
        fulfillment_id: str,
        recorded_at_unix: int,
    ) -> str:
        return signed_usage_report(
            usage,
            accepted_terms,
            model_id=model_id,
            key_id=key_id,
            request_id=request_id,
            debited=debited,
            grant_id=grant_id,
            fulfillment_id=fulfillment_id,
            recorded_at_unix=recorded_at_unix,
            signer=self.signer,
        )


def build_metering(signer: Signer, configured: MeteringSettings) -> Metering:
    """The authority's metering: the inference contribution, signing with ``signer``, under ``configured``."""
    return Metering(
        usage=InferenceUsage(signer),
        hold_seconds=configured.hold_seconds,
        report_retention_days=configured.report_retention_days,
    )


def build_capacity_ledger(
    session_factory: "sessionmaker[Session]",
) -> CapacityLedgerService:
    """The site ledger over the service's database, which declares no resource a route is registered under.

    Its pool reader is the pool authority's, over the ``resource_pools`` table
    the service seeds, with no host requirement: a quota is delivered through
    no host, so no pool needs one and admission is host-agnostic. Its provider
    declares no default delivery deadline, and a quota commit names no lease
    end, so the ledger records no activation deadline on one. No eligibility
    invariant either, since quota resources carry no host. A quota is
    counted in credits, held only in the ledger's exact dimension maps
    (``arkhai_api_authority.route_ledger``).
    """
    return RouteLedger(
        session_factory=session_factory,
        pool_facts=ResourcePoolFacts(),
    )


def init() -> None:
    """Build the engine, check and initialise the database, wire the services, and apply the route-definitions document."""
    global resolved_session_factory
    global resolved_capacity_ledger_service
    global resolved_keys_service
    global resolved_route_service
    global resolved_system_service
    global resolved_route_registry
    global resolved_provider_route_service
    global resolved_replay_store

    engine = create_db_engine(authority_config.database_url, settings.is_sqlite)
    initialise_database(engine)
    resolved_session_factory = create_session_factory(engine)
    resolved_replay_store = replay_store(engine)
    resolved_capacity_ledger_service = build_capacity_ledger(resolved_session_factory)
    # Composing metering makes settle the only debit of an inference key: the
    # authority refuses every consume on one.
    resolved_keys_service = KeysService(
        session_factory=resolved_session_factory,
        capacity_ledger=resolved_capacity_ledger_service,
        config=replace(authority_config, metering=build_metering(require_signer(), settings.metering)),
    )
    resolved_route_service = AuthorityRouteService(resolved_keys_service)
    resolved_system_service = SystemRouteService(authority_config.distribution, resolved_keys_service)
    resolved_route_registry = RouteRegistry(
        session_factory=resolved_session_factory,
        capacity_ledger=resolved_capacity_ledger_service,
        config=authority_config,
    )
    resolved_provider_route_service = ProviderRouteService(resolved_route_registry)
    # The last step of initialisation, so the service serves nothing, health
    # included, before the mounted document is applied; a refused one stops the start.
    resolved_route_registry.apply_definitions_document(settings.resolved_route_definitions_path)
