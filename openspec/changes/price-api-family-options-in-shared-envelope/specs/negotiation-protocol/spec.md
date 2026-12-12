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
