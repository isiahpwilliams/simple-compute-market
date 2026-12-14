# Tasks

The design's implementation cadence is one round of sections 1–4, then
closeout. Sections run bottom-up through the package layers: the selling
library, its two mechanism stages, the storefront compositions with the
migration, then the buyer.

## 1. Re-delivery in the selling library

Delivers the selling library's owner-read re-delivery and its refusals, and
stops the library writing or reading a stored secret (D1, D2, D3, D6; `api-family`
"A storefront keeps no bearer secret and re-delivers it from the authority").
Touches `domains/api/selling/src/arkhai_api_selling/issuance.py` and
`settlement_store.py`, and, only if they are absent, the two refusal codes in
`domains/api/contracts`. `PrivateResultRepository` and its composition field stay
in place, unused, until section 3 removes them with their storefront wiring.

- [x] 1.1 Declare the read's refusal codes (D3, D8). If
      `domains/api/contracts/src/arkhai_api_contracts/storefront_routes.py` exists
      when this section starts (`report-api-family-balances-to-buyers` landed
      first), import `KEY_AUTHORITY_UNAVAILABLE` and `KEY_AUTHORITY_REFUSED` from it.
      Otherwise create that module holding only those two constants, worded as
      that change's module words them (`key_authority_unavailable`,
      `key_authority_refused`), and take `arkhai-api-contracts`' minor bump
      (`docs/guidance/repository/package-versions.md`). Verify:
      `domains/api/contracts`' suite passes.
      Done: the module was absent, so this change declares the two constants
      alone; `arkhai-api-contracts` 0.6.0 → 0.7.0, `selling` requires
      `>=0.7.0`. `domains/api/contracts` 116 passed (unit).
- [x] 1.2 Make `fulfill` drop the secret where it receives it (D2, D6): its
      `tenant_credentials` carries no `secret`, and its `issuance` entry carries
      none. `persist_delivery` records the public result alone, with no
      `PrivateResultRepository` call and no `credentials_ref`.
      `settlement_store.save_issuance_progress` stops taking `credentials_ref`.
      `project_progress` reads recorded progress alone and never reads a private
      result or calls the authority. Verify: `domains/api/selling/tests/unit/test_issuance.py`
      and `tests/integration/test_persistence.py` and `test_stores.py`, amended so
      that a fulfilled delivery records no secret anywhere in the database and
      `project_progress` answers no `secret` (unit and library integration).
      Done: `fulfill` checks the public extension against the received secret,
      then keeps a secretless `issuance`; `persist_delivery` records the five
      public fields; `checkpoint` refuses a public result naming `secret`.
      Outside the plan (D6): a parse failure's message no longer quotes the
      parser's text, which can carry the secret. Unit (`test_issuance.py`) and
      library integration (`test_persistence.py`, `test_stores.py`: no byte of
      the secret in the database file; a non-owner read carries none and
      repeats nothing) pass.
