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
      Holds: the branches are in this one, and the specification carries all three
      requirements.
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
      Done. Three `api-family` requirements state what a cancellation changes and are
      MODIFIED: "A buyer reads its own keys through its storefront", "The buying
      library reports a principal's keys" and "A key's grant is a spending allowance
      enforced at admission". The `inference` and `deal-lifecycle` deltas already
      matched.
- [x] 1.3 Verification point: `change-workflow openspec validate
      settle-inference-through-arkhai-payments --strict` and `change-workflow run
      pre-commit settle-inference-through-arkhai-payments`. End-to-end: none; the
      section changes specifications only.
      Passes but for the `skills` check, which fails on this branch without the
      change: `.codex/skills` has no link to
      `.agents/skills/engineering-guidance-intake`.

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
      Done. `test_declarations.py` (unit) pins the role and the retry; the contracts'
      `test_models.py` (unit) holds the body and answer against the recorded surface,
      extended by this route. `test_route_document.py` does not touch it.
- [x] 2.2 Append `grant_cancellations` to the authority's chain: one row per grant,
      with its reason, its reference, the cancelled amount stored as the pricing
      change's D10 stores a balance, and the time (D4, D13). Verify with
      `domains/api/authority/tests/integration/test_migrations.py` and
      `domains/apicredits/service/tests/integration/test_migrations.py` (library
      integration, migration chain). The second runs from the service's
      `tests/fixtures/v0_3_0_floor`, through the chain as `marketplace-v0.4.0`
      released it, to the new head, with every released row unchanged.
      `20261215_001_grant_cancellations`, additive and empty. Both suites pass: every
      released row keeps its value, and two released grants are cancelled by the rule.
      Listed in `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup".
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
      Done. The purchases, examples and adjustments are in `test_keys_service.py`, the
      cases with a live hold in `test_metering.py` (library integration), and the
      races in a new `test_cancellation_interleavings.py` (concurrency). An expired
      hold lapses before the figure is derived.
- [x] 2.4 Serve the route at the authority (`routes.py`, `route_services.py`), and
      give the typed client `cancel_grant(fulfillment_id, reason=…, reference=…)`
      (D4). Verify with `domains/api/authority/tests/integration/test_routes.py`
      (application integration through the typed client): a seller cancels and
      reads the answer; a repeat returns the same answer; an unknown grant is
      refused; a buyer principal is refused. Also verify with
      `domains/api/client/tests/integration/test_scripted_authority.py` (library
      integration).
      Done. The application integration is a new
      `domains/apicredits/service/tests/integration/test_grant_cancellation.py`,
      through the typed client, since the authority's `test_routes.py` runs no
      application; the retry after a later write is in that service's
      `test_double_dispatch.py`. Both services' `keys_controller.py` bind the route,
      and `test_metering_routes.py` (application integration) calls inference's around
      a request in flight.
- [x] 2.5 Verification point: `make -C domains test-api`, which runs the
      contracts', client's and authority's suites; `make -C domains
      test-apicredits`, for the service's migration chain; and `make
      check-packaging`. End-to-end: none in this
      section. `e2e_credits_payment_deal` exercises the route from section 6.
      All three pass, as does `make -C domains test-inference`. Pre-commit's `make
      test` stops on macOS at the bare-metal IaC suite, which reads Linux's `/proc`.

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
      `20261215_001_payment_reversals`, which also adds `reversals_open` to the
      evidence (design, "Implementation findings"). Both suites pass; the second shows
      a `refunded` and a `refunding` purchase closed to the reversal record. Listed in
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup".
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
      Done, on `SettlementRepository`, under `StorefrontSQLiteClient`'s names. The
      file covers both orders, a start arriving while the reversal holds its
      transaction, and a reversal recorded just before the start's write, each library
      integration against SQLite.
- [x] 3.3 Verification point: `make -C domains test-api-selling` and `make -C
      domains test-apicredits`. End-to-end: none in this section; section 6's
      `e2e_credits_payment_deal` runs it.
      Both pass, as does `make -C domains test-inference`. End-to-end: as planned.

Corrected in section 4: a failed issuance's reversal is resolved by the authority's
refusal of the grant, not by the storefront, since a failure can leave a grant
standing.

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
      Done. The pass is `reconcile_reversals_once`, reported beside the settled deals
      as `reversals_attempted` and `reversals_failed`. `test_reversal_pass.py` covers
      the ten scenarios through the family's typed client, and a purchase held by an
      open extension past its hold's end. The settle also reads the payment's record
      before a delivery that has not started, and a record it cannot read holds no
      delivery up. `cancel_unused_allowance` is in `arkhai_api_selling.issuance`, with
      its cases in `domains/api/selling/tests/unit/test_issuance.py` (unit).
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
      Done. The refund cancels as it returns, and the next pass finishes a
      cancellation the credits authority did not answer. An issuance that fails while
      a refund overtakes it is recorded `failed`, so the refund's reversal resolves,
      and a whole reversal that blocked issuance answers the buyer's settle
      `refunded`; each has a case. The credits authority is a fake here, so the
      authority's route is section 2's to prove. `test_payment_recovery.py` passes
      unchanged.
- [x] 4.3 Verification point: `make -C domains test-api-selling-arkhai-payments`
      and `make -C domains test-apicredits`. End-to-end: section 6's
      `e2e_credits_payment_deal`.
      Both pass. End-to-end: as planned. `arkhai-api-selling-arkhai-payments` is
      0.2.0.

Deferred: a purchase refunded while its issuance's outcome is unknown, where no grant
ever commits, is asked about at each pass; an unowned row in
`openspec/changes/README.md`.

Review 09's fixes: the delta states the settle's read and its exception for an
unreadable record (F1); both storefronts' refund route descriptions say the unused
allowance is cancelled (F2); a duplicated copy of tests is deleted (F3); a resolved
reversal is reported as `reversal_cancelled` or `reversal_nothing_issued` (F5), held
by `test_reversal_pass.py` (library integration) and `test_payment_settlement.py`
(application integration). F4 is declined, with its reason in the design. `make -C
domains test-api-selling-arkhai-payments test-apicredits test-inference` passes.

Review 21's F4: `test_reversal_pass.py` holds the deposit exception: while the deposit
cannot be made the settle is refused 503 and delivers nothing, and a later one
deposits and delivers.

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
      Done, as `refuse_periodic_terms`, which that check calls and the payment stage's
      `validate_configuration` calls at startup over every clause the configuration
      states. Also touches `stage.py`, `arkhai_api_selling.offers.stated_clauses`
      (unit case in `domains/api/selling/tests/unit/test_offers.py`), and the
      API-credit storefront's `container.py` and `utils/config.py`.
- [x] 5.2 Verify that the refusal stops an API-credits storefront at startup.
      Verify with a case in
      `domains/apicredits/storefront/tests/integration/test_store_open.py`
      (application integration): "A clause states a recurring preset" and "A clause
      states a period", each refused naming the term before any request is served.
      Inference's case is section 7's.
      Done. Each is refused before the database is opened, whether an offer or
      `pricing.settlements` states the clause, and the same clause without the term
      starts.
- [x] 5.3 Verification point: `make -C domains test-api-selling-arkhai-payments`
      and `make -C domains test-apicredits`. End-to-end: none; a refused
      configuration publishes nothing a scenario could buy.
      Both pass, as does `make -C domains test-api-selling`. End-to-end: as planned.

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
      Done. `market credits keys` reads 2 before the refund, with one of three credits
      spent, and 0 after it, and the sample app answers the key 402. The module holds
      the storefront's loops, so the zero is the refund request's own. Run locally:
      both API-credit scenarios pass (5 passed).
- [x] 6.2 Confirm compatibility (D13).
      `domains/apicredits/storefront/tests/integration/test_compat_baseline.py`
      (application integration) still passes with the baseline unchanged: the
      buyer's wire and the middleware are untouched, and the only additions are the
      two migrations and the route.
      Passes. The storefront's recorded `schema.json` and `openapi.json` gain section
      3's migration and the refund route's description, and section 2 re-recorded the
      credits service's and the contracts'; nothing else differs. Two behaviours reach
      API credits that the baseline does not show: a refund cancels unused credits,
      and a periodic payment clause refuses startup.
- [x] 6.3 Verification point: `make -C domains test-apicredits` and the API-credit
      lane. End-to-end: `e2e_credits_payment_deal`, which now cancels on refund;
      `e2e_credits_deal`, unchanged.
      Both pass, and end-to-end as planned. `make test-e2e-unit` needs Linux's
      `AF_PACKET` for `test_vm_guest_isolation.py` and two lane-hold checks; without
      them 1718 pass on macOS.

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
      Done as planned. A new `test_registry_dispute_authorities.py` (application
      integration) proves the dispute policy: startup reads the registry's recommended
      authority, and the payment option names it. `published-packages.md`'s row gains
      the storefront's three dependencies.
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
      Done. `test_payment_settlement.py` holds the three cases (application
      integration), and `test_startup_refusal.py` refuses `recurring` and `period`,
      each stated by an offer and by the defaults. Two differences: the clauses are in
      `USD/6`, the one asset the payments service admits, and the full stack's example
      clause is a comment, since that stack runs no payments service (design,
      "Implementation findings").
- [x] 7.4 Verification point: `make -C domains test-inference-storefront` and `make
      check-packaging`. End-to-end: section 11's `e2e_inference_payment_deal`;
      `e2e_inference_deal`, unchanged.
      Both pass, the storefront's suite at 170 tests with the fix below.

Done here rather than in 11.1, so the lane starts at this commit: the lane
storefront's payments configuration, its wait for the double and its lane CA, with
their static configuration tests.

Outside the plan: `deterministic-tests.md`'s row of storefront loops, which left out
the inference storefront's `payment-reconciliation`; and, with record 22's fix (O1),
which moved every example to `USD/6`, `docs/seller-quickstart.md`'s VM payments
clause, whose hourly rate is in major units.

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
      Done as planned, with the hook written once for both stages. All unit:
      `test_verification_hook.py` runs every hook case over both mechanisms. Admitted,
      the proposal is paid from `[inference].payer_account`; refused, there is none,
      and the library negotiates, and so approves a mandate, only for a proposal.
- [x] 8.2 Verification point: `make -C domains test-inference-buyer` and `make
      check-packaging`. End-to-end: section 11's `e2e_inference_payment_deal`.
      Both pass.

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
      Done with no column and no migration: the ledger reads the cancellation from the
      reversal record. `test_usage_ledger.py` (library integration) holds the scenario
      at its amounts, several purchases on one key, an amount past 64 bits, and a
      reversal not yet answered; inference's `test_payment_settlement.py` (application
      integration) reads the amount the running inference service cancelled.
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
      Done, with the route declared in `storefront_routes.py`, beside the key read.
      Each marking and refusal is in `test_route_services.py` (unit), the paging in
      `test_usage_ledger.py` (library integration), and the bytes against the running
      service's own answer in `test_usage_reports_read.py` (application integration).
      The delta gained the refusal of an unowned key and the mark of a report naming
      no readable key.
- [x] 9.3 Verification point: `make -C domains test-api-selling` and `make -C
      domains test-inference-storefront`. End-to-end: section 11's
      `e2e_inference_payment_deal`.
      Both pass: 450 and 170 tests.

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
      Done, in a new `usage_reports.py`; a domain contributes its verifier,
      `verify_usage_report`. `test_report_sync.py` (library integration) covers the
      scenario, a later refusal to relay, a relay unreachable, signed by another or
      malformed, the page bound, reports altered or of another key, positions out of
      order, and a domain with no verifier. `test_keys.py` (unit) shows `cancelled`.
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
      Done, with one difference: the command takes a filer by dispute interface, since
      the mediation kit may not enter `buying-arkhai-payments` (design,
      "Implementation findings"). `test_dispute.py` (library integration, the real
      mediation adapter against `MediationContractFake`) covers the planned cases, a
      repeat after an accepted answer, a refused filing replaced, a lost refusal, and
      a case the run log does not hold. No test here files through a buyer's own
      command; section 11's scenario does.
- [x] 10.3 Verification point: `make -C domains test-api-buying
      test-api-buying-arkhai-payments test-inference-buyer test-apicredits` and
      `make check-packaging`. End-to-end: section 11's
      `e2e_inference_payment_deal`.
      All pass, as do the inference service's and storefront's suites.

Fixes of implementation review 21:

- **F1.** A new filing first reads the key at its storefront and syncs that key alone,
  each at most 60 seconds in all; whatever the storefront answers, the case is filed,
  with a note (the design's D10). A sync keeps no page holding a value canonical JSON
  cannot carry. The command states how many signed reports the filing carries. A repeat
  sends the recorded bytes and asks the storefront nothing. `test_dispute.py` (library
  integration) covers each, and nine ways a storefront gives no reports.
- **F2.** No change: the limit is an unowned row in `openspec/changes/README.md`.
- **F3.** A sync names the positions refused and missing, and no longer counts a
  missing run as a report kept. It still goes on after a missing run: the storefront's
  ledger never reads an earlier position again, so asking again recovers nothing.
- **F5.** `open_mediation` is in `kit/arkhai-mediation` (0.5.0), with its test, and
  each buyer passes the kit's. The buyers' copies, their tests and the dependencies
  those brought are gone, and the 20 locks naming the kit are relocked.

Evidence: `test-api-buying` 122 passed, `test-api-buying-arkhai-payments` 42,
`test-inference-buyer` 39, the mediation kit 143, and `test-apicredits` 27, 181, 324,
75 and 13; `make check-packaging`, `check-architecture`, `check-locks` and
`check-version-bumps` pass.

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
      Done, over the storefront half section 7 did. `test_lane_compose.py` also holds
      every lane's target to checking its storefront's payments access before its
      scenarios, and `test_lane_env.py` holds the seller's key to its file (static
      configuration tests).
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
      Done, in `USD/6`, in six stages with the storefront's loops held. The balance is
      unchanged by the ruling until the reconciliation cycle is stepped, and is then
      exactly what the second purchase bought, which still answers a request. Run
      locally (system): both inference scenarios, 7 passed.
- [x] 11.3 Verification point: the unit suites of 11.1 and the inference lane.
      End-to-end: `e2e_inference_payment_deal`, added here; `e2e_inference_deal`,
      unchanged. Helm: the inference chart is `chart-inference-domain`'s, and no
      `HELM_SCENARIOS` entry serves either scenario.
      The unit suites pass but for the two lane-hold checks that need Linux's
      `AF_PACKET`. `e2e_inference_deal` keeps its stages; what it shares moved to the
      lane's `conftest.py`. End-to-end as planned.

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
      Done. The settings themselves are in `settlement-configuration`'s
      `configuration.md`.
- [x] 12.2 In `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)": the inference lane's entry gains `check-payments` and
      `e2e_inference_payment_deal`, and the API-credit lane's entry gains the
      refund's cancellation (D14).
      Done, with that document's other statements of the lanes.
