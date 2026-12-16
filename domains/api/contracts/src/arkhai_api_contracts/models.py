"""The authority's wire models; each class docstring enters the served OpenAPI document."""

from __future__ import annotations

from functools import cache
import unicodedata
from typing import Annotated, Any, ClassVar, Literal
from urllib.parse import urlsplit

from market_identity import Identity
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StrictBool,
    StringConstraints,
    create_model,
    field_validator,
    model_serializer,
)

from arkhai_api.amounts import Amount, PositiveAmount, SignedAmount, read_amount
from arkhai_api.issuance import (
    ACCEPTED_TERMS_FIELDS,
    ADDRESS_FIELDS,
    DIGEST_PATTERN,
    RESULT_SCHEMA_PATTERN,
    RequestCharge,
    IssuanceRequest,
    IssuanceResult,
    KeyDisposition,
    issuance_request_model,
    issuance_result_model,
    omit_unset,
)
from arkhai_api.labels import IssuanceLabel

__all__ = [
    "AdjustRequest",
    "ConsumeBatchItem",
    "ConsumeBatchRequest",
    "ConsumeBatchResponse",
    "ConsumeOutcome",
    "ConsumeRefusal",
    "ConsumeRequest",
    "GrantCancelRequest",
    "GrantCancellation",
    "GrantListResponse",
    "IssuanceLabel",
    "IssuanceRequest",
    "IssuanceResponse",
    "IssuanceResult",
    "KeyDisposition",
    "KeyListResponse",
    "KeyRoute",
    "KeyUsageReport",
    "KeyUsageReportsResponse",
    "KeyScope",
    "KeyUsage",
    "KeyLedger",
    "OwnerKey",
    "OwnerKeysResponse",
    "ReserveOutcome",
    "ReserveRefusal",
    "ReserveRequest",
    "Route",
    "RouteCapacity",
    "RouteDefinitionProblem",
    "RouteDefinitionsDiff",
    "RouteDefinitionsExportResponse",
    "RouteDefinitionsImportRequest",
    "RouteDefinitionsImportResponse",
    "RouteDocument",
    "RouteEndpoint",
    "RouteListResponse",
    "RouteResource",
    "ServiceIdentity",
    "SettleOutcome",
    "SettleRequest",
    "UsageListResponse",
    "UsageReport",
    "UsageReportsResponse",
    "VerifyRequest",
    "VerifyResponse",
    "issuance_request_model",
    "issuance_response_model",
    "issuance_result_model",
    "read_amount",
]


class IssuanceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema: str = Field(pattern=RESULT_SCHEMA_PATTERN)
    fulfillment_id: str
    grant_id: str
    negotiation_id: str
    owner: Identity
    service: str
    resource_id: str
    quantity: PositiveAmount
    key_mode: Literal["new", "existing"]
    key_id: str
    balance: Amount
    request_digest: str
    committed_at_unix: int
    capacity_reservation_id: str | None = None
    already_issued: bool = False
    secret: str | None = Field(default=None, repr=False)
    base_url: str | None = None

    # Unannotated: a return annotation would replace the published serialisation schema.
    @model_serializer(mode="wrap")
    def _omit_unset_address(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ADDRESS_FIELDS)


@cache
def issuance_response_model(label: IssuanceLabel) -> type[IssuanceResponse]:
    schema = label.issuance_result_schema
    addressed = label.addressed_issuance_result_schema
    return create_model(
        "IssuanceResponse",
        __base__=IssuanceResponse,
        schema=(Literal[schema, addressed], schema),  # type: ignore[valid-type]
    )


# A caller's expected key scope, sent with verify, consume, and each batched
# consume; a request that names neither is the unscoped request and is
# answered as one.
_SCOPE_FIELDS = ("service", "resource_id")


class ConsumeRequest(BaseModel):
    """One consumption. Its idempotency key is required: the service recognises
    a repeat of the consumption by it and charges it once."""

    amount: PositiveAmount
    idempotency_key: str = Field(min_length=1, max_length=255)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    # Unannotated: a return annotation would replace the published serialisation schema.
    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class ConsumeBatchItem(BaseModel):
    key_id: str = Field(min_length=1)
    amount: PositiveAmount
    idempotency_key: str = Field(min_length=1, max_length=255)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class ConsumeBatchRequest(BaseModel):
    items: list[ConsumeBatchItem]