- [x] 1.3 Add the re-delivery step, `redeliver`, to `arkhai_api_selling.issuance`
      (D1, D2, D3). Over a projected owner read it acts only when the delivery is
      `ready`, its evidence's key mode is `new`, and its public result names a
      `key_id`. It then repeats the issuance through the composition's authority
      client: the request `prepare_issuance_request` builds from the recorded
      evidence, with no capacity reservation and `ACCEPTED_RESULT_VERSIONS`. It
      checks the answer with `result_mismatch` and places the answer's secret,
      when it carries one, in the read's `tenant_credentials`, writing nothing.
      Refusals:
      - no readable answer (a transport failure, `5xx`, unparsable, or a
        mismatching answer) → `SettlementRefusal(503,
        "key_authority_unavailable: …")`;
      - a definite refusal, `route_not_registered` included →
        `SettlementRefusal(502, "key_authority_refused: <reason> …")`.

      `progress_result` takes whether it answers the owner and calls `redeliver`
      only when it does. Verify: new unit and library-integration cases in
      `domains/api/selling/tests/unit/test_issuance.py` against a stubbed
      authority client:
      - an unused key's `ready` read carries the rotated secret;
      - a used key's read carries none;
      - a top-up's, a `provisioning` and a `failed` read repeat nothing;
      - an unreachable authority answers `503 key_authority_unavailable`;
      - a mismatching answer answers `503`;
      - `route_not_registered` and `fulfillment_conflict` answer `502
        key_authority_refused` naming the reason;
      - two reads answered in turn carry two different secrets, the stub
        accepting only the later;
      - nothing is written in any case.

      Done: `redeliver(contributions, db, projected, *, owner, credits_client)`;
      `progress_result` requires `answers_owner` and `credits_client`. `503`: an
      unverified answer, an `AuthorityError` whose status decided nothing (0,
      408, 425, 429, `5xx`, shared with `fulfill`'s retry as `_unanswered`) other
      than `route_not_registered`, a parse failure, an `httpx.HTTPError`, or an
      answer `result_mismatch` refuses or naming another `key_id`; any other
      `AuthorityError` → `502 key_authority_refused: <reason>`. A delivery whose
      evidence names another principal is refused before the authority is asked
      (08 F4). Every planned case passes in unit `test_issuance.py`; library
      integration `test_stores.py` (real SQLite) shows the owner read's secret
      and every row of every table unchanged on success, a used key, `503` and
      `502`.
- [x] 1.4 Bump `arkhai-api-selling`'s minor version (D8) and run `make lock`
      (`hooks.after-functional-change`). Verify: the version-bumps check in
      `change-workflow run pre-commit deliver-api-family-keys-without-storing`.
      Done: 0.8.0 → 0.9.0; locks moved; the version-bumps check passed.
- [x] 1.5 Verification point: `domains/api/selling`'s whole suite (unit and
      library integration) and `domains/api/contracts`' pass, and
      `change-workflow run pre-commit deliver-api-family-keys-without-storing`
      reports no failure of this change's.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` buy a new key and call the route with the secret the
      buyer's `ready` read carried, which is now re-delivered. No scenario reads a
      refusal; none is owed, since the integration cases prove them.
      Done: `domains/api/selling` 395 passed, `domains/api/contracts` 116.
      Test-before at `981a3b644` failed (`test_stores.py`, `test_persistence.py`,
      and `test_issuance.py` at collection). The pre-commit's `make
      check-repository` passed; `make validate-local` stops at the Linux-only
      bare-metal `iac` suite on the macOS host, and the skills check fails on
      the missing Codex link to the engineering-guidance-intake skill, as at
      planning and on the landing branch. End-to-end as planned; no `Owed by
      validation:` line.

## 2. The mechanism stages' owner reads and the park

Delivers which calls re-deliver under each mechanism and the park's recovery (D2,
D4, D6; `api-family` "Escrow delivery is retried without repeating an effect";
`api-credits` "Payment progress and credentials remain separate"). Touches
`domains/api/selling-alkahest/src/arkhai_api_selling_alkahest/stage.py` and
`domains/api/selling-arkhai-payments/src/arkhai_api_selling_arkhai_payments/service.py`
and `stage.py`.

- [x] 2.1 Escrow stage (D2, D4, D6):
      - `settle` and `status` answer the owner, so they pass it to
        `progress_result` and re-deliver.
      - `keep_credential` records the delivery's public record (key id, address
        issued, balance) as `provisioning` progress, with no secret, before the
        park commits.
      - A read of a parked delivery answers `provisioning` with no secret and
        repeats nothing, since only a `ready` delivery re-delivers.
      - `deliver_prepared`'s guard against issuing while parked stays.
      - `FulfillmentOutcome.private_result` is `None`.

      Verify: `domains/api/selling-alkahest/tests/integration/test_delivery.py`
      amended and extended (library integration):
      - an unknown attestation outcome parks with no secret recorded, and a buyer
        read answers `provisioning` without one and repeats no issuance;
      - after an operator's resolution, the re-drive makes the delivery `ready`
        and the first read carries a re-delivered secret;
      - no settlement outcome carries a secret.

      Done: the park's step is `keep_public_record`. `test_delivery.py` (library
      integration: stage, selling library, real SQLite; authority and escrow
      contract doubled) 42 passed: the parked read (202 `provisioning`, no
      secret, no repeat); the first read after resolution carrying the
      authority's last secret; the uncertain issuance and both stopped-process
      cases keeping the public record and no secret's bytes in the file; every
      `private_result` `None`. The resolution is set up from its result
      (design, "Implementation notes").
- [x] 2.2 Payment stage (D2): `PaymentSettlementService.settle` takes from its
      caller whether it answers the owner and re-delivers only then. The settle
      and status routes (`stage.py`'s `settle`, `status` through `self.settle`)
      say they do, and `reconcile_once` says it does not, so a reconciliation
      that completes an issuance repeats none. Verify:
      `domains/api/selling-arkhai-payments/tests/unit/test_stage.py` extended
      (unit, over a stubbed authority):
      - a reconciliation completing a new key's issuance makes no repeat;
      - the buyer's later status read repeats once and carries the secret the
        stub accepts;
      - a buyer's inline settle that issues answers with a re-delivered secret.

      Done, at library integration rather than unit, since only a real
      database shows the reconciliation's issuance leaves no secret in the
      file: `domains/api/selling-arkhai-payments/tests/integration/test_settlement.py`
      (stage, settlement service, selling issuance, migrated SQLite; receipt
      checks and authority doubled), 12 passed with the unit tests. Cases: the
      reconciliation issues once; the status read repeats once under the same
      digest with the accepted secret; an inline settle answers with the second
      rotation's secret; an unanswered repeat refuses the status read `503`
      after exactly one repeat (`RedeliveryRefusal` is re-raised; design,
      "Implementation notes"). Test-before at `981a3b644`: all three planned
      cases failed, base making no repeat.
- [x] 2.3 Bump `arkhai-api-selling-alkahest` and
      `arkhai-api-selling-arkhai-payments` minor versions (D8) and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.
      Done: `arkhai-api-selling-alkahest` 0.3.0 → 0.4.0,
      `arkhai-api-selling-arkhai-payments` 0.1.0 → 0.2.0, each requiring
      `arkhai-api-selling>=0.9.0`; their test groups declare what the tests
      import. Locks moved; the version-bumps check passed.
- [x] 2.4 Verification point: `domains/api/selling-alkahest` and
      `domains/api/selling-arkhai-payments` suites pass (unit and library
      integration), with `domains/api/selling`'s.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle through the
      escrow stage, and `e2e_credits_payment_deal` through the payment stage,
      including its run-log re-drive after the key was used, which now carries no
      secret. No scenario parks an obligation or runs a reconciliation that issues;
      none is owed, since the integration and unit cases prove them.
      Done: 42, 12 and 395 passed. Test-before at `981a3b644`:
      `test_delivery.py` 6 failed, `test_settlement.py` 3 failed. The
      pre-commit as in 1.5. End-to-end as planned, corrected: the payment
      scenario's re-drive after use is the buyer's `ready` read, which the
      authority answers with no secret. No `Owed by validation:` line.

## 3. The storefronts, the migration and the recorded digest

Delivers the removal of every stored secret and of its carriers from both
api-family storefronts (D5, D6), and holds the request digest of a released
delivery (D1). Implements `api-credits` "An upgraded storefront holds no stored
secret" and `api-family` "A recorded delivery reproduces its request digest". It
also reaches the running application through the storefront: `api-family` "A
storefront keeps no bearer secret…".

Touches:
- `domains/api/selling/src/arkhai_api_selling/migrations.py`,
  `evidence_store.py`, `settlement_composition.py`, `contributions.py`,
  `persistence.py`;
- `domains/apicredits/storefront` and `domains/inference/storefront`;
- `docs/development/DEPLOYMENT_AND_CONFIG.md` and `docs/operator-handbook.md`.

- [x] 3.1 Add the family migration (D5): replace `MIGRATIONS` with
      `family_migrations(table_prefix)`, which `storefront_chain` composes in its
      place. Its one migration, under one ID both storefronts share:
      - sets `PRAGMA secure_delete=ON`;
      - deletes every row of `<prefix>_private_results`;
      - drops the table and `idx_<prefix>_private_result_owner`;
      - drops `<prefix>_issuance_progress.credentials_ref`;
      - restores `secure_delete` as it found it;
      - is declared `frees_space=True`, as the custody migration in
        `kit/contact-exchange-storefront/src/market_contact_exchange_storefront/migrations.py`
        is.

      The baseline is not edited. Verify: `domains/api/selling/tests/integration/test_migrations.py`
      extended (library integration): a fresh database under either prefix ends
      with no private results table, index or column, and a rerun changes nothing.
      Done: `20261212_001_bearer_secrets_cleared` (`BEARER_SECRETS_CLEARED_ID`);
      `family_tables` replaces `baseline_tables`, its callers amended.
      `test_migrations.py` passes. Test-before at `983a1bbd3` failed at
      collection.
- [x] 3.2 Prove the upgrade from a released database (D5;
      `api-credits` "An upgraded storefront holds no stored secret"). In
      `domains/apicredits/storefront/tests/integration/test_migration_chain.py`,
      beside "a database from marketplace 0.4.0 loses its replay table and is
      compacted", add a case that:
      - builds a 0.4.0 database from the floor's `ddl.sql` with the release's
        later migrations recorded;
      - stores secrets for a used and an unused key's deliveries;
      - migrates it.

      It holds that:
      - the rows, table, index and column are gone;
      - the compaction was owed and ran;
      - no stored secret's bytes appear anywhere in the migrated file;
      - every delivery's progress and public result are unchanged.

      Re-record `domains/apicredits/storefront/tests/fixtures/baseline/schema.json`
      as `inventory-api-family-routes` re-recorded it, so "API credits composes the
      api family kit" diffs empty. Verify: the case passes, and
      `test_schema_baseline.py` passes (library integration).
      Done: `test_a_database_from_marketplace_0_4_0_loses_every_stored_secret_and_is_compacted`,
      over `marketplace_0_4_0_database` (the floor plus 0.4.0's later
      migrations), which the replay-table case now shares. A freed page's
      secret survives the clearing alone and is gone after the full migration;
      the clearing owes the compaction itself; the schema equals a fresh
      database's. The freed page is a stand-in (design, "Implementation
      notes"). The baseline was re-recorded (`--write` after a `git rm`). Both
      pass; test-before at `983a1bbd3` failed at collection.
- [x] 3.3 Remove the carriers (D6): `PrivateResultRepository` and
      `PrivateResultAccessError` from `evidence_store.py` (with
      `persistence.py`'s mention); the `private_results` field of
      `SellingSettlementComposition`; `credentials_ref_prefix` from
      `contributions.py`; and `private_result_repository` and
      `resolved_private_result_repository` from both storefronts' `server.py` and
      `container.py`. Verify: no name of them remains under `domains/`
      (`git grep`); both storefronts' suites pass, with
      `domains/apicredits/storefront/tests/unit/test_server_composition.py`,
      `test_settlement_fulfillment.py`,
      `domains/api/selling/tests/unit/test_contributions.py` and
      `domains/inference/storefront/tests/integration/issuance_authority.py`
      amended to the removal (unit and application integration).
      Done: `git grep` finds the names only in the floor fixtures, which record
      the release. The coordinator case, over a real database, moved to
      `tests/integration/test_settlement_coordinator.py` and asserts no secret
      in the projection or the file; the private-result and reference-prefix
      cases left with what they proved; the inference `ScriptedAuthority`
      answers a repeat as the authority does and counts `issuances` and
      `repeats` apart; request counts in `test_delivered_address.py`,
      `test_upgrade_to_routes.py` and the payment harness follow owner-read
      repeats; inference `test_exact_retries.py` compares answers without their
      secret. Both storefronts' suites pass.
- [x] 3.4 Hold the released delivery's request digest (D1; `api-family` "A
      recorded delivery reproduces its request digest"). Add fixture
      `domains/apicredits/storefront/tests/fixtures/released_deliveries/`: for
      each release since the chain's floor, 0.3.0 and 0.4.0, a settlement
      evidence record for a new-key delivery and the request digest its grant
      recorded, each produced by that release's published wheels, with a
      `README.md` giving the recipe, as the v0.3.0 floor's `README.md` gives its
      own. Then add an application-integration test in
      `domains/apicredits/storefront/tests/integration/` that, for each release:
      - loads the record into a migrated database;
      - shows that `prepare_issuance_request` reproduces the recorded digest;
      - shows that a buyer's read through the storefront client, against the
        repository's issuance authority double holding that grant, is answered
        as a repeat rather than `fulfillment_conflict`.

      Verify: the test passes.
      Done: `marketplace_0_3_0.json` and `marketplace_0_4_0.json` (Agreement,
      evidence, fulfillment ID and digest; design, "Implementation notes").
      `test_released_deliveries.py` (application integration: the payment
      harness's routes and typed client, an authority double holding the
      grant) upgrades a 0.4.0-shaped database holding the stored secret and
      shows: the secret gone; the digest reproduced; a repeat carrying the
      rotated secret; none once the key is used; `502 key_authority_refused:
      route_not_registered` with no route; a record for each release since the
      floor. 5 passed; test-before at `983a1bbd3` skipped the records and failed
      the record check.
- [x] 3.5 Prove owner-read re-delivery through the running storefront (D1, D2,
      D3). Extend `domains/apicredits/storefront/tests/integration/test_payment_settlement.py`
      and `test_settlement_retries.py`, and the inference storefront's
      `test_settlement_retries.py`, through the typed storefront client against
      the authority double:
      - a buyer's `ready` read carries a secret the double accepts, and the
        storefront's database holds none;
      - a second read carries another, and only it is accepted;
      - a read after consumption carries none;
      - an unreachable authority answers `503 key_authority_unavailable`;
      - a released grant whose resource has no route answers `502
        key_authority_refused` naming `route_not_registered`.

      Verify: the cases pass (application integration).
      Done, with the escrow path's application cases in the inference
      storefront, since apicredits' `test_settlement_retries.py` is library
      integration with no typed client. apicredits `test_payment_settlement.py`
      (application integration) 17 passed: each read's newest secret alone
      accepted, none after use, no secret's bytes in the database, `503`
      unreachable, `502 route_not_registered` for a fresh refused delivery (a
      released one is 3.4's), and neither refusal changing any table but the
      replay table and the stage-event log. Inference
      `test_settlement_retries.py` (application integration) 2 passed: the same
      read sequence, one issuance and three repeats, and `503`. Test-before at
      `983a1bbd3`: the payment file passed (its behaviour is section 2's); the
      inference case failed on the double's missing counters.
- [x] 3.6 Describe the migration and its upgrade (D5):
      - `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup":
        the api-family storefront chain's migration and its compaction, beside
        the custody migration's entry.
      - `docs/operator-handbook.md`, the API-credit pair's upgrade: the backup
        taken before the upgrade holds the cleared secrets and is destroyed once
        the upgrade is verified, and the compaction needs free disk of about the
        database's size.

      Verify: `make check-doc-citations
      CHANGE=deliver-api-family-keys-without-storing` passes.
      Done: `DEPLOYMENT_AND_CONFIG.md` gains the migration's entry and names it
      in the compaction entry; the operator handbook gains "The stored secrets
      of an API-credit storefront" (free disk, destroying the backup,
      registering each sold resource's route). Both limit the released
      databases to the API-credit storefront, inference never having shipped.
      `make check-doc-citations` passed.
