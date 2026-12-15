## MODIFIED Requirements

### Requirement: The issuance subject may carry accepted terms

The family issuance subject MAY carry the accepted terms as canonical JSON and
their digest, which travel together, and beside them a per-request charge,
which the domain's projection reads from the accepted listing and the
settlement option the accepted Agreement selected, both of which the delivery
carries to it; a subject carrying terms MAY pin no charge, as a domain whose
keys are debited at settle pins none, and a charge MUST NOT be pinned without
terms. A delivery from stored
evidence that records no selected option, as a released storefront stored it,
MUST still issue, except for a domain whose projection pins the option, which
MUST refuse it before anything is issued; the charge is an integer of at least one in the
uint256 domain, carried in canonical forms as "Quantities and balances are exact
beyond 2^53" states. When present, the digest and the charge MUST enter the issuance request
digest and the signed evidence, the authority MUST verify the
digest against the payload and record the terms, their digest and any charge in a table of its own beside
the grant, leaving the grant table's columns unchanged, and `verify` MUST
return the key's pinned terms and digest, and its charge where one is pinned; what is absent MUST be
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

#### Scenario: Terms are pinned with no charge

- **WHEN** an issuance request carries accepted terms and their digest and no
  per-request charge
- **THEN** the authority records the terms and digest with no charge, `verify`
  returns them with no `request_charge`, and the request's digest carries the
  terms digest alone

#### Scenario: A charge is pinned without terms

- **WHEN** an issuance request carries a per-request charge and no accepted
  terms
- **THEN** the request is refused before anything is issued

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

#### Scenario: Metering reads the accepted terms

- **WHEN** a later consumer prices a request against a grant issued with
  accepted terms
- **THEN** the authority supplies the grant's full accepted terms, verified
  against their digest, without consulting the storefront

### Requirement: A domain contributes through one typed bundle per side

The selling library MUST define a frozen selling bundle and the buying library
a frozen buying bundle, each typed against the packages its fields reference.
A storefront composition root MUST hand the selling library one bundle naming
the domain's issuance label, kind literals and schema identity, listing schema
and publication mapping, issuance projection, optional publication guards,
optional acceptance hook, optional delivery public-result extension, and
optional usage verifier; a buyer plugin MUST hand the buying library a bundle
naming its schema identity, filters, rendering, and commands. The kit MUST treat
every optional field's absence as valid and MUST NOT discover or import a domain
to obtain a contribution.

#### Scenario: A domain omits every optional contribution

- **WHEN** a storefront composes the selling library with no guard, no
  acceptance hook, no public-result extension, and no usage verifier
- **THEN** publication, acceptance, and delivery run with the kit's defaults,
  the storefront keeps no ledger of reported usage, and no placeholder
  implementation is supplied

#### Scenario: A domain extends the public result

- **WHEN** a storefront's bundle supplies a public-result extension and a
  delivery completes
- **THEN** the delivery's public result carries the extension beside the
  connection payload and never the bearer secret

### Requirement: A key is scoped to its first grant

The authority MUST bind a key to the service, resource, and accepted terms
digest of the grant that created it and MUST refuse an existing-key issuance
whose service, resource, or terms differ, naming the refusal, so a key's one
balance is only ever spent on what every one of its grants bought, at the
charge each was bought at. `verify`, `consume`, and each batched consume item
MAY carry the caller's expected service and resource; when present, the
authority MUST refuse a key whose first grant's scope differs, uncharged, with
a named status, and when absent it MUST NOT refuse the call or item by scope. A
gate with a configured scope MUST send it on every one of these calls, and
MUST NOT admit a charge on a verification the authority has since refused. The
authority MUST refuse, uncharged and naming the refusal `charge_mismatch`, a
`consume` or a batched consume item whose amount differs from the request
charge pinned on the key's first grant; a key of a domain that meters nothing
whose first grant pins none MUST be charged the amount sent. The authority MUST answer a consume whose
idempotency key is already recorded for its key as a duplicate, charging
nothing, when its amount is the amount recorded under it or its key's first
grant pins none, after refusing an unknown or out-of-scope key and before judging the
key's status. It MUST apply the `charge_mismatch` refusal after the refusals
of the key itself — unknown, out of scope, or revoked — and before weighing
the balance, to a repeat at another amount under a recorded idempotency key
as to any other consume, and the refusal MUST carry the key's balance. On a key
of a domain whose authority composes a usage contribution, the authority MUST
refuse a `consume` and each batched consume item, uncharged and naming the
refusal `metered_key`, after refusing an unknown or out-of-scope key and before
anything else, so a metered key is debited by settle alone.

