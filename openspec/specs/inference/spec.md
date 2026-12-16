# inference Specification

## Purpose
The inference market domain's vocabulary: the `inference.v1` contract under
which a seller lists one served model with a model card and prices it in
each settlement option's usage rates, a buyer purchases credits at one base
unit of the selected option's asset each, a
request's consumption is recorded and charged deterministically, usage evidence
is signed without secrets, and a registry serves the `inference` schema
identity; and the roles that sell under it over the `api` family kit — the
storefront, the authority service, the metering service in front of the provider's
model servers, and the buyer plugin — with their publication, issuance, admission,
measurement, and time controls. See the [architecture companion](architecture.md).

## Requirements

### Requirement: Versioned inference vocabulary

The inference domain MUST validate listings, round-zero provision intent,
negotiated terms, materializations, receipts, and results against the
`inference.v1` domain contract, and MUST register its codecs under the supported
market-domain contract version with the domain identity `inference.v1`.
Provision intent MUST use version `1`, request a positive integer credit
quantity, and select either a new key or an existing key identified by `key_id`.

#### Scenario: Invalid provision intent is received

- **WHEN** provision intent has another kind or version, a quantity below one,
  or existing-key mode without `key_id`
- **THEN** the domain rejects it before policy or settlement processing

#### Scenario: The domain is loaded beside the shipped domains

- **WHEN** the inference contract is discovered alongside the VM, bare-metal,
  and API-credit contracts
- **THEN** it satisfies the same supported contract version, registers a unique
  domain identity, and passes the shared domain conformance harness without
  modifying core

### Requirement: One listing is one served model

An inference listing MUST describe exactly one served model at one seller. Its
`listing_resource` MUST carry a non-empty `model_id`, an
`artifact_ref` naming the weights served under any scheme, the
`served_model_name`, `context_length`, an enumerated `quantization`, an
architecture block naming modality, `supported_parameters`, an `api_style` of
`openai.v1`, a `provenance` of
`self-hosted` or `resold`, and `offering_mode` equal to `inference`; it MAY
carry an `artifact_digest`, a mutable `display_name`, a `model_owner` principal
distinct from the seller, and an `attestation` envelope. It MUST NOT carry an
address. Every field describing what is served — `model_id`, `artifact_ref`,
`artifact_digest`, `served_model_name`, `api_style`, the context and completion
limits, `quantization`, the architecture block, `supported_parameters`, and
`provenance` — MUST be the value the listing's route registers at the inference
authority; the storefront's configured offer states the display name, the
settlement clauses and each option's usage rates. A listing MUST NOT carry a
rate card: its prices are its settlement options'. A
listing omitting any
required field MUST be refused before it is published: the domain's listing
codec refuses it on the storefront's publication path, and a registry serving
the inference specification refuses it against the served shape at publication
and in its dry-run validation. The codec also holds what the served shape
cannot express, the unit rate and each option's required usage rates. The
inference filter specification that reads prices from the options is its
specification version `3`; the schema identity and its version are unchanged.

A route SHOULD derive `model_id` by the domain's derivation rule — the
upstream owner and repository name, lowercased, with revision and quantization
suffixes stripped; the owner's namespace for private weights; the fine-tuner's
for a fine-tune — so that independent sellers of the same weights converge on
one identifier. Quantization and context limits MUST be carried as explicit
fields, and `model_id` MUST NOT be the only place a deployment property is
expressed. The domain MUST NOT maintain a list of admitted models. A registry
MAY narrow the accepted `model_id` vocabulary by operator policy through its
filter specification and MUST NOT mint, resolve, or alias identifiers. A resold
listing is a legitimate listing.

#### Scenario: Seller serves several models

- **WHEN** a provider registers three routes for three models at one address
  and the seller's storefront states a configured offer for each
- **THEN** the storefront publishes three listings, each with its own
  `listing_id` and one model card, and a filter on one model's rate matches
  only that model's listing

#### Scenario: Two sellers serve the same weights

- **WHEN** two sellers' routes independently derive `model_id` for the same
  upstream weights and their listings publish with different `quantization`,
  `artifact_ref`, and usage rates
- **THEN** both listings carry the same `model_id`, a filter on it returns both,
  and filters on quantization and rate distinguish them

#### Scenario: Listing omits a required field

- **WHEN** a listing candidate lacks `context_length` or `provenance`, or an
  option lacks its prompt or completion usage rate
- **THEN** publication is rejected before the registry stores it

#### Scenario: Listing carries a rate card

- **WHEN** a listing candidate's model card carries a `rate_card`
- **THEN** publication is rejected before the registry stores it

#### Scenario: Listing states an address

- **WHEN** a listing candidate carries an endpoint or base URL
- **THEN** publication is rejected before the registry stores it

#### Scenario: Registry operator narrows the vocabulary

- **WHEN** a registry's filter specification enumerates the `model_id` values it
  accepts and a listing names another
- **THEN** the registry rejects the listing at validation, and no component of
  the domain or registry resolves or aliases the identifier

#### Scenario: Listing is resold

- **WHEN** a listing is published with `provenance: resold` fronting a
  model hosted elsewhere
- **THEN** the listing is accepted and discoverable, and a buyer may filter on
  provenance

### Requirement: Purchase is priced in settlement-asset base units

