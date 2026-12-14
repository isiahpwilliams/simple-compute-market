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
      Done: the module did not exist, so it was created with the two
      constants alone; `arkhai-api-contracts` 0.6.0 → 0.7.0, and `selling`'s
      floor on it raised to `>=0.7.0`. `domains/api/contracts` 116 passed
      (unit).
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
      Done: `fulfill` replaces its `issuance` with a secretless copy once the
      public extension has been checked against the received secret.
      `persist_delivery` records `tenant_credentials` as the public result
      and passes no secret to the extension check, which `fulfill` already
      made; `checkpoint` refuses a public result naming `secret` with "issuance
      progress records no bearer secret". The column `credentials_ref` stays,
      unwritten, until 3.1's migration drops it. Unit (`test_issuance.py`):
      `fulfill` answers no secret, `persist_delivery` saves the five public
      fields alone, and an extension carrying the secret anywhere is refused
      by `fulfill` (it was refused by `persist_delivery`, which no longer sees
      the secret). Library integration: `test_persistence.py`'s fulfilled
      delivery through the real `StorefrontSQLiteClient` leaves no byte of the
      secret in the database file; `test_stores.py`'s read with
      `answers_owner=False` against the real database carries no secret and
      repeats nothing.
      Outside the plan, fixed here (D6): `fulfill` put a parse failure's
      `ValueError` text in its result message, which `persist_delivery` and
      `persist_settlement_outcome` record as `reason`; pydantic quotes the
      input there, secret included. The message no longer carries the text
      (`test_a_malformed_answer_is_a_protocol_violation_even_when_retrying`).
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

      Done: `redeliver(contributions, db, projected, *, credits_client)`
      loads the evidence by the read's `negotiation_id`, and
      `progress_result` takes `answers_owner` and `credits_client`, both
      required. Classification: an `AuthorityAuthenticationError` (an answer
      not verifiably the authority's), an `AuthorityError` whose status
      decided nothing (0, 408, 425, 429, `5xx` — the same `_unanswered` that
      `fulfill`'s retry now uses) other than `route_not_registered`, a
      `ValueError` from parsing (its text not kept), an `httpx.HTTPError`, and
      an answer `result_mismatch` refuses or naming another `key_id` → `503`;
      any other `AuthorityError` → `502 key_authority_refused: <reason>: …`.
      Unit (`test_issuance.py`, a stubbed authority and a store answering the
      evidence alone): the rotated secret and the exact request; a used key;
      a top-up, `provisioning`, `failed` and a read naming no key repeating
      nothing; unreachable, `500`, unverified and unparsable answers `503`;
      a mismatching digest or key id `503`; `route_not_registered` and
      `fulfillment_conflict` `502` naming the reason; two reads in turn
      carrying different secrets, the stub accepting only the later; and
      `progress_result` re-delivering only with `answers_owner`. Library
      integration (`test_stores.py`, real SQLite): a fulfilled delivery's
      owner read carries a re-delivered secret and leaves every row of every
      table as it was; a used key's read, an unreachable authority's `503`
      and `route_not_registered`'s `502` each leave every row as it was.
- [x] 1.4 Bump `arkhai-api-selling`'s minor version (D8) and run `make lock`
      (`hooks.after-functional-change`). Verify: the version-bumps check in
      `change-workflow run pre-commit deliver-api-family-keys-without-storing`.
      Done: 0.8.0 → 0.9.0; `make lock` moved `arkhai-api-contracts` and
      `arkhai-api-selling` in every lock naming them. `make check-repository`
      (in the pre-commit) passed its version-bumps check.
- [x] 1.5 Verification point: `domains/api/selling`'s whole suite (unit and
      library integration) and `domains/api/contracts`' pass, and
      `change-workflow run pre-commit deliver-api-family-keys-without-storing`
      reports no failure of this change's.
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` buy a new key and call the route with the secret the
      buyer's `ready` read carried, which is now re-delivered. No scenario reads a
      refusal; none is owed, since the integration cases prove them.
      Done: `domains/api/selling` 395 passed (unit and library integration);
      `domains/api/contracts` 116 passed. Test-before at `981a3b644`:
      `test_stores.py` 2 failed, `test_persistence.py` 1 failed, and
      `test_issuance.py` failed at collection, importing `redeliver`, which
      only this section adds. The pre-commit ran `make lock` (no further lock
      moved) and `make validate-local`, which stops at the Linux-only
      `domains/bare_metal/provisioning/iac` suite on this macOS host before it
      reaches the api family's suites, and `make check-repository`, which
      passed every check; its skills check fails on the Codex link to the
      engineering-guidance-intake skill, which is missing, as it was at
      planning, the landing branch lacking it too. End-to-end: confirmed — the three
      scenarios read the secret from the buyer's `ready` read, which carries a
      re-delivered one once section 2 has the stages pass `answers_owner`; no
      `Owed by validation:` line.
      Handoff: until section 2, `selling-alkahest`'s `stage.py` calls
      `progress_result` without `answers_owner` and `credits_client`, and
      seven of its `test_delivery.py` cases assert a stored secret, so its
      suite fails (7 failed, 34 passed); `selling-arkhai-payments`' passes.
      The fresh-context check found no guidance break; of its findings, the
      no-write cases moved to library integration, the parse message, the
      shared `_unanswered`, the key-id comparison and the `httpx.HTTPError`
      catch were taken. Declined: the request binding's own `ValueError`
      reading as "did not parse" (the request is the one
      `prepare_issuance_request` validated, so the client cannot refuse it),
      and the two no-secret-in-the-file assertions in `test_persistence.py`
      and `test_stores.py`, which prove the production client's write and the
      read's respectively.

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

      Done: `test_delivery.py` (library integration: the stage, the selling
      library and a real SQLite storefront; the authority and the escrow
      contract doubled) 42 passed. It covers:
      - the parked read: 202 `provisioning`, no secret, no request beyond the
        issuance;
      - the resolution: the re-drive is fulfilled and the first read carries
        the secret the authority last answered;
      - the uncertain issuance, the process stopped after submitting, and the
        process stopped right after parking: each keeps the public record and
        no secret, and the database file holds no secret's bytes;
      - every fulfilled outcome's `private_result` is `None`.

      `keep_credential` is now `keep_public_record`, since what it keeps is no
      longer a credential. The resolution is set up by writing the parked
      operation's journal row `succeeded` with a receipt, because the
      settlement runtime has no call that lifts a park: `complete_fulfillment`
      refuses a parked operation ("lease was lost"). The test therefore proves
      what happens after the operator's resolution, not the resolution itself.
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

      Done, at a different place and level from the plan:
      `domains/api/selling-arkhai-payments/tests/integration/test_settlement.py`
      (library integration: the stage, its settlement service, the selling
      library's issuance and a migrated SQLite storefront; the payments kit's
      receipt checks and the authority doubled) 12 passed with the package's
      unit tests. A unit test over a stubbed database could not show that the
      reconciliation's completed issuance leaves no secret in the file. Cases:
      - the reconciliation issues once;
      - the buyer's status read repeats once with the same request digest, and
        its secret is the one the authority accepts;
      - an inline settle answers with the second rotation's secret;
      - a status read whose repeat the authority does not answer is refused
        503 `key_authority_unavailable` after exactly one repeat.

      `status` swallows a ≥500 refusal of its own settle and reads again. A
      refusal of the re-delivery, `RedeliveryRefusal` (a `SettlementRefusal`
      subclass that `redeliver` raises), is re-raised instead, so a refused
      read repeats the issuance once, not twice.

      Test-before at `981a3b644` (`TEST_BEFORE_DIST=dist-domains`): all three
      cases failed, each because base makes no repeat:
      - base's buyer read and inline settle sent the authority one request,
        not two;
      - the refused read was never refused.
- [x] 2.3 Bump `arkhai-api-selling-alkahest` and
      `arkhai-api-selling-arkhai-payments` minor versions (D8) and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.
      Done: `arkhai-api-selling-alkahest` 0.3.0 → 0.4.0 and
      `arkhai-api-selling-arkhai-payments` 0.1.0 → 0.2.0, each now taking
      `arkhai-api-selling>=0.9.0`. Their test groups now declare what the
      tests import:
      - both: `arkhai-kit-schema-migrations`;
      - payments: `arkhai-api-client` and `pydantic`.
      `make lock` moved their locks. `make check-repository` (in the
      pre-commit) passed its version-bumps check.
- [x] 2.4 Verification point: `domains/api/selling-alkahest` and
      `domains/api/selling-arkhai-payments` suites pass (unit and library
      integration), with `domains/api/selling`'s.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle through the
      escrow stage, and `e2e_credits_payment_deal` through the payment stage,
      including its run-log re-drive after the key was used, which now carries no
      secret. No scenario parks an obligation or runs a reconciliation that issues;
      none is owed, since the integration and unit cases prove them.
      Done: `domains/api/selling-alkahest` 42 passed,
      `domains/api/selling-arkhai-payments` 12 passed, `domains/api/selling`
      395 passed.

      Test-before at `981a3b644` (`TEST_BEFORE_DIST=dist-domains`):
      `test_delivery.py` 6 failed and 15 passed; `test_settlement.py` 3
      failed.

      The pre-commit ran:
      - `make lock`;
      - `make validate-local`, which stops at the Linux-only bare-metal
        `iac` suite, as in section 1;
      - `make check-repository`, which passed.
      Its skills check fails as in section 1.

      End-to-end: confirmed as planned. Correction: the payment scenario's
      re-drive after the key was used is the buyer's `ready` read. The
      authority answers it with no secret, so the read carries none. No
      `Owed by validation:` line.

      Handoff:
      - Until section 3, the apicredits and inference storefront suites still
        wire the private-result store and assert stored secrets.
      - 3.7 raises their floors to `arkhai-api-selling>=0.9.0`,
        `arkhai-api-selling-alkahest>=0.4.0` and
        `arkhai-api-selling-arkhai-payments>=0.2.0`.
      - A payment read answering `refunded` re-delivers nothing, because only
        a `ready` delivery does. This holds even when credits were issued
        before the refund.
      - After an operator's resolution, the escrow stage's re-drive repeats
        the issuance before the buyer's first `ready` read repeats it again;
        the secret the read carries is still the newest. The `api-family`
        delta states it, with every re-drive of an uncertain issuance (round
        1's triage, 08 F1).
      - The fresh-context check found no guidance break. Taken:
        - the test-only declarations;
        - the status refusal being re-raised;
        - the composition returned from the payments test's setup in place of
          the stage's private accessor;
        - the signed-evidence test's name, which now says the secret is not
          kept.
        Recorded rather than changed: the direct journal write that sets up
        the resolution (above), and the storefront floors (3.7).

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
      Done: `BEARER_SECRETS_CLEARED_ID` is `20261212_001_bearer_secrets_cleared`.
      `baseline_tables` is replaced by `family_tables`, the family's tables in a
      migrated database; its callers are amended, including the inference
      storefront's `test_migrate_command.py`. `test_migrations.py` (library
      integration) passes, and selling's suite passes. Test-before at section 2's
      commit `983a1bbd3` failed at collection, importing the ID only this section
      adds.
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
      as `inventory-api-family-routes` re-recorded it, so "API credits composes
      the api family kit" diffs empty. Verify: the case passes, and
      `test_schema_baseline.py` passes (library integration).
      Done: `test_a_database_from_marketplace_0_4_0_loses_every_stored_secret_and_is_compacted`.
      Its helper, `marketplace_0_4_0_database`, builds the floor database and
      applies 0.4.0's later migrations: the chain without this migration or the
      admission core's. The case stores secrets for two deliveries with
      `secure_delete` off, as the release wrote. It then rotates one in place
      from an oversized secret, whose overflow pages go to the freelist
      unwritten, standing in for any page a release freed with a secret on it.

      The freed secret's token is in the file before the migration, and still
      there in a copy to which only the clearing was applied. After the full
      migration every stored and freed secret is absent from the file's
      bytes, and the schema equals a fresh database's. The clearing declares
      `frees_space`, so it owes the compaction itself; the replay table's drop
      also owes it in the same run.

      A release capped a stored secret at 512 bytes, so the oversized
      secret is a stand-in. It proves the compaction removes what a freed page
      held, not that a release's rotation freed one. The documents and the
      migration's docstring therefore say a secret "may" sit in a page freed
      when a rewritten row moved.

      The existing 0.4.0 replay-table case is now built by the same helper,
      since the chain's own later migrations no longer give 0.4.0's shape. It
      expects the clearing to apply beside the admission core's. The baseline was re-recorded through
      `python -m tests.integration.test_schema_baseline --write` after a `git rm`
      of the old file, since the recorder refuses to overwrite. It now drops
      `api_credit_private_results` and `credentials_ref`, and lists the
      migration after `20261111_003_listing_availability`. Both pass (library
      integration). Test-before at `983a1bbd3` failed at collection, as for 3.1.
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
      Done: `git grep` finds none of the names under `domains/` but in the floor
      fixtures, which record the release. `test_server_composition.py` needed
      no change. The amended tests:
      - `test_settlement_fulfillment.py` loses an unused private-results
        helper.
      - Its coordinator case asserts the projection carries the key id, no
        secret, and no secret's bytes in the file. It runs over a real
        database, so it moved, as touched, to
        `tests/integration/test_settlement_coordinator.py` (library
        integration).
      - `test_stores.py`'s private-result case and `test_contributions.py`'s
        reference-prefix case are removed with what they proved.
      - The inference `ScriptedAuthority` now answers a repeat of a committed
        grant as the authority does (`already_issued`, a rotated secret while
        unused, none once `used`), recording `issuances` and `repeats` apart.
        The tests counting issuances read `issuances`.

      Owner reads now repeat the issuance, so these were amended:
      - the request counts in `test_delivered_address.py` (both storefronts)
        and `test_upgrade_to_routes.py`;
      - the payment harness's composition, which declares
        `credits_client=None`, since its issuer names no key.
      Inference `test_exact_retries.py` compares a settle's answers without
      their secret, as the double-dispatch harness says a callable returns
      only what the answer means: each read's secret differs as a send time
      does. The retried read's secret is no longer accepted.

      Both storefronts' suites pass.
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
      Done: `marketplace_0_3_0.json` and `marketplace_0_4_0.json`. Each holds:
      - the accepted Agreement;
      - the settlement evidence;
      - the grant's fulfillment ID and request digest.

      Each was produced by its release's `settlement_evidence` and
      `prepare_credit_issuance_request`, in an environment holding that
      release's published `arkhai-apicredits-storefront` from PyPI,
      constrained to its tag's lock. The README holds the recipe and the
      script. The two records are the same but for `release`.

      `test_released_deliveries.py` is application integration: the payment
      harness's routes and typed client, the storefront's own fulfillment, and
      an authority double holding the grant. Before the harness starts, it
      writes each record's evidence, its `ready` progress with its
      `credentials_ref`, and its stored secret into a database in 0.4.0's
      shape, which the harness's migration upgrades. The deal's thread and
      agreement are then recorded through the current client. The progress
      row's public result is written in the shape the test gives it, not one
      the release produced: the records hold the evidence and the digest
      alone. The test shows:
      - the stored secret is gone;
      - `prepare_issuance_request` reproduces the digest;
      - a buyer's `settle_agreement` read is answered as a repeat under it,
        carrying the rotated secret;
      - with the key used, the read carries none;
      - with no route, the read is refused 502 `key_authority_refused:
        route_not_registered`;
      - the floor release, which the chain names, and marketplace 0.4.0 each
        have a record. A later release's record is added with it; the test
        reads no release tag.
      5 passed. Test-before at `983a1bbd3` (an earlier form of the file): the
      records do not exist there, so the parametrized cases were skipped and
      the record check failed.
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
      Done, at one place other than the plan's: apicredits'
      `test_settlement_retries.py` is library integration over the settlement
      coordinator, with no typed client. The escrow path's application cases
      are therefore in the inference storefront's `test_settlement_retries.py`,
      through the composed app, its lifespan and typed client. The escrow stage's
      own re-delivery is section 2's library-integration evidence.
      - apicredits `test_payment_settlement.py` (application integration,
        through the typed client and the storefront's own fulfillment against
        a `KeyAuthority` double), 17 passed. Its `route_not_registered` case
        is a fresh delivery the double refuses; a released grant with no
        route is `test_released_deliveries.py`'s (3.4):
        - each read carries the newest secret, and only it is accepted;
        - a read after use carries none;
        - the database holds no secret's bytes;
        - an unreachable authority is refused 503
          `key_authority_unavailable`;
        - `route_not_registered` is refused 502 `key_authority_refused:
          route_not_registered`;
        - neither refusal changes any table but the replay table and the
          stage-event log.
      - inference `test_settlement_retries.py` (application integration), 2
        passed: the same read sequence through `get_settle_status`, one
        issuance and three repeats, and an unreachable authority refused 503.
      Test-before at `983a1bbd3`:
      - `test_payment_settlement.py` passed there: the payment re-delivery is
        section 2's, and this section proves it through the running app;
      - the inference case failed, the double at that commit lacking
        `issuances` and `accepts`, which shows less.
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
      Done. `DEPLOYMENT_AND_CONFIG.md`:
      - an entry for `20261212_001_bearer_secrets_cleared` after the custody
        migration's;
      - the compaction entry now names the migration, and the page a repeated
        delivery freed.
      The operator handbook gains "The stored secrets of an API-credit
      storefront", after the routes upgrade, covering:
      - the free disk;
      - destroying the backup once the upgrade is verified;
      - registering a route for each resource a delivered key was sold on.
      Both documents limit the released databases to the API-credit
      storefront: no release shipped the inference storefront, whose chain
      runs the migration on a fresh database. `make check-doc-citations`
      passed.
- [x] 3.7 Bump `arkhai-apicredits-storefront` and `arkhai-inference-storefront`
      as `docs/guidance/repository/package-versions.md` gives each, and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.
      Done:
      - `arkhai-apicredits-storefront` 0.25.0 → 0.26.0 and
        `arkhai-inference-storefront` 0.2.0 → 0.3.0;
      - each floor raised to `arkhai-api-selling>=0.9.0` and
        `arkhai-api-selling-alkahest>=0.4.0`;
      - apicredits' also to `arkhai-api-selling-arkhai-payments>=0.2.0`.
      `make lock` moved both storefronts' locks. `make check-repository`, in the
      pre-commit, passed its version-bumps check.
- [x] 3.8 Verification point: the suites of `domains/api/selling`,
      `domains/apicredits/storefront` and `domains/inference/storefront` pass
      (unit, library and application integration).
      End-to-end: `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` run both storefronts on the migrated chain and buy
      through them. No scenario upgrades a released database; none is owed, since
      3.2's migration-chain case proves it.
      Done:
      - `domains/api/selling` 395 passed (unit and library integration);
      - `domains/api/selling-alkahest` 42 passed;
      - `domains/api/selling-arkhai-payments` 12 passed;
      - `domains/apicredits/storefront` 308 passed and
        `domains/inference/storefront` 109 passed (unit, library and
        application integration).

      The pre-commit ran:
      - `make lock`;
      - `make validate-local`, which stops at the Linux-only bare-metal `iac`
        suite as before;
      - `make check-repository`, which passed every check.
      The skills check fails as in section 1.

      End-to-end: confirmed as planned. No `Owed by validation:` line.

      Handoff:
      - `KEY_AUTHORITY_*` refusals reach a buyer through both storefronts'
        settle routes unchanged.
      - The family selling library now exports `family_migrations` and
        `family_tables`; `MIGRATIONS` and `baseline_tables` are gone.
      - The released records were produced in throwaway environments from
        PyPI; the README holds the recipe.

      The fresh-context check found:
      - the coordinator case's level (moved);
      - the docs naming a released inference storefront (narrowed);
      - the compaction claim the upgrade case did not need (the case now
        shows it is needed);
      - the released deliveries read from a freshly migrated database rather
        than an upgraded one (now upgraded, with used-key and no-route
        cases);
      - 3.7 and 3.8's missing results (recorded);
      - a descriptive handbook bullet (replaced by the operator's route
        step).
      Declined: moving the handbook entry into "What the upgrade from v0.3.0
      changes". The plan places it with the API-credit pair's upgrade, which
      it follows.

      A second fresh-context check of the fixes found the following, all
      taken:
      - the existing 0.4.0 replay-table case's database had lost 0.4.0's
        shape;
      - nothing showed the clearing itself owes the compaction;
      - the clearing was reached by position;
      - the oversized-secret stand-in was claimed too strongly;
      - the record-completeness test was named for more than it checks;
      - the inference helper named a journal file nothing writes;
      - "before the replay table" meant before the admission core's
        migrations.
      Its note that a contracts field, `credentials_ref` on
      `arkhai_api_contracts.carriers`' `Receipt` and `Result`, was left in a
      task note rather than as deferred work: the field is removed from the
      notes. It holds no secret and nothing sets it, so it is no gap of this
      change.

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

      Done. `CredentialStore.lock(run_id, *, waiting)` is the protocol's
      operation. `FileCredentialStore` opens `<run_id>.lock` with
      `O_NOFOLLOW` and mode `0600` through the store's checked directory
      descriptor, refuses anything but a regular file of the user's, and
      tries `flock(LOCK_EX | LOCK_NB)`. On contention it calls `waiting` once,
      then blocks. Closing the descriptor releases the lock, and so does the
      process ending.

      Beside it, `SettlementReads` (`credentials.py`) is one command's hold:
      `hold()` takes the lock on its first call only, and closing it
      releases. Without that guard, a second `flock` from the same process
      on a newly opened descriptor would wait on the first forever.
      `common.waiting_for_run` is the message: "Waiting for another command
      reading run <run> to finish…".

      The plan named `tests/unit/test_credentials.py`, but its store and
      run-log cases run real storage. They moved, with the new cases, to
      `domains/api/buying/tests/integration/test_credential_store.py`
      (library integration: the real file store and run log on a temporary
      state directory). Its pure-function cases stay in
      `tests/unit/test_credentials.py`.

      The new cases pass:
      - a holder in a subprocess keeps a second holder waiting, with the
        message printed once, until it releases. Every wait is bounded,
        including the wait for the holder to take the lock;
      - the lock file is `0600`;
      - a symlinked lock file is refused, and its target is never created;
      - a FIFO at the lock's name is refused;
      - a command's reads take the lock once and release it on close.

      Test-before at section 3's commit (`cb68f11da`) failed at collection
      importing `waiting_for_run`, which shows less than a behavioural
      failure.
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

      Done. Where each command takes and releases the lock:
      - **Escrow resume** (`AlkahestBuyerStage.resume`) takes it just before
        `submit_settlement_request` and keeps it through `resume.finish`. A
        store that cannot be locked ends the run `error` (`settle_lock: …`)
        and exits 5 before any read.
      - **Payment resume** (`PaymentBuyerStage.resume`) passes `hold_reads`
        into `settle_payment`, which calls it just before its submit. The
        stage keeps the lock through `resume.finish`.
      - **The buy command** (`buy.py`), outside the plan's list of files,
        holds a `SettlementReads` from `run_buy` through `record_delivery`.
        `BuyRun.hold_reads` reaches the stage's session:
        - the escrow session calls it as the hook builds its settlement
          payload, once the escrow exists and just before its submit, so no
          command waits on a confirmation prompt or an escrow creation;
        - the payment session passes it to `settle_payment`.
      - `settle_payment` and `settle_negotiation` take `hold_reads` as a
        required keyword.
      - `PaymentBuyerStage` gains a `settle_payment` seam, looked up when
        called like the escrow stage's `submit_settlement`.

      Store doubles:
      - `test_resume.py` already used the real `FileCredentialStore`, so it
        needed no double. Its two-commands case wraps the store in a subclass
        that signals when a command waits.
      - `test_delivered_credential.py`'s `MagicMock` store is now an
        in-memory double with an uncontended `lock`.

      Results:
      - `domains/api/buying-alkahest`: 31 passed. `test_resume.py` is
        library integration (the real run log, registry trust and file
        store). Two commands over one run end with the later read's secret,
        which is the authority's current one. The second command printed the
        waiting message once, and was told the earlier secret no longer
        works. A poll through `provisioning` to `ready` stores the `ready`
        read's secret, and the run log holds no secret.
        `test_buy_session.py` (unit) shows the escrow buy session's payload
        builder taking the hold before it builds the payload. Its stand-in
        hook writes the order of creation, payload and submit itself, so the
        real order is core_buyer's `_settle_one` (payload built just before
        submit), which no test here runs. Like the file's other cases, it
        replaces `make_escrow_settle_hook` on the module, since the stage
        has no seam for it.
      - `domains/api/buying-arkhai-payments`: 12 passed. The two cases are
        in the new `tests/integration/test_resume.py` (library integration:
        the real buyer configuration, run log and file store). Approval and
        the seller are doubled at the new `settle_payment` seam, and the
        double takes the hold itself. So these cases show the stage holding
        the lock through `finish`, and a second command waiting. They do
        not show where the real `settle_payment` takes the hold.
        Their "poll" case shows that `finish` saves the final read's secret
        and that the run log does not hold it. The double emits secret-free
        poll events itself, so the case shows nothing about polls.
      - `domains/inference/buyer`: 23 passed.
      - `domains/apicredits/buyer`: 75 passed (application integration,
        through the CLI). It is outside the plan's list.

      Test-before at `cb68f11da`:
      - the escrow two-commands case failed, with the second command never
        waiting;
      - its poll case passed, as the base already saved the final read; it
        guards against a regression;
      - the payment cases failed constructing the stage, as the seam is new;
      - the API-credit buyer's file passed, which shows nothing.
        `TEST_BEFORE_DIST=dist-domains` rebuilt the base's 0.4.0 wheels,
        but the project's reinit upgrades to the highest version in the
        copied wheelhouse, and installed this section's 0.5.0 buying wheels.
        The escrow result is behavioural, since it fails on its own
        project's base source. The payment cases' failure is a construction
        error and shows less.

      Outside the plan:
      - `domains/apicredits/buyer/tests/test_settle_credentials.py`'s
        failed-write case symlinked the whole store directory. The lock now
        refuses that store before any read, so the case exits 5 rather than
        8.
      - The case was split. A symlinked record file is the failed save:
        the lock holds, the save fails, and the case shows the key once and
        exits 8. A symlinked store directory is the new refusal before any
        read: exit 5, the seller is never asked, and no secret is shown.
      - Refusing is deliberate. A read the store cannot keep would rotate
        an unused key's secret into a run that cannot hold it.
      - The lock refusal case checks the run log: the run records no
        submit and no status. It does not patch a module-level name.
      - Where the real payment and buy paths take the hold is shown since
        round 1's triage (08 F2; see its note under 4.5).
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

      Done. `record_delivery` reads the run's stored record before acting.
      - A delivered secret differing from the stored one sets
        `Delivery.replaced`.
      - A delivery without a secret, for the key the store holds for the
        run, sets `Delivery.stored` and the stored record's location. It
        leaves the record as it is, and logs `credentials_delivered` with the
        key id and no `delivery_ref`.
      - Any other delivery without a secret is reported as a top-up's: it
        is a top-up, or a new key's read whose secret the store does not
        hold or cannot read.

      This differs from the plan's wording. The new-key case is told apart
      by the store holding a secret for the run's key, not by the deal's key
      mode, which a resumed deal does not carry, so `record_delivery`'s
      callers pass nothing new. A top-up run never stores a record.

      A new-key run whose secret was never saved, or whose record the store
      cannot read, says "no secret returned", since no stored copy can be
      named; the delta asks for the stored-copy message only where the store
      holds the run's secret (round 1's triage, 08's 4.3 handoff).

      `end_run` now keeps `replaced` and `stored` when the run log refuses
      the run's end. It had rebuilt the delivery without them, so the
      replaced message was lost.

      `render_credentials`:
      - a replaced secret says "The secret saved earlier for this run no
        longer works" and names `credentials show`; when the new secret
        could not be saved, it says that command still shows the old one;
      - a stored copy is titled "your stored copy is the credential", and
        names the store's location and `credentials show`;
      - "no secret returned" is the top-up's alone.

      `tests/integration/test_credential_store.py` (library integration)
      covers:
      - the replaced and unchanged secrets;
      - the stored copy left byte-identical, with its log event;
      - the top-up;
      - the replaced flag kept when the run's end is refused.
      `test_common.py` (unit) covers the three panels. The buying suite: 82
      passed. Test-before at `cb68f11da`: the
      `test_common.py` cases failed on the new `Delivery` fields.
- [x] 4.4 Bump `arkhai-api-buying`'s minor version (D8), and
      `arkhai-api-buying-alkahest` and `arkhai-api-buying-arkhai-payments` as
      `docs/guidance/repository/package-versions.md` gives each, and run `make
      lock`. Verify: the version-bumps check in `change-workflow run pre-commit`.

      Done. Each bump is a minor version, for an incompatible change before
      1.0:
      - `arkhai-api-buying` 0.4.0 → 0.5.0: `CredentialStore.lock` and the
        required `BuyRun.hold_reads`;
      - `arkhai-api-buying-alkahest` 0.2.0 → 0.3.0;
      - `arkhai-api-buying-arkhai-payments` 0.1.2 → 0.2.0, as `settle_payment`
        takes a required keyword.
      Both stage libraries now require `arkhai-api-buying>=0.5.0`, with a
      comment.

      Outside the plan: the composing buyers depend on the lock and the
      messages, so each raises its lower bounds to the new versions and
      bumps its own minor version:
      - `arkhai-apicredits-buyer` 0.11.0 → 0.12.0;
      - `arkhai-inference-buyer` 0.1.0 → 0.2.0.
      `make lock` relocked the dependants.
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
      Done:
      - `domains/api/buying` 82 passed (unit and library integration);
      - `domains/api/buying-alkahest` 31 passed;
      - `domains/api/buying-arkhai-payments` 12 passed;
      - `domains/inference/buyer` 23 passed;
      - `domains/apicredits/buyer` 75 passed (application integration
        through the CLI);
      - `domains/apicredits/storefront` 308 passed. Its lock moved, and its
        buy-selection case drives `buy.py`.

      The pre-commit ran:
      - `make lock`;
      - `make validate-local`, which stops at the Linux-only bare-metal `iac`
        suite as before;
      - `make check-repository`, which passed every check, version bumps
        included.
      The skills check fails as in section 1.

      End-to-end, corrected:
      - `e2e_credits_deal`, `e2e_credits_payment_deal` and
        `e2e_inference_deal` run each buy and settle under the lock.
      - The payment scenario's run-log re-drive, after the key was used,
        asserts `credentials_delivered` with the key id. Its output now
        carries the stored-copy message, which the scenario does not assert.
      - No `Owed by validation:` line.

      The first fresh-context check found the following, all taken:
      - `end_run` dropped `replaced`;
      - the payment evidence was overstated;
      - the buy command's wiring was untested, and is still only partly
        shown;
      - the store and lock cases sat among the unit tests (moved);
      - the new API-credit case patched a module-level name (removed);
      - the composing buyers' lower bounds did not require the lock
        (raised);
      - the escrow buy path held the lock across its confirmation prompt
        and escrow creation (it now takes the lock just before its submit);
      - the FIFO refusal was untested (tested);
      - the misleading top-up docstring (corrected);
      - the unbounded wait for the holder (bounded).
      Declined: deduplicating the two stages' two-commands cases. The plan
      asks for both, and each drives its own stage's resume.

      A second fresh-context check found the following, all taken:
      - three overstated notes (corrected);
      - the missing `arkhai-kit-identity` dev dependency of the payment
        tests (added);
      - the lock-less store double in `test_settle.py` (given one);
      - `SettlementReads` not resetting on close (reset);
      - the proposal's Impact naming one bump (it names all five);
      - a stray blank line.
      Declined:
      - patching `make_escrow_settle_hook` on the module in
        `test_buy_session.py`, the technique of the file's existing cases;
      - the spec shortfall below, which this note records for triage.

      Handoff:
      - **The stored-copy message.** The buyer names its stored copy only
        when the store holds a secret for the run's key. Round 1's triage
        narrowed the delta to that (08's 4.3 handoff).
      - **Where each path takes the lock.** Every path takes it after the
        escrow is funded or the mandate approved, just before the first
        settlement read, as D7 places it. A store that cannot be locked is
        found only then. `settle --from` recovers once the store is fixed,
        since an unused key's read re-delivers.
      - **Lock failure differs on the buy path.** On the escrow buy path it
        ends the buy "Buy failed" (exit 3). On the payment buy path
        `settle_negotiation` returns a `failed` result.
      - **Test-before cannot isolate a dependency's bumped wheels.** The
        project's reinit upgrades to the highest version in the copied
        wheelhouse, so it installs the checkout's newer wheels anyway.

      Round 1's triage (reviews 08, 11 and 12) fixed, outside the plan:
      - **08 F1** (documents only): the `api-family` delta, D2 and the
        proposal state that a re-drive completing an issuance whose outcome
        was unknown repeats it before the delivery is `ready` and drops its
        secret; only an owner's read repeats it to re-deliver.
      - **08 F2**: `settle_payment`'s seller calls moved into
        `read_settlement` (`payments.py`), which takes `submit` and `wait`
        as seams; its unit cases show the hold taken before the submit.
        `test_credits_buy_selection.py`'s `settle_negotiation` double takes
        the hold the `buy` command passes, finds the run's lock held against
        another holder, and the case finds it free once the command ends.
      - **08 F3**, on the owner's condition that the buyer keep the settle
        answer's secret: `settlement_delivery` (`arkhai_api_buying.stages`)
        returns a settle answer already `ready` or `failed` as the delivery,
        with no status read; the payment `read_settlement` and the escrow
        resume use it. The escrow buy runs `core_buyer`'s settle sequence,
        left polling: its answer carries no secret, as the issuance runs in
        the background, and a kit change would touch every buyer's lock. The
        `buyer-orchestration` delta and D2 state the rule and this limit.
        `domains/apicredits/buyer/tests/test_settle_credentials.py`'s
        `secret_everywhere` seller now answers its submit `provisioning`, so
        its polls still run and stay redacted.
      - **08 F4**: `redeliver` takes `owner` and refuses a delivery whose
        evidence names another principal before asking the authority.
      - **The 4.3 handoff**: the `buyer-orchestration` delta asks for the
        stored-copy message only where the store holds the run's secret.

      Evidence:
      - Unit and library integration, after `make dist-domains`, through
        each project's `make test`: `domains/api/selling` 396 passed;
        `domains/api/selling-alkahest` 42; `domains/api/selling-arkhai-payments`
        12; `domains/api/buying` 87; `domains/api/buying-alkahest` 32;
        `domains/api/buying-arkhai-payments` 14; `domains/inference/buyer` 23;
        every project ran `arkhai-core-buyer` 0.11.0, unchanged.
        Application integration: `domains/apicredits/buyer` 75,
        `domains/apicredits/storefront` 308, `domains/inference/storefront`
        109.
      - Test-before at `85aada6a5`: the escrow resume's kept-answer case
        failed on behaviour, reading the status after a `ready` answer; the
        payment cases failed importing `read_settlement`, and the
        `redeliver` cases on the new `owner` keyword, which show less; the
        buy-selection case passed, as `buy.py` already held the lock, so it
        guards against a regression.
      - `change-workflow run pre-commit`:
        - after-functional-change passed;
        - `make validate-local`: check-packaging passed in 66.3 s, with
          every lock as `make lock` resolves it; `make test` stopped at the
          Linux-only bare-metal `iac` suite (`/proc/self/fdinfo`) on this
          macOS host, as before, after the suites ahead of it passed;
        - `make check-repository`: "every check of
          deliver-api-family-keys-without-storing passed", version bumps
          included; the skills check fails on the `.codex` link, as in
          section 1.
      - The fresh-context check found the following, all taken:
        - a relock had resolved a stale `arkhai-core-buyer` 0.12.0 wheel
          left by a backed-out kit change (locks reverted; nothing under
          `core/` or `domains/bare_metal` changes);
        - the terminal-answer rule promised more than the escrow buy does
          (the delta scoped, the limit stated in D2 and 5.9);
        - `redeliver`'s docstring overstated the owner check (reworded);
        - `settlement_delivery` lacked its own cases, a `failed` answer
          among them (`test_settle.py`, unit);
        - a stale "not shown by a test" note (rewritten).
        Declined: replacing `test_settle_credentials.py`'s patch of the
        stage module's seller calls with the stage's constructor seam,
        the technique of that file's existing cases.

## 5. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts
in `openspec/README.md#this-repositorys-closeout-parts`, in that guidance's
order. Closeout changes documentation only; a part needing a code edit returns
the change to implementation.

- [ ] 5.1 **Comment hygiene.** Run `change-workflow check change-names
      deliver-api-family-keys-without-storing`,
      `change-workflow check task-references deliver-api-family-keys-without-storing`,
      and `make check-comment-hygiene`; each check takes the base the clone
      recorded (18 F1).
- [ ] 5.2 **Import placement.** Every import sections 1–4 and their review rounds
      added is module-level, or its note records why not.
- [ ] 5.3 **Documentation compliance.** Re-check D1–D9 against the placement
      rules and the destinations 5.9 names. The deltas state current behaviour and
      record no decision history.
- [ ] 5.4 **Narrative compression.** Shorten the notes of sections 1–4 and their
      review rounds to what a later reader needs.
- [ ] 5.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      the gap row "An api-family storefront keeps every delivered key's secret in
      plain text", and absorb into the goal's current state that a storefront
      keeps no secret and re-delivers it from the authority. Name the update in
      the design-promotion record in `design.md`.
- [ ] 5.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md` reads `in closeout`, with its notes rewritten
      to the delivered result. The Goal 10 graph line
      `inventory-api-family-routes (archived) ──► deliver-api-family-keys-without-storing`
      is unchanged, since dependents are released at archive cleanup. Run `make
      check-change-index`, and name the update in the design-promotion record.
- [ ] 5.7 **Packaging.** Run `make check-packaging`, then `make
      check-architecture-change CHANGE=deliver-api-family-keys-without-storing`;
      the change owns no exception row. It touches no `.agents/`, `.claude/` or
      `.codex/` path.
- [ ] 5.8 **End-to-end pipeline.** Record the latest passing validation's
      pipeline run, with `e2e_credits_deal`, `e2e_credits_payment_deal` and
      `e2e_inference_deal` as the scenarios that exercise the change: a delivered
      secret re-delivered on the buyer's read and used, and the payment run-log
      re-drive after use.
- [ ] 5.9 **Promotion.** Write the permanent documents:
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
- [ ] 5.10 **Guidance placement.** The change edits no guidance file; record
      that, and run `make check-guidance`.
- [ ] 5.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=deliver-api-family-keys-without-storing` and `make check-citations
      CHANGE=deliver-api-family-keys-without-storing`, which takes the base the
      clone recorded (18 F1).
- [ ] 5.12 **Archival.** Run `change-workflow openspec archive
      deliver-api-family-keys-without-storing`, merging the three deltas into
      `api-family`, `api-credits` and `buyer-orchestration`; use `--skip-specs`
      only if a permanent specification already holds a delta's text.
