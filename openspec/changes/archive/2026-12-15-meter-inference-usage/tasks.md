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

Two failures of that hook come from the host and from before this change, in every
section: `make test` stops on macOS at the bare-metal infrastructure-as-code suite,
which needs Linux, so each section ran its suites directly; and the skills check
fails on the missing Codex link of the skill `engineering-guidance-intake`, a path
outside this change.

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
      Holds: both dependencies' heads are ancestors of `65d7e2505`, this change's base,
      and both requirements are in the specification.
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
      Done. `test-compatibility`, `deployment-state` and `market-composition` needed
      nothing. In `inference` the projection requirement is modified in place of the
      separate added one, and keeps the removed gateway requirement's scenario "A buyer
      tops up from another model's listing". In `api-family` the key read is modified
      rather than a second requirement added, `metered_key` comes after an unknown or
      out-of-scope key's refusal, and the unpinned-key rule is limited to a domain that
      meters nothing. The scenario "A key is presented at another offering's gateway"
      keeps its title, since the validator refuses a modified block that drops a
      scenario name; 13.12 retitles it.
- [x] 1.3 Verification point: `change-workflow openspec validate meter-inference-usage
      --strict` and `change-workflow run pre-commit meter-inference-usage`.
      End-to-end: none; the section changes specifications only.
      The strict validation passes, and the pre-commit but for the skills check (above).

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
      `UNCHARGED_OUTCOMES` names both, and `derive_charge` reads it. Unit: passes.
- [x] 2.2 Add `debited` to `InferenceUsageEvidenceBodyV1`, its validator requiring a
      whole base-unit amount at most `charge` (D7); verify with
      `domains/inference/tests/test_usage_evidence.py` (unit): "Evidence states a
      debit above its charge", and the canary scenarios unchanged.
      `debited` is a required exact amount, written as decimal text as `charge` is.
      Unit: passes; a debit above the charge, non-whole, null or absent is refused, and
      one below it signs and verifies.
- [x] 2.3 Add the inference usage contribution's functions: validate a bound and a
      measured usage, price a bound with the prompt tokens at the higher of the
      prompt and cached-prompt rates (D4), and derive a record's charge over the
      pinned price (D11). Verify in `domains/inference/tests/test_usage.py` (unit)
      over a fixed price, including an image part's bound and a zero request rate.
      `arkhai_inference.usage.metering`: `price_bound`, `price_usage` and
      `signed_usage_report` over a grant's accepted terms, the bound and usage validated
      as the strict `UsageBound` and `MeasuredUsage`, and one `exact_charge` behind both
      the record's derivation and the bound's price. The report's `model_id` is the
      grant's service. Its tests are `domains/inference/tests/test_usage_metering.py`
      (unit).
- [x] 2.4 Verification point: `make -C domains test-inference` for the domain package
      (unit). End-to-end: none; nothing composes these until section 4.
      The domain package's suite passes. Outside the plan: `make lock` repinned the
      locks, which the dependency merge had left one version above what the tree builds;
      `make check-packaging` passes.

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
      Operations `credits_key_reserve` and `credits_key_settle` (role `service`) and
      `usage_reports_list` (role `seller`), in `METERED_OPERATIONS`. Unit: passes. 18
      F4: a request identity takes the family's safe-reference form, `RequestId`.
- [x] 3.2 Append the holds and usage-report migrations to the authority's chain
      (D15): additive tables, amounts stored as the pricing change's D10 stores them,
      report positions dense. Verify with
      `domains/api/authority/tests/integration/test_migrations.py` (library
      integration): the released API-credits schema's floor fixture migrates to two
      empty tables, and an image without the migrations refuses the database as
      ahead.
      One migration, `20261214_001_metering`, creates `usage_holds` and `usage_reports`,
      their amounts exact text. Library integration: the chain from the released floor
      (v0.3.0) and the refusal of a database ahead pass.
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
      `Metering`, on `AuthorityConfig.metering`, unset by default. Library integration,
      `test_metering.py`: a case for each scenario, concurrent reserves held by a paused
      commit on an independent connection. The refusals' shapes are the design's
      "Settled in implementation".
