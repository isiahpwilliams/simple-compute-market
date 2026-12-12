## MODIFIED Requirements

### Requirement: Deterministic option identity

A settlement option ID MUST be lowercase SHA-256 of sorted compact UTF-8 JSON of `settlement` and any present `price` and `lifecycle`, the price including its `usage` list when present. Rates MUST serialize their values as decimal strings, and usage rates as the decimal text they state. Every mechanism that derives an option ID itself MUST hash the same payload. Seller acceptance MUST exact-match the stored listing option and derive mechanism values from it, not buyer-supplied duplicates. An unrecognized option shape MUST be refused at selection before approval or funding.

#### Scenario: Buyer changes condition after discovery

- **WHEN** a buyer changes option parameters so the ID or body no longer matches the stored option
- **THEN** acceptance fails without creating an Agreement

#### Scenario: Lifecycle rights change

- **WHEN** only an option's lifecycle terms change
- **THEN** its option ID changes; an absent lifecycle is hashed without that key

#### Scenario: Usage rates change

- **WHEN** only an option's usage rates change
- **THEN** its option ID changes; an option without usage rates is hashed without
  the `usage` key and keeps the ID it had before usage rates existed

### Requirement: Uint256-safe negotiation values

Negotiated scalar payment amounts in proposals, rates, accepted obligations, and persisted agreed state MUST remain non-negative integers without precision loss. A seller's reference amount derived from an option's rate or from its configured negotiation floor MUST be computed with integer arithmetic on exact values, never through binary floating point or a fixed-precision decimal context; truncation to whole base units is the only permitted rounding. An option's usage rates (negotiation-protocol, "A priced option may state usage rates") are not negotiated rates: they MAY carry a fraction, and no reference amount is derived from them. Canonical JSON wire representations MUST encode uint256-domain values as decimal-digit strings, and persistence MUST round-trip values larger than JSON's safe-integer range and SQLite's signed 64-bit range without rounding or truncation.

#### Scenario: Negotiation uses an 18-decimal token amount

- **WHEN** a proposal contains an amount greater than SQLite's signed 64-bit maximum as a decimal-digit wire value
- **THEN** the seller authenticates and evaluates that exact integer, persists it losslessly, and returns accepted or counterproposal artifacts with the same precision

#### Scenario: Proposal amount is not an unsigned decimal integer

- **WHEN** an amount is negative, fractional, boolean, or otherwise not a non-negative decimal integer
- **THEN** the negotiation rejects it instead of rounding, truncating, or interpreting it through a floating-point value

#### Scenario: A long-duration reference amount exceeds a fixed-precision context

- **WHEN** the selected option advertises a base-unit rate with 21 significant digits and a buyer
  requests a one-year duration
- **THEN** the seller's reference amount equals the rate multiplied by the duration in seconds,
  divided by 3600 and truncated to whole base units, exactly

#### Scenario: The negotiation floor is configured as decimal text

- **WHEN** the selected option advertises no rate and the storefront's negotiation floor is configured
- **THEN** the floor is parsed exactly from its decimal text and never through a floating-point value

#### Scenario: A selected option carries a fractional usage rate

- **WHEN** a buyer selects an option whose price carries one amount rate and a usage rate of `"7.5"`
- **THEN** the seller derives the reference amount from the amount rate alone, exactly as without the usage list, and accepts the fractional usage rate as stated

## ADDED Requirements

### Requirement: A priced option may state usage rates

A settlement option's `price` MAY carry, beside `asset` and `rates`, a `usage`
list pricing consumption of what the option buys. Each entry MUST be `{per,
value}`: `per` a canonical lowercase unit naming what is priced, at most once in
the list, and `value` non-negative decimal text without an exponent, in base units
of the price's `asset`, which MAY carry a fraction. A usage entry populates no
obligation field: no settlement mechanism reads it, and `rates` keeps its meaning,
the obligation fields a mechanism populates, with whole uint256 values. An empty
or absent `usage` list MUST be omitted from the serialized option. The domain
whose listing carries the option says which units it requires.

#### Scenario: A mechanism reads an option with usage rates

- **WHEN** an Alkahest option carries one amount rate and a `usage` list
- **THEN** the mechanism reads the same `rates` it would read without the list,
  and fills no obligation field from a usage entry

#### Scenario: An option states no usage rates

- **WHEN** an option is built without usage rates
- **THEN** it serializes without a `usage` key, byte-identical to its form before
  usage rates existed

#### Scenario: A usage entry is malformed

- **WHEN** a usage value is a JSON number, negative, or carries an exponent, or a
  `per` appears twice
- **THEN** the option is refused rather than rounded or read
