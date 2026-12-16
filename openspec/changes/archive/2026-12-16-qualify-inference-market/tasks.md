# Tasks

Implementation waits for `strengthen-inference-end-to-end` (D2). Before section 1 starts,
the orchestrating session merges its branch into this one and resolves the conflicts D2
names. Every file, helper and setting below is named as that merge leaves it.

Each section ends at its verification point, where its last task records the results in
the section's notes. Every section runs `change-workflow run pre-commit
qualify-inference-market` before its commit. That command fails its skills check on a
missing `.codex/skills/` link, an unowned row of `openspec/changes/README.md`; any other
failure is the section's. A distribution or chart whose shipped contents change takes one
version step for the whole change, which `make check-version-bumps` holds
([`package-versions.md`, "Versioning policy"](../../../docs/guidance/repository/package-versions.md#versioning-policy));
tests and test dependencies ship in no wheel and take none (D13). Locks follow with
`make lock`.

A new check is broken once on purpose while it is written, and its notes say how it
failed.

## 1. The Helm release passes the strengthened deal

Delivers a release that serves `e2e_inference_deal` as the merged lane states it (D2);
implements `test-compatibility`, "Two inference sellers of one model run in the inference
lane", its Helm scenario's premise of one working seller. Touches
`helm/charts/inference-model-stub/`, `helm/Chart.yaml`, `helm/local-values.yaml`,
`helm/Makefile`, `helm/scripts/topology-secrets.sh`, `helm/tests/test_release_topology.py`
and two description documents. Part of it may already be in the merge commit; the section
holds the release to the whole list either way.

- [x] 1.1 Confirm the merge: `git merge-base --is-ancestor
      fork/feat/strengthen-inference-end-to-end HEAD` succeeds, `change-workflow check
      index` passes with this change's row naming no archived dependency, and `make
      test-e2e-unit` passes before any edit. Without the merge, stop. (D2)
      Done. The merge is `HEAD`'s ancestor at `933d04966`. `make test-e2e-unit` first stopped at
      collection on macOS: `scenarios/vms/guest_isolation_probe.py` read the Linux-only
      `socket.AF_PACKET` at import. Fixed here, outside the plan: the probe names Linux's
      number, 17, where Python does not name it.
- [x] 1.2 The model stub's chart: `templates/deployment.yaml` mounts a named Secret's key
      as the control-token file and sets `MODEL_STUB_CONTROL_TOKEN_FILE` to its path, both
      present when the value names a Secret and both absent otherwise; `values.yaml` and
      `values.schema.json` gain that value and lose `MODEL_STUB_CHUNK_DELAY_SECONDS`.
      Extend `tests/test_render.py`: the mount, the volume and the setting asserted
      together, present and absent; the removed setting and an unknown key refused by
      name. Step the chart's version and the umbrella's, with its dependency row, once.
      Verified by `make -C helm test-render`. (D2, D13)
      Done. The value is `controlTokenSecret`; its form is in the design, "What implementation
      settled". The chart is 0.2.0 and the umbrella 0.11.0. Static configuration: the chart's
      `tests/test_render.py`, 10 passed, each new check broken once and failing.
- [x] 1.3 The release's Secrets: `helm/scripts/topology-secrets.sh` and `helm/Makefile`
      create the stub's control-token Secret from the committed
      `dev-env/identities/model-stub-control-token`, and add to `config-e2e-secret.yml`'s
      `inference` section the stub's control token, the meter's credential and the
      operator's, under the names the scenario's `conftest.py` reads. The operator is a
      development account stated as `DEV_ACCOUNT_INFERENCE_OPERATOR`. Verified with 1.5.
      (D2)
      Done. The Secret is `arkhai-inference-model-stub`, its key `control-token`; the operator is
      account 10. `scripts/tests/test_change_build_and_helm_targets.py`, outside the plan's
      files, reads back the Secret and the four `inference` credentials. Static configuration:
      69 passed.
- [x] 1.4 `helm/local-values.yaml`: the stub names its Secret and drops the delay; the
      authority's `trusted_principals` gain the operator as `admin`; the first offer's
      prompt rate is the lane's `100000000000000250000`; the end-to-end profile gains the
      stub's address and whatever else the scenario reads that is not a credential, and
      drops `stub_chunk_delay_seconds`; the `lane_time` parties gain the inference
      authority on wall time, and the comment saying why the authorities are left out names
      API credits' alone. Verified with 1.5. (D2)
      Done. The profile also gained the authority's address and principal, which the scenario
      reads. The `lane_time` party is `inference-authority`.
- [x] 1.5 `helm/tests/test_release_topology.py`: the stub's settings compared without the
      delay; the control-token Secret mounted where the stub reads it; the secret settings
      of `test_release_ones_inference_deal_settings_are_the_release_s_own` as 1.3 leaves
      them; the operator the one `admin` the authority trusts and the account
      `topology-secrets` derives its credential from; the authority among the wall-time
      parties. The offers are still held equal to the lane's. Verified by `make -C helm
      test-render` with the loader environments the validation runbook's section 5 lists,
      so that no check prints `skip:`. (D2)
      Done. Static configuration: `make -C helm test-render`, 311 checks passed and none printed
      `skip:`; each new check was broken once and failed.
- [x] 1.6 `docs/development/DEPLOYMENT_AND_CONFIG.md`: "Release topology" says what Secret
      carries the stub's control token and whom the authority trusts as its operator, and
      the Secrets `topology-secrets` writes include them. `docs/development/TESTING.md`,
      "Lane time": the parties the release names on wall time. Verified by `make
      check-doc-citations CHANGE=qualify-inference-market`. (D2)
      Done. Also brought up to date: `docs/guidance/repository/chart-render-tests.md`,
      `dev-env/identities/README.md` and the docstring of `helpers/lane_time.py`.
- [x] 1.7 Verification point. Static configuration: `make -C helm test-render`, no skip.
      Unit: `make test-e2e-unit`. System: `make validate-helm
      CHANGE=qualify-inference-market` on the section's commit, `e2e_inference_deal`
      passing there, its attempt recorded; where the session cannot reach the cluster, the
      notes say so and the `helm` evidence validation gathers for the round's commit is
      this section's proof. `change-workflow run pre-commit qualify-inference-market`.
      (D2)
      Static configuration: `make -C helm test-render`, 313 checks, none printing `skip:`.
      Unit: `make test-e2e-unit`, 1819 passed, 1 skipped. System: `make validate-helm` passed,
      attempt `20261216T051101.995889Z` of tree `ae12751375bb36cf14ddcb4437ea34895ed62e70`, 15
      passed and 2 skipped: `test_inference_metering` passed whole, and
      `test_inference_full_deal` ran every stage but its last, an hour forward, blocked on wall
      time, as the API-credit deal's is. No metrics source answered, so no memory was measured.
      Pre-commit exits 1 on two commands, at each section's commit but 8's and for the same causes: the
      skills check's missing link, and `make validate-local` at `test-bare-metal-iac`, which
      reads Linux's `/proc` and so fails on this macOS host (2 failed, 42 passed, 82 errors), as
      before this change. `make test` runs no suite after it, so each section ran the suites
      covering its files by themselves.

Round triage, review 13 F4: the chart ignores the retired `MODEL_STUB_CHUNK_DELAY_SECONDS`,
which 1.2 had it refuse. Static configuration: 10 passed, and 313 render checks, none printing
`skip:`.

## 2. A second seller runs in the inference lane

Delivers the second seller's three services, on lane time and held, with nothing yet
buying from them (D3, D12); implements `test-compatibility`, "The inference lane runs
every party on lane time" and "Scenarios hold shared services for the whole module", and
`inference`, "Inference state is isolated", through the second seller's own volumes.
Touches `compose.inference-lane.yml`, `domains/inference/`, `dev-env/`,
`e2e-tests/config/`, the inference scenario's `conftest.py` and helpers, and the checks
that hold them.

- [x] 2.1 Compare the delta's two MODIFIED requirements this section implements with the
      permanent text the merge brought, and write into the delta whatever that text has and
      the delta lacks, adding only the second seller. Verified by a diff recorded in the
      notes, and `change-workflow openspec validate qualify-inference-market --strict`.
      (D12)
      Done, no edit: each of the two differs from the permanent text by the second seller alone.
- [x] 2.2 The second seller's identities, as obvious fixtures:
      `dev-env/identities/second-inference-service.ed25519` and
      `dev-env/identities/second-inference-meter.ed25519`, derived from labels as the first
      seller's are; `dev-env/identities/second-inference.identity.env` and
      `dev-env/identities/second-inference.storefront.secrets.toml`, for a development
      account no other component of the lane signs or sends as. `dev-env/identities/README.md`,
      "The inference stack" and its account table, states each, whose it is, and where it
      is pinned. Verified by `make test-release-tooling
      TESTS=scripts/tests/test_committed_stack_values.py`, extended to hold each pin to its
      credential. (D3)
      Done. The account is 7. Static configuration: `test_committed_stack_values.py` holds each
      seller's pins to the credential its stack binds, and the second's identities and wallet
      apart from every other party's. The lane doubles' identities are in their images and are
      not compared.
- [x] 2.3 Its configuration: `domains/inference/routes.inference.lane-second.yaml`, the
      first seller's `model_id` and served name at another quantization (`int8`), registered at the
      second meter's address; `domains/inference/storefront/storefront.inference.lane-second.toml`,
      one offer in the same asset at a higher prompt and a higher completion rate, on lane
      time; `dev-env/inference-meter/config-second-seller.yml`, the second authority, market
      addresses and route, in front of the one stub. Verified with 2.6. (D3)
      Done. The second seller's rates are `300000000000000250000` and `3000000000000000000000` a
      million tokens.
- [x] 2.4 `compose.inference-lane.yml`: `second-inference-service`,
      `second-inference-meter` and `second-inference-storefront`, on the first seller's
      images, health checks and memory limits, each stateful one on a volume of its own, all
      on injected time, with no host port, the operator trusted as `admin`. Nothing is added
      to the full local stack or the generated seller's market. Verified with 2.6. (D3)
      Done. The services are written out, not extended (design, "What implementation settled").
      Both meters take the lane's one time-control token.
- [x] 2.5 The runner: `e2e-tests/config/config-inference-lane.yml` names the three among
      its lane-time parties and gains an `inference_second` section with the second seller's
      addresses, pins and credentials. `helpers/lane_time.py` gains the storefronts a
      `lane_time` section names, beside `registry_admins_from`, and the inference
      `conftest.py`'s `storefront_loops_held` holds each of them through
      `compute_deal.storefront_loops_held`, releasing in reverse. The deal module lists the
      fixtures it lists today. Verified with 2.6, and a unit case of the new helper over a
      section keyed by name and one that is a list. (D3)
      Done. `storefront_loops_held` takes no fixture and builds a client for every storefront
      `lane_time` names.
- [x] 2.6 The checks: `scripts/tests/test_lane_compose.py` (the lane alone runs the second
      seller; its services share no volume or credential with the first's);
      `e2e-tests/tests/unit/test_lane_time_profiles.py` (its parties, where each one's
      injected time comes from, and the credential each is set with);
      `e2e-tests/tests/unit/test_domain_stack_configuration.py` (the new section, the second
      route held to the offer that sells it, the same `model_id` and asset, another
      quantization, both rates higher);
      `e2e-tests/tests/unit/test_lane_identity_settings.py`;
      `e2e-tests/tests/unit/test_scenario_lane_holds.py` and
      `e2e-tests/tests/unit/test_scenario_holds.py` (the storefront hold covers every
      storefront the lane's profile names, so a second seller left out of the profile's
      parties, or out of the hold, fails). Verified by `make test-e2e-unit` and `make
      test-release-tooling TESTS=scripts/tests/test_lane_compose.py`. (D3)
      Done. `test_scenario_lane_holds.py` is unchanged, since which holds a module takes did not
      change; `test_scenario_holds.py` runs the storefront hold over the lane's merged profile
      against the storefronts its Compose files run. Each new check was broken once and failed.
- [x] 2.7 `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance
      it explicitly": the inference lane's storefronts, both held;
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition", the
      overlay's row. Verified by `make check-guidance` and `make check-doc-citations
      CHANGE=qualify-inference-market`. (D3, D12)
      Done. The time-settings row of the same table names the second seller's files too.
- [x] 2.8 Verification point. Unit and static configuration: 2.6's suites. System: `make -C
      e2e-tests test-e2e-inference` from a fresh stack, the existing deal unchanged and
      passing with both sellers up and held, and each party at lane time; record the peak
      memory of the lane's containers, since the lane grows by three services.
      `change-workflow run pre-commit qualify-inference-market`. (D3)
      Unit: `make test-e2e-unit`, 1827 passed and 1 skipped. Static configuration: `make
      test-release-tooling`, 1699 passed and 22 skipped; `make -C helm test-render`, 313.
      System: `make -C e2e-tests test-e2e-inference` from a fresh stack, 2 passed, on an arm64
      host with `DOCKER_DEFAULT_PLATFORM=linux/amd64`. The containers' memory peaks sum to 2.3
      GiB, of which the second seller is 0.6. Pre-commit: as 1.7.
      End-to-end: `e2e_inference_deal`, in the inference lane.

## 3. A buyer tells two sellers apart and deals with each

Delivers the two-seller scenario in the lane's pipeline selection (D3, D11); implements
`test-compatibility`, "Two inference sellers of one model run in the inference lane", and
`inference`, "Inference state is isolated", "Two sellers serve one model". Touches
`e2e-tests/` and `scripts/tests/test_validate_slice.py`.

- [x] 3.1 Move what the two modules share from
      `e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py` to
      `helpers/inference_lane.py`, beside the lane-time helper: the deal's query, the purchase,
      the bought key, the request, and the reads that assert a charge, a refusal and the
      journal. The deal's stages, query, literals and fixtures stay as they are. Verified by
      `make test-e2e-unit`, with `test_inference_deal_stages.py`'s refusal of a charge read
      from an answer or the stub's table covering the helper too. (D3)
      Done. The deal's stages, queries, literals and fixtures are unchanged but for the moved
      names. Each moved assertion states what it saw, since pytest explains one only in a test
      module.
- [x] 3.2 `conftest.py`: the second seller's storefront administrator and its buyer's key
      read, from `inference_second`, each beside the first seller's. Verified with 3.4. (D3)
      Done: `second_inference_storefront_admin` and `second_inference_buyer_keys`.
- [x] 3.3 Write `test_inference_two_sellers_buyer_cli.py`, beside the deal's module,
      under the marker `e2e_inference_two_sellers`, declared in `e2e-tests/pyproject.toml`,
      taking the lane's holds. It steps `alkahest-chain-probe` and `listing-derivation` at
      each storefront, then:
      - searches by `model_id` and finds both listings, by a rate bound only the first
        seller meets and finds its alone, by the second's quantization and finds that alone,
        and by the deal's own query and finds the first seller's alone;
      - buys a key from each, each delivering its own seller's address;
      - presents the first seller's key at the second's meter: `401`, no journal entry, both
        balances unchanged;
      - sends one request at each seller, each charged that seller's literal, worked out in
        a comment from the stub's table and the seller's rates, the other's key unchanged.

      Each balance is read through the storefront that sold the key, and no stage waits for
      a duration. Verified with 3.5. (D3)
      Done, as `test_a_buyer_tells_two_sellers_of_one_model_apart` and
      `test_a_buyer_deals_with_each_of_two_sellers`, over one module fixture. The refusal's body
      is `{"error": "invalid_api_key"}`, with no purchase pointer. Each assertion was broken once
      on the running lane and failed where it should.
- [x] 3.4 `e2e-tests/Makefile`: `E2E_INFERENCE_MODULE` selects both markers, so the nightly
      run and validation do. Extend `test_inference_deal_stages.py`'s literal-charge check
      to the new module, and `scripts/tests/test_validate_slice.py` with a lane selecting
      both, whose Helm summary lists `e2e_inference_two_sellers` as not run; `HELM_SCENARIOS`
      does not change. Verified by `make test-e2e-unit` and `make test-release-tooling
      TESTS=scripts/tests/test_validate_slice.py`. (D11)
      Done. Static configuration: `test_validate_slice.py`, 155 passed; the scenario is among
      the Helm summary's not-run scenarios. Each new check was broken once and failed.
- [x] 3.5 `docs/development/TESTING.md`, "System Integration Tests (End-to-End)", the
      inference lane: the second seller, what the scenario proves, that both storefronts are
      held, and that the Helm release runs one seller and reports the scenario as not run.
      Then the verification point. Unit: `make test-e2e-unit`. System: `make -C e2e-tests
      test-e2e-inference` from a fresh stack, and the two modules once more on the same
      stack, so neither depends on the other having run or not. `change-workflow run
      pre-commit qualify-inference-market`. (D3, D11)
      Done. The validation runbook's rerun of the lane selects both scenarios too.
      Unit: `make test-e2e-unit`, 1831 passed and 1 skipped. Static configuration: 313 render
      checks; `make test-release-tooling`, 1699 passed and 22 skipped. System, on the host 2.8
      names: from a fresh stack, 4 passed; both modules again on that stack, 4 passed; the
      two-seller module alone on another fresh stack, 2 passed. Pre-commit: as 1.7.
      End-to-end: `e2e_inference_two_sellers` and `e2e_inference_deal`, in the inference lane.

## 4. A key's allowance and standing bind each request at the meter

Delivers three integration tests of the meter against the real authority
(D4, D5); implements `inference`, "A key's allowance and standing bind each request at its
reserve". Touches `domains/inference/meter-service/tests/integration/` alone; a failure
that is a defect of the meter or the authority is fixed here when its fix is small.

- [x] 4.1 `authority.py`, beside `issue` and `balance`: a revocation and a top-up of an
      issued key through the authority's own routes and typed client. Verified with 4.3.
      (D5)
      Done. `top_up` issues into the existing key under a negotiation of its own, as a second
      purchase does. `usage_reports`, beyond the task, reads the authority's signed reports for
      one key as the operator.
- [x] 4.2 `test_meter_against_authority.py`: N requests at once on a key covering the bounds
      of k, the model server holding its answers. Wait for the k arrivals and the N−k
      answers; assert exactly k bodies at the server and N−k `402 insufficient_credits` with
      the purchase pointer while the k are held; release them, and assert k answers and a
      balance lower by exactly k charges. Nothing waits on a duration, and nothing stays
      held when the test ends. Verified with 4.4. (D4)
      Application integration. Eight requests on 55 credits, each held as 14: three are admitted,
      and their three charges leave 46.
- [x] 4.3 `test_streams.py`: a key revoked after its stream's first chunk, whose stream
      completes and is charged its reported usage and whose next request is `403
      key_revoked` reaching no server; and a key whose second request is refused `402` while
      a held first one takes most of its allowance, topped up, its second request then
      admitted with the first still held, each settled once by the authority's record.
      Verified with 4.4. (D5)
      Application integration. Revoked: the stream is relayed whole and reported `completed`, 3
      debited. Topped up: two reports, two request ids, 3 debited each, 22 left.
- [x] 4.4 Verification point. Application integration: `make -C domains
      test-inference-meter`, and the three tests repeated twenty times in one session with
      no failure. `change-workflow run pre-commit qualify-inference-market`. D6's cited
      tests pass unchanged in the same runs, the meter's here and the authority's with `make
      -C domains/api/authority test`; record them by name. (D4, D5, D6)
      Application integration: `make -C domains test-inference-meter`, 105 passed; the three
      tests twenty times in one session, 60 passed; `make -C domains/api/authority test`, 381
      passed. No source of the meter or the authority changed. Each test was broken in the
      authority's or the meter's code and failed.
      D6's cited tests passed unchanged. Meter:
      `test_a_model_server_reporting_no_usage_settles_unmeasured_and_releases_the_hold`,
      `test_a_stream_reporting_no_usage_settles_unmeasured`. Authority:
      `test_a_hold_is_never_settled`, `test_a_settle_arrives_after_its_hold_lapsed`,
      `test_a_settle_is_repeated`, and, in `test_keys_service.py`,
      `test_issue_is_idempotent_on_negotiation_id`,
      `test_concurrent_exact_retry_commits_one_grant` and
      `test_expired_hold_replaced_and_replay_does_not_commit_twice`.
      Pre-commit: as 1.7. End-to-end: none is owed; each case needs one service and the
      authority it asks (D1).

## 5. One profile matrix for the four buyer plugins

Delivers `core_buyer.profile_conformance` and the four suites that run it (D9, D13);
implements `test-compatibility`, "Buyer profile compatibility is deterministic across
domains". Touches `core/buyer/`, the four plugins' tests and test dependencies, and locks.

- [x] 5.1 Write `core/buyer/src/core_buyer/profile_conformance.py` in the form of
      `core/src/market_core/domain_conformance.py`: a frozen case object with the two hooks
      D9 gives, and one function per case — fresh signs as the selected profile and follows
      a change of selection; recovery signs as the recorded profile; a missing and a
      mismatched profile refused before any authenticated effect; the credential canary
      absent from run log, configuration, output and errors. It raises `AssertionError` and
      imports no test framework. `arkhai-core-buyer` takes a minor version. Verified with
      5.2. (D9, D13)
      Done. `arkhai-core-buyer` is 0.13.0. What the cases add to D9's form, and the loopback
      market shipped beside them, are in the design, "What implementation settled".
- [x] 5.2 `core/buyer/tests/unit/test_profile_conformance.py`: the functions pass on an
      adapter that behaves, and each one fails, naming its case, on an adapter wrong in that
      one way. Verified by `make -C core/buyer test`. (D9)
      Unit: the cases pass on a buyer that behaves, and buyers each wrong in one way fail the
      case meant for them. Integration: `test_loopback_market.py`, over HTTP. `make -C
      core/buyer test`, 412 passed as the round's triage left it.
- [x] 5.3 Run the matrix through each plugin's own commands:
      `domains/vms/buyer/tests/test_profile_conformance.py`,
      `domains/apicredits/buyer/tests/test_profile_conformance.py` and
      `domains/inference/buyer/tests/test_profile_conformance.py`. Each suite's test
      dependencies require the version of `arkhai-core-buyer` 5.1 gives; no plugin's
      runtime bound moves. Verified by `make -C domains test-vms-buyer test-inference-buyer`
      and `make -C domains/apicredits/buyer test`. (D9)
      Application integration, each plugin's command application over its real clients to the
      loopback market, nothing inside the plugin replaced: VM 355 passed; API credits 81 passed;
      inference 33 passed and 2 strict expected failures, as the round's triage left them. The VM
      and API-credit suites negotiate an `arkhai.payments.v1` option, inference's an Alkahest
      one, the only mechanism it composes. `negotiate --from` refuses every open Alkahest run, an
      unowned row in `openspec/changes/README.md`. No plugin's runtime bound moved.
- [x] 5.4 `domains/bare_metal/buyer/tests/test_profile_conformance.py`: an adapter over the
      plugin's commands with `fresh_identity` and `recovery_identity` left in place, and its
      other factories replaced at their own module. A defect it finds is fixed here only
      when trivial; otherwise it becomes an unowned row in `openspec/changes/README.md`,
      "Roadmap goal — Sell metered inference as its own market domain", and the suite marks
      the case an expected failure naming the defect, strict, so it fails once repaired.
      Verified by `make -C domains/bare_metal/buyer test`. (D9)
      Application integration: `make -C domains/bare_metal/buyer test`, 94 passed. Only
      `payment_approval` is replaced. The matrix finds no defect there, so no case is an expected
      failure.
- [x] 5.5 Verification point. `make lock`, every lock naming `arkhai-core-buyer` following
      it, the `market` binary's included; 5.2 to 5.4's suites again from the relocked
      environments; `make check-packaging`. `change-workflow run pre-commit
      qualify-inference-market`. (D9, D13)
      Done. Fifteen locks name `arkhai-core-buyer` 0.13.0, and the suites whose locks moved
      passed. `make check-packaging` passes. Pre-commit: as 1.7. End-to-end: none runs the
      matrix, and none is owed.

Round triage, review 13 F2 and F3. `assert_recovery_signs_as_retained` is a sixth shared
case: the run's profile is rotated, with an overlap, before the resume. Both recovery cases
require that a request of the resume reached its seller, checked last, and inference's suite
holds both as strict expected failures matched to that check's message, which needs
`pytest.RaisesExc` and so pytest 8.4.0. Broken twice through each plugin: the new case alone
failed in all four suites, inference's as a failure and not an expected one.

## 6. The meter's reading of usage is held to a running vLLM

Delivers the live test, its target and the version the stack, the quickstart and the
companion name (D7, D11); implements `test-compatibility`, "The meter's reading of usage
is verified against a running vLLM". Touches `domains/inference/compose.yml`,
`domains/inference/meter-service/`, the root `Makefile` and the documents 6.5 names.

- [x] 6.1 `domains/inference/compose.yml`, the `vllm` profile: `vllm/vllm-openai-cpu:v0.35.0`
      pinned by its multi-architecture digest, the model pinned by revision, the command
      checked against that version. `scripts/tests/test_lane_compose.py` requires both pins
      beside the served name it requires today. Verified by `make test-release-tooling
      TESTS=scripts/tests/test_lane_compose.py`. (D7)
      Static configuration: 73 passed, under `COMPOSE_REQUIRED=1`. Running the image added
      `shm_size` and a smaller key-value cache to the profile (design, "What implementation
      settled"). `VLLM_MODEL_REVISION` sets the revision, so a `VLLM_MODEL` of one's own needs its
      own beside it.
- [x] 6.2 The harness, `domains/inference/meter-service/tests/vllm/`, in the form of
      `tools/frp-grant-admission/tests/frp/`: it reads the image, environment and command
      from the rendered Compose configuration, with the variables that could name another
      build unset; runs the container on a loopback port; removes it whatever happens; and
      prints the image and revision it ran. `VLLM_GATE=1` turns a skip, an empty collection,
      or Docker, the image or the model missing into a failure naming it. Without it every
      test there skips, naming the target. Verified by `make -C domains test-inference-meter`
      (skipped, named) and the gate run with Docker out of reach (failed, named). (D7)
      Done, in `server.py` and `conftest.py`. The default suite: 105 passed, 4 skipped, each
      naming `make test-inference-meter-vllm`. The gate failed, naming the cause, with Docker out
      of reach, no `docker`, an unknown digest, an unknown revision and an empty collection, and
      left no container.
- [x] 6.3 The four requests, as D7 gives them, in
      `domains/inference/meter-service/tests/vllm/test_usage.py`, with the meter and
      authority helpers of `tests/integration/`: one prompt with several choices and several
      prompts, each cut once every choice's first chunk has reached the client, settled
      `cancelled`; an unstreamed answer and a stream read to its end, settled `completed`
      with vLLM's usage in the stub's two forms. The expected counts come from the bytes the
      meter read, through `logprobs`, and each prompt's own unstreamed answer, never from
      the cumulative usage. Each charge is the fall in the key's balance. Verified with 6.4.
      (D7)
      External-process integration. The client leaves once every choice has reached it three
      times, not once, and each choice must have stopped short of its limit; D7's correction
      says why. Three breaks of the installed event reader each failed both cut streams.
- [x] 6.4 Targets: `test-vllm` in the meter's `Makefile` and `test-inference-meter-vllm` in
      the root's, neither part of `make test`. Run it to a pass, and record the commit, the
      host's architecture, the image digest, the model's revision, and each request's counts
      and charge. Where vLLM answers otherwise than the meter assumes, fix the meter here if
      the fix is small, with a case for it in `tests/integration/test_streams.py`; otherwise
      stop and report it. Where the target cannot be made to pass on any machine at hand,
      the notes say what was tried, and the round's triage takes D11's withdrawal. (D7, D11)
      Passed, 4 tests, on 2026-12-16, on `cede60822` with this section's diff, after its last
      edit to the test, the harness, the meter's helpers and the profile. Host: arm64, Docker
      29.8.0, 10 processors and 7.75 GiB given to Docker. Image:
      `vllm/vllm-openai-cpu:v0.35.0`, digest
      `sha256:b7ab9181b53ef5c88629acc750b1a701658b92aa10c4d916cca53d7282308710`, its arm64
      build. Model: `HuggingFaceTB/SmolLM2-135M-Instruct` at
      `12fd25f77366fa6b3b4b768ec3050bf629380bac`.

      | Request | Prompt tokens | Completion tokens | Charged |
      |---|---|---|---|
      | One prompt, three choices, cut | 3 | 7 each | 21,004 |
      | Two prompts, two choices each, cut | 3 and 11 | 4, 4, 4 and 3 | 15,015 |
      | Unstreamed | 31 | 5 | 5,032 |
      | Streamed to its end | 31 | 7 | 7,032 |

      vLLM answers as the meter assumes, so the meter is unchanged. A cut stream's completion
      tokens differ from run to run, since vLLM is not held. The server held 3.26 GiB, the
      arm64 image is 1.35 GB compressed and the model's weights 269 MB.
- [x] 6.5 Once it has passed: `docs/inference-seller-quickstart.md`, "A vLLM server in the
      stack", names the same version of vLLM's own GPU image, its command checked against
      that version; `openspec/specs/inference/architecture.md`, "What a response is
      charged", states the version the reading is verified against and that the stub's two
      forms are vLLM's; `docs/development/TESTING.md`, "Integration Tests", describes the
      test and who runs it; `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional
      Environment-Dependent Local Tests", says how to run it, what it downloads and what it
      needs. Verified by `make check-doc-citations CHANGE=qualify-inference-market`. (D7,
      D12)
      Done. The quickstart's command was run at `v0.35.0` on the CPU build, with a smaller model.
      The GPU image, whose tag and entry point were read from its registry, was not run. What the
      test shows is in a new `openspec/specs/inference/testing.md`.