- [x] 3.4 Serve the report read by position, a page at a time, and prune by the
      configured retention, unlimited by default (D7). Verify in
      `domains/api/authority/tests/integration/test_metering.py`: "The storefront
      reads reports after its position", a pruned position seen as missing.
      `list_usage_reports` answers a page by position, and a settle prunes as it stores
      its report. 18 F2 and 24 F1: only the `seller`'s read acknowledges, recorded in
      `usage_report_reads` (`20261214_003_usage_report_reads`), and only acknowledged
      reports are pruned.
- [x] 3.5 Verification point: `make -C domains test-api` for the contracts and
      authority packages (unit and library integration). End-to-end:
      `e2e_credits_deal`, whose authority composes no usage contribution and whose
      consumes are unchanged.
      The api family's, API credits' and inference's suites pass. `arkhai-api-client`
      gained `list_usage_reports`; `DEPLOYMENT_AND_CONFIG.md` names the migrations.
      `e2e_credits_deal` exercises an authority that meters nothing. 24 F2 corrected an
      earlier validation's claim of coverage, with no code.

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
      `20261214_002_optional_request_charge` rebuilds `grant_terms` with a nullable
      `request_charge`, every row copied unchanged. Outside the plan, the family's
      `IssuanceRequest` admits terms without a charge and refuses a charge without
      terms.
- [x] 3a.2 `verify` answers a key whose first grant pins terms and no charge with
      its accepted terms and digest and no `request_charge`; `consume` charges such
      a key the amount sent on an authority composing no metering, and refuses it
      `metered_key` on one that meters (D11, D3). Verify with
      `domains/api/authority/tests/integration/test_keys_service.py` (library
      integration): an issue with terms and no charge, its replay, a differing
      replay refused, its `verify`, and both consumes.
      `KeysService` reads a grant's pin in one helper; every case passes (library
      integration).
- [x] 3a.3 Verification point: `make -C domains test-api` for the authority (library
      integration) and `make -C domains test-apicredits`, whose recorded schema
      baseline (`domains/apicredits/service/tests/fixtures/baseline/schema.json`)
      follows the migration. End-to-end: `e2e_credits_deal`, whose keys pin a
      charge as before; nothing issues a key without one until section 8.
      The suites pass, and API credits' recorded schema is re-recorded. The delta
      modifies "The issuance subject may carry accepted terms"; the signed evidence's
      matching rule is section 8's (18 F3).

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
      Here: the `[metering]` settings (`hold_seconds` 600, retention unset),
      `InferenceUsage` and `build_metering` (unit). By the owner's decision (workflow
      log seq 27 and 29) the composition, its route bindings and its service-level tests
      are section 9's, since composing metering refuses the gateway's consumes.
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
      The service's and the gateway's suites pass.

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
      `TokenGate.reserve` answers a `Reservation` or a denial, `settle` a
      `SettleResult`, and `release`, outside the plan, forgets a reservation unsettled.
      Settle's attempts are `GateConfig.settle_attempts` (3) with `settle_retry_seconds`
      (1) between, `settle_budget_seconds` the longest they can take. What counts as an
      answer is the design's "Settled in implementation".
      `test_gate.py` (unit) runs the real client over a scripted HTTP transport;
      `test_client.py` (unit) shows a lost settle answer sent again as the same signed
      request; `test_contract_parity.py` (unit) holds the routes, refusals and bodies to
      the contracts. The authority's own half is section 3's. No test shows a settle
      finishing within its budget in real time: the budget follows from the timeout and
      the pause, each tested alone.
