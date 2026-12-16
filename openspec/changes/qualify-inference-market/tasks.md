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
      Done. The merge is `HEAD`'s ancestor at `933d04966`, and the index check passes. Unit:
      before any edit `make test-e2e-unit` stopped at collection on macOS, since
      `scenarios/vms/guest_isolation_probe.py` read the Linux-only `socket.AF_PACKET` as it
      was imported. With `tests/unit/test_vm_guest_isolation.py` left out, 1734 passed, 1
      skipped and 3 failed, each failure a nested collection importing the same module
      (`test_scenario_lane_holds.py`). Fixed here, outside the plan, since section 2 rests on
      those tests: the probe names Linux's number, 17, where Python does not name it, and is
      unchanged on Linux.
- [x] 1.2 The model stub's chart: `templates/deployment.yaml` mounts a named Secret's key
      as the control-token file and sets `MODEL_STUB_CONTROL_TOKEN_FILE` to its path, both
      present when the value names a Secret and both absent otherwise; `values.yaml` and
      `values.schema.json` gain that value and lose `MODEL_STUB_CHUNK_DELAY_SECONDS`.
      Extend `tests/test_render.py`: the mount, the volume and the setting asserted
      together, present and absent; the removed setting and an unknown key refused by
      name. Step the chart's version and the umbrella's, with its dependency row, once.
      Verified by `make -C helm test-render`. (D2, D13)
      Done. The value is `controlTokenSecret` (`name`, empty by default, and `key`), as the
      sample app's chart names an existing Secret. The setting is derived in
      `templates/configmap.yaml`, beside the settings the container reads through `envFrom`,
      rather than in `templates/deployment.yaml`, so the chart still sets no `env` entry and
      the pod rolls when it changes. The delay, the derived setting, a setting outside the
      stub's prefix and a value the chart does not read are each refused by name. Another
      `MODEL_STUB_` setting is not: which settings the stub reads is the stub's to say, as
      `helm.md`, "A chart's values schema types the chart's own values", has it. The chart is
      0.2.0 and the umbrella 0.11.0. Static configuration: the chart's `tests/test_render.py`, 10 passed. Broken
      once each: without the mount, the volume or the setting, the named-Secret test fails;
      with the mount always present, the no-Secret test does; and with the
      prefix, the two named refusals, or either closed set of values dropped, the refusal
      test for it does.
- [x] 1.3 The release's Secrets: `helm/scripts/topology-secrets.sh` and `helm/Makefile`
      create the stub's control-token Secret from the committed
      `dev-env/identities/model-stub-control-token`, and add to `config-e2e-secret.yml`'s
      `inference` section the stub's control token, the meter's credential and the
      operator's, under the names the scenario's `conftest.py` reads. The operator is a
      development account stated as `DEV_ACCOUNT_INFERENCE_OPERATOR`. Verified with 1.5.
      (D2)
      Done. The Secret is `arkhai-inference-model-stub`, its key `control-token`. The operator
      is account 10 of the development mnemonic: the lane's operator, account 9, is release
      2's provisioning signer. Outside the files the plan names,
      `scripts/tests/test_change_build_and_helm_targets.py` reads back the new Secret and the
      four `inference` credentials. Static configuration, through a stand-in `cast` and
      `kubectl`: `make test-release-tooling` over that file, 69 passed.
- [x] 1.4 `helm/local-values.yaml`: the stub names its Secret and drops the delay; the
      authority's `trusted_principals` gain the operator as `admin`; the first offer's
      prompt rate is the lane's `100000000000000250000`; the end-to-end profile gains the
      stub's address and whatever else the scenario reads that is not a credential, and
      drops `stub_chunk_delay_seconds`; the `lane_time` parties gain the inference
      authority on wall time, and the comment saying why the authorities are left out names
      API credits' alone. Verified with 1.5. (D2)
      Done. Beyond the stub's address, the scenario reads the authority's address and
      principal (`service_url`, `service_authority_identifier`), which the profile gained. The
      `lane_time` party is `inference-authority`, of kind `inference`. The comment also says
      why the meter is left out: on wall time it serves no time control.