- [x] 6.6 Verification point. External-process integration: 6.4's recorded pass.
      Application integration: `make -C domains test-inference-meter`. Static configuration:
      6.1's. `change-workflow run pre-commit qualify-inference-market`. (D7, D11)
      External-process integration: 6.4's pass. Application integration: 105 passed, 4 skipped.
      Static configuration: the scripts' whole suite, 1699 passed and 22 skipped. Pre-commit: as
      1.7. End-to-end: none is owed (D7, D11).

Round triage, review 13 F5: the target was run again on a clean checkout of `78290c0fb`,
tree `dcf5a4391417f11cccbf222ea1e8296db1e49f16`, on 2026-12-16, so that its record names a
commit. `make test-inference-meter-vllm`: 4 passed, on the host, image digest and model
revision 6.4 records.

| Request | Prompt tokens | Completion tokens | Charged |
|---|---|---|---|
| One prompt, three choices, cut | 3 | 4, 3 and 3 | 10,004 |
| Two prompts, two choices each, cut | 3 and 11 | 3 each | 12,015 |
| Unstreamed | 31 | 5 | 5,032 |
| Streamed to its end | 31 | 7 | 7,032 |

## 7. The generated stack sells, and charges through its stop

Delivers the sale and the charge through the stop (D8, D11); implements
`test-compatibility`, "A generated inference seller's stack is proven to sell and to
charge through its stop". Touches `scripts/inference_seller_stack.py`, its tests,
`compose.inference-seller.yml`, `dev-env/inference-seller/` and the documents 7.5 names.

