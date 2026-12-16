## MODIFIED Requirements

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
units, and an outcome of `completed`, `cancelled`, or `failed`. Its prompt
token count MUST exclude the cached prompt tokens it counts separately. The
charge for a record MUST be derived only from that record and the usage rates of
the price the grant pins: for `completed` and `cancelled` outcomes, the ceiling,
to a whole base unit, of the exact sum of each token count multiplied by its
per-million rate and divided by one million, plus the image units multiplied by
the image rate, plus the request rate; and zero for `failed`. The sum MUST be
computed on the rates' exact decimal values, never through binary floating point
or a fixed-precision context, and rounded once. A rate the price does not state
MUST be read as zero. Two independent implementations given the same record and
price MUST derive the same integer charge.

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

### Requirement: Usage evidence is secret-free

Inference usage evidence MUST carry the usage record, the pinned price, the
derived charge, the request identity, and the grant and fulfillment identities,
and MUST NOT carry the bearer secret, the prompt, the completion, or any
response payload. Its format MUST admit no free-form field: an attestation it
carries is a reference — a `kind`, a `schema_version`, and a `sha256` digest of
the proof, which is held elsewhere — never an opaque payload. Verification MUST
bind evidence to the grant and the request the consumer expects; the grant and
request identities together name one usage record.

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

### Requirement: The issuance projection names the served model and pins the accepted terms

The inference storefront's issuance projection MUST digest the accepted
listing's `served_model_name` as the service identity and its `resource_id`
as the resource, MUST fill the subject's accepted terms with the canonical
JSON of the selected option's `price` and the accepted listing's `attestation`,
their digest, and its request charge with that option's request rate, and MUST
NOT name an address, so a grant is bound
to the model name the gateway admits and to the price and attestation the
buyer accepted. The connection payload's base URL is the address the inference
authority resolves from the route at issuance. The storefront MUST refuse
settlement evidence that names no selected option before anything is issued, so
no inference key pins no charge.

#### Scenario: Two listings of one model are purchased

- **WHEN** a buyer purchases from two sellers whose cards share a `model_id`
  but serve under different names
- **THEN** the two grants' digested service identities differ, and each
  credential's base URL is the address its own seller's route registers

#### Scenario: Two options of one listing are purchased

- **WHEN** two buyers purchase from one listing, one selecting an option whose
  request rate is 1 and the other one whose request rate is 3
- **THEN** the projection, given the option each Agreement selected, pins each
  grant to its own option's price and request rate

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
input, the authority's grant terms are what consumption and metering price
against, and one digest binds the three.

#### Scenario: The seller reprices between acceptance and fulfillment

- **WHEN** a negotiation is accepted and the seller republishes the listing with
  different usage rates before fulfillment completes
- **THEN** the public result's materialization carries the selected option's
  price in force at acceptance, and it validates against the listing it carries

### Requirement: The gateway admits only paid requests for listed models

The gateway MUST expose chat completions and completions in the OpenAI
version-1 style and MUST forward a request only after the authority has
verified the bearer credential and charged it. A request naming a model the
gateway does not serve MUST be refused before any charge, so the gateway reads
the request body and checks the model before it verifies the key. The
gateway's executable MUST select the listing it fronts as the storefront's
one open listing for its configured resource and served model, read across
every page the storefront returns, retrying until the storefront has published
and refusing readiness on none or several, unless a listing id is configured; it MUST project that listing into the family's
offering, and the charge a request pays MUST be the request rate pinned on the
grant the key was issued under, in that option's asset, returned by
verification, so a republished price reaches
only keys issued after it. A retried request is a second charge, and a
request after a top-up is admitted once the gate's verification entry
expires, until metered consumption replaces the per-request charge. The gateway MUST
answer `401` for a missing or unknown credential, `403` for a revoked one, and
`402` with a pointer to where credits can be bought for an exhausted one. A
gateway MUST serve exactly one model, charging each key its own pinned request
rate, and its model list MUST contain only that model. The inference authority MUST refuse a
verification or charge, batched or not, that names no key scope, so no caller
can reach a key except through the offering it was bought for.