- [x] 5.2 Write the metered trace beside `session.json`: a bound held and settled for
      less, a bound refused for insufficient allowance, a settle repeated under one
      request identity, a hold left to lapse; document its steps in the conformance
      README's "What a step asserts" (D6). Verify with
      `domains/api/gate/tests/test_metered_conformance.py` (unit), and that
      `session.json` is unchanged ("A port without metered operations replays the
      session trace").
      The trace: a bound held and settled for less; a bound refused `402` with its
      amounts; a lost settle answer sent again and answered as a duplicate; a settle
      refused `request_mismatch`, which the specification asks and the plan left out; a
      hold left to lapse; a settle never answered, sent `settle_attempts` times; and (18
      F1) a settle answered in progress, then from the recorded report.
      `run_metered_session` replays it in `test_metered_conformance.py` (unit), which
      also checks that `session.json` carries no metered step. `session.json` is
      unchanged, and the TypeScript and Rust runners, which load it by name, pass.
- [x] 5.3 Verification point: `make -C domains test-api` for the gate (unit).
      End-to-end: `e2e_credits_deal`, whose gate is unchanged in what it calls; no
      lane runs the metered operations until section 9.
      The api family's, API credits' and inference's suites pass over the rebuilt gate.
      `e2e_credits_deal` covers the refactor of `charge`; reserve and settle first run
      end to end in section 9.
      18 F1: the admission core's `request_in_progress` and
      `exact_retry_outcome_unknown` are read as unanswered, so a settle that meets its
      first attempt's lease is sent again; every other `4xx` naming no reason stays
      `call_refused` (unit: `test_client.py`, `test_gate.py`, `test_contract_parity.py`,
      and the trace). 18 F3 amended the plan and the design alone.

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
      `parse_request` reads an `OpenAIRequest`, and `preflight_bound` answers the bound
      as the authority's `UsageBound` fields. A body no bound can be computed for raises
      `InvalidRequest`, which the meter answers `400` before the key is verified. Unit:
      the five scenarios and every prompt form pass.
      Outside the plan, in the delta and restated in D4: a request giving both limits is
      bounded by the greater, and a body is read as UTF-8 alone. 51 F4: a body nested
      past the parser's depth, and a bound past 2^53 - 1 completion tokens, are refused
      the same way.
- [x] 6.2 Rewrite a streamed request's `stream_options` (`include_usage`, and
      `continuous_usage_stats` for a `continuous_usage` route), read usage from a body
      and from an event stream, strip a usage-only chunk and per-chunk usage the
      client did not ask for, and count content-bearing deltas (D5). Verify in
      `domains/inference/tests/test_openai.py` (unit) over recorded event streams.
      `forwarded_body` adds the two options beside the client's own; `usage_counts`
      takes cached tokens out of the prompt tokens, and an unreadable block reports
      nothing; `EventStream` relays a stream one whole event at a time, byte for byte
      but for the usage the client did not ask for. Unit: passes, over hand-written
      streams in the OpenAI shape, which are this repository's own claim of a server's
      shape.
      35 F1: on a `continuous_usage` route usage is the sum of each choice's last, each
      prompt counted once, as vLLM 0.10.2's source reports it (read, not run). 51 F1: a
      delta's `reasoning` counts as generated content beside `reasoning_content`.