- [x] 7.1 `compose.inference-seller.yml` binds the stub's controls to the committed
      `dev-env/identities/model-stub-control-token`. Verified by `make test-release-tooling
      TESTS=scripts/tests/test_inference_seller_compose.py`, extended to it. (D8)
      Done: `test_the_market_gives_the_model_stub_the_committed_control_token` (static
      configuration), which fails without the binding.
- [x] 7.2 The buyer: `dev-env/inference-seller/buyer.config.toml`, pinning the development
      registry and the chain's address book, with a development account's wallet; and a step
      of the script that runs an amd64 container of its own on the market's network,
      installs `arkhai-core-buyer` with `arkhai-inference-buyer` there from the wheelhouse as
      a buyer does, and imports its profile from `dev-env/identities/buyer.eip191`. The
      container is removed with the tool's. Verified with 7.4. (D8)
      Done: the step "install the buyer", its profile created with `market profile create`.
      `scripts/tests/test_committed_stack_values.py`, outside the plan, holds the configuration
      to `seller.toml`, its mounts and its account.
- [x] 7.3 The steps, once the stack sells again after its changed limit: buy a key and call
      the model at the delivered address, the balance read by the buyer's `keys` command
      falling by the literal charge; program the stub to hold a stream after its first
      chunk, begin one, start `docker compose stop`, follow Docker's events until the meter
      is recorded told to stop, release the stream, and require that it ends whole and that
      the meter exited before the authority was told; start the stack again on its volumes
      and require the balance lower by the stream's literal charge. Every wait is for an
      event, bounded. Each literal is worked out in a comment from the stub's token table
      and `seller.toml`'s prices. The module's docstring and closing line say what it proves.
      Verified with 7.4. (D8)
      Done, as three steps: "buy a key and call the model", "stop the stack while it serves a
      request", "start the stack again and read the stream's charge".