#### Scenario: A listing's options charge different request rates

- **WHEN** the gateway fronts a listing whose two options state request rates
  of 1 and 3, and keys issued under each are presented
- **THEN** each key is charged its own grant's pinned request rate; the
  offering states no charge or current terms read from one option

#### Scenario: A key bought for another model is presented

- **WHEN** a buyer presents a funded key issued for model B to model A's
  gateway and requests model A
- **THEN** the gateway answers `403`, the model server receives nothing, and
  the key's balance is unchanged

#### Scenario: A caller names no scope

- **WHEN** a trusted caller verifies or charges an inference key, singly or in
  a batch, without naming a service and resource
- **THEN** the authority refuses it as `scope_required` and the key's balance
  is unchanged

#### Scenario: The gateway starts before the storefront has published

- **WHEN** the gateway starts with a resource and served model configured and
  the storefront has not yet published that listing
- **THEN** the gateway is not ready, retries the read, and becomes ready
  serving that listing once it is published

#### Scenario: A request names an unlisted model

- **WHEN** a request with a valid, funded key names a model the gateway does not
  serve
- **THEN** the gateway answers `404`, the model server receives nothing, and the
  key's balance is unchanged

#### Scenario: A key is exhausted

- **WHEN** a request arrives on a key with no remaining credits
- **THEN** the gateway answers `402` with the storefront and registry where more
  can be bought, and the model server receives nothing

#### Scenario: A buyer tops up

- **WHEN** a buyer purchases more credits onto an exhausted key
- **THEN** a request on that key is admitted once the gate's verification
  entry for it has expired

#### Scenario: A buyer tops up from another model's listing

- **WHEN** a buyer holding a key issued for one served model purchases onto it
  from the same seller's listing for another
- **THEN** the storefront's issuance is refused by the authority, the buyer
  plugin reports the key's scope, and the first model's balance is unchanged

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

## ADDED Requirements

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

### Requirement: Only request-priced options are publishable without metered consumption

While the gateway charges a fixed amount on admission, the storefront MUST
refuse to publish a listing with an option whose prompt, cached-prompt,
completion, or image usage rate is not zero, or whose request rate is not a whole
number of base units of at least one, and the gateway's charge per admitted
request MUST equal the request rate of the option the key's grant pins. The
request rate MAY be any whole number in the uint256 domain. A published price
MUST be one the seller charges and the issuance digest and ledger can take.

#### Scenario: A per-token rate is configured

- **WHEN** a seller configures an offer whose option has a non-zero completion
  rate
- **THEN** publication is refused naming that rate and nothing is published

#### Scenario: A free or fractional request rate is configured

- **WHEN** a seller configures an option whose request rate is zero or `"0.5"`
- **THEN** publication is refused naming the request rate, since the ledger
  charges whole base units of at least one

#### Scenario: A request rate beyond the JSON-safe range is configured

- **WHEN** a seller configures an eighteen-decimal-token option whose request rate
  is 10,000,000,000,000,000 base units (0.01 tokens)
- **THEN** the listing publishes, the grant pins that charge, the gate signs its
  consume of that amount canonically with the amount as decimal-digit text, and a
  request lowers the key's balance by exactly that amount

#### Scenario: A request-priced listing is consumed

- **WHEN** a buyer makes a successful request against a listing priced at one
  base unit per request
- **THEN** the key's balance falls by exactly one

## REMOVED Requirements

### Requirement: Rate card is integer-valued and carried to issuance

**Reason**: The model card no longer carries a rate card; usage rates are exact
decimal text in each settlement option's price, and a materialization carries
the selected option.

**Migration**: State usage rates in the offer for each option's asset; see
"Usage rates are exact decimal text in each option's price". Inference was never
released, so no published listing or grant carries the old card.

### Requirement: Only request-priced rate cards are publishable without metered consumption

**Reason**: The guard reads the option's usage rates, and the request charge's
cap rises from `2^53 - 1` to the uint256 domain.

**Migration**: Replaced by "Only request-priced options are publishable without
metered consumption".
