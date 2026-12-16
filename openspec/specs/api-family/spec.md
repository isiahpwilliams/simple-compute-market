# api-family Specification

## Purpose

The `api` market family: the vocabulary and kit every domain selling prepaid
bearer access to an HTTP API composes — the purchase shape, issuance and its
digests, issuance evidence, the authority's key service and ledger, its metered
admission and signed usage reports, the storefront's issuance and settlement
composition and its commercial ledger, the buyer flows, the mechanism stages, and
the bearer gate — and the contributions through which a domain composes them. See the [architecture companion](architecture.md).

## Requirements

### Requirement: The api family shares one vocabulary and one kit

The `api` family's vocabulary — the purchase shape and key disposition, the
issuance request and result, the fulfillment identity and request digest, the
signed secret-free issuance evidence and portable fulfillment reference, and the
issuance label type with its label-parameterized operations — MUST live once,
in the family vocabulary package under `domains/api`, and every domain selling
prepaid bearer access MUST bind it rather than define or copy its own. The vocabulary MUST
depend only on foundation kits, never on core, a domain, a role, or a
family-kit distribution, and MUST NOT name a sibling domain's label value. Every
distribution under `domains/api` MUST import no API-selling domain and no
role, except through an edge recorded as an exception row in
`docs/development/ARCHITECTURE.toml`;
`openspec/specs/api-family/architecture.md`, "Current limits", lists those edges.

#### Scenario: Two kind literals bind the purchase shape

- **WHEN** the API-credits binding and a binding under a second kind literal
  each construct provision terms for three credits onto a new key
- **THEN** both validate the payload through the vocabulary's one definition,
  differing only in the kind literal each binds

#### Scenario: A family package imports a domain

- **WHEN** the architecture check reads an import of `arkhai_apicredits`, or of
  any later sibling domain's package, from any project under `domains/api`
- **THEN** the check fails naming the import, and no exception row excuses it

#### Scenario: A label value is sought in the vocabulary

- **WHEN** the vocabulary package is searched for `api-credits` or `inference`
- **THEN** neither appears; each is passed in by its domain

### Requirement: Family kit distributions exist only where a rule forces them

The family kit MUST be split into distributions only where the scope rule, the
route-contract pattern, or dependency weight requires it: a `contracts` package
for wire models and plain-data route declarations, a `client` package for the
typed client, one library per market side — authority, selling, buying — whose
dependencies the other sides do not need, one library for the bearer gate, and
one library per settlement mechanism and market side carrying that mechanism's
name. Dependencies among them MUST be acyclic: a side-and-mechanism library
depends on its side's library and its mechanism kit; the side libraries depend
on the vocabulary and, where they use them, on `contracts`, and only `selling`
and `buying` may depend on `client`;
`client` depends on `contracts`; the gate depends on no family distribution.

#### Scenario: A buyer plugin is installed

- **WHEN** a domain's buyer plugin and its dependencies are installed
- **THEN** the environment contains the buying library and its mechanism
  libraries, and no capacity publication, storefront shell, selling-side stage,
  or SQLAlchemy model from the selling or authority libraries

#### Scenario: An Alkahest-only storefront is installed

- **WHEN** a storefront composes only the `alkahest.v1` stage entry
- **THEN** its environment contains `selling` and the selling-side Alkahest
  library, and neither payments library nor any buying-side library

#### Scenario: The authority's dependencies are read

- **WHEN** the authority library's declared and imported dependencies are read
- **THEN** the family client is not among them

### Requirement: Route declarations are plain data adapted by the authority

The family `contracts` package MUST declare each authority route as plain data —
method, path pattern, signed operation name, admitted roles, and the path
segment naming the bound resource — and MUST NOT depend on the site kit. The
authority library MUST provide the adapter from those declarations to the site
kit's route contracts, each domain's service root MUST invoke it where it
installs the site kit's authentication middleware, and the typed client MUST
sign each request from the same declaration, so client, server, and
authentication cannot disagree.

#### Scenario: A route's roles are read on both sides

- **WHEN** the typed client signs a consume request and the authority's
  authentication admits it
- **THEN** both read the operation name and admitted roles from the one
  declaration, and the contracts package imports no site-kit module

### Requirement: Issuance digests are label-parameterized and byte-identical

The vocabulary's request digest, fulfillment identity, evidence digest, and
portable fulfillment reference MUST take the issuance label as an argument and
MUST produce, for the label `api-credits`, exactly the bytes the API-credits
domain produced before composing the kit. The authority MUST compute those
values through the vocabulary's functions and MUST NOT keep an implementation
of its own.

#### Scenario: The API-credits pins are replayed

- **WHEN** the pinned regression inputs are digested through the vocabulary with
  the label `api-credits`
- **THEN** every recorded request digest, fulfillment identity, evidence digest,
  and attestation shape matches byte for byte

#### Scenario: Two labels digest the same request

- **WHEN** one issuance request is digested under `api-credits` and under
  `inference`
- **THEN** the two digests differ, and each authority accepts only its own

### Requirement: A domain contributes through one typed bundle per side

The selling library MUST define a frozen selling bundle and the buying library
a frozen buying bundle, each typed against the packages its fields reference.
A storefront composition root MUST hand the selling library one bundle naming
the domain's issuance label, kind literals and schema identity, listing schema
and publication mapping, issuance projection, optional publication guards,
optional acceptance hook, optional delivery public-result extension, and
optional usage verifier; a buyer plugin MUST hand the buying library a bundle
naming its schema identity, filters, rendering, and commands. The kit MUST treat
every optional field's absence as valid and MUST NOT discover or import a domain
to obtain a contribution.

#### Scenario: A domain omits every optional contribution

- **WHEN** a storefront composes the selling library with no guard, no
  acceptance hook, no public-result extension, and no usage verifier
- **THEN** publication, acceptance, and delivery run with the kit's defaults,
  the storefront keeps no ledger of reported usage, and no placeholder
  implementation is supplied

#### Scenario: A domain extends the public result

- **WHEN** a storefront's bundle supplies a public-result extension and a
  delivery completes
- **THEN** the delivery's public result carries the extension beside the
  connection payload and never the bearer secret

### Requirement: The issuance projection reads the accepted listing

The selling bundle's issuance projection MUST map the listing as accepted and
pinned to the negotiation thread to the authority's issuance command's named
service identity and quota resource, and the selling library MUST combine them
with the accepted terms' quantity and key target into that command; neither
MUST read a listing changed since acceptance. The selling library MUST record
the listing as accepted with the negotiation, immutably, before the
negotiation's success is recorded, and MUST settle and issue from that
record, refusing a negotiation that has none or is asked for
another listing; only a negotiation accepted before recording existed, whose
thread is unbound, MAY issue from the stored listing. For a quota-backed
domain the selling library MUST refuse, before publication and again before
acceptance, a listing that names no quota resource, and before acceptance a
listing whose quota resource differs from the one its durable binding records.
The selling library MUST read no domain field name of its own. The address a
delivery carries is not an accepted term: it is the address the authority
resolves at issuance.

#### Scenario: A listing is republished after acceptance

- **WHEN** a listing is republished with a new service identity after a
  buyer's acceptance against the old one
- **THEN** the issuance command for that acceptance carries the identity the
  buyer accepted

#### Scenario: A listing's service changes in place after acceptance

- **WHEN** a listing's service identity changes after a buyer's acceptance
  while its quota resource stays the same
- **THEN** the issuance command carries the service recorded at acceptance

#### Scenario: An Agreement names another listing than its negotiation

- **WHEN** the accepted Agreement's listing differs from the listing its
  negotiation thread names
- **THEN** settlement is refused under every mechanism before any evidence is
  recorded or any credit issued

#### Scenario: An issuance result answers another request

- **WHEN** the authority's signed issuance result differs from the submitted
  request in its fulfillment identity, request digest, negotiation, owner,
  service, quota resource, quantity, or key target
- **THEN** no credential is stored and no fulfilled progress is recorded

#### Scenario: A quota-backed listing names no resource

- **WHEN** a domain's publication mapping yields a listing with no quota
  resource under a quota-backed profile
- **THEN** publication is refused naming the listing, and an acceptance against
  such a listing is refused before any issuance

#### Scenario: A listing's quota resource no longer matches its binding

- **WHEN** a listing's stored resource names a quota resource other than the
  one its durable binding recorded at creation
- **THEN** the source check before every seller decision and acceptance
  refuses the listing as a declared mismatch

### Requirement: A delivery's public record is safe and final

The selling library MUST refuse an issuance result that does not answer the
submitted request, recording no credential and no fulfilled progress. A
public-result extension MUST receive the issuance result without its bearer
secret, and the selling library MUST refuse, before any continuation attests or
records the delivery, an extension that is not plain data, that names a field
the delivery already publishes or keeps private, or that carries the bearer
secret anywhere. Issuance progress that reaches `ready` or `failed` MUST NOT
change afterwards.

#### Scenario: An extension carries the secret

- **WHEN** a domain's public-result extension returns the bearer secret nested
  inside another value
- **THEN** the delivery is refused before attestation and no public or private
  result is recorded

#### Scenario: A stale write reaches finished progress

- **WHEN** a delivery whose progress is `ready` receives a `provisioning` or
  `failed` write
- **THEN** the write is refused and the recorded progress is unchanged

### Requirement: A mechanism's selling-side behaviour lives in its distribution

Each selling-side mechanism distribution MUST provide its seller stage with every
collaborator injected, and through that stage its negotiation step, timer loops,
startup steps, health checks, and configuration checks. The selling library and a
domain's storefront composition MUST hold none of these; a storefront MUST register
exactly what the stages its table composes contribute.

#### Scenario: An Alkahest-only storefront starts

- **WHEN** a storefront's seller table composes only the escrow stage
- **THEN** no payment reconciliation loop is registered, and the escrow backfill runs
  at startup

#### Scenario: A payments-only storefront starts

- **WHEN** a storefront's seller table composes only the payment stage
- **THEN** no escrow backfill runs, and payment reconciliation is registered while
  payments is serviced

### Requirement: Escrow delivery is retried without repeating an effect

Under the escrow mechanism, an issuance whose outcome is unknown MUST stay open and be
re-driven under the same fulfillment identity, keeping its capacity hold; an issued
grant MUST be compensated only after a definite refusal or a definite non-submission of
its attestation. The attestation's submission MUST be recorded before it is submitted,
and an unknown outcome, or a recorded submission with no reference, MUST park the
obligation for an operator with the delivered credential stored privately.

#### Scenario: Issuance times out

- **WHEN** an issuance times out, answers a retryable server error, or loses its
  response after the authority committed
- **THEN** no failure policy runs, the hold stays, and the re-drive issues under the
  same fulfillment identity and request digest

#### Scenario: The process stops after submitting the attestation

- **WHEN** the attestation's submission was recorded and submitted, and the process
  stopped before its reference was recorded
- **THEN** the next attempt does not submit, the obligation waits for an operator, and
  the grant stands

#### Scenario: The attestation's outcome is unknown

- **WHEN** the chain's answer to the attestation is lost
- **THEN** the obligation waits for an operator, the buyer's credential is readable
  from its private result, and no re-drive submits again

### Requirement: Accepted deals are serviced after their mechanism stops publishing

A storefront MUST build the servicing client of every mechanism its configuration
names, enabled for publication or not, so obligations accepted under a mechanism are
serviced after it is disabled and the storefront restarts. A disabled section whose
client cannot be built MUST NOT stop startup.

#### Scenario: A mechanism is disabled after acceptance

- **WHEN** an obligation is accepted under the escrow, the escrow is disabled, and the
  storefront restarts
- **THEN** the restarted storefront's servicing worker checks and collects it

### Requirement: Each domain composes the authority kit in its own service root

The authority library MUST own the key service, the prepaid ledger, the
quota-as-capacity composition, the provider's routes and their endpoint
records, the models and migration chain, the
framework-free route services, and the route-declaration adapter, and MUST NOT
construct an application, install authentication, or mount routes. Each
API-selling domain MUST have a service composition root that creates the
application, reads configuration, constructs the authority library's
collaborators, installs the site kit's authentication over the adapted
declarations, mounts the authority's routers and any routes the domain
contributes, and passes the library its issuance label and one validated,
immutable capacity profile — offering mode, seeded pool provider, identity, and
label, deliverable and advertisable modes, and backing.
The authority library MUST read every such value from the profile and MUST name
no domain's value itself. Deployments of different domains MUST NOT share a
database or key namespace.

#### Scenario: The API-credits root composes the kit

- **WHEN** the API-credits service starts
- **THEN** its distribution name, image, entry point, and version response
  are unchanged, and every authority behaviour is served by
  the authority library under the `api-credits` label and the API-credits
  capacity profile