- [x] 1.5 `helm/tests/test_release_topology.py`: the stub's settings compared without the
      delay; the control-token Secret mounted where the stub reads it; the secret settings
      of `test_release_ones_inference_deal_settings_are_the_release_s_own` as 1.3 leaves
      them; the operator the one `admin` the authority trusts and the account
      `topology-secrets` derives its credential from; the authority among the wall-time
      parties. The offers are still held equal to the lane's. Verified by `make -C helm
      test-render` with the loader environments the validation runbook's section 5 lists,
      so that no check prints `skip:`. (D2)
      Done. Two tests are new: the stub's token is read from the Secret `topology-secrets`
      writes, and the authority's one `admin` is the operator, its address derived from the
      account's index through `INFERENCE_SERVICE_PYTHON`. Static configuration: `make -C helm
      test-render`, 311 checks passed and none printed `skip:`. Broken once each, and failed:
      another operator address; the operator at the storefront's index; the stub naming no
      Secret; the Secret's key renamed in the script; the old prompt rate; the authority's
      party renamed; the meter's credential and the stub's address removed.
- [x] 1.6 `docs/development/DEPLOYMENT_AND_CONFIG.md`: "Release topology" says what Secret
      carries the stub's control token and whom the authority trusts as its operator, and
      the Secrets `topology-secrets` writes include them. `docs/development/TESTING.md`,
      "Lane time": the parties the release names on wall time. Verified by `make
      check-doc-citations CHANGE=qualify-inference-market`. (D2)
      Done. Also brought up to date: what the release's inference deal reads and does in
      `TESTING.md`, `docs/guidance/repository/chart-render-tests.md`,
      `dev-env/identities/README.md`, and the parties the docstring of `helpers/lane_time.py`
      lists. `make check-doc-citations CHANGE=qualify-inference-market` passes.
- [x] 1.7 Verification point. Static configuration: `make -C helm test-render`, no skip.
      Unit: `make test-e2e-unit`. System: `make validate-helm
      CHANGE=qualify-inference-market` on the section's commit, `e2e_inference_deal`
      passing there, its attempt recorded; where the session cannot reach the cluster, the
      notes say so and the `helm` evidence validation gathers for the round's commit is
      this section's proof. `change-workflow run pre-commit qualify-inference-market`.
      (D2)
      Static configuration: `make -C helm test-render`, 313 checks passed, none printed
      `skip:`, under Helm v4.3.1, where `.helm-version` pins v4.3.0. Unit: `make
      test-e2e-unit`, 1819 passed, 1 skipped, no module left out. System: `make validate-helm CHANGE=qualify-inference-market
      HELM_CONTEXT=docker-desktop` passed, attempt `20261216T051101.995889Z` of tree
      `ae12751375bb36cf14ddcb4437ea34895ed62e70`, the worktree before the commit. What changed
      after that run: documents, comments, tests, the guest-isolation probe, which no scenario
      of the run uses, and the stub chart's `settings` schema, which refuses less than it did.
      Rendered from tracked files, release 1 is byte for byte what that tree renders. The
      scenario pod: 15 passed, 2 skipped. `test_inference_full_deal` ran every stage through
      the ledger's and then reported its last, an hour forward, blocked on wall time, so it
      is one of the two skips; the API-credit deal's is the other. `test_inference_metering`
      passed whole: the failed answer cost nothing and the repeated settle was debited once.
      The session read the inference authority's status with the other parties'. No metrics
      source answered, so the run measured no memory.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on two
      commands. The skills check fails on the link named above. `make validate-local` stops
      at `test-bare-metal-iac` (2 failed, 42 passed, 82 errors), which reads Linux's `/proc`
      and so fails on this macOS host; it failed with the same counts before this section,
      which changes nothing it covers. `make test` ran no suite after it, so the two covering
      this section's files were run by themselves: `make test-deployment-packaging`, 1688
      passed and 22 skipped in the scripts' suite, then the 313 render checks, and `make
      test-e2e-unit`, as above. Every other hook command passed.
      End-to-end: `e2e_inference_deal`, on the Helm release, as above, and in the inference
      lane, which this section did not run.

Handoff. The release's operator is account 10 and the lane's account 9, so a setting
copied from one stack to the other names the wrong principal. `_inference_settings_read`
in `helm/tests/test_release_topology.py` reads every `"INFERENCE.…"` literal under
`scenarios/inference/`, so a setting of the second seller's belongs to
`inference_second`, as D3 says, or the release owes it; its pattern does not match
`"INFERENCE_SECOND.…"`. It reads that directory alone, so a setting read from
`helpers/inference_lane.py` once the shared reads move there would go unchecked. The
release's `lane_time` section names two storefronts beside the inference one, Bob's and
the API-credits one, so a storefront hold that takes every storefront the section names
holds those there too.

Round triage, review 13 F4: the chart no longer refuses `MODEL_STUB_CHUNK_DELAY_SECONDS`,
which 1.2 had it do. The stub stopped needing the setting and it has no successor, so
`configuration.md`, "A setting that belongs to one domain is named for it", has it ignored.
The schema's entry, the comment, the test's case and the phrase in `chart-render-tests.md`
went together; `MODEL_STUB_CONTROL_TOKEN_FILE`, which the chart derives, is still refused.
Static configuration: the chart's `tests/test_render.py`, 10 passed, and `make -C helm
test-render`, 313 checks passed and none printed `skip:`.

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
      Done, no edit. `git diff --no-index --word-diff` of each of the two requirements,
      the delta's against the permanent specification's, differs only by the second
      seller: the parties the lane-time requirement lists, "each storefront and inference
      service" and "each meter", "both sellers'" in its scenario, and in the holds
      requirement both sellers' storefronts' loops, in its text and its inference
      scenario. The delta lacks nothing the permanent text has. `change-workflow openspec
      validate qualify-inference-market --strict` passes.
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
      Done. The account is 7, which no other component of the lane signs or sends as; it
      is Alice's administrator in the VM stack and the Helm release's inference
      storefront, as the README says. Static configuration:
      `test_committed_stack_values.py` holds the pins of each seller's service, meter and
      storefront, its administrator's among them, to the credential its stack binds, for
      the first seller in both its stacks too. It also holds the second seller's
      identities and wallet apart from every one the stack's files give another party, and
      from the operator's. The lane doubles' identities are in their images and are not
      compared.
- [x] 2.3 Its configuration: `domains/inference/routes.inference.lane-second.yaml`, the
      first seller's `model_id` and served name at another quantization (`int8`), registered at the
      second meter's address; `domains/inference/storefront/storefront.inference.lane-second.toml`,
      one offer in the same asset at a higher prompt and a higher completion rate, on lane
      time; `dev-env/inference-meter/config-second-seller.yml`, the second authority, market
      addresses and route, in front of the one stub. Verified with 2.6. (D3)
      Done. The second seller's rates are `300000000000000250000` and
      `3000000000000000000000` a million tokens, 300000000000000.25 and 3000000000000000 a
      token, so its charges too lie past 2^53, and one for a prompt of other than a
      multiple of four tokens has a fraction to round up. The tests hold the rates above
      the first seller's and nothing more.
- [x] 2.4 `compose.inference-lane.yml`: `second-inference-service`,
      `second-inference-meter` and `second-inference-storefront`, on the first seller's
      images, health checks and memory limits, each stateful one on a volume of its own, all
      on injected time, with no host port, the operator trusted as `admin`. Nothing is added
      to the full local stack or the generated seller's market. Verified with 2.6. (D3)
      Done. The services are written out rather than extended from the first seller's: the
      checks read an overlay as plain YAML, where `extends` and `!reset` say nothing.
      `test_lane_compose.py` holds each to the first seller's image, health check, memory
      limit, platform and start order instead. Both meters take the lane's one
      time-control token.
- [x] 2.5 The runner: `e2e-tests/config/config-inference-lane.yml` names the three among
      its lane-time parties and gains an `inference_second` section with the second seller's
      addresses, pins and credentials. `helpers/lane_time.py` gains the storefronts a
      `lane_time` section names, beside `registry_admins_from`, and the inference
      `conftest.py`'s `storefront_loops_held` holds each of them through
      `compute_deal.storefront_loops_held`, releasing in reverse. The deal module lists the
      fixtures it lists today. Verified with 2.6, and a unit case of the new helper over a
      section keyed by name and one that is a list. (D3)
      Done. `storefront_loops_held` now takes no fixture: it builds a client for every
      storefront `lane_time` names. On the Helm release that is also Bob's and the
      API-credits one, as section 1's handoff says; no Helm run was made here.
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
      Done. Differs from the plan: `test_scenario_lane_holds.py` is unchanged, since it
      checks which holds a module's setup plan takes, which did not change. What the
      storefront hold covers is checked in `test_scenario_holds.py`, by running the
      fixture over the lane's merged profile against the storefronts the lane's Compose
      files run.
      Broken once each. In `test_committed_stack_values.py`, the test of each seller's
      pins failed with another authority pinned in the second meter's profile, another
      administrator in its storefront's, and, with the test of its identities, the first
      seller's meter credential or storefront identity on the second's services, or the
      buyer's key in its wallet. In `test_lane_compose.py`, the test it names failed with
      the first seller's volume on the second's service, a host port on its meter, and its
      meter in the full stack's overlay.
      In the unit suite, the test of injected time failed with the second authority on
      wall time; the operator's test with it trusting none; the storefront hold's test
      with the second storefront not a storefront party, and with the hold taking the
      first alone; the helper's unit case with the helper returning the first alone; and
      `test_domain_stack_configuration.py`'s three with the first seller's quantization,
      its prompt rate, or a storefront setting of one seller changed. The first seller's
      credential in `inference_second` failed there and in
      `test_lane_identity_settings.py`.
- [x] 2.7 `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance
      it explicitly": the inference lane's storefronts, both held;
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition", the
      overlay's row. Verified by `make check-guidance` and `make check-doc-citations
      CHANGE=qualify-inference-market`. (D3, D12)
      Done. `make check-guidance` and `make check-doc-citations
      CHANGE=qualify-inference-market` pass. The time-settings row of the same table names
      the second seller's files too.
- [x] 2.8 Verification point. Unit and static configuration: 2.6's suites. System: `make -C
      e2e-tests test-e2e-inference` from a fresh stack, the existing deal unchanged and
      passing with both sellers up and held, and each party at lane time; record the peak
      memory of the lane's containers, since the lane grows by three services.
      `change-workflow run pre-commit qualify-inference-market`. (D3)
      Unit: `make test-e2e-unit`, 1827 passed and 1 skipped, with the harness's 8
      integration and the stub's 78. Static configuration: `make test-release-tooling`
      over 2.2's and 2.6's files, 124 passed; `make -C helm test-render`, 313 checks, none
      printing `skip:`.
      System: `make -C e2e-tests test-e2e-inference` from a fresh stack, 2 passed
      (`test_inference_full_deal`, `test_inference_metering`), the deal's module
      unchanged, every party `lane_time` names set to one instant and both storefronts
      held. This host is arm64, where the target needs
      `DOCKER_DEFAULT_PLATFORM=linux/amd64`, as the validation runbook says: without it
      the stack did not start. Each container's `memory.peak`, sampled every ten seconds
      through the run, under amd64 emulation: the first seller's storefront 256 MiB,
      service 246 and meter 211; the second's 243, 192 and 156; the three registries 200,
      197 and 151; anvil 129, the payments double 124, the mediation double 116, the stub
      113. They sum to 2.3 GiB, of which the second seller is 0.6.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on the
      two commands 1.7 names, for the same causes: the skills check's missing link, and
      `make validate-local` stopping at `test-bare-metal-iac` with the same counts (2
      failed, 42 passed, 82 errors). Every other hook command passed, and no lock changed.
      `make test` ran no suite after it, so those covering this section's files were run
      by themselves: the suites above, and `make test-release-tooling` whole, 1699 passed
      and 22 skipped.
      End-to-end: `e2e_inference_deal`, in the inference lane, as above. Nothing in it
      deals with the second seller; section 3 does.

Fresh-context check: its findings were fixed, but for one. Fixed: the administrator's pin
and the wallets, which no test held; what 2.2, 2.3 and 2.6 claimed; and what named the
lane's one seller in `TESTING.md`'s "Lane time", `compose.inference-local.yml`,
`e2e-tests/Makefile` and `e2e-tests/settings.toml`. Declined: the second service takes
its time source and trusted principals as container variables, as the first seller's and
the credits service do, and how those services are configured is not this change's.

Handoff. Nothing yet shows the second storefront deriving or publishing its listing: the
lane's run shows its services healthy, on lane time and held. Its HELLO charge, from the
stub's 12 prompt and 5 completion tokens, is 18600000000000003. A setting of the second
seller's is read as `INFERENCE_SECOND.…`.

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
      Done. Moved: the deal's query with the rates it bounds, HELLO and the first seller's
      charge for it, the purchase, the bought key, the request, the stepped derivation,
      and the reads of a balance, a refusal and the journal, as `KeyReads`. The deal
      module keeps the ledger's read, which it alone makes, on a subclass. Its stages,
      queries, literals and fixtures are unchanged but for the moved names. The helper
      reads no setting, since the Helm render test looks for settings under
      `scenarios/inference/` alone. pytest explains a failed assertion only in a test
      module, so each moved one now states what it saw.
- [x] 3.2 `conftest.py`: the second seller's storefront administrator and its buyer's key
      read, from `inference_second`, each beside the first seller's. Verified with 3.4. (D3)
      Done: `second_inference_storefront_admin` and `second_inference_buyer_keys`, each
      built by the function that builds the first seller's.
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
      Done, as two tests over one module fixture, which steps both storefronts and reads
      each one's listing ids: `test_a_buyer_tells_two_sellers_of_one_model_apart` and
      `test_a_buyer_deals_with_each_of_two_sellers`. A search's result is the listing ids
      the buyer's table prints, of every id either storefront publishes, so the first
      seller's other listing would show. The refusal's body is `{"error":
      "invalid_api_key"}`, with no purchase pointer.
      Each assertion broken once on the running lane, and where it failed: the first
      seller's key presented at its own meter, on the journal, which gained its request; a
      refusal for another reason, on the status and answer, `404` for `401`; the rate
      bound raised to the second's rate, the deal's query without its bounds, and the
      second's search without its quantization, each on the listings found; the second's
      key bought from the first, on the delivered address; HELLO at the second charged the
      first's literal, on its balance; and the first's key charged beside the second's
      request, on the first's balance.
- [x] 3.4 `e2e-tests/Makefile`: `E2E_INFERENCE_MODULE` selects both markers, so the nightly
      run and validation do. Extend `test_inference_deal_stages.py`'s literal-charge check
      to the new module, and `scripts/tests/test_validate_slice.py` with a lane selecting
      both, whose Helm summary lists `e2e_inference_two_sellers` as not run; `HELM_SCENARIOS`
      does not change. Verified by `make test-e2e-unit` and `make test-release-tooling
      TESTS=scripts/tests/test_validate_slice.py`. (D11)
      Done. Static configuration: `test_validate_slice.py`, 155 passed; the scenario is in
      the Helm summary's not-run scenarios, with the reason. Broken once each: the marker
      left out of `E2E_INFERENCE_MODULE` failed the pipeline-marker test; the scenario
      added to `HELM_SCENARIOS` failed the two tests of what Helm runs; a charge read from
      an answer in the helper, and the stub's table imported in the new module, failed the
      literal-charge check; and the module without the storefront hold failed the
      cleanup-order check, its fixture taking the hold too late.
- [x] 3.5 `docs/development/TESTING.md`, "System Integration Tests (End-to-End)", the
      inference lane: the second seller, what the scenario proves, that both storefronts are
      held, and that the Helm release runs one seller and reports the scenario as not run.
      Then the verification point. Unit: `make test-e2e-unit`. System: `make -C e2e-tests
      test-e2e-inference` from a fresh stack, and the two modules once more on the same
      stack, so neither depends on the other having run or not. `change-workflow run
      pre-commit qualify-inference-market`. (D3, D11)
      Done. `docs/development/VALIDATION_RUNBOOK.md`'s rerun of the lane selects both
      scenarios too.
      Unit: `make test-e2e-unit`, 1831 passed and 1 skipped, with the harness's 8
      integration and the stub's 78. Static configuration: `make -C helm test-render`, 313
      checks, none printing `skip:`, the release still owing the settings the first
      seller's deal reads and none of the second's.
      System, on an arm64 host with `DOCKER_DEFAULT_PLATFORM=linux/amd64`: `make -C
      e2e-tests test-e2e-inference` from a fresh stack, 4 passed, the deal's two tests and
      then the two-seller module's; both modules again on that stack, 4 passed; and the
      two-seller module alone on another fresh stack, 2 passed. The first two were
      repeated with the same results on the scenarios as committed, the rerun after the
      last edit to them. In the first run the containers' memory peaks sum to 2.1 GiB,
      against 2.3 in section 2's.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on the
      two commands 1.7 names, for the same causes and with the same counts. Every other
      hook command passed, `make check-packaging` among them, and no lock changed. The
      suites `make test` did not reach were run by themselves: those above, and `make
      test-release-tooling` whole, 1699 passed and 22 skipped.
      End-to-end: `e2e_inference_two_sellers`, which this section adds, and
      `e2e_inference_deal`, both in the inference lane, as above. The Helm release runs
      `e2e_inference_deal` alone; no Helm run was made here.

Fresh-context check: every finding was fixed. The notes named the wrong assertion for one
break and left others unbroken; the deal module's docstrings, the comment above
`HELM_SCENARIOS` and a paragraph of `TESTING.md` still described a lane of one seller.

Handoff. Nothing ranks sellers: a purchase whose query matches both sellers' listings
takes whichever the registry returns first, so a scenario that buys names one seller by a
filter only it meets.

## 4. A key's allowance and standing bind each request at the meter

Delivers three integration tests of the meter against the real authority
(D4, D5); implements `inference`, "A key's allowance and standing bind each request at its
reserve". Touches `domains/inference/meter-service/tests/integration/` alone; a failure
that is a defect of the meter or the authority is fixed here when its fix is small.

- [x] 4.1 `authority.py`, beside `issue` and `balance`: a revocation and a top-up of an
      issued key through the authority's own routes and typed client. Verified with 4.3.
      (D5)
      `revoke`, as the storefront, and `top_up`, an issuance into the existing key under a
      negotiation of its own, as a second purchase is made. `issue` takes the key's
      disposition for it. Beyond the task, `usage_reports` reads the authority's signed
      usage reports for one key, as the operator: 4.3's "by the authority's record". The
      client each helper built is one context manager, `_calling`.
- [x] 4.2 `test_meter_against_authority.py`: N requests at once on a key covering the bounds
      of k, the model server holding its answers. Wait for the k arrivals and the N−k
      answers; assert exactly k bodies at the server and N−k `402 insufficient_credits` with
      the purchase pointer while the k are held; release them, and assert k answers and a
      balance lower by exactly k charges. Nothing waits on a duration, and nothing stays
      held when the test ends. Verified with 4.4. (D4)
      Application integration. Eight requests on 55 credits: a request stating no limit is
      held as 14, so three fit and 13 stay free. The refusals state that balance,
      allowance and bound, and the three charges leave 46.
- [x] 4.3 `test_streams.py`: a key revoked after its stream's first chunk, whose stream
      completes and is charged its reported usage and whose next request is `403
      key_revoked` reaching no server; and a key whose second request is refused `402` while
      a held first one takes most of its allowance, topped up, its second request then
      admitted with the first still held, each settled once by the authority's record.
      Verified with 4.4. (D5)
      Application integration. Revoked: the stream is relayed whole and the authority's
      report states 1203 and 311 tokens, `completed`, 3 debited. Topped up: 17 credits, 14
      held, the second request short until 11 more; it is sent unstreamed, so that its
      settle is seen while the first is still held; two reports, two request ids, 3
      debited each, 22 left.
- [x] 4.4 Verification point. Application integration: `make -C domains
      test-inference-meter`, and the three tests repeated twenty times in one session with
      no failure. `change-workflow run pre-commit qualify-inference-market`. D6's cited
      tests pass unchanged in the same runs, the meter's here and the authority's with `make
      -C domains/api/authority test`; record them by name. (D4, D5, D6)
      Application integration, the meter and the authority in one process: `make -C
      domains test-inference-meter`, 105 passed; the three tests repeated twenty times in
      one session through that target, 60 passed. `make -C domains/api/authority test`,
      381 passed, unchanged. No source of the meter or the authority changed.
      D6's cited tests passed unchanged. Meter:
      `test_a_model_server_reporting_no_usage_settles_unmeasured_and_releases_the_hold`,
      `test_a_stream_reporting_no_usage_settles_unmeasured`. Authority:
      `test_a_hold_is_never_settled`, `test_a_settle_arrives_after_its_hold_lapsed`,
      `test_a_settle_is_repeated`, and, in `test_keys_service.py`,
      `test_issue_is_idempotent_on_negotiation_id`,
      `test_concurrent_exact_retry_commits_one_grant` and
      `test_expired_hold_replaced_and_replay_does_not_commit_twice`.
      Each broken once, in the authority's or the meter's code. Usage holds counting
      nothing: 4.2 fails at its bounded wait for five refusals, and the top-up test at its
      first refusal. The refusal's storefront address left out: 4.2 fails at the pointer.
      A revoked key admitted: the revocation test fails at `key_revoked`. A revoked key's
      settle refused: it fails for want of a report. A top-up adding nothing: the second
      request is 402 where 200 is expected. A stream settled unmeasured: both stream tests
      fail on the record. One request id for every request: all three fail.
      A failure raised while either stream is held fails its test and leaves nothing held.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on the
      two commands 1.7 names, for the same causes and with the same counts. Every other hook
      command passed, and no lock changed. `make test` ran no suite after it; the two suites
      above are those covering this section's files and the code they exercise.
      End-to-end: none exercises these cases, and none is owed; each needs one service and
      the authority it asks, which run in process (D1).

`make test` in a project reinstalls its internal wheels first, so a break made in an
installed dependency before the run is undone by it; these were made from a pytest plugin
loaded with `PYTEST_ADDOPTS`, which edits the installed copy after the reinstall and
restores it.

A request that ought to be refused is sent with the model server answering at once, and
bounded, and the held stream is released in a `finally`. Left on the stepped stream, a
wrongly admitted request hung the test instead of failing it; and the meter's shutdown waits
for a stream in progress, so a failure while one is held hangs unless the test releases it.
Earlier tests in `test_streams.py` release without a `finally` and are unchanged.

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
      `PreparedProfiles` is what a case gives a hook: the profile store, the run-log
      directory, and the environment naming both and a home directory of the case's own.
      `PluginRun` is what a hook returns and `ProfileConformanceCase` the two hooks.
      `arkhai-core-buyer` is 0.13.0.
      What the code adds to D9's form. `PluginRun` carries the exit code, so that a
      refusal is proved and not only silence; a request unsigned or wrongly signed counts
      among those sent, so that a refusal sends nothing at all; a run log that continues a
      resumed run must name the recorded profile too, which the VM and API-credit commands
      write and the other two do not; and what a run showed must not be empty. The
      credential is sought in everything the case's buyer holds but its credential files,
      its configuration directory and bare metal's purchase evidence included; as itself,
      a Python literal, hex and both base64 alphabets, through a terminal's wrapping and
      JSON's escaping; after a fresh run, a resumed run, and a resume refused because the
      credential file holds another key. The keys are derived, so that the canary itself
      is in no wheel.
      Beyond the task, the package ships `core_buyer/fixtures/loopback_market.py`: one
      registry and one storefront on loopback HTTP, recording each request and then
      admitting it on the checks of the shared admission core, and `run_command`, which
      runs a plugin's command whole and returns a `PluginRun`. The VM and family commands
      have no factories to replace, so a suite drives them through their real clients, and
      four suites would otherwise each hold this double. Its docstring states what of that
      admission it does not stand in for.
- [x] 5.2 `core/buyer/tests/unit/test_profile_conformance.py`: the functions pass on an
      adapter that behaves, and each one fails, naming its case, on an adapter wrong in that
      one way. Verified by `make -C core/buyer test`. (D9)
      Unit: `core/buyer/tests/unit/test_profile_conformance.py`. The five functions pass
      on a buyer that behaves; seventeen buyers each wrong in one way fail the case meant
      for them, the message naming the case and the reason checked. Wrong signer: the
      first profile it ever resolved; the selected profile on a resume; whomever the
      recorded profile holds now; itself with no profile. Wrong record: another principal,
      or a resume recorded as the selected profile. Wrong refusal: a request sent first,
      exit 0, or nothing shown. Credential: printed, in hex, and in hex a table wrapped;
      in its run log, as text and as a Python literal; beside its run logs; in its
      configuration directory; or in its refusal.
      Integration, the double served over HTTP:
      `core/buyer/tests/integration/test_loopback_market.py`. Its checks of the operation,
      the audience, the instant and the role, its counter, its record of an unverified
      request and what `run_command` reports were each broken once, each failing its own
      test. `make -C core/buyer test`: 403 passed.
- [x] 5.3 Run the matrix through each plugin's own commands:
      `domains/vms/buyer/tests/test_profile_conformance.py`,
      `domains/apicredits/buyer/tests/test_profile_conformance.py` and
      `domains/inference/buyer/tests/test_profile_conformance.py`. Each suite's test
      dependencies require the version of `arkhai-core-buyer` 5.1 gives; no plugin's
      runtime bound moves. Verified by `make -C domains test-vms-buyer test-inference-buyer`
      and `make -C domains/apicredits/buyer test`. (D9)
      Application integration, the plugin's command application in process and its real
      clients over HTTP to the loopback market: `make -C domains test-vms-buyer
      test-inference-buyer`, 355 passed, and 34 passed with 1 expected failure; `make -C
      domains/apicredits/buyer test`, 81 passed. Every suite runs the five cases over its
      plugin's `negotiate` and `negotiate --from`, with a real configuration file and
      nothing inside the plugin replaced. The VM and API-credit suites negotiate an
      `arkhai.payments.v1` option, inference's an Alkahest one, the only mechanism it
      composes. The test dependencies require `arkhai-core-buyer>=0.13.0`; no runtime
      bound moved.
      Each suite also requires that a resumed run's last request is its seller's next
      round, since the cases would accept a registry read alone. Inference's does not
      reach it: `negotiate --from` refuses every open Alkahest run of the API-credit and
      inference plugins, which records no settlement selection, after reading the run's
      publisher. So inference's recovery case covers that signed registry read and no
      request to the seller, the resumed run its credential case reads is a refusal, and
      the suite holds the rest as a strict expected failure. The defect is in the family's
      buying library and predates this change, and repairing it needs a decision on what a
      run records of the stage that opened it, so it is an unowned row in
      `openspec/changes/README.md`, under the goal 5.4 names.
      Each suite broken twice, in the plugin's code or the family library it installs.
      Resolving the selected profile on a resume fails the recovery case, the run log
      refusing the other profile before a request is sent. Printing the signing key fails
      the credential case.
- [x] 5.4 `domains/bare_metal/buyer/tests/test_profile_conformance.py`: an adapter over the
      plugin's commands with `fresh_identity` and `recovery_identity` left in place, and its
      other factories replaced at their own module. A defect it finds is fixed here only
      when trivial; otherwise it becomes an unowned row in `openspec/changes/README.md`,
      "Roadmap goal — Sell metered inference as its own market domain", and the suite marks
      the case an expected failure naming the defect, strict, so it fails once repaired.
      Verified by `make -C domains/bare_metal/buyer test`. (D9)
      Application integration, as 5.3: `make -C domains/bare_metal/buyer test`, 94 passed.
      `buy` and `access` run whole, `fresh_identity` and `recovery_identity` left in
      place. Only `payment_approval` is replaced: `registry_client` reads the loopback
      registry, so it stays real as well. The storefront answers as
      `test_run_log_recovery.py`'s seller does, imported from there; that module's
      configuration helper takes the registry's address and authority for it.
      The matrix finds no defect in the bare-metal buyer, so no case is an expected
      failure. Broken twice as in 5.3, at its own two factories, with the same two
      failures.
- [x] 5.5 Verification point. `make lock`, every lock naming `arkhai-core-buyer` following
      it, the `market` binary's included; 5.2 to 5.4's suites again from the relocked
      environments; `make check-packaging`. `change-workflow run pre-commit
      qualify-inference-market`. (D9, D13)
      `make lock`: fifteen locks name `arkhai-core-buyer` 0.13.0, the `market` binary's
      among them, and the diff holds that version and the four plugins' test requirement
      alone. From the relocked environments 5.2 to 5.4's suites give the counts above. The
      other suites whose locks moved pass as well: the family's buying libraries 102, 36
      and 10; the buyer lifecycle kit 65; the API-credit storefront 313, the inference
      storefront 150, the bare-metal storefront 788, the VM storefront 1170 with 1 skipped
      and 747; `make test-e2e-unit` 1831 with 1 skipped, 8 and 78.
      Static configuration: `make check-packaging` passes. Its first run refused the
      loopback market for reading the wall clock, and it now reads the process time
      source. Written with the section, at the destinations the proposal now names for D9:
      `docs/guidance/repository/test-placement.md`, "Integration tests", and the plugins'
      bullet in `marketplace-identity`'s `testing.md`.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on the
      two commands 1.7 names, for the same causes and with the same counts. Every other
      hook command passed, and the relock changed nothing further. `make test` ran no
      suite after it, so the suites covering this section were run by themselves, as
      above.
      End-to-end: none runs the matrix, and none is owed; every lane's buyer signs as a
      selected profile, which is the matrix's first case alone.

A buyer command with no factories is driven through
`core_buyer.fixtures.loopback_market`. `LoopbackMarket` takes the storefront's answers as
a function of method, path and body; `countering_storefront` leaves a run open for a
resume; `requests` holds the last command's requests alone. When the inference defect is
repaired its expected failure fails as strict, and the marker is what to remove.

`make -C <plugin> test` installs the wheel in `.dist`, and does not build it: after an
edit in `core/buyer/src`, run `make dist-arkhai-core-buyer` first, or the suite runs the
previous build of the same version.

Round triage, review 13 F2 and F3. `assert_recovery_signs_as_retained` is a sixth shared
case: the run's profile is rotated, with an overlap, before the resume, which must sign as
the predecessor. Both recovery cases now also require that a request of the resume reached
its seller, which `PluginRun.reached_seller` says and `run_command` reads from the loopback
market. That replaces the assertion each suite added by hand, so a new plugin cannot omit
it; what it no longer pins is which of the storefront's routes the resume asked. It is
checked last, and inference's suite holds both recovery cases as strict expected failures
matched to that check's message, so a resume signed as anyone else still fails there. The
match needs `pytest.RaisesExc`, so that suite's lower bound on pytest is 8.4.0, and its lock
follows.
Unit: `core/buyer/tests/unit/test_profile_conformance.py`, with a buyer that refuses a
retained principal, one that signs as whomever the profile holds now, one that records its
resume as the selected profile, and one refused before its seller, each failing its case.
Integration: `test_loopback_market.py`, commands that asked the registry alone, by each kind
of path a buyer reads there, and one that went on to the storefront. `make -C core/buyer
test`, 412 passed. Application integration:
VM 355 passed; API credits 81 passed; bare metal 94 passed; inference 33 passed and 2
expected failures. Broken twice through each plugin, with core's recovery resolver refusing
a retained principal, and with it resolving the profile's current one: each time the new
case failed in all four suites, inference's as a failure and not an expected one, and no
other case did.
The fresh-context check of the round's fixes found two places, both fixed: the loopback
market took any path outside `/listings/` for the storefront's, so a resume that read its
publisher at the registry and was then refused would have passed, and now takes `/api/v1/`
alone for it; and `resume`'s comment asked only for an authenticated request. It was not run
again: the suites above were, and cover both.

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
      Static configuration: 73 passed, under `COMPOSE_REQUIRED=1`. Running the pinned image
      changed the profile past the two pins. `v0.35.0` refused to start in it twice: its
      processes share 160 MiB, and a container has 64 MiB of shared memory by default, so the
      profile states `shm_size: 1gb`; and it refuses to reserve more key-value cache than is
      free, which 4 GiB was on this host's 7.75 GiB Docker machine, so the profile reserves
      1 GiB, 45 whole contexts of the model. `VLLM_TARGET_DEVICE`, which the server runs
      without, is gone. The command gained `--revision`, and `VLLM_MODEL_REVISION` sets it:
      a run with a `VLLM_MODEL` of its own now states that model's revision too.
- [x] 6.2 The harness, `domains/inference/meter-service/tests/vllm/`, in the form of
      `tools/frp-grant-admission/tests/frp/`: it reads the image, environment and command
      from the rendered Compose configuration, with the variables that could name another
      build unset; runs the container on a loopback port; removes it whatever happens; and
      prints the image and revision it ran. `VLLM_GATE=1` turns a skip, an empty collection,
      or Docker, the image or the model missing into a failure naming it. Without it every
      test there skips, naming the target. Verified by `make -C domains test-inference-meter`
      (skipped, named) and the gate run with Docker out of reach (failed, named). (D7)
      Done, in `server.py` and `conftest.py`. The harness also carries the profile's shared
      memory (6.1), and refuses a service stating anything it does not give the container, so
      the container cannot drift from the stack's. `make -C domains test-inference-meter`:
      105 passed, 4 skipped, each naming `make test-inference-meter-vllm`. The gate was broken
      each way and failed each time, naming the cause: Docker's daemon out of reach, no
      `docker` on the path, a digest no registry holds, a revision the model does not have,
      and an empty collection. No container was left after any of them.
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
      times, not once as planned: with one token a choice the last cumulative count equals a
      count of that chunk alone, so the first run passed without telling the two apart. D7
      also has a stream read whole settle `completed`, and once its client has left it
      settles `cancelled`, so the test requires each choice to have stopped short of its
      limit as well. Both are corrected in D7 and the delta's requirement, which is the
      stricter for it. The key is issued at
      one base unit a prompt token, a thousand a completion token and one a request, so a
      charge shows both counts; `tests/market.py`'s price rounds them away.
      Broken three ways in the installed event reader, each failing both cut streams:
      each chunk's usage summed (18,004 charged for 9,004), a prompt counted for each choice
      (12,010 for 12,004), and the last choice alone read (3,004 for 9,004).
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
      Done; the check passes, and `make check-guidance`. The quickstart's command was run at
      `v0.35.0` on the CPU build, with a smaller model: it serves, its health check answers,
      and it reports cached prompt tokens. The GPU image, whose tag and entry point were read
      from its registry, was not run. What the test shows is in a new
      `openspec/specs/inference/testing.md`, where one capability's tests belong, and
      `TESTING.md` says where it runs and links it. `test-placement.md`, "Test file layout",
      says where external-process tests sit, which it did not.
- [x] 6.6 Verification point. External-process integration: 6.4's recorded pass.
      Application integration: `make -C domains test-inference-meter`. Static configuration:
      6.1's. `change-workflow run pre-commit qualify-inference-market`. (D7, D11)
      End-to-end: none runs vLLM, and none is owed (D7, D11); `e2e_inference_deal` and
      `e2e_inference_two_sellers` rest on the stub's forms this section verifies.
      External-process integration: 6.4's pass. Application integration: `make -C domains
      test-inference-meter`, 105 passed, 4 skipped. Static configuration: 6.1's 73, and the
      scripts' whole suite, 1699 passed and 22 skipped, since several of its tests render the
      profile's file.
      Pre-commit: `change-workflow run pre-commit qualify-inference-market` exits 1 on the
      two commands 1.7 names, for the same causes and with the same counts. Every other hook
      command passed, and the relock changed nothing. `make test` ran no suite after it, so
      the suites above were run by themselves.
      Fresh-context check: nine places and three notes, all fixed. Among them, the lane's
      Compose tests read the caller's `VLLM_` variables; what the test shows was in
      `TESTING.md` rather than beside the capability; and the delta still had the client
      leave at the first chunk. It was not run again: what followed it was documents, a
      docstring, one variable filter and a pytest option.

The `tests/integration/` helpers changed for the live test: `meter()` takes any upstream
transport, `issue()` the terms the key pins, and `Exchange` and `bounded()` the longest
wait. The live run takes about 80 seconds, 70 of them vLLM's start and the model's
download. An image holding the model would shorten it, and would no longer be the stack's.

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
      configuration) renders the market's two files and passes; against `fc5c37f6d` it fails
      on the stub's environment, which names no token file.
- [x] 7.2 The buyer: `dev-env/inference-seller/buyer.config.toml`, pinning the development
      registry and the chain's address book, with a development account's wallet; and a step
      of the script that runs an amd64 container of its own on the market's network,
      installs `arkhai-core-buyer` with `arkhai-inference-buyer` there from the wheelhouse as
      a buyer does, and imports its profile from `dev-env/identities/buyer.eip191`. The
      container is removed with the tool's. Verified with 7.4. (D8)
      Done. The step, "install the buyer", sits beside the tool's. It creates the profile
      with `market profile create`, which imports a key by reference; `market profile
      import` takes a legacy `[Identity]` file, which the account has none of. `market` reads
      only a credential file its user alone may, so the container copies the mounted one for
      itself. `scripts/tests/test_committed_stack_values.py` (static configuration, outside
      the plan) holds the configuration's registry pin and chain to `seller.toml`'s, its
      address book to the mount, and its wallet to the account it signs as.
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
      Done, as three steps: "buy a key and call the model", "stop the stack while it serves
      a request", "start the stack again and read the stream's charge". The stub is
      programmed from its own container, which holds the token, and the key is read and used
      inside the buyer's, so neither is in a command the run states. A purchase that fails
      after the key is delivered does print it, with the rest of what `market` said; the
      stack it belongs to is then removed.
- [x] 7.4 `scripts/tests/test_inference_seller_stack.py`, over its `Docker` and `Clock`
      doubles: the stream is released only after the meter's recorded signal; a stream cut
      short, a balance that did not fall by the literal, and a meter whose signal is never
      recorded each fail naming their step; the buyer's container is removed however the run
      ends. Verified by `make test-release-tooling
      TESTS=scripts/tests/test_inference_seller_stack.py`. (D8)
      Done: unit for `require_whole`, and integration of the script's steps over the doubles
      for the rest, passing. The double's stream refuses to be read past its first chunk
      before its rule is deleted, and the double notes when the script reads the meter's
      signal, so the order is of what was read and not only of what was started. One test
      runs a real silent process, to show the bound on the signal ends one.
- [x] 7.5 `docs/development/TESTING.md`, "Smoke Tests (Deployment Validation)": what the run
      proves of a sale and of the stop, in place of what it did not show;
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent Local
      Tests": its entry; `docs/guidance/repository/compose-stacks.md`, "A stack's
      configuration lives in committed files": the buyer's configuration among the committed
      inputs; `dev-env/identities/README.md`: where the account is used. Verified by `make
      check-doc-citations CHANGE=qualify-inference-market` and `make check-guidance`. (D8,
      D12)
      Done; both checks pass. `docs/development/DEPLOYMENT_AND_CONFIG.md`, which the plan did
      not name, lists what the overlay binds and the committed inputs, and has both. The
      evidence of `openspec/specs/deployment-state/spec.md` still has the second stop made
      "with the meter idle"; no delta carries that line, so 9.12 corrects it.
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
      08:53:14.288 (UTC). After it only documents, these notes, and the script's docstrings and one comment
      changed. Over the section's three test files `make test-release-tooling` gave 114
      passed, and over the whole scripts suite 1719 passed and 22 skipped, each for a tool or
      version this host lacks. `change-workflow run pre-commit` failed on the two commands
      1.7 names, and on nothing else: the skills check, and `make validate-local` at
      `test-bare-metal-iac`, after which `make test` runs no suite.
      End-to-end: none runs a generated stack, and none is owed (D8); its run is this
      section's.

A fresh-context check reported six places: the two claims corrected in 7.3 and 7.6, the
specification's evidence edited before closeout (moved to 9.12), a stale list of the
committed inputs in `dev-env/identities/README.md`, a docstring that had the clock bound
every wait, and two wrapped lines. All are fixed. It was not run again, the fixes being to
documents, comments and notes.

Notes for the next session:

- An earlier run of this section's passed too, with the same charges. The three before it
  failed at the purchase, naming their step, removing everything and keeping the logs: the
  buyer's configuration pinned the registry under `principals`, then named its tables
  `[Wallet]` and `[Chains]`, and the script compared a balance, a decimal string in
  `keys --json`, with a number.
- `market` takes a registry's signers as `identities`, and reads `[wallet]` and
  `[chains.<name>]` in lower case alone, where its own template writes them capitalized.
  The development stacks' three one-shot buyers have a configuration nothing reads. Both
  are unowned rows in `openspec/changes/README.md`.
- The stream is not held against the meter's own limits: the release follows the signal
  by well under a second.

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
      Done. Both clients offer verify, consume and batch consume (`TokensApi`, and the Rust
      client's trait), and both gates authorize a request and flush batched charges; neither
      offers a reserve or a settle of a metered request. The row says so and stands.
- [x] 8.2 The same document says which inference evidence each kind of run gives: the nightly
      run and validation both scenarios, the Helm release the one-seller deal, and the two
      targets by hand. Verified against `e2e-tests/Makefile`, `.github/workflows/e2e.yml`
      and `HELM_SCENARIOS`. (D11)
      Done, as a table in the inference lane's entry. `E2E_INFERENCE_MODULE` selects both
      scenarios and the workflow runs the lane's target without overriding it;
      `HELM_SCENARIOS` holds `e2e_inference_deal` alone of the two.
- [x] 8.3 Confirm that each target's recorded pass still stands: a commit after it that
      changed what the target exercises is followed by another run, recorded beside the
      first. Verified by `git diff --stat` from each recorded commit, in the notes. (D11)
      Both stand, and neither was run again. Each ran on its section's tree before the
      commit, and what its section changed after the run is in its notes (6.4, 6.6 and 7.6):
      documents, docstrings, a comment, a variable filter in a Compose test and a pytest
      option of `make test`, none of which either target exercises. 6.4's pass is recorded
      with section 6, `fc5c37f6d`: since that, `git diff --stat fc5c37f6d -- domains kit core e2e-tests compose.inference.yml
      compose.dev.yml` is empty, and what else changed is the generated stack's script,
      overlay, inputs and tests, and documents. 7.6's is recorded with section 7, `4fcb8bc32`:
      since that, only `docs/development/TESTING.md` and this file changed.
- [x] 8.4 Verification point. `make check-doc-citations CHANGE=qualify-inference-market`,
      `make check-guidance`, and `change-workflow run pre-commit qualify-inference-market`.
      (D10, D11, D12)
      Done: the first two pass. Pre-commit ran no relock and no suite, the section changing
      inert paths only, and failed on the skills check 1.7 names and on nothing else.
      A fresh-context check reported six places. Five are corrected: the table's claim to be
      the whole evidence, a repeated sentence, and the notes of 8.1, 8.3 and this task. The
      sixth, that the table belongs in `openspec/specs/inference/testing.md`, is declined:
      it says which run executes which scenario and target, which is `TESTING.md`'s, and
      the design and the plan put it there. It was not run again.
      End-to-end: none is owed; the section changes documents alone.

Round triage, review 13 F1: the generated stack's target stays run by hand, and D8 and D11
now say why for themselves rather than by D7's reasons, which are vLLM's alone. The absent
scheduled run is an unowned row in `openspec/changes/README.md`, taken up when a release
first carries the tool.

Both targets' passes on `78290c0fb` (sections 6 and 7) stand for D11 after the round's fixes.
Neither target exercises what those change: the buyer core package's conformance cases and
loopback market, tests, the model stub's chart, and documents.

The round triage's fixes, checked together beyond the suites their sections name: `make
lock` moved no lock but the inference buyer's (section 5). `change-workflow run pre-commit
qualify-inference-market` ends `failed, exit 1`, on the two commands 1.7 names and nothing
else: the skills check, and `make validate-local` at `test-bare-metal-iac`, after which `make
test` runs no suite. Run by themselves, `make check-packaging`, `make check-repository` and
`make test-release-tooling`, 1719 passed and 22 skipped, pass. End-to-end: no scenario
exercises what the fixes change but the stub's chart, which the Helm release renders; its
render is unchanged, since the release does not state the retired setting.

Pre-closeout triage, review 20, both findings' edits to documents alone:

- F1: the `test-compatibility` companion described one inference seller in two places, its
  account of the lanes' holds and its "Current limits". Both now cover the two sellers; the
  proposal's documentation impact and 9.9 name the companion.
- F2: the delta's "Buyer profile compatibility is deterministic across domains" now states
  what the shared recovery cases check, that a resumed run reaches its seller, and that the
  inference plugin's does not. The API-credits plugin refuses an open Alkahest run too, but
  its suite resumes an `arkhai.payments.v1` run and passes; the defect's row in
  `openspec/changes/README.md` covers both.

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts),
in that guidance's order. Closeout changes documentation only; a part needing a code edit
returns the change to implementation.

- [ ] 9.1 **Comment hygiene.** `change-workflow check change-names
      qualify-inference-market`, `change-workflow check task-references
      qualify-inference-market`, and `make check-comment-hygiene`.
- [ ] 9.2 **Import placement.** Every import sections 1–8 and their review rounds added is
      module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      qualify-inference-market` gives as `base`.