class ConsumeBatchResponse(BaseModel):
    results: list[dict[str, Any]]


class ConsumeOutcome(BaseModel):
    """One consumption's outcome: an accepted charge, a duplicate of one, or a refusal's reason."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    balance: Amount
    consumed: Amount = 0
    duplicate: bool = False
    reason: str | None = None


class ConsumeRefusal(BaseModel):
    """The body of a refused consume.

    ``error`` is one of `CONSUME_REFUSALS`, the refusals of a key or its
    credit; `CHARGE_MISMATCH`, an amount other than the key's pinned charge; or
    `METERED_KEY`, a key of a domain that meters its usage, which only settle
    debits.
    """

    model_config = ConfigDict(extra="forbid")

    error: str
    balance: Amount


class VerifyRequest(BaseModel):
    secret: str = Field(min_length=1)
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class VerifyResponse(BaseModel):
    """A key's verification; a pinned key's accepted terms, digest, and charge, omitted when unpinned."""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    status: str | None
    balance: Amount
    accepted_terms: dict[str, Any] | None = None
    terms_digest: str | None = Field(default=None, pattern=DIGEST_PATTERN)
    request_charge: RequestCharge | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_terms(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ACCEPTED_TERMS_FIELDS)


# A metered request's identity on its key, as the caller names it: a safe
# opaque reference, the family's form, which every domain's usage record can
# carry, so no identity is held that its settle could not record.
RequestId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")]


class ReserveRequest(BaseModel):
    """A hold on a key for one request, before it is served.

    ``bound`` is the most the request can consume, in the units its domain
    meters; the authority prices it over the key's pinned terms with that
    domain's derivation, so the family reads it as an opaque object.
    """

    request_id: RequestId
    bound: dict[str, Any]
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class ReserveOutcome(BaseModel):
    """A hold: the amount held, the key's balance, its free allowance after the hold, and the hold period.

    ``available`` is the balance less every live hold. ``hold_seconds`` is how
    long the hold stands from the authority's answer, a duration and never an
    instant, so a caller needs no clock agreement with the authority; a repeat
    of a held request answers what is left of its period.
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    held: Amount
    balance: Amount
    available: Amount
    hold_seconds: int = Field(ge=0)


class ReserveRefusal(BaseModel):
    """The body of a refused reserve.

    ``insufficient_credits`` carries ``available``, the free allowance, and
    ``required``, the amount the bound prices at, beside ``balance``.
    """

    model_config = ConfigDict(extra="forbid")

    error: str
    balance: Amount
    available: Amount | None = None
    required: Amount | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_allowance(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ("available", "required"))


class SettleRequest(BaseModel):
    """A held request's measured usage, in the units its domain meters, read as an opaque object."""

    request_id: RequestId
    usage: dict[str, Any]
    service: str | None = Field(default=None, min_length=1, max_length=255)
    resource_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_serializer(mode="wrap")
    def _omit_unset_scope(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), _SCOPE_FIELDS)


class SettleOutcome(BaseModel):
    """A settled request: its derived charge, the amount debited, the key's balance, and its report's position.

    ``debited`` is at most ``charge``, less where the key's allowance could not
    cover it. A repeat of a settled request answers what it recorded, with
    ``duplicate`` true and the key's balance now.
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    charge: Amount
    debited: Amount
    balance: Amount
    position: int = Field(ge=1)
    duplicate: bool = False


class UsageReport(BaseModel):
    """One usage report: its position and the domain's canonical signed usage evidence."""

    model_config = ConfigDict(extra="forbid", strict=True)

    position: int = Field(ge=1)
    evidence: str


class UsageReportsResponse(BaseModel):
    """The usage reports after a position, in order, and the position to read after next.

    Positions are dense, so one missing from a run was pruned by the
    authority's retention.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    reports: list[UsageReport]
    next: int = Field(ge=0)


class AdjustRequest(BaseModel):
    delta: SignedAmount
    reason: str | None = None


class GrantCancelRequest(BaseModel):
    """Why a grant's unused allowance is cancelled, and the record that says so.

    ``reference`` names the caller's evidence for the reason: for
    ``payment_reversed``, the payment authority's record of the reversal.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    reason: Literal["payment_reversed"]
    reference: str = Field(min_length=1)


