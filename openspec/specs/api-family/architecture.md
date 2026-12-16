# API Family Architecture

The [normative contract](spec.md) defines what the api family's packages own
and guarantee. This document explains how a domain selling prepaid bearer
access composes them, and why the family is cut where it is.

## Conceptual model

A domain of the api family sells access to a named service: a route the provider
registers at the domain's authority, a listing derived from it, a negotiated quantity,
a settled Agreement, and an issued or topped-up bearer key that a gate admits requests
against. What a grant gives the key is a spending allowance and not a period: it
bounds what the key may spend, equals the quantity bought, and never expires, and a
top-up's grant raises it. Everything in that flow that does not depend on what the
service is lives once, in the family; a domain contributes its listing schema, its
route's resource block, its label, and a handful of values.

A key holds one balance, and one of its purchases may be reversed after some of that
balance is spent, so the authority can say what a single grant left unspent. A key's
*lots* are its grants of positive quantity, purchases and an operator's positive
adjustments alike, in grant order, less those cancelled. Its *free allowance* is its
balance less its live usage holds, since what a hold keeps is spending in flight.
Spending drains the oldest lot first, so the free allowance belongs to the newest lots,
and a grant's *unused allowance* is what remains of the free allowance after every later
uncancelled lot, between zero and the grant's own quantity:

```text
unused(i) = clamp(free allowance − Σ quantity(j) over uncancelled lots j after i, 0, quantity(i))
```

A key bought with 1000 credits and topped up with 500 that has spent 1200 holds 300:
all of it is the top-up's, and the first purchase has none. The figure is derived when a
grant is cancelled and no debit states the lot it came from. A remaining amount kept per
grant would put an attribution into every debit path, the meter's settle included, that
could disagree with the balance.

*Cancelling* a grant (`KeysService.cancel_grant`, `POST
/api/v1/grants/{fulfillment_id}/cancel`, the `seller` role) takes its unused allowance
off the key's balance and records the amount in `grant_cancellations`, in one
transaction under the key service's lock. It is keyed by the grant's fulfillment
identity and happens once: a repeat answers the recorded amount beside the key's balance
at that moment, whatever was bought since, and an identity no grant was issued under is
refused `grant_not_found`. It never takes held credit, so a request in flight settles
from its hold. It leaves the other lots' figures as they were, since a lot partly spent
has every older lot spent and every newer one whole. It leaves the key's status, so a
later top-up funds the key, and the quota the grant committed. An operator's `adjust`
could not stand in for it: it is not idempotent, and its caller would have to know the
figure only the authority can derive. Revoking the key would take every other purchase's
allowance with it.

