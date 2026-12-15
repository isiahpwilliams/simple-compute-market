# Tasks

Implementation waits for `price-api-family-options-in-shared-envelope` and
`report-api-family-balances-to-buyers` (D12): before section 1's session starts, the
orchestrating session brings both changes' branches into this one, or the landing
branch once they have merged there. Every file and requirement below is named as
those two changes leave it.

Each section ends at its verification point. Every section bumps, once per change,
the version of each distribution it changes, which `make check-version-bumps` holds
against the landing branch
([`package-versions.md`, "Versioning policy"](../../../docs/guidance/repository/package-versions.md#versioning-policy)),
and runs `change-workflow run pre-commit meter-inference-usage` before its commit.
The workspace lock follows any dependency bound a section raises (`make lock`, the
repository's after-functional-change hook).

## 1. The deltas stand on the dependencies' specifications

Delivers this change's deltas rebased onto the specifications the two dependencies
leave (D12, and the design's "Notes for planning", "Before implementation").
Touches `openspec/changes/meter-inference-usage/specs/` only.

- [x] 1.1 Confirm both dependencies are in this branch (the orchestrator's merge,
      made before the session starts): `git merge-base --is-ancestor` holds for each
      dependency branch's head, and `openspec/specs/api-family/spec.md` carries the
      report change's "A buyer reads its own keys through its storefront" and the
      pricing change's "Quantities and balances are exact beyond 2^53". If either is
      missing, stop: the section cannot start.
      Holds: `fork/feat/report-api-family-balances-to-buyers` (`310f59a87`) and
      `fork/feat/price-api-family-options-in-shared-envelope` (`d8f690656`) are
      ancestors of `HEAD` (`65d7e2505`); both requirements are in the spec.
- [x] 1.2 Rebase the deltas (D11, D12): re-copy every MODIFIED requirement of the
      `inference`, `api-family`, `test-compatibility` and `deployment-state` deltas
      from the specification as the dependencies leave it, keeping this change's
      edits; fold the added inference requirement "An inference grant pins no
      per-request charge" into "The issuance projection names the served model and
      pins the accepted terms" as the pricing change leaves it, rewording its "the
      model name the gateway admits" to the meter; remove the pricing change's
      "Only request-priced options are publishable without metered consumption" in
      place of the rate-card requirement this delta removes now; add to api-family
      "A key is scoped to its first grant" the `metered_key` refusal beside
      `charge_mismatch` and reword its scenario "A key is presented at another
      offering's gateway" to the meter; extend the report change's key-read
      requirement with the `ledger` rule in place of this delta's separate
      requirement, if the report change's wording makes that the narrower edit.
      Verify with `change-workflow openspec validate meter-inference-usage --strict`.
      Done; the strict validation passes. `test-compatibility`, `deployment-state`
      and `market-composition` needed nothing: the dependencies left their
      modified requirements as this delta's base had them. In `inference`, the
      record and evidence requirements are re-copied over the pricing change's
      exact derivation (its "Fractional rates are rounded once" kept), the charge
      scenario of "The metering service admits…" reads the ceiling of the whole sum
      (2.068 → 3), and the removed flat-charge requirement is named as the pricing
      change left it. The projection requirement is modified in place of the
      separate added one, and keeps, beside the folded scenario, the removed
      gateway requirement's "A buyer tops up from another model's listing", which
      is the projection's scope and still holds. In `api-family`, the key read
      is modified rather than a second requirement added, since the report
      change's "unchanged" would otherwise contradict the `ledger`; "A key is
      scoped to its first grant" places `metered_key` after an unknown or
      out-of-scope key's refusal and before anything else, with a batch scenario.
      Its scenario "A key is presented at another offering's gateway" is reworded
      to the meter but keeps its title: the validator refuses a MODIFIED block
      that drops a scenario name, so 13.12 retitles it in the permanent spec after
      the archive. After the fresh-context check: the unpinned-key rule and its
      scenario are limited to a domain that meters nothing; `metered_key`'s order
      is stated once, in "A key is scoped to its first grant", the reserve-and-
      settle requirement referring to it; the reserve, settle and ledger amounts
      are carried as "Quantities and balances are exact beyond 2^53" carries a
      balance (D3's wire forms); the evidence's debit keeps its MUST; the removed
      gateway requirement's Migration names where its scope rules went.
- [x] 1.3 Verification point: `change-workflow openspec validate meter-inference-usage
      --strict` and `change-workflow run pre-commit meter-inference-usage`.
      End-to-end: none; the section changes specifications only.
      The strict validation passes. The pre-commit passes every check but the
      skills check, which fails on the Codex link of the
      engineering-guidance-intake skill, missing, as it did before this section (the dependency merge's run
      recorded it); the path is outside this change.

## 2. The inference vocabulary: `unmeasured`, the debit in evidence, the usage contribution

Delivers the record's new outcome, the evidence's `debited`, and the pure functions
the authority composes to price a bound and a record (D3, D5, D7, D11); implements
inference "Usage record and deterministic charge derivation" and "Usage evidence is
secret-free". Touches `domains/inference/src/arkhai_inference/usage/` (package
`arkhai-inference-domain`).

- [x] 2.1 Add `unmeasured` to the usage record's outcomes, charged zero like `failed`
      (D5, D11); verify with `domains/inference/tests/test_usage.py` (unit): "Upstream
      fails to answer", "The model server reports no usage" and the existing charge
      scenarios against the pinned price.
      `UNCHARGED_OUTCOMES` names both; `derive_charge` reads it. Unit: passes,
      the unmeasured case charging nothing against a request rate of 5.
- [x] 2.2 Add `debited` to `InferenceUsageEvidenceBodyV1`, its validator requiring a
      whole base-unit amount at most `charge` (D7); verify with
      `domains/inference/tests/test_usage_evidence.py` (unit): "Evidence states a
      debit above its charge", and the canary scenarios unchanged.
      `debited` is a required `Uint256Amount`, written as decimal text as
      `charge` is. Unit: passes — a debit above the charge, a non-whole, null
      or absent debit refused; a debit below the charge signs, decodes and
      verifies; the canary cases unchanged. Against the round's base the file
      fails 25 of 34 (`test-before`), its fixture's `debited` refused there.
- [x] 2.3 Add the inference usage contribution's functions: validate a bound and a
      measured usage, price a bound with the prompt tokens at the higher of the
      prompt and cached-prompt rates (D4), and derive a record's charge over the
      pinned price (D11). Verify in `domains/inference/tests/test_usage.py` (unit)
      over a fixed price, including an image part's bound and a zero request rate.
      `arkhai_inference.usage.metering` (tests in
      `domains/inference/tests/test_usage_metering.py`, beside `test_usage.py`):
      `price_bound`, `price_usage` and
      `signed_usage_report`, each over a grant's accepted terms (`pinned_price`
      refuses terms pinning no price), the bound and the usage validated as
      `UsageBound` and `MeasuredUsage` (strict whole counts, no extra field), a
      malformed one raising `ValueError`; both, and the record, share
      `UsageCounts`. `exact_charge` is the one exact ceiling both the record's
      derivation and the bound's pricing use. The
      report signs the record with the given `Signer`, its `model_id` the one
      the authority passes — the grant's service, the served model name, since
      the authority holds no card. Unit: passes, including a bound at a whole
      context (8,192 prompt tokens, as the meter bounds a chat request with an
      image part, section 6), a zero request rate, and the charge arithmetic of
      "A metered request is charged what it consumed" (2.068 → 3); the image
      part's bound itself is the meter's estimate, section 6.
- [x] 2.4 Verification point: `make -C domains test-inference` for the domain package
      (unit). End-to-end: none; nothing composes these until section 4.
      `make -C domains/inference test-domain`: 244 passed (the domain package
      alone; the rest of `test-inference` is the service, storefront, buyer
      and gateway service, which this section does not touch). No version bump:
      `arkhai-inference-domain` is 0.4.0, one step from the landing branch's
      0.3.0 since the dependency merge, and `make check-version-bumps` passes;
      should the pricing change land on that branch first at 0.4.0, the merge
      onto it takes this change's own step (0.5.0), since this section changes
      the evidence's contract.
      Outside the plan: the dependency merge left every lock pinning the api
      family's packages one version above what the tree builds
      (`arkhai-api-contracts==0.8.0` against 0.7.0, and so on), relocked while
      the versions stood higher, so `make check-packaging` failed at `HEAD`.
      `make lock` against freshly built wheels repins them; `make
      check-packaging` passes, and the relocked files are in this commit.
      `change-workflow run pre-commit`: the packaging check and every
      repository check pass. The full `make test` stops at the bare-metal
      infrastructure-as-code suite, which needs Linux kernel interfaces this
      Mac lacks, before reaching the api and inference suites, which run
      directly here; the skills check fails as before this change.

## 3. The authority: reserve, settle, holds, signed reports and the `metered_key` refusal

Delivers metered admission in the family's authority library and its contracts (D3,
D7, D15, D17, D18); implements api-family "A key's grant is a spending allowance
enforced at admission", "The authority admits metered usage by reserve and settle"
and "The authority signs each usage report and serves them by position". Touches
`domains/api/contracts/src/arkhai_api_contracts/` (`routes.py`, `operations.py`,
`models.py`, `refusals.py`; package `arkhai-api-contracts`) and
`domains/api/authority/src/arkhai_api_authority/` (`keys_service.py`, `models.py`,
`migrations.py`, `route_services.py`, `profile.py`; package `arkhai-api-authority`).

- [x] 3.1 Declare the reserve, settle and usage-report routes as plain data (D3, D7):
      reserve and settle to `service` with `path_resource: key_id` and `exact_retry`
      rerun, the report read to `seller`; their wire models with the pricing change's
      amount forms; the refusals `request_mismatch`, `request_settled` and
      `metered_key`, the last outside `CONSUME_REFUSALS`. Verify with
      `domains/api/contracts/tests/unit/test_models.py` (unit) and the gate's
      `domains/api/gate/tests/test_contract_parity.py` once section 5 spells the
      routes.
      Operations `credits_key_reserve`, `credits_key_settle` (`service`,
      `path_resource: key_id`, rerun) and
      `usage_reports_list` (`seller`, rerun, no target), declared after verify;
      the recorded `route_contracts.json` gains the three. Wire models:
      `ReserveRequest`, `ReserveOutcome`, `ReserveRefusal`, `SettleRequest`,
      `SettleOutcome`, `UsageReport`, `UsageReportsResponse`, every amount an
      exact `Amount`. `operations.METERED_OPERATIONS` names the three, which a
      root composing no metering mounts none of. Unit
      (`tests/unit/test_models.py`, `test_refusals.py`, `test_routes.py`):
      161 passed. Gate parity waits for section 5.
- [x] 3.2 Append the holds and usage-report migrations to the authority's chain
      (D15): additive tables, amounts stored as the pricing change's D10 stores them,
      report positions dense. Verify with
      `domains/api/authority/tests/integration/test_migrations.py` (library
      integration): the released API-credits schema's floor fixture migrates to two
      empty tables, and an image without the migrations refuses the database as
      ahead.
      One migration, `20261214_001_metering`, creates `usage_holds` (keyed by
      key and request identity) and `usage_reports` (keyed by position, unique
      on key and request identity), each amount `TEXT` as the exact-amounts
      rebuild stores them. Library integration
      (`domains/api/authority/tests/integration/test_migrations.py`): the chain
      ends in it; a database with keys gains both tables empty; a database
      migrated with it is refused as ahead by a chain without it; 359 passed
      with the rest of the authority. The released v0.3.0 floor's adoption
      ends with both tables empty in
      `domains/apicredits/service/tests/integration/test_migrations.py`
      (library integration, 172 passed), whose exact-amounts case now builds
      its released database from the chain before that rebuild, so metering
      follows it; the service's recorded schema baseline
      (`tests/fixtures/baseline/schema.json`) is rewritten with the two tables.
- [x] 3.3 Add the usage contribution to the authority's configuration, absent by
      default, and implement reserve and settle in `KeysService` (D3): the free
      allowance; `available`, `balance` and `required` on every reserve answer;
      `hold_seconds` answered as a duration; settle's debit capped at the hold plus
      the free allowance; the consumption event; the signed report carrying the debit,
      in one transaction; every repeat and refusal rule of D3; lapsed holds deleted at
      the key's next reserve or settle; `consume` and each batched item refused
      `metered_key` for a key of a metering domain. Verify with
      `domains/api/authority/tests/integration/test_metering.py` (library
      integration), one case per api-family scenario: "A purchase sets the
      allowance", "Concurrent requests cannot overrun the allowance", "A request is
      settled for less than its hold", "A settle is repeated", "A settle is repeated
      with other usage", "A reserve is repeated", "A charge overruns beside another
      live hold", "A key is revoked while its request runs", "A hold is never
      settled", "A settle arrives after its hold lapsed", "A metered key is consumed"
      and "API credits meters nothing", with concurrent reserves under the
      authority's lock.
      `Metering` (the `UsageContribution` protocol, `hold_seconds`,
      `report_retention_days`) on `AuthorityConfig.metering`, `None` by
      default. The authority prices both the bound and the usage itself
      through the contribution over the first grant's accepted terms, so the
      wire carries neither a price nor an amount; the report's `model_id` is
      the first grant's `service`, and its `grant_id` and `fulfillment_id`
      the first grant's fulfillment. Library integration
      (`tests/integration/test_metering.py`, a unit-priced contribution of the
      test's own, the authority's clock injected): one case per scenario named
      here; for concurrency, a first reserve paused as it commits its usage
      hold on a file database's connection of its own, while a second, started
      then, is shown to have asked for the authority's lock (the repository's
      `ReportingLock`), the lock shown untakeable and the second without an
      outcome, then, released, the second refused against the first's usage
      hold and the stored usage holds and balance read back (bounded waits); an
      exact reserve retry and an exact settle retry, each after a later write,
      changing nothing; a settle with no usage hold, a failed usage charged
      nothing, the debit as the key's consumption event, the report's grant
      and model, the route service's status and body for every reserve and
      settle refusal, an allowance and charge beyond 2^53 answered as decimal
      text, unknown and out-of-scope keys, and a request whose report was
      pruned refused `request_settled` on a repeated settle or reserve; all
      pass. The contribution there writes its report unsigned — the
      authority stores and serves a report unread — so the signing of a report
      is section 2's unit evidence and section 4's application integration.
      The settings' validation is unit (`tests/unit/test_profile.py`): a
      fractional, boolean or non-positive setting refused, metering absent by
      default, reports kept without limit by default. Against the round's
      base the file fails at collection (`test-before`: `Metering` cannot be
      imported), so it shows the API exists, not each rule's absence.
      A refusal's body is the family's `{"error", "balance", …}` with
      `available` and `required` on `insufficient_credits`, not D3's
      illustrative `{"ok": false, "reason"}`: the route service raises every
      refusal in that shape, and the outcome dict keeps `reason` as consume's
      does. `available` is on every reserve answer for a known key in scope —
      a hold, `insufficient_credits`, `request_mismatch`, `request_settled`,
      `key_revoked`; an unknown or out-of-scope key answers `balance` 0 alone,
      as a consume's refusal does. A settle's debit is recorded as a
      consumption event under `settle:<request_id>`, which outlives the
      report's retention, so a request whose report was pruned is still
      refused `request_settled` rather than debited again; one that debited
      nothing leaves no such event, and a settle repeated after its report is
      pruned is then settled anew. `metered_key` answers 409 as `charge_mismatch` does; a reserve or
      settle on an authority composing no metering answers 404, a bound or
      usage the contribution cannot read 422.
- [x] 3.4 Serve the report read by position, a page at a time, and prune by the
      configured retention, unlimited by default (D7). Verify in
      `domains/api/authority/tests/integration/test_metering.py`: "The storefront
      reads reports after its position", a pruned position seen as missing.
      `list_usage_reports(after, limit)` answers `{"reports": [{"position",
      "evidence"}], "next"}`, `next` the last position read or `after` when
      none. Pruning runs as a settle stores its report, so the newest report
      always remains and positions continue past every pruned one. Library
      integration: reports after 41 in order, page by page, a pruned position
      missing, positions continuing past a pruned run, no pruning by default;
      all pass. The read is not gated on metering: an authority that meters
      nothing has no reports to serve, and API credits mounts no route for it.
- [x] 3.5 Verification point: `make -C domains test-api` for the contracts and
      authority packages (unit and library integration). End-to-end:
      `e2e_credits_deal`, whose authority composes no usage contribution and whose
      consumes are unchanged.
      `make -C domains test-api`: every package passes (contracts 161, client
      68, authority 359, selling 401, gate 159, the rest unchanged);
      `make -C domains test-apicredits`, `test-inference-service`,
      `test-inference-storefront` and `test-inference-gateway-service` pass.
      End-to-end confirmed: `e2e_credits_deal` alone, its authority composing
      no metering and mounting no metered route. `make check-version-bumps
      CHANGE_BASE=workspace/feat/compose-inference-domain-stack` passes: the
      contracts (0.7.0), client (0.3.0) and authority (0.5.0) already stand one
      step above the landing branch since the dependency merge. Should either
      dependency land on that branch first, the merge onto it takes this
      change's own step for each of the three, and raises the
      `arkhai-api-contracts>=0.7.0` floors of the authority and client to that
      step, since this section adds to the contracts' API.
      `change-workflow run pre-commit`: the relock, the packaging check and
      every repository check pass; the full `make test` stops at the
      bare-metal infrastructure-as-code suite, Linux-only, and the skills
      check fails as before this change, as in section 2.
      `docs/development/DEPLOYMENT_AND_CONFIG.md` names the chain's new last
      migration and lists it among those an adopted database applies.
      Outside the plan: the seller's typed client binds a call for every
      `seller` route, so `arkhai-api-client` gains `list_usage_reports(after,
      limit)` (both clients) answering `UsageReportsResponse`; unit
      (`test_request_binding.py`) and application integration against a
      signed scripted authority (`test_signed_client.py`) pass. Section 4's
      application tests and section 10's loop read reports through it.
      Fresh-context check: fixed the deployment description, the concurrency
      test (it raced eight threads over one shared connection), `available`
      on every reserve refusal, a repeated settle after pruning (it would have
      hit the consumption event's unique key), fractional settings, the
      consume refusal's docstring, the API-credits migration test's
      dependence on the chain's tail, and the claims above. Declined:
      renaming `usage_reports_list` to a `credits_` prefix, since
      `owner_keys_list` already reads without one.
      A second fresh-context check: fixed the concurrency test (it inferred
      contention from a timeout), the usage hold's name beside the quota hold
      ("usage hold" in the code, as 13.9 promotes it), a history-worded
      docstring the history check refused, the `request_settled` and
      `routes.py` comments, a test's history-relative name, and the
      route-service claims above; added the exact-retry cases.
      For triage: D7 prunes a report by age whether or not the storefront has
      read it, which `persistence.md`, "State kept for notification or audit
      is retained by time", refuses for a row still owed; the code follows
      D7, so it is the design's or an exception's to settle. A request that
      debited nothing leaves no consumption event, so once its report is
      pruned a repeated settle is settled anew and a reserve under it is
      admitted; a request that debited is refused `request_settled` rather
      than answered as applied, its charge and position gone with its report.
      Both need a retention set; neither arises by default.
      Handoff: the API-credits service's route-coverage and double-dispatch
      tests leave `METERED_OPERATIONS` out, as the inference service's
      route-coverage test does until section 4 mounts them — section 4 drops
      that exclusion there, and gives reserve and settle the service-level
      double-dispatch proof `implementation.md`, "Route contracts and their
      HTTP binding", asks of a `rerun` route; no section plans it, and the
      library's exact-retry cases here do not dispatch through a binding. `GrantTerms.request_charge` is `NOT NULL`, and
      issuance still records `request_charge(price)`; a metered grant pinning
      no per-request charge (section 8) needs that column nullable or the
      charge recorded otherwise, a migration of its own. Reserve answers a
      repeat with the hold's remaining seconds, so a meter retrying a reserve
      learns its true deadline.
      Triage of implementation review 18, outside the plan:
      - 18 F2: the authority records the highest position its `seller` has
        read after, capped at its last report and never moving back, in
        `usage_report_reads` (`UsageReportRead`), created by
        `20261214_003_usage_report_reads` appended to the chain; the read is
        recorded under the authority's lock in `list_usage_reports`'s
        transaction, and `_prune_reports` deletes only reports at or below it
        and past their age, so a report the storefront has not read is kept
        whatever its age (`persistence.md`, "State kept for notification or
        audit is retained by time"). Library integration
        (`tests/integration/test_metering.py`): a report not yet read kept past
        its retention, none pruned while nothing is read, a read after the last
        position acknowledging no later report, an earlier read not moving the
        position back; the pruning cases now read first. Library integration
        (`tests/integration/test_migrations.py`): the chain ends in the
        migration, a database holding reports gains the table empty, an image
        without it refuses the database as ahead; the API-credit service's
        floor adoption ends with the table empty, its schema baseline
        rewritten with `--write`. Against `HEAD` before the fix
        (`test-before --at HEAD`): the three new metering cases fail, and the
        migrations file fails at collection (`USAGE_REPORT_READS` absent).
        The re-settle after pruning noted in 3.5 remains for a report read and
        then pruned, which needs a settle repeated a retention after the first.
      - 18 F4: `RequestId` in the contracts is the safe-reference form
        `^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$`, the issuance vocabulary's, a
        subset of what the inference usage record carries. Unit
        (`domains/api/contracts/tests/unit/test_models.py`): a space, a leading
        dash, a slash, a newline and a trailing newline refused for reserve and
        settle; against `HEAD` those five cases fail. The route-level `422` is
        9.2's, where the binding validates through the models.
      Evidence: `make -C domains test-api` passed every suite (vocabulary 129,
      contracts 166, client 68, authority 379, selling 401, the kits 50, 10,
      101, 36 and 10, gate 229 before the fresh-context fixes and 232 after,
      gateway 50, the TypeScript and Rust gates); `make -C domains
      test-apicredits` (27, 172, 313, 75, 13) and `make -C domains
      test-inference` (244, 84, 139, 29, 40) passed against the rebuilt wheels.
      Triage of implementation review 24, outside the plan:
      - 24 F1: request authentication admits `admin` on every route, so the
        read position moved on an operator's read too. `KeysService` and
        `AuthorityRouteService.list_usage_reports` now take a required
        `reader`, the admitted caller's role, and record the position only
        for `seller` (`SELLER_ROLE`); the operator reads without acknowledging
        any report. 9.2's binding passes `Admitted.request.role` and tests an
        operator's read. D7, the delta's report requirement and its new
        scenario "An operator's read acknowledges nothing", and the read
        position's texts in `models.py`, `migrations.py`, `profile.py` and
        `DEPLOYMENT_AND_CONFIG.md` say only the storefront's read
        acknowledges. Library integration
        (`tests/integration/test_metering.py`): an operator's read past an
        unread report leaves it kept past its retention; the route service
        acknowledges only the storefront's read. Against `HEAD` before the fix
        (`test-before --at HEAD`) the file fails 23 cases with `TypeError`,
        the two new among them: `HEAD`'s read takes no caller, which is the
        defect.
      - 24 F2 (no code): validation 23's coverage table claims a Helm run of
        `e2e_inference_deal` and a settle in the credits lane; the Helm
        attempt ran 14 scenarios, none of them inference, and no lane settles
        until section 9. The correction is in that record's triage.
      Evidence: `make -C domains test-api` passed every suite (vocabulary 129,
      contracts 166, client 68, authority 381, selling 401, the kits 50, 10,
      101, 36 and 10, gate 232, gateway 50, the TypeScript and Rust gates);
      `make -C domains test-apicredits` (27, 172, 313, 75, 13) and `make -C
      domains test-inference` (244, 84, 139, 29, 40) passed.
      Fresh-context check: fixed four texts still saying any read
      acknowledges (`UsageReportRead`'s docstring, the migration's comment,
      the retention setting's docstring, `DEPLOYMENT_AND_CONFIG.md`), the
      reader constant's comment, an import order, a spelling and a ragged
      wrap in the delta. Declined: none.
      `change-workflow run pre-commit meter-inference-usage`: after-functional-change
      and `make check-packaging` passed; `make test` stopped at the
      bare-metal infrastructure-as-code suite, Linux-only, before the suites
      above, which ran directly; `openspec validate --strict` and `make
      check-repository` passed; the skills check failed as before this change.

## 3a. The authority keeps a grant's accepted terms without a per-request charge

Delivers, at the authority, a grant that pins its accepted terms and no per-request
charge (D11, D15) — D11's half the authority holds, which section 3's handoff found
unplanned, added when the plan was amended after section 4's return (workflow log
seq 29), so that the authority admits one before section 8's projection issues one.
Implements api-family "A key is scoped to its first grant" for a first grant pinning no charge
(an unpinned key's rule on a domain that meters nothing, `metered_key` on one that
meters) and inference "The issuance projection names the served model and pins the
accepted terms" at the authority (`verify` returns no charge). Touches
`domains/api/authority/src/arkhai_api_authority/` (`models.py`, `migrations.py`,
`keys_service.py`; package `arkhai-api-authority`).

- [x] 3a.1 Store a grant's accepted terms and digest with no request charge (D11,
      D15): `grant_terms.request_charge` admits none, by a migration appended to the
      chain after `20261214_001_metering` that changes no stored row, so an
      API-credits database keeps every pinned charge it holds; issuance with terms
      and no charge records them, and a replay compares the absent charge as it
      compares a present one. Verify with
      `domains/api/authority/tests/integration/test_migrations.py` (library
      integration): the chain ends in the migration, a database holding pinned
      terms keeps their charges, and a database migrated with it is refused as
      ahead by a chain without it.
      `20261214_002_optional_request_charge` (`OPTIONAL_REQUEST_CHARGE`)
      rebuilds `grant_terms` under a staging name with `request_charge TEXT`
      nullable and renames it over the old table, each row copied as it is,
      since SQLite drops no `NOT NULL` in place; the model's column is
      nullable. Library integration (`TestTheOptionalRequestCharge`, its
      database built by the chain up to the migration, as the metering case
      is): a pinned charge of 2^63 - 1 reads back unchanged as text, terms with
      a null charge are stored afterwards, and a chain without the migration
      refuses the database as ahead; the chain's order test ends in it. All
      pass. The floor's upgrade path through it is the API-credit service's
      `test_every_value_reads_back_unchanged`
      (`domains/apicredits/service/tests/integration/test_migrations.py`,
      library integration): a database built from the v0.3.0 floor's
      `ddl.sql`, a charge stored, migrated through the rest of the chain,
      keeps the charge and ends with a fresh database's snapshot, so the
      column is nullable there too. Against `HEAD` before this section (`test-before --at HEAD`) the
      file fails at collection, `OPTIONAL_REQUEST_CHARGE` absent.
      `docs/development/DEPLOYMENT_AND_CONFIG.md` names the chain's new last
      migration and lists it among those an adopted database applies.
      Outside the plan: the family vocabulary's `IssuanceRequest`
      (`domains/api/src/arkhai_api/issuance.py`, `arkhai-api`) refused terms
      without a charge ("accepted_terms, terms_digest, and request_charge are
      set together"), and the authority validates every issuance through it,
      so the section could not admit one by the authority alone. It now holds
      the terms and their digest together and refuses a charge pinned without
      terms; an absent charge is omitted from the request and its digest's
      payload, as `_request_digest` omits every absent pin. Unit
      (`domains/api/tests/unit/test_issuance_pins.py`): the pairings refused,
      and a request pinning terms and no charge serialising no charge,
      digesting apart from both the unpinned and the charged request, and
      round-tripping through the label's model; 129 passed. Against `HEAD` the
      two cases fail. `arkhai-api` stands at 0.4.0, already one step above the
      landing branch's 0.3.0, so no bump.
- [x] 3a.2 `verify` answers a key whose first grant pins terms and no charge with
      its accepted terms and digest and no `request_charge`; `consume` charges such
      a key the amount sent on an authority composing no metering, and refuses it
      `metered_key` on one that meters (D11, D3). Verify with
      `domains/api/authority/tests/integration/test_keys_service.py` (library
      integration): an issue with terms and no charge, its replay, a differing
      replay refused, its `verify`, and both consumes.
      `KeysService` reads a grant's pin as `(terms_digest, request_charge)`
      through one helper (`_pinned`), so issuance's replay and the top-up's
      scope compare an absent charge as they compare a present one, and
      `_pinned_terms` omits the charge `verify` and `list_grants` answer where
      the terms pin none. `consume` judges a key by its pinned charge alone, so
      a key pinning terms and no charge is consumed as an unpinned key is.
      Library integration (the key service over a chain-migrated in-memory
      database): the issue stores the terms and digest with no charge and
      `verify` answers them without one; its replay is answered, a replay
      pinning a charge and a charged grant replayed without one each refused
      `fulfillment_conflict` with nothing written; a top-up pinning none is
      granted and one pinning a charge refused `key_out_of_scope`; with no
      metering it is charged the amount sent, singly and batched, a repeat at
      another amount a duplicate; with metering composed (a `MagicMock` of the
      usage contribution, never called) a consume and a batched item are
      refused `metered_key`, the balance unchanged and no usage recorded. All
      pass; against `HEAD` the five cases fail, the old issuance raising on
      the absent charge.
- [x] 3a.3 Verification point: `make -C domains test-api` for the authority (library
      integration) and `make -C domains test-apicredits`, whose recorded schema
      baseline (`domains/apicredits/service/tests/fixtures/baseline/schema.json`)
      follows the migration. End-to-end: `e2e_credits_deal`, whose keys pin a
      charge as before; nothing issues a key without one until section 8.
      `make -C domains test-api`: every package passes (vocabulary 129,
      contracts 161, client 68, authority 373, selling 401, gate 159, the
      rest and the middlewares unchanged). `make -C domains test-apicredits`:
      every suite passes (the service's 172 among them), its schema baseline
      rewritten with `--write` from a chain-migrated database: the new
      migration's ID and `request_charge` nullable. End-to-end confirmed:
      `e2e_credits_deal` alone; its storefront pins a charge on every grant.
      Handoff for section 8: the signed issuance evidence
      (`IssuanceEvidenceBodyV1` in `domains/api/src/arkhai_api/evidence.py`)
      still refuses a `terms_digest` without a `request_charge` ("terms_digest
      and request_charge are set together"), so the projection's issuance
      with no charge is refused at the evidence the storefront signs until
      that validator follows the request's; section 8 names only the
      storefront's files. For 13.9: `openspec/specs/api-family/architecture.md`,
      "Current limits", says a grant with no terms row is unpinned and its key
      charged the offering's default, and now also needs a grant pinning terms
      and no charge, which its api-family list does not name.
      Outside the plan, in the deltas: the api-family requirement "The
      issuance subject may carry accepted terms" said the authority records
      "all three" and `verify` returns terms, digest and charge, which the
      code no longer holds for a grant pinning no charge, so
      `specs/api-family/spec.md` modifies it: the terms and digest travel
      together, a charge only beside them, `verify` returns a charge only
      where one is pinned, with the scenarios "Terms are pinned with no
      charge" and "A charge is pinned without terms"; the strict validation
      passes. Its evidence clause — the digest enters the signed evidence
      without a charge — is section 8's, as above.
      Fresh-context check: fixed the spec delta above, the migration's
      docstring (it said no row was written, where the rebuild copies each),
      the model docstring's and a test comment's claim that a key pinning no
      charge is always debited at settle (only where its authority meters),
      the chain-order test's name, the upgrade-path citation in 3a.1 and the
      digest claim's wording. Declined: none.
      The functional pre-commit stopped at `make check-packaging`, which
      fails at `HEAD` already: section 4's work-in-progress commit made the
      inference service import `arkhai-kit-identity`, which its
      `runtime-dependencies` table still declares as unimported; section 4
      corrects that declaration, so the suites the hook would run next ran
      directly above. Every other check passes but the skills check, as before.

## 4. The inference service's metering settings and usage contribution

Replanned at the owner's direction (workflow log seq 29, resolving section 4's
return at seq 27): the service's composition of metering, the three route bindings,
and the service-level tests that need them move to section 9, where the gateway goes,
so the gateway's suite and the inference lane keep admitting requests until then.
This section keeps what composes nothing: the settings and the contribution, with
unit evidence.

Delivers the inference service root's metering settings and its usage contribution,
built but not composed (D3, D7, D17). Touches
`domains/inference/service/src/inference_service/` (`config.py`, `settings.toml`,
`container.py`; package `arkhai-inference-service`).

- [x] 4.1 Read `metering.hold_seconds` and `metering.report_retention_days` through
      the shared loader, and build the contribution of section 2 as the service's
      `InferenceUsage` with `build_metering`, signing reports with the service's
      signing credential, without composing it into the authority: the service
      mounts no metered route and its consumes are unchanged, as API credits'
      (D3, D7). Back out of the work-in-progress commit the composition in
      `container.init()`, the three bindings in `controllers/keys_controller.py`,
      `test_metering_routes.py`, and `test_canonical_client.py`'s consumes refused
      `metered_key`; they return in section 9. Verify with
      `domains/inference/service/tests/unit/test_config.py` (unit: the defaults,
      a fractional, boolean or non-positive setting refused),
      `domains/inference/service/tests/unit/test_composition.py` (unit: the built
      contribution prices a bound and a usage over a pinned price and signs a
      report that `verify_inference_usage_evidence` accepts against the signer's
      principal), and
      `domains/inference/service/tests/unit/test_route_contract_coverage.py`, which
      leaves `METERED_OPERATIONS` out while the service composes no metering.
      Work in progress, committed with no task checked; the change returns
      to planning. Composing metering into
      the service refuses every consume on an inference key `metered_key`, so
      the gateway, which consumes per request until section 9 removes it,
      can no longer admit a request. `make -C domains
      test-inference-gateway-service` fails 5 of 40 (its cases against the
      in-process inference service answer 502), and `e2e_inference_deal`
      would fail the same way from this section until section 9; neither the
      design nor the plan names that interim break. Written so far: the
      `metering` settings (`MeteringSettings`, `hold_seconds` 600 by default,
      retention unset), `InferenceUsage` and `build_metering` in
      `container.py`, the three bindings, the service's
      `arkhai-inference-domain>=0.4.0` floor; `test_config.py`,
      `test_composition.py`, the route-coverage test requiring every
      contract, `test_canonical_client.py`'s consumes refused `metered_key`,
      and `tests/integration/test_metering_routes.py`; the service's suite
      passes, 88.
      The owner's decision (B, through the orchestrating session under the
      owner's standing delegation): the service's metering composition — the
      `replace(authority_config, metering=build_metering(require_signer()))`
      in `container.init()` — and its service-level tests from 4.1 and 4.2
      (`test_metering_routes.py`, `test_canonical_client.py`'s consumes
      refused `metered_key`, `test_composition.py`'s composed contribution,
      and the route-coverage test requiring the metered routes mounted) move
      to section 9, where the gateway goes and the meter arrives, so the
      inference lane and the gateway's suite stay green in between. The
      amendment for planning: section 4 keeps the `metering` settings,
      `InferenceUsage` and `build_metering`, and the three bindings, with
      unit evidence, its route-coverage test leaving `METERED_OPERATIONS`
      out while the service composes no metering (an unmounted route then
      answers 404 as on API credits, or the bindings move with the
      composition — planning's to choose); section 9 composes it, drops that
      exclusion, and carries the application integration and the
      double-dispatch proof of reserve and settle (3.5's handoff). This
      commit holds the composition as written, so at it
      `make -C domains test-inference-gateway-service` fails 5 of 40, as
      recorded above; the resumed implementation backs the composition out
      of section 4 as the amended plan places it.
      Done, after the amendment: `container.init()` composes the authority
      config as it did, with no metering; `keys_controller.py`,
      `test_canonical_client.py` and `test_route_contract_coverage.py` are
      back as section 3 left them, the last leaving `METERED_OPERATIONS` out
      as unmounted; `test_metering_routes.py` is removed (`git rm`), to be
      written again in section 9 from the work-in-progress commit
      (`8b58e7c13`), which holds it and the three bindings. Kept: the
      `[metering]` settings (`MeteringSettings`, `hold_seconds` 600 by
      default, retention unset, read through the shared loader),
      `InferenceUsage` over section 2's functions, signing with the signer
      it is built with, and `build_metering(signer, settings)`, whose
      docstring says `init` does not compose it; section 9 composes it with
      the service's credential (`require_signer()`) and `settings.metering`.
      The settings file's comment says the startup composes no metering, so
      the keys change nothing the service serves.
      Unit: `tests/unit/test_config.py` — the committed defaults and the
      environment read through the shared loader, and values set on a
      settings source, each as typed `MeteringSettings` (the settings
      wrapper hands an unknown attribute to the raw source, so comparing the
      typed value is what shows the section's reading); 0, -1, 1.5, a
      boolean (`true`) and a word refused naming each key, an unknown key
      refused; `tests/unit/test_composition.py` — the contribution built
      under given settings prices a bound and a usage over a pinned price
      (3 each) and signs a report that `verify_inference_usage_evidence`
      accepts against a `TrustedIdentitySet` of the signer's principal and
      the distinct grant, fulfillment, request, key and model identities
      and price it names, its `charge` 3 and `debited` 2;
      `tests/unit/test_route_contract_coverage.py` with the metered
      operations unmounted. The service's suite passes, 84. Against the
      round's base (`test-before`) both files fail at collection
      (`InferenceUsage` and `MeteringSettings` absent there).
      Outside the plan: the work-in-progress commit made the service import
      `arkhai-kit-identity` (`market_identity.Signer`, the contribution's
      signer) while its `pyproject.toml` still declared that distribution
      among `runtime-dependencies`, imported by nothing, which `make
      check-packaging` refuses; the declaration is removed, the `==0.8.0`
      pin kept, as the other roles pin it.
- [x] 4.2 (Moved to section 9.) Verify the metering routes through the typed client in
      `domains/inference/service/tests/integration/test_metering_routes.py`
      (application integration): reserve, settle and the report read; a reserve
      without a scope refused `scope_required` ("A caller names no scope"); a consume
      on an inference key refused `metered_key`; a report that verifies with
      `verify_inference_usage_evidence` against the service's principal.
- [x] 4.3 Verification point: `make -C domains test-inference-service` (unit and
      application integration, its consumes unchanged) and `make -C domains
      test-inference-gateway-service`, which passes again once the composition is
      backed out. End-to-end: `e2e_inference_deal`, unchanged, through the gateway.
      `make -C domains test-inference-service`: 84 passed, the canonical
      client's consumes charged and refused as before. `make -C domains
      test-inference-gateway-service`: 40 passed, once the service's wheel is
      rebuilt (`make -C domains dist-inference-service`): the gateway's
      suite runs the service from `.dist`, and a wheel left from the
      work-in-progress commit still refuses its consumes `metered_key`.
      End-to-end confirmed: `e2e_inference_deal`, unchanged, through the
      gateway. No version bump: `arkhai-inference-service` is 0.3.0, one step
      above the landing branch's 0.2.0. `make -C domains test-inference`:
      the domain (244), service (84), storefront (139), buyer (29) and
      gateway (40) suites pass, the storefront and buyer against section
      3a's vocabulary. `change-workflow run pre-commit`: the relock and the
      packaging check pass; the full `make test` stops at the bare-metal
      infrastructure-as-code suite, Linux-only, as in sections 2 and 3, and
      the skills check fails as before this change; every other check
      passes.
      Fresh-context check: fixed the settings file's and `InferenceUsage`'s
      claims that the service reads the settings and signs with its own
      credential, a docstring worded as a temporary state, `build_metering`
      reading the module's settings (it takes them now, so the test states
      its own), the test's identical grant and fulfillment identities, the
      missing boolean case, an import out of order, and the notes above.
      Declined: none.
      Handoff for section 9: compose with
      `replace(authority_config, metering=build_metering(require_signer(),
      settings.metering))` in `init()` (`dataclasses.replace`,
      `inference_service.identity.require_signer`), and take the bindings,
      `test_metering_routes.py` and `test_canonical_client.py`'s
      `metered_key` cases from `8b58e7c13`; the route-coverage test then
      requires every contract mounted. A gateway test run reads the
      service from `.dist`, so rebuild its wheel before trusting the
      gateway's suite.

## 5. The gate reserves and settles, with a metered conformance trace

Delivers the Python gate's metered operations and the trace (D6); implements
api-family "The gate reserves and settles metered requests" and test-compatibility "A
metered conformance trace pins reserve and settle". Touches
`domains/api/gate/src/arkhai_api_gate/` (`gate.py`, `client.py`; package
`arkhai-api-gate`, a minor bump), `domains/api/gate-ports/conformance/metered.json`
and `domains/api/gate-ports/conformance/README.md`.

- [x] 5.1 Add `reserve(verified, request_id, bound)` and `settle(request_id, usage)` to
      the gate, the bound and the usage opaque JSON, settle retried a bounded number of
      times under one request identity, and the local route spelling (D6). Verify with
      `domains/api/gate/tests/test_gate.py` (unit): "A metered request is admitted and
      settled", "A settle answer is lost"; and
      `domains/api/gate/tests/test_contract_parity.py` (unit) for the new routes.
      `TokenGate.reserve` answers a `Reservation` or a `GateDecision` denial.
      `TokenGate.settle` answers a `SettleResult`, and `TokenGate.release`
      forgets a reservation unsettled. `TokensClient.reserve` and `settle` are
      below them, and `Reservation`, `ReserveResult` and `SettleResult` are
      exported. The client spells locally:
      - the routes `RESERVE_PATH` and `SETTLE_PATH`;
      - their operations;
      - the refusals `REQUEST_MISMATCH` and `REQUEST_SETTLED`.

      The client names the metered identity `metered_request_id`, because its
      `request_id` already names the signed request that an exact retry
      repeats. `GateConfig.settle_attempts` (`SETTLE_ATTEMPTS`, default 3)
      bounds the attempts. Each attempt gets at most `request_timeout_seconds`
      in all, and the next is sent `settle_retry_seconds`
      (`SETTLE_RETRY_SECONDS`, default 1.0) later. `settle_budget_seconds` is
      the longest a settle can take. `TokenGate` takes a `sleep` seam for the
      pause.

      The design left these choices open, and this section made them:
      - The gate maps a request identity to its key from reserve until settle
        or release, since the settle names the request alone. An identity that
        another key holds is refused `502 request_mismatch` without asking the
        authority. A refused repeat reserve keeps a concurrent one's hold.
      - The `Reservation` carries `held`, `balance`, `available` and
        `hold_seconds`; the meter's deadline (D3, task 7.4) comes from it.
      - `release` sends nothing and leaves the hold to lapse. The meter uses it
        for a request it does not serve, such as a `hold_seconds` within its
        settle margin (D5). Without it the map would keep every unsettled
        reservation.
      - A settle's attempts repeat one signed request. An attempt that
        outlasts its timeout is abandoned and counts as unanswered, as do
        `credits_unavailable` and `unauthenticated_service`.
      - The reservation is forgotten when the settle ends, answered or not. A
        second settle raises `KeyError`.
      - A reserve refused for credit is `402` and carries `balance`,
        `available` and `required` beside the purchase pointer. It does not mark
        the key exhausted, since the refusal depends on the bound. A key held
        exhausted for a consume is still asked.
      - A refusal of the key is recorded as a consume's refusal is.
      - A refusal of the call is `502`, as a consume's is. That covers
        `request_mismatch`, `request_settled` and an answer that cannot be
        verified.
      - The status decides whether a call was refused. Any `4xx` naming no
        reason is a refusal, `call_refused`, not a missing answer. Examples are
        the authority's `422` for an unreadable bound or usage, and the `404`
        of an authority that composes no metering. Such a reserve is `502`,
        and such a settle is not sent again.
      - A `408` and a `429` are no answer, so a settle is sent again after
        either: something on the path answered for the authority.
      - An unanswered reserve is `503 credits_unavailable`.
      - An admitted answer missing an amount cannot be read. The client does
        not read a missing amount as 0.
      - Once the gate is closed, a reserve is refused, but a settle is still
        sent.

      `charge` keeps its behaviour. Its re-verification and state check are
      now `_current` and `_held_state`, which reserve shares.

      In `test_gate.py` (unit), most metered tests run the real `TokensClient`
      over `httpx.MockTransport`. The authority there answers each reserve and
      settle as the test programs it, and makes no decision of its own. Those
      tests show the gate's half of each scenario:
      - `test_a_metered_request_is_reserved_then_settled_with_its_bound_and_usage_unchanged`
        covers the gate's half of "A metered request is admitted and
        settled". The gate reserves, then settles. The bound and the usage
        reach the authority unchanged, and nothing is consumed.
      - `test_a_lost_settle_answer_is_sent_again_unchanged_and_the_authority_s_repeat_answer_returned`
        covers the gate's half of "A settle answer is lost".
      - The rest cover:
        - four attempts against a configuration of four, with three pauses
          through the `sleep` seam;
        - an attempt abandoned at its timeout, with no real wait (a zero
          timeout expires at the attempt's first wait);
        - a named and a reasonless refusal, neither sent again;
        - the `402` body, after which a charge is still put to the authority
          (which refuses it `metered_key`, as the real authority does for a
          metered key) rather than refused as exhausted;
        - a revoked key;
        - a call refused `502`;
        - an identity held on another key;
        - a release;
        - an unanswered reserve;
        - a closed gate.

      Three tests run on recording clients, not on HTTP:
      - one request ID and the scope on every attempt, unsigned;
      - the abandoned attempt;
      - a refused repeat reserve racing a held one.

      What the authority itself does is section 3's, in
      `domains/api/authority/tests/integration/test_metering.py`:
      - holding, pricing and debiting a request once, among its tests
        `test_a_settle_is_repeated`;
      - a lapsed hold.

      `test_client.py` (unit) has:
      - a signed reserve and settle, each with its key as the resource;
      - a gate whose lost settle answer is resent as the same signed request:
        same request ID, and the first attempt's origin under a later clock,
        against the authority double that verifies every signature;
      - unreadable reserve and settle answers read as `credits_unavailable`
        (`5xx`, `408`, `429`, not an object, a non-boolean `ok`, a refusal
        answered `200`, a missing or mistyped field);
      - a `4xx` naming no reason read as `call_refused`, even when its body
        says `ok`;
      - a refusal carrying only the amounts it states readably.

      The signed retry test sits here because the signing authority double is
      here.

      `test_config.py` (unit) has:
      - `SETTLE_ATTEMPTS` and `SETTLE_RETRY_SECONDS` read under the prefix;
      - the budget's arithmetic, with no attempts counted as one and a
        negative pause as none.

      Nothing shows that a real settle finishes within its budget. The budget
      follows from the per-attempt timeout and the pause, each tested on its
      own.

      `test_contract_parity.py` (unit) checks:
      - the two routes against their declarations;
      - the refusal names;
      - the result fields against `ReserveOutcome` with `ReserveRefusal`, and
        against `SettleOutcome`;
      - every body the client and the gate send against `ReserveRequest` and
        `SettleRequest`, unscoped and scoped.

      The parity double answers each call as the test programs it, by request
      identity. No model is declared for a settle's refusal. The test builds the body
      `_metered_refusal` writes as a `ReserveRefusal` with no allowance.

      Results: the gate suite, 223 passed. `change-workflow run test-before` at
      the round base fails `test_gate.py` and `test_contract_parity.py` at
      collection, on the imports of what this section adds (`ReserveResult`,
      `RESERVE_OPERATION`). That shows less than a failing assertion would.
- [x] 5.2 Write the metered trace beside `session.json`: a bound held and settled for
      less, a bound refused for insufficient allowance, a settle repeated under one
      request identity, a hold left to lapse; document its steps in the conformance
      README's "What a step asserts" (D6). Verify with
      `domains/api/gate/tests/test_metered_conformance.py` (unit), and that
      `session.json` is unchanged ("A port without metered operations replays the
      session trace").
      Each `metered.json` step is a `reserve`, a `settle` or a `release`. The
      scripted service answers reserves and settles by request identity. An
      entry `{"lost": true}` drops the answer after the request is recorded.
      Each step asserts:
      - its decision, its reservation's amounts and period, or its settle
        result;
      - its verify, reserve and settle calls;
      - `sent`, the exact bodies it sent.

      The trace covers:
      - a bound held and settled for less;
      - a bound refused `402`, stating `balance`, `available` and `required`;
      - a lost settle answer, sent again under the same identity and answered
        as a duplicate;
      - a settle refused `request_mismatch` and not sent again;
      - a hold left to lapse;
      - a settle never answered, sent `settle_attempts` (2) times, with
        `settle_retry_seconds` 0 so the replay does not wait.

      The plan's task left out the `request_mismatch` case, but the spec
      requires it. The gate's own repeats of a settle are exact, so the trace
      scripts the case as a service that already holds the identity's report
      with other usage.

      In the trace, a lapse is the gate's part only: the request is released
      with nothing sent. The scripted service then answers the next reserve as
      if the earlier holds had lapsed, and the gate admits it on that answer.
      The authority's own lapse of a hold is section 3's
      (`test_metering.py`, `test_a_hold_is_never_settled`).

      The README gives:
      - the trace's place beside `session.json`;
      - "A metered step" under "What a step asserts";
      - the scripted `reserve` and `settle` lists.

      In the runner, `run_metered_session` replays the trace, and
      `_ScriptedService` answers reserve and settle.
      `test_metered_conformance.py` (unit) replays the trace and passes. Each
      of these changed expectations fails its step:
      - an allowance;
      - a required amount;
      - a hold period;
      - the settle calls of a lost answer;
      - the settle calls of an unanswered settle;
      - the settle calls of a release;
      - a duplicate flag;
      - a sent bound.

      It also checks that `session.json` carries no metered service list or
      step.

      `git diff 65d7e2505 -- domains/api/gate-ports/conformance/session.json` is
      empty. The TypeScript and Rust runners load `session.json` by name, so
      `metered.json` reaches neither. Their suites pass under `test-api`:
      TypeScript 51 tests, and Rust including `tests/conformance.rs`. At the
      round base, `test-before` fails `test_metered_conformance.py` at
      collection, because the base's runner has no `run_metered_session`.
- [x] 5.3 Verification point: `make -C domains test-api` for the gate (unit).
      End-to-end: `e2e_credits_deal`, whose gate is unchanged in what it calls; no
      lane runs the metered operations until section 9.
      The gate's wheel was rebuilt (`make -C domains dist-api-gate`) after the
      last fix, and every suite below ran against the gate as this commit
      holds it.

      `make -C domains test-api` passed every suite:
      - vocabulary 129, contracts 161, client 68, authority 373, selling 401;
      - the selling and buying kits 50, 10, 101, 36 and 10;
      - gate 223, gateway 50;
      - the TypeScript gate's 51;
      - the Rust gate's tests, its conformance replay among them.

      The projects depending on the gate passed against its wheel:
      - `make -C domains test-inference`: domain 244, service 84, storefront
        139, buyer 29, gateway 40;
      - `make -C domains test-apicredits`: 27, 172, 313, 75, 13.

      `change-workflow run pre-commit` passed the relock, `make
      check-packaging` and `make check-repository`. `make test` stopped at the
      bare-metal infrastructure-as-code suite, which needs Linux kernel
      interfaces this Mac lacks, before the suites above, which ran directly.
      The skills check failed as it did before this change.

      End-to-end: `e2e_credits_deal` runs this gate's verify, consume and
      consume-batch, so it covers only `charge`'s refactor, not reserve or
      settle. This session did not run it; validation does. No lane reserves
      or settles until section 9.

      No version bump: `arkhai-api-gate` has been 0.3.0 since the dependency
      merge, one step above the landing branch's 0.2.0, and `make
      check-version-bumps` passes. If the pricing change lands on that branch
      first at 0.3.0, the merge onto it takes this change's own step (0.4.0),
      because this section adds to the gate's public interface. Nothing is
      owed by validation.

      Handoff for sections 7 and 9: the metering service, through the gate,
      calls:
      1. `verify`;
      2. `reserve(verified, request_id, bound)`, before serving, which answers
         a `Reservation` or a denial;
      3. `settle(request_id, usage)` once served, or `release(request_id)` if
         not served.

      What it needs to know:
      - A request identity must be unique within one gate.
      - Every reservation must be settled or released, or the gate keeps it.
      - Take the deadline's instant before calling `gate.reserve`, which may
        verify again first. The deadline is that instant plus
        `Reservation.hold_seconds`, less a settle margin of at least
        `GateConfig.settle_budget_seconds`.
      - An unreserved identity's settle raises `KeyError`.
      - Settle or release a request only after its reserve has answered.
      - Shield `gate.settle` from the cancellation of the request it settles,
        a client's disconnect among them (D5). A cancelled settle is abandoned,
        and its identity is forgotten.
      - An authority that meters nothing refuses its reserve
        `502 call_refused`.

      Handoff for 13.9 and 13.10: two documents need the metered trace and
      routes at promotion:
      - `docs/guidance/repository/contract-conformance.md` names only
        `session.json`;
      - the api-family companion's "The gate" names only the verify and
        consume routes.

      13.9 lists the companion, but not the guidance file, and 13.10 says the
      plan adds no guidance edit. The plan needs that file's edit named before
      closeout, as triage's or planning's.

      Fresh-context check of this section, three times. Fixed after the first check:
      - stale comments in `client.py` and `gate.py`;
      - the `reserve` docstring's claims;
      - the reserve's answer, now the `Reservation`;
      - the missing `release`, without which a reservation leaked;
      - a refused repeat reserve dropping a concurrent hold;
      - the untested client parsing;
      - `settle_attempts` tested only at its default;
      - the overstated notes;
      - `gate._metered` assertions, now made through `settle`.

      Fixed after the second check:
      - a reasonless `4xx` read as no answer, now `call_refused`;
      - no overall deadline on a settle attempt;
      - no pause between attempts, and no stated budget;
      - an admitted answer missing an amount read as 0;
      - a test authority that made the authority's decisions, now answering
        as programmed;
      - the `_states[...].exhausted` assertion, now a consume still asked;
      - test names and notes overstating the evidence;
      - suite counts taken before the fixes.

      Fixed after the third check:
      - a `4xx` body saying `ok` read as admitted;
      - `408` and `429` read as refusals;
      - the parity double pricing a bound itself;
      - a test authority accepting a consume a metered key is refused;
      - a timeout test waiting real time;
      - the test module's docstring;
      - a negative pause shrinking the budget;
      - the stale `_KEY_REFUSALS` comment;
      - a misnamed conformance test;
      - the budget test's placement;
      - the parity test checking only the last body per route;
      - the handoffs on cancellation, ordering and the closeout plan.

      Declined:
      - Moving the signed retry test into `test_gate.py`, because the signing
        authority double lives in `test_client.py`.
      - `MagicMock` for the new doubles: the file's existing doubles are
        hand-written classes, and these extend them.
      - Splitting the gate's flat `tests/` into `unit/` and `integration/`.
        That predates this change.
      - Carrying the reserve's send instant in the `Reservation`. Taking it
        before `gate.reserve` is safe, and the handoff says to.

      Triage of implementation review 18, outside the plan:
      - 18 F1: `TokensClient._answer` reads a `4xx` whose `code` is the
        admission core's `request_in_progress` or
        `exact_retry_outcome_unknown` as unanswered, so a settle repeat that
        meets its first attempt's lease is sent again within the budget;
        every other reasonless `4xx`, the codeless changed-reuse `409` among
        them, stays `call_refused`. Unit: `test_client.py` (both codes
        unanswered for reserve and settle; changed reuse and a non-string
        `code` refused), `test_gate.py`
        (`test_a_settle_answered_still_in_progress_is_sent_again_until_the_authority_answers_it`:
        lost, in progress, then the recorded duplicate, three sends),
        `test_contract_parity.py` (the two codes equal to the core's
        `RefusalCode`), and `metered.json`'s new steps (a fourth bound held,
        its settle lost, answered in progress, then answered from the recorded
        report), with `settle_attempts` now 3, so the never-answered settle is
        sent three times; `test_metered_conformance.py` replays it and fails a
        trace stating two sends of the in-progress settle. The conformance
        README documents the coded `409`. Against `HEAD` before the fix the
        four client cases and the gate case fail; the trace is a fixture, so
        `test-before` replays `HEAD`'s own. Gate suite: 232 passed.
      - 18 F3 (plan and design edits, no code): section 8's scope and 8.1 gain
        the signed issuance evidence's validator (`arkhai-api`); 9.2 gains the
        unreadable request identity's `422` (18 F4); 12.2's retention text
        follows 18 F2; 13.9 gains the api-family companion's limit for a grant
        pinning terms and no charge, and `contract-conformance.md`'s metered
        trace; 13.10 names that guidance edit; D15 names the `grant_terms`
        rebuild.
      Fresh-context check of the triage's fixes: fixed a non-string `code`
      raising `TypeError` out of the settle, the settings texts measuring the
      retention from the read rather than the record, a verbless sentence in
      D9, the new delta scenario's "read through" (the code acknowledges a
      report by a read after it), the client comment overstating what a repeat
      answers, a trace scripting an in-progress answer to a first attempt, the
      missing parity of the two codes, and the delta's gate sentence naming
      only the in-progress answer. Declined: none.
      `change-workflow run pre-commit meter-inference-usage`: after-functional-change
      and `make check-packaging` passed; `make test` stopped at the bare-metal
      infrastructure-as-code suite, Linux-only, before the suites above, which
      ran directly; the index, tasks, spec-index, decisions, change-names,
      task-references and guidance checks, `openspec validate --strict` and
      `make check-repository` passed; the skills check failed as before this
      change.

## 6. The OpenAI parsing in the domain package

Delivers `arkhai_inference.openai`: a request's model, stream flag and pre-flight
bound, the forced `stream_options`, the usage in a body and in a server-sent-event
stream, and the count of content-bearing deltas (D4, D5, D14); implements inference
"The pre-flight bound is computed without a tokenizer". Touches
`domains/inference/src/arkhai_inference/openai.py` (package `arkhai-inference-domain`).

- [x] 6.1 Compute the bound (D4): prompt tokens per prompt form, a non-text chat part
      bounded by the route's context, completion tokens by prompts, `n`, `best_of`
      and the least limit. Verify with `domains/inference/tests/test_openai.py`
      (unit): "A request states its completion limit", "A chat request carries an
      image", "A completions request carries several prompts", "A completions prompt
      is a list of token ids", "A request states no completion limit".
      `parse_request(endpoint, body)` reads an `OpenAIRequest` — its model,
      stream flag, prompt count, whether a chat message carries a part that is
      not text, its completion limit, the greater of `n` and `best_of`,
      and what its own `stream_options` ask — and `preflight_bound(request,
      context_length=, max_completion_tokens=)` answers the bound as the
      authority's `UsageBound` fields. A body a bound cannot be computed for —
      not UTF-8, not a JSON object, no model, a non-boolean `stream`, a limit,
      `n` or `best_of` that is not a positive whole number, a completions
      `prompt` neither a string nor a non-empty list of token ids, or of
      strings and token-id lists (whose inner lists are not read), or JSON
      nested past the parser's depth — raises `InvalidRequest`, and so does
      `preflight_bound` for a bound past 2^53 - 1 completion tokens; the meter
      answers it `400` before anything is charged (section 7). Unit: the five scenarios with bodies of exactly the
      sizes they name (the token-id prompt is 1,000 single-digit ids padded to
      5,200 bytes), a string prompt, a prompt of three token-id lists, a chat
      message of text parts alone bounded by its bytes, the route's limit,
      both request limits on either endpoint, the context cap for one prompt
      and for two, `n` on a chat request, fourteen unreadable bodies, a
      UTF-16 one among them, and the largest bound and the next.
      Outside the plan, in the delta: a request giving both
      `max_completion_tokens` and `max_tokens` is bounded by the greater, not
      the least, since a model server honours one of them — vLLM's chat
      endpoint the first and its completions endpoint the second — so the
      least let a buyer reserve one token and be served many; and a body is
      read as UTF-8 alone, since `json.loads` accepts UTF-16 and UTF-32,
      whose bytes undercut a UTF-8 bound. "The pre-flight bound is computed
      without a tokenizer" says both; D4's "the least of the request's
      `max_completion_tokens` or `max_tokens` where given" reads as either
      where one is given, and is the design's to restate at closeout.
- [x] 6.2 Rewrite a streamed request's `stream_options` (`include_usage`, and
      `continuous_usage_stats` for a `continuous_usage` route), read usage from a body
      and from an event stream, strip a usage-only chunk and per-chunk usage the
      client did not ask for, and count content-bearing deltas (D5). Verify in
      `domains/inference/tests/test_openai.py` (unit) over recorded event streams.
      `forwarded_body` leaves an unstreamed body as received and adds the two
      options beside the client's own to a streamed one. `usage_counts` maps an
      OpenAI usage block onto the record's counts, the cached tokens
      (`prompt_tokens_details.cached_tokens`) taken out of the prompt tokens;
      a block it cannot read — a missing or negative count, a boolean, more
      cached than prompt tokens — reports nothing, so the meter settles such a
      response `unmeasured`. `usage_from_body` reads an unstreamed response's.
      `EventStream` reads a stream one whole event at a time as it is relayed,
      in any of the format's line endings: `feed` answers the events to relay,
      the usage-only chunk dropped unless the client asked for usage and a
      chunk's own usage removed unless it asked for continuous usage, every
      other event relayed byte for byte; it keeps the last usage reported, and the
      count of choices carrying generated content (chat `content`,
      `reasoning`, `reasoning_content`, `refusal` or `tool_calls`, completions
      `text`); `finish` answers the bytes after the last
      whole event. An event ends at a blank line in one line-ending form, as
      the servers write it, and the framing is read here because an
      event-stream parser answers fields, not the bytes the relay passes on.
      Unit, over two hand-written streams in the OpenAI interface's shape, one
      with usage at the end and one with cumulative usage on every chunk: the
      first relayed with and without the usage-only chunk; the second relayed
      whole with no usage, with the usage-only chunk alone, and as sent; an
      unrelated client stream option forwarded beside the usage; an event
      split across three reads relayed once whole, carriage-return line
      endings with an `id:` line kept on a rewritten event, the per-choice
      count, and a trailing partial event; 49 passed. The streams are the
      repository's own claim of a server's shape; the lane's model stub and a
      real server are section 9's and validation's. Against the round's base
      (`test-before`) the file fails at collection, the module absent there,
      which shows the module is new rather than each rule.
- [x] 6.3 Verification point: `make -C domains test-inference` (unit). End-to-end:
      none until section 9.
      `make -C domains test-inference`: the domain package 293 (244 before,
      this section's 49), service 84, storefront 139, buyer 29, gateway
      service 40; `test_distribution.py`'s wheel check names `openai.py`. The
      domain package's version stays 0.4.0, one step above the landing branch
      since the dependency merge. End-to-end: none until section 9 puts the
      meter in the lane.
      `change-workflow run pre-commit`: the relock, `make check-packaging`
      and every repository check passed; `make test` stopped at the
      bare-metal infrastructure-as-code suite, Linux-only, before the suites
      above, which ran directly; the skills check failed as before this
      change. After the fixes below, `openspec validate --strict` and `make
      check-repository` passed again.
      Fresh-context check: fixed the bound of a request giving both limits
      and of a body not in UTF-8 (above), test comments calling hand-written
      streams recorded, the claim that a client's other stream options are
      kept (now tested), the continuous stream relayed unasked and the
      usage-only chunk asked alone (now tested), the string, token-id-list and
      text-part prompt forms (now tested), the verification point run
      narrower than it names, the prompt forms' wording, the framing's reason
      and its line endings, and the wheel check's module list. Declined: none.
      Handoff for section 7: the meter reads a request with
      `parse_request`, answers `InvalidRequest` `400`, reserves
      `preflight_bound` over the route's `context_length` and
      `max_completion_tokens`, forwards `forwarded_body`, reads an unstreamed
      answer with `usage_from_body` and relays a stream through an
      `EventStream` built from the request's `usage_asked` and
      `continuous_usage_asked`, settling from its `usage`, or, cut off on a
      route without continuous usage, from its `content_deltas`.

## 7. The metering service

Delivers the meter executable (D1, D2, D3, D5, D14); implements inference "The
metering service admits a request against its grant before the model server", "One
meter serves the routes its configuration names", "The meter measures what each
response consumed", "The buyer's credential stops at the meter", "Streaming
responses are relayed unbuffered", "The meter and buyer carry verification seams for
a later proof" (the meter's half) and "Each inference party, the meter included, sets
its time through its own control" (the meter's part). Touches
`domains/inference/meter-service/` (new package `arkhai-inference-meter-service`: `pyproject.toml`,
`Dockerfile`, `Makefile`, `src/inference_meter_service/`, `tests/`).

- [x] 7.1 Create the distribution and its settings through the shared configuration
      loader (D14): `[[routes]]` with `route_id`, `upstream_base_url`,
      `upstream_credential_file` and `continuous_usage`; the storefront and registry
      addresses; the authority; `time.source`; the control token in a secret
      profile; two routes with one served name refused at startup; its
      `test-inference-meter` target in `domains/Makefile`. Verify with
      `domains/inference/meter-service/tests/unit/test_config.py` and
      `domains/inference/meter-service/tests/unit/test_dockerfile.py` (unit; the image sets
      only resolver variables and builds from digest-pinned inputs).
      Outside the plan, the paths: the meter is `domains/inference/meter-service/`,
      the distribution `arkhai-inference-meter-service` and the module
      `inference_meter_service`, since `make check-architecture` reads a path
      whose last segment ends in a role word (`service`) as an executable
      composition and a path ending in `meter` as a specialization library;
      the proposal's "New paths" and this plan's paths follow, and the make
      targets keep their names (`test-inference-meter`, with
      `test-meter-service` in `domains/inference/Makefile`). Settings load
      through a Dynaconf settings source built as the inference service's is
      (D14), under the `INFERENCE_METER` prefix (`settings.toml`,
      `settings_source.py`, `config.py`): `[[routes]]`, the
      `[authority]` it signs toward as `service` with its credential file,
      its one or two principals, its timeouts, the settle's attempts and
      retry, and the routes' refresh and retry periods; `[market]`,
      `[upstream]` and `[time]`, the control token from a secret profile.
      Only the meter's own top-level keys are read, since the loader keeps
      its options beside them. Each layer's routes are added to the earlier
      layers', so a profile can add a route; a `route_id` named twice is
      refused at startup, and two configured routes serving one model name
      when the routes are read (`routes.py`, `RoutesRefused`, which the
      service reports and never retries). The authority itself refuses a
      second enabled route serving a name in one pool (`route_service_taken`),
      so two enabled routes clash only across pools; the refusal is proven by the route
      table's unit tests and the readiness suite below, over a scripted read.
      The meter then starts but never becomes ready, its health naming the
      two routes, as a refused listing left the gateway; outside the plan,
      the spec delta's "One meter serves the routes its configuration
      names" says so, where it said such a configuration is refused at
      startup, and the strict validation passes. `test_config.py` (unit): the configuration over the defaults,
      a secret profile's control token, a profile's routes added, an
      environment override, no route, a route named twice, five upstream
      addresses every forward would fail on, a string for
      `continuous_usage`, zero and three principals, an unknown key, the
      secret file's reads, and the route table: the configured enabled
      routes by model, a route not registered as an inference route, and
      two routes serving one model, enabled or not; `test_dockerfile.py`
      (unit): every base digest-pinned, the wheelhouse's digest declared
      before the wheelhouse is copied and recorded as the image's
      `org.arkhai.wheelhouse-digest` label before the cross-stage copy
      (`images.md`), and every variable the runtime's `ENV` instructions set
      a resolver variable (`CONFIG_DIRECTORY`) or `PATH`. `uv.lock` written by `make lock`.
- [x] 7.2 Read the authority's routes as `service` on a period, build one gate per
      configured route with its scope and purchase pointer, serve `GET /v1/models`,
      and answer an unknown, unconfigured or withdrawn model `404` uncharged (D2).
      Verify with `domains/inference/meter-service/tests/integration/test_meter_against_authority.py`
      (application integration, a stub model server and an authority serving the
      metered routes with section 4's contribution composed by the test's own
      fixture, since the inference service composes it only from section 9; 9.2
      runs the suite against the service): "One meter serves two models", "A client lists the models", "A
      configured route is withdrawn", "A request names an unlisted model", "A key
      bought for another model is presented".
      `main.py`: `MeterService` answers `503` until the routes are first
      read, reads them again every `routes_refresh_seconds` through
      `refresh_routes` (a failed read keeps the routes last read; a clash
      met then is 45 F2's, under 12.3), each period waited out through its `pause` seam,
      and serves the control paths whatever its state; `create_app` reads every
      credential a setting names, so a missing one stops the start.
      `meter.py`'s `Meter` builds one gate per configured route, scoped to
      its served name and route identity, with the purchase pointer naming
      the served name and the configured storefront and registry.
      `test_meter_against_authority.py` (application integration: the meter
      from its own `create_app`, started through its lifespan, against the
      inference service in process with metering composed by the test's own
      fixture, `tests/integration/authority.py`, routes registered and keys
      issued through the operator's and the storefront's typed clients, each
      key's grant pinning a usage price and no request charge, the model
      servers scripted at their HTTP boundary): two models from two servers
      each charged against its own key; `/v1/models` naming the enabled
      route alone; a route withdrawn at the authority answered `404`
      uncharged after `refresh_routes`; a model of a route the meter is not
      configured for `404`; an unlisted model `404` with no call to the
      authority; a key for another model `403`, untouched; an unreadable
      body `400`; a completions request metered as a chat one is. The suite's
      meters read their routes once, and again only through `refresh_routes`,
      their `pause` never ending. The meter's interface is OpenAI's, which no
      client of this repository speaks, so the suite calls it over raw HTTP:
      the gap `integration-tests.md` names, recorded here.
      `test_readiness.py` (application integration: the service started
      through its lifespan over a scripted route read, each period ended by
      the test through `pause`): a refused route table leaving the meter
      unready and never read again; an authority not yet answering asked
      again each retry period until it does; a refresh unanswered
      keeping the routes last read, and the next read replacing them.
      Outside the plan, the service's bindings: `POST
      /api/v1/keys/{key_id}/reserve` and `/settle` and `GET
      /api/v1/usage-reports`, planned in 9.2, are bound here in
      `keys_controller.py` (the usage-report read passing the admitted
      role as its reader), because this suite's authority serves them; with
      no metering composed, as the service still starts, reserve and settle
      are refused as an authority metering nothing refuses them.
      `test_route_contract_coverage.py` now requires every contract mounted,
      which fails at the round's base (`test-before`: the metered contracts
      unserved). `domains/inference/service/tests/integration/test_metering_routes.py`
      (application integration, through the gate's tokens client in the
      meter's role and the family's authority client): the service as its
      startup composes it refusing reserve and settle as calls
      (`call_refused`) while the same client verifies the key, its balance
      untouched;
      the usage reports read by the storefront and the operator, and refused
      the meter's role `403`. The service's tests sign the `service` role as
      the meter, `METER_SIGNER`, a new development seed, and name it so;
      service suite 88 passed.
- [x] 7.3 Admit and forward (D3): verify, run the hook, reserve the bound, refuse `402`
      with `balance`, `available`, `required` and the pointer, replace the buyer's
      credential with the route's, relay unbuffered, then settle. Verify in
      `test_meter_against_authority.py`: "The bound exceeds the free allowance", "A
      metered request is charged what it consumed", "A request is forwarded", "A
      completion is streamed", "No proof format is configured".
      In `test_meter_against_authority.py`: a bound pricing at 3 against a
      free allowance of 2 refused `402 insufficient_credits` with balance 2,
      available 2, required 3 and the pointer, nothing forwarded; 1,203 and
      311 tokens charged 3, the settle carrying those counts `completed`,
      and the hold released (a key of 17, bounded at 14 a request, admitted
      twice, balance 11); the model server receiving the route's own
      credential, or none, never the buyer's; the first event of a stream
      reaching the client before the model server sent its second; with no
      hook configured, admitted and forwarded; a hook given the key's terms
      and digest as verification returned them and refusing before any
      reserve. Against the round's base the file fails at collection, the
      package absent there.
- [x] 7.4 Measure and cut off (D5): the meter's deadline from `hold_seconds` less its
      settle margin; a disconnect closed at the last cumulative usage or drained;
      a stream cut off settling `cancelled` from cumulative usage or counted deltas;
      an unstreamed cut-off answered `504` and settled `unmeasured`; a `hold_seconds`
      within the margin answered `503` with nothing forwarded; `failed` and
      `unmeasured`. Verify with `domains/inference/meter-service/tests/integration/test_streams.py`
      (application integration, the stub model server stepping its chunks): every
      scenario of "The meter measures what each response consumed".
      The deadline is the reserve's send instant plus `hold_seconds`, less
      `GateConfig.settle_budget_seconds`, waited out through the meter's
      `expire` seam; the suite's `Deadline` double waits until the test
      passes it, so no test waits on time. A stream is driven through the
      meter as an ASGI application (`tests/integration/meter.py`,
      `Exchange`), each part read as sent and the client's disconnect sent
      when the test leaves, since an HTTP client over ASGI collects a body
      first and a socket would make the disconnect's arrival a race.
      `test_streams.py` (application integration, the model server stepping
      its events, each settle read as the meter sent it): a stream relayed
      as asked, `include_usage` forwarded and no usage-only chunk relayed,
      settled `completed`; a continuous route asked for
      `continuous_usage_stats`, its chunks relayed without usage; a client
      leaving a continuous route, the upstream closed after two events and
      `cancelled` at the last usage; a client leaving a route reporting usage
      at the end, read to its end and `cancelled` with that usage; a
      continuous stream cut off at the deadline, the client's stream ended
      and `cancelled` at the last usage, every wait no longer than the hold
      less the margin; 40 content-bearing deltas and one empty cut off,
      `cancelled` with 40 completion tokens and no prompt tokens, charged 2;
      an unstreamed request unanswered at the deadline `504`, `unmeasured`,
      charged nothing; a hold of the margin's length `503`, reserved,
      nothing forwarded or settled; a `503` from the model server relayed
      and `failed`, streamed or not; an unreachable model server `502`
      `failed`, streamed or not; no usage `unmeasured` with the hold
      released; a stream with no usage `unmeasured`; a stream broken
      mid-answer `cancelled` from its two deltas. `test_measurement.py`
      (unit): the outcome from what a stream reported and how it ended.
      Beside the plan: a streamed request cut off before its answer began is
      answered `504` and settled `unmeasured`, as an unstreamed one, since
      nothing was relayed or read; a transport break mid-stream settles
      `cancelled`, from the last usage or the deltas read. The forwarding of
      a reserved request runs as work the meter tracks, shielded from the
      request's cancellation, so its settle is sent whatever becomes of the
      client, and a stream begun for a client already gone is relayed to no
      one. Each of these is tested: a streamed request unanswered at the
      deadline `504`, `unmeasured`; a request whose handling is cancelled
      before its answer settled all the same, `completed` unstreamed and
      `cancelled` streamed; a failed stream's body breaking, relayed empty and
      `failed`; and, on a route reporting cumulative usage, a stream begun
      for a handling already cancelled closed before any of it is read,
      `cancelled` at no token.
- [x] 7.5 Serve the time control behind the control token (D14). Verify with
      `domains/inference/meter-service/tests/integration/test_time_control.py` (application
      integration): "The meter's time is set before it has read its routes", "A
      control call carries another token", "An injected meter has no control token",
      "A wall-time meter serves no control", and with
      `domains/inference/service/tests/integration/test_system_time.py`, "The meter's
      role reaches the service's time routes".
      `time_control.py` serves `POST /test/time` and `GET /test/status`
      behind the bearer token under injected time, ahead of the readiness
      gate. `test_time_control.py` (application integration, the control
      driven through the lane doubles' typed `ControlClient`): the time set
      and read before the routes are read, the health `503`; a backward and
      a non-integer setting refused, changing nothing; a missing header,
      another scheme and another token refused `401`; a request metered at
      the instant the control set, years from the wall clock; a wall-time
      meter answering `404` with nothing forwarded; an injected meter with
      no control token refused naming `time.control_token`; and
      `configured_app` from a mounted configuration directory installing and
      announcing injected time, its control answering before its routes are
      read; on wall time a control call answered not ready, as any path,
      rather than by a control; and refusing a misspelled source naming
      `time.source`. The calls carrying another token are rejection-path
      tests, asserting the `401` alone.
      `test_system_time.py`'s case is now "the meter's role reaches neither
      time route", `403` for each (application integration); service suite
      84 passed.
- [x] 7.6 Verification point: `make -C domains test-inference-meter` (unit and
      application integration). End-to-end: `e2e_inference_deal` once section 9 puts
      the meter in the lane.
      `make -C domains test-inference-meter`: 85 passed. `make -C domains
      test-inference`: the domain package 293, service 88, storefront 139,
      buyer 29, gateway service 40, meter 85. End-to-end: none until section
      9 puts the meter in the lane; nothing is owed by validation.
      `test-before` at the round's base: `test_route_contract_coverage.py`
      fails on the unserved metered contracts; the meter's suites fail at
      collection, the package absent there.
      `change-workflow run pre-commit`: the relock, `make check-packaging`
      and every repository check passed; `make test` stopped at the
      bare-metal infrastructure-as-code suite, Linux-only, before the suites
      above, which ran directly; the skills check failed as before this
      change.
      Fresh-context check, twice. Fixed: service-level tests of the new
      bindings; a `pause` seam on the route loop, so no test waits out a
      retry; the readiness tests at integration level; a Dockerfile comment
      naming a target not yet defined; the wheelhouse digest argument and
      label `images.md` asks; the rejection-path test asserting its status
      alone; two undeclared-use dev dependencies; tests for a streamed
      request cut off before its answer, a handling cancelled before its
      answer on each kind of route, and a failed stream's broken body; an
      unreachable guard in the time control; the configured meter's control
      shown through requests rather than its fields; the service-role tests
      named for the meter; 9.2's correction; the image test reading every
      variable an `ENV` sets; a docstring the streamed cut-off outdated; a
      refusal asserted by its reason; every wait on the meter bounded; the
      spec delta's startup refusal (7.1). Declined: the meter's OpenAI
      interface called over raw HTTP, recorded in 7.2 as the gap no client
      of this repository closes; the settings source built as the
      inference service's own rather than through `market_config`'s
      loader, as D14 has it; `test_canonical_client.py`'s `_gateway` helper,
      which drives the per-request consume section 9 rewrites; the readiness
      suite's scripted read, since `test_meter_against_authority.py` reads
      the routes through `create_app`'s own client against the authority.
      Handoff for section 9: build the image with `--build-arg
      WHEELHOUSE_DIGEST` from `scripts/wheelhouse_digest.py`, as
      `build-bare-metal-storefront` does; the inference service and
      storefront images carry no such label, which `images.md` asks of
      them too. The meter reads its routes every `routes_refresh_seconds`
      on its `pause`, `asyncio.sleep` in a deployment: no control holds or
      steps that loop over HTTP, so a lane scenario needing a route
      withdrawn to take effect needs one, or a short period. The meter's
      suites read the inference service, the authority and the gate from
      `.dist`, so rebuild those wheels before trusting them, and the
      fixture composing metering in `tests/integration/authority.py`
      gives way to the service's own composition once 9.2 lands (9.2 runs
      the suite against both). A key's grant pins usage prices and no
      request charge here, through the authority client's issuance; the
      storefront's signed evidence still refuses that until section 8.
      Implementation review 35's triage, the fixes (D2, D3 and D5 amended,
      the delta with them):
      - 35 F1: on a `continuous_usage` route a stream stopped early is settled
        from the last usage of each choice, summed, each prompt counted once,
        since vLLM's chunk counts its own choice alone and its final chunk the
        whole response (`EventStream.usage`, `OpenAIRequest.choices_per_prompt`;
        read in vLLM 0.10.2's source, not run). Unit, `test_openai.py`:
        interleaved choices of one prompt, two choices of each of two prompts,
        a whole-response usage on a chunk of no choice and of several, and `n`
        read apart from `best_of`. Application integration, `test_streams.py`:
        a client leaving two prompts' two choices, settled 50 and 14.
        `settings.toml` says which form `continuous_usage` names.
      - 35 F2: what is forwarded, and the stream's reader, are built before the
        reserve, the client's `Content-Type` and `Accept` as raw bytes, and an
        error after the reserve settles the request `failed` before it
        propagates (`_Settle.ensured`). Application integration: a non-ASCII
        `Accept` forwarded as sent and charged; a send raising an unexpected
        error, streamed or not, answered `500`, settled `failed`, and the key's
        next request admitted where its hold would have refused it; a stream
        whose closing fails after the cut-off, ended for its client and settled
        `failed`. A stream the meter itself cannot read is one of those errors,
        and is not taken for one its server broke off: a chunk nested past the
        parser's limit ends the client's stream, settled `failed`. D6 stands
        (18 F5): the leak came from the meter's order of work, not from the
        gate's map.
      - 35 F3: the behaviour stands, and the delta, D5, D2 and
        `measurement.py` say it: a stream unanswered at the deadline `504` and
        `unmeasured`; one its model server breaks off `cancelled` from what was
        read; an unstreamed answer broken while it is read `failed`; two routes
        serving one model leaving the meter unready.
      - 35 F4: the upstream client has no connection limit (`main.py`).
        Application integration, over a loopback socket since the limit is the
        client's own: 101 requests all reach a server answering none until then.
      - 35 F5, outside the plan: the operator handbook's "The address is the one
        buyers call" names what checks the key, not the removed gateway.
      Evidence: `make -C domains test-inference`: the domain package 288
      (unit), service 97, storefront 136, buyer 29, meter 96 (unit and
      application integration). `test-before` at `ad601c95e`, the meter's files
      over wheels rebuilt from that commit: the five new domain cases fail, the
      names they read absent there; in the meter's, the two-prompt case settles
      20 and 5, the unexpected errors leave the next request `402`, the failed
      close and the 101 requests time out, the non-ASCII header raises, and the
      unreadable chunk settles `cancelled`. The unstreamed answer broken while
      it is read passes there, so it shows that behaviour kept.
      `change-workflow run pre-commit`: the relock, `make check-packaging` and
      strict validation pass; `make test` stops at the Linux-only bare-metal
      infrastructure-as-code suite, so the suites above ran directly; the
      skills check fails on the missing Codex link, and the citation check on
      the two passages of `openspec/specs/api-family/architecture.md` 13.9
      rewrites, all as before this fix. End-to-end: `e2e_inference_deal` runs
      the meter, with one choice and one prompt; validation's pipeline runs it.
      Fresh-context check, once. Fixed: the meter's own error in reading a
      stream, settled `cancelled` and unreported; two delta scenarios and D5's
      loss still at the single counter; `unmeasured`'s definition; the
      completions case answered with chat chunks; the upstream's closing at the
      deadline, unasserted; an unstreamed answer broken mid-read, untested; the
      loopback server answering before it read a body; wording that called
      per-choice usage cumulative; the handbook's sentence, which fitted
      inference alone. Declined: settling a stream whose closing fails from
      what was read, since it is an error of the meter's own and charges the
      buyer nothing; `EventStream`'s `choices_per_prompt` without a default, its
      one production caller passing it and the two-prompt case proving so.

## 8. The inference storefront: no pinned charge, no image rate

Delivers the projection that pins no per-request charge and the guard refusing an
image rate in place of the flat-charge guard (D11); implements inference "The
issuance projection names the served model and pins the accepted terms" (as section
1 folds it) and "A listing publishes no image rate the meter cannot count". Touches
`domains/inference/storefront/src/inference_storefront/issuance.py` and the
request-priced guard (`rate_card_guard.py` as the pricing change leaves it), package
`arkhai-inference-storefront`; and the family's signed issuance evidence,
`domains/api/src/arkhai_api/evidence.py`, package `arkhai-api` (18 F3).

- [x] 8.1 The projection pins the selected option's price and no request charge
      (D11). The signed issuance evidence (`IssuanceEvidenceBodyV1`) admits a
      terms digest with no request charge and refuses a charge without one, as
      section 3a left the issuance request; section 3a's handoff found it
      refusing the pairing the projection issues (18 F3). `arkhai-api` stands one
      step above the landing branch, so no bump unless the landing branch has
      moved. Verify with `domains/api/tests/unit/` (unit) for the evidence, and
      with the storefront's issuance tests under
      `domains/inference/storefront/tests/` (unit) and the application-integration
      case "A token-priced option with no request rate is bought" in
      `domains/inference/storefront/tests/integration/` (issuance succeeds and the
      key's `verify` returns no charge).
      `domains/api/tests/unit/test_evidence.py` (unit): terms with a charge
      sign both, terms with no charge sign the digest alone and verify, a
      charge with no terms is refused; `make -C domains/api test` 131
      passed. The projection (`issuance.py`) pins the option's price and
      digest and no `request_charge`;
      `tests/unit/test_issuance_projection.py` (unit) shows it for a
      token-priced option with no request rate and for two options of one
      listing. "A token-priced option with no request rate is bought" is
      `tests/integration/test_token_priced_purchase.py` (application
      integration: the buyer negotiates and settles through the storefront's
      typed client, the chain scripted at the escrow verifier and the
      authority at its HTTP boundary): the deal settles and the issuance
      request pins the option's price, its request rate zero, and no charge.
      `tests/integration/test_issuance_request.py` (library integration: the
      fulfillment over a migrated database, the authority scripted at its
      HTTP boundary) shows the request's label, digest and terms and no
      charge; `test_reprice_before_fulfillment.py` (application integration)
      and `test_materialization_delivery.py` assert the request names no
      charge. The authority here is scripted, so the key's `verify`
      returning no charge for terms with none is the authority's own
      evidence, `domains/api/authority/tests/integration/test_keys_service.py`'s
      "an issuance with terms and no charge stores the terms alone"
      (library integration), unchanged here; the two meet first in
      `e2e_inference_deal` (8.3). The inference domain package re-exports
      `IMAGE_RATE` beside its other rates for the guard; `arkhai-inference-domain`
      stands at 0.4.0, one step above the landing branch's 0.3.0. Versions:
      `arkhai-api` 0.4.0 and `arkhai-inference-storefront` 0.3.0 stand one
      step above the landing branch's 0.3.0 and 0.2.0, so no bump.
      `test-before` at section 7's commit: the evidence's two new cases fail
      (the validator refused terms with no charge); the projection's two
      cases fail (it pinned a charge); the issuance request's case fails;
      the purchase case fails on the harness, whose `offered_listing` took
      no token rates there, so it shows less than the behaviour.
- [x] 8.2 Replace the flat-charge guard by the image-rate guard (D11): an option with
      token rates publishes; one with a non-zero image rate is refused naming it.
      Verify with the guard's unit tests and the application-integration case "An
      image rate is configured" (nothing published).
      The guard is `option_guard.py` (the plan's `rate_card_guard.py` is
      its earlier name): `image_rate_refusal` and `MeteredTerms` replace
      `request_priced_refusal` and `RequestPricedTerms`. `tests/unit/test_option_guard.py`
      (unit): an image rate refused naming it; token, free-request and
      fractional-request options publishable.
      `tests/integration/test_option_guard_refusal.py` (application
      integration: the storefront's derivation route, with its own registries
      double): "An image rate is configured" refused `payload_unbuildable`,
      naming the image rate, nothing listed or published; one option priced
      in tokens at a zero request rate publishes. `test-before` at section
      7's commit: the unit file fails at collection (`image_rate_refusal`
      absent); the publishing case fails (refused there); the image case passes there,
      since the flat-charge guard refused an image rate as it refused every
      non-request rate, so the case shows the refusal kept, not added.
- [x] 8.3 Verification point: `make -C domains test-inference-storefront`
      (unit and application integration). End-to-end: `e2e_inference_deal` in
      section 9.
      `make -C domains test-inference-storefront`: 136 passed, once `make -C
      domains dist-api dist-inference-domain` rebuilt the wheels the
      storefront reads from `.dist`; `make -C domains test-inference`: the
      domain package 293, service 88, storefront 136, buyer 29, gateway
      service 40, meter 85. End-to-end: `e2e_inference_deal` once section 9
      runs the meter in the lane; nothing is owed by validation. From this
      section's commit until section 9's, `e2e_inference_deal` is expected
      to fail: the lane still runs the gateway, which charges a key's pinned
      `request_charge`, else its offering's default of zero, so a key the
      storefront now issues is served free, and the scenario's balances
      after its charged requests do not hold. A validation of this commit
      reads that failure as the section's, not the environment's.
      Fresh-context check, once. Fixed: an unused import; the cards'
      `usage` docstring; the guard's integration case narrowed to one
      representative, the variants left to the unit test; the service
      test's added `verify` assertion removed, the authority's own test
      showing it; `IMAGE_RATE` re-exported rather than read from the
      domain's submodule; a repeated assertion; the purchase case moved to
      application integration and the library-integration test named as
      such; the lane's expected failure until section 9, above.
      Handoff for section 9: the domain package's `non_request_priced_rate`
      and `request_charge` (`arkhai_inference/listings/pricing.py`) and
      the domain package's `test_request_priced.py` have no production
      caller left; `e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py`
      imports `request_charge` and asserts it, which 9.4 rewrites, and the
      helpers retire with it. The family's `request_charge` field (contracts,
      selling, issuance request, evidence) stays: terms may still carry one.
      The permanent documents naming the request-priced guard are
      closeout's.

## 9. The gateway goes; the stack and the lane run the meter

Delivers the gateway's removal, the inference service composing metering, and the
meter in the stack, the lane and the release declarations (D1, D3, D6, D7, D14, D15);
implements api-family's removal of "A gateway in front of a model server is one
family library" and its metering requirements through the running service, inference
"The inference authority refuses an unscoped call", deployment-state "Local inference
stack composition", and test-compatibility "Every party in a lane shares one lane
time the scenario sets" and "The inference lane runs every party on lane time". The
composition and its service-level tests moved here from section 4 at the owner's
direction (workflow log seq 29): composing metering refuses every consume on an
inference key `metered_key`, so it lands with the gateway's removal. Touches
`domains/inference/service/src/inference_service/` (`container.py`,
`controllers/keys_controller.py`; package `arkhai-inference-service`) and its tests,
the family's gateway library and the gateway executable (`arkhai-api-gateway`,
`arkhai-inference-gateway-service`, removed),
`Makefile`, `domains/Makefile`, `domains/inference/Makefile`,
`domains/inference/compose.yml`, `compose.inference-local.yml`,
`compose.inference-lane.yml`, `domains/inference/routes.inference.yaml`,
`domains/inference/routes.inference.lane.yaml`, `e2e-tests/config/config-docker.yml`,
`e2e-tests/config/config-inference-lane.yml`, `e2e-tests/model-stub/`,
`e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py`,
`manifests/release-components.json`, `docs/guidance/repository/published-packages.md`
and the other files `git grep -i gateway` names outside `openspec/`.

- [x] 9.1 Remove `arkhai-api-gateway` and `arkhai-inference-gateway-service` with
      their tests, workspace members, Make targets, image build and release
      components; add the meter's (`build-inference-meter`, its `dist` and `test`
      targets, its release component and its row in `published-packages.md`'s
      distribution table) (D6, D14, D15). Verify with `make check-packaging` and
      `make check-release-components`, and that `git grep -i -E
      'arkhai[-_]api[-_]gateway|gateway[-_]service'` outside `openspec/` and the
      archive finds nothing.
      `make check-packaging` passes (the wheelhouse rebuilt from clean inside
      `change-workflow run pre-commit`), `make check-release-components`
      passes, and the grep finds nothing. The task's and the section's text
      name the two removed distributions rather than their directories, since
      `make check-citations` refuses a path the tree no longer holds; the
      design, the proposal and the change index's row for
      `move-api-family-kit-into-domains` are worded the same way, and so is
      8.3's handoff where it named the retired `test_request_priced.py`. The
      check and `docs/guidance/engineering/documentation.md`, "Citations
      resolve", disagree here: the guidance holds a change's own documents to
      no later removal and says they are never reworded to follow one, and
      the check refuses them. Only how a removed thing is named changed, not
      what any document says; which of the two gives way is the owner's.
      `openspec/specs/api-family/architecture.md` still cites the removed
      directory twice, which 13.9 rewrites, so `make check-repository`
      reports those two citations until then. `make check-version-bumps
      CHANGE_BASE=workspace/feat/compose-inference-domain-stack` passes with
      no further bump: the domain package, whose request-priced helpers retire
      here, stands at 0.4.0 already. Outside the plan:
      six rows of `published-packages.md`'s distribution table named internal
      dependencies their projects no longer declare
      (`arkhai-api-selling`, `arkhai-api-buying`, `arkhai-api-buying-alkahest`,
      `arkhai-inference-storefront`, `arkhai-apicredits-storefront`,
      `arkhai-apicredits-service`); `test-before` shows the table's test
      failing on the same six at section 8's commit, and they are corrected.
- [x] 9.2 Compose section 4's contribution into the inference service's authority
      and bind the reserve, settle and usage-report routes in
      `controllers/keys_controller.py` (D3, D7), with the service-level tests moved
      from section 4: `test_route_contract_coverage.py` requiring every contract
      bound, `test_canonical_client.py`'s consumes refused `metered_key`,
      `test_composition.py`'s composed contribution, and
      `domains/inference/service/tests/integration/test_metering_routes.py`
      (application integration through the typed client): reserve, settle and the
      report read; a reserve without a scope refused `scope_required` ("A caller
      names no scope"); a consume on an inference key refused `metered_key`; a
      report that verifies with `verify_inference_usage_evidence` against the
      service's principal; a reserve and a settle whose request identity is not a
      safe opaque reference refused `422` with nothing held (18 F4); the
      report read's binding passing the admitted request's role as `reader`, an
      operator's read (`admin`) leaving a report the storefront has not read
      kept past its retention (24 F1). Give reserve and settle, `rerun` routes, the
      double-dispatch proof `docs/guidance/engineering/implementation.md`, "Route
      contracts and their HTTP binding", asks of one, in
      `domains/inference/service/tests/integration/test_double_dispatch.py`
      (application integration), as `domains/apicredits/service/tests/integration/test_double_dispatch.py`
      gives its own (section 3's handoff). Run
      `domains/inference/meter-service/tests/integration/test_meter_against_authority.py`
      against the composed service as well as section 7's fixture.
      Correction (section 7): the three bindings, the route-coverage test
      requiring every contract bound, and `test_metering_routes.py` with
      the unmetered service's refusal and the report read through the typed
      client landed in section 7; this task composes the contribution,
      replaces that refusal case with the metered cases above, and adds the
      rest.
      `container.init` composes `build_metering` with the service's own
      signer. `make -C domains/inference/service test`: 97 passed.
      `test_metering_routes.py` (application integration through the typed
      clients): a request held, settled and reported, its report verified by
      `verify_inference_usage_evidence` against the service's principal; a
      bound past the free allowance refused with `balance`, `available` and
      `required`; a missing or partial scope refused `scope_required`; a
      request identity that is no safe opaque reference refused `422` to
      both calls with nothing held, the status read at the typed client's
      transport, since the client reports only a refusal; an
      operator's read leaving a report the storefront has not read kept past
      its retention, the storefront's letting it be pruned; the report read
      refused to the meter's role. `test_canonical_client.py`: `consume` and
      each batch item refused `metered_key`, the balance untouched.
      `test_double_dispatch.py`: reserve retried after another hold and after
      its own settle, settle retried after another settle and after a
      revocation; each first request, and each metered later write, is
      asserted applied. `test_route_contract_coverage.py` (unit) already
      required every contract bound; it gains the reserve and settle roles.
      `test_composition.py` is unchanged: it shows what `build_metering`
      builds, and that `init` composes it is the integration tests' evidence.
      Differs from the plan: the meter's suite no longer composes metering
      itself. Its fixture starts the service through `container.init`, so
      `test_meter_against_authority.py` runs against the composed service
      alone; section 7's fixture composition is gone rather than run as well.
      `test-before` at section 8's commit, the helper module given with each
      file: the held-and-reported case, the free-allowance case, both
      retention cases, the two `metered_key` cases and all four
      double-dispatch cases fail; the scope, request-identity and
      report-role cases pass there, so they show those refusals kept.
- [x] 9.3 Put the meter in the stacks (D1, D2): the route documents' addresses are the
      meter's; the lane overlay runs it on injected time with its control token; the
      lane-time profile names it in the gateway's place; the model stub honours
      `include_usage` with a usage-only final chunk at fixed counts. Verify with
      `e2e-tests/tests/unit/test_domain_stack_configuration.py`,
      `e2e-tests/tests/unit/test_lane_time_profiles.py` and
      `scripts/tests/test_lane_compose.py` (unit): "The full stack is brought up"
      (configuration), "The lane's parties are set together".
      The meter takes only resolver variables from Compose; its settings are
      the profiles in `dev-env/inference-meter/`, which the local overlay
      mounts: `inference-stack`, then one of `model-stub` and `model-server`,
      and in the lane `lane-time` and `lane-control`. The model server is a
      profile of its own because the loader adds each layer's `routes` to the
      ones before, so `INFERENCE_MODEL_PROFILE=model-server` with the Compose
      profile `vllm` replaces `INFERENCE_MODEL_BASE_URL`. The meter's
      development identity is `dev-env/identities/inference-meter.ed25519`, a
      new deterministic value under the meter's label. The model stub reports
      12 prompt and 5 completion tokens on every answer, and on a stream in a
      last chunk of usage alone where `include_usage` asks. The lane's offer
      is priced 10^20 credits a million prompt tokens and 2*10^21 a million
      completion tokens, with no request rate.
      Static configuration tests and unit tests:
      `test_domain_stack_configuration.py` and `test_lane_time_profiles.py`
      (in `make -C e2e-tests test-unit`), `test_lane_compose.py`,
      `test_multi_storefront_compose.py` and `test_committed_time_sources.py`
      (in `make test-release-tooling`). A static configuration test in the
      meter's `test_config.py` validates three profile lists, written in the
      test, through the meter's own loader; that the overlays select those
      lists is `test_lane_compose.py`'s. `make -C e2e-tests/model-stub test`: 11 passed, 6 of them
      failing at section 8's commit.
- [x] 9.4 Update `e2e_inference_deal` so the deal's requests are charged the stub's
      fixed usage at the option's token rates, refused `402` when the bound exceeds
      the free allowance, and charged after a lane-time advance ("A request is
      charged after an advance"). Verify by running the inference lane locally as
      `docs/development/VALIDATION_RUNBOOK.md` runs a lane, or record that the
      pipeline evidence of validation stands for it.
      Ran locally (system): `e2e_inference_deal`, 1 passed, through
      `test-buyer-machine`, on the lane's Compose files under a project name
      and image suffix of this section's own, taken down afterwards. Three
      things differed from `make test-e2e-inference`: a temporary overlay
      named the suffixed images, since the stack names its service images by
      bare tags other checkouts share; it dropped the storefront's `platform`
      pin, which the arm64 host's image store refused for the amd64 image it
      had built; and the dev-chain image was the one this change's last
      validation built, since the host has no `anvil` to regenerate its
      state. `e2e_credits_deal` was not run.
      The scenario shows: each answer reporting 12 prompt and 5 completion
      tokens, and four answered requests together charged that usage at the
      option's rates, read from a balance exact past 2^53; an unlisted model refused `404` uncharged; a
      bound past the free allowance refused `402` with `balance`, `available`
      and `required`; the next request after a top-up admitted; a stream
      relayed as it is produced without the usage the meter asked for; a key
      of another listing refused `403`; and a request answered after an
      hour's advance, the balance then showing the three requests since the
      top-up, that one among them, charged three times and no more. No single
      charge is read on its own.
      Its first run failed on the scenario's own assertion, which read the
      `402`'s counts as numbers: past 2^53 they are decimal text, as
      `api-family`'s "Quantities and balances are exact beyond 2^53" has them.
      `non_request_priced_rate`, the domain's `request_charge` helper and
      their test are retired with the scenario's last use.
- [x] 9.5 Verification point: `make check-packaging`, the unit suites of 9.3,
      `make -C domains test-inference` and `make -C domains test-inference-meter`. End-to-end: `e2e_inference_deal`, which buys
      a token-priced listing and is charged through the meter; `e2e_credits_deal`,
      unchanged.
      `make check-packaging` passes. `make -C domains test-inference`: the
      domain package 283, service 97, storefront 136, buyer 29, meter 88;
      `make -C domains test-inference-meter`: 88. `make -C domains test-api`
      and `make test-release-tooling` pass. `make -C e2e-tests test-unit`:
      1718 passed, 1 skipped, 2 failed, `test_vm_guest_isolation.py` left out:
      that module and the two `test_scenario_lane_holds.py` cases need
      `socket.AF_PACKET`, which macOS lacks, and fail at section 8's commit
      too. `change-workflow run pre-commit`: `make test` stops at the
      bare-metal infrastructure-as-code suite, which needs Linux, so the
      projects after it in that target did not run there and the suites above
      were run directly; the skills check fails on the missing Codex link to the
      skill `engineering-guidance-intake`, as before this change; the
      citation check as 9.1 says.
      End-to-end confirmed: `e2e_inference_deal`, token-priced and charged
      through the meter, for the composed service's reserve and settle, the
      stack and the lane's time. No scenario reads a usage report, consumes
      on an inference key, repeats a metered call or runs the `model-server`
      profile: the service's suite and the static configuration tests are
      their evidence. `e2e_credits_deal` is unchanged and was not run here;
      validation's pipeline runs it. The section has no line owed by
      validation.
      Fresh-context check, once. Fixed: the request-identity case, which
      signed raw what the typed client can send; the claims above that said
      more than their tests; the two gaps the handoff alone recorded, now rows
      of the change index; the promotion 13.9 did not name; the service's
      package description and a test docstring. Declined: restoring the
      removed paths in the change's documents, for the reason 9.1 gives; and
      moving the constants two integration modules repeat into
      `signed_service.py`, a preference, each module reading whole as it is.
      Handoff. Section 12: `docs/development/DEPLOYMENT_AND_CONFIG.md` still
      names the gateway and `INFERENCE_GATEWAY_*` in its time-source and
      lane-settings tables, and needs `INFERENCE_MODEL_PROFILE` and
      `dev-env/inference-meter/`, and it calls `PROVISIONING_MODE` the one
      value a run supplies, which `INFERENCE_MODEL_PROFILE` joins. 13.9 gains
      the passages this section makes stale, in its correction. The lane's second model, `other-instruct`, is
      registered at the meter's address and absent from the meter's
      configuration, which is what its `404` shows. The meter rereads the
      authority's routes on its own interval with no control to step it, and
      the inference service and storefront images, like the API-credits ones,
      carry no wheelhouse digest label: both are unowned rows of the change
      index.

## 10. The storefront's commercial ledger

Delivers the ledger in the family's selling library and the inference storefront's
usage verifier (D7, D8, D13, D17); implements api-family "A storefront keeps a
commercial ledger of reported usage" and market-composition "Marketplace roles hold
no payment ledger". Touches `domains/api/selling/src/arkhai_api_selling/`
(`contributions.py`, `migrations.py`, a new `usage_ledger.py`, `lifecycle.py`;
package `arkhai-api-selling`) and `domains/inference/storefront/src/inference_storefront/`
(`container.py`; package `arkhai-inference-storefront`).

- [x] 10.1 Add the optional usage contribution to `SellingContributions` and the
      ledger's tables to `selling`'s chain under the table prefix (D8). Verify with
      `domains/api/selling/tests/unit/test_contributions.py` (unit) and
      `domains/api/selling/tests/integration/test_migrations.py` (library
      integration).
      `SellingContributions.usage_reporting` is a `UsageReporting` of two
      callables: `read` names the key, request and grant a report states,
      unverified, so the library can find the grant; `verify` holds the report
      to that grant and returns the derived charge and the debit. One table,
      `<prefix>_usage_ledger`, where the plan said tables: an entry for each
      position read, or for each run of missing ones, so the ledger's position
      is its highest entry and cannot disagree with it. The migration,
      `20261214_001_usage_ledger`, sits among the family's own, before core's
      admission migrations, and adds an index on the key a delivery's public
      result names, by which a report finds its grant. `MIGRATIONS` became
      `storefront_migrations(table_prefix)`, since the table's name is the
      prefix's. `tests/unit/test_contributions.py` (unit): unset by default.
      `tests/integration/test_migrations.py` (library integration): a
      database migrated without the ledger, holding a delivery, gains the
      empty table and keeps the delivery. The API-credits storefront runs the
      same chain, so its recorded schema
      (`domains/apicredits/storefront/tests/fixtures/baseline/schema.json`) is
      re-recorded, 113 lines added and none removed: the migration's ID, the
      empty table and the two indexes.
- [x] 10.2 Implement the ledger's loop (D8): read reports from the last position,
      verify each against the issued grant and the price recorded at acceptance,
      derive the charge, record each key and request once, charge the reported debit
      and record the derived charge beside it, record refusals with their reasons and
      gaps with their positions, and leave the ledger and position unchanged when the
      authority cannot be read. Verify with
      `domains/api/selling/tests/integration/test_usage_ledger.py` (library
      integration over a stubbed report read): "A report is priced into the ledger",
      "A report is under another price", "A debit falls short of the derived
      charge", "A refused report leaves the ledger above the balance", "A report is
      read twice", "A storefront prices reported usage", a gap in positions.
      `usage_ledger.py`: `UsageLedger.step` reads a page after the ledger's
      position, records it in one transaction, and only then reads the next,
      since a read after a position lets the authority prune up to it. A
      failed read raises, so the loop controller records the cycle as failed.
      A grant is found by its key and its fulfillment identity, derived from
      the negotiation: `issuance_progress.fulfillment_uid` cannot serve, as
      the Alkahest stage records the attestation's UID there. A delivery still
      open counts as issued, since a parked attestation leaves its buyer
      holding a live key; a failed one, rolled back, does not. A request
      reported again at another position is refused, naming the first. Each
      refusal and gap is also logged as a warning, with its positions and
      reason. `tests/integration/test_usage_ledger.py` (library integration:
      the migrated SQLite tables and the step, over a stubbed report read and
      a neutral domain whose evidence is unsigned JSON): the named scenarios;
      a gap of one and of two positions; a page recorded before the next read;
      an unreadable authority; reports out of order; top-ups; and amounts past
      64 bits. The library itself refuses an unissued grant or key, a debit
      above the charge and a repeated request; the price, charge and issuer
      are refused by the test's own verifier, so those cases show the refusal
      recorded, and the verifier's decision is 10.3's unit tests. The balance
      a refused report leaves the ledger above is the test's arithmetic, no
      authority's. "A report is read twice" overlaps two steps that read after
      the same position. `tests/unit/test_usage_ledger.py` (unit): a step
      before composition and a bundle without `usage_reporting` refused.
- [x] 10.3 The inference storefront contributes its verifier and registers the loop;
      API credits contributes none and runs none. Verify with an application
      integration case in `domains/inference/storefront/tests/integration/` reading a
      running inference service's reports into the ledger, and with the API-credits
      storefront's suites unchanged.
      `inference_storefront/usage_reporting.py` verifies the signed evidence
      with the domain package; `container.py` composes `USAGE_LEDGER` and adds
      its loop, `usage-ledger`, through the contributed loops, reading at
      `[capacity].poll_interval`, so no setting is added.
      `tests/unit/test_usage_reporting.py` (unit, real signatures): a
      verified report; a rotated issuer; price, grant, key, model and issuer
      mismatches; an altered report; a charge its record does not derive.
      `tests/unit/test_contributions.py` (unit): the loop's step and its timer
      at that interval are registered. `tests/integration/test_usage_ledger.py`
      (application integration): the storefront through its lifespan with no
      timer started, the inference service composed by its container with its
      lifespan not run, a key bought through the storefront, two requests reserved
      and settled through the gate's client, the loop's cycle run through the
      administrator's route, and the ledger's remaining equal to the balance
      the service answers, every report there charged whole. The chain, the quota site and the registries are
      scripted, and the meter itself is not run. The storefront's test
      dependencies gain the inference service, the authority library and the
      gate. The API-credits storefront's tests are unchanged and pass, its
      schema fixture aside (10.1); it contributes no `usage_reporting`, and
      its loops are asserted by its own `test_server_composition.py`.
- [x] 10.4 Verification point: `make -C domains test-api` for the selling library and
      `make -C domains test-inference-storefront`. End-to-end:
      `e2e_inference_deal` runs the loop; asserting the ledger in the lane is
      `strengthen-inference-end-to-end`'s.
      `make -C domains test-api`: vocabulary 131, contracts 166, client 68,
      authority 381, selling 426, kits 50, 10, 101, 36 and 10, gate 232, and
      its ports' suites; `make -C domains test-inference`: domain 288, service
      97, storefront 149, buyer 29, meter 96; `make -C domains
      test-apicredits`: 27, 172, 313, 75 and 13; all passing. `make
      check-version-bumps` passes with no bump. `test-before` at section 9's
      commit: the storefront's `tests/unit/test_contributions.py` fails as it
      is collected, importing the loop's name; the section's other new tests
      import what only it adds too, so they show less than a behaviour
      failing. `change-workflow run pre-commit`: `make check-packaging`
      passes; it fails only as every earlier section records, at the
      Linux-only bare-metal suite, the missing Codex skill link, and the two
      citations of the removed gateway directory, which 13.9 rewrites.
      End-to-end: `e2e_inference_deal` starts the storefront with its timers,
      this loop's among them, by reading; no lane was run here, and the
      scenario does not read the ledger. Nothing is owed by validation.
      Outside the plan: `docs/guidance/repository/deterministic-tests.md`'s
      loop table names the inference storefront's `usage-ledger`, which the
      loop made stale (13.10 reads it); `DEPLOYMENT_AND_CONFIG.md`,
      "Migrations at startup", lists the ledger's migration beside the
      authority's.
      Fresh-context check, once. Fixed: the migration's missing entry there; a
      charge comparison the evidence's own validation makes unreachable; two
      cases moved to unit; the page case, which did not see whether a page was
      recorded before the next read; the settle call, shared by its two tests
      in `deal_parties.py`; a docstring's bare pointer to a companion that
      does not yet describe the ledger; and the claims above. Declined: the
      settle's untyped request, kept in that one helper, since the client's
      typed settle names no chain and extending a core client is outside this
      change.
      Handoff for section 11: `UsageLedger.repository().figures(key_id)`
      answers a key's purchases, charges and remaining as exact integers, and
      a storefront whose bundle contributes no `usage_reporting` has no
      ledger to ask. `remaining` can be negative where an operator raised the
      key's balance by an adjustment and the buyer spent it, since an
      adjustment is no purchase.

## 11. A buyer's key read states the ledger

Delivers the key read's optional `ledger` and the buyer's command printing it (D9);
implements api-family "A buyer reads its own keys through its storefront" (its
`ledger`, as section 1 places it). Touches the key read's model in
`domains/api/contracts/src/arkhai_api_contracts/models.py`, its route service in
`domains/api/selling/src/arkhai_api_selling/route_services.py`, and the `keys`
command in `domains/api/buying/` (packages `arkhai-api-contracts`,
`arkhai-api-selling`, `arkhai-api-buying`).

- [x] 11.1 The model gains an optional `ledger` of `purchased`, `charged` and
      `remaining`; the storefront fills it from its ledger for a metered key and
      passes the authority's `balance` through unchanged (D9). Verify with the
      storefront route's integration tests over a stubbed authority (application
      integration): "A buyer reads a metered key", "A buyer reads an API-credits
      key".
      `OwnerKey.ledger` is a `KeyLedger` of three exact amounts, omitted from
      the answer where unset, so an API-credits key's answer is as it was.
      Each figure is a JSON integer within 2^53 and decimal text past it, as
      the requirement says a balance is carried. `KeyRoutes` takes the storefront's `UsageLedger`, or
      none, and adds each key's figures after the authority's read, so a read
      the authority refuses carries no ledger either. `remaining` is never
      below zero: a key an operator raised the balance of can be charged past
      its purchases, and the figure is unsigned. The api-family delta states
      that floor, and that an adjustment is no purchase, with a scenario.
      `domains/api/contracts/tests/unit/test_models.py` (unit): figures past
      2^53, an answer stating no ledger, a partial and a negative one refused.
      `domains/api/selling/tests/unit/test_route_services.py` (unit): the
      ledger beside a balance it does not equal, the balance as answered.
      `domains/api/selling/tests/integration/test_usage_ledger.py` (library
      integration): nothing remains of a key charged past its purchases.
      `domains/inference/storefront/tests/integration/test_usage_ledger.py`
      (application integration, over the running inference service rather than
      a stub): the buyer's typed read shows 40 purchased and nothing charged
      beside a balance of 26 before the ledger's cycle, and 14 charged and 26
      remaining after it; `test_buyer_keys.py` there (application integration,
      the authority scripted): a top-up and a use the storefront was told
      nothing of move the balance alone. The scenario's own figures, 2,000,000
      and 762, are the two unit suites'. The API-credits storefront's
      `test_buyer_keys.py` (application integration, the authority scripted):
      no ledger. The two recorded OpenAPI documents gain the optional field
      and `KeyLedger`, and change the key's description, nothing else:
      `domains/apicredits/storefront/tests/fixtures/baseline/openapi.json` and
      the authority's, `domains/api/contracts/tests/fixtures/baseline/openapi.json`,
      since both answer the one model; no authority states a ledger.
- [x] 11.2 The `keys` command prints each key's ledger beside its balance, and
      `--json` carries it. Verify with the command's unit tests over a recorded
      answer.
      `domains/api/buying/tests/unit/test_keys.py` (unit): a metered key's
      "Ledger" row, none for a key that states none, and both in `--json`. A
      storefront that cannot be read shows the buyer's own record, which
      holds no ledger. The api-family delta gains, as a modified requirement,
      "The buying library reports a principal's keys", whose account of what
      the command shows had no ledger; nothing else in it changes.
- [x] 11.3 Verification point: `make -C domains test-api` and `make -C domains
      test-inference`. End-to-end: none asserts the ledger; that is
      `strengthen-inference-end-to-end`'s.
      `make -C domains test-api`: vocabulary 131, contracts 169, client 68,
      authority 381, selling 428, kits 50, 10, 102, 36 and 10, gate 232, and
      its ports' suites; `make -C domains test-inference`: 288, 97, 149, 29
      and 96; `make -C domains test-apicredits`: 27, 172, 313, 75 and 13; all
      passing. `make check-version-bumps CHANGE_BASE=<the landing branch>`
      passes with no bump. `test-before` at section 10's commit: the
      contracts', the command's and the route service's new cases fail.
      `change-workflow run pre-commit` fails only as section 10 records.
      End-to-end: confirmed by reading, no scenario asserts the ledger, and no
      lane was run here. Nothing is owed by validation.
      Section 10's handoff said `remaining` can be negative; it is zero there
      since 11.1.
      Handoff: each key read sums every charge the ledger holds for each of the
      buyer's keys, in Python since the amounts pass 64 bits, so its cost
      grows with a key's requests; a running total would bound it (45 F3).

## 12. Configuration and operation

Delivers the operator's and the deployment's account of the meter and its settings
(D2, D3, D5, D14); repository obligation:
[`docs/guidance/engineering/documentation.md`](../../../docs/guidance/engineering/documentation.md)
places a configuration key's meaning beside the capability and an operator's
procedure in the handbook. Touches `docs/development/DEPLOYMENT_AND_CONFIG.md` and
`docs/operator-handbook.md`.

- [x] 12.1 In `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack
      composition" places the meter in the inference stack in the gateway's place,
      and "The time source" names its `time.source` (D14). Verify with `make
      check-doc-citations CHANGE=meter-inference-usage`.
      Beside the two rows the section names: the local and lane overlays' rows
      give the meter's profiles, the committed sources list
      `dev-env/inference-meter/`, and `INFERENCE_MODEL_PROFILE` stands beside
      `PROVISIONING_MODE` as the value an inference run supplies. Outside the
      plan: the full local stack's command gains `-f compose.inference-local.yml`,
      which `docker-compose.yml`'s header gives and without which its inference
      services refuse to start. `make check-doc-citations` passes.
- [x] 12.2 In `docs/operator-handbook.md`, a new "The inference meter" after "Route
      definitions", under "Definition documents": the meter's `[[routes]]` against
      the registered routes, `continuous_usage` and the per-choice usage it names
      (35 F1), and setting `metering.hold_seconds` above each route's longest
      generation, with `metering.report_retention_days` pruning only reports the
      storefront has read (D2, D5, D7, 18 F2).
      Verify with `make check-doc-citations CHANGE=meter-inference-usage`.
      Past the task's words, each from the code: the hold must exceed the
      longest generation by the meter's settle margin, 32 seconds by default,
      since the meter stops that much before the hold lapses; the retention
      should outlast any storefront backup restored, since reports read before
      the restore may be pruned and are then gaps; two routes of one served
      name leave a starting meter unready, but a running one healthy (its
      behaviour as 45 F2 settles it, below), and only removing an entry
      and restarting clears either; and a withdrawn route's sold keys stop
      being served. "Route definitions" links the section. Outside the plan:
      "Injected time" names the inference service's and the meter's status and
      time routes, which it lacked. `make check-doc-citations` passes.
- [x] 12.3 Verification point: `make check-doc-citations CHANGE=meter-inference-usage`
      and `change-workflow run pre-commit meter-inference-usage`. End-to-end: none;
      documentation only.
      The citation check passes; pre-commit fails only on the skills check and
      the two api-family companion citations 13.9 rewrites, as earlier sections
      record. No suite, since no code changed; no scenario exercises it, and
      nothing is owed by validation.
      Handoff: `ARCHITECTURE.md`, `TESTING.md` and the permanent
      specifications and companions still describe the gateway; they are
      13.9's. The inference capability has no `configuration.md`: its keys'
      meanings are in the two services' `settings.toml`, and 13.9 gives the
      companion the meter's settings, so closeout decides whether they merit a
      file of their own.
      Implementation review 45's triage, the fixes (D2, D8 and D9 amended, the
      inference and api-family deltas with them):
      - 45 F1 (section 10): the ledger judges no report by the instant it
        states. The evidence verifier's time and age checks are gone, with the
        clock the library passed it: the ledger was its one production caller,
        and no record depends on the instant. Application integration,
        `domains/inference/storefront/tests/integration/test_usage_ledger.py`: a
        request settled with the service's clock two minutes ahead is charged.
        The two domain cases of a future-dated and a stale report went with
        the checks.
      - 45 F2, which this section's notes had left open (section 7): a running
        meter that reads two routes under one name leaves it with the route
        serving it while that is enabled, and applies the rest of the read
        (`route_table`'s `serving`). A starting one is still refused. A route
        withdrawn during a clash is not served again when enabled, until the
        meter is restarted without the clash. Unit, `test_config.py`: the name
        kept and the clash logged, another route's withdrawal and the holder's own
        applied, the holder enabled again and still not served, the twin enabled
        or not, and a name neither route serves. Application
        integration, `test_meter_against_authority.py`: the clash and another
        route's withdrawal in one read, the twin registered as not enabled,
        since the authority's one pool admits no second enabled route of a
        model.
      - 45 F3 (section 10): the ledger's position is read from its highest entry
        by the primary key, where the highest `last_position` read every row.
        The existing cases cover the figure; no test measures the read. The key
        read's growing cost is an unowned row in `openspec/changes/README.md`.
      - 45 F4: the handbook gives the ledger's warning, its reasons, and how long
        the authority's old identity stays trusted (45 F1); D9 says where the
        operator learns of a refusal, and its example writes the figures as
        integers. An administrator's read of the entries is an unowned row.
      Evidence: `make -C domains test-api`: vocabulary 131, contracts 169,
      client 68, authority 381, selling 428 (unit and library integration),
      kits 50, 10, 102, 36 and 10, gate 232, and its ports' suites; `make -C
      domains test-inference`: the domain package 286 (unit), service 97,
      storefront 150, buyer 29, meter 99 (unit and application integration);
      `make -C domains test-apicredits`: 27, 172, 313, 75 and 13; all passing.
      `make check-version-bumps` passes with no bump. `test-before` at
      `109119b98`, the storefront's over wheels rebuilt from that commit: the
      clock case finds the report refused; the meter's clash cases fail, the
      unit ones for want of `serving`, the integration one as the read is
      refused whole.
      `change-workflow run pre-commit`: the relock, `make check-packaging` and
      strict validation pass; `make test` stops at the Linux-only bare-metal
      infrastructure-as-code suite, so the suites above ran directly; the
      skills check fails on the missing Codex link, and the citation check on
      the two api-family companion passages 13.9 rewrites, all as before this
      fix. End-to-end: `e2e_inference_deal` starts the meter and the ledger's
      loop on the Compose stack, and asserts neither a clash nor the ledger;
      validation's pipeline runs it.
      Fresh-context check, once. Fixed: two of section 7's notes the fix made
      stale; D8 and D9 omitting a storefront restored from before a sale; the
      decisions' preamble; the handbook's account of who lists the reports, and
      its rotation, which named neither the restart nor the other two places
      the identity is trusted; the clash's log and a route enabled again during
      a clash, both unasserted. Declined: the clash's log naming a holder that
      is itself no longer a valid route, which takes three entries of one name.
      Pre-closeout review 51's triage, the fixes (D4, D5 and D8 amended, the
      inference and api-family deltas with them):
      - 51 F1 (section 6): a delta's `reasoning`, the field vLLM streams
        reasoning in, counts as generated content beside `reasoning_content`,
        its earlier name, so a reasoning stream cut off on a route without
        `continuous_usage` is charged for what the meter read. Unit,
        `test_openai.py`: a delta of each name, one carrying both counted once,
        and an empty one.
      - 51 F2 (section 10): `ConsumptionRule` and the selling bundle's
        `consumption_rule` are removed, from API credits' bundle too: no code
        read the field, and inference's still said a fixed charge per request.
        The api-family delta's "A domain contributes through one typed bundle
        per side" drops the rule and names the optional usage verifier.
      - 51 F3: 13.9 names the three companion headings it had missed, and a
        search of both companions before promotion is recorded complete.
      - 51 F4 (sections 6 and 7): a body nested past the parser's depth, and a
        bound past 2^53 - 1 completion tokens, which no signed reserve carries,
        are answered `400 invalid_request`. The meter computes the bound before
        it verifies the key, so neither reaches the authority. Unit,
        `test_openai.py`: the nested body, and the largest bound and the next.
        Application integration, `test_meter_against_authority.py`: `n` of
        10^13 is refused with no call to the authority or the model server.
      - 51 F5 (section 6): `EventStream.done`, which only its tests read, is
        removed.
      Evidence: `make -C domains test-api`: vocabulary 131, contracts 169,
      client 68, authority 381, selling 428 (unit and library integration),
      kits 50, 10, 102, 36 and 10, gate 232, and its ports' suites; `make -C
      domains test-inference`: the domain package 288 (unit), service 97,
      storefront 150, buyer 29, meter 100 (unit and application integration);
      `make -C domains test-apicredits`: 27, 172, 313, 75 and 13; all passing.
      `test-before` at `b0c1c6de2`, the meter's over wheels rebuilt from that
      commit: the per-choice count, the nested body and the bound's limit fail
      in `test_openai.py`, and the oversized `n` in the meter's suite.
      `change-workflow run pre-commit`: the relock changes nothing, and `make
      check-packaging`, the version bumps and strict validation pass; `make
      test` stops at the Linux-only bare-metal infrastructure-as-code suite, so
      the suites above ran directly; the skills check fails on the missing
      Codex link, and the citation check on the two api-family companion
      passages 13.9 rewrites, all as before this fix.
      End-to-end: `e2e_inference_deal` runs the meter on the Compose stack, and
      asserts none of these cases; the merged `HEAD`'s validation runs it.
      Fresh-context check, once. Fixed: D8's reason for removing the rule,
      which was false of both domains; the refusal's missing assertion that the
      authority is not called; 6.1's list of refused bodies and 6.2's wording;
      an integration case repeating the nested body's unit case, dropped.
      Declined: none.
## 13. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [ ] 13.1 **Comment hygiene.** `change-workflow check change-names
      meter-inference-usage`, `change-workflow check task-references
      meter-inference-usage`, and `make check-comment-hygiene`.
- [ ] 13.2 **Import placement.** Every import sections 1–12 and their review rounds
      added is module-level, or its note records why not.
- [ ] 13.3 **Documentation compliance.** Re-check D1–D19 against the placement rules
      and the destinations 13.9 names; the deltas state current behaviour and record
      no decision history.
- [ ] 13.4 **Narrative compression.** Shorten the notes of sections 1–12 and their
      review rounds to what a later reader needs.
- [ ] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      this change's gap row ("Every request costs the same; …") and absorb its result
      into the current state: a meter any ingress forwards to, reserve and settle at
      the authority, signed usage reports, the storefront's commercial ledger, and no
      gateway; name the update in the design-promotion record.
- [ ] 13.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes rewritten; add
      the unowned rows the design names — the buyer's record of usage reports (D7,
      trigger the first dispute over a metered charge) and the report read filtered
      by grant (D7, trigger an authority selling through a second storefront) —
      under the inference goal; the goal's graph lines unchanged, since dependents
      are released at archive cleanup; `change-workflow check index`; name the update
      in the design-promotion record.
- [ ] 13.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=meter-inference-usage`; the change owns no architecture row. `make
      check-agent-skills` only if the change touched `.agents/`, `.claude/` or
      `.codex/`.
- [ ] 13.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_inference_deal` and `e2e_credits_deal` as the scenarios that
      exercise the change.
- [ ] 13.9 **Promotion.** Write, and complete the design-promotion record in
      `design.md` for each of D1–D19:
      - `docs/development/ARCHITECTURE.md`: "Family kits" (ten distributions, no
        gateway — D6); "Runtime service map" (the inference seller stack's meter
        behind the deployment's ingress, in the response path, the storefront off it
        — D1, D2); "Authority boundaries" (the api-family row's grant allowances and
        metered usage reports, a row making the storefront the authority for its
        commercial ledger, and usage beyond a grant the provider's loss — D13, D17);
        "One name per concept" (a key's hold at the authority, beside the capacity
        and payout holds it must not be confused with — D3).
      - `openspec/specs/inference/architecture.md`: "Role composition over the family
        kit" (four roles with the meter; its routes, gates and settings — D1, D2,
        D14), "Usage, charge, and evidence" (the bound, streams, disconnects, the
        cut-off and `unmeasured`, the signed debit — D4, D5, D7, D11), "Verification
        seams" (the meter's hook — D1), and "Current limits" (the flat-charge and
        no-meter limits removed; image units not metered — D11).
        Also "One listing, one served model" (the route's address is the meter's,
        or the ingress's in front of it, not the gateway's — D1, D2) and "The price
        at issuance" (the price and attestation pinned with no request charge —
        D11) (51 F3).
      - `openspec/specs/api-family/architecture.md`: "Conceptual model" (the
        distribution table without the gateway, the allowance — D6, D18),
        "Contribution bundles" (inference's projection pins no request charge, it
        supplies no publication guard, and its buyer rendering shows no request
        charge; the `consumption_rule` row removed and a row for the usage
        contribution added — D8, D11, 51 F2, 51 F3), "The gate"
        (reserve and settle, holds, `metered_key`, the authority pricing — D3, D6),
        "The gateway" removed, "A buyer's key reads" (the `ledger` — D9), a new
        "Usage reports and the commercial ledger" after "The gate" (D7, D8, D17), and
        "Current limits" (renewal deferred — D10; one storefront per authority —
        D7; a grant pinning its terms and no per-request charge beside the
        unpinned grant — D11, 18 F3).
      - `docs/guidance/repository/contract-conformance.md`, "Cross-language
        contract conformance": `metered.json` beside `session.json`, replayed by
        the Python gate alone (D6, 18 F3).
      - `docs/development/TESTING.md`, "One part, zoomed in": the inference lane's
        meter and the metered trace (D6).
      - The spec deltas merge by the archive (13.12) into
        `openspec/specs/{inference,api-family,market-composition,test-compatibility,deployment-state}/spec.md`;
        after it, reword the `inference` and `api-family` Purposes, which name the
        gateway and no delta can rename.
      - D10, D12, D14, D15, D16 and D19 have no permanent destination beyond those
        named, as the proposal records.
      Correction (section 9): the gateway's removal makes these stale too.
      - `openspec/specs/injected-time/architecture.md`: the packages that read
        the time of the world, the parties' table and the paragraphs after it,
        which describe the gateway and its `INFERENCE_GATEWAY_*` settings where
        the meter takes `time.source` and `time.control_token`.
      - `openspec/specs/test-compatibility/architecture.md`, "Lane time and the
        doubles' controls": the meter in the gateway's place.
      - `docs/development/TESTING.md`: the inference lane's paragraph, which
        describes a flat charge per request consumed to a `402`, and the
        lane-time passages naming the gateway.
      Before recording promotion complete, search both companions for "gateway",
      "request charge", "request-priced" and "per request", and account for every
      match (51 F3).
      None of the touched capabilities has an `index.md`; `make check-spec-index
      CHANGE=meter-inference-usage`.
- [ ] 13.10 **Guidance placement.** The plan adds one guidance edit,
      `contract-conformance.md`'s metered trace (13.9, 18 F3); read it, and any
      other the change made, against the layer test and adjacency and record the
      reading; then `make check-guidance` and `change-workflow check
      guidance`.
- [ ] 13.11 **Documentation citations.** `make check-doc-citations
      CHANGE=meter-inference-usage` and `make check-citations
      CHANGE=meter-inference-usage`, every citation resolved; then `change-workflow
      openspec validate meter-inference-usage --strict`.
- [ ] 13.12 **Archival.** `change-workflow openspec archive meter-inference-usage -y`,
      merging the deltas; then read each permanent `spec.md` it touched against the
      shipped code and fix text behind it there, and retitle api-family's scenario
      "A key is presented at another offering's gateway" (under "A key is scoped
      to its first grant") to the meter, which no delta can rename.
