## ADDED Requirements

### Requirement: A wholly reversed payment cancels its purchase's unused allowance

An api-family storefront's payment stage MUST read every `arkhai.payments.v1`
purchase with verified settlement evidence from the payment authority's signed
record, until every part of the purchase has paid out with no open extension or
its reversal is handled. It MUST read the open purchases least recently read
first, under its reconciliation limit, so every open purchase is read within a
bounded number of passes. Once the purchase's part is wholly reversed — its
recorded `reversed` equal to its `gross`, by a ruling's reverse, the seller's own
refund, or reverses that together reverse it all — the storefront MUST cancel the
purchase's whole unused allowance at the authority, once. A partial reverse MUST
leave the allowance intact. The storefront MUST NOT compute or apply a financial
remedy. A whole reversal read before the purchase's issuance starts MUST be
recorded through the same serialized write as refund intent, so exactly one of
delivery start and the reversal wins; a reversal that wins MUST block issuance and
cancels nothing. The storefront MUST record a reversal as observed before it sends
the cancellation and record the authority's answer after, so a restart resends the
same cancellation and never a second one. While the purchase's issuance is in
flight, the authority's refusal of an unknown grant MUST leave the reversal
observed, to be sent again; once issuance has failed, the reversal MUST be
recorded as nothing issued. The reversal pass MUST NOT re-deliver a secret.

#### Scenario: A ruling reverses a purchase wholly

- **WHEN** the dispute authority's ruling reverses the whole of a delivered
  payment purchase's held `once` part
- **THEN** the storefront's next reconciliation pass reads the reverse, records
  it, and cancels that purchase's unused allowance at the authority, leaving the
  amount reversed as the ruling set it

#### Scenario: A ruling reverses part of a purchase

- **WHEN** the dispute authority's ruling reverses 300000 of a delivered payment
  purchase's held `once` part of 2000000
- **THEN** the storefront records the reverse and sends no cancellation, and the
  purchase's unused allowance stays as it was

#### Scenario: Partial reverses add up to the whole

- **WHEN** a second reverse leaves a purchase's part wholly reversed
- **THEN** the storefront cancels the purchase's unused allowance, once

#### Scenario: A seller refunds after issuance

- **WHEN** a seller's refund reverses a purchase whose credits were issued
- **THEN** the purchase's unused allowance is cancelled, and the deal records the
  delivery, the refund and the cancellation

#### Scenario: A reverse precedes issuance

- **WHEN** a purchase's payment is wholly reversed before its issuance starts
- **THEN** no key is issued or topped up for it, and no cancellation is sent

#### Scenario: A reverse arrives while issuance is in flight

- **WHEN** a whole reversal is read after the purchase's delivery start and the
  authority refuses its cancellation as an unknown grant
- **THEN** the reversal stays observed, and once the grant is issued the next pass
  cancels its unused allowance

#### Scenario: A reverse arrives after issuance failed

- **WHEN** a whole reversal is read for a purchase whose issuance failed
- **THEN** the storefront records it as nothing issued and sends no further
  cancellation

#### Scenario: More purchases are open than one pass reads

- **WHEN** more purchases are open than the reconciliation's limit
- **THEN** every open purchase is read within a bounded number of passes, the
  newest included

#### Scenario: The storefront restarts mid-cancellation

- **WHEN** the storefront stops after recording a reversal as observed and before
  recording the authority's answer
- **THEN** the next pass sends the same cancellation, and the authority answers
  the cancellation it recorded without cancelling again

#### Scenario: A purchase pays out

- **WHEN** every part of a purchase has paid out with no open extension
- **THEN** the storefront stops reading that purchase

#### Scenario: A database refunded before the upgrade is migrated

- **WHEN** a storefront database holds a purchase refunded, or being refunded,
  after issuance under the earlier rule
- **THEN** the migration records it handled, and no cancellation is sent for it

### Requirement: The authority attributes spending first-in-first-out and cancels a grant's unused allowance once

The authority MUST serve `POST /api/v1/grants/{fulfillment_id}/cancel` to the
`seller` role. It MUST derive the grant's unused allowance under its lock: a key's
lots are its grants of positive quantity in grant order less those already
cancelled, spending — live meter holds included — drains the oldest first, and the
unused allowance of lot *i* is the key's balance less its live holds less the
quantities of every uncancelled lot after *i*, bounded below by zero and above by
lot *i*'s quantity. It MUST lower the key's balance by that figure and record the
cancellation, in one transaction, and answer the key, the grant, the amount
cancelled and the resulting balance. A repeat MUST answer the recorded
cancellation and change nothing; an unknown grant MUST be refused. The key's
status MUST NOT change. The cancellation MUST leave the quota the grant committed
committed.

