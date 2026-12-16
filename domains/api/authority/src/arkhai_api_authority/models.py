"""The authority's persistence for keys, immutable grants, and consumption.

Bearer secrets are hashed on key rows. Issuance grants snapshot every
mutation-relevant public input under a unique fulfillment identity and digest;
operator adjustments remain distinguishable by a null fulfillment identity. A
grant issued with accepted terms has one ``grant_terms`` row beside it, so the
grant table's columns stay those every authority image checks. A route's
address is an endpoint record keyed by the route, which is the site ledger's
resource; the ledger holds everything else a route states. A grant issued
over a route has one ``grant_addresses`` row: the address its result carried,
which a repeat returns whatever the route's has become. A cancelled grant has
one ``grant_cancellations`` row: what was taken from its key, and why.

A metering domain's admission keeps two more tables. ``usage_holds`` keeps
the open usage holds alone: a settle deletes the usage hold it closes, and a
lapsed one is deleted when its key is next reserved or settled. ``usage_reports`` keeps
each settled request's signed report under a dense position, and
``usage_report_reads`` the position its reader has read through, so the retention
prunes no report still owed to it. ``settled_requests`` keeps every settled
request's identity, which outlives its pruned report, so a request is settled
once whatever it debited.

Every balance, quantity, consumed amount and pinned charge is stored as
decimal-digit text and read as a Python integer, exact at any magnitude the
family carries: an SQLite ``INTEGER`` holds at most 2^63 - 1, and the
arithmetic over these values is done in Python under the authority's lock,
never in SQL.
"""

from __future__ import annotations

import injected_time
from typing import Any

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()

# Every time here is stamped by the application from the process's time source
# (``injected_time.now_datetime``), never by the database's clock.
_utcnow = injected_time.now_datetime


