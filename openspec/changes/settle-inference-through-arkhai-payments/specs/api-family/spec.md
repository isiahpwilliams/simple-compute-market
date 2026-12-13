## ADDED Requirements

### Requirement: A reversed payment cancels its purchase's unused allowance

An api-family storefront's payment stage MUST read every `arkhai.payments.v1`
purchase with verified settlement evidence from the payment authority's signed
record, until every part of the purchase has paid out with no open extension or
its reversal is handled. Any `reverse` recorded on the purchase's part — a
ruling's or the seller's own refund, partial or whole — MUST cancel the
purchase's whole unused allowance at the authority, once; the storefront MUST NOT
compute or apply a financial remedy. A reverse read before the purchase's issuance
starts MUST block issuance, as refund intent does, and cancels nothing. The
storefront MUST record a reversal as observed before it sends the cancellation and
record the authority's answer after, so a restart resends the same cancellation
and never a second one. The reversal pass MUST NOT re-deliver a secret.

#### Scenario: A ruling reverses a purchase

- **WHEN** the dispute authority's ruling reverses part of a delivered payment
  purchase's held `once` part
- **THEN** the storefront's next reconciliation pass reads the reverse, records
  it, and cancels that purchase's unused allowance at the authority, leaving the
  amount reversed as the ruling set it

#### Scenario: A seller refunds after issuance

- **WHEN** a seller's refund reverses a purchase whose credits were issued
- **THEN** the purchase's unused allowance is cancelled, and the deal records the
  delivery, the refund and the cancellation

#### Scenario: A reverse precedes issuance

- **WHEN** a purchase's payment is reversed before its issuance starts
- **THEN** no key is issued or topped up for it, and no cancellation is sent

#### Scenario: The storefront restarts mid-cancellation

- **WHEN** the storefront stops after recording a reversal as observed and before
  recording the authority's answer
- **THEN** the next pass sends the same cancellation, and the authority answers
  the cancellation it recorded without cancelling again

#### Scenario: A purchase pays out

- **WHEN** every part of a purchase has paid out with no open extension
- **THEN** the storefront stops reading that purchase

#### Scenario: A database refunded before the upgrade is migrated

- **WHEN** a storefront database holds a purchase refunded after issuance under
  the earlier rule
- **THEN** the migration records it handled, and no cancellation is sent for it

### Requirement: The authority attributes spending first-in-first-out and cancels a grant's unused allowance once

The authority MUST serve `POST /api/v1/grants/{fulfillment_id}/cancel` to the
`seller` role. It MUST derive the grant's unused allowance under its lock: a key's
lots are its grants of positive quantity in grant order less those already
cancelled, spending drains the oldest first, and the unused allowance of lot *i* is
the key's balance less the quantities of every uncancelled lot after *i*, bounded
below by zero and above by lot *i*'s quantity. It MUST lower the key's balance by
that figure and record the cancellation, in one transaction, and answer the key,
the grant, the amount cancelled and the resulting balance. A repeat MUST answer
the recorded cancellation and change nothing; an unknown grant MUST be refused.
The key's status MUST NOT change.

#### Scenario: The newest purchase is cancelled

- **WHEN** a key bought with 1000 credits and topped up with 500 has spent 1200,
  and the top-up's grant is cancelled
- **THEN** the authority cancels 300 and answers a balance of 0

#### Scenario: A spent purchase is cancelled

- **WHEN** the first grant of that key is cancelled instead
- **THEN** the authority cancels 0 and the balance stays 300

#### Scenario: A cancellation is repeated

- **WHEN** a grant's cancellation is sent again after the key was topped up
- **THEN** the authority answers the amount it cancelled the first time and the
  balance is unchanged by the repeat

#### Scenario: A cancelled key is topped up

- **WHEN** a key whose only purchase was cancelled is topped up
- **THEN** the top-up funds the key, which kept its status

### Requirement: An api-family payment option is a once-only purchase

The family's payment publication clause check MUST refuse a clause stating
`period`, `reserve_ahead_seconds` or `setup_amount`, naming the term, so every
api-family `arkhai.payments.v1` option derives one `once` part, held through the
option's dispute window.

#### Scenario: A clause states a period

- **WHEN** an api-family configured offer states an `arkhai.payments.v1` clause
  with a `period`
- **THEN** the storefront refuses the clause, naming `period`, and publishes no
  option from it

### Requirement: A buyer files a case about a payment purchase with its usage reports

The family's payment buying stage MUST offer a `dispute` command that files a
case about a payment purchase at the dispute authority the Agreement names,
carrying the claim and requested outcome the buyer states and, as evidence, the
exact Agreement, the payment receipt, the delivery, and the key's usage reports
as the storefront relays them. An api-family storefront whose domain meters usage
MUST serve the key's owner `GET /api/v1/keys/{key_id}/usage-reports` by position,
relaying the exact signed report bytes its ledger keeps, authenticated and refused
as its key read is.

#### Scenario: A buyer disputes a metered charge

- **WHEN** a buyer runs `dispute` for an inference payment purchase
- **THEN** the case filed at the Agreement's dispute authority carries the
  Agreement, the receipt, the delivery and each authority-signed usage report of
  the key, byte for byte as the authority signed it

#### Scenario: Another principal reads a key's reports

- **WHEN** a principal that does not own a key asks for its usage reports
- **THEN** the storefront refuses it as its key read refuses

### Requirement: The commercial ledger states what the authority cancelled

A storefront's commercial ledger MUST record each cancellation it made at the
amount the authority answered, and the key read's `ledger` MUST state it as
`cancelled`, with `remaining` equal to `purchased` less `charged` less
`cancelled`.

#### Scenario: A metered key's purchase is reversed

- **WHEN** a metered key purchased 2000000, was charged 1700000, and its only
  purchase's unused allowance of 300000 is cancelled
- **THEN** its ledger states `cancelled` 300000 and `remaining` 0, agreeing with
  the authority's balance
