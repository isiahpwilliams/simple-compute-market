## ADDED Requirements

### Requirement: A wholly reversed payment cancels its purchase's unused allowance

An api-family storefront's payment stage MUST read every `arkhai.payments.v1`
purchase with verified settlement evidence from the payment authority's signed
record, until every part of the purchase has paid out with no open extension or its
reversal is handled. It MUST read the open purchases least recently read first,
under its reconciliation limit, so every open purchase is read within a bounded
number of passes. Once the purchase's part is wholly reversed — its recorded
`reversed` equal to its `gross`, by a ruling's reverse, the seller's own refund, or
reverses that together reverse it all — the storefront MUST cancel the purchase's
whole unused allowance at the authority, once. A partial reverse MUST leave the
allowance intact, and the storefront MUST record no reversal for it. The storefront
MUST NOT compute or apply a financial remedy. A settle MUST read the purchase's
record before it starts a delivery; a record it cannot read MUST NOT hold the
delivery up, since the stored receipt proves the payment, and the pass that next
reads the record acts on a reversal it finds. An Agreement deposit the option
advertises still precedes the delivery. A whole reversal read before the purchase's
issuance starts MUST be recorded through the same serialized write as refund intent,
so exactly one of delivery start and the reversal wins; a reversal that wins MUST
block issuance and cancels nothing. The storefront MUST record a reversal as
observed before it sends the cancellation and record the authority's answer after,
so a restart resends the same cancellation and never a second one. While the
purchase's issuance is in flight, the authority's refusal of an unknown grant MUST
leave the reversal observed, to be sent again; once issuance has failed, that
refusal MUST resolve the reversal as nothing issued. As a reversal resolves, the
storefront MUST write to its stage event log that it was cancelled, with the amount,
or that nothing was issued, naming the negotiation. The reversal pass MUST NOT
re-deliver a secret.

#### Scenario: A ruling reverses a purchase wholly

- **WHEN** the dispute authority's ruling reverses the whole of a delivered
  payment purchase's held `once` part
- **THEN** the storefront's next reconciliation pass reads the reverse, records
  it, and cancels that purchase's unused allowance at the authority, leaving the
  amount reversed as the ruling set it

#### Scenario: A ruling reverses part of a purchase

- **WHEN** the dispute authority's ruling reverses 300000 of a delivered payment
  purchase's held `once` part of 2000000
- **THEN** the storefront records no reversal and sends no cancellation, and the
  purchase's unused allowance stays as it was

#### Scenario: Partial reverses add up to the whole

- **WHEN** a second reverse leaves a purchase's part wholly reversed
- **THEN** the storefront cancels the purchase's unused allowance, once

#### Scenario: A seller refunds after issuance

- **WHEN** a seller's refund reverses a purchase whose credits were issued
- **THEN** the purchase's unused allowance is cancelled, and the deal records the
  delivery, the refund and the cancellation

#### Scenario: A reverse precedes issuance

- **WHEN** a purchase's payment is wholly reversed, and the storefront reads the
  reversal before the purchase's issuance starts
- **THEN** no key is issued or topped up for it, and no cancellation is sent

#### Scenario: The payment's record cannot be read before issuance

- **WHEN** a purchase's payment is wholly reversed, its option advertises no
  Agreement deposit, and the payment authority's record cannot be read as the
  purchase's issuance is about to start
- **THEN** the purchase is issued on its stored signed receipt, and the pass that
  next reads the reversal cancels its unused allowance

#### Scenario: A reverse arrives while issuance is in flight

- **WHEN** a whole reversal is read after the purchase's delivery start and the
  authority refuses its cancellation as an unknown grant
- **THEN** the reversal stays observed, and once the grant is issued the next pass
  cancels its unused allowance

#### Scenario: A reverse arrives after issuance failed

- **WHEN** a whole reversal is read for a purchase whose issuance failed and the
  authority refuses its cancellation as an unknown grant
- **THEN** the storefront records it as nothing issued and sends no further
  cancellation

#### Scenario: An operator asks what a reversal came to

- **WHEN** a wholly reversed purchase's unused allowance was cancelled, and the
  storefront's administrator reads the stage events of its negotiation
- **THEN** they name the cancellation and the amount cancelled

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
cancelled and the resulting balance, each amount carried as "Quantities and
balances are exact beyond 2^53" carries a balance. A repeat MUST answer the recorded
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
`dispute` files one case. Before a new filing about a metered key's purchase, the
command MUST sync the key's reports from its storefront; a storefront that gives
none, refuses, does not answer in a bounded time, or answers what a case cannot
state MUST NOT stop the filing, and the command MUST say so. It MUST state how many signed usage reports the filing
carries. A repeat MUST send the recorded filing unchanged and ask the storefront
nothing. An api-family storefront whose domain meters usage MUST
serve the key's owner `GET /api/v1/keys/{key_id}/usage-reports` by position,
relaying the exact signed report bytes its ledger keeps, the reports it refused
and the positions it found missing, each marked as such, and naming the
authority's principal, authenticated and refused as its key read is, and refusing
a key the signer does not own as one that does not exist. A refused report that
names no key the storefront can read MUST be marked without its bytes, since it
may be another buyer's. The buyer
MUST sync and keep a metered key's reports, verified against that principal, as it
reads the key, not only when it disputes, and MUST tell the buyer the positions a
sync found refused and missing.

