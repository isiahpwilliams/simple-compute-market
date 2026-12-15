# Tasks

Implementation waits for `report-api-family-balances-to-buyers` and
`meter-inference-usage`, each gating implementation (design, "The changes this design
stands on"). Before section 1's session starts, the orchestrating session brings both
changes' branches into this one, or the landing branch once they have merged there,
and sees that `meter-inference-usage`'s documents state the two obligations this
change places on it: a reserve always asks the authority, and a non-2xx upstream
answer is relayed with its status and body. Every file and requirement below is named
as those changes leave it: the meter, not the gateway, fronts the model stub.

Each section ends at its verification point. Every section bumps, once per change,
the version of each distribution it changes, which `make check-version-bumps` holds
against the landing branch
([`package-versions.md`, "Versioning policy"](../../../docs/guidance/repository/package-versions.md#versioning-policy)),
and runs `change-workflow run pre-commit strengthen-inference-end-to-end` before its
commit. A lock follows any dependency a section adds (`make lock`, the repository's
after-functional-change hook).

No section relies on a Linux-only probe: the suites run on macOS, the inference lane
runs locally under Docker Desktop, and the pipeline's run of the lane is the `pipeline`
evidence kind's, gathered by validation. The owner has said that anything that cannot
run on macOS may be waived; a session that meets such a probe records it in its
section's notes.

## 1. The deltas stand on the dependencies' specifications

Delivers this change's delta rebased onto the specifications its dependencies leave
(design, "Notes for planning", "Before implementation"; design review 03, F11).
Touches `openspec/changes/strengthen-inference-end-to-end/specs/` only.

- [x] 1.1 Confirm both dependencies are in this branch (the orchestrator's merge, made
      before the session starts): `git merge-base --is-ancestor` holds for each
      dependency branch's head; `openspec/specs/api-family/spec.md` carries the
      balance change's "A buyer reads its own keys through its storefront"; the meter's
      executable is under `domains/inference` and the family's gateway library is gone; and
      `meter-inference-usage`'s specification states the reserve's and the relay's
      obligations. If a dependency is missing, stop: the section cannot start. If an
      obligation is missing, stop and report it, since D7 or D9 is then revisited at
      design.
- [x] 1.2 Rebase the delta (D13): re-copy each MODIFIED requirement of
      `specs/test-compatibility/spec.md` — "Inference end-to-end deal path", "Scenarios
      hold shared services for the whole module", "Pipeline scenarios advance only by
      their own steps", "Lane double controls are typed deterministic steps" and "Each
      lane double reads injected time the scenario sets" — from the permanent text the
      dependencies leave, then re-apply this change's edits: the meter where the text
      names the gateway, and "a materialization carrying the selected option's price"
      where the pricing change rewrote it. Where `hold-the-api-credit-lane-timers` has
      archived first, keep its API-credits lane in "Scenarios hold shared services for
      the whole module" (D11). Verify with `change-workflow openspec validate
      strengthen-inference-end-to-end --strict`.
- [x] 1.3 Verification point: the strict validation of 1.2 and `change-workflow run
      pre-commit strengthen-inference-end-to-end`. End-to-end: none; the section
      changes no code.

**Notes (section 1).**

- 1.1: `fork/feat/meter-inference-usage` (`c55b2bcf3`) and
  `fork/feat/report-api-family-balances-to-buyers` (`310f59a87`) are ancestors of the
  branch. The meter is `domains/inference/meter-service`, and the family's gateway
  library is gone (its path is written out of 1.1 and the design, where it no longer
  resolves). The reserve's obligation is `openspec/specs/api-family/spec.md`, "The gate
  reserves and settles metered requests": a refusal for credit "MUST NOT stop a later
  reserve on the key from reaching the authority". The relay's is
  `openspec/specs/inference/spec.md`, "The meter measures what each response consumed":
  `failed` "for a non-2xx answer, which is relayed". That text does not say "status and
  body"; `domains/inference/meter-service/tests/integration/test_streams.py`
  (`test_a_model_server_failing_settles_failed_and_charges_nothing`) asserts both,
  streamed and not, so D9's assertion stands unnarrowed.
- 1.2: only "Inference end-to-end deal path" had changed beneath the delta: its opening
  paragraph, as the dependencies rewrote it. The other four were compared word by word
  with the permanent text and differ only by this change's edits.
  `hold-the-api-credit-lane-timers` is not archived, so nothing of its lane is folded
  in. Strict validation passes. "A top-up is seen by the next request" now says the
  key's free allowance was exceeded by a bound, since a metered key is refused per
  bound and never held exhausted.
- Outside the plan's list, a sixth requirement is modified: "Every party in a lane
  shares one lane time the scenario sets" obliged every lane double to keep injected
  time, which the stub's joining the contract would contradict as it does the two D13
  names. It takes the same exception and changes nothing else.
- 1.3: the pre-commit passes but for its skills check, which fails at this branch's
  base too: the `engineering-guidance-intake` skill has no `.codex/skills/` link, which
  `openspec/changes/README.md` records as unowned work. The same failure is expected of
  every later section's pre-commit.
- For section 6: metering's rewrite of the scenario already tops up and sends the next
  request with no poll, and already asserts balances beyond 2^53 to the unit
  (`docs/development/TESTING.md`, the inference lane's bullet).
- End-to-end scenarios: none.

## 2. The control contract gains the model stub

Delivers the `model-stub` party of the lane doubles' control contract, its journal and
stream-hold models and the typed client's calls (D4, D5); implements test-compatibility
"Lane double controls are typed deterministic steps" and the contract half of "The model
stub answers from programmed controls". Touches
`tools/lane-double-controls/src/lane_double_controls/` (`models.py`, `routes.py`,
`client.py`), its tests and `tools/lane-double-controls/README.md`; package
`lane-double-controls`.

- [x] 2.1 Add `model-stub` to the contract's `Double` and `ControlParty`, with no time
      route (D4); its `MATCH_KEYS` `route` (`chat` or `completions`), `model` and
      `stream` (`"true"` or `"false"`); its `ACTIONS` `refusal` and the new
      `hold_stream_after_chunks`, a positive whole number; a hold whose `match` does not
      state `stream: "true"`, and a transport-fault or unavailable rule for the stub,
      refused at validation with the contract's typed code. Verify with
      `tools/lane-double-controls/tests/unit/test_models.py` (unit): each refusal, and a
      valid refusal and hold rule.
- [x] 2.2 Add the journal's wire models (D5): an entry's `seq`, `path`, `body` (a JSON
      value or `null`) and `authorization`, and the read's `entries` and `last`; the
      route declarations `GET /test/journal` and the stub's `POST
      /test/rules/{rule_id}/resume`. Verify with
      `tools/lane-double-controls/tests/unit/test_routes.py` (unit): the stub's routes
      and that it declares no time route.
- [x] 2.3 Add the typed client's calls: the journal read with an optional `after`, the
      stub's rule install, listing, deletion and resume. Verify with
      `tools/lane-double-controls/tests/integration/test_client.py` (library
      integration, over a loopback double as the file's other cases): each call's
      request and its parsed answer, and a typed refusal surfaced as the contract's
      error.
- [x] 2.4 Document the stub's routes in `tools/lane-double-controls/README.md`, "The
      controls": the party, its match keys and actions, the journal and its edge
      cases, the resume route the stub serves beside the mediation double, and its
      token from a mounted file (D4, D5).
- [x] 2.5 Verification point: `make test-lane-double-controls` (unit and library
      integration). End-to-end: none yet; `e2e_inference_deal` exercises the contract
      once section 6 drives the stub through it.

**Notes (section 2).**

- Evidence: `make test-lane-double-controls`, 216 passed, with the type check and the
  committed certificates' check. `tests/unit/test_models.py` (unit): the stub's refusal
  and hold rules, each refused rule, a hold's count, and the journal's models.
  `tests/unit/test_routes.py` (unit): the stub's exact routes, with no time route.
  `tests/integration/test_client.py` (library integration, over the file's
  `MockTransport` stand-in rather than a socket, as its other calls): each call's
  request and parsed answer, and a refused journal read raised as `ControlError`. At
  section 1's commit the two route cases fail on the missing route, and
  `test_models.py` fails only as it is collected, importing `Journal`.
  `test_client.py` was not run there: it builds a hold rule as it is imported, which
  that commit's `Rule` refuses.
- `lane-double-controls` goes to 0.4.0, once for the change; the stub's dependency in
  section 3 states `>=0.4.0`, and `e2e-tests`' bound rises with its first use of these
  calls (section 6).
- The stub's own refusals are `Rule.check_supported("model-stub")`, not the model's
  validators, so a caller can build and send a rule the stub must refuse, and section
  3's suite proves the refusal over HTTP. A `route` or `stream` value no request has is
  the stub's own rule book's to refuse, as the account double's refuses a route it does
  not serve.
- The stub serves no status route either: the contract's `Status` requires a time view,
  and D4's table gives none. A section adding the stub to a helper that reads each
  double's status must leave it out.
- Resuming answers the contract's `RuleView`, as at mediation, so "nothing released"
  reads as `waiting` 0 both before and after; a scenario sees a stream held by reading
  the listing before it resumes.
- A journal answer must be serialized with its nulls: `exclude_none`, which the other
  doubles' handlers use, would drop a `null` body, which the model requires.
- Outside the plan's files, `tools/README.md`'s summary of the contract names the
  journal and the stub.
- The host's failures, which every later section's checks meet. On macOS `make
  validate-local`, which the pre-commit runs, stops at `test-bare-metal-iac` (Linux's
  `/proc/self/fdinfo`), so no suite after it runs, the ones a section touches among
  them. The pre-commit's closing lines name only its last hook's failure, the skills
  check's missing Codex link, so read its log for `pre-commit-functional` too. Past
  that suite, `make -k test` fails only at `test-provisioning-iac`
  (`test_gpu_eligibility.py`: macOS's bash 3.2 has no `declare -A`) and at
  `test-e2e-unit`, whose collection of `test_vm_guest_isolation.py` needs
  `socket.AF_PACKET` and ends the whole unit run. `make -C e2e-tests test-unit
  PYTEST_ARGS="--ignore=tests/unit/test_vm_guest_isolation.py"` runs the rest: 1718
  passed, and the two lane-hold cases collecting that module's lanes fail for the same
  reason. This change touches none of the failing files, and the archived
  `price-api-family-options-in-shared-envelope` records the same ones. `make
  check-packaging` and the pre-commit's other checks passed.
- End-to-end scenarios: none yet, as planned.

## 3. The model stub answers from its token table and its controls

Delivers the stub's token table and its controls on the contract (D3, D4, D5);
implements test-compatibility "The model stub answers from programmed controls" and the
stub's exception in "Each lane double reads injected time the scenario sets". Touches
`e2e-tests/model-stub/` (`src/inference_model_stub/app.py`, a new
`src/inference_model_stub/controls.py`, `pyproject.toml`, `uv.lock`, `Dockerfile`,
`tests/`) and the root `Makefile`'s `dist-inference-model-stub` and
`build-inference-model-stub`; package `arkhai-inference-model-stub`.

- [x] 3.1 Replace the stub's word-count usage with the token table and its default row
      (D3), each row's counts reported alike for an unstreamed reply and in the
      usage-only final chunk the meter asks for with `include_usage`, keeping the
      section-9 behaviour `meter-inference-usage` gave the stub. Verify with
      `e2e-tests/model-stub/tests/integration/test_app.py` (application integration over the app):
      "Usage comes from the table", streamed and not, and the default row.
- [x] 3.2 Add the stub's dependency on `lane-double-controls`, built from the
      wheelhouse as the doubles take it: the `pyproject.toml` bound and lock, the
      `Dockerfile`'s builder copying `.dist/` and installing through
      `scripts/uv_project.py image`, and `dist-inference-model-stub` depending on
      `dist-lane-double-controls`. Verify with `make build-inference-model-stub` and
      `make check-packaging`.
- [x] 3.3 Serve the controls (D4, D5) in `controls.py`, mounted only when the
      configuration names a control token file, read once at startup: the journal of
      every `/v1/` request received, never reset, with its edge cases; the rules
      matching `route`, `model` and `stream`; a refusal answered in OpenAI's error
      envelope with the rule's code as `error.code`; a hold parking a matching stream
      after its chunk count until its rule is resumed, counted as waiting; deletion
      releasing any stream the rule holds; and no time route. Verify with
      a new controls module beside `e2e-tests/model-stub/tests/integration/test_app.py`
      (application integration, through
      the contract's typed client over HTTP against a loopback stub): "A request is
      journalled", "A journal is read past its end", a malformed `after`, a non-JSON
      body journalled `null`, "A stream is held and released", "A hold matches no
      stream", "A failure is programmed", "A programmed refusal answers as the
      producer would", a rule with an unknown match key or a transport fault refused,
      a deleted hold releasing its stream, and a request without the token refused;
      and the hold's edges `tools/lane-double-controls/README.md` states (added by
      section 2's check): a held stream whose client leaves no longer waits, a stream
      reaching its count after a resume is held in its turn, one with fewer chunks
      ends unheld, and a `route` or `stream` value no request has is refused.
- [x] 3.4 Verify "The full local stack's stub serves no control" in
      `e2e-tests/model-stub/tests/integration/test_app.py` (application integration): with no
      token file every `/test/` path answers `404`.
- [x] 3.5 Verification point: `make -C e2e-tests/model-stub test`, `make
      test-lane-double-controls` and `make check-packaging`. End-to-end:
      `e2e_inference_deal` runs the stub; its controls are first driven by section 6.

**Notes (section 3).**

- Evidence: `make -C e2e-tests/model-stub test`, 78 passed. Application integration:
  `tests/integration/test_app.py` runs the app in process, and on a loopback socket for the one
  stream read as it arrives: each table row, the default among them, streamed and not,
  on both routes; and with no token file every path the contract declares answers
  exactly as a path the stub does not serve. `tests/integration/test_controls.py` runs it on a
  loopback socket and drives its controls through `ControlClient`: every case task 3.3
  lists. There a control is called raw only for what the typed client cannot send, an
  `after` that is no number or is given twice and a call with no token, and only the
  status is asserted. Unit, under `tests/unit/`: what counts as a JSON body and as a
  whole number, and a token file that is missing, empty or holds two words refusing
  the start. At section 2's commit `test_app.py` fails only as it is collected, importing
  `lane_double_controls`, so nothing is claimed of its cases there.
- `make build-inference-model-stub` and `make check-packaging` passed, and the 179
  cases of `scripts/tests` that read the build targets. The image was run once under the
  stack's 128 MB limit, with a token file and without: the journal answered, the
  controls were `404` without the file, a missing file refused the start, and the stub
  held about 78 MB, emulated. Both containers were removed.
- The table keeps `hello` at 12 prompt and 5 completion tokens, what the present
  scenario's `STUB_USAGE` states, so the lane passes unchanged until section 6. Section
  6's fractional charge can come from `count to three`, 11 and 7; any other prompt
  reports 16 and 8.
- A stream counts as waiting before its last free chunk is sent, so a scenario that has
  read that chunk finds `waiting` 1 at its first read and needs no poll.
- `{}` matches every `/v1/` request, `GET /v1/models` among them; `route`, `model` and
  `stream` are properties of a completion request alone. Of two matching rules the
  first installed meets the request, as at the account double.
- A body that is not a JSON object is answered `400` in OpenAI's envelope; it was a
  `500` from the parser, which no model server answers.
- Outside the plan: `build` and `build-e2e-inference` build the stub's image on a line
  of its own before the parallel images, since `dist-inference-model-stub` now rewrites
  the control contract's wheel in `.dist/`, which the lane doubles' images copy.
- Implementation review 11, F3: `test_app.py` and `test_controls.py` moved from `tests/`
  to `tests/integration/`, as the test layout rule asks, and the tasks name them there.
  `loopback.py`, which serves the app for both, stays in `tests/`, as
  `lane-double-controls` keeps its own.
- The stub's image records no wheelhouse digest, as the lane doubles' record none: no
  release carries it.
- The pre-commit passed but for what section 2's notes record of the host: `make test`
  stopped at `test-bare-metal-iac`, and the skills check.
- End-to-end scenarios confirmed: `e2e_inference_deal` runs the stub, its controls not
  yet among what it drives. Not run here.

## 4. The lane configures the stub

Delivers the inference lane's stub configuration (D4, D5, D8; D7's no override); implements
the configuration half of test-compatibility "Inference end-to-end deal path" and "The
model stub keeps no time". Touches `compose.inference-lane.yml`,
`e2e-tests/config/config-inference-lane.yml`, the meter's lane route configuration as
`meter-inference-usage` left it, and the committed lane token file under
`dev-env/identities/`.

- [x] 4.1 Mount the stub's control token file in `compose.inference-lane.yml`, a public
      development value committed beside the lane's other development identities and
      named as one (D4); remove `MODEL_STUB_CHUNK_DELAY_SECONDS` (D8); keep every meter
      gate setting at its deployed value (D7); and confirm the lane's meter routes name
      no upstream credential (D5). Verify with
      `e2e-tests/tests/unit/test_domain_stack_configuration.py` and
      `scripts/tests/test_lane_compose.py` (unit): the token file mounted only in the
      lane, no chunk delay, no gate override, no upstream credential.
- [x] 4.2 In `e2e-tests/config/config-inference-lane.yml` remove
      `stub_chunk_delay_seconds` and add the stub's control URL and token, and the
      meter's lane development signing credential and the authority's URL for D10's
      re-drive, each a public development value with its comment. Leave the stub out of
      `lane_time.parties`. Verify with
      `e2e-tests/tests/unit/test_lane_time_profiles.py` (unit): the inference profile
      names no stub party ("The model stub keeps no time"), and
      `e2e-tests/tests/unit/test_lane_identity_settings.py` (unit) for the new
      credential setting.
- [x] 4.3 Verification point: `make test-e2e-unit`. End-to-end: `e2e_inference_deal`
      runs on this configuration once section 6 rewrites it.

**Notes (section 4).**

- Evidence, all static configuration tests or unit: `scripts/tests/test_lane_compose.py`,
  66 passed, over `docker compose config` renders; and `make -C e2e-tests test-unit` with
  section 2's `--ignore`, 1720 passed and the two lane-hold cases failing as section 2
  records; `make -C e2e-tests test-integration`, 8 passed, and `make -C
  e2e-tests/model-stub test`, 78 passed, which `make test-e2e-unit` reaches only where
  its unit run passes. Each new or changed case fails at section 3's commit, though
  `test_lane_time_profiles.py`'s only for want of the stub's setting: that the stub is
  no party of lane time held already. The stub alone was
  brought up from the lane's compose files under a project of this change's own: the
  journal answered the mounted token and was `401` without it. It was then taken down.
  The lane itself was not run.
- The lane did override a gate setting, through the stack profile it shares with the
  full local stack: `config-inference-stack.yml` set `verify_ttl_seconds: 3.0`, "so a
  top-up is visible". The line is removed, so both stacks run the meter's default, 30
  seconds (D7). A top-up needs no short cache, since every admission reserves at the
  authority.
- The authority's URL for D10's re-drive is the runner's `inference.service_url`, which
  `config-docker.yml` already gives the lane, so the lane profile does not state it
  again. The lane's new settings are `inference.stub_url`, `stub_control_token` and
  `meter_marketplace_credential`, each with its blank default in `e2e-tests/settings.toml`.
- Outside the plan's files: the scenario's stage h read the removed
  `stub_chunk_delay_seconds`, so its arrival-spread assertion is gone with the setting.
  Until section 6 steps that stage on a held stream, it shows the stream relayed whole
  and its usage chunk withheld, and not that the relay is unbuffered. The overlay's row
  in `docs/development/DEPLOYMENT_AND_CONFIG.md` names the stub's control token where it
  named its pace, and `dev-env/identities/README.md` documents the token.
- The stub's own pace variable is gone too: no configuration set it any more. It keeps
  its short pause between chunks.
- `docs/development/ROADMAP.md`'s row for this change still says the lane judges a
  stream by a timed measure, and `TESTING.md` that the stub reports 12 and 5 tokens on
  every answer; tasks 8.5 and 8.9 rewrite both.
- `make test-release-tooling`, 1593 passed. The pre-commit passed but for what section
  2's notes record of the host: `make test` stopped at `test-bare-metal-iac`, and the
  skills check.
- End-to-end scenarios, as planned: `e2e_inference_deal` reads this configuration and
  does not yet drive the stub's controls. Not run here, its changed stage h and the
  meter's 30-second verify cache included; the round's validation is their first run.

## 5. The inference lane holds its timers

Delivers the inference lane's holds and their source checks (D11); implements
test-compatibility "Scenarios hold shared services for the whole module" and "Pipeline
scenarios advance only by their own steps". Touches
`e2e-tests/tests/e2e/roles/scenarios/inference/conftest.py`,
`e2e-tests/tests/unit/test_scenario_lane_holds.py` and
`e2e-tests/tests/unit/test_scenario_cleanup_order.py`.

- [x] 5.1 Add the lane's `storefront_loops_held` and `registry_loops_held` module
      fixtures in the inference `conftest.py`, built on `compute_deal`'s shared helpers
      and `registry_admins_from` over the run's `lane_time` section, as the compute
      lanes' conftests build theirs; the scenario module takes both with `usefixtures`
      first, so they are released after its other cleanup. Verify with
      `e2e-tests/tests/unit/test_scenario_holds.py` (unit), unchanged: no pause call
      outside the hold fixtures.
- [x] 5.2 Add `E2E_INFERENCE_MODULE` with those two holds to
      `test_scenario_lane_holds.py`'s `LANES`, and the inference directory to
      `test_scenario_cleanup_order.py`'s lanes. Verify both checks pass with the
      module's fixtures and fail naming the module when a hold is removed (unit):
      "An inference module omits a hold".
- [x] 5.3 Verification point: `make test-e2e-unit`. End-to-end: `e2e_inference_deal`
      under the holds, once section 6 steps what the deal needs: "An inference module
      runs", "An inference listing is derived by a step".

**Notes (section 5).**

- Evidence. Unit: `make -C e2e-tests test-unit` but for `test_vm_guest_isolation.py`,
  which macOS cannot collect, 1726 passed and 1 skipped (a compute-deal stage called
  without its earlier stage's state, outside this section). The section's checks among
  them read source and the setup plan pytest resolves. The rest of `make test-e2e-unit`: `make -C e2e-tests
  test-integration`, 8 passed (integration), and `make -C e2e-tests/model-stub test`, 78
  passed.
- The lane-hold cases, which section 2 records as failing on macOS, pass here with
  `PYTEST_ADDOPTS="--ignore=<checkout>/e2e-tests/tests/unit/test_vm_guest_isolation.py"`
  in the environment: the variable also reaches the pytest the check starts, which the
  `--ignore` argument does not.
- The two checks fail on different breaches, so 5.2 was shown in two parts. With either
  hold taken out of the module's `usefixtures`, `test_scenario_lane_holds.py` fails
  naming the module and that hold; a planted plan keeps both as cases.
  `test_scenario_cleanup_order.py` does not look for a missing hold; with a cleanup
  fixture listed before the holds it fails naming the module and the fixture. The edits
  to the module were undone.
- Outside the plan, which kept `test_scenario_holds.py` unchanged: its check that each
  lane's hold fixtures are built on the hold helpers named the compute lanes alone, so a
  fixture of the right name holding nothing would have passed every check. It names the
  inference lane's two.
- D11 calls the meter's route refresh the one timer left running. The inference service
  also prunes its expired request-replay rows on a timer, as every authority does; no
  lane holds that sweep and no stage reads what it removes.
- For closeout: `docs/development/TESTING.md`, "The lanes' payments target", still lists
  the stream pause section 4 removed among the inference profile's settings, which 8.9
  does not name.
- The module still steps what it did, `alkahest-chain-probe` and `listing-derivation`.
  The lane was not run under the holds.
- The pre-commit passed but for what section 2's notes record of the host: `make test`
  stopped at `test-bare-metal-iac`, and the skills check.
- End-to-end scenarios, as planned: `e2e_inference_deal`, "An inference module runs" and
  "An inference listing is derived by a step".

## 6. The deal is proven by balances, literal charges and the stub's journal

Delivers `test_inference_full_deal` rewritten (D1, D2, D3, D6, D7, D8, D11's steps,
D12, D14); implements test-compatibility "Inference end-to-end deal path" through its
deal scenarios. Touches
`e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py` and
`conftest.py`, `domains/inference/storefront/storefront.inference.lane.toml`,
`e2e-tests/tests/unit/test_inference_deal_stages.py` and the
`e2e_inference_deal` marker's description in `e2e-tests/pyproject.toml`.

- [x] 6.1 Set the lane offer's usage rates in `storefront.inference.lane.toml` and the
      scenario's literal charges together over section 3's table (D3): at least one
      expected charge a fractional sum, each charge's arithmetic in a comment; requests
      sent as fixed bytes with `max_tokens`, so the reserved bound and the `402`'s
      `required` are literals; no read of the response's `usage` and no import of the
      table. Verify with a unit case in `test_inference_deal_stages.py` reading the
      module's source: no `usage` read from a response and no import from
      `inference_model_stub`.
- [x] 6.2 Add the conftest fixtures the stages read through: the buyer's key read with
      `read_storefront_keys`, signed as the lane's buyer and verified against the
      storefront's publisher principal (D1), and the stub's control client (D4). Every
      rule a stage installs is deleted in a finaliser whatever its outcome (D8, D9;
      design review 03, F4).
- [x] 6.3 Rewrite the deal's stages (D1, D6, D7, D8, D11, D14): record the key ids
      before the purchase; after it, exactly one new key holding the quantity; each
      request's balance its literal charge less; the three refusals asserted by status,
      code and whole body with the journal unchanged and the balance unchanged, stage
      f's extra top-up removed; the top-up's added quantity read and the very next
      request admitted, stage h's poll removed; the streamed stage held after its first
      chunk, the first event read bounded while one stream waits, resumed, no usage-only
      chunk, `include_usage` and `authorization: false` in the journal, the balance its
      literal charge less and no stream waiting once it ends, stage i's timing removed;
      the lane-time advance's request charged its literal; the chain probe and
      `listing-derivation` stepped before discovery and no other held loop but the
      usage-ledger loop (design, "Notes for planning", "The held loops the deal
      steps"). Record the streamed request's identity in the deal state for section 7.
- [x] 6.4 Assert the ledger after stepping the usage-ledger loop once (D2): `charged`
      the sum of the literal charges, `remaining` equal to `balance`.
- [x] 6.5 Keep `test_inference_deal_stages.py`'s checks holding with D12's second test:
      the deal's stages still completed once each in `test_inference_full_deal`, its
      docstring saying so; update the marker's description in `e2e-tests/pyproject.toml`.
      Verify with `make test-e2e-unit` (unit).
- [x] 6.6 Verification point: `make test-e2e-unit`, and the inference lane run locally
      as `docs/development/VALIDATION_RUNBOOK.md` runs a lane (`make -C e2e-tests
      test-e2e-inference`), or a note recording that validation's pipeline evidence
      stands for it. End-to-end: `e2e_inference_deal` — "A purchase is read through
      the key route", "A request is charged its literal charge", "Each refusal is told
      apart", "A top-up is seen by the next request", "A streamed completion is relayed
      and charged", "A stage installing a rule fails", "The ledger charges what the
      authority debited".

**Notes (section 6).**

- System evidence: the inference lane run locally, `make -C e2e-tests test-e2e-inference`
  under a Compose project of this change's own, `test_inference_full_deal` passed, and
  passed again against the same running stack. With the stream stage made to fail while
  the stub held its stream, the next run passed, so the failed stage left no rule.
- The rest of `make test-e2e-unit`: section 5's command, so but for
  `test_vm_guest_isolation.py`, 1734 passed and 1 skipped (unit); `make -C e2e-tests
  test-integration`, 8 passed; the model stub's suite, 78 passed.
  `test_inference_deal_stages.py` reads the scenario's source: the stages once each, all
  in the deal's own test, and no `usage` read from an answer or import from
  `inference_model_stub`, the last with planted cases. `test_inference_lane_helper.py`,
  over doubled clients: a programmed rule is deleted when its stage fails, and a key's
  reports are read through every page.
- The lane on Apple silicon needs two things in the environment, and no file changed:
  Foundry's `anvil` on `PATH`, for the chain image's state, and
  `DOCKER_DEFAULT_PLATFORM=linux/amd64`. Without the second, Compose cannot find
  `arkhai:inference-storefront`, the one service that pins its platform, and tries to
  pull it. A later run against a stack already up is `make -C e2e-tests
  test-buyer-machine NETWORK=<project>_default BUYER_MODULE=e2e_inference_deal
  RUNNER_PROFILES=docker,payments-lane,inference-lane`, which mounts the tests.
- The meter names each request itself and answers its identity to no one, and it settles
  a stream after the client's stream has ended, so a balance read at once could precede
  the debit. The stream's stage therefore awaits, bounded, the request's usage report,
  which is the effect of its own request; the report gives the identity section 7 takes,
  and the balance is read once after it. The report read, which 7.3 plans, is so
  added here. An unstreamed request is settled before it is answered.
- The stage's rule goes through `programmed`, not `lane_double_rules`, which deletes a
  module's rules on the payments and mediation doubles when the module ends: the stub's
  rules match any chat request, so each is deleted with its stage.
- D6's table gives the `403`'s body as its error alone. The meter's carries the purchase
  pointer too, as its `402` does, and the scenario asserts the body whole with it. The
  delta states no body, so only the design's table differs.
- The rates are 100000000000000.25 credits a prompt token and 2000000000000000 a
  completion token: `hello` is charged 11200000000000003, `count to three`
  15100000000000003 from a sum ending .75, and `hello`'s bound is a fractional sum too.
  Charges stay beyond 2^53, as metering's rewrite had them.
- Outside the plan's files: `helpers/inference_lane.py` holds the rule's finaliser and
  the report read; `test_lane_time_profiles.py` states the lane's rates; and `e2e-tests`
  names `arkhai-api-buying` and `arkhai-api-contracts`, which it now imports, and raises
  `arkhai-api-client` to 0.3.0 and `lane-double-controls` to 0.4.0, relocked.
- With the loops held, the purchase, the top-up and every charge needed no loop but the
  three the design names.
- For closeout: the lane's bullet in `docs/development/TESTING.md` also states the old
  rates, four requests and that "No step reads a usage report or the storefront's
  ledger", which 8.9 does not name.
- The pre-commit passed but for what section 2's notes record of the host: `make test`
  stopped at `test-bare-metal-iac`, and the skills check.
- End-to-end scenarios: `e2e_inference_deal` covers what 6.6 lists, but for two. "The
  ledger charges what the authority debited" is covered for its first step; its second is
  7.3's. "A stage installing a rule fails" is no stage of a passing run: its evidence is
  the failure planted above and the helper's unit case, for a hold rule.

## 7. The metering test: an upstream failure and a settle re-driven

Delivers `test_inference_metering` (D9, D10, D12); implements test-compatibility
"Inference end-to-end deal path" through its failure and re-drive scenarios. Touches
`e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py` and
`conftest.py`.

- [x] 7.1 Add `test_inference_metering`, taking the deal's key and the streamed
      request's identity through `require_state`, each stage skipping naming the
      missing field when the deal did not produce it (D12).
- [x] 7.2 The upstream failure (D9): install a `500` refusal rule on the chat route,
      deleted in a finaliser; send a request; assert the client receives the stub's
      status and OpenAI error body as the meter relays them, the journal shows the
      call, and the balance is unchanged; step the usage-ledger loop once and assert
      the ledger's `charged` is unchanged.
- [x] 7.3 The settle re-drive (D10): add the conftest's authority clients — the report
      read as the authority's operator (`admin`), the settle as the meter's
      `service` principal with section 4's credential — through
      `arkhai-api-client`'s typed client; find the streamed request's report by its
      recorded identity and assert its `debited` is the stream's literal charge;
      re-send its settle with the same usage (the recorded outcome, the balance
      unchanged) and with other usage (`request_mismatch`, the balance unchanged); step
      the usage-ledger loop again and assert the ledger unchanged.
- [x] 7.4 Verification point: `make test-e2e-unit`, and the inference lane run locally
      or a note that validation's pipeline evidence stands for it, as 6.6. End-to-end:
      `e2e_inference_deal` — "An upstream failure costs nothing", "A settle is
      re-driven", "The ledger charges what the authority debited".

**Notes (section 7).**

- System evidence: the inference lane run locally from a fresh stack, as section 6's
  notes run it, both tests passed. After the fixes of this section's fresh-context check
  both passed again, against that running stack, which was then taken down.
- Two planted failures, each undone, against that stack. With the deal stopped before
  its stream, `test_inference_metering` made the upstream failure and then skipped the
  re-drive, naming `streamed_request_id`. With the test failed while its `500` rule was
  installed, the next run passed, its chat requests answered, so the rule was gone.
- The rest of `make test-e2e-unit`: section 5's command, so but for
  `test_vm_guest_isolation.py`, 1734 passed and 1 skipped (unit); `make -C e2e-tests
  test-integration`, 8 passed; the model stub's suite, 78 passed.
- `arkhai-api-client` has no settle call, which 7.3 plans to send through it. The settle
  goes through `TokensClient` of `arkhai-api-gate`, the typed client the meter itself
  settles with, which `e2e-tests` now names; relocked. The report read stays
  `arkhai-api-client`'s.
- An unchanged `charged` alone would pass a ledger that had not read the failure's
  report, or had refused it. Each ledger read therefore holds its step to having refused
  no report, found no gap and left none unread, and the failure's report is read as
  `failed` and debited 0.
- The deal last reads the ledger before its hour of lane time, whose request adds a
  charge, so the metering test steps the ledger once before the failure too: the step
  after it is the one shown to change nothing.
- The failure needs a key with room for its bound, which the deal's key has from its
  top-up, so its stage requires `topped_up` beside the key; the re-drive requires
  `streamed_request_id`.
- The settle repeats the scope the key read states, since the authority judges a repeat
  by its usage and scope together.
- The pre-commit passed but for what section 2's notes record of the host: `make test`
  stopped at `test-bare-metal-iac`, and the skills check.
- End-to-end scenarios, as planned: `e2e_inference_deal`, "An upstream failure costs
  nothing", "A settle is re-driven" and, with the second step, "The ledger charges what
  the authority debited".

**Notes (implementation review 11's fixes).**

- F1: the scenario's two helpers that step the storefront's loops, `ledger` and
  `_listings_derived`, assert its hold first. A step runs whether or not the loop is
  held, so a lost hold was silent, and a timer cycle could have read and refused a
  report before the step that is held to refusing none.
- F2: usage reports are read as the authority's operator, whose read acknowledges
  nothing (D10), with a new lane setting beside section 4's,
  `inference.service_admin_credential`. F3's move is in section 3's notes, and F4's
  runbook entry is 8.9's.
- System evidence: the inference lane run locally from a fresh stack, as section 6's
  notes run it, both tests passed. Two planted failures, each undone, against that
  stack: with the loops resumed before the metering test's first ledger read,
  `test_inference_metering` failed in `ledger` naming the running loops; with the hold
  left out of the module's `usefixtures`, `test_inference_full_deal` failed the same way
  in `_listings_derived`. Both tests then passed again, and the stack was taken down.
- The rest of `make test-e2e-unit`, with section 5's `PYTEST_ADDOPTS`: 1734 passed and 1
  skipped (unit); `make -C e2e-tests test-integration`, 8 passed; the model stub's suite,
  78 passed from its new paths. `test_lane_identity_settings.py` (unit) holds the new
  credential to the authority's one trusted `admin`, and fails at section 7's commit,
  which has no such setting.
- Fresh-context check: task 8.9 wrongly said every other lane's storefront pins its
  platform, and is corrected; the report fixture's docstring is clearer. Declined:
  naming the report read in the lane overlay's comment on its operator, which is true as
  it stands and `dev-env/identities/README.md` completes.
- `make test-release-tooling`, 1593 passed and 22 skipped. The pre-commit: `make lock`,
  `make check-packaging`, the strict validation and `make check-repository` passed; what
  failed is what section 2's notes record of the host, `make test` stopping at
  `test-bare-metal-iac`, and the skills check.

## 8. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code
edit returns the change to implementation.

- [ ] 8.1 **Comment hygiene.** `change-workflow check change-names
      strengthen-inference-end-to-end`, `change-workflow check task-references
      strengthen-inference-end-to-end`, and `make check-comment-hygiene`.
- [ ] 8.2 **Import placement.** Every import sections 1–7 and their review rounds
      added is module-level, or its note records why not.
- [ ] 8.3 **Documentation compliance.** Re-check D1–D16 against the placement rules
      and the destinations 8.9 names; the delta states current behaviour and records no
      decision history.
- [ ] 8.4 **Narrative compression.** Shorten the notes of sections 1–7 and their
      review rounds to what a later reader needs.
- [ ] 8.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, "Goal 10 — Sell
      metered inference as its own market domain", remove this change's gap row ("The
      lane checks an unlisted model's refusal by a status the model stub shares, …";
      pre-closeout review 17, F3) and absorb its result into the goal's
      current state: the lane proves every charge by a balance read, tells each refusal
      apart, and waits on no duration; name the update in the design-promotion record.
- [ ] 8.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes rewritten to what
      landed, keeping the two obligations it leaves other changes: the Helm run's
      settings, `chart-inference-domain`'s to supply, and the inference lane's holds
      and scenarios, which `hold-the-api-credit-lane-timers`' delta must carry
      (pre-closeout review 17, F2); the goal's graph lines unchanged, since dependents
      are released at archive cleanup; `change-workflow check index`; name the update
      in the design-promotion record.
- [ ] 8.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=strengthen-inference-end-to-end`; the change owns no architecture row.
      `make check-agent-skills` only if the change touched `.agents/`, `.claude/` or
      `.codex/`.
- [ ] 8.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_inference_deal` as the scenario that exercises the change.
- [ ] 8.9 **Promotion.** Write, and complete the design-promotion record in
      `design.md` for each of D1–D16:
      - `openspec/specs/test-compatibility/architecture.md`, "Lane time and the doubles'
        controls": the model stub as the contract's `model-stub` party, its journal,
        stream hold and refusals, its token file, and no time (D4, D5); "Current
        limits": the inference lane among the lanes that hold their timers and advance
        only by their own steps (D11).
      - `docs/development/TESTING.md`, "One part, zoomed in", the inference lane's
        bullet: balances read through the key route, the ledger after a stepped cycle,
        literal charges over the stub's token table, the journal, the held stream and
        the programmed failure, the settle re-driven, the holds, and the meter's
        deployed gate settings (D1–D3, D6–D11), in place of its old rates, its four
        requests and "No step reads a usage report or the storefront's ledger"; "Lane
        time": the stub keeps no time (D4); "The lanes' payments target": the inference
        profile declares no stream pause, and holds beside the two registries the
        stub's address and control token and the meter's and operator's credentials
        (pre-closeout review 17, F3).
      - `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then
        advance it explicitly": the inference lane's holds among the lanes the rule
        covers (D11); and its opening sentence, which speaks of compute-lane scenarios
        alone, as does that of `docs/guidance/repository/deal-scenarios.md`
        (pre-closeout review 17, F3).
      - `docs/development/VALIDATION_RUNBOOK.md`, "12. System Integration / E2E
        Tests": running the inference lane locally (`make -C e2e-tests
        test-e2e-inference`), what it needs on Apple silicon (`anvil` on `PATH`, and
        `DOCKER_DEFAULT_PLATFORM=linux/amd64`, without which Compose tries to pull the
        image of the storefront service, which pins its platform), and rerunning the
        scenario against a stack already up, all as section 6's notes found them; say
        whether the other lanes, whose stacks pin a service to the same platform, need
        the same (implementation review 11, F4).
      - The spec delta merges by the archive (8.12) into
        `openspec/specs/test-compatibility/spec.md`.
      - D12, D13, D14, D15 and D16 have no permanent destination beyond those named,
        as the proposal records.
      `test-compatibility` has no `index.md`; `make check-spec-index
      CHANGE=strengthen-inference-end-to-end`.
- [ ] 8.10 **Guidance placement.** 8.9's edits of `deterministic-tests.md` and
      `deal-scenarios.md` are the change's guidance edits: read them against the layer
      test and adjacency and record the reading; then `make check-guidance` and
      `change-workflow check guidance`.
- [ ] 8.11 **Documentation citations.** `make check-doc-citations
      CHANGE=strengthen-inference-end-to-end` and `make check-citations
      CHANGE=strengthen-inference-end-to-end`, every citation resolved; then
      `change-workflow openspec validate strengthen-inference-end-to-end --strict`.
- [ ] 8.12 **Archival.** `change-workflow openspec archive
      strengthen-inference-end-to-end -y`, merging the delta; then read
      `openspec/specs/test-compatibility/spec.md` against the shipped scenario, stub and
      checks and fix text behind them there.