#### Scenario: The newest purchase is cancelled

- **WHEN** a key bought with 1000 credits and topped up with 500 has spent 1200,
  and the top-up's grant is cancelled
- **THEN** the authority cancels 300 and answers a balance of 0

#### Scenario: A spent purchase is cancelled

- **WHEN** the first grant of that key is cancelled instead
- **THEN** the authority cancels 0 and the balance stays 300

#### Scenario: A purchase is cancelled while a request is in flight

- **WHEN** a key bought with 1000 credits and topped up with 500 has spent 900
  and holds 100 for a request in flight, and the first grant is cancelled
- **THEN** the authority cancels 0, the settle debits the request from its hold,
  and the top-up's 500 stays whole

#### Scenario: A cancellation leaves quota committed

- **WHEN** a grant's unused allowance is cancelled
- **THEN** the quota its issuance committed stays committed, and no capacity
  becomes sellable again

#### Scenario: A cancellation is repeated

- **WHEN** a grant's cancellation is sent again after the key was topped up
- **THEN** the authority answers the amount it cancelled the first time and the
  balance is unchanged by the repeat

#### Scenario: A cancelled key is topped up

- **WHEN** a key whose only purchase was cancelled is topped up
- **THEN** the top-up funds the key, which kept its status

### Requirement: An api-family payment option is a once-only purchase

The family's payment publication clause check MUST refuse, at configuration
validation, a clause carrying the `recurring` preset, or `period`,
`reserve_ahead_seconds` or `setup_amount` in its `mechanism_input`, naming the
term, so every api-family `arkhai.payments.v1` option derives one `once` part,
held through the option's dispute window.

#### Scenario: A clause states a recurring preset

- **WHEN** an api-family configured offer states an `arkhai.payments.v1` clause
  with a `recurring` preset
- **THEN** the storefront refuses its configuration at startup, naming
  `recurring`

#### Scenario: A clause states a period

- **WHEN** an api-family configured offer states an `arkhai.payments.v1` clause
  whose `mechanism_input` carries a `period`
- **THEN** the storefront refuses its configuration at startup, naming `period`

### Requirement: A buyer files a case about a payment purchase with its usage reports

The family's payment buying stage MUST offer a `dispute` command that files a
case about a payment purchase at the dispute authority the Agreement names, with
the buyer's dispute credential for that authority, carrying the claim and
requested outcome the buyer states and, as evidence, the exact Agreement, the
payment receipt, the purchase's public delivery result, and the key's usage
reports the buyer kept. The delivery item MUST NOT carry the key's secret. The
buyer MUST keep the filing's operation key and case reference, so a repeated
`dispute` files one case. An api-family storefront whose domain meters usage MUST
serve the key's owner `GET /api/v1/keys/{key_id}/usage-reports` by position,
relaying the exact signed report bytes its ledger keeps, the reports it refused
and the positions it found missing, each marked as such, and naming the
authority's principal, authenticated and refused as its key read is. The buyer
MUST sync and keep a metered key's reports, verified against that principal, as it
reads the key, not only when it disputes.

#### Scenario: A buyer disputes a metered charge

- **WHEN** a buyer runs `dispute` for an inference payment purchase
- **THEN** the case filed at the Agreement's dispute authority carries the
  Agreement, the receipt, the public delivery result and each authority-signed
  usage report the buyer kept, byte for byte as the authority signed it

#### Scenario: The buyer keeps its reports before any dispute

- **WHEN** a buyer reads a metered key with `keys`
- **THEN** it keeps each new report, refused and missing positions marked, and a
  later `dispute` files them even if the storefront no longer relays them

#### Scenario: The filed delivery carries no secret

- **WHEN** a buyer files a case about a purchase whose delivery carried a key
  secret
- **THEN** no evidence item of the case carries the secret

#### Scenario: A dispute is repeated

- **WHEN** a buyer runs `dispute` again for a purchase after a lost answer
- **THEN** the dispute authority holds one case for it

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