#### Scenario: A buyer disputes a metered charge

- **WHEN** a buyer runs `dispute` for an inference payment purchase
- **THEN** the case filed at the Agreement's dispute authority carries the
  Agreement, the receipt, the public delivery result and each authority-signed
  usage report the buyer kept, byte for byte as the authority signed it

#### Scenario: The buyer keeps its reports before any dispute

- **WHEN** a buyer reads a metered key with `keys`
- **THEN** it keeps each new report, refused and missing positions marked, and a
  later `dispute` files them even if the storefront no longer relays them

#### Scenario: A dispute reads the newest reports first

- **WHEN** a buyer runs `dispute` for a metered key charged since its last `keys`
- **THEN** the case carries the later reports too, and the command states how many
  signed reports it carries

#### Scenario: The storefront gives no reports as a case is filed

- **WHEN** a buyer runs `dispute` and the key's storefront cannot be reached,
  refuses the read, or does not answer in time
- **THEN** the case is filed with the reports the buyer had kept, and the command
  says the newest could not be read

#### Scenario: A storefront reports a long missing run

- **WHEN** a storefront answers a sync that the positions 1 to 1000000000000 are
  missing
- **THEN** the command names those positions and says later reads go on after them

#### Scenario: The filed delivery carries no secret

- **WHEN** a buyer files a case about a purchase whose delivery carried a key
  secret
- **THEN** no evidence item of the case carries the secret

#### Scenario: A dispute is repeated

- **WHEN** a buyer runs `dispute` again for a purchase after a lost answer
- **THEN** the dispute authority holds one case for it

#### Scenario: Another principal reads a key's reports

- **WHEN** a principal that does not own a key asks for its usage reports
- **THEN** the storefront refuses it as a key that does not exist, and relays no
  report

### Requirement: The commercial ledger states what the authority cancelled

A storefront's commercial ledger MUST record each cancellation it made at the
amount the authority answered, and the key read's `ledger` MUST state it as
`cancelled`, with `remaining` equal to `purchased` less `charged` less
`cancelled`, and never below zero.

#### Scenario: A metered key's purchase is reversed

- **WHEN** a metered key purchased 2000000, was charged 1700000, and its only
  purchase's unused allowance of 300000 is cancelled
- **THEN** its ledger states `cancelled` 300000 and `remaining` 0, agreeing with
  the authority's balance

## MODIFIED Requirements

### Requirement: A buyer reads its own keys through its storefront

Every api-family storefront MUST serve `GET /api/v1/keys`, under the operation
`buyer_keys_list`, to any principal whose signature verifies, as the buyer
role, running an exact retry again, and MUST answer it with the authority's
owner read for the signer's canonical principal, unchanged but for a `ledger`
it adds to each key of a domain that meters usage: the key's purchased amount,
the amount charged — the sum of the amounts the authority reported it debited —
the amount cancelled — the sum of the amounts the authority answered it cancelled
of the key's reversed purchases — and the amount remaining, what the purchases
leave after the charges and the cancellations and never below zero, from the
storefront's commercial ledger, each an integer in the
uint256 domain carried as "Quantities and balances are exact beyond 2^53"
carries a balance. The authority's `balance` MUST pass through
unchanged, and a key of a domain that meters nothing MUST carry no `ledger`.
The storefront MUST NOT keep any part of the authority's answer. It MUST
refuse the read `503 key_authority_unavailable` when the authority gives no readable answer —
none, a `5xx`, or one that does not parse or cannot be authenticated as the
authority's — and `502 key_authority_refused`, naming the authority's error,
when the authority refuses the storefront's call; neither refusal carries any
key. The operation's name and path MUST be declared once, where both the
selling and the buying library read them.

#### Scenario: A buyer reads its balance after a purchase

- **WHEN** a buyer that has bought credits reads its keys from the storefront
- **THEN** it is answered its key with the balance the authority holds, its
  scope and the current address of its route

#### Scenario: A buyer reads its balance after use and after a top-up

- **WHEN** a buyer's key is charged for a request, then topped up, and the
  buyer reads its keys after each
- **THEN** each answer carries the balance the authority held at that read

#### Scenario: A route's address changed after delivery

- **WHEN** the operator registers a new address for a key's route after the
  key was delivered and the buyer reads its keys
- **THEN** the key is answered with the new address, while the delivery's
  record keeps the address issued

#### Scenario: Another principal reads

