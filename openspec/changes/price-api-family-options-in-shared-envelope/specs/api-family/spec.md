## MODIFIED Requirements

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

### Requirement: The issuance subject may carry accepted terms

The family issuance subject MAY carry the accepted terms as canonical JSON,
their digest, and a per-request charge, which the domain's projection reads
from the accepted listing and the settlement option the accepted Agreement
selected, both of which the delivery carries to it; a delivery from stored
evidence that records no selected option, as a released storefront stored it,
MUST still issue, except for a domain whose projection pins the option, which
MUST refuse it before anything is issued; the charge is an integer of at least one in the
uint256 domain, carried in canonical forms as "Quantities and balances are exact
beyond 2^53" states. When present, the digest and charge MUST enter the issuance request
digest and the signed evidence, the authority MUST verify the
digest against the payload and record all three in a table of its own beside
the grant, leaving the grant table's columns unchanged, and `verify` MUST
return the key's pinned terms, digest, and charge; when absent, they MUST be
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

#### Scenario: Metering reads the accepted card

- **WHEN** a later consumer prices a request against a grant issued with
  accepted terms
- **THEN** the authority supplies the grant's full accepted terms, verified
  against their digest, without consulting the storefront

## ADDED Requirements

### Requirement: Quantities and balances are exact beyond 2^53

A purchased quantity, a key's balance, a grant's quantity and resulting balance,
a consumed amount, an adjustment and a pinned request charge MUST be integers in
the uint256 domain, carried without rounding, truncation or binary floating point
by every api-family party. Wherever the family writes one — the authority's
responses, the request bodies its parties sign canonically (the storefront's
issuance and adjust requests, the gates' verify, consume and batched consume
bodies), the issuance request digest, the signed issuance evidence, the provision
terms and the accepted-terms digest's input — a value within the canonical JSON
integer domain (`2^53 - 1`) MUST be a JSON integer and a value beyond it
decimal-digit text, so every response, digest and signature over a value within
that domain stays byte-identical to its form before this requirement. Wherever
the family reads one — the authority's issuance, consume, batched consume and
adjust requests, and a response read by a family client, gate or buyer — it MUST
accept either form, as permanent behaviour rather than a compatibility path, and
refuse a boolean, fraction, sign, exponent or surrounding space. The authority MUST store each value without
loss whatever its magnitude, carrying every stored row's value unchanged through
the migration that does so, and MUST refuse, naming it, an issuance, top-up or
adjustment whose resulting balance would leave the uint256 domain. The
authority's quota composition MUST hold a purchase's credits only in the site
ledger's `dimensions` and `capacity`, which carry them exactly, naming a mirror
dimension it never declares, so the ledger's scalar `units` and `total_units`
mirrors never carry credits and the site schema is unchanged. The authority's
capacity snapshot MUST still report each credit resource's `available_units`,
equal to its available credits in the canonical form above, and its reserve and
probe MUST read a claim naming `units` and no `dimensions` as a claim of that
many credits, so a released API-credits storefront's quota guard, listing-source
check and purchase-time hold read and hold credits against it. The gate ports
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

#### Scenario: A released storefront sells against the new authority

- **WHEN** the `marketplace-v0.4.0` API-credits storefront runs against an
  upgraded authority holding a credit resource of 1,000 credits, 650 available
- **THEN** its quota guard admits a purchase of 650 credits and refuses 651, its
  listing-source check reports the listing available, and its purchase-time
  hold, claiming `{"units": 650}`, reserves 650 credits that the authority's
  issuance then commits, the snapshot row reporting `available_units` 650 as a
  JSON integer

#### Scenario: A snapshot reports credits beyond 2^53

- **WHEN** a credit resource has 10^21 credits available
- **THEN** the snapshot row reports `available_units` as
  `"1000000000000000000000"`, and the ledger's `total_units` mirror is unwritten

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