#### Scenario: A reservation under another offering mode

- **WHEN** a root passes a profile whose offering mode is `inference` and a
  reservation names `inference`
- **THEN** the authority admits it, and a reservation naming `api_credits` is
  refused under that profile

#### Scenario: A domain contributes a route

- **WHEN** a domain's service root mounts a router its own package supplies
  beside the authority's routers
- **THEN** the route is served behind the same authentication, resolves to
  exactly one declaration, and the authority library is unchanged

### Requirement: The bearer gate is one published family package

The bearer gate — the framework-neutral gate, its ASGI adapter, its
configuration, its client for the authority's verify, consume, reserve and settle,
and its optional identity signing — MUST live in one family library whose runtime dependencies are httpx
alone, with the identity kit as an optional extra, depending on no other family
distribution and parameterized by environment prefix and label. Its local
spelling of the routes it calls — methods, paths, signed operation names,
request and response fields, and error codes — MUST be held equal to the
`contracts` package's declarations by a test that is a development dependency
only. The Python gate MUST remain the reference implementation that replays the
cross-language conformance trace. The gate MUST be published under its own
distribution name, and the repository MUST NOT publish a second distribution
carrying the same code under another name.

#### Scenario: The gate's spelling drifts

- **WHEN** a route's operation name or error code changes in `contracts` and
  not in the gate
- **THEN** the parity test fails naming the route, while the gate's runtime
  dependencies remain httpx alone

#### Scenario: The published packages are listed

- **WHEN** the published-packages table and the publish workflow are read
- **THEN** the gate library appears once, under its own name, and no
  API-credits-named middleware distribution appears

#### Scenario: The conformance trace is replayed

- **WHEN** the Python conformance runner replays the recorded session against
  the relocated gate
- **THEN** every step's decision, error code, purchase pointer, and
  collaborator call counts match the trace

### Requirement: A gate's cached verification answers only for the secret that earned it

Every bearer gate — the Python reference and the TypeScript and Rust gates that
replay the same conformance trace — MAY cache a verification, and a cached
verification MUST authorize only the exact secret that earned it, compared by a
fingerprint of the secret rather than by the key identifier, which any bearer
header carries. A secret the gate has not cached MUST be verified with the
authority. A refusal of a secret other than the cached one MUST NOT evict the
cached credential. Verifications MUST install in the order they started, by a
ticket the gate issues, so an answer from a verification that started earlier
never replaces one that started later.

#### Scenario: A second secret presents a cached key identifier

- **WHEN** a request carries a key identifier the gate has cached with a
  different secret
- **THEN** the gate verifies the presented secret with the authority, and a
  refusal leaves the cached credential in place

#### Scenario: Two verifications of one secret overlap

- **WHEN** a verification that started earlier answers after one that started
  later
- **THEN** the gate keeps the later verification's answer

#### Scenario: Every gate replays the trace

- **WHEN** the Python, TypeScript, and Rust conformance runners replay the
  recorded session
- **THEN** each asserts the secret every verification sends, and each gate's
  own tests hold its verifications to ticket order

### Requirement: Route services are kit-owned and bindings are composition-owned

Each route the selling or authority library serves MUST have a framework-free
route service in that library that validates and performs the route and reports
refusals as errors carrying a status code, and an HTTP binding in the
composition that mounts it — a domain's storefront or a domain's service root.
A binding MUST hold no business logic beyond mapping the route to its service
and its error to a response.

#### Scenario: A storefront binds the negotiate route

- **WHEN** the API-credits storefront mounts its negotiate route
- **THEN** the controller delegates every decision to the selling library's
  route service, and the same service would serve any other domain's binding
  unchanged

### Requirement: A storefront's authentication verifies what was sent and records every outcome

The storefront authentication the selling library binds MUST verify each
role's signature over the request body as the caller sent it, never over a
re-serialization that drops or adds fields, and MUST record every
authenticated outcome — administrator, buyer, and seller alike — so an exact
retry of a mutation replays the recorded outcome whether or not its replay
lease has lapsed.

#### Scenario: A client states an optional field as null

- **WHEN** a buyer signs and sends a continuation whose optional fields are
  stated as null, and another sends one leaving them out
- **THEN** both verify, and each is dispatched once

#### Scenario: A seller retries a mutation after its lease

- **WHEN** a seller's close is dispatched and the same signed request is sent
  again after the replay lease has lapsed
- **THEN** the recorded outcome is answered and the close does not run again

### Requirement: A configuration refusal names the composing storefront's key

The selling library MUST read no configuration itself; a refusal for a setting
it needs — the pricing floor, the capacity sites — MUST name the setting as the
composing storefront passed it, in that storefront's own spelling.

#### Scenario: A configuration refusal names the storefront's key

- **WHEN** a negotiation needs the pricing floor and the storefront's
  configuration states none, or states one that is not decimal text
- **THEN** the refusal names the floor setting as that storefront's
  configuration spells it, which the storefront passed to the selling library,
  and the library read no configuration itself

### Requirement: An opening is recorded in one transaction

The selling library MUST record a negotiation's opening — the thread, its
opening message, its listing's binding, and its purchase terms — in one
transaction, through the negotiation runtime's opening unit of work, so a
failure in any of those writes leaves none of them and no continuation finds a
bound thread without the terms it validates against.

#### Scenario: The opening's last write fails

- **WHEN** the thread, its opening message, and its binding have been written
  and the purchase-terms write fails
- **THEN** the opening is refused and the database holds no thread, message,
  binding, or terms for the negotiation

### Requirement: The purchase shape admits two key dispositions and an exact quantity

The family vocabulary's purchase shape MUST admit exactly two key dispositions:
a new key naming no `key_id`, and an existing key naming a non-blank `key_id`.
Its `quantity` MUST be an integer of at least one in the uint256 domain, given
as a JSON integer or as decimal-digit text, and constructing a purchase MUST NOT
convert, round or truncate the quantity it is given. Every domain that binds the
shape inherits these refusals unchanged.

#### Scenario: A malformed key disposition is received

- **WHEN** provision terms under any bound kind carry a new key with a `key_id`,
  or an existing key whose `key_id` is empty or whitespace
- **THEN** validation refuses the terms

#### Scenario: A quantity is not an exact integer

- **WHEN** provision terms carry a quantity of `true`, `1.0`, `1.5`, `"1.5"`,
  `"-5"`, `"1e3"` or `" 5"`, or a purchase is constructed with a quantity of `1.5`
- **THEN** validation refuses it rather than coercing or truncating it

#### Scenario: A quantity beyond the JSON-safe range is purchased

- **WHEN** provision terms carry a quantity of `"100000000000000000000"`
- **THEN** validation accepts exactly that quantity, and `5` and `"5"` are read
  as the same quantity

### Requirement: The gate verifies and charges in separable steps

The bearer gate MUST expose key verification separately from the charge, with
the same authority exchanges and cached state as its single authorize
operation, so a composition can run a check between a verified key and its
charge without charging a request it then refuses.

#### Scenario: A check between verification and charge refuses

- **WHEN** a composition verifies a key, runs its own check, and refuses
- **THEN** the key's balance is unchanged and the authority saw only the
  verification

### Requirement: The gate settles an authority refusal by what it refused

A refusal of the key itself — revoked, out of scope, or unknown — MUST deny
the key from then on as its verification would, whether it came from a single
charge or a batch, and MUST NOT be reported as exhausted credit. A refusal of
the key's credit MUST be answered `402` by the gate itself only for a
configured recheck window, after which the next request is charged at the
authority, so a key topped up meanwhile is admitted without waiting for its
verification to expire.