class GrantCancellation(BaseModel):
    """What a grant's cancellation removed from its key, and the key's balance now.

    ``cancelled`` is the grant's unused allowance when it was cancelled. A
    grant is cancelled once, so a repeat answers the same ``cancelled``.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    key_id: str
    fulfillment_id: str
    cancelled: Amount
    balance: Amount


class KeyListResponse(BaseModel):
    keys: list[dict[str, Any]]
    total: int


class KeyScope(BaseModel):
    """The service and resource of the grant that created a key, which every top-up must match."""

    model_config = ConfigDict(extra="forbid", strict=True)

    service: str
    resource_id: str


class KeyRoute(BaseModel):
    """The route serving a key's resource now: its address, and whether its declaration is enabled.

    A withdrawn route keeps its address with ``enabled`` false, so a key whose
    route was withdrawn has nowhere to be served.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    base_url: str
    enabled: bool


class KeyUsage(BaseModel):
    """One consumption of a key: its amount and when it was recorded, in ISO 8601.

    A consumption's idempotency key is the gated application's, and is never answered.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    amount: Amount
    occurred_at: str


class KeyLedger(BaseModel):
    """What a metered key's purchases and reported usage come to in its storefront's commercial ledger.

    ``charged`` sums what the authority reported it debited, ``cancelled`` what
    it answered it cancelled of the key's reversed purchases, and ``remaining``
    is what the purchases leave after both, or zero where they leave less.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    purchased: Amount
    charged: Amount
    cancelled: Amount
    remaining: Amount


class OwnerKey(BaseModel):
    """One key an owner holds: its balance, its scope, its route, and its recent consumptions.

    ``scope`` is null where the grant that created the key records no service
    or no resource; ``route`` is null where the scope is, or its resource has
    no endpoint record or no declaration. ``recent_usage`` holds the key's
    newest consumptions, newest first. ``balance`` is the authority's figure;
    ``ledger`` is the storefront's own beside it, stated only for a key of a
    domain that meters usage, and no authority states one.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    key_id: str
    status: str
    balance: Amount
    scope: KeyScope | None
    route: KeyRoute | None
    recent_usage: list[KeyUsage]
    ledger: KeyLedger | None = None

    # Unannotated: a return annotation would replace the published serialisation schema.
    @model_serializer(mode="wrap")
    def _omit_unset_ledger(self, handler: SerializerFunctionWrapHandler):
        return omit_unset(handler(self), ("ledger",))


class OwnerKeysResponse(BaseModel):
    """Every key a principal owns, ordered by creation, then key id, read as one snapshot."""

    model_config = ConfigDict(extra="forbid", strict=True)

    keys: list[OwnerKey]


class KeyUsageReport(BaseModel):
    """What a storefront's commercial ledger holds at one position, or run of positions, of a key's usage.

    ``evidence`` is the report exactly as the authority signed it. A
    ``charged`` report is one the ledger charged, and a ``refused`` one charged
    nothing, for ``reason``. At a ``missing`` run, ending at ``last_position``,
    the authority held no report. A position whose report names no key the
    storefront can read is ``refused`` with no ``evidence``: the report may be
    any buyer's.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    position: int = Field(ge=1)
    last_position: int = Field(ge=1)
    status: Literal["charged", "refused", "missing"]
    evidence: str | None
    reason: str | None