- [x] 7.4 `scripts/tests/test_inference_seller_stack.py`, over its `Docker` and `Clock`
      doubles: the stream is released only after the meter's recorded signal; a stream cut
      short, a balance that did not fall by the literal, and a meter whose signal is never
      recorded each fail naming their step; the buyer's container is removed however the run
      ends. Verified by `make test-release-tooling
      TESTS=scripts/tests/test_inference_seller_stack.py`. (D8)
      Done: unit for `require_whole`, and integration of the script's steps over the doubles for
      the rest. One test runs a real silent process, to show the bound on the signal ends one.
- [x] 7.5 `docs/development/TESTING.md`, "Smoke Tests (Deployment Validation)": what the run
      proves of a sale and of the stop, in place of what it did not show;
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent Local
      Tests": its entry; `docs/guidance/repository/compose-stacks.md`, "A stack's
      configuration lives in committed files": the buyer's configuration among the committed
      inputs; `dev-env/identities/README.md`: where the account is used. Verified by `make
      check-doc-citations CHANGE=qualify-inference-market` and `make check-guidance`. (D8,
      D12)
      Done. `docs/development/DEPLOYMENT_AND_CONFIG.md`, outside the plan, lists what the overlay
      binds and the committed inputs. `deployment-state`'s evidence is 9.12's.