- [x] 12.3 In `docs/operator-handbook.md`, a new "A reversed API-family purchase",
      after "What each dispute outcome shows". It explains that the storefront
      cancels a wholly reversed purchase's unused allowance and records it, that a
      partial reverse changes no allowance, and that the cancelled grant's quota
      stays committed until the seller increases the quota resource (D2, D4). It
      says where the seller reads what a reversal came to: the storefront's stage
      event log, `GET /api/v1/system/events` filtered by `negotiation_id`, as
      `reversal_cancelled` or `reversal_nothing_issued` (D5, 09 F5).
      Done. The increase is written as the route's `capacity.units`, since a route's
      quota resource is refused at the capacity route.
- [x] 12.4 Verification point: `make check-doc-citations
      CHANGE=settle-inference-through-arkhai-payments` and `change-workflow run
      pre-commit settle-inference-through-arkhai-payments`. End-to-end: none; the
      section is documentation only.
      Passes but for the `skills` check of 1.3. End-to-end as planned: none.

## 13. Closeout

This section follows `arkhai-change-workflow`'s guidance, "Closeout", in that
guidance's order, with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts).
Closeout changes documentation only; a part needing a code edit returns the change
to implementation.

- [x] 13.1 **Comment hygiene.** Run `change-workflow check change-names
      settle-inference-through-arkhai-payments`, `change-workflow check
      task-references settle-inference-through-arkhai-payments` and `make
      check-comment-hygiene`.
      Done: the three checks pass. Every comment the change added was read: none tells
      history or names a change, a review or a migration that introduced it.