- [x] 3.7 Bump `arkhai-apicredits-storefront` and `arkhai-inference-storefront`
      as `docs/guidance/repository/package-versions.md` gives each, and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.
      Done: `arkhai-apicredits-storefront` 0.25.0 → 0.26.0,
      `arkhai-inference-storefront` 0.2.0 → 0.3.0, each requiring
      `arkhai-api-selling>=0.9.0` and `arkhai-api-selling-alkahest>=0.4.0`, and
      apicredits `arkhai-api-selling-arkhai-payments>=0.2.0`. Locks moved; the
      version-bumps check passed.
- [x] 3.8 Verification point: the suites of `domains/api/selling`,
      `domains/apicredits/storefront` and `domains/inference/storefront` pass
      (unit, library and application integration).
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` run both storefronts on the migrated chain and buy
      through them. No scenario upgrades a released database; none is owed, since
      3.2's migration-chain case proves it.
      Done: `domains/api/selling` 395, `selling-alkahest` 42,
      `selling-arkhai-payments` 12, `domains/apicredits/storefront` 308,
      `domains/inference/storefront` 109 passed. The pre-commit as in 1.5.
      End-to-end as planned; no `Owed by validation:` line. `credentials_ref`
      on `arkhai_api_contracts.carriers`' `Receipt` and `Result` holds no secret
      and nothing sets it, so it is no gap of this change.

## 4. The buyer keeps the newest secret

Delivers the buyer's per-run lock and its messages (D7; `buyer-orchestration` "A
buyer keeps the newest delivered secret" and "Buyer evidence is separate from
private delivery"). Touches:
- `domains/api/buying/src/arkhai_api_buying/credentials.py`, `common.py`,
  `stages.py`;
- `domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/stage.py`;
- `domains/api/buying-arkhai-payments/src/arkhai_api_buying_arkhai_payments/payments.py`;
- the store's doubles.

- [x] 4.1 Add the lock to the `CredentialStore` protocol (D7): a context manager
      `lock(run_id)`. `FileCredentialStore` implements it by holding
      `<run_id>.lock` beside the run's record under `flock`, opened through the
      store's no-follow directory descriptor. A holder already waiting is told
      once, through a callback the caller passes, that another command is reading
      the run. Verify: `domains/api/buying/tests/unit/test_credentials.py`
      extended (unit):
      - a second holder in another process blocks until the first releases;
      - the waiting message is printed once;
      - the lock file is created `0600`;
      - a lock file that is a symbolic link is refused.

      Done: `CredentialStore.lock(run_id, *, waiting)`; `FileCredentialStore`
      opens `<run_id>.lock` `O_NOFOLLOW`, `0600`, through the checked directory
      descriptor, refuses anything but the user's regular file, and on
      contention calls `waiting` once and blocks. `SettlementReads`
      (`credentials.py`) is one command's hold, taken once (design,
      "Implementation notes"); `common.waiting_for_run` is the message. The
      store and lock cases are library integration in
      `domains/api/buying/tests/integration/test_credential_store.py` (real
      store on a temporary directory); pure-function cases stay in
      `tests/unit/test_credentials.py`. Passing: a subprocess holder keeps a
      second waiting with the message once (every wait bounded); `0600`; a
      symlinked lock file refused, its target never created; a FIFO refused;
      a command's reads lock once and release on close. Test-before at
      `cb68f11da` failed at collection.
- [x] 4.2 Hold the lock from a command's first settlement read until it has saved
      what its reads delivered (D7):
      - in the escrow buyer stage's settle and resume path (`stage.py`, around
        `submit_settlement_request` through `resume.finish`);
      - in the payment buyer stage's (`payments.py`), up to its `finish`.

      Implement the lock in the store doubles in
      `domains/api/buying-alkahest/tests/integration/test_resume.py` and
      `domains/inference/buyer/tests/test_delivered_credential.py`. Verify:
      - `domains/api/buying-alkahest/tests/integration/test_resume.py` and
        `domains/api/buying-arkhai-payments/tests/unit/test_payments.py`
        extended: two commands over one run end with the store holding the
        later read's secret, the second having said it waits;
      - a poll through `provisioning` to `ready` stores the `ready` read's
        secret;
      - both suites pass, and `domains/inference/buyer`'s.

      Done. Each path takes the lock just before its first settlement read and
      keeps it through its save:
      - escrow resume (`AlkahestBuyerStage.resume`), through `resume.finish`;
        a store that cannot be locked ends the run `error` (`settle_lock: …`),
        exit 5, before any read;
      - payment resume, through `hold_reads` passed into `settle_payment`, whose
        seller calls are `read_settlement` (`payments.py`, `submit` and `wait`
        seams; 08 F2);
      - the buy command (`buy.py`, outside the plan's files): a
        `SettlementReads` from `run_buy` through `record_delivery`, reaching the
        escrow session's payload builder just before its submit and the payment
        session's `settle_payment`.
      `settle_payment` and `settle_negotiation` take `hold_reads` as a required
      keyword. A terminal settle answer is kept as the delivery with no status
      read (`settlement_delivery` in `arkhai_api_buying.stages`, for the payment
      settle and both resumes; 08 F3). The inference buyer's store double gained
      an uncontended `lock`; `test_resume.py` uses the real store.

      Evidence: `domains/api/buying-alkahest` `test_resume.py` (library
      integration): two commands end with the later, accepted secret, the second
      saying once that it waits and told the earlier secret stopped working; a
      poll to `ready` stores the `ready` secret, none in the run log; a kept
      `ready` answer reads no status. `test_buy_session.py` (unit) shows the
      escrow buy session taking the hold before building the payload, through a
      stand-in hook, so core_buyer's real order is not run here.
      `domains/api/buying-arkhai-payments` `tests/integration/test_resume.py`
      (library integration) shows the stage holding the lock through `finish`
      and a second command waiting; its unit cases show `read_settlement`
      taking the hold before the submit. `test_credits_buy_selection.py` finds
      the run's lock held while `buy` settles and free after. Outside the plan:
      `domains/apicredits/buyer/tests/test_settle_credentials.py`'s
      failed-write case is split into a symlinked record (the save fails, exit
      8) and a symlinked store directory (refused before any read, exit 5, no
      seller call, no secret shown; design, "Implementation notes").
      Test-before at `cb68f11da`: the escrow two-commands case failed on
      behaviour; the escrow poll case passed (a regression guard); the payment
      cases failed constructing the new seam. Test-before cannot isolate a
      dependency's bumped wheels (design, "Implementation notes").
- [x] 4.3 Change the messages (D7), in `record_delivery` and the
      delivered-credential panel in `common.py`:
      - a read whose secret replaces a different stored secret says the earlier
        secret no longer works and names `credentials show`;
      - a new-key read carrying no secret leaves the stored record unchanged,
        still records `credentials_delivered` with the key id and no
        `delivery_ref`, and says the stored copy is the credential, naming
        `credentials show`;
      - "no secret returned" is shown for a top-up alone.

      Verify: `domains/api/buying/tests/unit/test_credentials.py` and
      `test_common.py` extended (unit).

      Done: `record_delivery` reads the run's stored record first. A differing
      secret sets `Delivery.replaced`; a secretless delivery of the key the
      store holds for the run sets `Delivery.stored`, leaves the record as it
      is, and logs `credentials_delivered` with the key id and no
      `delivery_ref`; any other secretless delivery is reported as a top-up's.
      The new-key case is told apart by the store, not the key mode (design,
      D7 and "Implementation notes"); the delta was narrowed to it in round 1's
      triage. `end_run` keeps `replaced` and `stored` when the run log refuses
      the run's end. `render_credentials` gives the replaced, stored-copy and
      top-up panels. `tests/integration/test_credential_store.py` (library
      integration) and `test_common.py` (unit) cover them; the buying suite 82
      passed. Test-before at `cb68f11da` failed on the new `Delivery` fields.
- [x] 4.4 Bump `arkhai-api-buying`'s minor version (D8), and
      `arkhai-api-buying-alkahest` and `arkhai-api-buying-arkhai-payments` as
      `docs/guidance/repository/package-versions.md` gives each, and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.
      Done (minor bumps, each incompatible before 1.0): `arkhai-api-buying`
      0.4.0 → 0.5.0; `arkhai-api-buying-alkahest` 0.2.0 → 0.3.0;
      `arkhai-api-buying-arkhai-payments` 0.1.2 → 0.2.0; the stage libraries
      require `arkhai-api-buying>=0.5.0`. Outside the plan, the composing
      buyers raise their bounds and bump: `arkhai-apicredits-buyer` 0.11.0 →
      0.12.0, `arkhai-inference-buyer` 0.1.0 → 0.2.0. Locks moved; the
      version-bumps check passed.
- [x] 4.5 Verification point: the suites of `domains/api/buying`,
      `domains/api/buying-alkahest`, `domains/api/buying-arkhai-payments` and
      `domains/inference/buyer` pass (unit and library integration), and
      `change-workflow run pre-commit deliver-api-family-keys-without-storing`
      reports no failure of this change's.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` run each buy under the lock and use the stored secret.
      The payment scenario's run-log re-drive, after the key was used, now shows
      the stored-copy message and still records `credentials_delivered`. No
      scenario runs two commands over one run; none is owed, since 4.2's cases
      prove it.
      Done, after round 1's fixes (reviews 08, 11, 12: 08 F1 stated in the
      `api-family` delta, D2 and the proposal; 08 F2–F4 and the 4.3 handoff as
      noted under 4.2, 1.3 and 4.3), after `make dist-domains`, through each
      project's `make test`: `domains/api/selling` 396, `selling-alkahest` 42,
      `selling-arkhai-payments` 12, `domains/api/buying` 87, `buying-alkahest`
      32, `buying-arkhai-payments` 14, `domains/inference/buyer` 23 passed (unit
      and library integration), every project on `arkhai-core-buyer` 0.11.0;
      `domains/apicredits/buyer` 75, `domains/apicredits/storefront` 308,
      `domains/inference/storefront` 109 (application integration). Test-before
      at `85aada6a5`: the escrow resume's kept-answer case failed on behaviour;
      the payment and owner cases failed on new names; the buy-selection case
      passed, a regression guard. The pre-commit: after-functional-change and
      check-packaging passed, `make test` stopped at the Linux-only bare-metal
      `iac` suite, `make check-repository` passed, the skills check failed on
      the `.codex` link as in 1.5. End-to-end, corrected: the three scenarios
      run each buy and settle under the lock; the payment re-drive asserts
      `credentials_delivered` with the key id, and its output carries the
      stored-copy message, which the scenario does not assert. No `Owed by
      validation:` line.