- [x] 6.3 Verification point: `make -C domains test-inference` (unit). End-to-end:
      none until section 9.
      The inference suites pass.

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
      The distribution is `arkhai-inference-meter-service` (the path's reason is the
      design's "Settled in implementation"), its settings a Dynaconf source under
      `INFERENCE_METER`, as the inference service's. Unit: `test_config.py`,
      `test_dockerfile.py`.
      Outside the plan, in the delta: two configured routes serving one name clash when
      the routes are read, not when the settings load, since the names are the
      authority's; a starting meter then stays unready, naming both. 45 F2: a running
      meter leaves the name with the route serving it and applies the rest of the read.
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
      The meter answers `503` until its routes are first read, then reads them every
      `routes_refresh_seconds`, a failed read keeping the last.
      `test_meter_against_authority.py` (application integration) covers each scenario
      against the inference service in process, keys issued through the typed clients
      and the model servers scripted at HTTP; `test_readiness.py` (application
      integration) the start, the retry and the refresh. The meter's interface is
      OpenAI's, which no client of this repository speaks, so the suite calls it over
      raw HTTP.
      Outside the plan: the three routes' bindings, planned in 9.2, landed here, with
      `test_route_contract_coverage.py` requiring every contract mounted.
- [x] 7.3 Admit and forward (D3): verify, run the hook, reserve the bound, refuse `402`
      with `balance`, `available`, `required` and the pointer, replace the buyer's
      credential with the route's, relay unbuffered, then settle. Verify in
      `test_meter_against_authority.py`: "The bound exceeds the free allowance", "A
      metered request is charged what it consumed", "A request is forwarded", "A
      completion is streamed", "No proof format is configured".
      Every scenario passes in `test_meter_against_authority.py`: the refusal's amounts
      and pointer with nothing forwarded, the charge of the measured usage with the hold
      released, the route's own credential forwarded and never the buyer's, a stream's
      first event relayed before the server sends its second, and the hook's refusal
      before any reserve.
      35 F2: what is forwarded is built before the reserve, and any error after it
      settles the request `failed`. 35 F4: the upstream client has no connection limit,
      shown by 101 requests over a loopback socket.
- [x] 7.4 Measure and cut off (D5): the meter's deadline from `hold_seconds` less its
      settle margin; a disconnect closed at the last cumulative usage or drained;
      a stream cut off settling `cancelled` from cumulative usage or counted deltas;
      an unstreamed cut-off answered `504` and settled `unmeasured`; a `hold_seconds`
      within the margin answered `503` with nothing forwarded; `failed` and
      `unmeasured`. Verify with `domains/inference/meter-service/tests/integration/test_streams.py`
      (application integration, the stub model server stepping its chunks): every
      scenario of "The meter measures what each response consumed".
      The deadline is the reserve's send instant plus `hold_seconds`, less
      `settle_budget_seconds`, waited out through a seam, so no test waits on time.
      `test_streams.py` (application integration) covers every scenario, driving the
      meter as an ASGI application so a disconnect is sent when the test leaves;
      `test_measurement.py` (unit) the outcome from what a stream reported.
      Beside the plan, each tested, and in the delta (35 F3): a streamed request cut off
      before its answer began is `504` and `unmeasured`; a stream its server breaks off
      settles `cancelled` from what was read; an unstreamed answer broken while it is
      read is `failed`; a forwarded request settles whatever becomes of its client.
- [x] 7.5 Serve the time control behind the control token (D14). Verify with
      `domains/inference/meter-service/tests/integration/test_time_control.py` (application
      integration): "The meter's time is set before it has read its routes", "A
      control call carries another token", "An injected meter has no control token",
      "A wall-time meter serves no control", and with
      `domains/inference/service/tests/integration/test_system_time.py`, "The meter's
      role reaches the service's time routes".
      `time_control.py` serves both routes ahead of the readiness gate.
      `test_time_control.py` (application integration) covers every scenario through the
      lane doubles' typed `ControlClient`. `test_system_time.py`: the meter's role is
      refused `403` on each of the service's time routes.
- [x] 7.6 Verification point: `make -C domains test-inference-meter` (unit and
      application integration). End-to-end: `e2e_inference_deal` once section 9 puts
      the meter in the lane.
      The meter's and inference's suites pass. Review 35's fixes are under the tasks
      they amend. Declined there: settling a stream whose close fails from what was
      read, since that is the meter's own error and charges the buyer nothing.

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
      The projection pins the option's price and digest and no charge (unit,
      `test_issuance_projection.py`), and the signed evidence admits a digest with no
      charge (unit, `test_evidence.py`). The purchase case is
      `tests/integration/test_token_priced_purchase.py` (application integration), the
      chain and the authority scripted; that such a key's `verify` answers no charge is
      the authority's own test, and the two meet in `e2e_inference_deal`.