- [x] 13.2 **Import placement.** Every import that sections 1–12 and their review
      rounds added is at module level, or its note records why not.
      Done. One import the change added to production code is local, in
      `domains/inference/storefront/src/inference_storefront/cli.py`, and a comment
      beside it says why: settings resolve on first import, after `--config` is read.
- [x] 13.3 **Documentation compliance.** Re-check D1–D15 against the placement
      rules and the destinations 13.9 names. The deltas and the documents of
      section 12 state current behaviour and record no decision history.
      Done. Each decision has the destination the design's promotion record names, and
      the sweep for text the change made incomplete found three documents 13.9 does
      not list: `openspec/specs/buyer-orchestration/architecture.md`,
      `openspec/specs/settlement-servicing/architecture.md` and
      `docs/buyer-quickstart.md`. They are corrected.
- [x] 13.4 **Narrative compression.** Shorten the notes of sections 1–12 and their
      review rounds to what a later reader needs.
      Done. The reasons worth keeping are in the design's "Implementation findings".
- [x] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s "Goal 10 — Sell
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

      Done, as listed. Goal 10's current state carries the result; Goals 5, 6 and 8
      and Goal 8's two gap rows are corrected.
- [x] 13.6 **Campaign index currency.** In `openspec/changes/README.md`, set this
      change's row to status `in closeout` and rewrite its notes. Remove
      `meter-inference-usage`'s unowned row on the buyer's record of a usage report,
      which D10 closes. Keep the unowned row on a cancelled grant's committed quota
      (03 F8) and the one on what a filing carries (21 F2, 27 F2). Leave the goal's graph lines unchanged, since dependents are released
      at archive cleanup. Run `make check-change-index`, and name the update in the
      design-promotion record.
      Done. `make check-change-index` and `change-workflow check index` pass. The
      unowned row on an endless `observed` reversal stays too.