## 5. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts
in `openspec/README.md#this-repositorys-closeout-parts`, in that guidance's
order. Closeout changes documentation only; a part needing a code edit returns
the change to implementation.

- [x] 5.1 **Comment hygiene.** Run `change-workflow check change-names
      deliver-api-family-keys-without-storing`,
      `change-workflow check task-references deliver-api-family-keys-without-storing`,
      and `make check-comment-hygiene`; each check takes the base the clone
      recorded (18 F1).
      Done: all three OK. The added lines' comments and docstrings were read:
      none describes history or names a change, review or migration; the only
      "no longer" is the buyer's user-facing message, which states a
      rotation's current effect.
- [x] 5.2 **Import placement.** Every import sections 1–4 and their review rounds
      added is module-level, or its note records why not.
      Done: no added `import` line is indented (`git diff 2524b0fbd...HEAD`);
      `make check-repository`'s local-imports check passed at pre-closeout.
- [x] 5.3 **Documentation compliance.** Re-check D1–D9 against the placement
      rules and the destinations 5.9 names. The deltas state current behaviour and
      record no decision history.
      Done: each decision's home is the capability's `spec.md` for its rule and
      its companion for its rationale and limits, `ARCHITECTURE.md` for the
      cross-system rule, `DEPLOYMENT_AND_CONFIG.md` for the migration, and the
      operator handbook for the operator's steps (design, "Design promotion
      record"); D8 and D9 have none. The deltas state current behaviour. The
      operator handbook's "now keeps none", relative to the change, became "A
      storefront of a later release keeps none".