A refusal is an answer naming its reason: a `4xx` with an error code, or a
batch item with a reason. A refusal other than of the key or its credit — such
as `scope_required` — is of the gate's own call: the request MUST be denied
`502` with that code, and neither the key's balance nor its credit touched. A
consume answered with no result and no refusal — a `5xx`, an unreadable body,
or no answer at all — MUST be denied `503 credits_unavailable`, with no purchase
pointer, leaving the key neither exhausted nor its estimate lowered; the key's
charges MUST then be made at the authority until it answers for the key again,
since its balance may already include the unanswered charge.
A verification with no readable answer — a transport error, a `5xx`, an
unreadable body, a field not of its declared type, or an answer that cannot be
authenticated as the authority's — MUST be denied `503
credits_unavailable` and recorded nowhere, so it neither invalidates a good
key nor admits a refused one.

#### Scenario: A batch reports the key revoked

- **WHEN** a batch settles with the authority answering one of its items
  `key_revoked`
- **THEN** the key's next request is denied `403 key_revoked`, not `402`

#### Scenario: A key exhausted and then topped up

- **WHEN** the authority refuses a key for insufficient credit and the key is
  topped up before its verification expires
- **THEN** requests inside the recheck window are denied `402` without an
  authority call, and the first request after it is charged and admitted

#### Scenario: A consume goes unanswered

- **WHEN** the authority answers a consume `503` with no named refusal
- **THEN** the request is denied `503 credits_unavailable` without a purchase
  pointer, and the key's next request is charged at the authority even though
  its estimate would admit it optimistically

### Requirement: The gate charges a key in the order it admitted the key's requests

A charge the gate sends to the authority synchronously MUST reach it after
every charge of the same key admitted before it and still queued, so a request
already served is never refused for credit a later charge took. When those
older charges go unanswered, or the authority cannot be reached, the
synchronous charge MUST be refused `503 batch_unavailable` without being
consumed. Closing the gate MUST wait for every charge in progress, batched or
synchronous, including another close; offer the queued charges in each key's
admission order, draining no further a key whose answer is lost; and raise the
charges left unsettled rather than return as though they were settled. Once
closed,
the gate MUST refuse verification and charging `503 gate_closed` without
calling the authority.

#### Scenario: A queued charge and a later synchronous charge share the last credit

- **WHEN** a key with 10 credits has a 6-credit charge queued and a second
  6-credit request falls below the low-balance threshold
- **THEN** the queued charge is settled first, and the second request is
  denied `402`

#### Scenario: A synchronous charge arrives while the gate closes

- **WHEN** a charge is being consumed synchronously while the gate closes
- **THEN** closing returns only after the authority has answered it

#### Scenario: A batch answer is lost while the gate closes

- **WHEN** the authority's answer to a batch offered while closing is lost
- **THEN** closing sends no later charge of that key and raises the key's
  charges as unsettled, each with its idempotency key

#### Scenario: A request finishes verifying after the gate has closed

- **WHEN** a request's verification completes after closing has returned
- **THEN** its charge is refused `503 gate_closed` and the authority is not
  called

### Requirement: The public-result extension receives the delivery's settlement context

The selling library MUST call a domain's public-result extension with the
accepted listing resource, the secret-free issuance result, and a delivery
context naming the agreed settlement mechanism and the settlement stage's
reference, so a domain whose public record is the family's materialization can
build it from the extension's inputs alone. A domain that supplies no
extension MUST see no change to its delivery.

#### Scenario: A domain builds its materialization in the extension

- **WHEN** a storefront's bundle supplies a public-result extension and a
  delivery completes from verified Alkahest evidence
- **THEN** the extension receives the mechanism and the escrow uid beside the
  listing and the result, and the public result carries what it returns

#### Scenario: API credits delivers without an extension

- **WHEN** the API-credits storefront, which supplies no extension, completes
  a delivery
- **THEN** its public result is byte-identical to the result before the
  context existed

### Requirement: The issuance subject may carry accepted terms

The family issuance subject MAY carry the accepted terms as canonical JSON and
their digest, which travel together, and beside them a per-request charge,
which the domain's projection reads from the accepted listing and the
settlement option the accepted Agreement selected, both of which the delivery
carries to it; a subject carrying terms MAY pin no charge, as a domain whose
keys are debited at settle pins none, and a charge MUST NOT be pinned without
terms. A delivery from stored
evidence that records no selected option, as a released storefront stored it,
MUST still issue, except for a domain whose projection pins the option, which
MUST refuse it before anything is issued; the charge is an integer of at least one in the
uint256 domain, carried in canonical forms as "Quantities and balances are exact
beyond 2^53" states. When present, the digest and the charge MUST enter the issuance request
digest and the signed evidence, the authority MUST verify the
digest against the payload and record the terms, their digest and any charge in a table of its own beside
the grant, leaving the grant table's columns unchanged, and `verify` MUST
return the key's pinned terms and digest, and its charge where one is pinned; what is absent MUST be
omitted rather than serialised as null, so digests, evidence, and `verify`
are byte-identical to their form before the fields existed.

#### Scenario: API credits issues without terms

- **WHEN** an API-credits issuance request, which sets neither value, is
  digested and its key verified
- **THEN** the digest, the evidence, and the verify response match the
  recorded pins byte for byte

#### Scenario: A released storefront's stored evidence is delivered

- **WHEN** an API-credits delivery reads settlement evidence stored by
  `marketplace-v0.4.0`'s storefront, which records no selected option
- **THEN** it issues, and its issuance request matches the recorded pins byte
  for byte

#### Scenario: Terms are pinned with no charge

- **WHEN** an issuance request carries accepted terms and their digest and no
  per-request charge
- **THEN** the authority records the terms and digest with no charge, `verify`
  returns them with no `request_charge`, and the request's digest carries the
  terms digest alone

#### Scenario: A charge is pinned without terms

- **WHEN** an issuance request carries a per-request charge and no accepted
  terms
- **THEN** the request is refused before anything is issued

#### Scenario: The migrate command creates the terms table

- **WHEN** an authority's migrate command runs against a database its chain
  built before the terms table's migration was appended
- **THEN** the appended migration creates the terms table and is recorded, the
  grant table's columns are unchanged, and existing grants read as unpinned

#### Scenario: The application start only checks

- **WHEN** an authority application starts against a database that lacks the
  terms table's migration
- **THEN** it issues no DDL and refuses the database as behind, naming its
  migrate command and the pending migration

#### Scenario: An image without the terms migration meets a migrated database

- **WHEN** an authority image whose chain lacks the terms table's migration is
  started, or its migrate command run, against a database recording it
- **THEN** the database is refused as ahead, naming the unknown migration, and
  nothing is applied

#### Scenario: Metering reads the accepted terms

- **WHEN** a later consumer prices a request against a grant issued with
  accepted terms
- **THEN** the authority supplies the grant's full accepted terms, verified
  against their digest, without consulting the storefront

### Requirement: A key is scoped to its first grant

The authority MUST bind a key to the service, resource, and accepted terms
digest of the grant that created it and MUST refuse an existing-key issuance
whose service, resource, or terms differ, naming the refusal, so a key's one
balance is only ever spent on what every one of its grants bought, at the
charge each was bought at. `verify`, `consume`, and each batched consume item
MAY carry the caller's expected service and resource; when present, the
authority MUST refuse a key whose first grant's scope differs, uncharged, with
a named status, and when absent it MUST NOT refuse the call or item by scope. A
gate with a configured scope MUST send it on every one of these calls, and
MUST NOT admit a charge on a verification the authority has since refused. The
authority MUST refuse, uncharged and naming the refusal `charge_mismatch`, a
`consume` or a batched consume item whose amount differs from the request
charge pinned on the key's first grant; a key of a domain that meters nothing
whose first grant pins none MUST be charged the amount sent. The authority MUST answer a consume whose
idempotency key is already recorded for its key as a duplicate, charging
nothing, when its amount is the amount recorded under it or its key's first
grant pins none, after refusing an unknown or out-of-scope key and before judging the
key's status. It MUST apply the `charge_mismatch` refusal after the refusals
of the key itself — unknown, out of scope, or revoked — and before weighing
the balance, to a repeat at another amount under a recorded idempotency key
as to any other consume, and the refusal MUST carry the key's balance. On a key
of a domain whose authority composes a usage contribution, the authority MUST
refuse a `consume` and each batched consume item, uncharged and naming the
refusal `metered_key`, after refusing an unknown or out-of-scope key and before
anything else, so a metered key is debited by settle alone.

#### Scenario: A key is topped up from another listing

- **WHEN** a buyer who holds a key issued for one listing purchases onto that
  key from a listing with a different service or resource
- **THEN** issuance is refused naming the key's scope, no grant is recorded,
  and the key's balance is unchanged

#### Scenario: A key is presented at a meter for another route

- **WHEN** a funded key issued for one service and resource is presented to a
  meter for a route naming another, under the same authority
- **THEN** the authority refuses the verification by scope, the meter answers
  `403`, the model server receives nothing, and the key's balance is
  unchanged

#### Scenario: A pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a key whose first grant
  pins a request charge of one
- **THEN** the authority answers `409 charge_mismatch` carrying the key's
  balance, which is unchanged

#### Scenario: A revoked pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a revoked key whose
  first grant pins a request charge of one
- **THEN** the authority refuses it as revoked, not as a mismatch

#### Scenario: A request is repeated at another amount

- **WHEN** a trusted caller repeats an applied consume under the same
  idempotency key at an amount other than the key's pinned charge
- **THEN** the authority refuses it as `charge_mismatch`, not as a duplicate

#### Scenario: A pinned key's consume is retried after its key was revoked

- **WHEN** a consume at a key's pinned charge applies, its acknowledgement is
  lost, the key is then revoked, and the consume's exact retry arrives
- **THEN** the authority answers it as a duplicate, charging nothing, rather
  than refusing it as revoked

#### Scenario: A batch carries one mismatched item

- **WHEN** a batched consume carries an item whose amount differs from its
  key's pinned charge among items that match theirs
- **THEN** that item's outcome is the refusal `charge_mismatch` in its place,
  and every other item is applied

#### Scenario: An unpinned key is charged the amount sent

- **WHEN** a trusted caller consumes any amount within its balance from a key
  of a domain that meters nothing whose first grant pins no charge
- **THEN** the amount sent is debited

#### Scenario: A batch carries an item on a metered key

- **WHEN** a batched consume reaches an authority composing a usage
  contribution, each item naming a known key in its scope
- **THEN** each item's outcome is the refusal `metered_key`, and no key's
  allowance changes

### Requirement: A delivered credential names the service it was bought for

The buying library MUST show a delivered credential's service name, taken from
the delivery's connection details, beside its key and base URL under the
domain's own label, and MUST record it with the credential's other non-secret
fields.

#### Scenario: A purchase delivers a key

- **WHEN** a settlement delivers a key whose connection details name its
  service
- **THEN** the buyer is shown the key, the base URL, and the service name under
  the domain's label, and the run log records the name but not the secret

### Requirement: The buying library keeps a delivered credential private

The api family's buying library MUST write every run-log event of its buy, negotiate, and settle flows through a log that removes a delivered credential's secret wherever it appears, MUST save a delivered secret through the credential store its settlement composition holds, and MUST register the command that retrieves a run's credential in every domain's command group. A mechanism stage MUST NOT write or print a delivered secret.

#### Scenario: A mechanism stage records a seller status

- **WHEN** a mechanism stage records a seller status body that carries the delivered credential
- **THEN** the run log holds the body without the secret

#### Scenario: A domain registers its buyer commands

- **WHEN** a buyer plugin registers the buying library's command group
- **THEN** the group carries the `credentials show` command

### Requirement: A buyer stage adds no mechanism override to a normal command

A buyer stage of the api family MUST NOT contribute an option that overrides a mechanism input — wallet, signing key, chain, token, decimals, or settlement identity — to the buying library's `buy`, `negotiate`, or `settle` command. The buying library MUST hand a stage the selected matches when it scales explicit prices, so a stage derives the price scale from what was selected.

#### Scenario: The Alkahest buyer stage is composed

- **WHEN** a buyer plugin composes the buyer-side Alkahest stage
- **THEN** the stage contributes no option to any command

#### Scenario: A stage scales explicit prices

- **WHEN** a buy has explicit prices and has selected its matches
- **THEN** each stage scales them from the selected matches it proposed for

### Requirement: The authority holds the provider's routes

The family's authority library MUST hold each route its provider serves as one
record its operator registers whole: the route's identity, its pool, its
capacity in units, whether it is enabled, the address buyers call, and its
domain's resource block naming what is served. Registering a route MUST write,
in one transaction, a capacity declaration in the site ledger — the route's
identity as the resource identity, the domain's offering mode as the resource
type, and the resource block as one declaration attribute that is the
declaration's domain view configuration — and an endpoint record holding the
address. A route's identity MUST be admitted wherever a release could have
declared a resource under it — one to 255 characters with no `/` and no
ASCII control character, and not `.` or `..` — and the family's client MUST refuse,
naming it, an identity a signed request cannot carry, which is registered by
document alone. The address MUST be an
absolute `http` or `https` URL with a host, MUST hold no whitespace or control
character, no credentials, no query, and no fragment, and any port it states
MUST be in range; it MUST be stored and delivered as given, MUST NOT be
probed, and MUST NOT appear in the declaration or in any projection. Each
domain MUST validate its own resource block at registration, by a kind that
names the block's own contract and not the listing's.

The authority MUST refuse a registration that would give a pool two enabled
routes with one service identity, judging a single request against the routes
as stored and a route-definitions document against the routes as the whole
document leaves them, whatever the order of its entries. A service identity
MUST be one to 255 characters, and one no grant already records MUST have no
surrounding whitespace and no control character. The authority MUST refuse a registration whose service
identity differs from the one its stored declaration states; where the stored
declaration states none, it MUST refuse a service identity that no issuance
grant recorded under that resource names, naming the services recorded, MUST
admit any one of the services those grants name, and MUST check nothing where
no grant is recorded. The authority MUST refuse, writing nothing, the site's
capacity resource declaration for a resource that has an endpoint record, so
that a route's declaration is written only by registering the route. A route
MUST NOT be deleted: it is withdrawn by registering it not enabled, and its
records stay.

Registration — one route, or a route-definitions document, with a mode that
validates a document without applying it — and the site's capacity resource
declaration MUST admit the operator alone. A read of the registered routes
with their addresses MUST admit the seller and service roles, and an export
of them as a route-definitions document that applies unchanged MUST admit the
operator alone. A
route-definitions document is authoritative when submitted: applying one MUST
replace each route it names whose stored form differs, MUST keep each route it
does not name, MUST apply nothing when any entry is refused, and MUST answer
with each route it created, updated, or left unchanged, as its validating mode
does without applying. At startup the authority MUST apply a
route-definitions document from a configured path once per document digest,
MUST stop when the document cannot be applied, and MUST NOT report healthy
before it has done so.

#### Scenario: A route is registered

- **WHEN** the operator registers a route naming a pool, a capacity, an
  address, and a resource block
- **THEN** the site ledger holds its declaration and the authority its
  endpoint record, both or neither

#### Scenario: A route states an address that is not a URL

- **WHEN** the operator registers a route whose address is not an absolute
  `http` or `https` URL
- **THEN** the registration is refused and nothing is written

#### Scenario: A route is named as an existing resource is

- **WHEN** the operator registers a route whose identity is one the site
  already holds a declaration under, with characters a narrower pattern would
  refuse
- **THEN** the route is registered under that identity

#### Scenario: A route states an address with a query or credentials

- **WHEN** the operator registers a route whose address carries a query,
  credentials, a fragment, whitespace, or a port out of range
- **THEN** the registration is refused and nothing is written

#### Scenario: A resource block is of another domain's kind

- **WHEN** the operator registers at one domain's authority a route whose
  resource block names another domain's kind
- **THEN** the registration is refused and nothing is written

#### Scenario: A second route serves the same identity

- **WHEN** the operator registers an enabled route whose service identity an
  enabled route in the same pool already has
- **THEN** the registration is refused naming the route that holds it

#### Scenario: A route's service identity is changed

- **WHEN** the operator registers an existing route identity with another
  service identity
- **THEN** the registration is refused and the stored route is unchanged

#### Scenario: A route names a service no grant on its resource records

- **WHEN** the operator registers, over a resource whose stored declaration
  states no service identity, a route naming a service that none of the
  resource's issuance grants names
- **THEN** the registration is refused naming the services recorded, and
  nothing is written

#### Scenario: A resource's grants name several services

- **WHEN** the operator registers, over a resource whose issuance grants name
  two services, a route naming one of them
- **THEN** the route is registered, and every key scoped to the other service
  keeps its balance

#### Scenario: A document moves an identity between routes

- **WHEN** a route-definitions document withdraws one route and enables
  another with the same service identity, in either order
- **THEN** the document is applied

#### Scenario: A document leaves two routes one identity

- **WHEN** a route-definitions document, as a whole, leaves two enabled routes
  of one pool with one service identity
- **THEN** it is refused naming both entries, and nothing is applied

#### Scenario: A route's resource is declared as capacity

- **WHEN** the operator declares, through the site's capacity resource
  declaration, a resource that has an endpoint record
- **THEN** the declaration is refused as a conflict and the route is unchanged

#### Scenario: A resource that is no route is declared as capacity

- **WHEN** a capacity resource with no endpoint record is declared
- **THEN** it is declared as the site declares any

#### Scenario: The routes are exported

- **WHEN** the operator exports the registered routes and applies the export
  as a route-definitions document
- **THEN** every route is left unchanged

#### Scenario: A storefront declares a capacity resource

- **WHEN** a caller holding the seller role declares a capacity resource at
  the authority
- **THEN** the request is refused as one only the operator may make

#### Scenario: A storefront registers a route

- **WHEN** a caller holding the seller role registers a route or submits a
  route-definitions document
- **THEN** the request is refused as one only the operator may make

#### Scenario: A service reads the routes

- **WHEN** a caller holding the seller or the service role reads the
  registered routes
- **THEN** it receives each route with its address

#### Scenario: A later document omits a route

- **WHEN** the authority starts with a route-definitions document that does
  not name a route an earlier document registered
- **THEN** the route is kept as it was

#### Scenario: A route changed by request survives a restart

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority restarts with the same document
- **THEN** the route is as the request left it

#### Scenario: A changed document replaces a route changed by request

- **GIVEN** a route the operator changed by request after the document
  registered it
- **WHEN** the authority starts with a changed document that still names the
  route
- **THEN** the route is as the document states it

#### Scenario: A document is validated without applying it

- **WHEN** the operator submits a route-definitions document in the
  validating mode
- **THEN** the answer names each route the document would create, update, or
  leave unchanged, and no route is changed

#### Scenario: A document holds a refused entry

- **WHEN** a route-definitions document holds one entry the authority refuses
- **THEN** no entry of the document is applied, and at startup the authority
  stops without reporting healthy

#### Scenario: A route is withdrawn

- **WHEN** the operator registers a route as not enabled
- **THEN** its declaration, its endpoint record, and every grant naming it
  remain

### Requirement: A route's served facts reach the storefront as a publication view

The authority MUST publish each route's resource block as the domain
publication view of its resource-pool projection entry, built from the route's
declaration, MUST withhold the attribute holding the block from the entry's
attributes, and MUST publish that view only for a declaration that has an
endpoint record. A declaration with no endpoint record MUST project as the
site projects any declaration, with its own enabled state and no view of the
domain.

#### Scenario: A storefront reads the projection

- **WHEN** a storefront reads the resource-pool projection of an authority
  holding one enabled route
- **THEN** the route's entry carries its served facts under its domain's view,
  no attribute repeating them, and no address

#### Scenario: A resource has no endpoint record

- **WHEN** the site ledger holds a declaration no route registered
- **THEN** its projected entry carries its own enabled state and no view of
  the domain, and a storefront derives no listing from it

### Requirement: Api-family listings are derived from registered routes

An api-family storefront MUST derive its listings from the site projections it
holds of its authority, joined with the configured offers its configuration states, and
MUST NOT create a listing from a request's arguments. For each enabled route —
a projected entry carrying its domain's publication view — whose service
identity a configured offer names it MUST derive one listing: what is served from the
route's publication view, and the display name, price, and settlement options
from the configured offer. A configured offer MUST NOT state a served fact. The storefront MUST
derive at most one open listing per route: it MUST refuse, naming the route, a
second configured offer naming a service identity an earlier one names. It MUST publish
nothing for a route no configured offer names or a configured offer no route serves. An open
listing whose configured offer is removed MUST close through reconciliation and reopen
under the same identity when it is stated again, unless its seller
closed it. The storefront MUST hold, neither refreshing nor closing it, a
listing whose configured offer it cannot read, whose derived listing the domain refuses
to build, or whose route's pool declarations do not resolve, and MUST hold every listing while a configured offer cannot be
attributed to a service identity. It MUST NOT publish a listing its seller
closed, MUST NOT republish an open paused one, and MUST NOT publish by any
path a listing that records neither a settlement option nor an accepted
escrow. A site whose projection refresh fails MUST keep deriving from its
last complete generation, and a site never loaded MUST decide nothing.

Where a storefront derives its listings, the derivation cycle alone MUST
close and reopen them, one pass at a time: it MUST close an exhausted backed
listing whatever else holds it, but MUST hold one whose route's pool
declarations do not resolve while its route is enabled, against which an acceptance is refused as a
declared mismatch, and a failed delivery's release MUST reopen
only through an entry that closes and then reopens existing listings on the
availability it is given.

A route the projection carries with a problem building its view MUST hold its
listing unless the route is not enabled, and an acceptance against it MUST be
refused as a declared mismatch naming the site's problem. A route that is not
enabled, or that the projection carries with neither its view nor a problem
building it, MUST close its listing as a withdrawn source whether or not the
listing's backing bounds availability and whether or not its pool's
declarations resolve, and an acceptance against such a
listing MUST be refused as a declared mismatch; the storefront MUST read the
route's own enabled state from the projection. A listing so closed MUST reopen
under the same identity when its route is enabled again, unless its seller
closed it. A storefront that cannot reach its authority MUST close and reopen
nothing. A seller MUST be able to reopen, through the storefront's resume
route, a listing they closed whose source supports it. The resume MUST run
the source check an acceptance runs before it writes anything: where the
check supports the listing, it MUST clear the seller's close and the pause
and publish it; where the check cannot confirm the source, it MUST be
refused as unavailable for a new request, writing nothing; where the check
answers a declared mismatch or unavailable, or the route's view cannot be
built, it MUST be refused as a conflict naming the reason, writing nothing,
and the listing MUST NOT reopen by itself when its source returns. A resume
of a listing that records neither a settlement option nor an accepted escrow
MUST open it and clear its pause without the check and withhold it from
every registry. A resume of a listing reconciliation closed MUST be refused
as a conflict, leaving it as it was. A seller's close and pause bind the
listing: a route moved to another pool or registered under another identity
derives a listing they do not bind.

#### Scenario: Two routes serve two models

- **WHEN** an authority holds two enabled routes with different service
  identities and the storefront's configuration states a configured offer for each
- **THEN** the storefront publishes two listings, neither stating an address

#### Scenario: A route has no configured offer

- **WHEN** an authority holds an enabled route whose service identity no configured
  offer names
- **THEN** no listing is published for it

#### Scenario: A configured offer has no route

- **WHEN** the storefront's configuration states a configured offer for a service
  identity no enabled route has
- **THEN** no listing is published for it

#### Scenario: Two configured offers name one service identity

- **WHEN** the storefront's configuration states two configured offers for the
  service identity of one route
- **THEN** one listing is derived for the route, and the second configured
  offer is refused naming the route

#### Scenario: A configured offer states a served fact

- **WHEN** a configured offer states a field its route's publication view states
- **THEN** the configured offer is refused and no listing is derived from it

#### Scenario: A configured offer cannot be read

- **WHEN** a published listing's configured offer can no longer be read
- **THEN** the listing is held, neither refreshed nor closed

#### Scenario: A request asks for a listing

- **WHEN** a seller's request asks the storefront to create a listing from its
  arguments
- **THEN** the storefront serves no such route and no listing is created

#### Scenario: A configured offer is removed and stated again

- **WHEN** an open listing's configured offer is removed from the storefront's
  configuration, and later stated again
- **THEN** the listing closes through reconciliation, and the same listing
  reopens

#### Scenario: The site could not build a route's view

- **WHEN** the projection carries an enabled route with a problem building its
  view, and a buyer accepts against its listing
- **THEN** the listing is held, neither refreshed nor closed, and the
  acceptance is refused as a declared mismatch naming the site's problem

#### Scenario: A held listing's route is exhausted

- **WHEN** a backed listing is held because its configured offer cannot be read, and its
  route has no unit left
- **THEN** the listing closes as unavailable

#### Scenario: A site's refresh fails

- **WHEN** the storefront cannot refresh a site's projection it had loaded
- **THEN** that site's listings keep deriving from its last complete
  generation

#### Scenario: A seller resumes a listing whose route is withdrawn

- **WHEN** a seller resumes a listing they closed whose route is registered as
  not enabled
- **THEN** the resume is refused as a conflict naming the withdrawn route, the
  listing stays closed by its seller with its pause as it was, and it
  does not reopen when the route is enabled again until its seller resumes it

#### Scenario: A seller resumes a listing whose source cannot be confirmed

- **WHEN** a seller resumes a listing they closed while its site cannot be
  read
- **THEN** the resume is refused as unavailable, nothing is written, and a
  new resume once the site is read publishes it where its source supports it

#### Scenario: A seller resumes a listing with no terms yet

- **WHEN** a seller resumes a successor that records neither a settlement
  option nor an accepted escrow
- **THEN** the listing is open and withheld from every registry, and a later
  cycle that writes its terms publishes it

#### Scenario: A route is moved to another pool

- **WHEN** the operator registers a route, whose listing its seller closed, in
  another pool
- **THEN** a new listing is derived for it, open, and the earlier listing
  stays closed by its seller

#### Scenario: An unbacked route is withdrawn

- **WHEN** the operator registers as not enabled a route in a pool whose
  backing does not bound availability
- **THEN** the route's open listing closes, and an acceptance against it is
  refused as a declared mismatch

#### Scenario: A route leaves the projection

- **WHEN** the projection the storefront holds no longer carries an open
  listing's route with its view
- **THEN** the listing closes as a withdrawn source

#### Scenario: A withdrawn route is enabled again

- **WHEN** a route whose listing reconciliation closed is registered enabled
  again
- **THEN** the same listing reopens

#### Scenario: A seller-closed listing's route is enabled again

- **WHEN** a route is registered enabled again while its listing is closed by
  its seller
- **THEN** the listing stays closed

#### Scenario: The authority cannot be reached

- **WHEN** the storefront cannot read its authority's projections
- **THEN** it closes and reopens no listing

#### Scenario: A seller reopens their own close

- **WHEN** a seller resumes a listing they closed whose source supports it
- **THEN** the listing is open, published, and reconciled like any other

### Requirement: Issuance resolves and records the route's address

An issuance result that carries an address MUST be a version of the result of
its own, and the request MUST keep its version and its digest. A request MAY
name, outside its digest, the result versions its caller accepts, and a read
of an issuance MAY name them too; a request naming none is a caller of the
earlier release. The authority MUST answer the highest version it supports
among those named, choosing from the names alone, and MUST refuse, naming the
versions it supports and before writing anything, a request or read that
names none it supports. To a caller that names none the authority MUST issue
as it did before routes and answer the earlier version, with no address and
none of the refusals below. The family's client MUST read both versions and
MUST name the versions its composer gives it, and none where it gives none.
The authority's administrator system status MUST report, as
`last_unaddressed_issuance_at`, when the latest grant made by issuance that
records no address was granted, as an ISO 8601 UTC time, or null where no such
grant exists, grants made before routes included.

To a caller that accepts the version carrying an address, the authority MUST
answer a repeated issuance from its recorded fulfillment
before judging the route, and MUST judge the route before the key. For a
fulfillment it has not recorded it MUST refuse, naming the refusal:

- as a route not registered, with a status its callers retry, a resource that
  has a declaration and no endpoint record, keeping any capacity hold placed for
  the purchase;
- as an unavailable route, finally, a resource with no declaration, and a
  route that is not enabled unless a live capacity hold exists for the purchase;
- as a service mismatch, finally, a request whose service identity differs
  from the route's.

A hold placed while its route was enabled MUST commit after the route is
withdrawn. The selling library MUST retry an issuance refused as a route not
registered, running no failure action, for as long as the purchase is
re-driven.

Such a result MUST carry the route's address, outside the request digest.
The authority MUST record the address it returned with the grant and MUST
return that recorded address on every repeat, whatever the route's address or
enabled state has become. A repeat MUST NOT be judged as a route: on a repeat
of a grant with no recorded address the authority MUST record and return the
address of the resource's endpoint record, whatever the route's enabled state
or service, and where the resource has none MUST refuse the repeat as a route
not registered, writing nothing. A read MUST record nothing: it answers the
version carrying an address only where the grant records one. Comparing a
result with its request MUST NOT compare the address.

#### Scenario: A resource awaits its route

- **WHEN** a purchase accepted before routes existed is settled while its
  resource has a declaration and no endpoint record
- **THEN** issuance is refused as a route not registered, no failure action
  runs, the purchase's hold stands, and the re-driven issuance grants under
  the same fulfillment identity once the operator registers the route

#### Scenario: A resource has no declaration

- **WHEN** issuance is requested over a resource the site ledger does not hold
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A withdrawn route has no hold

- **WHEN** issuance is requested over a route that is not enabled, with no
  live capacity hold for the purchase
- **THEN** it is refused finally as an unavailable route and nothing is
  granted

#### Scenario: A route is withdrawn after acceptance

- **WHEN** a route is registered as not enabled after a purchase's capacity hold
  was placed, and that purchase's issuance is requested
- **THEN** the hold commits and the key is issued with the route's address

#### Scenario: The storefront names another service

- **WHEN** an issuance request's service identity differs from the registered
  identity of the route it names
- **THEN** it is refused finally as a service mismatch, nothing is granted,
  and no key is changed

#### Scenario: A top-up names another service

- **WHEN** a top-up request onto an existing key names a service that differs
  both from its route's and from the key's scope
- **THEN** it is refused as a service mismatch, not as a key out of scope

#### Scenario: A caller of the earlier release requests an issuance

- **WHEN** a request naming no accepted result version asks for an issuance
  over a resource, whether or not it is a route
- **THEN** the authority issues as it did before routes and answers the
  earlier result version, with no address

#### Scenario: A grant made before routes is repeated

- **WHEN** an issuance granted before its resource was a route is requested
  again, by a caller accepting the version carrying an address, after the
  route is registered
- **THEN** the recorded grant is returned with the route's address, which is
  recorded with it

#### Scenario: A caller names a version the authority does not support

- **WHEN** a request or a read names only result versions the authority does
  not support
- **THEN** it is refused naming the versions supported, and nothing is granted
  or changed

#### Scenario: A caller names both versions

- **WHEN** a request names the earlier version and the version carrying an
  address
- **THEN** it is judged and answered as one naming the later alone

#### Scenario: A grant with no recorded address is repeated before its route is registered

- **WHEN** a caller accepting the version carrying an address repeats an
  issuance whose grant records no address, over a resource with no endpoint
  record
- **THEN** the repeat is refused as a route not registered, the grant and its
  key are unchanged, and a later repeat, once the route is registered, is
  answered with its address

#### Scenario: A grant with no recorded address is repeated after its route was withdrawn

- **WHEN** such a repeat is made over a route registered as not enabled
- **THEN** it is answered with the route's address, which is recorded

#### Scenario: An issuance is read by a caller accepting the address

- **WHEN** a grant with no recorded address is read by a caller naming the
  version carrying an address, after its route is registered
- **THEN** the earlier version is returned and no address is recorded

#### Scenario: A route identity cannot be carried by a request

- **WHEN** the family's client is asked to register a route whose identity is
  not ASCII
- **THEN** it refuses, naming the identity, and a route-definitions document
  naming that identity is applied

#### Scenario: An issuance is repeated after the address changed

- **WHEN** a route's address is changed and an issuance already granted over
  it is requested again
- **THEN** the result carries the address the first answer carried

#### Scenario: An issuance is repeated after the route was withdrawn

- **WHEN** a route is registered as not enabled and an issuance already
  granted over it is requested again
- **THEN** the recorded result is returned

#### Scenario: A grant made before routes is reported

- **WHEN** the administrator reads the status of an upgraded authority whose
  latest issuance grant was made before routes and records no address
- **THEN** `last_unaddressed_issuance_at` is that grant's time in ISO 8601 UTC

### Requirement: A delivery records the address its issuance returned

The selling library MUST deliver, as a credential's base URL, the address the
authority's issuance result carried, MUST record it in the delivery's public
result as the address issued, and MUST serve it from that record. It MUST
deliver and record only the address the issuance result carried, as the
client accepted it, and MUST NOT state the address in the issuance evidence it
signs. It keeps no copy of the authority's signed answer. An issuance subject
MUST NOT carry an address.

#### Scenario: A delivery is read after the route's address changed

- **WHEN** a buyer reads a delivery again after its route's address was
  changed
- **THEN** the delivery shows the address issued with the key

#### Scenario: A purchase accepted before routes existed is settled

- **WHEN** a purchase accepted against a listing that stated an address is
  settled after its resource's route is registered
- **THEN** the delivered base URL is the route's, resolved at issuance

#### Scenario: Issuance evidence is signed

- **WHEN** the selling library signs the issuance evidence of a delivery
- **THEN** the evidence states no address

#### Scenario: A domain's projection names an address

- **WHEN** a domain's issuance projection returns a subject carrying an
  address
- **THEN** the subject is refused before any issuance is requested

### Requirement: A listing bound before routes is closed and succeeded

A storefront MUST NOT reopen a listing bound under the listing source envelope
that preceded routes, MUST close such a listing by reconciliation while it is
open, in the derivation cycle and only after its seller's state is carried,
and MUST keep its row and binding. While its authority cannot be reached, or
its route's view or its configured offer cannot be read, or the domain refuses to build
its derived listing, it MUST hold such listings.

At the head of every derivation cycle the storefront MUST carry seller state to each
route's derived listing from its predecessors: the earlier listings whose
bound resource is the route's and whose recorded service name is the route's
service identity. It MUST bind the successor closed by its seller, and
unpublished, only when every predecessor was closed by its seller, and MUST
bind it paused when any open predecessor was paused or, where no predecessor
is open, when any predecessor its seller did not close was paused. It MUST
carry state only
as it first binds the successor and MUST NOT alter a successor that exists. An
earlier listing with no enabled route for its resource, another service name,
no configured offer, or a route whose pool is disabled or no longer advertises the mode MUST
carry nothing. At every derivation cycle that reads the authority, the
storefront MUST report each earlier listing, open or closed, whose successor
that cycle does not find, in its system status under `publication_derivation`,
among the `reports` of the listing's site: as `successor_unknown` while its
successor cannot yet be known, or `no_successor` once the cycle finds none,
each with its reason in `detail`, and its `closed_by` and `paused` as the
cycle found it, before any close that cycle makes. A cycle that cannot read
the authority MUST leave the last such reports standing. One whose route's
pool cannot be resolved MUST be held until the pool resolves, as a derived listing is, because an unknown
declaration is not a withdrawn one.

The storefront MUST refuse to start on a configuration that states a seed
listing, naming the configured offers and the route-definitions document that replace it.

#### Scenario: A deployed storefront is upgraded

- **WHEN** a storefront holding open listings bound before routes starts
  against an authority that registers a route for each one's resource
- **THEN** each earlier listing closes and stays closed, and a listing derived
  from its route is published

#### Scenario: Every earlier listing of a route was closed by its seller

- **WHEN** a storefront starts holding earlier listings of one resource and
  service, all closed by their seller
- **THEN** the listing derived for that route is bound closed by its seller
  and is not published

#### Scenario: One earlier listing of a route was left open

- **WHEN** a storefront starts holding two earlier listings of one resource
  and service, one closed by its seller and one open
- **THEN** the listing derived for that route is published

#### Scenario: An earlier listing was paused

- **WHEN** a storefront starts holding an open earlier listing that was paused
- **THEN** the listing derived for its route is bound paused

#### Scenario: An earlier listing without a successor is reported at every cycle

- **WHEN** successive derivation cycles read an authority that registers no
  route for an earlier listing's resource
- **THEN** each cycle's system status reports the listing under its site's
  `publication_derivation` `reports` as `no_successor`, with its reason in
  `detail`, and its `closed_by` and `paused` as that cycle found it, before
  any close it makes

#### Scenario: An earlier listing names another service

- **WHEN** a storefront starts holding an earlier listing whose service name
  differs from its resource's route's
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: A seller resumed a carried successor

- **GIVEN** a successor bound closed by its seller that its seller has resumed
- **WHEN** the storefront restarts
- **THEN** the successor stays open

#### Scenario: An open, unpaused predecessor outweighs a closed, paused one

- **WHEN** a route's predecessors are an open, unpaused earlier listing and a
  paused one reconciliation closed
- **THEN** the successor is bound open and unpaused

#### Scenario: Only reconciliation-closed predecessors

- **WHEN** a route's predecessors were all closed by reconciliation, one of
  them paused
- **THEN** the successor is bound paused

#### Scenario: A withdrawn route's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route is registered as
  not enabled and whose pool declarations do not resolve
- **THEN** the listing closes as a withdrawn source

#### Scenario: A derived listing's pool cannot be resolved

- **WHEN** a cycle reads an open derived listing whose route's pool
  declarations do not resolve, its route exhausted or not
- **THEN** the listing is held, neither closed nor refreshed, and an
  acceptance against it is refused as a declared mismatch

#### Scenario: An earlier listing's pool cannot be resolved

- **WHEN** a cycle reads an open, paused earlier listing whose route's pool
  declarations do not resolve
- **THEN** the listing is held, and once the pool resolves its successor is
  bound paused

#### Scenario: An earlier listing's pool is disabled

- **WHEN** a cycle reads an earlier listing whose route's pool is disabled
- **THEN** the listing closes, nothing is carried from it, and the cycle
  reports it as `no_successor` with its reason

#### Scenario: The authority cannot be reached at upgrade

- **WHEN** a storefront holding open listings bound before routes starts
  while its authority cannot be reached
- **THEN** it holds them, closing none

#### Scenario: A configuration still states a seed

- **WHEN** a storefront starts with a configuration stating a seed listing
- **THEN** it refuses to start, naming the configured offers and the route-definitions
  document

### Requirement: The authority answers an owner's keys

The authority MUST serve `GET /api/v1/owners/{owner}/keys`, `owner` the
principal as the identity profile writes it, `<scheme>:<identifier>`, to the
`seller` role, beside the operator, binding the request to the whole `owner`
as its signed resource and running an exact retry again. It MUST refuse `400
owner_invalid`, naming the owner and answering no key, an `owner` that is not
a marketplace principal written as the profile writes it. It MUST answer every
key whose stored owner is that scheme and that identifier exactly, in order of
creation, then key id, and MUST NOT answer a key with no recorded owner. Each key MUST carry its id, its status, its
balance, its scope — the service and resource of the grant that created it, or
`null` where that grant records no service or no resource — its route, and its
twenty most recent consumptions, newest first, each with its amount and its
time; its route MUST be the endpoint record's `base_url` and the route's
declared `enabled` for the scope's resource, or `null` where the scope is
`null`, that resource has no endpoint record, or it has no declaration. A
consumption's idempotency key MUST NOT be answered. Each key's balance, usage
and route MUST be one snapshot: no consumption and no route registration is
seen in part.

#### Scenario: An owner's keys are read

- **WHEN** the storefront reads the keys of a principal holding an inference
  key bought for one route and an API-credits key bought for another
- **THEN** the authority answers both keys, each with its balance, its first
  grant's service and resource, its route's address and enabled state, and its
  most recent consumptions with no idempotency key

#### Scenario: Another scheme shares the identifier

- **WHEN** a key is owned by a principal of one scheme and the read names
  another scheme with the same identifier
- **THEN** the key is not answered

#### Scenario: A key has no recorded owner

- **WHEN** a key with no recorded owner exists and any principal's keys are
  read
- **THEN** that key is not answered

#### Scenario: A key's route was withdrawn

- **WHEN** a key's route has been registered `enabled: false`
- **THEN** the key is answered with the route's address and `enabled` false

#### Scenario: A key's resource has no route

- **WHEN** a key's resource has no endpoint record
- **THEN** the key is answered with its route `null`

#### Scenario: The owner is not a canonical principal

- **WHEN** the owner read names an owner of an unknown scheme, or one not
  written as the identity profile writes it
- **THEN** the authority refuses it `400` naming the owner and answers no key

#### Scenario: A buyer calls the owner read

- **WHEN** a principal holding neither the `seller` role nor the operator's
  signs the owner read
- **THEN** the authority refuses it and answers no key

### Requirement: A buyer reads its own keys through its storefront

Every api-family storefront MUST serve `GET /api/v1/keys`, under the operation
`buyer_keys_list`, to any principal whose signature verifies, as the buyer
role, running an exact retry again, and MUST answer it with the authority's
owner read for the signer's canonical principal, unchanged but for a `ledger`
it adds to each key of a domain that meters usage: the key's purchased amount,
the amount charged — the sum of the amounts the authority reported it debited —
the amount cancelled — the sum of the amounts the authority answered it cancelled
of the key's reversed purchases — and the amount remaining, what the purchases
leave after the charges and the cancellations and never below zero, from the
storefront's commercial ledger, each an integer in the
uint256 domain carried as "Quantities and balances are exact beyond 2^53"
carries a balance. The authority's `balance` MUST pass through
unchanged, and a key of a domain that meters nothing MUST carry no `ledger`.
The storefront MUST NOT keep any part of the authority's answer. It MUST
refuse the read `503 key_authority_unavailable` when the authority gives no readable answer —
none, a `5xx`, or one that does not parse or cannot be authenticated as the
authority's — and `502 key_authority_refused`, naming the authority's error,
when the authority refuses the storefront's call; neither refusal carries any
key. The operation's name and path MUST be declared once, where both the
selling and the buying library read them.

#### Scenario: A buyer reads its balance after a purchase

- **WHEN** a buyer that has bought credits reads its keys from the storefront
- **THEN** it is answered its key with the balance the authority holds, its
  scope and the current address of its route

#### Scenario: A buyer reads its balance after use and after a top-up

- **WHEN** a buyer's key is charged for a request, then topped up, and the
  buyer reads its keys after each
- **THEN** each answer carries the balance the authority held at that read

#### Scenario: A route's address changed after delivery

- **WHEN** the operator registers a new address for a key's route after the
  key was delivered and the buyer reads its keys
- **THEN** the key is answered with the new address, while the delivery's
  record keeps the address issued

#### Scenario: Another principal reads

- **WHEN** a principal that owns none of a buyer's keys reads its keys from the
  same storefront
- **THEN** it is answered none of the buyer's keys

#### Scenario: The authority cannot be reached

- **WHEN** a buyer reads its keys while the storefront's authority gives no
  answer
- **THEN** the storefront answers `503 key_authority_unavailable` carrying no
  key

#### Scenario: The authority refuses the storefront

- **WHEN** the authority refuses the storefront's owner read
- **THEN** the storefront answers `502 key_authority_refused` naming the
  authority's error and carrying no key

#### Scenario: A buyer reads a metered key

- **WHEN** a buyer reads its keys after a request charged 762 credits on a key
  bought for 2,000,000
- **THEN** the key reports a `ledger` of 2,000,000 purchased, 762 charged, 0
  cancelled and 1,999,238 remaining, beside the authority's `balance`

#### Scenario: A buyer reads an API-credits key

- **WHEN** a buyer reads an API-credits key
- **THEN** the key reports the authority's `balance` and no `ledger`

### Requirement: The buying library reports a principal's keys

The api family's buying library MUST register a `keys` command in every
domain's command group. It MUST read keys from each storefront the buyer's
delivery run logs for the domain record, once per storefront and buyer
principal its delivery runs record, each read signed as that principal, and
MUST NOT ask a storefront no run of the buyer's records; `--seller-url` MUST
narrow it to one recorded storefront. A run's storefront MUST be that of its
agreed attempt. It MUST verify each answer against the publisher principals
recorded last by that principal's run whose delivery to that storefront was
recorded last, a refreshed trust replacing the agreed
principals, and, where the answer does not authenticate against them, MUST
refresh them once through that run's signed listing refresh, recording the
refreshed trust when it changed, and verify again; an answer that still cannot
be authenticated, or whose refresh fails, MUST be treated as a `503
key_authority_unavailable` is. It MUST show each key's balance, scope, route and
recent usage under the domain's label, with the `ledger` of a key that states
one — its purchased, charged, cancelled and remaining amounts — beside the
balance, and with `--json` emit each storefront's answer, each naming the buyer principal
its run recorded. Where a
storefront answers `503 key_authority_unavailable` or another `503`, cannot be
reached, answers what is not the key read, or the run's identity cannot be
resolved, it MUST show that storefront's
keys from the buyer's own delivery records — key id, delivered address and
balance at delivery — marked as the buyer's record and not current; any other
refusal MUST be reported by its code; a command that could not read every
storefront it asked MUST exit non-zero. It MUST NOT print a
delivered secret.

#### Scenario: A buyer lists its keys

- **WHEN** a buyer that bought from two storefronts of one domain runs `keys`
- **THEN** it is shown each storefront's keys with their balances, verified
  against the principals its run logs recorded

#### Scenario: A buyer bought from one storefront under two profiles

- **WHEN** a buyer that bought from one storefront under two buyer principals
  runs `keys`
- **THEN** the storefront is read once as each principal, and each
  principal's keys are shown, named by the principal they were read as

#### Scenario: A storefront cannot reach its authority

- **WHEN** a buyer runs `keys` and a storefront answers `503
  key_authority_unavailable`
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A storefront rotated its signing principal

- **WHEN** a buyer runs `keys` after a storefront it bought from has rotated
  the principal it signs with, and the listing names the new principal
- **THEN** the answer is verified after one signed listing refresh, the run
  records the refreshed trust, and the keys are shown as current

#### Scenario: A storefront's answer cannot be authenticated

- **WHEN** a buyer runs `keys` and a storefront's answer verifies against
  neither the recorded nor the refreshed principals
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A domain registers its buyer commands

- **WHEN** a buyer plugin registers the buying library's command group
- **THEN** the group carries the `keys` command

#### Scenario: A buyer lists a metered key

- **WHEN** a buyer runs `keys` and a storefront answers a key with a `ledger`
  beside one without
- **THEN** the first is shown with its balance and its ledger's purchased,
  charged, cancelled and remaining amounts, and the second with its balance alone

### Requirement: A refusal for exhausted credit states the authority's balance

A bearer gate's `402 insufficient_credits` MUST carry `balance`, the balance
the authority's refusal carried, when the authority refused that request's
charge with a balance. It MUST NOT carry a balance when the authority's
refusal carried none, or none that is an amount as the family writes one,
and MUST NOT carry one when the gate refused without asking the authority, as
it does inside its recheck window. The Python gate and its TypeScript and Rust
ports MUST answer alike, and the shared conformance trace MUST hold all three
refusals, each step stating the balance its body must carry or that it must
carry none, and every runner MUST check that statement.

#### Scenario: The authority refuses a charge for credit

- **WHEN** the authority refuses a request's charge as `insufficient_credits`
  with a balance of three
- **THEN** the gate answers `402` with `error` `insufficient_credits`,
  `balance` three, and the purchase pointer

#### Scenario: The authority's refusal carries no balance

- **WHEN** the authority refuses a request's charge as `insufficient_credits`
  and its refusal carries no balance
- **THEN** the gate answers `402` with `error` `insufficient_credits` and the
  purchase pointer, and no balance

#### Scenario: The gate refuses inside its recheck window

- **WHEN** a key exhausted at the authority is presented again before the
  recheck window ends
- **THEN** the gate answers `402 insufficient_credits` with the purchase
  pointer and no balance, without calling the authority

#### Scenario: Every gate replays the refusals

- **WHEN** the conformance trace is replayed against the Python, TypeScript
  and Rust gates
- **THEN** each answers the authority's refusal with its balance, and the
  authority's refusal carrying none and the window's refusal without one

### Requirement: Quantities and balances are exact beyond 2^53

A purchased quantity, a key's balance, a grant's quantity and resulting balance,
a consumed amount and a pinned request charge MUST be integers in the uint256
domain, and an operator's adjustment a signed integer of at most that magnitude,
each carried without rounding, truncation or binary floating point
by every api-family party. Wherever the family writes one — the authority's
responses, the request bodies its parties sign canonically (the storefront's
issuance and adjust requests, the gates' verify, consume and batched consume
bodies), the issuance request digest, the signed issuance evidence, the provision
terms and the accepted-terms digest's input — a value within the canonical JSON
integer domain (`2^53 - 1`) MUST be a JSON integer and a value beyond it
decimal-digit text, so every response, digest and signature over a value within
that domain carries it as the JSON integer a released reader parses and a
recorded digest was computed over. Wherever
the family reads one — the authority's issuance, consume, batched consume and
adjust requests, and a response read by a family client, gate or buyer — it MUST
accept either form, as permanent behaviour rather than a compatibility path, and
refuse a boolean, fraction, sign (but an adjustment's minus), exponent or
surrounding space. The authority MUST store each value without
loss whatever its magnitude, carrying every stored row's value unchanged through
the migration that does so, and MUST refuse, naming it, an issuance, top-up or
adjustment whose resulting balance would leave the uint256 domain. The
authority's quota composition MUST hold a purchase's credits only in the site
ledger's `dimensions` and `capacity`, which carry them exactly, naming a mirror
dimension it never declares, so the ledger's scalar `units` and `total_units`
mirrors never carry credits and the site schema is unchanged. The gate ports
and the buying library MUST compute balances, amounts and scaled prices exactly,
refusing a value they cannot carry rather than rounding it.

#### Scenario: An eighteen-decimal purchase is issued and consumed

- **WHEN** a key is issued with a quantity of 100,000,000,000,000,000,000 and
  then consumed by 10,000,000,000,000,000
- **THEN** the authority stores and reports a balance of
  `"99990000000000000000"`, exactly, as decimal-digit text because it is beyond
  `2^53 - 1`

#### Scenario: A released storefront reads an issuance result

- **WHEN** the released API-credits storefront's client, which reads `quantity`
  and `balance` as strict integers, receives an issuance result whose values are
  within `2^53 - 1`
- **THEN** it reads the result, whose quantity and balance are JSON integers

#### Scenario: A signed request beyond the canonical integer domain

- **WHEN** a gate signs a consume of 10,000,000,000,000,000,000 base units, or the
  storefront's client signs an issuance request for 100,000,000,000,000,000,000
  credits
- **THEN** the signed body carries the value as decimal-digit text, and the
  authority verifies the signature and reads the value exactly

#### Scenario: A released middleware consumes

- **WHEN** a gate built from the released `apicredits-middleware` sends a consume
  whose `amount` is a JSON integer and reads the response's balance
- **THEN** the authority charges that amount and the middleware reads the
  balance it reports

#### Scenario: A released digest is recomputed

- **WHEN** an API-credits issuance request whose quantity is within `2^53 - 1` is
  digested
- **THEN** its digest and evidence match the recorded pins byte for byte

#### Scenario: A quantity beyond the canonical integer domain is digested

- **WHEN** an issuance request's quantity is 100,000,000,000,000,000,000
- **THEN** its canonical form carries the quantity as decimal-digit text, and
  the storefront's client and the authority derive the same digest

#### Scenario: A released authority database is migrated

- **WHEN** the authority's migrate command runs against a database built by the
  released API-credits service, holding keys, grants and consumption events
- **THEN** every balance, quantity and amount reads back unchanged, and a
  balance beyond `2^63 - 1` can be stored afterwards

#### Scenario: A purchase beyond 2^63 reserves quota

- **WHEN** the authority, or the Arkhai-payments stage's purchase-time hold,
  reserves 100,000,000,000,000,000,000 credits against a quota resource that
  declares more
- **THEN** the reservation's `dimensions` and the resource's remaining capacity
  are exact, and its scalar mirrors carry no credits

#### Scenario: A released authority's quota rows are read

- **WHEN** an authority starts against a database the released API-credits
  service built, holding quota buckets and reservations
- **THEN** every bucket's capacity and every reservation's held credits read
  back unchanged from their `capacity` and `dimensions`

#### Scenario: A balance would leave the uint256 domain

- **WHEN** a top-up would raise a key's balance above `2^256 - 1`
- **THEN** the authority refuses it naming the bound, and the balance is
  unchanged

#### Scenario: A gate port reads a balance beyond 2^53

- **WHEN** the TypeScript or Rust gate port reads a balance of
  `"9007199254740993"` from the authority
- **THEN** it holds exactly that balance, not `9007199254740992`

#### Scenario: A buyer scales a price by a large quantity

- **WHEN** a buyer purchases 100,000,000,000,000,000,000 credits at one base unit
  per credit
- **THEN** the reference payment it states is exactly that many base units

### Requirement: An Alkahest escrow buys an option of a listing that publishes no accepted escrow

When a listing carries `alkahest.v1` settlement options and no accepted escrow,
the API family's Alkahest seller and buyer MUST read it as a listing whose
accepted escrows are its options' `settlement.accepted_escrow` entries and whose
release conditions are those entries' demands, wherever their escrow path reads a
listing's accepted escrows or release conditions: the seller's negotiation
policies, reference amount, escrow authorization and settlement plan, and the
buyer's settlement selection, proposal, displayed escrows and the release
conditions a resumed run records. The family buying library's selection MUST
resolve a buyer's escrow proposal against that reading and keep it as the listing
negotiation proceeds with, so an options-only listing is neither skipped nor kept
without its options' release conditions. A listing that carries accepted escrows MUST be read as it is. The
listing the seller stores, hashes into the Agreement's `listing_hash`, and records
as the accepted listing MUST be the published record, never this reading of it.
On that path the accepted Agreement's settlement MUST be the listing option whose
accepted escrow the authorized proposal is, by chain, escrow contract, literal
fields and release condition, and its selection MUST name that option's
`option_id`; a proposal matching more than one option MUST be refused before
anything is recorded. For a listing with accepted escrows, the Agreement's
settlement MUST be the option the escrow path synthesizes from the accepted
proposal, and the Agreement and the buyer's recorded release conditions MUST
match the recorded pins of an API-credits acceptance byte for byte.

#### Scenario: An inference option is bought through its escrow

- **WHEN** a buyer proposes the accepted escrow of one option of a listing that
  publishes options only, under that option's release condition
- **THEN** the seller's guards accept it, the reference amount scales that
  option's rate, the settlement plan releases under that option's demand, and
  the Agreement's settlement is that listing option, with its `option_id`,
  price and usage rates, which the delivery carries

#### Scenario: A proposal names an escrow no option offers

- **WHEN** a buyer proposes an escrow on a chain or escrow contract none of an
  options-only listing's options names
- **THEN** the seller refuses it `escrow_not_in_accepted_set` and records nothing

#### Scenario: A proposal matches two options

- **WHEN** an escrow proposal matches the accepted escrows of two options of an
  options-only listing
- **THEN** the acceptance is refused `escrow_option_ambiguous` before anything is
  recorded

#### Scenario: The buy command selects an options-only inference listing

- **WHEN** the buyer's `buy` command discovers an inference listing that publishes
  options only, and its Alkahest session proposes one option's accepted escrow
- **THEN** selection keeps the listing, resolving the proposal to that option's
  escrow, negotiation proceeds against it, and the release conditions the run
  records for a resume name that option's demand

#### Scenario: A buyer resumes an options-only purchase

- **WHEN** a buyer's run accepted from an options-only listing is resumed to fund
  its escrow
- **THEN** it derives the escrow from the release condition the option
  advertised, which the run recorded, and the escrow equals the seller's plan

#### Scenario: The stored listing is the published record

- **WHEN** an options-only listing's purchase is accepted
- **THEN** the Agreement's `listing_hash` is the digest of the stored, published
  listing record, which carries no accepted escrow

#### Scenario: An API-credits purchase is accepted through its escrow

- **WHEN** an API-credits listing, which publishes accepted escrows, is bought
  through Alkahest
- **THEN** the Agreement's bytes and the buyer's recorded release conditions match
  the recorded pins byte for byte, its settlement being the option the escrow
  path synthesizes from the proposal

### Requirement: A key's grant is a spending allowance enforced at admission

The authority's figure for a key of a domain that meters usage MUST be the
key's remaining spending allowance: a bound on what the key may spend, with no
period, equal to the quantity its grants bought less the unused allowance a
grant's cancellation removed. It MUST be enforced
synchronously, before a request is served, and MUST NOT be lowered below zero;
usage admitted beyond it is the provider's loss and is charged to no one.

#### Scenario: A purchase sets the allowance

- **WHEN** a buyer's purchase of 2,000,000 credits issues a new metered key
- **THEN** the authority holds an allowance of 2,000,000 on the key, and a
  top-up of 1,000,000 raises it to what remains plus 1,000,000

### Requirement: The authority admits metered usage by reserve and settle

An authority whose service root composes a domain's usage contribution MUST
serve, to the `service` role, a reserve and a settle for a key, each naming a
request identity and the caller's expected service and resource. A request
identity MUST be a safe opaque reference — a letter or digit, then up to 254
letters, digits, `.`, `_`, `:` or `-` — and a call naming another form MUST be
refused as unreadable, with nothing written. A reserve MUST
be refused for an unknown, out-of-scope or revoked key as a consume is, and
MUST carry a usage bound, which the authority prices with the domain's charge
derivation over the price the key's first grant pins; it MUST hold that amount
when the key's free allowance — its allowance less its live holds — covers it,
answering the balance, the free allowance as `available`, and the hold period
as a duration, and otherwise refuse `insufficient_credits` stating the
balance, `available` and the amount required. A reserve repeated under an
identity already held MUST answer the existing hold; one whose bound or scope
differs MUST be refused `request_mismatch`, and one under an identity already
settled `request_settled`, each with nothing written.

A settle MUST be refused for an unknown key or another scope than the key's,
and MUST otherwise be admitted whatever the key's status. It MUST carry the
measured usage, and in one transaction MUST derive its charge, debit at most
the request's hold plus the free allowance — the free allowance alone where no
hold is live — record the debit as the key's consumption event, delete the
hold, and record and sign the usage report stating both the derived charge and
the amount debited. A settle repeated under a recorded request identity with
the usage it recorded MUST answer the recorded outcome and debit nothing; one
with other usage or another scope MUST be refused `request_mismatch`, with
nothing written. The authority MUST record every settled request's identity
in the settle's transaction, whatever it debited, and keep it after the
retention prunes the request's report; a reserve or settle of a request whose
report the retention has pruned MUST be refused `request_settled`, whatever its
usage, scope or bound, with nothing written. A reserve or
settle that no refusal above covers, and whose bound or usage the domain cannot
read, MUST be refused as unreadable, with nothing written.

A hold MUST lapse at a deadline the authority records from its own clock plus
its configured hold period, after which it no longer counts against the
allowance and is deleted when the key is next reserved or settled. Every
amount a reserve or settle answers or the authority stores for them — the
balance, `available`, the amount held or required, the charge and the amount
debited — MUST be an integer in the uint256 domain, carried as "Quantities and
balances are exact beyond 2^53" carries a balance. A key of such a domain is
debited by settle alone, its `consume` refused as "A key is scoped to its first
grant" orders the `metered_key` refusal. An authority composing no usage
contribution MUST serve neither reserve nor settle.

#### Scenario: Concurrent requests cannot overrun the allowance

- **WHEN** a key with an allowance of 5 receives two reserves of 3 before
  either settles
- **THEN** the first is held and the second is refused `insufficient_credits`
  stating a balance of 5, 2 available and 3 required

#### Scenario: A request is settled for less than its hold

- **WHEN** a request held at 3 settles a usage that prices at 2
- **THEN** the allowance falls by 2, the hold is released, and the usage
  report states a charge of 2 and 2 debited

#### Scenario: A request settled for nothing stays settled after its report is pruned

- **WHEN** a request whose usage priced at 0 has settled, debiting nothing,
  and the retention has pruned its report
- **THEN** a settle repeated under its identity, with that usage or another,
  is refused `request_settled`, and the allowance is unchanged

#### Scenario: A settle is repeated

- **WHEN** a settle whose answer was lost is sent again with the same request
  identity and usage
- **THEN** the recorded outcome is answered and the allowance is debited once

#### Scenario: A settle is repeated with other usage

- **WHEN** a settle is sent again under a settled request identity carrying
  other usage
- **THEN** it is refused `request_mismatch`, and the allowance and the
  reports are unchanged

#### Scenario: A usage the domain cannot read is settled

- **WHEN** a request held at 3 is settled with a usage that states no outcome,
  which the domain requires
- **THEN** it is refused as unreadable, the hold and the allowance are
  unchanged, and no report is signed

#### Scenario: A reserve is repeated

- **WHEN** a reserve whose answer was lost is sent again with the same request
  identity and bound
- **THEN** the existing hold is answered and the key holds it once

#### Scenario: A charge overruns beside another live hold

- **WHEN** a key with an allowance of 5 holds request A at 3 and request B at
  2, A settles a usage that prices at 5, and B then settles a usage that
  prices at 1
- **THEN** A's report states a charge of 5 and 3 debited, B's a charge of 1
  and 1 debited, and the allowance stands at 1

#### Scenario: A key is revoked while its request runs

- **WHEN** a key is revoked after its request was reserved and before it
  settles
- **THEN** the settle is admitted, debits the charge, and its report is
  signed, and a later reserve on the key is refused as revoked

#### Scenario: A hold is never settled

- **WHEN** a hold's deadline passes with no settle
- **THEN** the hold no longer counts against the key's free allowance, and the
  key is charged nothing for it

#### Scenario: A settle arrives after its hold lapsed

- **WHEN** a settle arrives for a request whose hold has lapsed and been
  deleted
- **THEN** it debits from the key's free allowance alone, and its report
  states the charge and the amount debited

#### Scenario: A metered key is consumed

- **WHEN** a trusted caller consumes from a key of a domain that meters usage
- **THEN** the authority refuses it `metered_key` and the allowance is
  unchanged

#### Scenario: API credits meters nothing

- **WHEN** a reserve or settle reaches an authority whose root composes no
  usage contribution
- **THEN** it is refused, and its keys are consumed as before

### Requirement: The authority signs each usage report and serves them by position

The authority MUST sign each settled record as the domain's usage evidence, in
the settle's transaction, stating the derived charge and the amount it
debited, at most the charge, and MUST serve its reports to the `seller` role
in the order of their positions after a given position, a page at a time.
Positions MUST be dense and assigned so that no report commits behind one a
reader has seen. The report table's retention MUST be configured, with no limit
unless one is set, and MUST NOT prune a report the storefront has not read:
the storefront's read after a position acknowledges every report up to it, and
a read by any other caller the authority admits, the operator's, acknowledges
none. An authority sells through one storefront, whose identity and its
rotation identity are the `seller` role's, so the read serves every report to
that storefront.

#### Scenario: The storefront reads reports after its position

- **WHEN** the storefront reads reports after position 41 and three requests
  have settled since
- **THEN** it receives reports 42, 43 and 44, each signed by the authority,
  in that order

#### Scenario: A report not yet read outlives its retention

- **WHEN** the storefront has read reports after position 41, and reports
  41 and 42 are both older than the configured retention when a later
  request settles
- **THEN** report 41 is pruned and report 42 is kept until the storefront
  reads past it

#### Scenario: An operator's read acknowledges nothing

- **WHEN** the storefront has read reports after position 41, the operator
  reads reports after position 44, and reports 41 to 44 are all older than
  the configured retention when a later request settles
- **THEN** report 41 is pruned and reports 42 to 44 are kept until the
  storefront reads past them

### Requirement: The gate reserves and settles metered requests

The Python bearer gate MUST offer a reserve, taking a verified key, a request
identity and a usage bound, and a settle, taking the request identity and the
measured usage, each passing the bound or the usage to the authority as opaque
JSON. A reserve the authority refuses `insufficient_credits` MUST yield the
gate's `402` carrying the refusal's `balance`, `available` and `required`
beside the purchase pointer, and MUST NOT stop a later reserve on the key from
reaching the authority. A reserve the authority does not answer MUST yield `503`,
and a refusal of the call itself `502` naming it. A reservation its caller does not
serve MAY be given up, sending nothing, its hold left to lapse. A settle the authority does not answer MUST be
retried a bounded number of times under the same request identity; an answer
that the repeated request is still in progress, or ended with no recorded
outcome, answers nothing of the settle. The family MUST NOT provide a
gateway library: a composition that fronts a service forwards through its own
code and admits through the gate.

#### Scenario: A metered request is admitted and settled

- **WHEN** a composition verifies a key, reserves a bound, serves the request
  and settles its usage through the gate
- **THEN** the authority holds the bound until the settle, then debits the
  derived charge once

#### Scenario: A settle answer is lost

- **WHEN** the authority's answer to a settle is lost
- **THEN** the gate sends the settle again with the same request identity and
  the key is charged once

#### Scenario: A repeated settle is answered as still in progress

- **WHEN** the authority answers a repeated settle that the request's first
  attempt is still in progress
- **THEN** the gate sends the settle again, within its bound, rather than
  taking the answer as a refusal

### Requirement: A storefront keeps a commercial ledger of reported usage

A storefront whose domain contributes a usage verifier MUST read its
authority's usage reports from its last recorded position, verify each against
the grant it issued and the price it recorded at acceptance, derive the charge
itself from the report's usage and that price, and charge each key and request
identity once, at the amount the report states the authority debited,
recording its own derived charge beside it; where the derived charge
exceeds the debit, the entry MUST record the difference as the provider's
loss, charged to no one. A report that does not verify, names a grant the
storefront did not issue, repeats a request already charged at an earlier
position, or states a charge that differs from the storefront's derivation,
MUST be recorded as refused, with its reason, and charge nothing. The instant a report states it was recorded MUST NOT decide
whether it is accepted. A position missing from the run the storefront
reads MUST be recorded as a gap, naming it. An authority that cannot be read
MUST leave the ledger and its position as they were. The ledger MUST keep
every entry. An operator's adjustment of a key's balance is no purchase, and the
ledger MUST NOT record it: a key charged more than it was sold has nothing
remaining.

#### Scenario: A report is priced into the ledger

- **WHEN** the storefront reads a verified report for a key it sold 2,000,000
  credits on, charging 762
- **THEN** its ledger records the request once, with 762 charged and
  1,999,238 remaining

#### Scenario: A report is under another price

- **WHEN** a report's pinned price differs from the price the storefront
  recorded for that grant
- **THEN** the report is recorded as refused, naming the price, and the key's
  ledger is unchanged

#### Scenario: A debit falls short of the derived charge

- **WHEN** the storefront reads a verified report stating a charge of 5 and 3
  debited
- **THEN** its ledger charges 3, records 2 as the provider's loss, and its
  remaining equals the authority's balance once every report is read, none
  refused and no position a gap

#### Scenario: A refused report leaves the ledger above the balance

- **WHEN** the storefront refuses a report on which the authority debited 4
- **THEN** the ledger charges nothing for it, and once every report is read its
  remaining exceeds the authority's balance by 4, the refused entry naming the
  report's position and reason

#### Scenario: The authority's clock is ahead of the storefront's

- **WHEN** the storefront reads a verified report recorded two minutes ahead of
  its own clock
- **THEN** its ledger charges what the report says was debited

#### Scenario: A report is read twice

- **WHEN** the storefront reads again a report it has recorded
- **THEN** the ledger records nothing more

#### Scenario: A request is reported at a second position

- **WHEN** the storefront reads, at position 2, a verified report of a request
  its ledger charged 10 for at position 1
- **THEN** the second report is recorded as refused, naming position 1, and the
  key is charged 10 in all

#### Scenario: A key is charged past its purchases

- **WHEN** an operator raises the balance of a key sold 10 credits, and requests
  on it are charged 14
- **THEN** its ledger states 10 purchased, 14 charged and nothing remaining

### Requirement: A wholly reversed payment cancels its purchase's unused allowance

An api-family storefront's payment stage MUST read every `arkhai.payments.v1`
purchase with verified settlement evidence from the payment authority's signed
record, until every part of the purchase has paid out with no open extension or its
reversal is handled. It MUST read the open purchases least recently read first,
under its reconciliation limit, so every open purchase is read within a bounded
number of passes. Once the purchase's part is wholly reversed — its recorded
`reversed` equal to its `gross`, by a ruling's reverse, the seller's own refund, or
reverses that together reverse it all — the storefront MUST cancel the purchase's
whole unused allowance at the authority, once. A partial reverse MUST leave the
allowance intact, and the storefront MUST record no reversal for it. The storefront
MUST NOT compute or apply a financial remedy. A settle MUST read the purchase's
record before it starts a delivery; a record it cannot read MUST NOT hold the
delivery up, since the stored receipt proves the payment, and the pass that next
reads the record acts on a reversal it finds. An Agreement deposit the option
advertises still precedes the delivery. A whole reversal read before the purchase's
issuance starts MUST be recorded through the same serialized write as refund intent,
so exactly one of delivery start and the reversal wins; a reversal that wins MUST
block issuance and cancels nothing. The storefront MUST record a reversal as
observed before it sends the cancellation and record the authority's answer after,
so a restart resends the same cancellation and never a second one. While the
purchase's issuance is in flight, the authority's refusal of an unknown grant MUST
leave the reversal observed, to be sent again; once issuance has failed, that
refusal MUST resolve the reversal as nothing issued. As a reversal resolves, the
storefront MUST write to its stage event log that it was cancelled, with the amount,
or that nothing was issued, naming the negotiation. The reversal pass MUST NOT
re-deliver a secret.

#### Scenario: A ruling reverses a purchase wholly

- **WHEN** the dispute authority's ruling reverses the whole of a delivered
  payment purchase's held `once` part
- **THEN** the storefront's next reconciliation pass reads the reverse, records
  it, and cancels that purchase's unused allowance at the authority, leaving the
  amount reversed as the ruling set it

#### Scenario: A ruling reverses part of a purchase

- **WHEN** the dispute authority's ruling reverses 300000 of a delivered payment
  purchase's held `once` part of 2000000
- **THEN** the storefront records no reversal and sends no cancellation, and the
  purchase's unused allowance stays as it was

#### Scenario: Partial reverses add up to the whole

- **WHEN** a second reverse leaves a purchase's part wholly reversed
- **THEN** the storefront cancels the purchase's unused allowance, once

#### Scenario: A seller refunds after issuance

- **WHEN** a seller's refund reverses a purchase whose credits were issued
- **THEN** the purchase's unused allowance is cancelled, and the deal records the
  delivery, the refund and the cancellation

#### Scenario: A reverse precedes issuance

- **WHEN** a purchase's payment is wholly reversed, and the storefront reads the
  reversal before the purchase's issuance starts
- **THEN** no key is issued or topped up for it, and no cancellation is sent

#### Scenario: The payment's record cannot be read before issuance

- **WHEN** a purchase's payment is wholly reversed, its option advertises no
  Agreement deposit, and the payment authority's record cannot be read as the
  purchase's issuance is about to start
- **THEN** the purchase is issued on its stored signed receipt, and the pass that
  next reads the reversal cancels its unused allowance

#### Scenario: A reverse arrives while issuance is in flight

- **WHEN** a whole reversal is read after the purchase's delivery start and the
  authority refuses its cancellation as an unknown grant
- **THEN** the reversal stays observed, and once the grant is issued the next pass
  cancels its unused allowance

#### Scenario: A reverse arrives after issuance failed

- **WHEN** a whole reversal is read for a purchase whose issuance failed and the
  authority refuses its cancellation as an unknown grant
- **THEN** the storefront records it as nothing issued and sends no further
  cancellation

#### Scenario: An operator asks what a reversal came to

- **WHEN** a wholly reversed purchase's unused allowance was cancelled, and the
  storefront's administrator reads the stage events of its negotiation
- **THEN** they name the cancellation and the amount cancelled

#### Scenario: More purchases are open than one pass reads

- **WHEN** more purchases are open than the reconciliation's limit
- **THEN** every open purchase is read within a bounded number of passes, the
  newest included

#### Scenario: The storefront restarts mid-cancellation

- **WHEN** the storefront stops after recording a reversal as observed and before
  recording the authority's answer
- **THEN** the next pass sends the same cancellation, and the authority answers
  the cancellation it recorded without cancelling again

#### Scenario: A purchase pays out

- **WHEN** every part of a purchase has paid out with no open extension
- **THEN** the storefront stops reading that purchase

#### Scenario: A database refunded before the upgrade is migrated

- **WHEN** a storefront database holds a purchase refunded, or being refunded,
  after issuance under the earlier rule
- **THEN** the migration records it handled, and no cancellation is sent for it

### Requirement: The authority attributes spending first-in-first-out and cancels a grant's unused allowance once

The authority MUST serve `POST /api/v1/grants/{fulfillment_id}/cancel` to the
`seller` role. It MUST derive the grant's unused allowance under its lock: a key's
lots are its grants of positive quantity in grant order less those already
cancelled, spending — live meter holds included — drains the oldest first, and the
unused allowance of lot *i* is the key's balance less its live holds less the
quantities of every uncancelled lot after *i*, bounded below by zero and above by
lot *i*'s quantity. It MUST lower the key's balance by that figure and record the
cancellation, in one transaction, and answer the key, the grant, the amount
cancelled and the resulting balance, each amount carried as "Quantities and
balances are exact beyond 2^53" carries a balance. A repeat MUST answer the recorded
cancellation and change nothing; an unknown grant MUST be refused. The key's
status MUST NOT change. The cancellation MUST leave the quota the grant committed
committed.

#### Scenario: The newest purchase is cancelled

- **WHEN** a key bought with 1000 credits and topped up with 500 has spent 1200,
  and the top-up's grant is cancelled
- **THEN** the authority cancels 300 and answers a balance of 0

#### Scenario: A spent purchase is cancelled

- **WHEN** the first grant of that key is cancelled instead
- **THEN** the authority cancels 0 and the balance stays 300

#### Scenario: A purchase is cancelled while a request is in flight

- **WHEN** a key bought with 1000 credits and topped up with 500 has spent 900
  and holds 100 for a request in flight, and the first grant is cancelled
- **THEN** the authority cancels 0, the settle debits the request from its hold,
  and the top-up's 500 stays whole

#### Scenario: A cancellation leaves quota committed

- **WHEN** a grant's unused allowance is cancelled
- **THEN** the quota its issuance committed stays committed, and no capacity
  becomes sellable again

#### Scenario: A cancellation is repeated

- **WHEN** a grant's cancellation is sent again after the key was topped up
- **THEN** the authority answers the amount it cancelled the first time and the
  balance is unchanged by the repeat

#### Scenario: A cancelled key is topped up

- **WHEN** a key whose only purchase was cancelled is topped up
- **THEN** the top-up funds the key, which kept its status

### Requirement: An api-family payment option is a once-only purchase

The family's payment publication clause check MUST refuse, at configuration
validation, a clause carrying the `recurring` preset, or `period`,
`reserve_ahead_seconds` or `setup_amount` in its `mechanism_input`, naming the
term, so every api-family `arkhai.payments.v1` option derives one `once` part,
held through the option's dispute window.

#### Scenario: A clause states a recurring preset

- **WHEN** an api-family configured offer states an `arkhai.payments.v1` clause
  with a `recurring` preset
- **THEN** the storefront refuses its configuration at startup, naming
  `recurring`

#### Scenario: A clause states a period

- **WHEN** an api-family configured offer states an `arkhai.payments.v1` clause
  whose `mechanism_input` carries a `period`
- **THEN** the storefront refuses its configuration at startup, naming `period`

### Requirement: A buyer files a case about a payment purchase with its usage reports

The family's payment buying stage MUST offer a `dispute` command that files a
case about a payment purchase at the dispute authority the Agreement names, with
the buyer's dispute credential for that authority, carrying the claim and
requested outcome the buyer states and, as evidence, the exact Agreement, the
payment receipt, the purchase's public delivery result, and the key's usage
reports the buyer kept. The delivery item MUST NOT carry the key's secret. The
buyer MUST keep the filing's operation key and case reference, so a repeated
`dispute` files one case. Before a new filing about a metered key's purchase, the
command MUST sync the key's reports from its storefront; a storefront that gives
none, refuses, does not answer in a bounded time, or answers what a case cannot
state MUST NOT stop the filing, and the command MUST say so. It MUST state how many signed usage reports the filing
carries. A repeat MUST send the recorded filing unchanged and ask the storefront
nothing. An api-family storefront whose domain meters usage MUST
serve the key's owner `GET /api/v1/keys/{key_id}/usage-reports` by position,
relaying the exact signed report bytes its ledger keeps, the reports it refused
and the positions it found missing, each marked as such, and naming the
authority's principal, authenticated and refused as its key read is, and refusing
a key the signer does not own as one that does not exist. A refused report that
names no key the storefront can read MUST be marked without its bytes, since it
may be another buyer's. The buyer
MUST sync and keep a metered key's reports, verified against that principal, as it
reads the key, not only when it disputes, and MUST tell the buyer the positions a
sync found refused and missing.

#### Scenario: A buyer disputes a metered charge

- **WHEN** a buyer runs `dispute` for an inference payment purchase
- **THEN** the case filed at the Agreement's dispute authority carries the
  Agreement, the receipt, the public delivery result and each authority-signed
  usage report the buyer kept, byte for byte as the authority signed it

#### Scenario: The buyer keeps its reports before any dispute

- **WHEN** a buyer reads a metered key with `keys`
- **THEN** it keeps each new report, refused and missing positions marked, and a
  later `dispute` files them even if the storefront no longer relays them

#### Scenario: A dispute reads the newest reports first

- **WHEN** a buyer runs `dispute` for a metered key charged since its last `keys`
- **THEN** the case carries the later reports too, and the command states how many
  signed reports it carries

#### Scenario: The storefront gives no reports as a case is filed

- **WHEN** a buyer runs `dispute` and the key's storefront cannot be reached,
  refuses the read, or does not answer in time
- **THEN** the case is filed with the reports the buyer had kept, and the command
  says the newest could not be read

#### Scenario: A storefront reports a long missing run

- **WHEN** a storefront answers a sync that the positions 1 to 1000000000000 are
  missing
- **THEN** the command names those positions and says later reads go on after them

#### Scenario: The filed delivery carries no secret

- **WHEN** a buyer files a case about a purchase whose delivery carried a key
  secret
- **THEN** no evidence item of the case carries the secret

#### Scenario: A dispute is repeated

- **WHEN** a buyer runs `dispute` again for a purchase after a lost answer
- **THEN** the dispute authority holds one case for it

#### Scenario: Another principal reads a key's reports

- **WHEN** a principal that does not own a key asks for its usage reports
- **THEN** the storefront refuses it as a key that does not exist, and relays no
  report

### Requirement: The commercial ledger states what the authority cancelled

A storefront's commercial ledger MUST record each cancellation it made at the
amount the authority answered, and the key read's `ledger` MUST state it as
`cancelled`, with `remaining` equal to `purchased` less `charged` less
`cancelled`, and never below zero.

#### Scenario: A metered key's purchase is reversed

- **WHEN** a metered key purchased 2000000, was charged 1700000, and its only
  purchase's unused allowance of 300000 is cancelled
- **THEN** its ledger states `cancelled` 300000 and `remaining` 0, agreeing with
  the authority's balance