- [x] 13.7 **Packaging.** Run `make check-packaging`, then `make
      check-architecture-change CHANGE=settle-inference-through-arkhai-payments`;
      the change owns no architecture row. Run `make check-agent-skills` only if
      the change touched `.agents/`, `.claude/` or `.codex/`.
      Done, at `fb2294d11`, through `change-workflow run pre-archive`: both pass, and
      the change owns no architecture row. `make check-agent-skills` is not needed:
      the change touched none of those directories.
- [x] 13.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run. The scenarios that exercise the change are `e2e_inference_payment_deal`
      and `e2e_credits_payment_deal`; `e2e_inference_deal` and `e2e_credits_deal`
      are the unchanged ones.
      Done. `reviews/26-validation.md`, at `ee93b79a6`, the commit the pre-closeout
      review read; later commits touch inert paths alone. Pipeline run 49565247869
      succeeded: `test-e2e-inference` 7 passed (`e2e_inference_deal`,
      `e2e_inference_payment_deal`), `test-e2e-apicredits` 5 passed
      (`e2e_credits_deal`, `e2e_credits_payment_deal`). Helm passed, and runs neither
      payment scenario. The local run is the owner's waiver, on macOS. No section owed
      an observation to validation.
- [x] 13.9 **Promotion.** Write each destination below, and complete the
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

      Done. Every destination is written but the specifications the archive merges,
      and the promotion record names each decision's. `make check-spec-index` passes.
      `settlement-configuration/spec.md` does need an edit: it lists the payer
      settings, so 13.12 adds inference's.