- [x] 5.4 **Narrative compression.** Shorten the notes of sections 1–4 and their
      review rounds to what a later reader needs.
      Done: notes cut to behaviour, evidence, deviations and destinations; the
      park's test setup, the refused re-delivery's single repeat, the freed-page
      stand-in, the released records' provenance, the lock refusal and its
      once-per-process hold, telling a used key by its store, the parse
      message, test-before's wheel limit, and the declined fresh-context
      findings moved to design, "Implementation notes".
- [x] 5.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      the gap row "An api-family storefront keeps every delivered key's secret in
      plain text", and absorb into the goal's current state that a storefront
      keeps no secret and re-delivers it from the authority. Name the update in
      the design-promotion record in `design.md`.
      Done: the row is removed; the current state says no storefront keeps a
      delivered key's secret, the buyer's read obtains it from the authority
      while the key is unused, and the buyer's store is the durable copy.
      Recorded in the design-promotion record.
- [x] 5.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md` reads `in closeout`, with its notes rewritten
      to the delivered result. The Goal 10 graph line
      `inventory-api-family-routes (archived) ──► deliver-api-family-keys-without-storing`
      is unchanged, since dependents are released at archive cleanup. Run `make
      check-change-index`, and name the update in the design-promotion record.
      Done: the row reads `in closeout` with the delivered result and validation
      17; the graph line and every other row are unchanged; no row depends on
      this change. `change-workflow check index` OK. Recorded in the
      design-promotion record.
- [x] 5.7 **Packaging.** Run `make check-packaging`, then `make
      check-architecture-change CHANGE=deliver-api-family-keys-without-storing`;
      the change owns no exception row. It touches no `.agents/`, `.claude/` or
      `.codex/` path.
      Done: `change-workflow run pre-archive deliver-api-family-keys-without-storing`
      at `6036d6207` ran both and passed: every packaging check OK, and "owns no
      architecture row". No agent path touched, so no `make check-agent-skills`.
- [x] 5.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, with `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` as the scenarios that exercise the change: a delivered
      secret re-delivered on the buyer's read and used, and the payment run-log
      re-drive after use.
      Done: validation 17 at `a177e973c`, the pre-closeout commit whose code the
      closeout commit carries (later commits touch `openspec/` and documents
      alone): pipeline run 49198585506 of `e2e.yml` passed on all five jobs,
      `e2e-apicredits` running `e2e_credits_deal` and `e2e_credits_payment_deal`
      and `e2e-inference` running `e2e_inference_deal`, each job concluded
      success (job-level results; the actions log lists no per-scenario
      result); Helm passed; `local` waived by the owner (seq 19: macOS host,
      nothing under `domains/bare_metal`). No section owed an observation to
      validation.
- [x] 5.9 **Promotion.** Write the permanent documents:
      - `openspec/specs/api-family/architecture.md`:
        - "Mechanism stages": the park records the public result and no secret;
          the credential is re-delivered on the owner's first `ready` read; the
          composition assembles no private-result repository (D1, D4, D6).
        - "Current limits": every owner read of a `ready`, unused new key
          rotates its secret; the storefront can obtain one until first use; a
          gate's cached verification may admit a rotated-away secret until
          `verify_ttl_seconds`; re-delivery depends on reproducing the recorded
          request digest; a released delivery whose resource has no route is
          refused `502` until the seller registers one; the escrow buy polls
          after its settle answer, so a retried submit finding the delivery
          `ready` rotates once more (D1, D2, D3, D7; 08 F3).
      - `openspec/specs/api-credits/architecture.md`, "Secret handling",
        "Failure and compensation" and "Payment composition and recovery": the
        storefront keeps no secret and never re-delivers on a reconciliation;
        the released table is cleared by migration (D2, D5, D6). In "Payment
        composition and recovery", the sentence citing
        `docs/attachments/apicredits-dispatch/first_use.py` says the script is
        not runnable as committed: it imports `project_progress` from a module
        that no longer exists, and it asserts a secret from the projection,
        which carries none. Its repair is an unowned row under Goal 10 in
        `openspec/changes/README.md` (18 F2).
      - `docs/development/ARCHITECTURE.md`, "Fulfillment status and results":
        an api-family storefront obtains a key's secret from its authority on
        the owner's read, while the key is unused, and stores none (D1).

      Then complete `design.md`'s design-promotion record:
      - D1–D9, each with its permanent locations;
      - the documents section 3.6 wrote (D5);
      - the roadmap and index rows 5.5 and 5.6 name;
      - the `spec.md` files the archive writes.

      No touched capability has an `index.md`; run `make check-spec-index
      CHANGE=deliver-api-family-keys-without-storing`.
      Done: every named section written. "Mechanism stages" also gains the
      re-delivery step and the buyer's lock, terminal answer and messages;
      `buyer-orchestration/architecture.md` names the store as the durable copy
      (D7). The design-promotion record is complete.
      Closeout review 23 F1: two texts no delta carried still named the removed
      carrier; the triage deleted "the private-credentials reference" from
      the `api-family` companion's naming sentence, which now says the tables
      and the quantity refusal code are spelled from the table prefix,
      "private credentials"
      from `api-credits`' "API-credit settlement evidence has independent
      persistence", and, on the owner's direction, "its credentials
      reference" from the `SellingContributions` docstring in
      `domains/api/selling/src/arkhai_api_selling/contributions.py`. The
      triage's fresh-context check found one more: the roadmap's API-credit
      issuance paragraph named "a private credential result channel", now
      the secret the storefront never stores, re-delivered on the buyer's
      own read. Closeout review 23 F3: the change's index row now records
      the versions and module `report-api-family-balances-to-buyers` shares.
- [x] 5.10 **Guidance placement.** The change edits no guidance file; record
      that, and run `make check-guidance`.
      Done: no file under `docs/guidance/`, no root guidance and no capability
      guidance file changed. Of the description documents in the repository
      layer, `ARCHITECTURE.md`'s "Fulfillment status and results" gains the api
      family's half of a cross-system rule, linking the capability's companion
      for the detail, and `DEPLOYMENT_AND_CONFIG.md`'s "Migrations at startup"
      lists the migration as it lists every other: each where the placement
      table puts it. `change-workflow check guidance` and `make check-guidance`
      OK.
- [x] 5.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=deliver-api-family-keys-without-storing` and `make check-citations
      CHANGE=deliver-api-family-keys-without-storing`, which takes the base the
      clone recorded (18 F1).
      Done: both OK after promotion (6 documents, "every cited path resolves";
      "every citation the check reads resolves"); `make check-spec-index` OK.
      The pre-commit before the archive and the strict OpenSpec validation
      follow under 5.12.