- [ ] 9.3 **Documentation compliance.** Re-check D1–D14 against the placement rules and the
      destinations 9.9 names; the deltas and the documents sections 1–8 wrote state current
      behaviour and no decision history. Bring the proposal's "Status" up to date.
- [ ] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their review
      rounds to what a later reader needs, keeping each target's recorded run whole.
- [ ] 9.5 **Roadmap currency.** `docs/development/ROADMAP.md`, "Goal 10 — Sell metered
      inference as its own market domain": remove this change's gap row and absorb the
      result into the current state — two sellers of one model told apart and kept apart,
      concurrent requests without overdraft, the meter read against a running vLLM, a sale
      and a charge through the stop of a generated stack. A proof withdrawn under D11 keeps
      its gap there, and the goal is then not recorded as complete. Say what is still
      unproven: the tool's install from PyPI, published images, and a Linux host. Name the
      update in the design-promotion record.
- [ ] 9.6 **Campaign index currency.** This change's row in `openspec/changes/README.md`,
      status `in closeout`, its notes current, and the dependency graph. The row of
      `add-persistent-buyer-profiles` says where the profile matrix is; that of
      `hold-the-api-credit-lane-timers` still says its delta carries both inference
      storefronts' holds; the non-Python gates' row stands. `make check-change-index`. Name
      the update in the design-promotion record.