- [x] 13.10 **Guidance placement.** The plan adds no guidance edit. Confirm the
      change made none, or read each edit against the layer test and adjacency and
      record the reading. Then run `make check-guidance` and `change-workflow check
      guidance settle-inference-through-arkhai-payments`.
      Done. The change edited two guidance files, both in this repository's layer:
      `deterministic-tests.md`'s row of storefront loops (section 7) and
      `published-packages.md`'s dependency rows for the two buyers' and the
      storefront's packages. Each is a fact about this repository in the table that
      already holds its kind, so neither moves. Both checks pass.
- [x] 13.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=settle-inference-through-arkhai-payments` and `make check-citations
      CHANGE=settle-inference-through-arkhai-payments`, with every citation
      resolved. Then run `change-workflow openspec validate
      settle-inference-through-arkhai-payments --strict`.
      Done; all pass. The two citation checks read the change's documents, so each was
      also run over the whole repository. That found the `api-family` companion naming
      the change index, from before this change, which is corrected, and five
      unresolved paths in `kit/policy/src/market_policy/policy-making.md`, which this
      change does not touch.
- [x] 13.12 **Archival.** Run `change-workflow openspec archive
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

      Done. The archive merged five added and three modified `api-family`
      requirements, two added and one removed `inference` requirement, and one
      modified `deal-lifecycle` requirement, each as its delta states it. Inference is
      added to the four requirements above, its payment scenario having one of its own
      in `test-compatibility`, and to four more that left it out:
      `storefront-publication`'s "Domain payment publication respects domain
      capacity", `buyer-orchestration`'s "An approved payment deal is handed off by
      its domain's route", `settlement-configuration`'s "Payment accounts come from
      domain input and the accepted option", and `deployment-state`'s "A storefront's
      secrets reach it through its secret overlay". The hand-off requirement also
      named the typed client's `settle_agreement` where the api family's buyers send
      the settle request themselves, and says what they send. Strict validation of
      every specification passes.