- [x] 7.6 Verification point. System: `make test-inference-seller-stack` run to a pass, its
      commit, the host's architecture, the Compose version, both charges and the stop's two
      times recorded. Unit and static configuration: `make test-release-tooling` over 7.1's
      and 7.4's files. `change-workflow run pre-commit qualify-inference-market`. Where the
      target cannot be made to pass, as 6.4. (D8, D11)
      Done. `make test-inference-seller-stack` passed on 2026-12-16 on the tree this section
      commits, its parent `fc5c37f6d`: arm64 host, the seller's images and the buyer's
      container emulated as amd64, Docker 29.8.0, Compose 5.5.0. The call was charged
      3,200,000,000,000 and the stream 3,900,000,000,000, of a key's 10^18. At the stop the
      meter was told at 08:53:13.346, exited at 08:53:14.271, and the authority was told at
      08:53:14.288 (UTC). After it only documents, these notes, and the script's docstrings
      and one comment changed. Over the section's three test files `make test-release-tooling` gave 114
      passed, and over the whole scripts suite 1719 passed and 22 skipped, each for a tool or
      version this host lacks. `change-workflow run pre-commit` failed on the two commands
      1.7 names, and on nothing else: the skills check, and `make validate-local` at
      `test-bare-metal-iac`, after which `make test` runs no suite.
      End-to-end: none runs a generated stack, and none is owed (D8); its run is this
      section's.