class KeyUsageReportsResponse(BaseModel):
    """A key's usage reports after a position, in order, and the position to read after next.

    Positions are the authority's, counted over every key, so one absent here
    holds another key's report. ``authority`` holds the principals the
    storefront verifies the authority's reports against.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    key_id: str
    authority: list[Identity]
    reports: list[KeyUsageReport]
    next: int = Field(ge=0)


class GrantListResponse(BaseModel):
    grants: list[dict[str, Any]]
    total: int


class UsageListResponse(BaseModel):
    events: list[dict[str, Any]]
    total: int


# A block's service identity, bounded as an issuance's service is. Whether it
# may carry surrounding whitespace is the authority's to judge, against the
# grants a resource already records.
ServiceIdentity = Annotated[str, StringConstraints(min_length=1, max_length=255)]


class RouteResource(BaseModel):
    """What a route serves, as its domain states it.

    A domain binds ``kind`` to the literal naming this block's own contract,
    names it as ``KIND``, and answers its service identity, a
    `ServiceIdentity` field: the one fact a grant names and a pool holds once
    among its enabled routes.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    KIND: ClassVar[str]

    kind: str

    @property
    def service_identity(self) -> str:
        raise NotImplementedError


class RouteCapacity(BaseModel):
    """The credits a route may sell."""

    model_config = ConfigDict(extra="forbid")

    units: Amount


class RouteEndpoint(BaseModel):
    """The address buyers call, kept as given and never probed.

    An absolute ``http`` or ``https`` URL with a host, holding no whitespace or
    control character, no credentials, no query and no fragment, and any port
    it states in range.
    """

    model_config = ConfigDict(extra="forbid")

    base_url: str = Field(min_length=1, max_length=2048)

    @field_validator("base_url")
    @classmethod
    def _absolute_http_url(cls, value: str) -> str:
        if any(character.isspace() or unicodedata.category(character) == "Cc" for character in value):
            raise ValueError("base_url must hold no whitespace or control character")
        try:
            parts = urlsplit(value)
            host = parts.hostname
            # Reading the port refuses one that is not a number in range.
            port = parts.port
        except ValueError as exc:
            raise ValueError("base_url must be an absolute http or https URL with a port in range") from exc
        if parts.scheme not in {"http", "https"} or not host:
            raise ValueError("base_url must be an absolute http or https URL")
        if port == 0 or parts.netloc.endswith(":"):
            raise ValueError("base_url must state a port in range")
        if "@" in parts.netloc:
            raise ValueError("base_url must carry no credentials")
        if "?" in value or "#" in value:
            raise ValueError("base_url must carry no query and no fragment")
        return value


class RouteDocument(BaseModel):
    """One route, registered whole: an omitted ``enabled`` enables it.

    ``resource`` is the domain's block, which the authority validates by its
    ``kind``.
    """

    model_config = ConfigDict(extra="forbid")

    pool_id: str = Field(min_length=1, max_length=255)
    capacity: RouteCapacity
    enabled: StrictBool = True
    endpoint: RouteEndpoint
    resource: dict[str, Any]


class Route(RouteDocument):
    """A registered route, and one entry of a route-definitions document."""

    # Any identity a release could have declared a resource under: one path segment.
    route_id: str = Field(min_length=1, max_length=255, pattern=r"^[^/]+$")

    @field_validator("route_id")
    @classmethod
    def _addressable(cls, value: str) -> str:
        if value in {".", ".."}:
            raise ValueError("route_id must not be '.' or '..'")
        if any(ord(character) < 0x20 or ord(character) == 0x7F for character in value):
            raise ValueError("route_id must hold no ASCII control character")
        return value


class RouteListResponse(BaseModel):
    routes: list[Route]
    total: int


class RouteDefinitionProblem(BaseModel):
    """One problem found in a route-definitions document."""

    path: str
    code: str
    message: str


class RouteDefinitionsDiff(BaseModel):
    """What applying a document changes, by route. A route the document does
    not name is kept, so there is no removed list."""

    created: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    unchanged: list[str] = Field(default_factory=list)


class RouteDefinitionsImportRequest(BaseModel):
    yaml_text: str = Field(description="Route-definitions YAML with a top-level 'routes' list.")
    validate_only: bool = Field(
        default=False,
        description="Report the problems and the planned changes without applying either.",
    )


class RouteDefinitionsExportResponse(BaseModel):
    yaml_text: str = Field(
        description="Every registered route as a route-definitions document, which applies unchanged."
    )


class RouteDefinitionsImportResponse(BaseModel):
    applied: bool
    diff: RouteDefinitionsDiff
    problems: list[RouteDefinitionProblem] = Field(default_factory=list)