- [ ] 9.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=qualify-inference-market`; `make check-agent-skills` only if the change touched
      `.agents/`, `.claude/` or `.codex/`.
- [ ] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run, its
      result, and `e2e_inference_deal` and `e2e_inference_two_sellers` in the inference
      lane; its Helm attempt, with `e2e_inference_deal` passed and
      `e2e_inference_two_sellers` not run; and 6.4's and 7.6's recorded passes, each with
      its commit and what has since changed in what it exercises. Record the TypeScript and
      Rust gates as not run against the metered trace, naming the index row (D10).
- [ ] 9.9 **Promotion.** Confirm the documents sections 1–8 wrote, at the destinations the
      proposal's "Knowledge to promote" names; the deltas to
      `openspec/specs/test-compatibility/spec.md` and `openspec/specs/inference/spec.md` are
      merged by 9.12. Confirm that `openspec/specs/test-compatibility/architecture.md`,
      "Lane time and the doubles' controls" and "Current limits", describes both inference
      sellers, as the requirements it links do. No capability or companion is new, so
      `openspec/specs/README.md` needs no row, and neither capability has an `index.md`. Complete a "Design promotion record"
      in `design.md` with each of D1–D14 and its location, D1, D6 and D12 to D14 having
      none. `make check-spec-index CHANGE=qualify-inference-market` and `make
      check-capability-index`.
- [ ] 9.10 **Guidance placement.** `make check-guidance`. The guidance this change writes is
      `deterministic-tests.md`'s inference-lane holds, `compose-stacks.md`'s committed
      inputs and `chart-render-tests.md`'s account of the release's inference checks; confirm
      each is this repository's and spans its systems.
- [ ] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=qualify-inference-market`, then `change-workflow openspec validate
      qualify-inference-market --strict`.
- [ ] 9.12 **Archival.** `change-workflow openspec archive qualify-inference-market -y`,
      merging both deltas; then read each merged specification against the lane, the tests
      and the targets as shipped, correct text that says less than they do, and bring its
      "Evidence" section up to date where it has one. Correct also the evidence of
      `openspec/specs/deployment-state/spec.md` on a generated seller stack, whose second
      stop is no longer made with the meter idle (7.5).
