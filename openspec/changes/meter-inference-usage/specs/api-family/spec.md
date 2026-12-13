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
request identity and the caller's expected service and resource. A reserve MUST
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
nothing written.

A hold MUST lapse at a deadline the authority records from its own clock plus
its configured hold period, after which it no longer counts against the
allowance and is deleted when the key is next reserved or settled. On a key of
such a domain the authority MUST refuse `consume` and each batched consume
item `metered_key`, uncharged. An authority composing no usage contribution
MUST serve neither reserve nor settle.

#### Scenario: Concurrent requests cannot overrun the allowance

- **WHEN** a key with an allowance of 5 receives two reserves of 3 before
  either settles
- **THEN** the first is held and the second is refused `insufficient_credits`
  stating a balance of 5, 2 available and 3 required

#### Scenario: A request is settled for less than its hold

- **WHEN** a request held at 3 settles a usage that prices at 2
- **THEN** the allowance falls by 2, the hold is released, and the usage
  report states a charge of 2 and 2 debited

#### Scenario: A settle is repeated

- **WHEN** a settle whose answer was lost is sent again with the same request
  identity and usage
- **THEN** the recorded outcome is answered and the allowance is debited once

#### Scenario: A settle is repeated with other usage

- **WHEN** a settle is sent again under a settled request identity carrying
  other usage
- **THEN** it is refused `request_mismatch`, and the allowance and the
  reports are unchanged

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
unless one is set. An authority sells through one storefront, whose identity
and its rotation identity are the `seller` role's, so the read serves every
report to that storefront.

#### Scenario: The storefront reads reports after its position

- **WHEN** the storefront reads reports after position 41 and three requests
  have settled since
- **THEN** it receives reports 42, 43 and 44, each signed by the authority,
  in that order

### Requirement: The gate reserves and settles metered requests

The Python bearer gate MUST offer a reserve, taking a verified key, a request
identity and a usage bound, and a settle, taking the request identity and the
measured usage, each passing the bound or the usage to the authority as opaque
JSON. A reserve the authority refuses `insufficient_credits` MUST yield the
gate's `402` carrying the refusal's `balance`, `available` and `required`
beside the purchase pointer. A settle the authority does not answer MUST be
retried a bounded number of times under the same request identity. The family MUST NOT provide a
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
itself from the report's usage and that price, and record each key and request
identity once, charging the amount the report states the authority debited
and recording its own derived charge beside it; where the derived charge
exceeds the debit, the entry MUST record the difference as the provider's
loss, charged to no one. A report that does not verify, names a grant the
storefront did not issue, or states a charge that differs from the
storefront's derivation, MUST be recorded as refused, with its reason, and
charge nothing. A position missing from the run the storefront
reads MUST be recorded as a gap, naming it. An authority that cannot be read
MUST leave the ledger and its position as they were. The ledger MUST keep
every entry.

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

#### Scenario: A report is read twice

- **WHEN** the storefront reads again a report it has recorded
- **THEN** the ledger records nothing more

### Requirement: A buyer's key read states the ledger of a metered key

The storefront's key read MUST state, for a key of a domain that meters usage,
a `ledger` of the key's purchased amount, the amount charged — the sum of the
amounts the authority reported it debited — and the amount remaining, from the
storefront's commercial ledger, beside the authority's `balance`, which it
MUST pass through unchanged. A key of a domain that meters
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