class ExactInteger(TypeDecorator[int]):
    """An integer stored as its decimal text: an adjustment's grant row is negative."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("an exact integer column stores an integer")
        return str(value)

    def process_result_value(self, value: Any, dialect: Any) -> int | None:
        return None if value is None else int(value)


class ApiKey(Base):
    __tablename__ = "api_keys"

    key_id = Column(String, primary_key=True)
    secret_hash = Column(String, nullable=False)
    owner_scheme = Column(String, nullable=True)  # "eip191" | "ed25519" | None
    owner_id = Column(String, nullable=True)
    status = Column(String, nullable=False, default="active")  # active | revoked
    balance = Column(ExactInteger, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=_utcnow,
        onupdate=_utcnow,
    )


class CreditGrant(Base):
    __tablename__ = "credit_grants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key_id = Column(String, ForeignKey("api_keys.key_id"), nullable=False, index=True)
    fulfillment_id = Column(String, nullable=True, unique=True)
    negotiation_id = Column(String, nullable=True, unique=True)
    service = Column(String, nullable=True)
    resource_id = Column(String, nullable=True)
    key_mode = Column(String, nullable=True)
    key_target_id = Column(String, nullable=True)
    owner_scheme = Column(String, nullable=True)
    owner_id = Column(String, nullable=True)
    request_digest = Column(String, nullable=True)
    capacity_reservation_id = Column(String, nullable=True)
    result_balance = Column(ExactInteger, nullable=True)
    quantity = Column(ExactInteger, nullable=False)
    reason = Column(
        String, nullable=False, default="issuance"
    )  # issuance | admin_adjustment
    granted_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class GrantTerms(Base):
    """The accepted terms a grant was issued under; a key pins its first grant's row.

    ``request_charge`` is null for a grant pinning terms and no per-request
    charge: on an authority composing metering its key is debited at settle,
    priced over the terms; on one that meters nothing it is charged the amount
    each consume sends, as an unpinned key is.
    """

    __tablename__ = "grant_terms"

    grant_id = Column(Integer, ForeignKey("credit_grants.id"), primary_key=True)
    accepted_terms = Column(Text, nullable=False)
    terms_digest = Column(String, nullable=False)
    request_charge = Column(ExactInteger, nullable=True)


class ConsumptionEvent(Base):
    __tablename__ = "consumption_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    key_id = Column(String, ForeignKey("api_keys.key_id"), nullable=False, index=True)
    amount = Column(ExactInteger, nullable=False)
    idempotency_key = Column(String, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    __table_args__ = (
        UniqueConstraint("key_id", "idempotency_key", name="uq_consumption_idem"),
    )


class UsageHold(Base):
    """A usage hold: an amount a key holds for one request until it settles or the usage hold lapses.

    The bound is the canonical JSON the request was reserved with, so a repeat
    under the same identity is recognised by its bound and scope; the deadline
    is Unix seconds on the authority's clock.
    """

    __tablename__ = "usage_holds"

    key_id = Column(String, ForeignKey("api_keys.key_id"), primary_key=True)
    request_id = Column(String, primary_key=True)
    service = Column(String, nullable=True)
    resource_id = Column(String, nullable=True)
    bound = Column(Text, nullable=False)
    amount = Column(ExactInteger, nullable=False)
    deadline_unix = Column(Integer, nullable=False)


class UsageReport(Base):
    """One settled request: its usage, derived charge and debit, and its signed evidence.

    A key's request is settled once, so ``(key_id, request_id)`` is unique; a
    repeat is recognised by its usage and scope and answered from this row.
    """

    __tablename__ = "usage_reports"

    position = Column(Integer, primary_key=True, autoincrement=False)
    key_id = Column(String, ForeignKey("api_keys.key_id"), nullable=False)
    request_id = Column(String, nullable=False)
    service = Column(String, nullable=True)
    resource_id = Column(String, nullable=True)
    usage = Column(Text, nullable=False)
    charge = Column(ExactInteger, nullable=False)
    debited = Column(ExactInteger, nullable=False)
    evidence = Column(Text, nullable=False)
    recorded_at_unix = Column(Integer, nullable=False)

    __table_args__ = (
        UniqueConstraint("key_id", "request_id", name="uq_usage_report_request"),
    )


class SettledRequest(Base):
    """A request a settle has closed, kept after the retention prunes its report.

    Written in the settle's transaction whatever it debited, so a request
    whose report is gone is still recognised as settled, a zero debit's
    included.
    """

    __tablename__ = "settled_requests"

    key_id = Column(String, ForeignKey("api_keys.key_id"), primary_key=True)
    request_id = Column(String, primary_key=True)


class UsageReportRead(Base):
    """The position the storefront has read the usage reports through.

    The ``seller``'s read after a position acknowledges every report up to it,
    and the operator's acknowledges none, so a report past its retention is
    pruned only once the storefront has read it. The authority serves its
    reports to one storefront, its ``seller``, so one row is kept, under that
    role's name.
    """

    __tablename__ = "usage_report_reads"

    reader = Column(String, primary_key=True)
    read_through = Column(Integer, nullable=False)


class GrantAddress(Base):
    """The address an issuance returned with its grant."""

    __tablename__ = "grant_addresses"

    grant_id = Column(Integer, ForeignKey("credit_grants.id"), primary_key=True)
    base_url = Column(String, nullable=False)


class GrantCancellationRecord(Base):
    """The one cancellation of a grant's unused allowance.

    ``cancelled`` is what the key's balance was lowered by, zero where the
    grant was already spent. A row leaves its grant
    out of the key's lots, which ``KeysService.cancel_grant`` defines.
    """

    __tablename__ = "grant_cancellations"

    grant_id = Column(Integer, ForeignKey("credit_grants.id"), primary_key=True)
    reason = Column(String, nullable=False)
    reference = Column(String, nullable=False)
    cancelled = Column(ExactInteger, nullable=False)
    cancelled_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class RouteEndpointRecord(Base):
    """The address buyers call for one route; a declaration with no row is no route."""

    __tablename__ = "route_endpoints"

    route_id = Column(String, primary_key=True)
    base_url = Column(String, nullable=False)


class DefinitionDocumentImport(Base):
    """The digest of the document last applied at startup, per document kind."""

    __tablename__ = "definition_document_imports"

    document_kind = Column(String, primary_key=True)
    digest = Column(String, nullable=False)