#### Scenario: A key is topped up from another listing

- **WHEN** a buyer who holds a key issued for one listing purchases onto that
  key from a listing with a different service or resource
- **THEN** issuance is refused naming the key's scope, no grant is recorded,
  and the key's balance is unchanged

#### Scenario: A key is presented at another offering's gateway

- **WHEN** a funded key issued for one service and resource is presented to a
  meter for a route naming another, under the same authority
- **THEN** the authority refuses the verification by scope, the meter answers
  `403`, the model server receives nothing, and the key's balance is
  unchanged

#### Scenario: A pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a key whose first grant
  pins a request charge of one
- **THEN** the authority answers `409 charge_mismatch` carrying the key's
  balance, which is unchanged

#### Scenario: A revoked pinned key is charged another amount

- **WHEN** a trusted caller consumes two credits from a revoked key whose
  first grant pins a request charge of one
- **THEN** the authority refuses it as revoked, not as a mismatch

#### Scenario: A request is repeated at another amount

- **WHEN** a trusted caller repeats an applied consume under the same
  idempotency key at an amount other than the key's pinned charge
- **THEN** the authority refuses it as `charge_mismatch`, not as a duplicate

#### Scenario: A pinned key's consume is retried after its key was revoked

- **WHEN** a consume at a key's pinned charge applies, its acknowledgement is
  lost, the key is then revoked, and the consume's exact retry arrives
- **THEN** the authority answers it as a duplicate, charging nothing, rather
  than refusing it as revoked

#### Scenario: A batch carries one mismatched item

- **WHEN** a batched consume carries an item whose amount differs from its
  key's pinned charge among items that match theirs
- **THEN** that item's outcome is the refusal `charge_mismatch` in its place,
  and every other item is applied

#### Scenario: An unpinned key is charged the amount sent

- **WHEN** a trusted caller consumes any amount within its balance from a key
  of a domain that meters nothing whose first grant pins no charge
- **THEN** the amount sent is debited

#### Scenario: A batch carries an item on a metered key

- **WHEN** a batched consume reaches an authority composing a usage
  contribution, each item naming a known key in its scope
- **THEN** each item's outcome is the refusal `metered_key`, and no key's
  allowance changes

### Requirement: A buyer reads its own keys through its storefront