- [x] 8.2 Replace the flat-charge guard by the image-rate guard (D11): an option with
      token rates publishes; one with a non-zero image rate is refused naming it.
      Verify with the guard's unit tests and the application-integration case "An
      image rate is configured" (nothing published).
      `option_guard.py`: `image_rate_refusal`, and `MeteredTerms` in place of the
      flat-charge guard. Unit: `test_option_guard.py`. Application integration:
      `test_option_guard_refusal.py`, an image rate refused with nothing published and a
      token-priced option published.
- [x] 8.3 Verification point: `make -C domains test-inference-storefront`
      (unit and application integration). End-to-end: `e2e_inference_deal` in
      section 9.
      The inference suites pass. `e2e_inference_deal` could not pass from this section's
      commit until section 9's, where the meter replaces the gateway in the lane.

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
      All three checks hold. The change's documents name the two removed distributions
      rather than their directories, since `make check-citations` refuses a path the
      tree does not hold, though `documentation.md`, "Citations resolve", says a
      change's documents are never reworded to follow a removal; which gives way is the
      owner's. Outside the plan: six rows of `published-packages.md`'s distribution
      table named dependencies their projects did not declare, and are corrected.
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
      Correction: the bindings and the route-coverage test landed in section 7.
      `container.init` composes `build_metering` with the service's own signer.
      `test_metering_routes.py`, `test_canonical_client.py` and
      `test_double_dispatch.py` (application integration through the typed clients)
      cover each case named above. Differs from the plan: the meter's suite runs against
      the composed service alone, section 7's fixture composition being gone.
- [x] 9.3 Put the meter in the stacks (D1, D2): the route documents' addresses are the
      meter's; the lane overlay runs it on injected time with its control token; the
      lane-time profile names it in the gateway's place; the model stub honours
      `include_usage` with a usage-only final chunk at fixed counts. Verify with
      `e2e-tests/tests/unit/test_domain_stack_configuration.py`,
      `e2e-tests/tests/unit/test_lane_time_profiles.py` and
      `scripts/tests/test_lane_compose.py` (unit): "The full stack is brought up"
      (configuration), "The lane's parties are set together".
      The meter's settings are the profiles in `dev-env/inference-meter/`, the model
      server's chosen by `INFERENCE_MODEL_PROFILE`. The stub reports 12 prompt and 5
      completion tokens on every answer, and on a stream in a last usage-only chunk
      where `include_usage` asks. The lane's offer is priced 10^20 credits a million
      prompt tokens and 2*10^21 a million completion tokens, with no request rate.
      Verified by static configuration tests, and the stub's own suite (unit).