- **WHEN** a principal that owns none of a buyer's keys reads its keys from the
  same storefront
- **THEN** it is answered none of the buyer's keys

#### Scenario: The authority cannot be reached

- **WHEN** a buyer reads its keys while the storefront's authority gives no
  answer
- **THEN** the storefront answers `503 key_authority_unavailable` carrying no
  key

#### Scenario: The authority refuses the storefront

- **WHEN** the authority refuses the storefront's owner read
- **THEN** the storefront answers `502 key_authority_refused` naming the
  authority's error and carrying no key

#### Scenario: A buyer reads a metered key

- **WHEN** a buyer reads its keys after a request charged 762 credits on a key
  bought for 2,000,000
- **THEN** the key reports a `ledger` of 2,000,000 purchased, 762 charged, 0
  cancelled and 1,999,238 remaining, beside the authority's `balance`

#### Scenario: A buyer reads an API-credits key

- **WHEN** a buyer reads an API-credits key
- **THEN** the key reports the authority's `balance` and no `ledger`

### Requirement: The buying library reports a principal's keys

The api family's buying library MUST register a `keys` command in every
domain's command group. It MUST read keys from each storefront the buyer's
delivery run logs for the domain record, once per storefront and buyer
principal its delivery runs record, each read signed as that principal, and
MUST NOT ask a storefront no run of the buyer's records; `--seller-url` MUST
narrow it to one recorded storefront. A run's storefront MUST be that of its
agreed attempt. It MUST verify each answer against the publisher principals
recorded last by that principal's run whose delivery to that storefront was
recorded last, a refreshed trust replacing the agreed
principals, and, where the answer does not authenticate against them, MUST
refresh them once through that run's signed listing refresh, recording the
refreshed trust when it changed, and verify again; an answer that still cannot
be authenticated, or whose refresh fails, MUST be treated as a `503
key_authority_unavailable` is. It MUST show each key's balance, scope, route and
recent usage under the domain's label, with the `ledger` of a key that states
one — its purchased, charged, cancelled and remaining amounts — beside the
balance, and with `--json` emit each storefront's answer, each naming the buyer principal
its run recorded. Where a
storefront answers `503 key_authority_unavailable` or another `503`, cannot be
reached, answers what is not the key read, or the run's identity cannot be
resolved, it MUST show that storefront's
keys from the buyer's own delivery records — key id, delivered address and
balance at delivery — marked as the buyer's record and not current; any other
refusal MUST be reported by its code; a command that could not read every
storefront it asked MUST exit non-zero. It MUST NOT print a
delivered secret.

#### Scenario: A buyer lists its keys

- **WHEN** a buyer that bought from two storefronts of one domain runs `keys`
- **THEN** it is shown each storefront's keys with their balances, verified
  against the principals its run logs recorded

#### Scenario: A buyer bought from one storefront under two profiles

- **WHEN** a buyer that bought from one storefront under two buyer principals
  runs `keys`
- **THEN** the storefront is read once as each principal, and each
  principal's keys are shown, named by the principal they were read as

#### Scenario: A storefront cannot reach its authority

- **WHEN** a buyer runs `keys` and a storefront answers `503
  key_authority_unavailable`
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A storefront rotated its signing principal

- **WHEN** a buyer runs `keys` after a storefront it bought from has rotated
  the principal it signs with, and the listing names the new principal
- **THEN** the answer is verified after one signed listing refresh, the run
  records the refreshed trust, and the keys are shown as current

#### Scenario: A storefront's answer cannot be authenticated

- **WHEN** a buyer runs `keys` and a storefront's answer verifies against
  neither the recorded nor the refreshed principals
- **THEN** that storefront's keys are shown from the buyer's delivery records,
  marked not current, and the command exits non-zero

#### Scenario: A domain registers its buyer commands

- **WHEN** a buyer plugin registers the buying library's command group
- **THEN** the group carries the `keys` command

#### Scenario: A buyer lists a metered key

- **WHEN** a buyer runs `keys` and a storefront answers a key with a `ledger`
  beside one without
- **THEN** the first is shown with its balance and its ledger's purchased,
  charged, cancelled and remaining amounts, and the second with its balance alone

### Requirement: A key's grant is a spending allowance enforced at admission

The authority's figure for a key of a domain that meters usage MUST be the
key's remaining spending allowance: a bound on what the key may spend, with no
period, equal to the quantity its grants bought less the unused allowance a
grant's cancellation removed. It MUST be enforced
synchronously, before a request is served, and MUST NOT be lowered below zero;
usage admitted beyond it is the provider's loss and is charged to no one.

#### Scenario: A purchase sets the allowance

- **WHEN** a buyer's purchase of 2,000,000 credits issues a new metered key
- **THEN** the authority holds an allowance of 2,000,000 on the key, and a
  top-up of 1,000,000 raises it to what remains plus 1,000,000