Every api-family storefront MUST serve `GET /api/v1/keys`, under the operation
`buyer_keys_list`, to any principal whose signature verifies, as the buyer
role, running an exact retry again, and MUST answer it with the authority's
owner read for the signer's canonical principal, unchanged but for a `ledger`
it adds to each key of a domain that meters usage: the key's purchased amount,
the amount charged — the sum of the amounts the authority reported it debited —
and the amount remaining, what the purchases leave after the charges and never
below zero, from the storefront's commercial ledger, each an integer in the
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
- **THEN** the key reports a `ledger` of 2,000,000 purchased, 762 charged and
  1,999,238 remaining, beside the authority's `balance`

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
one — its purchased, charged and remaining amounts — beside the balance, and
with `--json` emit each storefront's answer, each naming the buyer principal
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
  charged and remaining amounts, and the second with its balance alone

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
request identity and the caller's expected service and resource. A request
identity MUST be a safe opaque reference — a letter or digit, then up to 254
letters, digits, `.`, `_`, `:` or `-` — and a call naming another form MUST be
refused as unreadable, with nothing written. A reserve MUST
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
allowance and is deleted when the key is next reserved or settled. Every
amount a reserve or settle answers or the authority stores for them — the
balance, `available`, the amount held or required, the charge and the amount
debited — MUST be an integer in the uint256 domain, carried as "Quantities and
balances are exact beyond 2^53" carries a balance. A key of such a domain is
debited by settle alone, its `consume` refused as "A key is scoped to its first
grant" orders the `metered_key` refusal. An authority composing no usage
contribution MUST serve neither reserve nor settle.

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
unless one is set, and MUST NOT prune a report the storefront has not read:
the storefront's read after a position acknowledges every report up to it, and
a read by any other caller the authority admits, the operator's, acknowledges
none. An authority sells through one storefront, whose identity and its
rotation identity are the `seller` role's, so the read serves every report to
that storefront.

#### Scenario: The storefront reads reports after its position

- **WHEN** the storefront reads reports after position 41 and three requests
  have settled since
- **THEN** it receives reports 42, 43 and 44, each signed by the authority,
  in that order

#### Scenario: A report not yet read outlives its retention

- **WHEN** the storefront has read reports after position 41, and reports
  41 and 42 are both older than the configured retention when a later
  request settles
- **THEN** report 41 is pruned and report 42 is kept until the storefront
  reads past it

#### Scenario: An operator's read acknowledges nothing

- **WHEN** the storefront has read reports after position 41, the operator
  reads reports after position 44, and reports 41 to 44 are all older than
  the configured retention when a later request settles
- **THEN** report 41 is pruned and reports 42 to 44 are kept until the
  storefront reads past them

### Requirement: The gate reserves and settles metered requests

The Python bearer gate MUST offer a reserve, taking a verified key, a request
identity and a usage bound, and a settle, taking the request identity and the
measured usage, each passing the bound or the usage to the authority as opaque
JSON. A reserve the authority refuses `insufficient_credits` MUST yield the
gate's `402` carrying the refusal's `balance`, `available` and `required`
beside the purchase pointer. A settle the authority does not answer MUST be
retried a bounded number of times under the same request identity; an answer
that the repeated request is still in progress, or ended with no recorded
outcome, answers nothing of the settle. The family MUST NOT provide a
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

#### Scenario: A repeated settle is answered as still in progress

- **WHEN** the authority answers a repeated settle that the request's first
  attempt is still in progress
- **THEN** the gate sends the settle again, within its bound, rather than
  taking the answer as a refusal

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
charge nothing. The instant a report states it was recorded MUST NOT decide
whether it is accepted. A position missing from the run the storefront
reads MUST be recorded as a gap, naming it. An authority that cannot be read
MUST leave the ledger and its position as they were. The ledger MUST keep
every entry. An operator's adjustment of a key's balance is no purchase, and the
ledger MUST NOT record it: a key charged more than it was sold has nothing
remaining.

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

#### Scenario: The authority's clock is ahead of the storefront's

- **WHEN** the storefront reads a verified report recorded two minutes ahead of
  its own clock
- **THEN** its ledger charges what the report says was debited

#### Scenario: A report is read twice

- **WHEN** the storefront reads again a report it has recorded
- **THEN** the ledger records nothing more

#### Scenario: A key is charged past its purchases

- **WHEN** an operator raises the balance of a key sold 10 credits, and requests
  on it are charged 14
- **THEN** its ledger states 10 purchased, 14 charged and nothing remaining

## REMOVED Requirements

### Requirement: A gateway in front of a model server is one family library

**Reason**: The gateway is removed; an inference meter forwards through its
own code and admits through the gate's reserve and settle.

**Migration**: "The gate reserves and settles metered requests"; `inference`'s
"The metering service admits a request against its grant before the model
server".
