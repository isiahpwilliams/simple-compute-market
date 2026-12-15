# Design — settle inference through Arkhai payments

## Context

An inference purchase can be paid only in tokens through Alkahest. The inference
storefront's stage table composes the Alkahest stage alone
(`domains/inference/storefront/src/inference_storefront/container.py`,
`SELLER_STAGES`), and its startup check refuses any `[settlement].priority`
mechanism that table does not compose (`startup_refusal.py`,
`mechanism_configuration_problems`). Its settlement composition passes no dispute
policy (`settlement_composition.py`), so it could not publish the `adjudication`
term an `arkhai.payments.v1` option carries. The inference buyer composes only
`VerifyingAlkahestStage` (`domains/inference/buyer/src/arkhai_inference_buyer/cli.py`).

The family already sells through Arkhai payments: API credits composes the
family's `ArkhaiPaymentsSellerStage`
(`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/stage.py`)
beside Alkahest, with a registry dispute policy and the mediation interface
(`domains/apicredits/storefront/src/apicredits_storefront/settlement_composition.py`),
and its buyer composes `PaymentBuyerStage`
(`domains/api/buying-arkhai-payments/src/arkhai_api_buying_arkhai_payments/stage.py`).
A purchase is one `once` part whose hold is `{afterStop: dispute_window}`
(`kit/arkhai-payments/src/market_arkhai_payments/mandates.py`,
`derive_part_terms`), so earnings are already held through the option's dispute
window wherever the stage is composed.