One inference credit MUST equal one base unit of the asset the selected
settlement option settles in, its `price.asset`. An inference listing MUST price
only through settlement options and MUST NOT carry an accepted escrow, which has
no price of its own to state usage rates in. Each option MUST advertise exactly
one amount rate, of one base unit per credit, and MUST state its usage rates in
its own asset (inference, "Usage rates are exact decimal text in each option's
price"); options on one listing MAY name different assets. Provision intent's
`quantity` MUST be read as base units purchased, and the scalar reference payment
MUST equal that quantity, exactly at any magnitude in the uint256 domain. The
domain's listing codec MUST refuse, before publication, a listing carrying an
accepted escrow, or an option advertising no amount rate, more than one, or a
per-credit rate other than one. The inference storefront MUST publish no accepted
escrow: an option compiled from a settlement clause is published without the
escrow wire, or the demand, its mechanism compiles beside it. An offer MUST state
its usage rates on each settlement clause, so each option's rates are its own
clause's, and the option's identity covers them. The storefront MUST refuse to
publish a listing two of whose Alkahest options cannot both be bought, naming
both options: two that name one chain and escrow contract with different literal
fields, or two equal in chain, escrow contract, literal fields and release
condition. Options that differ only in release condition MUST publish.

#### Scenario: Buyer purchases a balance

- **WHEN** a buyer requests a quantity of 2,000,000 from a listing settling in an
  asset with six decimals
- **THEN** the reference payment is 2,000,000 base units (two whole units of the
  asset)

#### Scenario: Buyer purchases a balance of an eighteen-decimal token

- **WHEN** a buyer requests a quantity of 100,000,000,000,000,000,000 from an
  option settling in an eighteen-decimal token
- **THEN** the reference payment is exactly that many base units (100 whole
  tokens), and the purchase settles through Alkahest at that amount

#### Scenario: Seller advertises a non-unit credit rate

- **WHEN** an inference settlement option carries a per-credit rate other than
  one
- **THEN** the listing codec rejects the listing before publication

#### Scenario: Option or escrow advertises no amount rate, or two

- **WHEN** an inference settlement option carries no amount rate, or two
- **THEN** the listing codec rejects the listing before publication, so no
  published option is one a buyer cannot select

#### Scenario: Two Alkahest options share an escrow contract

- **WHEN** an offer states two Alkahest settlement clauses whose options name one
  chain and one escrow contract, in different tokens
- **THEN** publication is refused naming both options, and a listing whose
  options name one token on two chains publishes

#### Scenario: Two Alkahest options cannot be told apart

- **WHEN** an offer states two Alkahest settlement clauses whose options are equal
  in chain, escrow contract, literal fields and release condition
- **THEN** publication is refused naming both options

#### Scenario: Two options differ only in release condition

- **WHEN** the storefront's publication guard is given two Alkahest options on
  one chain, escrow contract and literal fields, differing only in release
  condition
- **THEN** the listing publishes, and buying either apart is api-family's "An
  inference option is bought through its escrow"

#### Scenario: Listing offers an accepted escrow

- **WHEN** an inference listing candidate carries an accepted escrow
- **THEN** the listing codec rejects the listing before publication

#### Scenario: A clause-compiled listing publishes no escrow

- **WHEN** the inference storefront derives a listing from an offer whose
  Alkahest settlement clause compiles an option and an escrow wire
- **THEN** the listing carries the option, with its demand under its own
  settlement parameters, and no accepted escrow or top-level demand, and the
  listing codec accepts it

#### Scenario: Two options in one asset carry different usage rates

- **WHEN** an offer states two settlement clauses in one asset on different
  chains, each with its own usage rates
- **THEN** each published option carries its own clause's usage rates, and the
  two options' identities differ from each other and from the same options
  without usage rates

#### Scenario: Listing takes payment in a second asset

- **WHEN** a listing carries one option in an eighteen-decimal token and another
  in `USD/2`, each with its own usage rates
- **THEN** the listing codec accepts it, and each option's rates are read in
  that option's asset alone, so a rate bound never reads a price in an asset the
  option does not settle in

### Requirement: Usage record and deterministic charge derivation

A usage record MUST carry the model and key the request ran under, a request
identity, prompt, completion, and cached-prompt token counts, a count of image
units, and an outcome of `completed`, `cancelled`, `failed`, or `unmeasured`.
Its prompt token count MUST exclude the cached prompt tokens it counts
separately. The charge for a record MUST be derived only from that record and
the usage rates of the price the grant pins: for `completed` and `cancelled`
outcomes, the ceiling, to a whole base unit, of the exact sum of each token
count multiplied by its per-million rate and divided by one million, plus the
image units multiplied by the image rate, plus the request rate; and zero for
`failed` and `unmeasured`. The sum MUST be computed on the rates' exact decimal
values, never through binary floating point or a fixed-precision context, and
rounded once. A rate the price does not state MUST be read as zero. Two
independent implementations given the same record and price MUST derive the
same integer charge.

#### Scenario: Cached prompt tokens are priced at their own rate

- **WHEN** a completed record carries 1,000,000 prompt tokens and 1,000,000
  cached prompt tokens against a price of 500 base units per million prompt
  tokens and a request rate of zero
- **THEN** its charge is 500 where the price states no cached rate, and 600
  where it states 100 per million cached prompt tokens

#### Scenario: Streamed response is cancelled midway

- **WHEN** a client stops a streamed request after 400 completion tokens were
  produced against a price of 200 base units per million completion tokens with
  a request rate of 1
- **THEN** the record's outcome is `cancelled` and its charge is 2: the ceiling
  of 1.08

#### Scenario: Fractional rates are rounded once

- **WHEN** a completed record carries 100,000 prompt tokens and 100,000
  completion tokens against `USD/2` rates of `"7.5"` and `"7.5"` per million and a
  request rate of `"0.5"`
- **THEN** its charge is 2 cents, the sum 0.75 + 0.75 + 0.5 rounded once, not
  the 3 that rounding each part would give

#### Scenario: Upstream fails to answer

- **WHEN** the model server returns an error and no usable response
- **THEN** the record's outcome is `failed` and its charge is zero regardless of
  any token count it carries

#### Scenario: The model server reports no usage

- **WHEN** a record's outcome is `unmeasured`
- **THEN** its charge is zero, including the request rate

### Requirement: Usage evidence is secret-free

Inference usage evidence MUST carry the usage record, the pinned price, the
derived charge, the amount the authority debited for it, which MUST be a whole
number of base units at most the derived charge, the request identity, and the grant and
fulfillment identities, and MUST NOT carry the bearer secret, the prompt, the
completion, or any response payload. Its format MUST admit no free-form field:
an attestation it carries is a reference — a `kind`, a `schema_version`, and a
`sha256` digest of the proof, which is held elsewhere — never an opaque
payload. Verification MUST bind evidence to the grant and the request the
consumer expects; the grant and request identities together name one usage
record.

#### Scenario: Evidence is emitted for a completed request

- **WHEN** a usage evidence body is produced for any request
- **THEN** a canary bearer secret, prompt text, and completion text supplied to
  the producing code are absent from the serialized body

#### Scenario: A producer places a secret in the attestation slot

- **WHEN** a usage evidence body is built with a canary bearer secret or prompt
  text as its attestation's payload, digest, or kind
- **THEN** the body is refused, so no signed evidence carries it: the reference
  admits no payload, a digest only as `sha256:` hex, and a kind only as a short
  lowercase identifier

#### Scenario: Evidence for another request is presented

- **WHEN** valid evidence for one request is verified against expected facts
  naming another request on the same grant
- **THEN** verification refuses it

#### Scenario: Evidence states a debit above its charge

- **WHEN** a usage evidence body states an amount debited greater than its
  derived charge
- **THEN** the body is refused

### Requirement: Attestation is reserved and unverified

The model card MAY carry an optional `attestation` envelope with a `kind`, a
`schema_version`, and an opaque `payload` that MUST be canonical JSON, and the
usage evidence MAY carry an attestation reference as its own requirement
states. In this version no component MUST verify, interpret, or act on its contents, a consumer
MUST treat a listing or record with the envelope exactly as one without it, and
a registry MUST NOT expose the envelope as a filter. A future proof format is
introduced as a new `kind` under the same envelope.

#### Scenario: Seller publishes an attestation nobody verifies

- **WHEN** a listing carries an `attestation` envelope
- **THEN** publication, discovery, negotiation, and settlement proceed exactly as
  for a listing without one, and no filter selects on its presence or contents

### Requirement: Discovery under the inference schema identity

A registry serving inference listings MUST declare schema identity `inference`
version `1` and MUST validate and filter listings from the inference filter
specification, version `3`: exact filters on `model_id`, `model_family`,
`quantization`, modality, `supported_parameters`, and `provenance`; range filters
on `context_length` and, as exact decimal text, on the prompt and completion
usage rates of the listing's settlement options; an exact filter `option_asset`
on an option's `price.asset`; and the settlement mechanism projection. Each rate
bound MUST declare `option_asset` as a co-required filter, so a registry refuses
an unpaired bound rather than comparing across assets, and a bound and its asset
MUST hold in one and the same option. The specification MUST NOT describe or
filter a `rate_card`.

#### Scenario: Buyer bounds a rate

- **WHEN** a buyer queries with `option_asset` set and a maximum of 500 base
  units per million completion tokens
- **THEN** listings with an option in that asset whose completion rate exceeds
  500 are excluded, and a listing whose option in that asset lacks the rate is
  excluded rather than matched

#### Scenario: Buyer bounds a fractional rate

- **WHEN** a buyer queries with `option_asset` of `USD/2` and a maximum of `7.5`
  per million prompt tokens
- **THEN** an option stating `"7.5"` matches and one stating `"7.51"` does not

#### Scenario: The asset and the rate are met by different options

- **WHEN** a listing has a `USD/2` option at 50 per million completion tokens and
  a token option at 5 per million, and a query asks for `option_asset` `USD/2`
  and a maximum of 10
- **THEN** the listing is excluded, because no one option meets both

#### Scenario: Buyer bounds a rate without naming an asset

- **WHEN** a query supplies a rate bound and no `option_asset`
- **THEN** the registry refuses it rather than evaluating it

### Requirement: Inference roles are composed from independent distributions

The inference domain MUST be served by four roles, each an independently
installable distribution: a storefront that publishes model-card listings,
negotiates, verifies settlement, requests issuance, and keeps the commercial
ledger of reported usage; an authority that holds keys, grants and their
allowances, the quota ledger, and the signed usage reports; a metering service
that admits requests to the provider's model servers and measures what they
consume; and a buyer plugin that discovers, negotiates, and settles. The
storefront and buyer plugin MUST register through the market-domain entry
points under the identity `inference`. No inference distribution may import an
API-credits distribution.

#### Scenario: Roles are installed

- **WHEN** the inference storefront and buyer distributions are installed from
  built wheels
- **THEN** each registers the `inference.v1` contract once under its entry-point
  group and loads without any API-credits distribution present

#### Scenario: A sibling domain is imported

- **WHEN** an inference module imports an API-credits module, including under
  `TYPE_CHECKING`
- **THEN** the boundary test fails naming the import

### Requirement: Alkahest is the only inference settlement mechanism

The inference storefront and buyer plugin MUST compose exactly one settlement
mechanism, `alkahest.v1`, and MUST NOT depend on the fiat payments
(`arkhai.payments.v1`) distribution. A configuration naming any other mechanism MUST be refused at
startup rather than ignored. The storefront's settlement composition MUST be
the kit's obligation list unmodified, so a second claimant in one deal is a
later addition to that list rather than a new mechanism.

#### Scenario: Another mechanism is configured

- **WHEN** a storefront configuration's settlement priority names a mechanism
  other than `alkahest.v1`
- **THEN** startup fails naming that mechanism before any request is served

#### Scenario: Role wheels are inspected

- **WHEN** the inference role wheels' requirements are read
- **THEN** none requires the fiat payments distribution

### Requirement: Issuance identifiers are inference-labelled and agree across the boundary

Inference issuance requests, results, evidence, and portable fulfillment
references MUST carry `inference` labels distinct from every other domain's, and
the storefront's issuance client and the authority MUST derive the same request
digest for the same request. Issued key identifiers MUST be distinguishable from
another domain's. A key issued for a purchase MUST hold a balance equal to the
purchased quantity, in base units of the selected option's asset, exactly at any
magnitude in the uint256 domain.

#### Scenario: A purchased balance is issued

- **WHEN** a buyer's purchase of 2,000,000 credits on a listing settling in an
  asset with six decimals settles and the key is issued
- **THEN** the authority holds a balance of 2,000,000 base units on the key

#### Scenario: A balance beyond the JSON-safe range is issued

- **WHEN** a purchase of 100,000,000,000,000,000,000 credits on an
  eighteen-decimal token settles and the key is issued
- **THEN** the authority holds exactly that balance and reports it as
  decimal-digit text

#### Scenario: The same request is digested on both sides

- **WHEN** a fixed issuance request is digested by the issuance client and by
  the authority
- **THEN** both produce the same bytes, and those bytes differ from the
  API-credits digest of the equivalent request

#### Scenario: A key is issued

- **WHEN** the inference authority issues a key
- **THEN** its identifier carries the inference prefix

### Requirement: Inference state is isolated

The inference authority and storefront MUST each persist to their own database,
shared with neither each other, nor any other domain's services, nor another inference
seller's. An inference key MUST NOT be accepted by another domain's authority, and
another domain's key MUST NOT be accepted by the inference authority. A key one inference
seller issued MUST NOT be accepted at another's metering service, though both serve one
model and publish to one registry, and a charge at one seller MUST change no balance at
another.

#### Scenario: The stack is stood up beside API credits

- **WHEN** the inference and API-credits stacks run together
- **THEN** each authority and storefront uses an independent volume and no key
  issued by one authority verifies at the other

#### Scenario: Two sellers serve one model

- **WHEN** a buyer holds a key from each of two inference sellers offering one model on
  one registry, and presents the first seller's key at the second's metering service
- **THEN** the request is refused `401`, the model server receives nothing, and both keys'
  balances are unchanged

### Requirement: Bearer credential is delivery, not identity or payment authority

The inference domain MUST treat the marketplace principal that negotiates and
pays, the bearer credential that admits a request, and any authority that
authorizes spending as three separate identities. A bearer credential MUST admit
requests only against its own grant's balance and MUST NOT be accepted as
authorization to negotiate, purchase, top up another key, or authorize a charge
outside its grant.

#### Scenario: Bearer credential is presented to a market operation

- **WHEN** a bearer credential is offered as the credential for a negotiation,
  purchase, or top-up
- **THEN** the operation is refused as unauthenticated rather than treated as
  the key owner's marketplace signature

#### Scenario: The authority has no site identity

- **WHEN** the inference authority is started without a site signing credential
  or without any trusted caller role
- **THEN** it refuses to start before opening its database, and serves no route
  behind a shared secret instead

### Requirement: Quota-backed publication

An inference listing MUST be derived from a route registered at the inference
authority of a configured site, whose identity is the listing's quota
resource, and from the configured offer the storefront's configuration states for the
route's `served_model_name`; publication MUST require that route to be enabled
with available credits. Reconciliation MUST close an open listing when
authoritative
availability reaches zero and MAY reopen it when availability later becomes
positive, MUST close it when its route is withdrawn, and an unavailable
authority MUST preserve the last complete listing state
rather than be read as zero.

The declared quota is a sales cap, not capacity. An inference listing MUST carry
the backed value of the declared backing property; a listing MUST NOT change
backing in place, and admitting the unbacked value is a filter-specification
version change.

#### Scenario: Seller declares no sellable quantity

- **WHEN** a route is registered with a zero declared quantity
- **THEN** no listing is published for it, because the filter specification
  admits only the backed value, and the provider declares a cap instead

#### Scenario: Declared credits are sold out and later replenished

- **WHEN** reconciliation observes zero available credits for an open listing and
  later observes a positive quantity
- **THEN** it closes the listing and subsequently republishes it from the new
  authoritative view

#### Scenario: A route is withdrawn

- **WHEN** the operator registers an open listing's route as not enabled
- **THEN** the listing closes

### Requirement: The issuance projection names the served model and pins the accepted terms

The inference storefront's issuance projection MUST digest the accepted
listing's `served_model_name` as the service identity and its `resource_id`
as the resource, MUST fill the subject's accepted terms with the canonical
JSON of the selected option's `price` and the accepted listing's `attestation`,
and their digest, MUST pin no per-request charge on the subject, and MUST NOT
name an address, so a grant is bound to the model name the meter admits and to
the price and attestation the buyer accepted, and a key's charges are derived
from its pinned price at settle alone: an option whose request rate is zero
issues. The connection payload's base URL is the address the inference
authority resolves from the route at issuance. The storefront MUST refuse
settlement evidence that names no selected option before anything is issued, so
no inference key pins no price.

#### Scenario: Two listings of one model are purchased

- **WHEN** a buyer purchases from two sellers whose cards share a `model_id`
  but serve under different names
- **THEN** the two grants' digested service identities differ, and each
  credential's base URL is the address its own seller's route registers

#### Scenario: Two options of one listing are purchased

- **WHEN** two buyers purchase from one listing, one selecting an option whose
  request rate is 1 and the other one whose request rate is 3
- **THEN** the projection, given the option each Agreement selected, pins each
  grant to its own option's price

#### Scenario: A token-priced option with no request rate is bought

- **WHEN** a buyer buys an option whose price states token rates and a request
  rate of zero
- **THEN** the key is issued with the option's price pinned and no
  per-request charge, and `verify` returns none

#### Scenario: A buyer tops up from another model's listing

- **WHEN** a buyer holding a key issued for one served model purchases onto it
  from the same seller's listing for another
- **THEN** the storefront's issuance is refused by the authority, the buyer
  plugin reports the key's scope, and the first model's balance is unchanged

#### Scenario: Settlement evidence names no selected option

- **WHEN** the storefront fulfils from settlement evidence whose delivery names
  no selected option
- **THEN** it refuses the evidence, and no issuance is requested of the
  authority

### Requirement: The delivery's public result carries the accepted card

The inference storefront MUST extend the delivery's public result with the
contract's materialization built from the accepted listing the kit recorded
at acceptance, the option selected from it, and the delivery context the kit
hands the extension (the mechanism and the escrow uid, with the issuance's
fulfillment id), under one key, so a buyer and an auditor read the rate the
purchase was made at. It is the buyer's copy of the
accepted terms: the storefront's accepted-listing artifact is the issuance
input, the authority's grant terms are what metering prices against, and one digest binds the three.

#### Scenario: The seller reprices between acceptance and fulfillment

- **WHEN** a negotiation is accepted and the seller republishes the listing with
  different usage rates before fulfillment completes
- **THEN** the public result's materialization carries the selected option's
  price in force at acceptance, and it validates against the listing it carries

### Requirement: The buyer plugin discovers by model card under the inference schema

The inference buyer plugin MUST declare the `inference` schema identity and
MUST query only registries declaring it. It MUST offer discovery filters for
model, model family, quantization, modality, supported parameter, provenance,
minimum context length, the option asset, and the rate bounds, compiled from the registry's
served filter specification, and MUST resolve the rate-bound co-requirement
from that specification rather than from code, refusing an unpaired bound
before sending it. A completed purchase MUST give the buyer the key, the
base URL issued with it, and the served model name.

#### Scenario: A buyer searches by model

- **WHEN** a buyer lists inference listings for a `model_id` with a compute
  registry, an API-credits registry, and an inference registry configured
- **THEN** only the registry declaring the `inference` schema is queried and
  only listings for that model are returned

#### Scenario: Buyer bounds a rate without naming an asset

- **WHEN** a buyer asks the plugin for a rate bound and no `option_asset`
- **THEN** the plugin, compiling against the served specification, refuses
  before sending

#### Scenario: A buyer completes a purchase

- **WHEN** a purchase settles and a key is issued
- **THEN** the buyer is shown the key, the base URL, and the model name needed
  for a first request

### Requirement: Usage rates are exact decimal text in each option's price

An inference settlement option's `price` MUST carry a `usage` list stating its
rates per million prompt tokens (`million_prompt_tokens`) and per million
completion tokens (`million_completion_tokens`), and MAY state rates per million
cached prompt tokens (`million_cached_prompt_tokens`), per image unit (`image`),
and per request (`request`), each at most once; a rate it omits MUST be read as
zero. Each value MUST be non-negative decimal text without an exponent, in base
units of the option's `price.asset`, and MAY carry a fraction of a base unit; the
codec MUST refuse a negative, exponent, binary floating-point or non-numeric
value. A materialization, the record of what a grant was issued under, MUST
carry the accepted listing and the selected option, the option the accepted
Agreement selected, whose identity binds its price: its codec MUST refuse an
option whose price is not the one its `option_id` was derived from.

#### Scenario: A USD price below a cent per million tokens

- **WHEN** an option in `USD/2` states `"7.5"` per million cached prompt tokens
- **THEN** the codec accepts it as 7.5 cents per million, exactly

#### Scenario: Seller prices on an eighteen-decimal asset

- **WHEN** an option's usage rate is above the JSON-safe integer range
- **THEN** the option validates, the listing publishes under the publisher's
  canonical signature, and usage evidence pinning the option's price signs and
  verifies

#### Scenario: A usage rate is malformed

- **WHEN** an option's usage value is negative, carries an exponent, or is a
  JSON number
- **THEN** the listing is rejected before publication

#### Scenario: Handoff carries a price other than the selected option's

- **WHEN** a materialization carries the accepted listing and the selected
  option with higher usage rates than its `option_id` was derived from
- **THEN** the materialization codec refuses it, so no record of a grant shows a
  price the buyer did not accept

#### Scenario: Handoff omits the accepted listing

- **WHEN** a materialization carries a price and no accepted listing
- **THEN** the materialization codec refuses it, because there is nothing to
  hold the price to

### Requirement: Each inference party, the meter included, sets its time through its own control

The inference service MUST install its process time source from `time.source`,
`"wall"` by default or `"injected"`. It MUST serve
`GET /api/v1/system/status`, a signed route admitting only the `admin` role,
carrying the time section, in either mode. Under injected time alone it MUST
serve `POST /api/v1/system/time`, a signed route admitting only the `admin`
role, taking `{"now": <Unix seconds>}`, answering
`{"source": "injected", "now": <Unix seconds>}`, refusing an earlier instant
with `409 time_moves_forward` and an invalid body with `422 invalid_time`. It
MUST serve both through the family authority's system route service, under the
family authority's route contracts, and MUST admit the meter's `service` role
to neither.

The inference storefront MUST take its time source, its time-setting route and
its status's time section as `market-composition`'s "Storefront time is
configured and set through one kit route service" requires of every storefront.

The metering service MUST load its settings through the shared
configuration loader, its image setting only the resolver variables. It MUST
install its process time source from `time.source`, `"wall"` by default or
`"injected"`, refusing to start on any other value, naming the setting and
the value, and its gates MUST read that source for every timestamp they sign
and every response they verify. Under injected time alone the meter MUST serve
`POST /test/time`, taking `{"now": <Unix seconds>}` and answering
`{"source": "injected", "now": <Unix seconds>}`, and `GET /test/status`,
reporting its source and now, each behind the control bearer token its
`time.control_token` setting names, supplied from a secret profile, ahead of
its gates and whether or not it has read its routes. A call without that token MUST be refused
`401 authentication_required` and change nothing. A meter configured for
injected time with no control token MUST refuse to start, naming the token's
setting. On wall time the meter MUST serve neither path.

#### Scenario: The administrator sets and reads the inference service's time

- **WHEN** the administrator sets an injected inference service at 1794822300
  to 1794823200, then to 1794822300
- **THEN** the first set answers source `injected` and now 1794823200 and the
  status reports the same, and the second is refused `409 time_moves_forward`

#### Scenario: The meter's role reaches the service's time routes

- **WHEN** a request signed in the `service` role reaches
  `POST /api/v1/system/time` or `GET /api/v1/system/status`
- **THEN** each is refused `403` and the service's time is unchanged

#### Scenario: A wall-time inference service

- **WHEN** the inference service runs with `time.source` unset
- **THEN** its status reports source `wall` and `POST /api/v1/system/time`
  answers `404`

#### Scenario: The administrator sets the inference storefront's time

- **WHEN** the administrator sets an injected inference storefront at
  1794822300 to 1794823200 through the canonical storefront client
- **THEN** it answers source `injected` and now 1794823200, its status reports
  the same, and a set back to 1794822300 is refused `409`

#### Scenario: A wall-time inference storefront

- **WHEN** the inference storefront runs on wall time
- **THEN** its status reports source `wall` and its time-setting route answers
  `404`

#### Scenario: The meter's time is set before it has read its routes

- **WHEN** an injected meter whose authority has not answered its route read,
  and whose health reports it unready, is set one hour forward through its
  control, with its control token
- **THEN** the control answers source `injected` and the new instant, and the
  status reports the same

#### Scenario: A control call carries another token

- **WHEN** `POST /test/time` reaches an injected meter with a bearer token
  other than its control token
- **THEN** it is refused `401 authentication_required` and the meter's time
  is unchanged

#### Scenario: An injected meter has no control token

- **WHEN** a meter is composed on injected time with no control token
- **THEN** it refuses to start, naming `time.control_token`

#### Scenario: A wall-time meter serves no control

- **WHEN** a meter on wall time receives `POST /test/time`
- **THEN** it answers `404` as for any path it does not serve, and nothing is
  forwarded to a model server

### Requirement: The metering service admits a request against its grant before the model server

The metering service MUST be a plain HTTP service that a deployment's own
ingress forwards buyers' requests to, terminating no TLS and routing by no
host, and MUST expose chat completions and completions in the OpenAI version-1
style. For each request it MUST read the request's `model` and refuse one that
no route it serves names before anything is charged; verify the bearer
credential against the scope of that route; call the verification hook; and
reserve the request's pre-flight bound at the authority before the model
server receives anything. It MUST answer `401` for a missing or unknown
credential, `403` for a revoked or out-of-scope one, and `402` for a key
whose free allowance does not cover the bound, the refusal stating the key's
balance, its free allowance as `available`, and the amount required, beside a
purchase pointer naming the route's served model and the storefront and
registry addresses the meter's configuration names. Where the authority does not
answer the verification, or does not answer the reserve, the meter MUST answer
`503` and forward nothing. Only a reserved request
is forwarded, and every reserved request MUST be settled with what its
response consumed, or, on an error of the meter's own, as `failed`, except one
whose hold period leaves no time to settle, which is neither forwarded nor
settled.

#### Scenario: A request names an unlisted model

- **WHEN** a request with a valid, funded key names a model no route the meter
  serves names
- **THEN** the meter answers `404 model_not_found`, the model server receives
  nothing, and the key's balance is unchanged

#### Scenario: A key bought for another model is presented

- **WHEN** a buyer presents a funded key issued for model B's route and
  requests model A, which the meter also serves
- **THEN** the meter answers `403`, model A's server receives nothing, and the
  key's balance is unchanged

#### Scenario: The bound exceeds the free allowance

- **WHEN** a key whose free allowance is 2 credits sends a request whose
  pre-flight bound prices at 3
- **THEN** the meter answers `402 insufficient_credits` with the balance, 2
  available, 3 required and the purchase pointer, and the model server
  receives nothing

#### Scenario: A metered request is charged what it consumed

- **WHEN** an admitted request's response reports 1,203 prompt and 311
  completion tokens against a price of 500 and 1,500 base units per million and a
  request rate of one
- **THEN** the key's balance falls by exactly 3, the ceiling of
  2.068, and its hold is released

#### Scenario: The meter fails after the reserve

- **WHEN** the meter meets an error of its own after a request's reserve and
  before its settle
- **THEN** the request is settled `failed`, charged nothing, and its hold is
  released

### Requirement: One meter serves the routes its configuration names

A meter's configuration MUST name each route it serves by its `route_id`, with
that route's upstream address, an optional upstream credential reference,
and whether its model server reports usage on every chunk, cumulative for the
chunk's own choice, and MUST name the storefront's and the registry's addresses
once. The meter MUST
read the routes from its authority and serve a request whose `model` is the
`served_model_name` of an enabled route it is configured for, admitting it
through a gate of that route's own, which sends that route's service and
resource as the key scope on every authority call. Its `/v1/models` MUST list
the served model names of the enabled routes it is configured for, and no
other. A configuration naming one route twice MUST be refused at startup, and
one whose routes the authority registers under one served model name MUST
leave a starting meter unready, its health naming the two routes, its routes
not read again. A running meter that reads two such routes MUST serve that name
only by the route already serving it, and only while that route is enabled, and
MUST apply the rest of what it read. A meter MUST answer `503` until it has first read its routes,
reading them again until its authority answers, and MUST keep the routes last read
where a later read fails. A route withdrawn at the authority MUST
stop being served once the meter has read its routes again. The meter MUST NOT hold a reserved
request back for the number of requests it is already forwarding.

#### Scenario: One meter serves two models

- **WHEN** a meter is configured for two enabled routes serving two models
  from two model servers
- **THEN** a request naming each model reaches that model's server alone, and
  each is charged against its own key's scope

#### Scenario: More than a hundred requests are forwarded at once

- **WHEN** 101 funded requests reach a meter whose model server answers none of
  them until it has received them all
- **THEN** the model server receives all 101

#### Scenario: A client lists the models

- **WHEN** a client reads `/v1/models` from a meter configured for two routes,
  one of them not enabled at the authority
- **THEN** the list names the enabled route's served model alone

#### Scenario: A configured route is withdrawn

- **WHEN** the operator registers a route the meter serves as not enabled and
  the meter reads its routes
- **THEN** a request naming that route's model is answered `404` uncharged

#### Scenario: A route is withdrawn while two others share a model name

- **WHEN** one read of a running meter shows a second configured route registered
  under a model name the meter serves, and another model's route withdrawn
- **THEN** the shared name is still served by the route that served it, and a
  request naming the withdrawn route's model is answered `404` uncharged

### Requirement: The inference authority refuses an unscoped call

The inference authority MUST refuse a verification, a reserve, a settle, or a
consume, batched or not, that names no key scope, as `scope_required`, so no
caller can reach a key except through the route it was bought for.

#### Scenario: A caller names no scope

- **WHEN** a trusted caller verifies, reserves, settles or consumes against an
  inference key, singly or in a batch, without naming a service and resource
- **THEN** the authority refuses it as `scope_required` and the key's balance
  is unchanged

### Requirement: The pre-flight bound is computed without a tokenizer

The bound a meter reserves for a request MUST be computed from the request
body and the route's served facts alone, for a request carrying k prompts —
one for a chat request, and for a completions request one where its `prompt`
is a string or a list of token ids, and the list's length where it is a list
of strings or a list of token-id lists:
prompt tokens as the body's UTF-8 byte length capped at k times the route's
`context_length`, or k times the route's `context_length` where a chat message
carries any content part that is not text; completion tokens as k times the
greater of the request's `n` and `best_of` times the least of its
`max_completion_tokens` or `max_tokens` where given — the greater of the two
where it gives both, since a model server honours one of them —, the route's
`max_completion_tokens` where registered, and its `context_length`; no cached
prompt tokens and no image units. The body MUST be read as UTF-8 and a body
that is not refused, since its byte length bounds the prompt only in UTF-8. A
body the meter cannot read, or whose bound exceeds 2^53 - 1 completion tokens,
more than a signed request carries, MUST be refused `400 invalid_request` before
anything is reserved. The authority
MUST price the bound's prompt tokens at the higher of the prompt and
cached-prompt rates.

#### Scenario: A request states its completion limit

- **WHEN** a 1,840-byte request asks for at most 512 completion tokens with
  `n` of one on a route of context length 8,192
- **THEN** the bound is 1,840 prompt tokens and 512 completion tokens

#### Scenario: A chat request carries an image

- **WHEN** a 900-byte chat request with an image part asks for at most 256
  completion tokens on a route of context length 8,192
- **THEN** the bound is 8,192 prompt tokens and 256 completion tokens

#### Scenario: A completions request carries several prompts

- **WHEN** a 600-byte completions request carries a list of three prompts with
  `n` of one, `best_of` of two and at most 100 completion tokens, on a route of
  context length 8,192
- **THEN** the bound is 600 prompt tokens and 600 completion tokens

#### Scenario: A completions prompt is a list of token ids

- **WHEN** a 5,200-byte completions request carries one prompt as a list of
  1,000 token ids with `n` of one and at most 100 completion tokens, on a route
  of context length 8,192
- **THEN** the request carries one prompt, and the bound is 5,200 prompt
  tokens and 100 completion tokens

#### Scenario: A request states no completion limit

- **WHEN** a 1,840-byte request states no completion limit on a route of
  context length 8,192 that registers no completion limit
- **THEN** the bound is 1,840 prompt tokens and 8,192 completion tokens

#### Scenario: A request asks for more choices than a bound can state

- **WHEN** a request with `n` of 10^13 names a route of context length 8,192
- **THEN** the meter answers `400 invalid_request`, and nothing is reserved or
  forwarded

### Requirement: The meter measures what each response consumed

The meter MUST set `stream_options.include_usage` on every streamed request it
forwards, and, for a route whose configuration says its server reports
usage on every chunk, `stream_options.continuous_usage_stats`; it
MUST remove from the stream it relays the usage the client did not ask for. It
MUST settle a request from the usage the model server reported: `completed`
for a response read to its end; `cancelled` when the client disconnected —
on a route reporting usage on every chunk, after closing the upstream, from the
usage reported, and on another, after reading the upstream to its end;
`failed` for a non-2xx answer, which is relayed, or a transport failure before a
streamed answer begins or before another is read whole, which is answered `502`; and `unmeasured` for a 2xx answer that
reported no usage. Where a stream stopped before its whole response's usage was
reported, the usage reported MUST be read as the last of each choice, their
completion tokens summed and each prompt's tokens counted once. The meter MUST
stop
reading a forwarded request at the instant it sent the reserve plus the hold
period the reserve answered, less the worst case of its settle and its
retries, closing the upstream and ending a streamed client's stream, and
settle it: for a stream that has begun, `cancelled` from the usage reported,
or, where none was, with as many completion tokens as the content-bearing
deltas the meter read, a reasoning model's reasoning among their content, and
no prompt tokens; and for a request that is not
streamed, or whose stream has not begun, `unmeasured`, answering the client
`504`. A stream the model server breaks off MUST be settled as one the meter
cuts off.
Where the hold period a reserve answers does not exceed that worst case, the
meter MUST forward nothing and answer `503`, settling nothing.

#### Scenario: A streamed completion is relayed as asked

- **WHEN** a client requests a streamed completion without asking for usage
- **THEN** the model server receives `include_usage`, the client's stream ends
  without a usage-only chunk, and the request is settled from the reported
  usage

#### Scenario: A client disconnects mid-stream

- **WHEN** a client disconnects after receiving part of a streamed completion
  from a route whose server reports usage on every chunk
- **THEN** the meter closes the upstream and settles `cancelled` with the
  usage the model server reported

#### Scenario: A client disconnects from a stream of several choices

- **WHEN** a completions request of two prompts with `n` of two, on a route
  whose server reports usage on every chunk, loses its client after the last
  chunks of the first prompt's choices reported 20 prompt tokens with 5 and 2
  completion tokens, and of the second's 30 with 3 and 4
- **THEN** the request is settled `cancelled` with 50 prompt and 14 completion
  tokens

#### Scenario: A client disconnects from a server reporting usage at the end

- **WHEN** a client disconnects after receiving part of a streamed completion
  from a route whose server reports usage only at the end
- **THEN** the meter reads the upstream to its end and settles `cancelled`
  with the usage the model server reported

#### Scenario: A stream outlives the meter's deadline

- **WHEN** a streamed completion on a route reporting usage on every chunk is
  still running at the meter's deadline for its hold
- **THEN** the meter closes it and settles `cancelled` with the usage
  reported, before the hold lapses

#### Scenario: A stream outlives the deadline on a server reporting usage at the end

- **WHEN** a streamed completion on a route whose server reports usage only at
  the end is still running at the meter's deadline, after the meter read 40
  content-bearing deltas
- **THEN** the meter closes the upstream, the client's stream ends, and the
  request is settled `cancelled` with 40 completion tokens and no prompt
  tokens, before the hold lapses

#### Scenario: An unstreamed request outlives the deadline

- **WHEN** a request that is not streamed has no answer from the model server
  at the meter's deadline
- **THEN** the meter closes the upstream, answers the client `504`, and
  settles the request `unmeasured`, charged nothing

#### Scenario: A streamed request is unanswered at the deadline

- **WHEN** a streamed request's answer has not begun at the meter's deadline
- **THEN** the meter closes the upstream, answers the client `504`, and
  settles the request `unmeasured`, charged nothing

#### Scenario: The hold period leaves no time to settle

- **WHEN** a reserve answers a hold period no longer than the meter's worst
  case for its settle and its retries
- **THEN** the meter forwards nothing, answers the client `503`, and settles
  nothing, the hold lapsing unsettled

#### Scenario: The model server fails

- **WHEN** the model server answers a forwarded request with a `5xx`
- **THEN** the request is settled `failed` and the key's balance is unchanged

#### Scenario: The model server breaks off a stream

- **WHEN** a model server reporting usage only at the end breaks off a stream
  after the meter read two content-bearing deltas
- **THEN** the client's stream ends and the request is settled `cancelled` with
  two completion tokens and no prompt tokens

#### Scenario: The model server reports no usage

- **WHEN** the model server answers `200` with no usage block
- **THEN** the request is settled `unmeasured`, the key's balance is unchanged,
  and its hold is released

### Requirement: The buyer's credential stops at the meter

The meter MUST NOT forward the buyer's bearer credential to a model server. A
credential a model server requires MUST be the meter's own for that route,
supplied from a mounted secret.

#### Scenario: A request is forwarded

- **WHEN** an admitted request is forwarded
- **THEN** the model server receives no `Authorization` value supplied by the
  buyer

### Requirement: Streaming responses are relayed unbuffered

The meter MUST relay a streamed response to the buyer as it arrives and MUST
NOT hold it until the model server finishes.

#### Scenario: A completion is streamed

- **WHEN** a buyer requests a streamed completion
- **THEN** the first event reaches the buyer before the model server has sent
  the last

### Requirement: The meter and buyer carry verification seams for a later proof

The meter MUST call a verification hook after the key is verified and before
its bound is reserved, and the buyer plugin MUST call one before it proposes
settlement; the meter's receives the key's accepted terms and digest as
verification returned them, the plugin's the envelope of the listing being
bought, and either may refuse. In this version both hooks admit everything,
and the meter image MUST be built from digest-pinned inputs so a later proof
format can measure it.

#### Scenario: No proof format is configured

- **WHEN** a request is admitted and forwarded, or a purchase proceeds to
  settlement, with no verification configured
- **THEN** behaviour is as without the hooks, and the hooks' presence is
  observable only in the meter's and plugin's extension points

### Requirement: A listing publishes no image rate the meter cannot count

The storefront MUST refuse to publish an inference option whose price states a
non-zero image rate, naming it, since the meter counts no image units.

#### Scenario: An image rate is configured

- **WHEN** a seller configures an option with a non-zero image rate
- **THEN** publication is refused naming the image rate and nothing is
  published

### Requirement: A key's allowance and standing bind each request at its reserve

The metering service MUST admit each request on the authority's answer to that request's
own reserve, whatever other requests the key has running. Requests arriving together MUST
be admitted only while the key's free allowance covers their bounds, and each of the
others MUST be refused `402` with the purchase pointer before the model server receives
anything. A key revoked while a request it was admitted for is running MUST NOT stop or
void that request, which is completed and charged its measured usage; the key's next
request MUST be refused `403`. A top-up made while a request is running MUST count toward
the key's next reserve. Each admitted request MUST be charged once.

#### Scenario: Requests arrive together on a short allowance

- **WHEN** a buyer sends N requests at once on a key whose allowance covers the bounds of
  k of them, and the model server holds its answers
- **THEN** exactly k reach the model server and the other N−k are refused `402
  insufficient_credits` with the purchase pointer while the k are held
- **AND** once the k are answered, the key's balance has fallen by exactly their k charges

#### Scenario: A key is revoked mid-stream

- **WHEN** a key is revoked after a stream it was admitted for has begun
- **THEN** the stream is relayed to its end and charged the usage reported
- **AND** the key's next request is refused `403 key_revoked` and reaches no model server

#### Scenario: A key is topped up while a request runs

- **WHEN** a request is refused for credit while another holds most of the key's
  allowance, and the key is topped up before the other ends
- **THEN** the refused request, sent again, is admitted
- **AND** each admitted request is charged once