- [x] 9.4 Update `e2e_inference_deal` so the deal's requests are charged the stub's
      fixed usage at the option's token rates, refused `402` when the bound exceeds
      the free allowance, and charged after a lane-time advance ("A request is
      charged after an advance"). Verify by running the inference lane locally as
      `docs/development/VALIDATION_RUNBOOK.md` runs a lane, or record that the
      pipeline evidence of validation stands for it.
      Ran locally (system), 1 passed, and since in validation's pipeline (13.8). It
      shows four answered requests charged the stub's usage at the option's rates, exact
      past 2^53; an unlisted model `404` uncharged; a bound past the free allowance
      `402` with its amounts; the next request after a top-up admitted; a stream relayed
      without usage its client did not ask for; another listing's key `403`; and a
      request charged after an hour's advance. No single charge is read on its own. The
      domain's request-priced helpers are retired with their last use.
- [x] 9.5 Verification point: `make check-packaging`, the unit suites of 9.3,
      `make -C domains test-inference` and `make -C domains test-inference-meter`. End-to-end: `e2e_inference_deal`, which buys
      a token-priced listing and is charged through the meter; `e2e_credits_deal`,
      unchanged.
      The checks and suites pass; `make -C e2e-tests test-unit` fails on macOS only in
      the cases needing `socket.AF_PACKET`, as before this change. No scenario reads a
      usage report, repeats a metered call or runs the `model-server` profile: the
      service's suite and the static configuration tests are their evidence. Two gaps
      are unowned rows of the change index: no control steps the meter's route reads,
      and the inference and API-credits images carry no wheelhouse digest label.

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
      `SellingContributions.usage_reporting`, a `UsageReporting` of `read` and `verify`,
      unset by default (unit). One table, `<prefix>_usage_ledger`, where the plan said
      tables, created by `20261214_001_usage_ledger` (library integration). API credits
      runs the same chain, so its recorded schema gains the empty table. 51 F2: the
      bundle's unread `consumption_rule` is removed.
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
      `UsageLedger.step` records each page in one transaction before it reads the next;
      each refusal and gap is also logged as a warning. `test_usage_ledger.py` (library
      integration over a stubbed read) covers the named scenarios, gaps of one and of
      two positions, an unreadable authority, top-ups and amounts past 64 bits. 45 F1:
      no report is judged by the instant it states. 45 F3: the position is read from the
      highest entry by the primary key; no test measures the read.
- [x] 10.3 The inference storefront contributes its verifier and registers the loop;
      API credits contributes none and runs none. Verify with an application
      integration case in `domains/inference/storefront/tests/integration/` reading a
      running inference service's reports into the ledger, and with the API-credits
      storefront's suites unchanged.
      `usage_reporting.py` verifies the signed evidence against the grant and the pinned
      price (unit, real signatures), and `container.py` adds the loop `usage-ledger`.
      `tests/integration/test_usage_ledger.py` (application integration) buys a key,
      reserves and settles two requests through the gate's client at the running
      inference service, and finds the ledger's `remaining` equal to the service's
      balance; the chain, the site and the registries are scripted, and the meter is not
      run. API credits' suites pass, with no contribution and no loop.
- [x] 10.4 Verification point: `make -C domains test-api` for the selling library and
      `make -C domains test-inference-storefront`. End-to-end:
      `e2e_inference_deal` runs the loop; asserting the ledger in the lane is
      `strengthen-inference-end-to-end`'s.
      The api family's, inference's and API credits' suites pass. `e2e_inference_deal`
      starts the loop and does not read the ledger. Outside the plan:
      `deterministic-tests.md`'s loop table names `usage-ledger` (13.10 reads it), and
      `DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup", the ledger's migration.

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
      `OwnerKey.ledger` is a `KeyLedger` of three exact amounts, left out of the answer
      where unset, so an API-credits key's answer is unchanged. `remaining` is never
      below zero, which the delta states with a scenario. Unit and integration cases
      pass on both storefronts; `tests/integration/test_usage_ledger.py` (application
      integration) reads the balance and the ledger apart before the loop's cycle and
      together after it. Both recorded OpenAPI documents gain the optional field.
- [x] 11.2 The `keys` command prints each key's ledger beside its balance, and
      `--json` carries it. Verify with the command's unit tests over a recorded
      answer.
      Unit: a metered key's "Ledger" row, none for a key that states none, and both in
      `--json`. The delta modifies "The buying library reports a principal's keys".
- [x] 11.3 Verification point: `make -C domains test-api` and `make -C domains
      test-inference`. End-to-end: none asserts the ledger; that is
      `strengthen-inference-end-to-end`'s.
      The suites pass. No scenario asserts the ledger. Each key read sums every charge
      the ledger holds for the key, so its cost grows with the key's requests: an
      unowned row of the change index (45 F3).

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
      Beside those two: the overlays' rows give the meter's profiles, and
      `INFERENCE_MODEL_PROFILE` stands beside `PROVISIONING_MODE`. Outside the plan: the
      full local stack's command gains `-f compose.inference-local.yml`, without which
      its inference services refuse to start.
- [x] 12.2 In `docs/operator-handbook.md`, a new "The inference meter" after "Route
      definitions", under "Definition documents": the meter's `[[routes]]` against
      the registered routes, `continuous_usage` and the per-choice usage it names
      (35 F1), and setting `metering.hold_seconds` above each route's longest
      generation, with `metering.report_retention_days` pruning only reports the
      storefront has read (D2, D5, D7, 18 F2).
      Verify with `make check-doc-citations CHANGE=meter-inference-usage`.
      Past the task's words, each from the code: the hold must exceed the longest
      generation by the settle margin, 32 seconds by default; the retention should
      outlast any storefront backup restored; what two routes of one name do; and that a
      withdrawn route's sold keys stop being served. 45 F4: the ledger's warnings, their
      reasons, and how long the authority's old identity stays trusted. Outside the
      plan: "Injected time" names the inference service's and the meter's routes.
- [x] 12.3 Verification point: `make check-doc-citations CHANGE=meter-inference-usage`
      and `change-workflow run pre-commit meter-inference-usage`. End-to-end: none;
      documentation only.
      The citation check passes. The inference capability has no `configuration.md`;
      13.9 decides whether one is merited.
      The triage of implementation review 45 and of pre-closeout review 51 landed here,
      each finding noted under the task it amends. After both, every suite of the api
      family, inference (domain 288, service 97, storefront 150, buyer 29, meter 100)
      and API credits passes, and validation 56 validated `b95761278` (13.8).

## 13. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [x] 13.1 **Comment hygiene.** `change-workflow check change-names
      meter-inference-usage`, `change-workflow check task-references
      meter-inference-usage`, and `make check-comment-hygiene`.
      Done. The three checks pass. Every comment the change added was read; none tells
      history or names a change, a review or a migration as history.
- [x] 13.2 **Import placement.** Every import sections 1–12 and their review rounds
      added is module-level, or its note records why not.
      Done. One added import is indented, `AuthorityClient` in
      `domains/inference/storefront/src/inference_storefront/container.py`, inside an
      existing `TYPE_CHECKING` block; the meter suite's `tests/integration/authority.py`
      loads the service through `importlib` in a function, its docstring saying why.
      Nothing moves.
- [x] 13.3 **Documentation compliance.** Re-check D1–D19 against the placement rules
      and the destinations 13.9 names; the deltas state current behaviour and record
      no decision history.
      Done. Each of D1–D19 has its destination in the design-promotion record or a
      reason for none. D4 is restated as the delta has it. The deltas describe current
      behaviour; the companions state alternatives as facts about the design.
- [x] 13.4 **Narrative compression.** Shorten the notes of sections 1–12 and their
      review rounds to what a later reader needs.
      Done. Counts of suites run between commits, fresh-context fix lists and consumed
      handoffs are gone; what the sections settled beyond the decisions moved to the
      design's "Settled in implementation" first.
- [x] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`'s Goal 10, remove
      this change's gap row ("Every request costs the same; …") and absorb its result
      into the current state: a meter any ingress forwards to, reserve and settle at
      the authority, signed usage reports, the storefront's commercial ledger, and no
      gateway; name the update in the design-promotion record.
      Done, as the task says; the paragraph on what is reusable, which still argued for
      a metered route to come, is rewritten too. No other goal is affected. 58 F1: the
      end-to-end lane's gap row, which the metered scenario had largely closed, states
      what is still open.
- [x] 13.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes rewritten; add
      the unowned rows the design names — the buyer's record of usage reports (D7,
      trigger the first dispute over a metered charge) and the report read filtered
      by grant (D7, trigger an authority selling through a second storefront) —
      under the inference goal; the goal's graph lines unchanged, since dependents
      are released at archive cleanup; `change-workflow check index`; name the update
      in the design-promotion record.
      Done. Both unowned rows are there, the second filtered by the storefront that
      issued the grant. The graph lines and every other row are unchanged.
      `change-workflow check index` passes.