Round triage, review 13 F5: the target was run again on a clean checkout of `78290c0fb`,
tree `dcf5a4391417f11cccbf222ea1e8296db1e49f16`, on 2026-12-16, so that its record names a
commit. `make test-inference-seller-stack` passed, on the host and versions 7.6 records. The
call was charged 3,200,000,000,000 and the stream 3,900,000,000,000. At the stop the meter
was told at 09:43:23.610, exited at 09:43:24.452, and the authority was told at 09:43:24.460
(UTC). A first attempt stopped before any image was built, the shell having no `anvil` on
its path.

## 8. What is release-qualified, and by which run

Delivers the statements D10 and D11 owe, and the check that the documents agree with the
runs; implements no requirement of its own. Touches `docs/development/TESTING.md`.

- [x] 8.1 `docs/development/TESTING.md`, the inference lane: only the Python gate replays
      the metered trace, since the TypeScript and Rust gates offer no reserve or settle,
      linking
      [`contract-conformance.md`](../../../docs/guidance/repository/contract-conformance.md#cross-language-contract-conformance).
      Confirm the unowned row in `openspec/changes/README.md` still says so of the gates'
      code. Verified by reading both gates' public operations. (D10)
      Done. Both clients offer verify, consume and batch consume, and neither gate a reserve or a
      settle. The row stands.
- [x] 8.2 The same document says which inference evidence each kind of run gives: the nightly
      run and validation both scenarios, the Helm release the one-seller deal, and the two
      targets by hand. Verified against `e2e-tests/Makefile`, `.github/workflows/e2e.yml`
      and `HELM_SCENARIOS`. (D11)
      Done, as a table in the inference lane's entry.
- [x] 8.3 Confirm that each target's recorded pass still stands: a commit after it that
      changed what the target exercises is followed by another run, recorded beside the
      first. Verified by `git diff --stat` from each recorded commit, in the notes. (D11)
      Both stood at the round's commit: since each run only documents, docstrings, a comment, a
      Compose test's variable filter and a pytest option had changed. Both were run again at
      `78290c0fb` in the round's triage (6.4, 7.6), and 9.8 says what has changed since.
- [x] 8.4 Verification point. `make check-doc-citations CHANGE=qualify-inference-market`,
      `make check-guidance`, and `change-workflow run pre-commit qualify-inference-market`.
      (D10, D11, D12)
      Done: the first two pass, and pre-commit fails on the skills check alone. End-to-end: none
      is owed; the section changes documents alone.

Round triage, review 13. F1: the generated stack's target stays run by hand, for D8's and
D11's own reasons; the absent scheduled run is an unowned row in `openspec/changes/README.md`.
Both targets' passes on `78290c0fb` stand after the round's fixes, which change nothing either
exercises. Checked together: `make check-packaging`, `make check-repository` and `make
test-release-tooling`, 1719 passed and 22 skipped. Pre-commit: as 1.7.

Pre-closeout triage, review 20, both findings' edits to documents alone:

- F1: the `test-compatibility` companion covers both sellers.
- F2: the delta's "Buyer profile compatibility is deterministic across domains" states that a
  resumed run reaches its seller, and that the inference plugin's does not.

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code edit
returns the change to implementation.

- [x] 9.1 **Comment hygiene.** `change-workflow check change-names
      qualify-inference-market`, `change-workflow check task-references
      qualify-inference-market`, and `make check-comment-hygiene`.
      Done. All three checks pass. The comments and docstrings the change added were read: each
      describes the current system, and none names the change, a review or a migration.
- [x] 9.2 **Import placement.** Every import sections 1–8 and their review rounds added is
      module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      qualify-inference-market` gives as `base`.
      Done, against `fork/feat/package-inference-seller`: the check passes, and the diff adds no
      import inside a function.
- [x] 9.3 **Documentation compliance.** Re-check D1–D14 against the placement rules and the
      destinations 9.9 names; the deltas and the documents sections 1–8 wrote state current
      behaviour and no decision history. Bring the proposal's "Status" up to date.
      Done. D1–D14 sit where the proposal says. The documents sections 1–8 wrote state current
      behaviour, with no wording relative to the change. The proposal's "Status" is current.
- [x] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their review
      rounds to what a later reader needs, keeping each target's recorded run whole.
      Done. The notes of sections 1–8 keep results, deferrals and destinations, and both targets'
      runs whole. Choices and their reasons moved to the design, "What implementation settled";
      the per-check accounts of what was broken on purpose were cut to the fact.
- [x] 9.5 **Roadmap currency.** `docs/development/ROADMAP.md`, "Goal 10 — Sell metered
      inference as its own market domain": remove this change's gap row and absorb the
      result into the current state — two sellers of one model told apart and kept apart,
      concurrent requests without overdraft, the meter read against a running vLLM, a sale
      and a charge through the stop of a generated stack. A proof withdrawn under D11 keeps
      its gap there, and the goal is then not recorded as complete. Say what is still
      unproven: the tool's install from PyPI, published images, and a Linux host. Name the
      update in the design-promotion record.
      Done. Goal 10 loses this change's gap row, and its current state gains the result, with
      what is unproven: the tool's install from PyPI, published images, a Linux host, and a
      scheduled run of a generated stack. No proof was withdrawn. The goal stays open on the two
      gaps `deliver-api-family-keys-without-storing` and
      `settle-inference-through-arkhai-payments` own.
- [x] 9.6 **Campaign index currency.** This change's row in `openspec/changes/README.md`,
      status `in closeout`, its notes current, and the dependency graph. The row of
      `add-persistent-buyer-profiles` says where the profile matrix is; that of
      `hold-the-api-credit-lane-timers` still says its delta carries both inference
      storefronts' holds; the non-Python gates' row stands. `make check-change-index`. Name
      the update in the design-promotion record.
      Done; the check passes. This change's row is current. The row of
      `add-persistent-buyer-profiles` says where the matrix is, and that its delta's requirement on
      the same matrix is to be reconciled with this one's. The rows of
      `hold-the-api-credit-lane-timers` and of the non-Python gates stand. The dependency graph
      changes at archive cleanup.
- [x] 9.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=qualify-inference-market`; `make check-agent-skills` only if the change touched
      `.agents/`, `.claude/` or `.codex/`.
      Done, through `change-workflow run pre-archive`, at `6fe6d560c`: `make check-packaging`
      passes, and `make check-architecture-change` finds no row the change owns. The change
      touched no agent files.
- [x] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run, its
      result, and `e2e_inference_deal` and `e2e_inference_two_sellers` in the inference
      lane; its Helm attempt, with `e2e_inference_deal` passed and
      `e2e_inference_two_sellers` not run; and 6.4's and 7.6's recorded passes, each with
      its commit and what has since changed in what it exercises. Record the TypeScript and
      Rust gates as not run against the metered trace, naming the index row (D10).
      Recorded, from validation 19, of `44874ba2c`. Only inert paths have changed since, so it
      describes the code this closeout commits.
      Pipeline: run 49770359797, `success`. Lane `e2e-inference`, 4 passed: `e2e_inference_deal`
      and `e2e_inference_two_sellers`.
      Helm: attempt `20261216T100212.121245Z`, passed, 15 passed and 2 skipped. Of
      `e2e_inference_deal`, `test_inference_metering` passed and `test_inference_full_deal` was
      skipped at its last stage, which moves lane time forward; `e2e_inference_two_sellers` was
      not run, the release having one inference seller.
      Local: waived by the owner while validation runs on macOS (workflow log seq 26). No section
      owes a CI run.
      By hand: `make test-inference-meter-vllm` (6.4) and `make test-inference-seller-stack` (7.6)
      last passed at `78290c0fb`. Since then the code changed in the buyer core package's profile
      cases and loopback market, which no shipped module imports, in tests, and in the stub's
      chart; neither target exercises any of them, so neither owes another run.
      Not run: the TypeScript and Rust gates against the metered trace, which neither can replay;
      an unowned row of `openspec/changes/README.md` holds it (D10).
- [x] 9.9 **Promotion.** Confirm the documents sections 1–8 wrote, at the destinations the
      proposal's "Knowledge to promote" names; the deltas to
      `openspec/specs/test-compatibility/spec.md` and `openspec/specs/inference/spec.md` are
      merged by 9.12. Confirm that `openspec/specs/test-compatibility/architecture.md`,
      "Lane time and the doubles' controls" and "Current limits", describes both inference
      sellers, as the requirements it links do. No capability or companion is new, so
      `openspec/specs/README.md` needs no row, and neither capability has an `index.md`. Complete a "Design promotion record"
      in `design.md` with each of D1–D14 and its location, D1, D6 and D12 to D14 having
      none. `make check-spec-index CHANGE=qualify-inference-market` and `make
      check-capability-index`.
      Done. Each document is at its destination, and the companion's two sections describe both
      sellers. The promotion record is in the design. Both checks pass.
- [x] 9.10 **Guidance placement.** `make check-guidance`. The guidance this change writes is
      `deterministic-tests.md`'s inference-lane holds, `compose-stacks.md`'s committed
      inputs and `chart-render-tests.md`'s account of the release's inference checks; confirm
      each is this repository's and spans its systems.
      Done; the check passes. Beside the three named, the change wrote `test-placement.md`'s
      buyer-command and external-process paragraphs, `openspec/specs/inference/testing.md` and an
      entry of `marketplace-identity`'s `testing.md`. The first four span systems; the last two
      each pertain to one capability and sit beside it. Nothing is misplaced.
- [x] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=qualify-inference-market`, then `change-workflow openspec validate
      qualify-inference-market --strict`.
      Done; both pass.
- [x] 9.12 **Archival.** `change-workflow openspec archive qualify-inference-market -y`,
      merging both deltas; then read each merged specification against the lane, the tests
      and the targets as shipped, correct text that says less than they do, and bring its
      "Evidence" section up to date where it has one. Correct also the evidence of
      `openspec/specs/deployment-state/spec.md` on a generated seller stack, whose second
      stop is no longer made with the meter idle (7.5).
      Done. Archived on 2026-12-16. The merge added four requirements and replaced four, each
      once and as its delta states it, and changed nothing else. Neither merged specification
      has an "Evidence" section. Corrected after it, where the text said less than, or other
      than, what shipped. In `test-compatibility`: one hold fixture covers both sellers'
      storefronts, and the hold check compares the lane's profile with its Compose files; the
      full local stack runs the first seller alone; the Helm release names its inference
      authority, and every storefront and registry, as wall-time parties; the live vLLM test
      requires each cut choice short of its limit, and its target fails on any skip or an empty
      collection; and a run a resume goes on in records the same profile and principal. In
      `deployment-state`: the local release's inference deal, and the evidence of a generated
      stack, whose second stop is made while the meter serves a stream.

Closeout triage, review 25, both findings' edits to permanent specifications alone:

- F1: the scenarios of the local Helm release's one time source, in `test-compatibility` and
  `deployment-state`, name every party the run's profile names, the inference authority among
  them.
- F2: both cut-stream scenarios of `test-compatibility`'s live vLLM requirement charge the
  tokens the metering service had read, not those vLLM had produced.