The domain's authority holds the provider's routes. It is already the
provider's site: it serializes admission for the quota a route caps, and
[`ARCHITECTURE.md`, "Authority boundaries"](../../../docs/development/ARCHITECTURE.md#authority-boundaries)
gives sellable capacity to the site authority, so a route is a resource of
that site, and resolving one at issuance is a local read. No separate
inventory service exists, which would put a route and the quota it caps in two
sites, and the compute provisioning service holds none of it.

A route is one document written as two records in one transaction
(`arkhai_api_authority.routes`). Its capacity declaration, in the site ledger,
takes the route id as the resource, the domain's offering mode as the type, its
`units`, pool and `enabled`, and the domain's resource block — the served
facts, validated by `kind` — as the single attribute `api_resource`, which
`site-capacity` makes the declaration's domain view configuration. The served
facts therefore have one authoritative record. Its endpoint record, in the
authority's `route_endpoints`, holds the `base_url` buyers call, which
`site-capacity` keeps out of every projection. The authority's resource-inventory
hook (`arkhai_api_authority.resource_inventory`) publishes the block as the
row's publication view under its `kind`, and only for a declaration that has an
endpoint record: a resource registered some other way projects with no view and
yields no listing. A claim names no `api_resource`, so the served facts
constrain no admission, and `kit/site` is unchanged.

The operator registers routes, by a route-definitions document the service
root applies at startup, once per document digest, and by operator-only HTTP
routes (`PUT /api/v1/routes/{route_id}`, `POST /api/v1/routes/definitions/import` with
a validate-only mode, and an export that imports unchanged). A document is
authoritative when it is submitted, as
[`definition-documents.md`](../../../docs/guidance/engineering/definition-documents.md)
holds: it replaces every route it names whose stored form differs, keeps a route
it does not name, and is refused whole for one refused entry. A route is
withdrawn by registering it `enabled: false` and is never deleted, since grants
name its resource. The storefront registers nothing.

`domains/api` (`arkhai_api`) is the vocabulary: the purchase shape and key
disposition, the issuance request and result, the fulfillment identity and
request digest, the signed secret-free issuance evidence and portable
fulfillment reference, and the issuance label those are spelled under. It
depends on pydantic and the identity kit alone, so it names no sibling's label;
each domain passes its own.

The family's kit is ten distributions beneath it, each installed only by the
side that needs it and each split off for a rule of
[`family-kits.md`](../../../docs/guidance/repository/family-kits.md) rather than
for tidiness. The family is named among the repository's family kits in
[`ARCHITECTURE.md`, "Family kits"](../../../docs/development/ARCHITECTURE.md#family-kits).

| Distribution | Holds | Installed by | Exists because |
|---|---|---|---|
| `domains/api/contracts` | the authority's wire models, its route declarations as plain data, the negotiation and delivery carriers each domain binds, and the storefront routes both sides share, the buyer's key read and its usage-report read, with their models, `OwnerKeysResponse` and `KeyUsageReportsResponse` | every side: the authority, the storefront, and the buyer through its domain's codecs and its `keys` command | the route-contract pattern, the carriers below, and the buyer key routes' one declaration |
| `domains/api/client` | the typed authority client, signing from the declarations | the storefront, to call the authority | a thin client, so the server never depends on its own client |
| `domains/api/authority` | the key service, the prepaid ledger, usage holds and signed usage reports for a domain that meters, quota as capacity over the site and pool kits, the provider's routes and their publication views, migrations, route services, the admission core a service root installs, and the adapter from the declarations to the site kit's contracts | a domain's service root | dependency weight: SQLAlchemy and the site kits |
| `domains/api/selling` | issuance and settlement composition, negotiation, listing derivation from routes and configured offers, lifecycle, route services, the commercial ledger of reported usage, the storefront's route admission and persistence, and `SellingContributions` | a domain's storefront | dependency weight: the storefront runtimes |
| `domains/api/selling-alkahest`, `selling-arkhai-payments` | each mechanism's seller stage | a storefront whose seller table composes that mechanism | a specialization that knows a mechanism carries it in its name, split by side so a buyer installs no selling code |
| `domains/api/buying` | the buy, negotiate, settle, and listing flows and `BuyingContributions` | a domain's buyer plugin | dependency weight: the buyer's orchestration |
| `domains/api/buying-alkahest`, `buying-arkhai-payments` | each mechanism's buyer stage | a buyer plugin whose stage table composes that mechanism | the same, for the buyer side |
| `domains/api/gate` | the bearer gate third-party applications embed | an application that admits requests with a bearer key | its contract is httpx alone, so it depends on no family package |

Dependencies among them point one way: `contracts` on the vocabulary, `client` on
`contracts`, `authority` on the vocabulary and `contracts` but never `client`,
`selling` on the vocabulary, `contracts` and `client`, `buying` on the vocabulary and
`contracts` but never `client`, and each mechanism distribution on its side's library
and its mechanism kit. `gate` depends on none of them.

The negotiation and delivery carriers — message, terms, materialization,
receipt, and result — extend core schemas, so they cannot be vocabulary, and a
domain's codecs bind them to its kind literal. They live in `contracts`
(`arkhai_api_contracts.carriers`) rather than in `selling` because the buyer
plugin installs those codecs: placed in `selling`, they would bring the
storefront machinery onto every buyer's machine.

## Contribution bundles

A family kit never discovers or imports its domains, so each side takes one
frozen bundle from its composition root. `SellingContributions`
(`arkhai_api_selling.contributions`) is filled by a storefront and
`BuyingContributions` (`arkhai_api_buying.contributions`) by a buyer plugin.
Each lives in the library whose types it is written against, so neither is
typed as `Any` and neither is vocabulary. Every optional field's absence is
valid, so a domain supplies no placeholder.

| Field | API credits supplies | Inference supplies |
|---|---|---|
| `label` | `api-credits`, with the grant prefix `api-credit-fulfillment.v1` | `inference`, with the grant prefix `inference-fulfillment.v1` |
| `kind` | `api_credits.v1` | `inference.v1` |
| `offering_mode`, `contribution_id`, `table_prefix` | `api_credits`, `apicredits`, `api_credit` | `inference`, `inference`, `inference` |
| `listing_schema`, `route_publication` | the named-service listing; its route's view is `api_credits.route.v1`, keyed by `service`, whose served fact `openapi_url` it carries beside the configured offer's description | the model-card listing; its route's view is `inference.route.v1`, keyed by `served_model_name`, whose served facts fill the card beside the configured offer's display name, its prices being the options its settlement clauses compile |
| `issuance_projection` | service from `service_name`, resource from `resource_id` | service from the card's `served_model_name`, resource from `resource_id`, with the accepted terms and their digest, and no request charge |
| `publication_guards`, `acceptance_hook`, `public_result_extension` | one guard refusing a listing that states `base_url`; no acceptance hook; no extension | no guard, its refusals of an option being made as its options are compiled; no acceptance hook; an extension placing the contract's materialization in the public result |
| `usage_reporting` | none, and so no ledger and no loop | the reading and the verifying of inference's signed usage evidence |
| `refusal_noun` | `API-credit` | `inference` |
| buying `verify_usage_report` | none, and so no report is read or kept | the verifying of a signed usage report against the principals its storefront names |
| buying `schema_id`, `command`, `noun` | `api_credits`, `credits`, `API-credit` | `inference`, `inference`, `inference` |
| buying `rendering` | the service name, description, and OpenAPI URL | the model identity, with quantization, context length, and provenance |

The envelope kinds, the opening guard's name, and the private-credentials
reference are spelled from the kind's stem and the table prefix, which
reproduces the names API credits' recorded tables and envelopes carry. The
buyer's resource filters are the registry schema's, so the buying bundle
carries no filter vocabulary of its own.

`route_publication` (`RoutePublication` in `arkhai_api_selling.contributions`)
names the view kind a route's served facts are published under, the field that
is the service identity in the view and in a configured offer, the view's other fields as
the served facts a configured offer may not state, and the mapping that fills a listing
resource from the route's view, the configured offer's terms, and the route's site, pool,
resource and offering mode. A listing is a route publication: the served facts
are the route's, the commercial terms the storefront's configured offer, and no field of
it is taken from a request.

Another domain supplies the same fields: its label and kind, a listing schema,
its route publication, a projection naming the service and resource it issues,
and any publication guard, acceptance hook, or public extension its product
needs. Its values are its own design's.

`usage_reporting` (`UsageReporting`) is two functions: one names the key, request and
grant a report states, unverified, so the library can find the grant, and one holds the
report to that grant. Its absence is what makes a storefront keep no ledger
([below](#usage-reports-and-the-commercial-ledger)). The bundle states no rule for what
a request costs: a fixed charge is configured at the gate, and a metered one follows
from the price a key's grant pins.

The public-result extension takes a third argument, a frozen delivery context
naming the agreed settlement mechanism and the stage's settlement reference,
because the issuance result carries neither and a domain's public record may
need both. API credits supplies no extension, and its delivery carries no
such record.

## The accepted listing and the issuance projection

The projection maps a listing's resource to an `IssuanceSubject` — the
service identity and quota resource the authority's issuance command digests.
Neither domain's projection states an address. `selling` adds the
quantity and key target from the accepted terms, which are the vocabulary's
purchase shape and the same for every domain. Publication uses the same
projection without terms, so `selling` reads a listing only through it and
names no domain field itself.

What a settled purchase issues must be what the buyer accepted. Before the
negotiation runtime records success, `selling` copies the listing's durable
binding to the thread and writes the listing, narrowed to the listing schema,
to core's per-negotiation artifact table under the `listing` slot
(`record_accepted_listing` in `arkhai_api_selling.quota_listing`). Settlement
verifies and issues from that record, so a listing republished or edited in
place after acceptance still issues the service and resource the buyer
accepted. A bound thread with no record, or one asked for another listing, is
refused. The record uses the existing artifact table because a new table would
change the schema baseline, and the Agreement's listing hash cannot stand in
for it: it covers the stored row's status and timestamps, which change after
acceptance.

The projection also receives the settlement option the accepted Agreement
selected. The settlement stage reads it from the Agreement its evidence names
and carries it in the `Delivery` (`arkhai_api_selling.contributions`), and the
settlement evidence every family purchase stores records it as the delivery's
`settlement_option`, under the same schema version. A domain that prices
consumption by the option reads its price there: inference pins the option's
price as the grant's accepted terms. Reading the Agreement by digest from the
projection would give a pure function I/O, and handing it every option's terms
would leave it to guess which the buyer chose. The field is optional in the
`Delivery`, permanently: settlement evidence is read for its purchase's life,
by the status projection and a re-driven delivery, and `marketplace-v0.4.0`'s
API-credits storefront stored its evidence under the same kind and version with
no option, so no release can be named after which none is read. Such evidence
still issues, API credits' projection pinning nothing. A domain whose
projection pins the option sets its bundle's `pins_selected_option`, and its
delivery then refuses evidence naming no option before anything is issued;
inference sets it, its evidence never having been released without one.

The address a buyer calls is resolved at issuance. A key is scoped by its first
grant, which names a service and a resource; with the route id as the resource
and the route's service identity as the service, that grant binds the key to
the route, and no field is added to a key. Issuance judges the route after it
has answered a repeat from a recorded fulfillment and before it judges the key,
so a storefront's mistake is never named as a fault of the buyer's key:
`route_not_registered` (503, retried, the hold kept) for a declaration with no
endpoint record, which a resource declared before routes awaits;
`route_unavailable` (409, final) for no declaration, or a route not enabled with
no live hold for the purchase, since a hold placed while the route was enabled
commits; and `route_service_mismatch` (409, final) for a service other than the
route's. The result carrying the address is `issuance-result.v2`; a caller names
the versions it accepts outside the request digest, and the authority answers
the highest it supports among them, from the names alone, or refuses
`result_version_unsupported` before writing anything.

The authority records the address it returned beside the grant, in
`grant_addresses`, and a repeat answers from that record whatever the route
says now. A repeat is never judged as a route, since its grant stands; one of a
grant with no recorded address records and returns the address of the
resource's endpoint record, or is refused `route_not_registered`, nothing
written, while there is none. The storefront stores the address its issuance
result carried in the delivery's public record and serves it from there, as a
VM storefront records a delivery's SSH endpoint, so the record is what was
issued: a key outliving an address change holds the old address and still
admits. Its own signed issuance evidence does not state the address, which is
the authority's fact.

## A buyer's key reads

A key's balance, owner, scope and consumption are the authority's records, and
every authority route that reads a key admits the seller and the operator,
never a buyer. A buyer knows only the storefront it bought from and the
principals its run log trusts for it, so it reads its keys there: the
storefront signs a read to its authority with its own `seller` client and
answers what the authority says, signed by itself. Nothing is added to a
listing or a delivery, the read is written once in `selling` for both domains,
and the authority stays off the buyer-facing surface. The buyer therefore
reads the storefront's account of the authority's record, a limit stated
below.

**The owner read.** The authority serves `GET /api/v1/owners/{owner}/keys`
(`owner_keys_list` in `AUTHORITY_ROUTES`), admitting the `seller` role and the
operator. `owner` is the principal as the identity profile writes it,
`<scheme>:<identifier>`, in one path segment the typed client escapes and
signs whole as the request's resource (`AuthorityClient.list_owner_keys`): a
request to an authority signs its operation, resource and query, never its
path, so two segments would sign the identifier alone. The authority reads the
owner with `principal_identity` and refuses `400 owner_invalid`, naming it, an
owner of an unknown scheme, an identifier its scheme refuses, or a
non-canonical form. It matches a key's stored owner scheme and identifier
exactly, so a key with no recorded owner, which `_owner_admits` admits to any
principal, is never listed. Nothing else is served under `/api/v1/owners`.

The answer is one snapshot. `KeysService.list_owner_keys` holds
`MUTATION_LOCK`, which a consume and a route's registration hold, then the
route ledger's serialization, in the order a registration takes them
(`RouteLedger.register_resource`); a route's `enabled` is the ledger's
declaration, which the authority's own tables do not hold, so no one database
session could give the snapshot. A consume or a registration racing the read
is seen whole or not at all.

**What each key reports.** The authority's read and the storefront's route
answer one model, `OwnerKeysResponse` (`arkhai_api_contracts.models`). Keys are
ordered by creation, then key id. Each carries its `key_id`, `status` and
`balance`; its `scope`, the service and resource of the grant that created it
— a key's scope rather than a listing's, since a top-up from any listing in it
lands on the key — or `null` where that grant names no service or no resource;
its `route`, the endpoint record's `base_url` and the declaration's own
`enabled` for the scope's resource, or `null` where the scope is `null`, the
resource has no endpoint record, or it has no declaration; and
`recent_usage`, its twenty newest consumptions, newest first, each an amount
and an ISO 8601 time. A withdrawn route keeps its address, so `enabled: false`
tells a buyer its key has nowhere to be served, and a moved route answers its
new address while the delivery's record keeps the one issued. A consumption's
idempotency key, which the gated application chose, the grant list, the accepted terms
and any request charge they pin are withheld. The model and each of its
parts refuse an unknown field, at the storefront's client and at the buyer's
command alike, so a field added to it reaches a storefront with or before its
authority; a buyer's command older than the field cannot parse the answer and
shows its own record, marked not current, until it is upgraded.

**The storefront route.** Both api-family storefronts serve `GET /api/v1/keys` under
the operation `buyer_keys_list`, admitting any principal whose signature verifies as
the buyer and never the operator as one. The route's method, path, operation and role
are declared once, in `arkhai_api_contracts.storefront_routes` (`BUYER_KEYS_LIST`),
where `selling` and `buying` both read them, as the storefront client's settlement
routes are shared, and apart from `AUTHORITY_ROUTES`, since it is no authority route;
its two refusal codes sit beside it, so a buyer matches them without importing
`selling`. Its admission is a row of `selling`'s `ROUTES`, the buyer with no target,
since the signer is the owner. The route service, `KeyRoutes` in
`arkhai_api_selling.route_services`, reads the owner read for the verified signer's
canonical principal through the authority client issuance uses and returns it
unchanged but for the ledger below, keeping nothing of it. The authority decides which
keys a principal owns, and the storefront holds no balance ([`market-composition`,
"Marketplace roles hold no payment
ledger"](../market-composition/spec.md#requirement-marketplace-roles-hold-no-payment-ledger)),
so the route answers the authority or nothing:

- `503 key_authority_unavailable`, with a hint, when the authority gives no
  readable answer — it cannot be reached, answers a `5xx`, or answers what does
  not authenticate or parse; only the error's kind is logged, since a
  validation error quotes the answer;
- `502 key_authority_refused`, naming the authority's error, when the
  authority refuses the storefront's own call, which a buyer's retry cannot
  change — as an authority without the owner read refuses it;
- `503` while the storefront is not initialized, as its other routes answer.

Neither refusal carries a key or a ledger. The split is the gate's: `503` for a call with
no readable answer, `502` for a refusal of the caller's own call.

**The ledger beside the balance.** A storefront whose domain meters usage adds to each
key a `ledger` of its own: `purchased`, the credits it sold onto the key, `charged`,
what its [commercial ledger](#usage-reports-and-the-commercial-ledger) charged,
`cancelled`, what the authority answered it took off the key for purchases [reversed
whole](#reversals-of-a-payment-purchase), and `remaining`, the purchases less the other
two and never below zero. The cancelled amount is read from the storefront's record of
each reversal, so the ledger keeps no second copy of it. The ledger has names of its own
because it is another party's figure: `balance` stays the authority's. The two agree
once the storefront has read every report, unless it refused a report or found one
missing, which leaves `remaining` above the balance by that debit, or an operator
adjusted the key's balance, which is no purchase; a key charged past its purchases has
`remaining` 0. A storefront that meters nothing leaves the field out. The authority
answers the same model and never fills it.

**The `keys` command.** The buying library registers `keys` in every domain's
command group beside `credentials` (`market inference keys`, `market credits
keys`; `arkhai_api_buying.keys`). It asks only the storefronts the buyer's
delivery runs for the domain record — a storefront the buyer has no run for is
one it holds no principals to trust and no key at — once per storefront and
buyer principal those runs were recorded under, each read signed as that
principal through the typed call `read_storefront_keys`. `--seller-url`
narrows it to one recorded storefront. A run's storefront and the principals
it trusts are read from its events as `core_buyer.deal_helpers.
load_deal_context` reads them: the `seller_url` of the run's agreed attempt, so
a `market buy` run that negotiated with several storefronts names only the one
it agreed with, and the principals recorded with it, a later
`publisher_trust_refreshed` replacing them; where several runs of one principal
name one storefront, the run whose delivery was recorded last gives them. The
command mirrors those rules rather than calling that reader, which always
refreshes over the network and needs the whole deal, and calls it, unchanged,
only to refresh.

An answer verifies against those principals offline. One that does not
authenticate is read once more after the run's signed listing refresh, which
records `publisher_trust_refreshed` when the principals changed, so a
storefront that rotated its signing principal since the purchase is still
read. A storefront that cannot be read — a signed `503`, no answer, an answer
that still does not authenticate or is not the model, a refresh that fails, an
identity that cannot be resolved — is shown from the buyer's own delivery
records instead: each key's last delivery, its key id, delivered address and
balance at delivery, marked as the buyer's record and not current. Any other
refusal is reported by its code. The command exits non-zero unless every
storefront it asked was read, and prints no delivered secret. Its text is a
panel per storefront and principal under the domain's noun, a key's ledger beside its
balance where the storefront states one; `--json` carries,
per storefront and principal, the answer or the refusal and record, each
naming its `buyer_principal`. A run log that cannot be read is skipped with a
warning, and the others are still read.

**A key's usage reports.** A storefront whose domain meters usage also serves a key's
owner `GET /api/v1/keys/{key_id}/usage-reports`, after a position and a page at a time,
under the operation `buyer_usage_reports_list`, declared beside `BUYER_KEYS_LIST` and
authenticated and refused as it is. The authority says at each read who owns the key, and
a key the signer does not own is refused `404` as one that does not exist, so the two are
not told apart. Each entry of the [commercial
ledger](#usage-reports-and-the-commercial-ledger) is relayed as the ledger holds it:
`charged` or `refused`, with the report's bytes exactly as the authority signed them, or
`missing`, for a run of positions the authority held no report at. A refused report that
names no key the storefront can read is marked without its bytes, since it may be another
buyer's. The answer names the principals the storefront verifies the authority's reports
against, so the buyer checks the bytes itself.

**The buyer's copy.** `keys` keeps the reports as it reads a metered key
(`arkhai_api_buying.usage_reports`), past the last position kept, in the run log of its
latest delivery from that storefront. It verifies each against the named principals
through the domain's `verify_usage_report`. The buyer's evidence therefore does not wait
on a dispute: a storefront that later refuses to relay reports costs the buyer only
those it had not read. A report that does not verify is kept and marked unverified,
since it is the storefront's word and not the authority's. The command names the
positions the storefront refused and those it says are missing, because a missing run's
end is the storefront's word too and the next read starts after it. A page out of order,
or holding a value canonical JSON cannot carry, is not kept, since a case states every
position kept and one such entry would stop every case about the key. One read takes at
most 100 pages (`PAGES_PER_SYNC`) and waits at most 60 seconds on the storefront, which
decides how many pages there are. A failure to keep reports is noted and the keys are
shown all the same.

## Negotiation, publication, and lifecycle

`selling` owns negotiation, publication, and the storefront's lifecycle, and
reads every domain-specific choice from the bundle:

- **Guards.** The opening guard registers under a name spelled from the kind's
  stem (`api_credits_round_zero_guard`); the quota and key guards keep their
  family names (`credit_quota_guard`, `key_owned_by_buyer_principal`), so a
  configured chain resolves as before. Refusal codes are the family's, shared
  with the authority's issuance re-check, except the one that names what is
  sold, which the table prefix spells (`api_credit_quantity_unavailable`).
  Messages name it through `refusal_noun`.
- **Configuration.** `selling` reads no configuration, so a refusal for a
  missing pricing floor or capacity site names the key the storefront passed
  in its own spelling.
- **Escrow handling.** `selling` knows no mechanism, so escrow
  canonicalization at opening, the `EscrowAcceptance` that offers and accepts
  an escrow, and the mechanism a listing's accepted escrows publish under are
  injected by the escrow stage. A storefront naming no escrow mechanism
  (`escrow_mechanism=None`, `OfferSettlementTerms` in
  `arkhai_api_selling.listings`) publishes no accepted escrow: none its offer
  supplies, and none a settlement clause compiles. The Alkahest option builder
  returns the escrow wire it compiles from a clause beside the option, and with
  no mechanism named the library drops those wires and their demands, each
  option keeping its own under `settlement.accepted_escrow`. The inference
  storefront names none, since an escrow carries no price and its listing prices
  only through options; API credits names Alkahest and publishes its compiled
  escrows, which equal its options'. The builder does not drop the wires itself,
  because API credits' released listings carry them.
- **Derivation.** A storefront holds its authority's site projections in the
  publication kit's per-process state and runs the family's own reconcile cycle
  (`ListingDerivation` in `arkhai_api_selling.derivation`) over the kit's
  candidate, binding and reconcile types. For each enabled route the
  resource-pool projection carries, it joins the route's publication view with
  the storefront's configured offer for the route's service identity
  (`[[offers]]`, `arkhai_api_selling.offers`) into one listing candidate. A
  route with no configured offer, and a configured offer with no route, publish
  nothing; a second configured offer naming one service identity is refused and
  derives nothing; a configured offer that cannot be read
  holds its listing, and one that cannot be attributed to a service holds every
  listing. The library reads only a configured offer's service identity and settlement
  terms; the settlement builder comes from the storefront's settlement
  composition. A site never loaded decides nothing, and one whose refresh fails
  keeps deriving from its last complete generation.
- **Withdrawn source.** Where a storefront derives its listings, the cycle
  alone closes and reopens them; quota publication's reconciliation passes
  decide nothing there. A route not enabled, or no longer projected, closes its
  listing as a withdrawn source, backed or not, read from the route's own
  `enabled` apart from its pool's declarations; enabled again, it reopens under
  the same identity unless its seller closed it. The cycle judges exhaustion
  before the reasons it holds a listing for, so a held listing whose route has
  no unit left closes, except one whose pool's declarations do not resolve,
  which is held, since an unknown declaration is not a withdrawn one. An
  authority that cannot be reached closes and reopens nothing. A storefront runs
  one derivation pass at a time, under an event-loop lock not held across the
  poll; a seller's resume first runs the source check an acceptance runs, and
  is refused `listing_source_unavailable` (503) or `listing_source_unsupported`
  (409) with nothing written where the source does not support the listing.
- **Earlier listings.** A listing bound before routes is never adopted, since a
  binding is immutable, and a new listing source envelope version marks a
  derived one. At the head of every cycle, `arkhai_api_selling.carryover`
  carries seller state to each route's derived listing from the earlier
  listings on its resource and service, only as that successor is first bound:
  closed by its seller only when every predecessor was, paused when an open
  predecessor — or, with none open, one its seller did not close — was paused.
  An earlier listing with no successor closes, one whose pool does not resolve
  is held, and each cycle that reads the authority reports every earlier
  listing whose successor it does not find, as `successor_unknown` or
  `no_successor`, under `publication_derivation`. While a site is held, the
  entries of its previous derivation stand beside the hold, so one listing can
  show a `successor_unknown` from the held cycle beside a `no_successor`
  reported before the hold.
- **Publication.** Publication guards run wherever a listing publishes:
  derivation, resume, a reopen, and a registry divergence repair.
  Reconciliation pages every listing by the core store's keyset cursor,
  `(created_at, listing_id)`, over an order no write changes — `created_at`,
  then the order listings were first written — so a pass visits each listing
  once.
- **Opening.** A thread takes its listing's binding when it opens. The opening
  is one transaction: the negotiation runtime's `open_negotiation` hook hands
  the thread, its opening message, and the binding to `selling`, which writes
  them with the purchase terms through the core client in one commit.
- **Lifecycle.** A mechanism's timer loops (`ContributedLoop`) and startup
  steps are contributed by its stage and registered by the storefront, so
  `selling`'s lifecycle names no mechanism.
- **Schema.** `selling` owns the storefront's migration chain
  (`arkhai_api_selling.migrations`): core storefront's baseline, the
  settlement runtime's, and the family's own tables under the domain's table
  prefix. A storefront root builds the chain from constants alone — its prefix,
  its baseline identifier, and its floor — named for itself and its migration
  command, which applies it before the application
  starts; startup only checks the database against it, and no client or store
  issues DDL when opened.

## Service roots and the capacity profile

`authority` is a library: the key service, the prepaid ledger, quota as
capacity over the site and resource-pool kits, the models and in-process
migration chain, framework-free route services, the adapter from `contracts`'
plain route declarations to the site kit's route contracts
(`site_route_contracts`), and the runtime initialization that seeds the
profile's pool. It builds no application. Creating the app, installing the
site kit's authentication over the adapted declarations, and mounting routers
are composition, so each domain has its own service root; two domains never
share a process, so a shared family service would buy nothing and would need
a plugin group to reach its domains.

A root passes the authority an `AuthorityConfig` holding its issuance label
and one validated, immutable `CapacityProfile` (`arkhai_api_authority.profile`):
the offering mode, the seeded pool's provider, identity, and label, its
deliverable and advertisable modes, and its backing. The authority reads every
such value from the profile, so two domains' deployments differ only in what
their roots pass. The profile carries no resource type: the ledger does not
filter reservations by type, and a resource's type is what its registration
states. The root's migration command applies the authority's chain, named for
that root, before the application starts. At startup the root only checks the
database against the chain, refusing one the command has not migrated, then
`initialize` seeds the profile's pool when absent and refuses any stored pool
without valid declarations, and the route registry applies the configured
route-definitions document; a document that cannot be applied stops startup, and
the root reports healthy only once it has run. The profile carries the domain's
route resource model, which the registry validates a block against.

The authority holds every amount exactly. A key's balance, a grant's quantity and
result balance, a consumption's amount, a pinned request charge, and what a usage hold
keeps are decimal-digit `TEXT` columns. The chain's `20261213_001_exact_amounts`
rebuilds those a released database holds as `INTEGER`, carrying every row's value
unchanged. Arithmetic stays in Python under the key service's lock, and issuance,
top-up and `adjust` refuse a result beyond the uint256 domain, naming it. The rebuild
is one step, not expand and contract: that pattern lets two versions of a service
share a database while one replaces the other, and here none does — a deployment stops
the old version before the new one opens the database, and the migrations after a
chain's baseline fail forward from the backup taken before every upgrade
([`migrations-at-startup.md`](../../../docs/guidance/repository/migrations-at-startup.md)).
That contract is what admits a non-additive rebuild, and the migration-chain test from
the released API-credits schema proves every amount reads back unchanged.

Quota holds credits only as a dimension. The site ledger's `capacity` and
`dimensions` maps are its source of truth and carry any integer exactly, while
its scalar mirrors, a bucket's `total_units` and a reservation's `units`, are
`INTEGER` columns of `kit/site`'s released schema. So the ledger a root composes
(`arkhai_api_authority.route_ledger`) mirrors a dimension no route declares,
and credits are claimed under `units` in the claim's `dimensions` alone, through
one vocabulary function, `credit_claim` in `arkhai_api.purchase`, which the
issuance and a storefront's purchase-time hold both build their claim with, so
the hold an issuance commits cannot differ from the claim it makes. A snapshot
row reports a credit resource's availability in its `available` map and no
scalar `available_units`, and the selling library's quota guard, listing-source
check and derivation read it there (`available_credits` in
`arkhai_api_selling.capacity`). Widening the mirrors to `TEXT` would rebuild a
released schema at every compute site for a value no compute site holds, and
bounding `INTEGER` mirrors would cap an eighteen-decimal purchase near 9.2
tokens; holding credits as a dimension changes no site schema, and no compute
site migrates. Released quota rows carry their `capacity` and `dimensions`,
which the migration-chain test proves from the released schema, so none falls
back to the mirror, which names a dimension no route declares.

The root admits the operator alone on the site's capacity resource declaration,
in the family's own route table (`capacity_route_contracts` in
`arkhai_api_authority.admission`), so a storefront holding the seller role
cannot declare capacity at its provider's site; `kit/site`'s contracts, which
the compute provisioning service shares, are unchanged. The site's declaration
replaces a declaration whole, so the ledger a root composes
(`arkhai_api_authority.route_ledger`) refuses it, as a conflict, for a resource
that has an endpoint record, under the lock a registration holds. Registration
holds one enabled route per service identity in a pool, judged of the routes
as a whole document leaves them, and a route's service identity does not change
under its id: where a declaration written before routes states none, it must
be one an issuance grant on that resource records. `GET /api/v1/routes` answers
the `seller` and `service` roles.

## Mechanism stages

Each selling-side mechanism stage takes every collaborator as a constructor
argument — the bundle, the capacity runtime, providers of the storefront's
settlement composition and persistence, its chain configuration and wallet,
its stage-event log — and supplies its negotiation step, loops, startup steps,
health checks, configuration checks, and servicing. A storefront's seller table
selects the stages; the storefront then registers exactly what those stages
contribute, so an Alkahest-only storefront registers no payment reconciliation
and a payments-only one runs no escrow backfill.

The Alkahest stage's attestation is a string obligation the chain does not
deduplicate, so the stage uses the settlement runtime's journal: the
submission is recorded before it is submitted, and the attestation's reference
before the obligation completes. An attempt that finds
a recorded submission with no reference, or an attestation whose outcome is
lost, cannot tell whether the chain holds one, so it parks the obligation for
an operator; the delivered credential is stored privately before the park
commits, and the grant stands. Only a definite refusal or non-submission
withdraws the submission and compensates the grant. Issuance whose outcome is
unknown is a `deferred` outcome, re-driven under the same fulfillment identity
with its hold kept. The rule is
[A fulfillment submission with an unknown outcome is never repeated](../settlement-servicing/spec.md#requirement-a-fulfillment-submission-with-an-unknown-outcome-is-never-repeated).

A storefront's settlement composition is assembled once, by `selling`
(`build_selling_settlement_composition` in
`arkhai_api_selling.settlement_composition`). The storefront builds the
resources its mechanisms need — its chain clients, chains, the Alkahest stage's
resources, and the chain probe — and passes them with its signer, authority
client, failure policy, worker identity, and event recorder. `selling` resolves
and validates the settlement configuration against the stages before it builds
any client, then opens the repository and assembles the settlement runtime, the
issuance evidence service, the private-result repository, and the servicing
worker. The evidence service trusts issuance evidence only from the signer the
storefront passed, so that rule and the order of assembly are the family's,
stated once. A storefront that reads a dispute authority passes its dispute
policy and the mediation interface; one that passes none gets the empty policy.
Each storefront keeps the function that builds its resources and a thin
builder over the library's; its `services/fulfillment_service.py` only binds
the storefront's process-wide objects to the library's functions, which is
wiring and belongs in its composition root.

Alkahest accepts a purchase only on its escrow path, which reads a listing's
`accepted_escrows` and top-level `demands`; its registration has no
accepted-obligation builder, so a buyer's selection of an Alkahest option is
refused `settlement_selection_requires_plan`. A listing that publishes options
only, as an inference listing does, has neither. The API family's own Alkahest
packages therefore read such a listing through a view (`negotiation_listing` in
each package's `listing_view`): for a listing carrying `alkahest.v1` options
and no accepted escrow, a copy whose `accepted_escrows` are the options'
`settlement.accepted_escrow` entries, in option order, and whose `demands` are
those entries' demands, deduplicated in order. A listing with accepted escrows
is its own view, so API credits — whose compiled escrows equal its options' —
takes the path it always took, and its Agreement and its buyer's
release-conditions record are byte for byte what they were. The view is never
stored, hashed or published: the record is what the seller stores, hashes into
the Agreement's `listing_hash`, and records as the accepted listing. Each
package holds its own one-function copy, and both are tested over one
options-only fixture to give the same view.

The view reaches the shared escrow guards through one hook on each side. The
selling library's `EscrowAcceptance` has `negotiation_listing(record)`, the
listing its policies negotiate against, which the Alkahest acceptance answers
with the view; the library hands it to the negotiation runtime as its `listing`
and the stored record as its `listing_record`, so the round-zero
normalization, the seller's reference amount, `escrow_shape_guard` and
`accept_exact_listing` read the options' escrows as accepted escrows, and refuse
any other proposal as they refuse one on a listing with accepted escrows. The
buying library's `BuyerStage` has the twin hook, which the Alkahest stage
answers with the view: the `buy` command's `select_settlement_for_matches`
resolves a proposal against it and keeps a copy of it, so an options-only
listing is neither skipped nor kept without its options' release conditions,
and a resumed run records the selected option's release condition and derives
its escrow from it. `kit/alkahest`'s functions, shared with the VMs and bare
metal, take the view wherever they take a listing, and know nothing of it.

On the view's path, the Agreement's settlement is the listing option whose
accepted escrow the authorized proposal is — the same chain, escrow contract and
literal fields, and a demand equal to the authorized release condition
(`accepted_escrow_artifacts` in `arkhai_api_selling_alkahest.negotiation`) —
and its selection names that option's `option_id`, so the delivery carries the
option's price and usage rates. A proposal matching more than one option is
refused `escrow_option_ambiguous` before anything is recorded; one pairing an
option's escrow with another option's release condition passes the guards,
since the view lists every escrow and every demand, and is refused
`escrow_not_in_accepted_set` at acceptance. Two kinds of pair cannot both be
bought: two options on one chain and escrow contract whose literal fields
differ, since `kit/policy` holds a proposal to the first entry on its chain and
contract, and two options equal in chain, contract, literal fields and demand.
`unbuyable_option_pairs` names them, and a storefront publishing options only
refuses a listing that has one. Two options differing only in demand — one
clause offering two release models — are bought apart, the Agreement's match
telling them apart by the demand.

The listing does not publish the compiled escrows beside its options, since an
escrow carries no price and would be a price-less term beside each option.
Alkahest has no accepted-obligation builder for a buyer's selection, which would
reach `kit/alkahest`, the buyer's selection path and the escrow verification
shared with the VMs. The view is not inside `kit/alkahest`, whose VM and
bare-metal listings would gain a path they never take, and it is not stored as
the listing, which would change `listing_hash` and the published listing.

On the buyer side, every step that differs by mechanism is a method of the
stage the selected or accepted option names (`BuyerStage` in
`arkhai_api_buying.stages`): selection and negotiation pricing, the acceptance
check, a deal's enrichment, a listing's settlement rows, the buy session, resume
from a run log, the command-line options it reads, and the per-chain
configuration the negotiation guards read. A command's options are the union of
its stages' and reach only the stages. At most one stage supplies the escrow
codec core's negotiation client carries. A delivered bearer key is kept in the
buyer's private credential store (`arkhai_api_buying.credentials`), and the run
log records only a non-secret reference to it.

The Alkahest buyer stage takes no option of its own, so a normal command
carries no wallet, chain, token, or escrow override; it derives each input. The
wallet is the buyer's `[wallet]` configuration, read through the core buyer's
`resolve_buyer_wallet`. A listing's chain is chosen among the configured chains
named by the accepted escrows the buyer's policy can negotiate: one is taken,
several prompt, and under `--yes` several refuse, naming the listing and the
chains. The token is the selected escrow's, and its decimals are read on that
chain, so explicit display prices are scaled after selection, from the
selected matches, and refused when their tokens' decimals differ or the
selected listings settle through more than one mechanism. A resumed settlement
reads its chain from the accepted proposal or the run log, and its escrow from
the run log's recorded `escrow_created`; a run whose last creation recorded no
escrow may already have funded one, so unless `settle` recorded that creation
ending before funding — no escrow it could derive, or none to create — it
creates none and refuses before any chain call.

### A payment purchase is once only

Every `arkhai.payments.v1` option of the family derives one `once` part, paid whole at
approval and held through the option's dispute window. No stage of the family starts,
refills or stops a period, so a configured clause that bills by one — a `recurring`
preset, or `period`, `reserve_ahead_seconds` or `setup_amount` in its `mechanism_input` —
is refused when configuration is validated, naming each such term
(`refuse_periodic_terms` in `arkhai_api_selling_arkhai_payments.validators`). Startup
checks every clause the storefront states, whether or not payments is enabled, and the
same check runs as a clause compiles. Without it such a clause would surface only as an
option missing from publication.

### Reversals of a payment purchase

The seller's earnings are held at the payment authority after the credits are issued, so
the payment can be reversed while the key still holds an allowance. A purchase reversed
whole must not go on being spent, and only the authorities know the two facts this needs:
the payment authority's signed record says what was reversed, and the credits authority
what the purchase left unspent. The storefront acts between them and computes neither
figure ([`ARCHITECTURE.md`, "Authority
boundaries"](../../../docs/development/ARCHITECTURE.md#authority-boundaries)).

**Whole or partial.** Once the recorded reverses of a purchase's part add up to its whole
amount — a ruling's, the seller's refund, or several together — the storefront cancels
the purchase's unused allowance, once. A partial reverse is the ruling setting the money,
as a partial reverse of a compute deal is a discount that leaves its term running:
cancelling the remainder as well would add a remedy no authority ruled, so the storefront
leaves the credits and records nothing. A refund reverses every part still held, so only
a ruling is ever partial.

**The reversal pass.** The stage's `payment_reconciliation` loop first advances the deals
its buyers have not settled, then reads open purchases' records through the payments
kit's `PaymentAdapter.read()`, which verifies each signed snapshot. A purchase is open
from its verified receipt until every part has paid out with no open extension, after
which nothing can be reversed, or until its reversal is handled. Purchases stay open for
a whole dispute window, so an oldest-first pass would let the first hundred starve the
rest. The pass therefore takes the least recently read first, at most 100, and records
the read before it makes it, so every open purchase is read within as many passes as the
open ones fill and one whose read fails waits its turn. Each is read in its own error
handler. The pass delivers nothing and sends no secret. The payments service's published
contract carries no notification of a reverse, so the storefront reads; `kit/deal-servicing`'s
watch would bring a compute deal's cursors, end service and respondent for one kind of
event on a once-only part.

**Before a delivery starts.** A settle reads the purchase's record just before an issuance
that has not started, so a purchase already reversed whole is not issued. The reversal is
recorded by the same serialized write as refund intent, which the claim of delivery start
also passes through: exactly one of them wins, and a reversal that wins blocks issuance
with nothing to cancel. A record that cannot be read holds no delivery up. The stored
signed receipt already proves the payment, as it does for recovery while the payments
service is down, and the next pass cancels what was issued. An option that advertises an
Agreement deposit still waits for the payments service, since the deposit precedes
delivery.

**The record.** Each whole reversal is one row of `<prefix>_payment_reversals`, naming
the payment authority's record. It is `observed` before the cancellation is sent, then
`cancelled`, with the amount and the authority's signed answer, or `nothing_issued`. A
storefront that stops between the two sends the same cancellation again, which the
authority answers from its own record. While issuance is in flight the authority's
`grant_not_found` proves nothing, as the grant may yet commit, so the row stays
`observed` and a later pass asks again; once issuance has failed, the same answer
resolves it as `nothing_issued`. Whether issuance has failed is read before the authority
is asked, so no request still under way can commit the grant afterwards. A purchase whose
evidence recorded a refund before the table existed is closed by the migration, so an
upgrade takes no credits a seller left standing.

As a reversal resolves, the stage writes `reversal_cancelled`, with the amount, or
`reversal_nothing_issued` to the storefront's stage event log, where an administrator
asked why a key stopped working reads it ([operator handbook, "A reversed API-family
purchase"](../../../docs/operator-handbook.md#a-reversed-api-family-purchase)). The log is
best effort; the row is the record.

**A refund.** The seller's refund acts on its reversal within the request, so a refunded
purchase's credits are normally gone when it answers. The refund stands whatever the
cancellation meets, and the pass finishes one that failed.

### The buyer's case about a payment purchase

A buyer's remedy is its own case at the dispute authority its Agreement names, with the
evidence it holds ([`adversarial-design.md`, "No party's protection depends on its
counterparty"](../../../docs/guidance/engineering/adversarial-design.md#no-partys-protection-depends-on-its-counterparty)).
`dispute` (`arkhai_api_buying_arkhai_payments.dispute`), which each domain's buyer mounts
in its command group, files it for one negotiation with the claim and the outcome the
buyer states. A buyer's claim has no mechanical ruling, so the authority's operator rules
it. The command knows no dispute interface: the composing buyer hands it one filer per
interface, and both domains hand it the mediation kit's `open_mediation`.

The case carries the exact Agreement bytes, the payment authority's signed receipt, the
delivery's public fields, and the key's usage reports: each report the authority signed,
byte for byte, then the buyer's account of every position it kept, refused, missing and
unverified ones included. Evidence stays in the dispute authority's record, so the
delivery item is built from named public fields and can never carry the key's secret. An
API-credits key has no reports, and its case carries the rest.

A purchase has one case and no later way to add to it, so a metered key's newest reports
are synced once more before a new filing. The seller is the other party to the case, so
its answer never decides whether the case is filed: the key read and the sync are each
bounded at 60 seconds, and a storefront that is unreachable, refuses, or answers what no
case could state costs the case only the reports the buyer had not yet kept. The command
says what it could not read and how many signed reports the filing carries.

The exact filing is recorded in the purchase's run log before it is sent. A repeat after a
lost answer sends the same bytes under the same operation key and asks the storefront
nothing, so the authority answers with the case it holds. Only a filing that was refused
is replaced, and the authority's own record is read before any new filing, since an
earlier answer may have been lost.

## The gate

`domains/api/gate` (`arkhai_api_gate`) is embedded in third-party applications,
so its runtime dependency is httpx alone, with the identity kit as an optional
extra for signed requests. It therefore keeps a local spelling of the verify,
consume, reserve and settle routes it calls; a development-only parity test
(`domains/api/gate/tests/test_contract_parity.py`) holds that spelling equal to
`contracts`' declarations, and the published gate gains no dependency from it.

Its verify cache has three invariants:

- a cached verification authorizes only the exact secret that earned it,
  compared by fingerprint, because the key ID is public;
- a refused secret other than the cached one does not evict the cached
  credential;
- verifications install in the order they started, by ticket, so a late answer
  never replaces a newer one.

The Python, TypeScript, and Rust gates implement all three. The shared
conformance trace under `domains/api/gate-ports/conformance/` pins the
first two for every gate, and each gate's own tests pin the ordering.

Every amount the family carries is exact, and the family writes it by one rule
(`write_amount` in `arkhai_api.amounts`): a JSON integer within RFC 8785's
integer domain, 2⁵³ − 1, and decimal-digit text beyond it. The rule covers the
authority's responses, the request bodies a party signs canonically — the
storefront client's issuance and adjust requests, the gates' verify, consume and
batched consume bodies — the issuance request digest, the signed issuance
evidence, the provision terms and the accepted-terms digest's input. A
canonical JSON encoder refuses a larger integer, so without text a large
issuance or consume would fail at signing. Keeping the integer within range
keeps every response, digest and signature a released stack computed
byte-identical: the released API-credits storefront reads an issuance result
through a strict model with integer `quantity` and `balance`, and every
recorded issuance pin recomputes. Text at every magnitude would break both, and
a versioned digest would need machinery to accept both versions. Every reader — the authority's requests, the purchase shape, and every
family client, gate and buyer reading a response — accepts either form and
refuses a boolean, a fraction, a sign, an exponent or surrounding space. That is
the family's permanent reading of the two forms its own rule writes, not a
compatibility path, so no retirement is owed. The gates hold what they read
exactly: the Python gate in integers, the TypeScript port as `bigint`, the Rust
port as a 256-bit unsigned integer (`ethnum::U256`) with no `i64` or `f64` path, each refusing a value it cannot
carry rather than rounding it; the buying library and its Alkahest stage scale
prices by the quantity in integer arithmetic, never through `float`.

The Python gate verifies and charges in separable steps beside `authorize`, so a
caller that must decide something between the two, such as the inference meter's
verification hook, charges only what it admitted. The split makes the same exchanges
with the authority as `authorize` does, so the conformance trace holds for both.

The authority is the one party holding both a key's pinned charge and its ledger, so
it, not the gate, secures that a balance is spent at the charge each grant was bought
at. It refuses a `consume`, or a batched item, whose amount differs from the request
charge the key's first grant pins, as `charge_mismatch`: `409` for a single consume,
an outcome in its place for a batched item that leaves the others applied, nothing
debited either way, with the key's balance in the refusal. A key whose first grant
pins none is charged the amount sent. The authority judges each consume in one order:
an unknown key; a key out of scope; any key of a domain that meters, refused
`metered_key`; a repeat under an idempotency key already recorded for the key, at the
recorded amount or on an unpinned key, answered as a duplicate; a revoked key;
`charge_mismatch`, a pinned key's repeat at another amount included; then the balance.
A caller thus learns a refusal of its key before a mismatch, a retry after its key was
revoked still learns it applied, and no request reaches the ledger under an
idempotency key already recorded.

`charge_mismatch` is declared in `contracts` beside the other reasons and
outside `CONSUME_REFUSALS`, which holds the refusals of a key or its credit, so
the gate's refusal set is unchanged. The Python gate charges a verified key its
pinned charge, so it never sends a mismatch; were it refused one, it would
answer `502` naming the reason as a refusal of its own call, touching neither
the key's balance nor its credit, and a batched item so refused is neither
resent nor charged, its request having been served unpaid.

A gate's `402 insufficient_credits` states `balance` — between its error and its
purchase pointer — only when the authority refused that request's own charge for
credit with a balance that is a whole number, a non-negative integer and not a
boolean; `3.0` is whole in every port, since TypeScript cannot tell it from `3`. Each
client carries a refusal's balance as absent otherwise, never as `0`
(`_refusal_balance`, `refusalBalance`, `refusal_balance`), so `ConsumeResult.balance`
is optional in all three libraries, and a balance the refusal did not state leaves the
gate's estimate where it was. A refusal the gate makes inside its recheck window,
without asking the authority, states none: the last balance the authority reported
would be presented as current after a top-up it has not seen. A batched item refused
after its request was served still produces no body. The TypeScript and Rust gates
answer any named refusal other than a revoked or unknown key as `402
insufficient_credits`; they state a balance there only for the reason
`insufficient_credits`. The shared trace pins the field on the authority's refusal
with a balance, on one carrying none or one that is not a whole number, and on the
window's refusal, each step stating it as `expect.balance`, which every runner checks
wherever a step states it ([the conformance
README](../../../domains/api/gate-ports/conformance/README.md#what-a-step-asserts)).

**Metered requests.** A request whose cost is known only once it is answered cannot be
charged before it runs, and charging it after lets concurrent requests spend one balance
twice. So a domain that meters admits in two steps. The gate's `reserve` sends a
verified key, a request identity and an upper bound of the request's usage; its `settle`
sends the same identity with the usage measured. Both pass the bound and the usage
through as opaque JSON, so the gate knows no domain. The caller that measures is the
domain's own executable, which forwards through its own code: the family has no proxy
library, since what one relays and reads depends on the interface it fronts.

The authority prices both, through the domain's usage contribution its service root
passes (`AuthorityConfig.metering`, `Metering` in `arkhai_api_authority.profile`). It is
the one party holding a key's pinned price, its balance and its other requests, so a
caller that sent an amount would be trusted for what the authority can derive. A reserve
holds the bound's price when the key's free allowance, its balance less its live usage
holds, covers it, and is refused `insufficient_credits` otherwise, answering `balance`,
`available` and `required` apart, so a refusal under concurrent requests explains itself.
A settle debits its charge up to the hold and the free allowance together, closes the
hold, records the debit as a consumption event and signs the report, in one transaction
under the key service's lock. Usage beyond what it may debit is the provider's loss.

- **A request identity is used once on a key.** A repeated reserve answers the hold it
  made, and a repeated settle the outcome it recorded; a repeat that differs is refused
  `request_mismatch`, and a reserve of a settled identity `request_settled`. So the gate
  repeats a settle it has no answer to, a bounded number of times, and the debit is made
  once.
- **A revoked key's settle is admitted, and its reserve is not.** Revocation stops new
  requests; the usage of one already running was consumed.
- **A hold lapses.** The authority keeps a deadline on each from its own clock and
  `metering.hold_seconds`, after which the hold counts for nothing, and deletes it at
  the key's next reserve or settle, so a caller that dies strands no allowance and no
  worker sweeps. A settle after its hold lapsed still debits, from the free allowance.
- **A metered key has one debit path.** A domain that meters refuses a fixed `consume`
  on every key, `409 metered_key`, or in place for a batched item: such a debit would
  hold nothing and reach no report. An authority composed with no metering, as API
  credits' is, serves neither operation and consumes as before.

The gate's `reserve` answers a reservation, with what was held and for how long, or a
denial: `402` for credit, with the three amounts and the purchase pointer. That refusal
does not mark the key exhausted, since a smaller bound may be covered, so a top-up is
seen at the next reserve. `release` gives up a reservation its caller will not serve,
sending nothing and leaving the hold to lapse. Any `4xx` the authority does not explain
is a refusal of the gate's own call, `502`, and is not repeated; `408`, `429` and an
answer that the same request is still in progress say nothing of the settle, so it is
sent again.

A trace of its own, `domains/api/gate-ports/conformance/metered.json`, pins these
operations for the gates that offer them, which the Python gate alone does
([`contract-conformance.md`](../../../docs/guidance/repository/contract-conformance.md#cross-language-contract-conformance)).

## Usage reports and the commercial ledger

Two parties keep an account of a metered key, each for what it answers for. The
provider's authority keeps the allowance, which it enforces on every request; the
storefront that sold the key keeps a commercial ledger of what the key was charged,
which admits nothing and moves no money ([`market-composition`, "Marketplace roles
hold no payment
ledger"](../market-composition/spec.md#requirement-marketplace-roles-hold-no-payment-ledger)).
A seller and its provider may be two parties, and a ledger that only repeated the
provider's figures would check nothing.

**The reports.** Each settled request's record is signed in the settle's transaction,
stating the derived charge and what was debited, and is given the next position. The
`seller` reads them by position, a page at a time (`GET /api/v1/usage-reports`).
Positions are assigned under the authority's lock, so none is committed behind one
already read, and are dense, so a reader that finds one missing knows a report is gone. A
pull needs no callback route at the storefront and loses nothing while either side is
down.

Reports are kept without limit unless `metering.report_retention_days` is set, and one
the storefront has not read is kept whatever its age. The `seller`'s read after a
position is its acknowledgement of everything up to it, which the authority records;
the operator may read the same route and acknowledges nothing. Every settle records
its request's identity in `settled_requests`, whatever it debited, and that record
outlives the pruned report, so a late repeat is refused `request_settled` rather than
settled again: a request settled for nothing is recognised as surely as one that
debited, which a consumption event, written only for a debit, could not show.

**The ledger.** `selling`'s `UsageLedger` runs in a storefront whose bundle contributes
`usage_reporting`, on the loop `usage-ledger`, at the interval the storefront polls its
capacity site. It reads after its last position and records each page in one transaction
before it reads the next, since the next read lets the authority prune what came before.
For each report it finds the grant the storefront issued, by the key and the fulfillment
identity; has the domain verify the report against that grant and its pinned price; and
records one entry:

- **charged**: the amount the authority says it debited, with the charge the storefront
  derived for itself beside it and their difference as the provider's loss. The debit is
  what is charged because it depends on the key's holds and top-ups at that instant,
  which the storefront does not see; the derivation is what checks it.
- **refused**: a report that does not verify, names a grant the storefront did not
  issue, repeats a request already charged, or states a charge other than the one the
  storefront derives. It charges nothing, and the entry keeps the reason.
- **gap**: a run of positions the authority no longer serves.

A refusal or a gap is final, and neither happens in a correct deployment, so each is
also logged as a warning, which the operator handbook explains (["The inference
meter"](../../../docs/operator-handbook.md#the-inference-meter)). A report is never
judged by the instant it states: clocks that differ would lose its charge for good,
and nothing the ledger records depends on that instant. The ledger's position is its
highest entry, so the two cannot disagree, and every entry is kept.

## Current limits

- The family's composability claim is scoped to prepaid bearer access. The
  purchase shape buys a quantity of credits, and `authority` keeps issuance and
  the prepaid ledger together. Splitting it into a ledger-free issuance half is
  deferred until a sibling domain sells access without a prepaid balance — by
  subscription, invoice, or rate limit alone; that domain's proposal is the
  trigger.
- A domain's issuance projection values — which identity enters the digested
  service — are that domain's design's; the address delivered is always the
  route's.
- One enabled route serves a service identity in a pool. A provider with
  several model servers for one served name puts them behind one address with
  its own ingress; several routes may share an address. Several routes per
  service identity, with the authority choosing one at issuance, are declined: a
  prepaid key is bound to its route at purchase, not per request, so placement
  at issuance would balance nothing a provider's ingress does not.
- A buyer has no record by which to check that a delivered address is the
  authority's: the storefront keeps no copy of the authority's signed answer,
  and its own signed evidence does not state the address.
- A buyer reads its keys' balances from its storefront's account of the
  authority's answer, not from the authority, which departs from
  [`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else):
  the storefront keeps no copy of the authority's signed answer, and the key
  read names no principal to check a balance against; only a metering
  storefront's [usage-report read](#a-buyers-key-reads) names the authority's.
  The storefront passing the authority's signed owner read through verbatim,
  naming its principal, would remedy it.
- A buyer that keeps no run log has no record of its keys while its
  storefront cannot read its authority: the `keys` command's fallback is the
  buyer's own delivery records. The run log lives under the buyer's state
  directory, beside its private credential store.
- A key whose route is withdrawn, or replaced under a new route identity, keeps
  its balance with nowhere to be served, and a top-up from the successor listing
  is refused as out of scope.
- A grant's accepted terms, their digest, and its request charge are kept in
  `grant_terms`, a table beside `credit_grants` that the authority chain's
  `20261109_001_grant_terms` creates. A key's pinned values are its first grant's row;
  a grant with no row is unpinned, and a key whose first grant is unpinned accepts
  only unpinned top-ups and is charged the amount its gate sends, which is every
  API-credits key. A grant may pin terms and no request charge, as every inference
  grant does: its key is debited by settle alone, at the price its terms state. The
  fields are omitted from the wire when unset, so API credits' issuance digests and
  verify responses carry none.
- A key holds one balance under one scope and one set of terms. A key meant to
  span services or prices needs balances per grant, which changes the ledger,
  the verify response, and the gate's pinned conformance contract.
- A grant is not renewed: its allowance is the whole purchase from the start, and only a
  top-up raises it. An allowance released in parts, which would limit what a provider
  risks or let a buyer pay afterwards, needs an operation the authority does not have.
- An authority sells through one storefront. Its `seller` role trusts that storefront's
  identity and one rotation of it, and the usage reports it serves are every key's. A
  second storefront would read the first's buyers' usage and record it as refused, so it
  needs grants that record who issued them and a read filtered by it.
- A cancelled grant's quota stays committed. Cancelling lowers the key's balance and
  releases none of the capacity its issuance committed, since a release would need to give
  back part of a committed reservation in the site ledger, so the seller sells those
  credits again only by raising the route's capacity.
- A case carries every report the buyer keeps of the key, whichever purchase on it the
  request was paid from, and the mediation contract states no size limit. The sync before
  a filing reads at most 100 pages, oldest first, so a buyer with more unread reports than
  that files without the newest; running `keys` until it reports none left unread avoids
  it.
- A purchase refunded while its issuance's outcome is unknown, and whose grant the
  authority never commits, is asked about at every reversal pass, since an unknown grant
  is also the answer for one still committing. Nothing is cancelled wrongly.
- No route lists the ledger's entries: an operator learns of a refused report or a gap
  from the storefront's log.
- A key read sums every charge the ledger holds for the key, so its cost grows with the
  key's requests.
- A request sent twice to a metering service is two requests and two charges, since each
  is given its own identity. Only the repeats a gate makes of one settle are one.
- The authority's baseline migration is identified
  `v0_3_0_baseline_apicredits_service` in every domain's database: the chain
  is one, and each domain's deployment runs it on its own database. Each
  service root declares the chain's floor: API credits, which marketplace
  0.3.0 shipped, names that release and the IDs it recorded, and adopts a
  database that release ran on; inference, which no release has shipped,
  declares `0.0.0` and adopts none.
- Each family storefront names its own identifier for the storefront chain's
  family baseline: `v0_3_0_baseline_apicredits_storefront` for API credits and
  `v0_3_0_baseline_inference_storefront` for inference. Compatibility is the
  exact set of recorded migration identifiers, and each storefront's baseline
  creates tables under its own prefix, so a database one family storefront's
  chain built is refused by the other's. Each storefront root declares its
  floor as its service root does. The authorities share one baseline
  identifier because their tables are identical.
- `selling` depends on the core storefront, and `buying`, `buying-alkahest`,
  and `buying-arkhai-payments` on the core buyer, both role compositions. Each
  edge is an exception row in
  [`ARCHITECTURE.toml`](../../../docs/development/ARCHITECTURE.toml), which
  names the work that removes it. The stage-event emitter is not among
  `selling`'s imports from the core storefront: `ListingService`,
  `StorefrontLoops`, and `build_negotiation_runtime` take it as a required
  keyword, as the library's issuance and failure-policy code does, and each
  storefront passes its own.

## Related contracts

- [API family](spec.md)
- [API credits](../api-credits/spec.md)
- [Market composition](../market-composition/spec.md)
- [Buyer orchestration](../buyer-orchestration/spec.md)
- [Settlement configuration](../settlement-configuration/spec.md)
