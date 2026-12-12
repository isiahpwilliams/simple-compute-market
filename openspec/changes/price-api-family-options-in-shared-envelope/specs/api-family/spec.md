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
from the accepted listing; the charge is an integer of at least one in the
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
by every api-family party. The authority's responses MUST carry each as
decimal-digit text; its issuance, consume, batched consume and adjust requests
MUST accept each as a JSON integer or decimal-digit text and refuse a boolean,
fraction, sign, exponent or surrounding space. In the issuance request digest,
the signed issuance evidence and the provision terms, a value within the
canonical JSON integer domain (`2^53 - 1`) MUST be a JSON integer and a value
beyond it decimal-digit text, so every digest and signature computed before this
requirement stays byte-identical. The authority MUST store each value without
loss whatever its magnitude, carrying every stored row's value unchanged through
the migration that does so, and MUST refuse, naming it, an issuance, top-up or
adjustment whose resulting balance would leave the uint256 domain. The gate ports
and the buying library MUST compute balances, amounts and scaled prices exactly,
refusing a value they cannot carry rather than rounding it.

#### Scenario: An eighteen-decimal purchase is issued and consumed

- **WHEN** a key is issued with a quantity of 100,000,000,000,000,000,000 and
  then consumed by 10,000,000,000,000,000
- **THEN** the authority stores and reports a balance of
  `"99990000000000000000"`, exactly

#### Scenario: A released middleware consumes

- **WHEN** a gate built from the released `apicredits-middleware` sends a consume
  whose `amount` is a JSON integer and reads the response's text balance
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