- [x] 13.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=meter-inference-usage`; the change owns no architecture row. `make
      check-agent-skills` only if the change touched `.agents/`, `.claude/` or
      `.codex/`.
      Done. `change-workflow run pre-archive` passes: `make check-packaging` and `make
      check-architecture-change`. The change owns no architecture row and touches no
      agent directory.
- [x] 13.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_inference_deal` and `e2e_credits_deal` as the scenarios that
      exercise the change.
      Done. Validation 56, of `b95761278`, the commit closeout started from, passed:
      pipeline run 49480938369 succeeded, with `e2e_inference_deal` (1 passed) and
      `e2e_credits_deal` (4 passed in its lane) exercising the change. The `local` kind
      was waived by the owner (workflow log seq 35). No section owed validation an
      observation. No scenario reads a usage report or the storefront's ledger;
      `strengthen-inference-end-to-end` owns that.
- [x] 13.9 **Promotion.** Write, and complete the design-promotion record in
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
      Done. Every destination above is written, and the search of both companions is
      accounted for: "gateway" remains in neither; "request charge" remains where a
      grant's optional pinned charge, API credits' kind, is described, and where
      inference is said to pin none; "per request" where a usage rate, the hook, or a
      key's route is meant. The inference companion gains three headings under "Usage,
      charge, and evidence". Inference gets no `configuration.md`: each key's meaning is
      in its service's own `settings.toml`. `make check-spec-index` passes.
      Closeout review 58 found three places short: `TESTING.md` did not name the metered
      trace (F3); `ARCHITECTURE.md`, "Events", and the eventing companion did not name
      the usage reports among the mechanisms outside the eventing system (F4); and
      `qualify-inference-market`'s proposal asked for behaviour the specifications rule
      out (F5). Each is written.
