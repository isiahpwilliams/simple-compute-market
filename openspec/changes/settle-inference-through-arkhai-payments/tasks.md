# Tasks

Implementation waits for `price-api-family-options-in-shared-envelope` and
`meter-inference-usage` (D11). Before section 1's session starts, the orchestrating
session brings the pricing, report (`report-api-family-balances-to-buyers`) and meter
branches into this one, or brings in the landing branch once they have merged there
(the design's "Notes for planning", "Before implementation"). Every file and
requirement below is named as those changes leave it. In particular, the meter's
ledger is its `usage_ledger.py` in `domains/api/selling/src/arkhai_api_selling/`,
with its suite `test_usage_ledger.py` in `domains/api/selling/tests/integration/`;
the key read's model is in `domains/api/contracts/src/arkhai_api_contracts/models.py`,
and its route service is in `domains/api/selling/src/arkhai_api_selling/route_services.py`;
and the buyer's `keys` command is the report change's `keys.py` in
`domains/api/buying/src/arkhai_api_buying/`. A file a task creates is named as a
new module in the directory it goes in.

Each section ends at its verification point. Each section bumps the version of
every distribution it changes, once per change; `make check-version-bumps` holds the
bump against the landing branch
([`package-versions.md`, "Versioning policy"](../../../docs/guidance/repository/package-versions.md#versioning-policy)).
Each section runs `change-workflow run pre-commit
settle-inference-through-arkhai-payments` before its commit. The workspace lock
follows any dependency a section adds or raises (`make lock`, the repository's
after-functional-change hook). On the owner's word, evidence that cannot run on
macOS may be waived (the design's "Notes for planning").

## 1. The deltas stand on the dependencies' specifications

Delivers this change's deltas, rebased onto the specifications its dependencies leave
(D11, D12, and the design's "Notes for planning", "Before implementation"). Touches
only `openspec/changes/settle-inference-through-arkhai-payments/specs/`.

- [x] 1.1 Confirm the three dependency branches are in this branch, merged by the
      orchestrator before the session starts: `git merge-base --is-ancestor` holds
      for each branch's head. `openspec/specs/api-family/spec.md` carries the report
      change's buyer key read, the pricing change's "Quantities and balances are
      exact beyond 2^53", and the meter's commercial-ledger requirement. If any is
      missing, stop: the section cannot start.
      The three branches' heads are ancestors of `03b4b70d3`, and the specification
      carries all three: "A buyer reads its own keys through its storefront",
      "Quantities and balances are exact beyond 2^53" and "A storefront keeps a
      commercial ledger of reported usage".
- [x] 1.2 Rebase the deltas (D12). The `inference` delta's ADDED "Inference settles
      through Alkahest and Arkhai payments" and REMOVED "Alkahest is the only
      inference settlement mechanism" are checked against the inference
      requirements the pricing change modifies. The `api-family` delta's "The
      commercial ledger states what the authority cancelled" and "A buyer files a
      case about a payment purchase with its usage reports" are checked against the
      meter's ledger and key-read requirements and the report change's key read, and
      any requirement either dependency already modifies is re-copied as MODIFIED
      with this change's edits. The `deal-lifecycle` delta's MODIFIED "Lifecycle
      servicing is composed by the compute domains" is re-copied from the
      specification as it then stands. Verify with `change-workflow openspec
      validate settle-inference-through-arkhai-payments --strict`.
      Three `api-family` requirements the dependencies left state what a cancellation
      changes, and are copied as MODIFIED: "A buyer reads its own keys through its
      storefront" (the `ledger`'s `cancelled`), "The buying library reports a
      principal's keys" (the command shows it) and "A key's grant is a spending
      allowance enforced at admission" (the allowance less what was cancelled). The
      ledger requirement itself states nothing this change alters, so "The commercial
      ledger states what the authority cancelled" stays ADDED, its `remaining` bounded
      below by zero as the key read bounds it. The cancellation's amounts are stated in
      the exact forms. "A ruling reverses part of a purchase" now says no reversal is
      recorded, as D2 and task 4.1 have it; it said the reverse was recorded. The
      `inference` and `deal-lifecycle` deltas already match the specifications. The
      strict validation passes.
- [x] 1.3 Verification point: `change-workflow openspec validate
      settle-inference-through-arkhai-payments --strict` and `change-workflow run
      pre-commit settle-inference-through-arkhai-payments`. End-to-end: none; the
      section changes specifications only.
      The strict validation passes, and the pre-commit but for the `skills` check,
      which fails on this branch without the section: `.codex/skills` has no link to
      `.agents/skills/engineering-guidance-intake`.

Handoff: no task named the buyer's `keys` command showing the ledger's `cancelled`
amount (MODIFIED "The buying library reports a principal's keys"), nor the `api-family`
companion's account of the key read's `ledger` as purchased, charged and their
difference; 10.1 and 13.9 now do.

## 2. The authority cancels a grant's unused allowance, first in, first out

Delivers first-in-first-out attribution at the authority, its idempotent
cancellation route and its migration (D3, D4, D13). Implements api-family "The
authority attributes spending first-in-first-out and cancels a grant's unused
allowance once". Touches `domains/api/contracts/src/arkhai_api_contracts/`
(`routes.py`, `operations.py`, `models.py`, `refusals.py`; package
`arkhai-api-contracts`) and `domains/api/authority/src/arkhai_api_authority/`
(`keys_service.py`, `migrations.py`, `models.py`, `routes.py`, `route_services.py`,
`declarations.py`; package `arkhai-api-authority`). It also touches
`domains/api/client/src/arkhai_api_client/client.py` (package `arkhai-api-client`).

- [x] 2.1 Declare `POST /api/v1/grants/{fulfillment_id}/cancel` as plain data, with
      the `seller` role, the body `{"reason": "payment_reversed", "reference": …}`,
      the answer `{"key_id", "fulfillment_id", "cancelled", "balance"}` in the
      pricing change's amount forms (its D9), and the refusal of an unknown grant
      (D4). Verify with `domains/api/authority/tests/unit/test_route_document.py`
      and `domains/api/authority/tests/unit/test_declarations.py` (unit).
      `test_declarations.py` (unit) pins the role and the retry; the body and the answer
      are the contracts' models, whose refusals and recorded schemas the contracts'
      `test_models.py` (unit) holds against
      `domains/api/contracts/tests/fixtures/baseline/`, the recorded surface, extended
      by this one route. `test_route_document.py` is about a provider route's
      document, which this route does not touch, and is unchanged.
- [x] 2.2 Append `grant_cancellations` to the authority's chain: one row per grant,
      with its reason, its reference, the cancelled amount stored as the pricing
      change's D10 stores a balance, and the time (D4, D13). Verify with
      `domains/api/authority/tests/integration/test_migrations.py` and
      `domains/apicredits/service/tests/integration/test_migrations.py` (library
      integration, migration chain). The second runs from the service's
      `tests/fixtures/v0_3_0_floor`, through the chain as `marketplace-v0.4.0`
      released it, to the new head, with every released row unchanged.
      `20261215_001_grant_cancellations`, additive and empty. Both suites pass. The
      service's seeds a key, its grants and a consumption, compares every row of every
      released table over its released columns before and after, an integer by its
      value, since the dependencies' rebuild stores amounts as text, then cancels two
      released grants by the rule. `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", named
      the chain's end; it names this migration now, outside the plan.
- [x] 2.3 Derive and cancel in `keys_service.py`, under the key's existing lock and
      in one transaction (D3, D4):
      - the lots are the key's positive grants in grant order, less any cancelled
        lot;
      - *F* is the balance less the key's live holds;
      - `unused(i) = clamp(F − Σ quantity of uncancelled later lots, 0,
        quantity(i))`;
      - the balance is lowered by it, and the row is recorded;
      - a repeat answers the recorded row and changes nothing;
      - an unknown grant is refused;
      - the key's status and the grant's committed quota are left as they are.

      Verify with `domains/api/authority/tests/integration/test_keys_service.py`
      (library integration against the authority's database): "The newest purchase
      is cancelled", "A spent purchase is cancelled", "A purchase is cancelled while
      a request is in flight", "A cancellation leaves quota committed", "A
      cancellation is repeated" and "A cancelled key is topped up". It also covers
      D3's two worked examples (1000 then 500 with 1200 spent; 900 spent with 100
      held), a negative adjustment counted as spending, and the 03 F10 case: once a
      lot is cancelled, the figures of the lots before and after it are unchanged.
      Add to `domains/api/authority/tests/integration/test_route_interleavings.py`
      (concurrency) a cancellation racing a consume and a settle. Each order leaves
      the balance at or above the live holds, and leaves at most one cancellation
      row.
      The purchases, the examples and the adjustments are in `test_keys_service.py`; the
      cases with a live hold are in `test_metering.py`, beside the metering fixtures,
      both library integration against the authority's SQLite database. The races are
      in a new `test_cancellation_interleavings.py` (concurrency, over one
      `KeysService`, whose lock serializes them), since `test_route_interleavings.py` is
      about a route's registration. An expired hold lapses before the figure is
      derived, as it does before a reserve.
- [x] 2.4 Serve the route at the authority (`routes.py`, `route_services.py`), and
      give the typed client `cancel_grant(fulfillment_id, reason=…, reference=…)`
      (D4). Verify with `domains/api/authority/tests/integration/test_routes.py`
      (application integration through the typed client): a seller cancels and
      reads the answer; a repeat returns the same answer; an unknown grant is
      refused; a buyer principal is refused. Also verify with
      `domains/api/client/tests/integration/test_scripted_authority.py` (library
      integration).
      The authority's `test_routes.py` runs no application, so the application
      integration is a new
      `domains/apicredits/service/tests/integration/test_grant_cancellation.py`,
      through the typed client against the API-credit service; it also refuses the
      gated application and admits the operator. The retry after a later write is in
      that service's `test_double_dispatch.py`. Each service binds the family's
      declared routes itself, so both `keys_controller.py` bind this one, outside the
      section's list of files; the inference service's binding is called in its
      `test_metering_routes.py` (application integration), around a request in flight. `cancel_grant` answers the cancellation beside the
      authority's signed answer (its signed values and exact body), which D5 has the
      storefront keep; under the shared secret there is none.
- [x] 2.5 Verification point: `make -C domains test-api`, which runs the
      contracts', client's and authority's suites; `make -C domains
      test-apicredits`, for the service's migration chain; and `make
      check-packaging`. End-to-end: none in this
      section. `e2e_credits_payment_deal` exercises the route from section 6.
      All three pass, as does `make -C domains test-inference`. The new route's tests
      cannot pass without the change, and fail before it as they are collected or at
      the missing method. The pre-commit's `make test` stops on macOS at the bare-metal
      IaC suite, which reads Linux's `/proc`, so the suites after it were not run by it. End-to-end: as planned.

Handoff: `cancel_grant` raises `AuthorityError` with reason `grant_not_found` for a
grant the authority has not issued, which includes one whose issuance is in flight.
`CancelledGrant.answer` verifies again through
`market_identity.verify_response_evidence(record, body=…, trusted=…)`; it must be kept
as the record beside the exact bytes. A cancellation sent again answers the same
`cancelled` beside the balance as it then is, so only `cancelled` is the record's. The packages this section changes were each
raised one step since the landing branch by the dependencies, and `make
check-version-bumps` admits one, so none is raised again.

## 3. `selling` records reversals and serializes them against delivery start

Delivers the storefront's reversal record, the last-read time the reversal pass
pages by, and the serialized write by which a reversal and delivery start exclude
each other (D1, D2, D5, D13). Touches
`domains/api/selling/src/arkhai_api_selling/` (`migrations.py`, `persistence.py`,
`settlement_store.py`, `evidence_store.py`; package `arkhai-api-selling`).

- [x] 3.1 Append to `selling`'s chain, under the table prefix (D1, D5, D13):
      - `<prefix>_payment_reversals`, keyed by negotiation, with the reverse's
        record reference, when it was observed, its state (`observed`, `cancelled`
        or `nothing_issued`), and the authority's signed answer and cancelled
        amount;
      - the last-read time beside each purchase's payment evidence.

      The migration records as handled every purchase whose evidence is
      `refunded` or `refunding`. Verify with
      `domains/api/selling/tests/integration/test_migrations.py` (library
      integration). Also verify with
      `domains/apicredits/storefront/tests/integration/test_migration_chain.py`
      (migration chain), which runs from `tests/fixtures/v0_3_0_floor` through the
      chain as `marketplace-v0.4.0` released it, seeded with a `refunded` and a
      `refunding` purchase: "A database refunded before the upgrade is migrated".
      `20261215_001_payment_reversals`. Beside the last-read time, the evidence gains
      `reversals_open`, outside the task's list: a purchase that paid out needs a
      durable mark to stop being read, and the same mark records a `refunded` or
      `refunding` purchase as handled, so the reversal table keeps the three states
      D5 names and no row for a reversal nobody observed. Both suites pass. The second
      seeds a `verified`, a `refunding` and a `refunded` purchase, each delivered, and
      compares their evidence and progress before and after, and shows the last two
      closed to the reversal record, from which a cancellation would follow; its marketplace 0.4.0
      case now starts from the chain that release applied, rather than from every
      migration but the admission core's. `docs/development/DEPLOYMENT_AND_CONFIG.md`,
      "Migrations at startup", lists the migration, outside the plan.
- [x] 3.2 Add the store operations (D1, D2, D5):
      - list open payment purchases least recently read first, under a limit;
      - record a read;
      - record a reversal `observed`, then resolve it `cancelled` or
        `nothing_issued`;
      - record a whole reversal seen before issuance through the same serialized
        write as refund intent, so that exactly one of
        `claim_credit_delivery_start` (`persistence.py`) and the reversal wins.

      Verify with `domains/api/selling/tests/integration/test_stores.py` (library
      integration): the paging order, and a purchase that is no longer open
      leaving the list. A concurrency case in that file runs the reversal's write
      against `claim_credit_delivery_start` in both orders; exactly one wins.
      The operations are `SettlementRepository`'s, under `StorefrontSQLiteClient`'s
      names; `evidence_store.py` is unchanged, since it holds issuance evidence. The
      file covers both orders one after the other, a start arriving while the
      reversal holds its transaction, and a reversal recorded just before the start's
      write; the competitor runs at a fixed step of the other, through a store of its
      own. A reversal that blocked delivery
      also leaves `unsettled_negotiations`, or each pass would settle the deal again
      for nothing. Every case is library integration against SQLite, on the
      repository; of the client's methods over it, the migration-chain test calls the
      listing and the reversal's record, and no test of this section the other four.
- [x] 3.3 Verification point: `make -C domains test-api-selling` and `make -C
      domains test-apicredits`. End-to-end: none in this section; section 6's
      `e2e_credits_payment_deal` runs it.
      Both pass, as does `make -C domains test-inference`, whose storefront runs the
      same chain. End-to-end: as planned.

Handoff: `record_payment_reversal` is the one entry: it answers None for a closed
purchase, `nothing_issued` where the reversal won, and `observed` otherwise. Corrected
in section 4: it first resolved a failed issuance's reversal itself, but a failure can
leave a grant standing (`grant_unknown`), so the authority is asked and its refusal
resolves it, through `record_payment_nothing_issued`. A purchase refunded while its
issuance's outcome is unknown stays `provisioning`, since the refund stops delivery from
resuming, so its reversal stays `observed` until the authority knows the grant.

## 4. The payment stage reads reversals and cancels the unused allowance

Delivers the reversal pass in the payment stage's reconciliation, and the seller's
refund after issuance cancelling its credits (D1, D2, D5). Implements api-family
"A wholly reversed payment cancels its purchase's unused allowance" and the
`deal-lifecycle` delta's scenario "An api-family storefront reads a reversal".
Touches
`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/`
(`service.py`, `stage.py`; package `arkhai-api-selling-arkhai-payments`) and
`domains/apicredits/storefront/tests/integration/`.

- [x] 4.1 In `payment_reconciliation`, after the unsettled deals, read each open
      payment purchase through `PaymentAdapter.read()`, least recently read first,
      under the existing limit (D1):
      - each read runs in its own error handler and records its read time;
      - a purchase stops being read once every part has paid out with no open
        extension, or once its reversal is handled;
      - the pass re-delivers no secret.

      Sum each part's recorded `reverse` amounts. When `reversed` equals `gross`,
      record the reversal `observed`, then act on it by issuance progress (D2, D5):
      - before delivery start, the serialized write of 3.2 blocks issuance and
        resolves `nothing_issued`;
      - while issuance is `provisioning`, an unknown-grant refusal leaves the row
        `observed`;
      - after issuance failed, it resolves `nothing_issued`;
      - after fulfillment, `cancel_grant` is sent with the reverse's reference,
        and the row resolves `cancelled` with the answer.

      A partial reverse is recorded nowhere and changes nothing. Verify with a new
      `test_reversal_pass.py`, in a new integration directory under
      `domains/api/selling-arkhai-payments/tests/` (library integration against `market_arkhai_payments.fixtures`'
      `FakePaymentsClient` and a scripted authority). It covers "A ruling reverses
      a purchase wholly", "A ruling reverses part of a purchase", "Partial reverses
      add up to the whole", "A reverse precedes issuance", "A reverse arrives while
      issuance is in flight", "A reverse arrives after issuance failed", "More
      purchases are open than one pass reads", "The storefront restarts
      mid-cancellation", "A purchase pays out", and one failed read skipping no
      other purchase.
      The pass is the service's `reconcile_reversals_once`, which the stage's step runs
      after `reconcile_once` and reports beside it (`reversals_attempted`,
      `reversals_failed`). `test_reversal_pass.py` covers the ten scenarios through the
      family's typed client, whose requests the scripted authority verifies and whose
      answers it signs, and checks that the kept answer verifies again. A part's gross
      is its amount in the Agreement's mandate. A recorded reversal is sent again
      without reading the payments service, so a restart finishes while it is
      unreachable. A failed issuance's reversal is resolved by the authority's refusal of
      the grant, as D5 says, and cancelled where a grant stands behind the failure;
      D5's sentence that contradicted its next one, and the delta's scenario, now say
      so. A purchase held by an open extension past its hold's end has a case too.
      The pass runs after `reconcile_once`, so alone it would see a reverse that
      precedes issuance only after that issuance: the settle therefore reads the
      payment's record itself before a delivery that has not started, and a whole
      reverse stops it. A record it cannot read holds no delivery up, as the stored
      receipt holds for recovery, and the pass then cancels. The cancellation's call
      is `arkhai_api_selling.issuance.cancel_unused_allowance`, since of the selling
      distributions only `arkhai-api-selling` may depend on the family's client; its
      cases are in `domains/api/selling/tests/unit/test_issuance.py` (unit).
- [x] 4.2 Make the seller's refund after issuance cancel the purchase's unused
      allowance. It does so through the same record and `cancel_grant` once the
      refund's reverse is recorded (D2), replacing the rule that credits issued
      before a refund are recorded beside it. Verify with
      `domains/apicredits/storefront/tests/integration/test_payment_settlement.py`
      (application integration through the typed client): "A seller refunds after
      issuance", and a ruling's whole reverse of an issued purchase that cancels it
      once across two reconciliation passes. Correct
      `test_a_refund_after_issuance_start_records_both` to expect the
      cancellation. Also verify with
      `domains/apicredits/storefront/tests/integration/test_payment_recovery.py`
      (application integration), unchanged.
      The refund cancels as it returns, and stands where the credits authority does not
      answer: the next pass finishes it, which a case of its own shows. The suite's
      credits authority is a fake at the composition's `credits_client`, so these cases
      exercise the storefront's route, service and record, not the authority's route.
      Issuance that fails while a refund overtakes it is now recorded `failed`, where
      it stayed `provisioning`, so the refund's reversal resolves, with a case of its
      own. A whole reversal that blocked issuance answers the buyer's settle
      `refunded`, with a case too. The passes are driven through the stage's
      `reconciliation_step`, the loop's own handler, not the loop's route.
      `test_payment_recovery.py` passes unchanged.
- [x] 4.3 Verification point: `make -C domains test-api-selling-arkhai-payments`
      and `make -C domains test-apicredits`. End-to-end: section 6's
      `e2e_credits_payment_deal`.
      Both pass. End-to-end: as planned. `arkhai-api-selling-arkhai-payments` goes to
      0.2.0, the one package of the round no dependency had raised, and the API-credit
      storefront requires it.

Handoff: a settle reads the payment's record once more just before delivery starts, and
a failure there is only logged. A test whose dispute authority reverses a payment serves
its receipt with the Agreement's mandate (`serve(receipt, mandate=…)`), since the fake
otherwise gives the payee alone the reverse. A purchase refunded while its issuance's
outcome is unknown, where no grant ever commits, is asked about at each pass without
end; nothing is wrongly cancelled, and it is an unowned gap in the change index. Section
7's inference storefront gets the pass and the read with the stage.

Triage of review 09. F1: the delta states the settle's read before a delivery and that
an unreadable record does not hold it up, with a scenario; no code changed. An option
that advertises an Agreement deposit still waits for the payments service, as before,
which the scenario excepts and no test of this section covers. F3: the pasted copy in
the credits service's `test_migrations.py` is deleted, and it collects the same 34
tests. F4: no change; a reversal that arrives during an issuance waits for the pass, as
a ruling's does. F5: the stage passes its `stage_event` to `PaymentSettlementService`,
which reports a resolved reversal as `reversal_cancelled` or `reversal_nothing_issued`
under the `settlement` stage, best effort, since the reversal's row is the record;
`test_reversal_pass.py` (library integration) holds each outcome where nothing overlaps,
and `test_payment_settlement.py` (application integration) reads the log a refund's
cancellation leaves from the store, not through the event read's route. F2: both
storefronts' refund route descriptions say the unused allowance is cancelled; the
inference one is outside the section's files. Evidence: `make -C domains
test-api-selling-arkhai-payments test-apicredits test-inference` passes. Against
`d205a74d6` the refund case fails for want of the event, and `test_reversal_pass.py` at
the constructor's new argument. The hooks: `after-functional-change` passed;
`pre-commit-functional` failed at the bare-metal IaC suite, which needs Linux's `/proc`
(the waived local kind); `pre-commit` failed at the `skills` check alone, as in 1.3. The
fresh-context check found the deposit exception, the events missing from the delta, and
this note overstating them, all corrected; it also asked for the event log to be read
through the typed client, declined, since the route has its own tests and this harness
mounts the settle routes alone.

Triage of review 21, F4: `test_reversal_pass.py` (library integration) holds the deposit
exception: while the deposit cannot be made the settle is refused 503 and delivers
nothing, and a later settle deposits and delivers. The behaviour predates this change, so
the case passes against the commit before; it fails with the deposit call removed.
`make -C domains test-api-selling-arkhai-payments`: 35 passed.

## 5. An api-family payment option is a once-only purchase

Delivers the startup refusal of a periodic payment clause for both api-family
domains (D9). Implements api-family "An api-family payment option is a once-only
purchase". Touches
`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/validators.py`.

- [x] 5.1 Extend `validate_payment_publication_clause` to refuse, naming the term,
      a clause carrying the top-level `recurring` preset, or `period`,
      `reserve_ahead_seconds` or `setup_amount` in its `mechanism_input` (D9).
      Verify with a new `test_validators.py` in
      `domains/api/selling-arkhai-payments/tests/unit/` (unit),
      one case per term, and a `once` clause admitted.
      The check named here ran only as a listing was derived, so it alone would have
      stopped no startup. `refuse_periodic_terms` holds the refusal: the check calls it,
      and so does the payment stage's `validate_configuration`, which startup already
      runs, over every clause the configuration states, a refused offer's included (the
      stage's required `offered_clauses`). Outside the plan's files for that:
      `stage.py`; `arkhai_api_selling.offers.stated_clauses`, with a unit case in
      `domains/api/selling/tests/unit/test_offers.py`; and the API-credit storefront's
      `container.py` and `utils/config.py`. A term compiled to none is not stated.
- [x] 5.2 Verify that the refusal stops an API-credits storefront at startup.
      Verify with a case in
      `domains/apicredits/storefront/tests/integration/test_store_open.py`
      (application integration): "A clause states a recurring preset" and "A clause
      states a period", each refused naming the term before any request is served.
      Inference's case is section 7's.
      Each is refused before the database is opened, whether an offer states the
      clause or `pricing.settlements` states it for the offers that state none; the same
      clause without the term starts. Startup judges nothing else of a clause: any other
      fault is refused where it was, as the clause is compiled for a listing.
- [x] 5.3 Verification point: `make -C domains test-api-selling-arkhai-payments`
      and `make -C domains test-apicredits`. End-to-end: none; a refused
      configuration publishes nothing a scenario could buy.
      Both pass, as does `make -C domains test-api-selling`. End-to-end: as planned.

Handoff: section 7's inference storefront passes its payment stage `offered_clauses`,
which has no default, from its own offers and `pricing.settlements`, as the API-credit
storefront's `container.py` does; its `validate_mechanism_configuration` then refuses at
startup. The compatibility baseline's configuration scan sees only a literal
`settings.get("…")`, so it lists neither storefront's long-standing
`pricing.settlements`, which both read through a `source` argument.

## 6. API credits is proven against the reversal rule

Delivers end-to-end proof that a refund after issuance cancels the unused credits,
and the compatibility the change owes API credits (D2, D13, D14). Touches
`e2e-tests/tests/e2e/roles/scenarios/apicredits/test_credits_payment_deal.py` and
`e2e-tests/pyproject.toml`.

- [x] 6.1 Extend `e2e_credits_payment_deal` so that the seller's refund after
      issuance leaves the key's balance at what was spent before the refund, and
      the key is refused once its remaining credit is gone (D2, D14). Update the
      marker's description in `e2e-tests/pyproject.toml`. Verify by running the
      API-credit lane locally as `docs/development/VALIDATION_RUNBOOK.md` runs a
      lane, or record that validation's pipeline evidence stands for it.
      The buyer's `market credits keys` reads 2 before the refund, with one of three
      credits spent, and 0 after it, and the sample app then answers the key 402. The
      module holds the storefront's loops, outside the plan, since the reconciliation's
      timer also cancels: the zero is the refund request's own cancellation. The
      scenario has one grant, so it says nothing of which grant a spend is drawn from;
      the authority's tests hold that. Holding the loops makes the purchase step the
      listing's derivation, which the two API-credit scenarios now share in their
      `conftest.py` with the sample-app call. Run
      locally against this section's code: both API-credit scenarios pass (5 passed),
      under a Compose project and image tags of the change's own, removed since. The
      dev chain's image was one already built, as its state cannot be baked without
      `anvil` there; every other image was built from this worktree. Validation's
      pipeline run remains the lane's evidence on its own runner.
- [x] 6.2 Confirm compatibility (D13).
      `domains/apicredits/storefront/tests/integration/test_compat_baseline.py`
      (application integration) still passes with the baseline unchanged: the
      buyer's wire and the middleware are untouched, and the only additions are the
      two migrations and the route.
      It passes against a baseline that did change: the storefront's `schema.json`
      holds what section 3's migration adds, and its `openapi.json` the refund route's
      reworded description (09 F2); nothing else of its baseline differs.
      Section 2 re-recorded the credits service's `schema.json` and the family
      contracts' `openapi.json`, `routes.json` and `route_contracts.json` for its
      migration and route. The buyer, the buying library, the gate and the sample app
      have no change on this branch since its dependencies merged. Two behaviours the
      baseline does not show do reach API credits: a refund cancels unused credits
      (section 4), and a configured periodic payment clause refuses startup (section 5);
      `test_payment_settlement.py` and `test_store_open.py` hold them.
- [x] 6.3 Verification point: `make -C domains test-apicredits` and the API-credit
      lane. End-to-end: `e2e_credits_payment_deal`, which now cancels on refund;
      `e2e_credits_deal`, unchanged.
      Both pass, and end-to-end as planned. `make test-e2e-unit` stops on macOS, whose
      `socket` has no `AF_PACKET`, as it collects `test_vm_guest_isolation.py`; without
      that module 1718 pass, and the two lane-hold checks that collect it themselves
      fail the same way. The harness's integration tests pass.

Handoff: on an arm64 host the API-credit storefront's image must be built with
`DOCKER_DEFAULT_PLATFORM=linux/amd64`, since its service declares that platform and
Compose otherwise finds no such image and tries to pull it.

## 7. The inference storefront composes the payment stage

Delivers payment settlement at the inference storefront (D7, and D9 for inference).
Implements inference "Inference settles through Alkahest and Arkhai payments", the
scenarios "Another mechanism is configured", "A storefront publishes a payment
option" and "A buyer pays by card", and api-family "An api-family payment option is
a once-only purchase" for inference. Touches
`domains/inference/storefront/src/inference_storefront/` (`container.py`,
`settlement_composition.py`, `cli.py`, `server.py`, `utils/config.py`,
`settings.toml`), `domains/inference/storefront/pyproject.toml`,
`domains/inference/storefront/storefront.inference.toml`,
`domains/inference/storefront/storefront.inference.lane.toml` and
`dev-env/identities/inference.storefront.secrets.toml`.

- [x] 7.1 Compose `payments_stage()` beside the Alkahest stage in `SELLER_STAGES`,
      as API credits' container does. The settlement composition passes a
      `RegistryDisputePolicy` with `MEDIATION_INTERFACE`, and the configuration
      gains `[Settlement.arkhai_payments]` and `payment_reconciliation_interval`
      (D7). Add the dependency on `arkhai-api-selling-arkhai-payments` and run
      `make lock`. Update the Alkahest-only tests the design names:
      `domains/inference/storefront/tests/integration/test_startup_refusal.py`
      (`contact` still refused, `arkhai.payments.v1` admitted),
      `domains/inference/storefront/tests/unit/test_import_boundaries.py` and
      `domains/inference/storefront/tests/unit/test_settlement_composition.py`.
      Verify with those (unit, application integration).
      Done as planned. `test_startup_refusal.py` (application integration) refuses
      `contact` by name and starts with both mechanisms; `test_import_boundaries.py`
      (unit) forbids API credits alone; `test_settlement_composition.py` (unit)
      holds the stage table to both stages and the wheel to their two distributions.
      The dispute policy and the mediation interface are proven by a new
      `test_registry_dispute_authorities.py` (application integration): startup reads
      the registry's recommended authority, and the payment option names it. The
      storefront imports `arkhai-kit-arkhai-payments` and
      `arkhai-kit-arkhai-mediation` directly, so `published-packages.md`'s row gains
      all three.
- [x] 7.2 Add `check-payments` to the storefront's CLI, as
      `domains/apicredits/storefront/src/apicredits_storefront/cli.py` has it (D7).
      Verify with a new `test_cli_check_payments.py` in
      `domains/inference/storefront/tests/unit/` (unit).
      Done as planned: 6 cases (unit), the real kit check over a mocked transport.
- [x] 7.3 Write the payment clause in the example and lane configurations: `USD/2`
      at one base unit per credit, with usage rates, as D9's example gives it. Add
      the payments key to the development secrets overlay. In
      `domains/inference/storefront/tests/integration/test_startup_refusal.py`,
      refuse a `recurring` and a `period` clause (D9). Verify with a new
      `test_payment_settlement.py` in
      `domains/inference/storefront/tests/integration/` (application integration through the typed client, with `FakePaymentsClient`
      and the inference issuance authority double). It covers:
      - "A storefront publishes a payment option";
      - "A buyer pays by card": the key is issued only after the signed receipt is
        verified;
      - a ruling's whole reverse of the purchase cancels its unused allowance.
      `test_payment_settlement.py` holds the three cases (application integration):
      the listing's `USD/2` option with its usage rates and its dispute authority; no
      issuance before payment nor on a receipt another key signed, then the key, base
      URL and served model name; and the ruling's whole reverse, driven through the
      `payment-reconciliation` cycle, cancelling the purchase's grant once.
      `test_startup_refusal.py` refuses `recurring` and `period`, each stated by an
      offer and by the defaults.
      Two differences from the plan. **The lane's clause is in `USD/6`, not `USD/2`**,
      with D9's rates scaled: the payments lane double answers `unsupported_asset` to
      anything else, as the service it mirrors does, so it was not widened. **The
      example's clause is a comment**: the full local stack runs no payments service,
      so its payments section is disabled, and a clause whose mechanism is disabled
      refuses its whole offer.
- [x] 7.4 Verification point: `make -C domains test-inference-storefront` and `make
      check-packaging`. End-to-end: section 11's `e2e_inference_payment_deal`;
      `e2e_inference_deal`, unchanged.
      Both pass: the storefront's suite is 165 tests, unit and application
      integration. `make check-architecture` and `make check-version-bumps` against
      `feat/compose-inference-domain-stack` pass, as do the scripts' tests of the
      committed stack values, the lanes' Compose files and the publish matrix. Of the
      end-to-end harness's unit tests only the two lane-hold checks fail, on macOS's
      missing `AF_PACKET`, as in section 6. No stack was run.

Pulled forward from 11.1, so the lane starts at this commit: the lane storefront's
payments configuration, its wait for the payments double and its lane CA mount
(`compose.inference-lane.yml`), with the inference stack's entries in
`test_committed_stack_values.py`, `test_lane_time_profiles.py` and
`dev-env/identities/README.md`. The comments that said inference settles through
Alkahest alone are reworded with it: `compose.payments-double.yml`, the lane's in
`e2e-tests/Makefile`, `config-inference-lane.yml`, and `.github/workflows/e2e.yml`,
which the plan does not name.

Outside the plan: `deterministic-tests.md`'s row of storefront loops, which said the
inference storefront runs no `payment-reconciliation`.

Fix of the owner's record 22 (O1): the example's clause, D9's and D14's, the delta's scenario
"A storefront publishes a payment option" and the storefront's card tests are in
`USD/6`, the asset the payments service admits, at the same dollar rates. The design
recorded no reason for `USD/2`. Outside the plan: `docs/seller-quickstart.md`'s VM
payments clause named `USD/2` too, and now states `rate = "2"` in `USD/6`, $2 an hour as
its Alkahest clause does: an hourly rate is in major units, so its `"200"` was $200.
`make -C domains test-inference-storefront`: 170 passed (unit and application
integration).

Handoff: a payment option in the lane is `USD/6`, so section 11's scenario buys in
`USD/6`. `deal_parties.running` takes a `FakePaymentsClient`, and `ScriptedAuthority`
cancels a grant at the amount the scenario puts in `unused`. A card delivery's bearer
secret is `tenant_credentials["secret"]`.

## 8. The inference buyer pays by card

Delivers the inference buyer's verifying payment stage and its payer setting (D8).
Implements inference "The inference buyer verifies a listing before paying by
either mechanism". Touches
`domains/inference/buyer/src/arkhai_inference_buyer/` (`verification.py`, `cli.py`),
`domains/inference/buyer/pyproject.toml` and
`dev-env/identities/inference-buyer.config.toml`.

- [x] 8.1 Add `VerifyingPaymentsStage`, which runs the purchase-time attestation
      hook before selection and proposal, over `PaymentBuyerStage` with
      `payer_section="inference"` and the mediation interface. Compose it beside
      `VerifyingAlkahestStage`, and read `[inference].payer_account` (D8). Add the
      dependency on `arkhai-api-buying-arkhai-payments` and run `make lock`. Update
      `domains/inference/buyer/tests/test_settlement_composition.py` and
      `domains/inference/buyer/tests/test_packaging.py`. Verify with those and
      `domains/inference/buyer/tests/test_verification_hook.py` (unit): the
      scenario "Verification refuses a payment purchase", with no proposal and no
      mandate approved.
      Done as planned, with the hook written once: both verifying stages and both buy
      sessions take it from one mixin each. All unit. `test_verification_hook.py` runs
      every hook case over both mechanisms, the library's methods recorded, and makes
      two proposals through the library's own payment stage, in a payments-only
      composition of the plugin's contributions: admitted, the proposal is paid from
      `[inference].payer_account`; refused, there is none. That no mandate is approved follows from that: the
      library opens a negotiation only for a proposal, and a mandate exists only in an
      accepted one, so no test drives a buy past the refusal.
      `inference-buyer.config.toml` also trusts its registry's dispute authorities, as
      the API-credit buyer's does; with no `[Settlement.arkhai_payments]` there,
      neither setting has an effect until payments is enabled.
      `test_committed_stack_values.py` holds its payer account to the double's.
- [x] 8.2 Verification point: `make -C domains test-inference-buyer` and `make
      check-packaging`. End-to-end: section 11's `e2e_inference_payment_deal`.
      Both pass; the buyer's suite is 37 tests. The market binary's and the end-to-end
      harness's locks move with the plugin's two dependencies.

Handoff: `settlement-configuration`'s companion and `configuration.md` name the
domains' payer settings without inference's, which the plan missed; 13.9 names them.

## 9. The ledger states the cancellation, and the storefront relays usage reports

Delivers the ledger's `cancelled` figure, and the owner's read of a key's usage
reports (D6, D10). Implements api-family "The commercial ledger states what the
authority cancelled", and the storefront half of "A buyer files a case about a
payment purchase with its usage reports". Touches
`domains/api/selling/src/arkhai_api_selling/` (`usage_ledger.py`, `migrations.py`,
`route_services.py`), `domains/api/contracts/src/arkhai_api_contracts/`
(`models.py`, `routes.py`, `operations.py`) and
`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/service.py`.

- [x] 9.1 Record each cancellation the reversal pass makes in the commercial ledger,
      at the amount the authority answered, when the domain contributes a ledger.
      The key read's `ledger` gains `cancelled`, with `remaining = purchased −
      charged − cancelled`, never below zero (D6). Any column the ledger needs is a migration appended
      to `selling`'s chain. Verify with the meter's `test_usage_ledger.py` (library
      integration): "A metered key's purchase is reversed". Also verify with
      `domains/api/selling/tests/integration/test_migrations.py`.
      No column and no migration: the ledger reads a purchase's cancellation from the
      reversal record, joined through the key's deliveries, as it already reads the
      purchases themselves, so there is no second copy to keep in step and
      `service.py` is unchanged. `test_usage_ledger.py` (library integration) holds the
      scenario at its amounts, several purchases on one key, an amount past 64 bits, and
      a reversal observed but not yet answered, which cancels nothing;
      `test_migrations.py` passes unchanged. Inference's `test_payment_settlement.py`
      (application integration) meters a card purchase at the running inference service,
      reverses it, and reads the amount the service cancelled, both parties then
      holding nothing.
- [x] 9.2 Serve `GET /api/v1/keys/{key_id}/usage-reports?after=&limit=` to the key's
      owner, authenticated and refused as the key read is (D10). It returns, by
      position, the exact report bytes the ledger keeps, the refused reports and
      the missing positions, each marked as such, and names the authority's
      principal. A domain with no ledger serves no such read. Verify with
      `domains/api/selling/tests/unit/test_route_services.py` (unit), and with a
      new `test_usage_reports_read.py` in
      `domains/inference/storefront/tests/integration/` (application integration through the typed client): the owner reads the
      reports byte for byte, and in "Another principal reads a key's reports" a
      non-owner is refused.
      Done as planned, with the route declared in `storefront_routes.py`, beside the key
      read, rather than in the authority's `routes.py` and `operations.py`.
      `test_route_services.py` (unit) covers each marking and the refusals of an
      unowned key, an unreachable authority and an authority that refuses; its others
      are the key read's, whose helper the two share.
      `test_usage_ledger.py` (library integration) covers the paging. `test_usage_reports_read.py`
      (application integration) compares the bytes with the running inference service's
      own answer, through `read_key_usage_reports`, the buying library's typed call,
      added here for it. A key the signer does not own is answered 404
      `key_not_found`, as one that does not exist. A refused position whose report names
      no readable key is marked with no evidence, since the report may be another
      buyer's. D10 states neither, so the delta now states both. API credits mounts no such route; its recorded `openapi.json`, and the
      family contracts', gain the key read's `cancelled`, required within a `ledger` no
      API-credits key carries.
- [x] 9.3 Verification point: `make -C domains test-api-selling` and `make -C
      domains test-inference-storefront`. End-to-end: section 11's
      `e2e_inference_payment_deal`.
      Both pass: 450 and 170 tests. So do the family contracts', the buying library's,
      the inference service's and the API-credits suites, `make check-packaging`, `make
      check-architecture` and `make check-version-bumps` against
      `feat/compose-inference-domain-stack`.

Handoff: `read_key_usage_reports` answers a page and the position to read after next; a
page that holds nothing more answers the ledger's own position, so a reader stops when
`next` does not move. A storefront with no ledger mounts no such route. `RunningAuthority.composed` runs the inference service for a test.

## 10. The buyer keeps its usage reports and files a case

Delivers the buyer's report sync on each `keys` read, and the family's `dispute`
command (D10, D13). Implements the buyer half of api-family "A buyer files a case
about a payment purchase with its usage reports". Touches
`domains/api/buying/src/arkhai_api_buying/` (`keys.py`, `common.py`, `commands.py`,
`disputes.py`; package `arkhai-api-buying`) and
`domains/api/buying-arkhai-payments/src/arkhai_api_buying_arkhai_payments/`
(a new `dispute.py`, `stage.py`; package `arkhai-api-buying-arkhai-payments`). It
also touches the inference and API-credits buyers' command registration
(`domains/inference/buyer/src/arkhai_inference_buyer/cli.py`,
`domains/apicredits/buyer/`).

- [x] 10.1 On each `keys` read of a metered key, sync its reports after the last
      position kept, verify them against the named principal, and keep them in the
      run store with refused and missing positions marked (D10). The command shows a
      ledger's `cancelled` amount beside its others: "A buyer lists a metered key", in
      `domains/api/buying/tests/unit/test_keys.py` (unit). Verify with a new
      `test_report_sync.py`, in a new integration directory under
      `domains/api/buying/tests/` (library integration against a scripted storefront): "The buyer keeps its reports
      before any dispute", including a storefront that later refuses to relay.
      Also cover a report whose signature fails verification.
      Done in a new `usage_reports.py`, which also takes section 9's
      `read_key_usage_reports` from `keys.py`. Each page is one `usage_reports_kept`
      event in the storefront's latest delivery run, and a key's reports are read back
      across every run. A domain contributes its verifier, `verify_usage_report`;
      inference's checks the issuer and the signature alone, since the buyer holds no
      grant to compare with. A report that does not verify is kept, marked, and named to
      the buyer. A sync that fails is a note: the keys are shown and the exit status
      stands. The next read starts after the last position kept, not at the position the
      storefront names, and one sync reads at most 100 pages. A report left out between
      two sent ones is not seen: positions count every key's reports, so a gap says
      nothing. `test_report_sync.py` (library integration: real run logs, a scripted
      storefront that signs its answers) covers the scenario, a later refusal to relay,
      a relay unreachable, signed by another or malformed, two pages, the page bound, reports altered, signed by
      another, or of another key, positions out of order, and a domain with no verifier. `test_keys.py` (unit) shows `cancelled`.
      Inference's verifier is unit tested over real signed evidence.
- [x] 10.2 Add `dispute <negotiation>` (D10). It builds the `MediationClient` for the
      Agreement's dispute authority from the `[disputes]` credential, resolved as
      `disputes.py` resolves it, and binds a `DisputeBinding` from the Agreement. It
      files `dispute` through `MediationAdapter` with the buyer's claim and
      requested outcome, and with the evidence: the exact Agreement, the receipt,
      the public delivery result and the kept reports. It keeps the operation key
      and case reference in the run store, and refiles the same operation on a
      retry. Expose it in the inference and API-credits buyers. Verify with a new
      `test_dispute.py`, in a new integration directory under
      `domains/api/buying-arkhai-payments/tests/` (library integration against `market_arkhai_mediation.fixtures`'
      `MediationContractFake`). It covers "A buyer disputes a metered charge", "The
      filed delivery carries no secret", "A dispute is repeated" after a lost
      answer, and an API-credits purchase filed with no reports.
      Done, with one difference. `make check-architecture` refuses the mediation kit in
      `buying-arkhai-payments`, whose scope is the family and its mechanism, so the
      command takes a `CaseFiler` port by dispute interface and each buyer composes the
      mediation adapter, in its `disputes.py`, as a compute buyer builds its client. The
      receipt is read from the payments authority as the case is first filed, since no
      run keeps one; the delivery item is the run log's own public record of the
      delivery, from named fields that exclude the secret. A last item states every kept
      position, so the refused and missing marks and any unverified report reach the
      operator. The exact request is recorded before it is sent and sent again
      unchanged. Only a filing last answered by a refusal is replaced, and the
      authority's record is read before any new filing: a case it holds of the payer's
      is adopted when every recorded filing made this claim, and otherwise named and
      refused.
      `test_dispute.py` (library integration: real run logs and credential store, the
      real mediation adapter against `MediationContractFake`, `FakePaymentsClient` for
      the payments service) covers the planned cases, a repeat after an accepted answer,
      a refused filing replaced, a refusal whose answer was lost, a case whose answer was
      lost and whose repeat was refused, and a case the run log does not hold. Its
      reports are opaque text under a stand-in verifier; real signatures are
      `test_report_sync.py`'s. The case with no reports runs in the library's neutral
      domain, as API credits' own purchase differs from it only in its terms. Each
      buyer's `test_disputes.py` opens its adapter against the contract peer, and its
      export test shows the group listing the command; no test here files through either buyer's own
      command, which for inference section 11's scenario does.
- [x] 10.3 Verification point: `make -C domains test-api-buying
      test-api-buying-arkhai-payments test-inference-buyer test-apicredits` and
      `make check-packaging`. End-to-end: section 11's
      `e2e_inference_payment_deal`.
      All pass: 117 and 28 tests, inference's buyer 41, and API credits' five suites
      (27, 181, 324, 77, 13). So do the inference service and storefront (98, 170),
      `make check-packaging`, and `make check-version-bumps` against
      `feat/compose-inference-domain-stack`. At section 9's commit `test_keys.py` fails
      as it is collected, for want of the new module, which shows less than a failing
      assertion.

Fixes of implementation review 21:

- **F1.** Before a new filing, `dispute` reads the key at its storefront as `keys`
  does, the trust refresh included, and syncs that key alone. Whatever the storefront
  answers, the case is filed, with a note, an answer without the key's ledger and one
  with nothing newer included. A sync keeps no page holding a value canonical JSON
  cannot carry: a case states every position kept, so one such entry would stop every
  case about the key. The key read and one sync each wait at most
  60 seconds in all, since the client's timeout bounds only each step of an answer. The
  command states how many signed reports the filing carries, in `--json` as `reports`
  beside `notes`, but not for a case adopted from the authority's record, which any
  earlier filing may have opened. A repeat sends the recorded bytes and asks the
  storefront nothing. `test_dispute.py` covers each, and nine ways a storefront gives no
  reports.
- **F2.** No change: the limit is an unowned row in `openspec/changes/README.md`.
- **F3.** A sync names the positions refused and missing, and no longer counts a
  missing run as a report kept. It still goes on after a missing run: the storefront's
  ledger never reads an earlier position again, so asking again recovers nothing.
- **F5.** `open_mediation` is in `kit/arkhai-mediation` (0.5.0), with its test, and
  each buyer passes the kit's. The buyers' copies, their tests and the dependencies
  those brought are gone, and the 20 locks naming the kit are relocked.

Evidence: library integration and unit, `test-api-buying` 122 passed,
`test-api-buying-arkhai-payments` 42; `test-inference-buyer` 39 (unit); the mediation
kit 143; `test-apicredits` 27, 181, 324, 75 and 13. The end-to-end unit suites of the
lane's stack, time profiles and holds pass, 239. Against
`c4ad36ee9`, 14 cases of `test_dispute.py` and 7 of `test_report_sync.py` fail.
`make check-packaging`, `check-architecture`, `check-locks` and `check-version-bumps`
pass, as do the chart render tests and the three scripts' test files reading the edited
configuration (77). The lane's scenario
now holds the case to the number of requests charged; no stack was run, so validation's
pipeline run is its evidence.

The fresh-context check of these fixes found six defects, all fixed: a storefront's
answer that canonical JSON cannot carry was kept and stopped every later filing; an
answer without the key's ledger was filed on with no note; the quickstart's hourly rate
was in minor units; a repeat of an adopted case counted the wrong filing's reports; an
unresolved or refused filing did not show its count; and a failed sync's note said the
case carries the kept reports, which an adopted case may not. The check was not repeated on those corrections; removing the canonical-form
check fails the four cases that cover it.

Hooks, at `c4ad36ee9` with the fixes staged: `after-functional-change` passed;
`pre-commit-functional` failed, exit 2, `check-packaging` passing and `make test`
stopping at `test-bare-metal-iac` (2 failed, 82 errors), which needs Linux's `/proc`, so
the suites after it did not run there; `pre-commit` failed, exit 1, on the `skills` check
alone, the missing `.codex/skills` link of 1.3's note.

Handoff: `dispute` needs `--claim` and `--outcome` on every run, and `--json` answers
`status` (`accepted`, `rejected` or `unresolved`) with `case_ref`. A case holds one
purchase: another claim about a filed one is refused, naming the case. The credential is
the buyer's `[[DisputeCredential]]` for the Agreement's authority, and the receipt needs
its payments section. `keys --json` says in `notes` how many reports it
kept.

## 11. The inference lane pays by card

Delivers the inference lane's payment proof (D14). Touches `e2e-tests/Makefile`,
`compose.payments-double.yml`, `compose.inference-lane.yml`,
`e2e-tests/config/config-inference-lane.yml`,
`e2e-tests/config/config-payments-lane.yml`, `e2e-tests/pyproject.toml`, and a new
scenario module, `test_inference_payment_deal.py`, in
`e2e-tests/tests/e2e/roles/scenarios/inference/`.

- [x] 11.1 Run `e2e_check_payments` for the inference storefront in
      `test-e2e-inference`, as the API-credit lane does. Add
      `e2e_inference_payment_deal` to `E2E_INFERENCE_MODULE`. Reword the lane's
      comment in `e2e-tests/Makefile` and the header of
      `compose.payments-double.yml`, which say inference settles through Alkahest
      alone. Give the lane's storefront and buyer their payments configuration
      (D14). Verify with `scripts/tests/test_lane_compose.py` and
      `e2e-tests/tests/unit/test_domain_stack_configuration.py` (unit), where they
      cover the lane.
      Done, over the storefront half section 7 pulled forward. The runner's profile
      gains the seller's key alone, which the payments helper requires of every lane;
      the rest is the shared payments profile's, and the buyer's configuration is the
      scenario's own. Both suites hold the lane's storefront, profile and card clause
      to the double's fixtures. The end-to-end one holds `inference-registry`'s profile
      alone, since the lane's other two registries take their descriptors from the
      overlay; `test_lane_compose.py` holds all three. `test_scenario_holds.py` holds
      the lane's new hold fixture, and
      `test_lane_compose.py` now holds every lane's target to checking its storefront's
      payments access after the stack is up and before its scenarios. These are static
      configuration tests, and `test_lane_env.py` holds the seller's key to its file.
- [x] 11.2 Add `e2e_inference_payment_deal`, registered in
      `e2e-tests/pyproject.toml` (D14). The scenario:
      1. buys a key in `USD/2` through `market inference buy`;
      2. uses it through the meter, then tops it up with a second purchase;
      3. runs `market inference keys`, and the buyer keeps the reports;
      4. files a case on the first purchase with `dispute`;
      5. has the mediation double's operator ruling reverse the first purchase
         wholly;
      6. after the next reconciliation, reads that only the first purchase's
         unused allowance is cancelled, the ledger states it, and the second's
         remains.

      Verify by running the inference lane locally as
      `docs/development/VALIDATION_RUNBOOK.md` runs a lane, or record that
      validation's pipeline evidence stands for it.
      Done, in `USD/6` rather than `USD/2`, the one asset the payments double admits
      (7.3). Six stages, with the storefront's loops held. Every request before
      the ruling is charged to the first purchase, so after its reversal the balance is
      exactly what the second bought, and the key still answers, charged to the second.
      The ruling and the cancellation are read apart: the balance is unchanged until
      the reconciliation cycle is stepped. Without the lane's own doubles the module is
      blocked before it buys.
      Run locally against this section's code (system): the two inference scenarios
      together, 7 passed, and the payment scenario alone on a fresh stack, 6 passed,
      each after `check-payments`. The stack ran under a Compose project and image tags
      of the change's own, removed since, and through the lane's Compose files and
      runner target rather than `test-e2e-inference` itself; the dev chain's image was
      one already built, as in section 6. Validation's pipeline run remains the lane's
      evidence on its own runner.
- [x] 11.3 Verification point: the unit suites of 11.1 and the inference lane.
      End-to-end: `e2e_inference_payment_deal`, added here; `e2e_inference_deal`,
      unchanged. Helm: the inference chart is `chart-inference-domain`'s, and no
      `HELM_SCENARIOS` entry serves either scenario.
      The unit suites pass but for two lane-hold checks, which fail on macOS's missing
      `AF_PACKET`, as in section 6. `e2e_inference_deal` keeps its stages and assertions; what it shares
      with the new scenario moved to the lane's `conftest.py`. End-to-end as planned.
      Pre-commit's `make test` stops, as before, at the bare-metal IaC suite, which
      reads Linux's `/proc`, so the suites after it were not run by it. Beside the
      files listed, the lane's documents name the scenario and the seller's key:
      `dev-env/identities/README.md`, the two end-to-end READMEs, and the workflow
      step's name.

Handoff: `TESTING.md`'s account of the lane profiles still says the inference lane has
no payment scenario; 12.2 rewrites it with the lane's entry.

## 12. Configuration and operation

Delivers the deployment's and the operator's account of inference payments and of a
reversal's effect on an api-family key (D2, D4, D7, D14). Repository obligation:
[`AGENTS.md`, "Documentation placement"](../../../AGENTS.md#documentation-placement)
places a stack's configuration in `DEPLOYMENT_AND_CONFIG.md`, a lane in
`TESTING.md`, and an operator's procedure in the handbook. Touches
`docs/development/DEPLOYMENT_AND_CONFIG.md`, `docs/development/TESTING.md` and
`docs/operator-handbook.md`.

- [x] 12.1 In `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack
      composition": the inference storefront's `[Settlement.arkhai_payments]`, its
      payments key in the secrets overlay, and `payment_reconciliation_interval`
      (D7).
      Done. It states what the stack and the lane bind and links the settings
      themselves, which `settlement-configuration`'s `configuration.md` holds. The
      lane overlay's row gains the storefront configuration and CA it binds.
- [x] 12.2 In `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)": the inference lane's entry gains `check-payments` and
      `e2e_inference_payment_deal`, and the API-credit lane's entry gains the
      refund's cancellation (D14).
      Done. The same document's other statements of the lanes follow: the storefronts
      that settle against the payments double, the lanes `test-e2e` runs, which it
      counted as three, and the inference lane's profile, which it said serves no
      payment scenario.
- [x] 12.3 In `docs/operator-handbook.md`, a new "A reversed API-family purchase",
      after "What each dispute outcome shows". It explains that the storefront
      cancels a wholly reversed purchase's unused allowance and records it, that a
      partial reverse changes no allowance, and that the cancelled grant's quota
      stays committed until the seller increases the quota resource (D2, D4). It
      says where the seller reads what a reversal came to: the storefront's stage
      event log, `GET /api/v1/system/events` filtered by `negotiation_id`, as
      `reversal_cancelled` or `reversal_nothing_issued` (D5, 09 F5).
      Done. A route's quota resource is refused at the capacity route, so the increase
      is written as the route's `capacity.units`. The section also says that a
      refund cancels within its own request, what a reversal during issuance and a
      refund from before the reversal record show, how to step the pass and read its
      counts, that the event log is best effort, and that only an
      inference key's ledger shows its buyer the figure, since API credits keeps none.
- [x] 12.4 Verification point: `make check-doc-citations
      CHANGE=settle-inference-through-arkhai-payments` and `change-workflow run
      pre-commit settle-inference-through-arkhai-payments`. End-to-end: none; the
      section is documentation only.
      The citation check passes, and pre-commit fails only at the skills check, as in
      the sections before. Its inert paths run no suite. End-to-end as planned: none.

Handoff: three permanent capability documents still describe the inference storefront
as settling through Alkahest alone, or omit it: `test-compatibility`'s companion and
the `configuration.md` of `settlement-configuration` and of `storefront-publication`.
13.9 names each.

## 13. Closeout

This section follows `arkhai-change-workflow`'s guidance, "Closeout", in that
guidance's order, with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts).
Closeout changes documentation only; a part needing a code edit returns the change
to implementation.

- [ ] 13.1 **Comment hygiene.** Run `change-workflow check change-names
      settle-inference-through-arkhai-payments`, `change-workflow check
      task-references settle-inference-through-arkhai-payments` and `make
      check-comment-hygiene`.
- [ ] 13.2 **Import placement.** Every import that sections 1–12 and their review
      rounds added is at module level, or its note records why not.
- [ ] 13.3 **Documentation compliance.** Re-check D1–D15 against the placement
      rules and the destinations 13.9 names. The deltas and the documents of
      section 12 state current behaviour and record no decision history.
- [ ] 13.4 **Narrative compression.** Shorten the notes of sections 1–12 and their
      review rounds to what a later reader needs.
- [ ] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s "Goal 10 — Sell
      metered inference as its own market domain", remove the gap row "Inference
      settles only through Alkahest, so a buyer cannot pay by card". Absorb its
      result into the goal's current state: a card purchase that is once only and
      held through its dispute window, a buyer's case carrying its usage reports,
      and a whole reversal cancelling the purchase's unused allowance. Then correct
      what the change makes false or incomplete in the other goals (27 F1):
      - Goal 8's gap row "Servicing API-credit disputes": narrow it to the seller's
        half still missing — evidence store, `watch` and respondent — for API
        credits and inference alike. Remove from it the missing buyer filing path,
        the undecided effect of a reversing ruling on issued credits, and the
        statement that the buyer client offers no filing.
      - Goal 8's gap row "No buyer command files a dispute case on a running deal":
        limit it to the compute domains, since the api family's `dispute` files
        one.
      - Goal 8's current state, "Every pipeline run settles the once-only payment
        scenarios": add inference.
      - Goal 5's current state: the inference storefront among those that carry the
        acceptance hold and ship it at 0, and, beside the API-credit storefront,
        among those that do not cap its duration.
      - Goal 6's current state: inference among the compositions that register both
        `alkahest.v1` and `arkhai.payments.v1`.

      Name the updates in the design-promotion record.
- [ ] 13.6 **Campaign index currency.** In `openspec/changes/README.md`, set this
      change's row to status `in closeout` and rewrite its notes. Remove
      `meter-inference-usage`'s unowned row on the buyer's record of a usage report,
      which D10 closes. Keep the unowned row on a cancelled grant's committed quota
      (03 F8) and the one on what a filing carries (21 F2, 27 F2). Leave the goal's graph lines unchanged, since dependents are released
      at archive cleanup. Run `make check-change-index`, and name the update in the
      design-promotion record.
- [ ] 13.7 **Packaging.** Run `make check-packaging`, then `make
      check-architecture-change CHANGE=settle-inference-through-arkhai-payments`;
      the change owns no architecture row. Run `make check-agent-skills` only if
      the change touched `.agents/`, `.claude/` or `.codex/`.
- [ ] 13.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run. The scenarios that exercise the change are `e2e_inference_payment_deal`
      and `e2e_credits_payment_deal`; `e2e_inference_deal` and `e2e_credits_deal`
      are the unchanged ones.
- [ ] 13.9 **Promotion.** Write each destination below, and complete the
      design-promotion record in `design.md` for each of D1–D15:
      - `openspec/specs/api-family/architecture.md`:
        - "Conceptual model": first-in-first-out lots, the free allowance and a
          grant's cancellation (D3, D4);
        - "Mechanism stages": the reversal pass, its paging, the read before a
          delivery starts and why a failed one does not hold it up, the
          whole-or-partial rule, the reversal record and the stage events it reports,
          the refund's cancellation, the once-only clause check and the `dispute`
          command, with its sync before a new filing, the pages and seconds that
          sync is bounded by, and what a storefront that gives no reports costs it
          (D1, D2, D5, D9, D10, 21 F1, 27 F2);
        - the table of distributions: the `contracts` row's storefront routes and
          models, which the usage-report read joins (D10);
        - "A buyer's key reads": the `cancelled` amount of the key read's `ledger`
          (D6), the owner's read of a key's usage reports, and the copy the buyer
          keeps and verifies (D10);
        - "Current limits": a cancelled grant's quota stays committed (D4); "A buyer
          holds no signed usage report" removed (D10).
      - `openspec/specs/inference/architecture.md`:
        - "Role composition over the family kit": both mechanisms, the dispute
          policy, `check-payments` and the verifying payment stage (D7, D8);
        - "Current limits": the Alkahest-only limit removed (D7), and "A buyer keeps
          no record of its metered requests" (D10).
      - `openspec/specs/api-credits/architecture.md`, "Payment composition and
        recovery": replace "Consequences of reversing already-issued credits are
        unspecified" and the sentence that API-credit roles compose no buyer
        case-filing path (D2, D10, D12).
      - `openspec/specs/settlement-configuration/`: `[inference].payer_account` beside
        `[vms]` and `[apicredits]` in `architecture.md`, "Registration and
        ownership", and in `configuration.md` (D8), where "The storefront payments
        check" also gains `inference-storefront check-payments` and "Dispute authority
        preferences" the inference roles (D7, D8). `spec.md` needs no change: the
        inference specification states the setting.
      - `openspec/specs/storefront-publication/configuration.md`, "The acceptance
        hold": replace "the inference storefront settles through Alkahest alone and
        composes no hold" with what its payments stage composes (D7), and add the
        inference storefront to the section's next paragraph, which names the
        API-credit storefront alone as holding for Arkhai payments deals only and at
        the configured value (27 F1).
      - `openspec/specs/storefront-publication/architecture.md`, "Arkhai payment
        options": inference among the domains whose publication composes
        `arkhai.payments.v1` clauses (D7), and "its roles compose no watch or buyer
        case filing" reduced to the watch, for API credits and inference (D10,
        27 F1).
      - `openspec/specs/market-composition/architecture.md`, "Agreement-based payment
        composition": inference among the sellers that load the mandate and verify
        the receipt before they issue (D7, 27 F1).
      - `openspec/specs/deal-lifecycle/architecture.md`, "Current limits": replace
        "Reversal consequences for already-issued credits are unspecified" (D2,
        D12), and reduce the sentence before it to the evidence, watch and
        respondent that API-credit and inference roles do not compose, since their
        buyers file cases (D10, 27 F1).
      - `openspec/specs/test-compatibility/architecture.md`: "The in-lane payments
        double", the inference lane among those that run one; "Current limits", the
        API-credit and inference lanes' payment scenarios hold their storefront's loops
        (D14).
      - `docs/development/ARCHITECTURE.md`, "Settlement servicing": a whole
        reversal cancels the purchase's unused allowance, a partial reverse leaves
        it, and the ruling sets the money (D2, D12). "Capacity reservation", step 2:
        the bare-metal storefront alone places no hold; the inference storefront
        places one for an Arkhai payments deal where its operator configures it (D7,
        27 F1).
      - `docs/development/DEPLOYMENT_AND_CONFIG.md` and
        `docs/development/TESTING.md`, as section 12 wrote them (D7, D14).
      - The archive (13.12) merges the spec deltas into
        `openspec/specs/{inference,api-family,deal-lifecycle}/spec.md` (D4, D5, D6,
        D9, D10 and the requirements of D1–D3 and D7–D8).
      - D11, D13 and D15 have no permanent destination, as the proposal records.

      None of the touched capabilities has an `index.md`, and the change adds no
      capability, so `openspec/specs/README.md` is unchanged. Run `make
      check-spec-index CHANGE=settle-inference-through-arkhai-payments`.
- [ ] 13.10 **Guidance placement.** The plan adds no guidance edit. Confirm the
      change made none, or read each edit against the layer test and adjacency and
      record the reading. Then run `make check-guidance` and `change-workflow check
      guidance settle-inference-through-arkhai-payments`.
- [ ] 13.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=settle-inference-through-arkhai-payments` and `make check-citations
      CHANGE=settle-inference-through-arkhai-payments`, with every citation
      resolved. Then run `change-workflow openspec validate
      settle-inference-through-arkhai-payments --strict`.
- [ ] 13.12 **Archival.** Run `change-workflow openspec archive
      settle-inference-through-arkhai-payments -y`, which merges the deltas. Then
      read each permanent `spec.md` it touched against the shipped code, and fix
      there any text that falls short of the code. Four requirements no delta
      carries name VM, bare metal and API credits where inference does the same; read
      each against the code and add inference (27 F1):
      - `openspec/specs/settlement-servicing/spec.md`, "Negotiation-scoped payment
        settlement converges";
      - `openspec/specs/storefront-publication/spec.md`, "Payment publication
        discloses mandate policy";
      - `openspec/specs/buyer-orchestration/spec.md`, "Payment buyers preserve
        accepted state";
      - `openspec/specs/test-compatibility/spec.md`, "The in-lane payments double
        mirrors the service and proves its engine's surface", its scenario "A lane's
        once-only payment scenario runs" included.

      Then run `change-workflow openspec validate --specs --strict`.
