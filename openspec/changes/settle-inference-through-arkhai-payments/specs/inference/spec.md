## ADDED Requirements

### Requirement: Inference settles through Alkahest and Arkhai payments

The inference storefront and buyer plugin MUST compose two settlement
mechanisms, `alkahest.v1` and `arkhai.payments.v1`, each through the api family's
distribution for that mechanism. The storefront MUST compose a dispute policy, so
that an `arkhai.payments.v1` option carries the adjudication term its authority
list admits. A configuration whose settlement priority names any other mechanism
MUST be refused at startup rather than ignored. The storefront's settlement
composition MUST be the kit's obligation list unmodified, so a second claimant in
one deal is a later addition to that list rather than a new mechanism.

#### Scenario: Another mechanism is configured

- **WHEN** a storefront configuration's settlement priority names a mechanism
  other than `alkahest.v1` and `arkhai.payments.v1`, such as `contact`
- **THEN** startup fails naming that mechanism before any request is served

#### Scenario: A storefront publishes a payment option

- **WHEN** a configured offer states an `arkhai.payments.v1` clause in `USD/2`
  with its usage rates
- **THEN** the route's listing carries an `arkhai.payments.v1` option in `USD/2`
  whose price carries those usage rates and whose lifecycle names a dispute
  authority from the storefront's authority list

#### Scenario: A buyer pays by card

- **WHEN** a buyer selects an inference listing's `arkhai.payments.v1` option,
  approves the mandate and settles
- **THEN** the storefront issues the key only after verifying the payments
  service's signed receipt, and the buyer is given the key, the base URL and the
  served model name

### Requirement: The inference buyer verifies a listing before paying by either mechanism

The inference buyer's payment stage MUST run the same purchase-time verification
hook as its Alkahest stage, before selection and before proposal, and MUST read
the payer account from its `[inference].payer_account` setting.

#### Scenario: Verification refuses a payment purchase

- **WHEN** the configured verification hook refuses a listing's attestation and
  the buyer selected its `arkhai.payments.v1` option
- **THEN** the buyer proposes nothing and no mandate is approved

## REMOVED Requirements

### Requirement: Alkahest is the only inference settlement mechanism

**Reason**: Inference settles through Arkhai payments too, as the maintainers'
review asks.

**Migration**: "Inference settles through Alkahest and Arkhai payments".