- [x] 13.10 **Guidance placement.** The plan adds one guidance edit,
      `contract-conformance.md`'s metered trace (13.9, 18 F3); read it, and any
      other the change made, against the layer test and adjacency and record the
      reading; then `make check-guidance` and `change-workflow check
      guidance`.
      Done. `contract-conformance.md`'s trace, `deterministic-tests.md`'s loop and
      `published-packages.md`'s rows each extend the rule or table already there, are
      this repository's, and span systems, so none moves and no exception is added. Both
      checks pass.
- [x] 13.11 **Documentation citations.** `make check-doc-citations
      CHANGE=meter-inference-usage` and `make check-citations
      CHANGE=meter-inference-usage`, every citation resolved; then `change-workflow
      openspec validate meter-inference-usage --strict`.
      Done. Both citation checks and the strict validation pass.
- [x] 13.12 **Archival.** `change-workflow openspec archive meter-inference-usage -y`,
      merging the deltas; then read each permanent `spec.md` it touched against the
      shipped code and fix text behind it there, and retitle api-family's scenario
      "A key is presented at another offering's gateway" (under "A key is scoped
      to its first grant") to the meter, which no delta can rename.
      Done. The archive added 16 requirements, modified 13 and removed 7; each is in its
      permanent `spec.md` once, as its delta states it, and no other requirement
      changed. After it, the two Purposes and the scenario's title ("A key is presented
      at a meter for another route") are reworded, and text behind the code is fixed in
      `api-family`, `inference` and `test-compatibility`, as the design-promotion record
      lists; none needs new behaviour. 58 F2: two refusals the code makes were still
      unstated in `api-family`, an unreadable bound or usage and a request reported
      twice; both are stated, each with a scenario.
