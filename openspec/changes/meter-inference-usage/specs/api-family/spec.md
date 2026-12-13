## ADDED Requirements

### Requirement: A key's grant is a spending allowance enforced at admission

The authority's figure for a key of a domain that meters usage MUST be the
key's remaining spending allowance: a bound on what the key may spend, with no
period, equal to the quantity its grants bought. It MUST be enforced
synchronously, before a request is served, and MUST NOT be lowered below zero;
usage admitted beyond it is the provider's loss and is charged to no one.

#### Scenario: A purchase sets the allowance

- **WHEN** a buyer's purchase of 2,000,000 credits issues a new metered key
- **THEN** the authority holds an allowance of 2,000,000 on the key, and a
  top-up of 1,000,000 raises it to what remains plus 1,000,000

### Requirement: The authority admits metered usage by reserve and settle

An authority whose service root composes a domain's usage contribution MUST
serve, to the `service` role, a reserve and a settle for a key, each naming a
request identity and the caller's expected service and resource, judged for an
unknown, out-of-scope or revoked key as a consume is. A reserve MUST carry a
usage bound, which the authority prices with the domain's charge derivation
over the price the key's first grant pins, and MUST hold that amount when the
key's free allowance — its allowance less its live holds — covers it, or
refuse `insufficient_credits` stating the balance and the amount required. A
settle MUST carry the measured usage, and in one transaction MUST derive its
charge, debit at most the request's hold plus the free allowance, release the
hold, and record and sign the usage report. A settle repeated under a recorded
request identity MUST answer the recorded outcome and debit nothing. A hold
MUST lapse at a deadline the authority records from its own clock plus a
configured period, after which it no longer counts against the allowance. An
authority composing no usage contribution MUST serve neither.

#### Scenario: Concurrent requests cannot overrun the allowance

- **WHEN** a key with an allowance of 5 receives two reserves of 3 before
  either settles
- **THEN** the first is held and the second is refused `insufficient_credits`
  stating a balance of 5 and 3 required

#### Scenario: A request is settled for less than its hold

- **WHEN** a request held at 3 settles a usage that prices at 2
- **THEN** the allowance falls by 2, the hold is released, and the usage
  report states a charge of 2

#### Scenario: A settle is repeated

- **WHEN** a settle whose answer was lost is sent again with the same request
  identity
- **THEN** the recorded outcome is answered and the allowance is debited once

#### Scenario: A charge exceeds what the allowance holds

- **WHEN** a request held at 3, on a key with nothing else free, settles a
  usage that prices at 5
- **THEN** the allowance falls by 3 to what it can cover, and the report
  states the derived charge of 5

#### Scenario: A hold is never settled

- **WHEN** a hold's deadline passes with no settle
- **THEN** the hold no longer counts against the key's free allowance, and the
  key is charged nothing for it

#### Scenario: API credits meters nothing

- **WHEN** a reserve or settle reaches an authority whose root composes no
  usage contribution
- **THEN** it is refused, and its keys are consumed as before

### Requirement: The authority signs each usage report and serves them by position

The authority MUST sign each settled record as the domain's usage evidence, in
the settle's transaction, and MUST serve its reports to the `seller` role in
the order of their positions after a given position, a page at a time. A
position MUST be assigned so that no report commits behind one a reader has
seen.

#### Scenario: The storefront reads reports after its position

- **WHEN** the storefront reads reports after position 41 and three requests
  have settled since
- **THEN** it receives reports 42, 43 and 44, each signed by the authority,
  in that order

### Requirement: The gate reserves and settles metered requests

The Python bearer gate MUST offer a reserve, taking a verified key, a request
identity and a usage bound, and a settle, taking the request identity and the
measured usage, each passing the bound or the usage to the authority as opaque
JSON. A settle the authority does not answer MUST be retried a bounded number
of times under the same request identity. The family MUST NOT provide a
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

### Requirement: A storefront keeps a commercial ledger of reported usage

A storefront whose domain contributes a usage verifier MUST read its
authority's usage reports from its last recorded position, verify each against
the grant it issued and the price it recorded at acceptance, derive the charge
itself, and record each key and request identity once, charging the lesser of
its derived charge and the key's remaining purchased amount. A report that does
not verify MUST be recorded as refused, with its reason, and charge nothing. An
authority that cannot be read MUST leave the ledger and its position as they
were.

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

#### Scenario: A report is read twice

- **WHEN** the storefront reads again a report it has recorded
- **THEN** the ledger records nothing more

### Requirement: A buyer's key read states the ledger of a metered key

The storefront's key read MUST state, for a key of a domain that meters usage,
a `ledger` of the key's purchased amount, the amount charged, and the amount
remaining, from the storefront's commercial ledger, beside the authority's
`balance`, which it MUST pass through unchanged. A key of a domain that meters
nothing MUST carry no `ledger`.

#### Scenario: A buyer reads a metered key

- **WHEN** a buyer reads its keys after a request charged 762 credits on a key
  bought for 2,000,000
- **THEN** the key reports a `ledger` of 2,000,000 purchased, 762 charged and
  1,999,238 remaining, beside the authority's `balance`

#### Scenario: A buyer reads an API-credits key

- **WHEN** a buyer reads an API-credits key
- **THEN** the key reports the authority's `balance` and no `ledger`

## REMOVED Requirements

### Requirement: A gateway in front of a model server is one family library

**Reason**: The gateway is removed; an inference meter forwards through its
own code and admits through the gate's reserve and settle.

**Migration**: "The gate reserves and settles metered requests"; `inference`'s
"The metering service admits a request against its grant before the model
server".