No api-family role reads a payment reversal. The payment stage's reconciliation
advances unsettled deals only (`service.py`, `reconcile_once`); the seller's own
refund after issuance keeps the credits ("Credits issued before a refund are
recorded beside it", `service.py`); and the `api-credits` and `deal-lifecycle`
companions both state that the consequences of reversing already-issued credits
are unspecified. The authority keeps one balance per key; a consumption row names
only its key, and a grant row records a purchase's or an adjustment's quantity
(`domains/api/authority/src/arkhai_api_authority/migrations.py`), so no spending is
attributed to a purchase. `adjust` is not idempotent (`keys_service.py`). No api-family
role composes a case-filing path.

The kit already projects what a reversal needs: `PaymentAdapter.read()`
(`kit/arkhai-payments/src/market_arkhai_payments/adapter.py`) verifies a
transaction's signed snapshot and yields its `reverse` events, with their amount,
actor and record reference, and each part's payout. `MediationAdapter`
(`kit/arkhai-mediation/src/market_arkhai_mediation/adapter.py`) files a `dispute`
command with a claim, a requested outcome and evidence items.

The maintainers' design review of the inference fork (2026-11-11) asks for Stripe
through `arkhai.payments`, sold as once-only credit purchases, and leaves periodic
billing until the payments service has a contract for it. The owner decided the
reversal rule (decision 7 of their handoff): for a reversed payment, earnings are
held through the dispute window under `arkhai.payments.v1`; the ruling sets the
money; the storefront cancels that purchase's unused allowance, which needs
first-in-first-out attribution across top-ups and an idempotent cancellation, and
applies to API credits too.

Four changes run beside this one, and this design is written against their designs
as recorded:

- `price-api-family-options-in-shared-envelope` puts usage rates in each option's
  `price.usage` (its D1), in base units of the option's asset with fractions
  admitted (D2), retires the one-asset rule (D5), makes inference publish
  settlement options only (D6), pins the selected option's price on a grant (D14),
  carries quantities and balances as exact uint256 values (D3, D8–D10), and leaves
  settling a USD price for inference to this change (D17).
- `meter-inference-usage` adds reserve and settle at the authority (its D3),
  authority-signed usage reports carrying `debited` that the storefront reads by
  position (D7), the storefront's commercial ledger (D8) and its figures in the
  key read (D9), and the grant as an allowance equal to the purchase, usage beyond
  it the provider's loss (D17). Its D7 leaves the buyer with no copy of a report,
  an unowned row whose trigger is the first dispute over a metered charge.
- `report-api-family-balances-to-buyers` (archived on its branch) adds the
  storefront's owner key read relaying the authority, and the buyer `keys` command.
- `deliver-api-family-keys-without-storing` makes only an owner's read re-deliver a
  secret, never the payment reconciler (its D2), and appends a migration to
  `selling`'s chain.

`chart-api-family-domains` charts the family's storefront with its payments section,
secrets and `check-payments` Helm test; the inference alias is
`chart-inference-domain`'s.

The release this change is measured against is `marketplace-v0.4.0`. It carries
API credits' authority, storefront, buyer and middleware, and nothing of
inference: inference is owed no compatibility; API credits' persisted state and
wire are.

## Decisions

Every decision below was settled by the owner, answered by the orchestrating
session under the owner's standing delegation, each as recommended and each
conforming to `docs/development/ARCHITECTURE.md` and the maintainers' review. D2
states the owner's decision 7 as it applies here. The triage of design review 03
amended D1–D5, D9, D10 and D13, each as that triage recommended, on the
orchestrating session's dispositions under the same delegation; its reading of
decision 7 in D2 waits for the owner's review, D2's revisit trigger.

### D1 — The payment stage's reconciliation reads each purchase's reversals

The family payment stage's reconciliation loop (`payment_reconciliation`) also
reads every payment purchase with verified settlement evidence through the kit's
stateless `PaymentAdapter.read()`, which verifies the transaction's signed snapshot
and yields its `reverse` events and each part's payout. A purchase stops being read
once every part has paid out with no open extension — no `reverse` can then be
recorded — or once its reversal is handled (D5). Its candidates stay open for a
whole hold, so the pass does not inherit the oldest-first order of today's
unsettled-deal query (`settlement_store.py`, `unsettled_negotiations`): it reads
the open purchases least recently read first, under the reconciliation's existing
limit, recording when each was last read beside its evidence, so every open
purchase is read within ⌈open ÷ limit⌉ passes (03 F7). Each purchase is read in
its own error handler, so one failed read skips no other purchase. It re-delivers
no secret (`deliver-api-family-keys-without-storing`, D2).

The pass runs after the loop settles its unsettled deals, so a settle also reads the
purchase's record just before a delivery that has not started, and a whole reversal
read there blocks issuance as D2 says. A record that cannot be read then holds no
delivery up: the stored receipt proves the payment, as it does for recovery while
the payments service is unreachable, and the next pass cancels what was issued. An
option that advertises an Agreement deposit still waits for the payments service,
since the deposit precedes any delivery.

Rejected:

- **Composing `kit/deal-servicing`'s watch.** It brings the durable per-record
  cursor, end service and respondent machinery of a compute deal, for one event
  kind on a once-only part.
- **A notification from the payments service.** No published payments contract
  carries one.
- **An operator command alone.** A person would have to notice each ruling, and
  the owner's rule is that the storefront cancels.

Conforms: the payments service stays the authority for money and SCM verifies its
signed records (`ARCHITECTURE.md`, "Authority boundaries"); nothing bills by the
period.

### D2 — A whole reversal cancels the purchase's unused allowance, once

The owner's decision, as it applies to the api family: once a purchase's part is
wholly reversed — its recorded `reversed` equals its `gross`, whether by a
ruling's reverse, the seller's own refund, or several reverses that together
reverse it all — that purchase's whole unused allowance is cancelled, once. A
partial reverse is the ruling setting the money, and leaves the allowance intact,
as a compute deal's partial reverse is a discount that leaves the term running
(`deal-lifecycle`, "An outcome is a list of per-part effects"); cancelling the
whole remainder after a partial ruling would apply a remedy no authority ruled
(03 F1). The seller's own refund reverses every still-held part
(`kit/arkhai-payments/src/market_arkhai_payments/client.py`, `reverse`), so only
a ruling is ever partial. The ruling sets the money; the storefront acts on the
allowance only, and never computes or applies a financial remedy.

This reads decision 7 ("the ruling sets the money; the storefront cancels that
purchase's unused allowance") as applying to a reversal of the purchase. The
reading is the orchestrating session's, under the owner's standing delegation, made
because it interprets the owner's own decision. Revisit trigger: the owner's review
of this reading (03 F1). Should the owner read decision 7 otherwise, D2 changes with
it, and so do the api-family delta's requirement "A wholly reversed payment cancels
its purchase's unused allowance" and its partial-ruling scenarios, and the tasks
that implement them.

A whole reversal observed before the purchase's issuance starts is recorded through
the same serialized write as refund intent, so exactly one of delivery start
(`claim_credit_delivery_start`) and the reversal wins (03 F6): a reversal that
wins blocks issuance, and nothing is cancelled because nothing was granted; one
read after delivery start won is acted on as D5 says once the issuance's outcome
is known.

This changes released API credits: a seller's refund after issuance no longer
leaves the credits standing. D5 keeps the change from reaching refunds recorded
before the upgrade.

The api family reads no dispute record. A ruling reaches a purchase through the
reverse it applies at the payment authority; a ruling's delivery end has nothing
further to end, since the cancellation already removes what the purchase funds.

### D3 — First-in-first-out attribution is derived at the authority

The authority derives each purchase's unused allowance when the purchase is
cancelled, under its existing lock, and stores no attribution of individual debits.

A key's lots are its grants of positive quantity — purchases and positive
adjustments — in grant order, less any lot already cancelled. Every debit lowers
the key's balance *B*: a consume, a batched consume, the meter's settle, and a
negative adjustment. A live meter hold is spending in flight: the meter's settle
debits at most the hold plus the free allowance (`meter-inference-usage`, D3), so
held credit is counted as spent, from the oldest lots first, and the derivation
reads the key's free allowance *F* = *B* − *H*, its balance less its live holds *H*
(03 F2). Spending drains the oldest lots first, so what remains belongs to the
newest, and the unused allowance of lot *i* is

```text
unused(i) = clamp(F − Σ quantity(j) over uncancelled lots j after i, 0, quantity(i))
```

A key bought with 1000 credits (lot A) and topped up with 500 (lot B), having spent
1200 with nothing held, holds B = F = 300: A's unused allowance is clamp(300 − 500)
= 0, and B's is clamp(300 − 0) = 300. Cancelling B removes 300; cancelling A
removes nothing. Had it spent 900 with 100 held, B = 600 and F = 500: A's unused
allowance is clamp(500 − 500) = 0, so cancelling A takes nothing, the settle
debits the in-flight request from its hold, and B keeps its 500. Counting the hold
as unused would have cancelled 100 of A and left the settle to take it from B.

The cancelled figure is at most *F* less the later lots, so the balance never falls
below the live holds, and a cancellation never touches held credit.

Cancelling a lot leaves the rule first-in-first-out: a lot partly spent has every
older lot fully spent and every newer lot whole, so removing a lot's unused
allowance and excluding it leaves every newer lot whole and every older lot's
figure unchanged (03 F10).

Rejected:

- **A remaining amount stored per grant, decremented on each debit.** It changes
  every debit path, the meter's settle included, and backfills a released table.
- **Attribution in the storefront's ledger.** The storefront sees neither live
  holds nor the order of a top-up against a settle (`meter-inference-usage`, D7),
  and API credits runs no ledger.

Conforms: the authority owns keys, balances and grants (`ARCHITECTURE.md`,
"Authority boundaries").

### D4 — The authority cancels a grant's unused allowance by its fulfillment identity

A new `seller`-role route at the authority cancels one grant's unused allowance,
keyed by the grant's fulfillment identity:

```json
POST /api/v1/grants/f_9c2e4a7b/cancel
{"reason": "payment_reversed", "reference": "3f1c…:events:7"}
```

```json
{"key_id": "inf_7Qx2mL", "fulfillment_id": "f_9c2e4a7b", "cancelled": 300, "balance": 0}
```

The authority computes the figure by D3, lowers the key's balance by it, and
records the cancellation in a `grant_cancellations` table appended to its chain,
one row per grant, in one transaction. A repeat answers the recorded cancellation
and changes nothing, so a grant is cancelled at most once whatever its caller
retries; an unknown grant is refused, and the storefront resolves that answer by
D5. The key keeps its status, so a later top-up funds it as before. The lowered
balance still covers every live hold (D3), so the meter settles each in-flight
request from its hold as before (`meter-inference-usage`, D3); a charge beyond
the hold and the free allowance remains the provider's loss only as it was before
the cancellation (its D17) (03 F2).

The cancellation leaves the quota the grant committed committed: it is not the
owning operation's release that makes capacity sellable again (`api-credits`,
"Finite quota commitment"), and a seller restores capacity by the explicit
increase it uses today. Releasing a cancelled grant's capacity is unowned work in
`openspec/changes/README.md` (03 F8). Amounts take the pricing change's forms: a
JSON integer within 2^53 − 1 and decimal text beyond it (its D9), stored as its D10
stores a balance.

Rejected:

- **`adjust`.** It is not idempotent, and its caller would have to know the
  first-in-first-out figure, which only the authority can derive.
- **Revoking the key.** It cancels every other purchase's allowance on the key,
  where the rule cancels only the reversed purchase's.

Conforms: the api-family authority row of `ARCHITECTURE.md`, "Authority
boundaries".

### D5 — The storefront records each reversal it acts on

The family's `selling` chain gains a table, `<prefix>_payment_reversals`, keyed by
negotiation, recording the reverse's record reference and when it was observed,
then the outcome: `cancelled`, with the authority's signed answer and the amount it
cancelled, or `nothing_issued`. A reversal is recorded `observed` before the
cancellation is sent and completed after its answer, so a restart resends the
same idempotent cancellation (D4) and never a second one.

The outcome follows the purchase's issuance progress (03 F6). A reversal that won
the serialized write against delivery start (D2) is `nothing_issued`. While issuance is `provisioning`, the authority's refusal of an
unknown grant leaves the row `observed`, and the next pass sends the cancellation
again; once issuance has failed, that refusal resolves the row `nothing_issued`,
and once it has fulfilled, the cancellation is answered.

As a reversal resolves, the stage reports it in the storefront's stage event log,
`reversal_cancelled` with the amount or `reversal_nothing_issued`, naming the
negotiation, so a seller asked why a key stopped working reads the answer at its
administrator's event read, with no route of its own (09 F5). That log is best
effort: a report can be lost at a stop, or repeated by a refund and a pass that
overlap, and the reversal's row is the record.

The migration records every purchase whose evidence is already `refunded` or
`refunding` as handled — a `refunding` refund completes under the earlier rule —
so an upgrade cancels nothing a seller deliberately refunded under it; a ruling's
reversal the storefront never saw is acted on at its first read.

Both this table and the authority's `grant_cancellations` are additive migrations
to released chains, read against `marketplace-v0.4.0`.

Conforms: each party keeps the records that protect it (`adversarial-design.md`).

### D6 — The commercial ledger shows the cancellation

The commercial ledger `meter-inference-usage` adds (its D8) records each
cancellation the storefront made, at the figure the authority answered, and the
key read's `ledger` (its D9) states it:

```json
"ledger": {"purchased": "2000000", "charged": "1700000", "cancelled": "300000", "remaining": "0"}
```

`remaining` is `purchased − charged − cancelled`, so it agrees with the authority's
`balance` once every report is read, as meter D9 states for charges. An API-credits
key carries no ledger, and its balance already reflects the cancellation.

Consequence of meter D8 and D13: a commercial ledger that records what the
authority did, never a payment ledger.

### D7 — The inference storefront composes the payment stage

Convention: API credits' composition. The inference container adds a
`payments_stage()` beside its Alkahest stage, its settlement composition passes a
`RegistryDisputePolicy` with the mediation interface, its CLI gains
`check-payments`, and its configuration gains `[Settlement.arkhai_payments]` and
`payment_reconciliation_interval`. The startup check is unchanged: it refuses any
priority mechanism the stage table does not compose, which now admits
`arkhai.payments.v1` and still refuses every other, such as `contact`. The
requirement "Alkahest is the only inference settlement mechanism" is replaced by
one naming both mechanisms.

### D8 — The inference buyer composes a verifying payment stage

Consequence of the inference requirement that the buyer carry a verification seam
for a later proof: a `VerifyingPaymentsStage` runs the purchase-time attestation
hook before selection and proposal, as `VerifyingAlkahestStage` does, over
`PaymentBuyerStage` with `payer_section="inference"` and the mediation interface.
The buyer's configuration gains `[inference].payer_account`.

### D9 — An api-family payment option is a once-only purchase

Consequence of the pricing change's D1, D2, D5 and D6 and of the maintainers'
review. An inference payment option is compiled from a settlement clause carrying
its usage rates in base units of its asset, with the one purchase rate of one base
unit per credit (provisional; planning places it):

```toml
{ mechanism = "arkhai.payments.v1", asset = "USD/6", rate = "1", per = "credit",
  usage = [{ per = "million_prompt_tokens", value = "75000" }, { per = "million_completion_tokens", value = "300000" }],
  mechanism_input = { payee_account = "00000000-0000-4000-8000-0000000000b2", asset = "USD/6", window = "P7D", dispute_window_seconds = 1296000 } }
```

The family's payment-clause check (`validate_payment_publication_clause`) also
refuses, at configuration validation and naming the term, a clause carrying the
top-level `recurring` preset, or `period`, `reserve_ahead_seconds` or
`setup_amount` in its `mechanism_input`, for both api-family domains (03 F3).
Such a clause cannot publish today: the kit refuses `period` and `setup_amount` in
`mechanism_input` at publication (`settlement_config.py`, "recurring payment
publication requires the injected preset helper"), and a `recurring` clause, the
form a seller would write for periodic billing, is refused only as a publication
diagnosis when no preset helper is composed (`rate_publication.py`). The check
turns both late refusals into one at startup; periodic billing waits for the
payments service.

### D10 — A buyer files a case with the seller's signed usage reports

The family's `buying-arkhai-payments` gains a buyer command, `dispute
<negotiation>`, that files a case at the Agreement's dispute authority through
`MediationAdapter`'s `dispute` command: a free claim and a requested outcome, for
example

```json
{"effects": [{"kind": "reverse", "part": 0, "amount": "300"}]}
```

with the evidence the buyer holds — the exact Agreement, the payment receipt, the
delivery — and the key's authority-signed usage reports. A buyer's case has no
mechanical ruling, so an operator rules it by hand, the minimum the period-billing
goal set.

The filing's seam (03 F5). The buyer builds its `MediationClient` for the
Agreement's dispute authority from the same `[disputes]` buyer credential its
selection already resolves (`domains/api/buying/src/arkhai_api_buying/disputes.py`,
as a compute buyer builds its client in its lifecycle module), and binds the case
with a `DisputeBinding` from the Agreement. It keeps the filing's operation key
(`OperationKeys`) and the returned case reference in its run store, so a retried
`dispute` refiles the same operation and files one case. Evidence items reach the
dispute authority byte for byte and stay in its record
(`kit/arkhai-mediation/src/market_arkhai_mediation/adapter.py`, `_check_items`),
so the delivery item is the purchase's public delivery result, never the private
result that carries the key's bearer secret, which the family keeps private.

The buyer's reports (03 F4). A storefront serves a key's owner a new read,
`GET /api/v1/keys/{key_id}/usage-reports?after=&limit=`, authenticated as
`report-api-family-balances-to-buyers`' key read is and refused with its codes. It
relays, by position, the exact report bytes the storefront's ledger keeps beside
each entry (`meter-inference-usage`, D7 and D8), the reports the storefront refused
and the positions it found pruned or missing, each marked as such, and names the
authority's principal the buyer verifies the bytes against. The buyer does not wait
for a dispute to read them: each `keys` read syncs the key's reports after the last
position it kept, verifies them against the principal, and keeps them in its run
store, so a later refusal to relay costs it only reports not yet read. A purchase
has one case and the buyer no command that adds to it, so `dispute` syncs the key
once more before a new filing, within a bounded time, and files whatever the
storefront answers: a seller that gives nothing costs the case only the reports not
yet kept, and the command says so and states how many it carries. A page holding a
value that no case could state is not kept, so it cannot stop a later filing (21 F1). The buyer
is told which positions a sync found refused or missing, since a missing run's end is
the storefront's word and the next sync starts after it (21 F3). A filing carries every
report kept for the key; bounding it is unowned work in `openspec/changes/README.md`,
as the mediation contract states no limit (21 F2). Its protection is then its own act at the
dispute authority with the evidence it kept (`adversarial-design.md`, "No party's
protection depends on its counterparty"). This closes the meter's unowned row on
the buyer's record of a report, which asks for exactly the signed reports, the
refused ones included, beside the authority's principal. An API-credits key has no
reports, and its case carries the rest.

Rejected:

- **Exporting the evidence for filing elsewhere.** The reports would never reach
  the buyer.
- **The seller appending its reports as respondent.** It needs respondent
  discovery, which no api-family storefront composes.
- **Deferring disputes.** The proposal places manual disputes in this change.

Conforms: the buyer's protection is its own action at an authority and the
evidence and case it retains (`ARCHITECTURE.md`, "Post-commitment counterparts").

### D11 — Implementation waits for the pricing and metering changes

`price-api-family-options-in-shared-envelope` and `meter-inference-usage` are
dependencies gating implementation. The meter creates the signed reports D10
relays, the ledger D6 amends, and the settle debit D3 covers; the pricing change
gives the usage rates, the options-only listing, the pinned price and the exact
amount forms. `report-api-family-balances-to-buyers` arrives with the meter, which
depends on it. Rejected: no metering dependency, which lands sooner but designs for
two consumption models and redoes the evidence and the ledger once the meter lands.

### D12 — Capabilities and documentation

Convention: the pricing change's D15. The deltas are `inference`, `api-family` and
`deal-lifecycle`. `api-credits` takes no requirement change: its reversal rule is
the family's. Its companion's "Consequences of reversing already-issued credits are
unspecified", and `deal-lifecycle`'s current limit saying the same, are replaced,
as is the companion's sentence that API-credit roles compose no buyer case-filing
path (03 F9). The cross-capability rule — a whole reversal cancels the purchase's
unused allowance, a partial reverse leaves it, and the ruling sets the money — is
described in `docs/development/ARCHITECTURE.md`,
"Settlement servicing"; the inference stack's payments configuration in
`docs/development/DEPLOYMENT_AND_CONFIG.md`.

### D13 — Compatibility

Read against `marketplace-v0.4.0`. Inference is owed nothing. API credits gains
two additive migrations (D4, D5), one additive route (D4), and the refund change of
D2, which D5 keeps from reaching earlier refunds. Its buyer gains the family's
`dispute` command and the run-store records D10 keeps for it (the filing's
operation key and case reference; an API-credits key has no reports to sync). Its
middleware, its wire and the state it stored at the release are unchanged (03 F9).

### D14 — Lanes and test levels

Convention: the API-credits lane's `e2e_credits_payment_deal`. Provisional for
planning and review:

- The inference lane gains its payment storefront's `check-payments` and a scenario
  that buys in `USD/6`, uses the key, tops it up, files a case, has the mediation
  double's operator ruling reverse the first purchase wholly, and reads that only
  that purchase's unused allowance is cancelled.
- The API-credits payment scenario adds that a refund after issuance cancels the
  unused credits.
- First-in-first-out attribution, live holds and the cancellation's idempotency
  are proven at integration level against the authority's database; the reversal
  pass — partial and whole reverses, a reverse racing issuance, and paging past the
  limit — against a payments double at integration level; the buyer's report sync
  and one-case `dispute` against the mediation double at integration level; the
  migrations by migration-chain tests from the released schemas' fixtures.

### D15 — Implementation cadence

Two rounds, one session each, each reviewed before the next:

1. **The reversal rule across the family** (D1–D5, D9's clause check, D13): the
   authority's attribution, cancellation route and migration; the payment stage's
   reversal pass, its record and migration, and the refund's cancellation; the
   `deal-lifecycle` delta; API credits proven.
2. **Inference** (D6–D8, D10, D14): the storefront's and buyer's payment
   composition and configuration, the verifying stage, the ledger's `cancelled`,
   the buyer's `dispute` command and the usage-report relay, the inference lane,
   and the permanent documents.

## Implementation findings

What implementation and its reviews settled beyond the decisions above, kept for its
reasons.

- **D4, the answer.** The typed client returns the cancellation beside the authority's
  signed answer, its signed values and exact body, which the storefront keeps as the
  evidence D5 names. A repeat answers the same `cancelled` beside the balance as it is
  then, so only `cancelled` is the record's. Each service binds the family's declared
  routes itself, so both authority services bind the cancel route.
- **D5, when a reversal is handled.** The evidence gained `reversals_open` beside the
  last-read time: a purchase that paid out needs a durable mark to stop being read, and
  the migration uses the same mark for a purchase refunded earlier, so the reversal table
  holds only reversals somebody observed. A reversal that blocked delivery also leaves
  the unsettled deals, or each pass would settle the deal again for nothing.
- **D5, a failed issuance.** The storefront first resolved a failed issuance's reversal
  itself. A failure can leave a grant standing, so the authority is asked, and its refusal
  of an unknown grant resolves the row. A purchase refunded while its issuance's outcome
  is unknown stays `provisioning`, so its reversal stays `observed` and is asked about at
  each pass; where no grant ever commits that has no end, an unowned row in the index.
- **D1, the read before a delivery.** The pass runs after the unsettled deals are
  settled, so alone it would see a reverse that precedes an issuance only after that
  issuance. A reversal that arrives during an issuance waits for the next pass, as a
  ruling's does (09 F4, declined). The call to the authority sits in `selling`, since of
  the selling distributions only it may depend on the family's client.
- **D6, no second copy.** The ledger reads a purchase's cancellation from the reversal
  record, joined through the key's deliveries, as it reads the purchases, so it gained
  no column and no migration.
- **D9, where startup refuses.** The clause check ran only as a listing was derived, so
  extending it alone would have stopped no startup. `refuse_periodic_terms` is called by
  it and by the stage's `validate_configuration`, over every clause the configuration
  states. Startup judges nothing else of a clause.
- **D7, the asset and the example.** The payments service admits `USD/6` and refuses any
  other asset, and the lane double mirrors it, so the lane, the example and D9's clause
  are in `USD/6`; no reason was recorded for the `USD/2` first planned. The full local
  stack runs no payments service, and a clause whose mechanism is disabled refuses its
  whole offer, so that stack's example clause is a comment.
- **D10, the filing's port.** `make check-architecture` refuses the mediation kit in
  `buying-arkhai-payments`, whose scope is the family and its mechanism, so the command
  takes a filer by dispute interface and each buyer passes one. The two buyers' adapters
  were the same, and became `open_mediation` in `kit/arkhai-mediation` (21 F5).
- **D10, what the case states.** No run keeps the receipt, so it is read from the payments
  authority as the case is first filed. A last evidence item states every position kept,
  so refused, missing and unverified reports reach the operator. A case the authority's
  record holds is adopted only when every recorded filing made this claim, since any of
  them may have opened it, and its count of reports is then not stated.
- **D10, the relay's marks.** A refused report that names no readable key is relayed
  without its bytes, since it may be another buyer's, and a key the signer does not own is
  refused as one that does not exist. A report left out between two sent ones is not
  seen: positions count every key's reports, so a gap says nothing. A sync goes on after
  a missing run, since the storefront's ledger never reads an earlier position again
  (21 F3).
- **D14, the loops held.** Both payment scenarios hold their storefront's loops. The
  reconciliation's timer also cancels, so the API-credits scenario could not otherwise
  attribute the zero balance to the refund request, nor the inference one read the ruling
  and the cancellation apart.

## Notes for planning

- **Before implementation.** This branch starts from
  `feat/compose-inference-domain-stack` without its dependencies' code. Before
  implementation starts, the orchestrating session brings the pricing
  (`price-api-family-options-in-shared-envelope`), report
  (`report-api-family-balances-to-buyers`) and meter (`meter-inference-usage`)
  branches into this one, or the landing branch once they have merged there. The
  deltas under `specs/` are then rebased onto the specifications as those changes
  leave them: the ledger and key-read requirements the meter adds, and the inference
  requirements the pricing change modifies.
- The tests pinning the Alkahest-only rule change with D7 and D8:
  `domains/inference/storefront/tests/integration/test_startup_refusal.py`,
  `domains/inference/storefront/tests/unit/test_import_boundaries.py`,
  `domains/inference/storefront/tests/unit/test_settlement_composition.py`,
  `domains/inference/buyer/tests/test_settlement_composition.py` and
  `domains/inference/buyer/tests/test_packaging.py`.
- `compose.payments-double.yml`'s header says the inference lane has no payment
  storefront; the inference lane already layers both doubles, and gains the
  `check-payments` step and the payment scenario (D14).
- Anything that cannot run on macOS may be waived, on the owner's word.

## Open Questions

None. The owner's review of D2's reading of decision 7 (03 F1) is D2's revisit
trigger, recorded there at planning: the plan implements D2, and a task may not
answer an open question (`arkhai-change-workflow`'s guidance, "Open questions and
prescribed tasks").

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1, reading each purchase's reversals, and the read before a delivery starts | `openspec/specs/api-family/spec.md`, "A wholly reversed payment cancels its purchase's unused allowance"; `openspec/specs/api-family/architecture.md#reversals-of-a-payment-purchase`; `openspec/specs/deal-lifecycle/spec.md`, "Lifecycle servicing is composed by the compute domains" |
| D2, a whole reversal cancels the unused allowance and a partial one leaves it | The same api-family requirement and section; `docs/development/ARCHITECTURE.md#settlement-servicing`; `docs/operator-handbook.md#a-reversed-api-family-purchase`; `openspec/specs/api-credits/architecture.md#payment-composition-and-recovery`; `openspec/specs/deal-lifecycle/architecture.md#current-limits` |
| D3, first-in-first-out attribution | `openspec/specs/api-family/spec.md`, "The authority attributes spending first-in-first-out and cancels a grant's unused allowance once" and "A key's grant is a spending allowance enforced at admission"; `openspec/specs/api-family/architecture.md#conceptual-model` |
| D4, the cancellation route, once per grant, its quota staying committed | The first of those requirements; `openspec/specs/api-family/architecture.md#conceptual-model` and `#current-limits`; `docs/operator-handbook.md#a-reversed-api-family-purchase` |
| D5, the reversal record, its migration and its stage events | `openspec/specs/api-family/spec.md`, "A wholly reversed payment cancels its purchase's unused allowance"; `openspec/specs/api-family/architecture.md#reversals-of-a-payment-purchase`; `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup" |
| D6, the ledger's `cancelled` | `openspec/specs/api-family/spec.md`, "The commercial ledger states what the authority cancelled", "A buyer reads its own keys through its storefront" and "The buying library reports a principal's keys"; `openspec/specs/api-family/architecture.md#a-buyers-key-reads` |
| D7, the inference storefront's payment composition | `openspec/specs/inference/spec.md`, "Inference settles through Alkahest and Arkhai payments"; `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`; `openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover` and `#dispute-authority-preferences`; `openspec/specs/storefront-publication/configuration.md#the-acceptance-hold` and `openspec/specs/storefront-publication/architecture.md#arkhai-payment-options`; `openspec/specs/market-composition/architecture.md#agreement-based-payment-composition`; `docs/development/ARCHITECTURE.md#capacity-reservation`; `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition" |
| D8, the verifying payment stage and the payer setting | `openspec/specs/inference/spec.md`, "The inference buyer verifies a listing before paying by either mechanism"; `openspec/specs/inference/architecture.md#role-composition-over-the-family-kit`; `openspec/specs/settlement-configuration/spec.md`, "Payment accounts come from domain input and the accepted option", and its `architecture.md#registration-and-ownership` and `configuration.md` |
| D9, a once-only purchase | `openspec/specs/api-family/spec.md`, "An api-family payment option is a once-only purchase"; `openspec/specs/api-family/architecture.md#a-payment-purchase-is-once-only` |
| D10, the usage-report read, the buyer's copy and `dispute` | `openspec/specs/api-family/spec.md`, "A buyer files a case about a payment purchase with its usage reports"; `openspec/specs/api-family/architecture.md#a-buyers-key-reads`, `#the-buyers-case-about-a-payment-purchase` and `#current-limits`; `docs/buyer-quickstart.md#7-on-demand-and-spot` |
| D11, what implementation waited for | None: sequencing, held by this change |
| D12, the capabilities changed and where the rule is described | The destinations of D2; the decision itself is this change's |
| D13, compatibility with the latest release | None: a reading of this change against that release; its migrations are D4's and D5's |
| D14, lanes and test levels | `docs/development/TESTING.md`, "4. System Integration Tests (End-to-End)"; `openspec/specs/test-compatibility/spec.md`, "The in-lane payments double mirrors the service and proves its engine's surface"; `openspec/specs/test-compatibility/architecture.md#the-in-lane-payments-double` and `#current-limits` |
| D15, the implementation cadence | None: sequencing, held by this change |
| The roadmap's account (27 F1) | `docs/development/ROADMAP.md`: Goal 10's current state, its card-payment gap row removed; Goal 8's current state and its two dispute gap rows, narrowed to the seller's half and to the compute domains; Goals 4, 5 and 6's current states, inference added; Goal 10's gap row on the inference lane, its unread balance, usage reports and ledger narrowed to the escrow scenario, since the card scenario reads all three (32 F1) |
| The change index | `openspec/changes/README.md`: this change's row; the unowned row on a buyer's record of a usage report removed. The rows on a cancelled grant's quota (03 F8), an endless `observed` reversal, and a filing's size (21 F2, 27 F2) stay unowned. The rows on a buyer's balance record and on the ledger's refused reports are narrowed by the usage-report read (32 F2); qualifying a card purchase against the hosted payments service (32 F3), and the statements outside `openspec/` and `docs/` that omit inference (32 F2), are unowned rows |

No guidance section states a decision of this change. Text no decision named, and the
change made incomplete, is corrected with them, inference added where only API credits
was named: the companions and the specifications of `openspec/specs/buyer-orchestration/`
and `openspec/specs/settlement-servicing/`, the companion of
`openspec/specs/deployment-state/` (32 F2), and the specifications of
`storefront-publication`, `settlement-configuration`, `test-compatibility` and
`deployment-state` beside them (`tasks.md`, 13.12).