- [x] 5.12 **Archival.** Run `change-workflow openspec archive
      deliver-api-family-keys-without-storing`, merging the three deltas into
      `api-family`, `api-credits` and `buyer-orchestration`; use `--skip-specs`
      only if a permanent specification already holds a delta's text.
      Done: before the archive, `change-workflow run pre-commit` passed every
      check but the skills check, which fails on the `.codex` link to
      `engineering-guidance-intake` as in 1.5, a defect of the branch it
      lands on outside this change's paths; `scripts/openspec validate
      --strict` found the change valid. No permanent specification held a
      delta's text, so the deltas merged (no `--skip-specs`): `api-credits` +1
      ~2, `api-family` +2 ~1, `buyer-orchestration` +1 ~1, each requirement
      once and nothing else changed. Read against the code, two merged texts
      said less than it and were fixed in the permanent specifications:
      `api-family`'s "A storefront keeps no bearer secret…" now lists every
      condition `redeliver` refuses `503` (a status that decided nothing — a
      server error, `408`, `425`, `429` — an unverified answer, and an answer
      naming another key), and `buyer-orchestration`'s "A buyer keeps the
      newest delivered secret" states that a command that cannot take the lock
      makes no settlement read. The index row links the archived directory.
      After the closeout review, its triage amended `api-credits`' "API-credit
      settlement evidence has independent persistence", which no delta
      carried, to stop listing private credentials (23 F1, under 5.9); the
      failing skills check is now an unowned row in the change index (23 F2).
      The triage's evidence: `domains/api/selling` unit suite (unit) 232 passed;
      `change-workflow run pre-commit` passed every check but the skills check
      and `make validate-local`'s `make test`, which failed only in
      `domains/bare_metal/provisioning/iac`, whose suites need a Linux host
      (the `local` waiver, seq 19); the fresh-context check's two findings, the
      companion sentence's naming sources and the roadmap line, were fixed.
