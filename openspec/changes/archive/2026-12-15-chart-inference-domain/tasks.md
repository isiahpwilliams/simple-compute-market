# Tasks

The design's decisions are `design.md`'s D1–D15; the requirements are the delta in
`specs/deployment-state/spec.md`. Four decisions need no implementation task: D1 adds
no service or chart, so its task is its promotion (8.4); D13 owes no compatibility path,
its chart versions being stated where the charts land (2.1, 2.5, 5.1); D14 names the
documents sections 8 and 9 write; and D15 orders these sections. The delta's modified
"Service-owned migration history", for the inference storefront and service, is
implemented by the aliases' migrate commands (section 3).

## 1. A stopped meter finishes and settles

Delivers D11's shutdown test, the service half of D7; implements "The inference meter
deploys as a stateless service", scenarios "A meter is replaced while it serves a
stream" and "The meter is drained before its authority restarts" (its stream and
settle).

Touches `domains/inference/meter-service/tests/integration/`: a new
`test_shutdown.py`, and `meter.py` or `authority.py` beside it where the test needs a
helper. No file under `domains/inference/meter-service/src/` changes.

- [x] 1.1 Write
      `domains/inference/meter-service/tests/integration/test_shutdown.py`: run the
      meter under `uvicorn`, as its image's command does, against the suite's
      in-process authority and a model server the test holds mid-stream; stop the
      server as `SIGTERM` does while the stream is in flight; then release the rest
      of the stream. Assert that the client receives every remaining event, that the
      server has not stopped before the authority has the settle, that it then stops,
      and that the key's balance shows the charge (D7, D11). The test waits on events
      it controls, never on a duration (`test-determinism.md`). Break it once while
      writing it, by stopping the server without waiting for its requests, and
      confirm it fails.
      Done. The stop is a real `SIGTERM` to `uvicorn` in the test's own process; the
      settle is held on its way to the authority until `uvicorn` asks the meter to shut
      down, and is found recorded once the server has stopped. It fails against a server
      forced to exit without waiting for its requests, and against a meter closing
      without waiting for its work and its gates. `Meter.idle` alone covers a stop while
      the meter reads a departed client's stream to its end, which the file's second
      test stops it in (review 12, F1).
- [x] 1.2 Verify: the meter's unit and integration suites (`make -C
      domains/inference/meter-service test`, after `make dist`), 1.1 being this
      section's application-integration case; then `change-workflow run pre-commit
      chart-inference-domain`.
      End-to-end: none covers a stop during a stream, and none is owed (D11 rejects
      deleting the pod in Helm validation). `e2e_inference_deal` in the pipeline's
      inference lane runs the same, unchanged, service.
      Done. The meter's suite passed, 1.1's test in it. On the macOS host, here and at
      every later section that changes code, `change-workflow run pre-commit` fails for
      two reasons outside the change. `make validate-local` stops at
      `domains/bare_metal/provisioning/iac`, which needs Linux, as
      `domains/vms/provisioning/iac` and the end-to-end suite's unit tests do; `make -k
      test`, run whole in sections 1, 5, 6 and 7, passed every other suite. And the
      skills check, which runs for documents too, reports no
      link to the `engineering-guidance-intake` skill under `.codex/skills/`, an unowned
      row of the change index that predates the change.

## 2. The meter's chart

Delivers D4's chart, D5's route map, D6's probes, D7's drain, grace period and replica
count, D8's Service, D11's render and loader checks for the meter, and D13's versions;
implements "The inference meter deploys as a stateless service", and, of "A deployment
does not wait on a service's dependencies", scenarios "The inference meter chart
renders" and "The inference meter starts before its authority" (its probes).

Touches `helm/charts/inference-meter/` (`Chart.yaml`, `values.yaml`,
`values.schema.json`, `templates/`, `tests/test_render.py`), `helm/Chart.yaml`,
`helm/values.yaml`, `helm/scripts/test-render.sh`, the root `Makefile`
(`init-inference-meter`, `init`), `scripts/validate_slice.py` (`LOADER_ENVIRONMENTS`),
`scripts/tests/test_init_targets.py`, `scripts/tests/test_validate_slice.py`.

- [x] 2.1 Write the chart, version `0.1.0` (D4, D6, D7, D8): a Deployment with the
      default rolling update, `replicaCount` 1 by default and 0 accepted,
      `enableServiceLinks: false`, no init container and no volume claim, running the
      image's `uvicorn` command on `port` 8090; `tcpSocket` startup and liveness
      probes and a readiness probe on `/health`; a `preStop` wait of `drainSeconds`,
      10 by default, and `terminationGracePeriodSeconds`, 660 by default; a ClusterIP
      Service and no Ingress; a ConfigMap holding `config`, its `null` keys removed,
      as a profile file in JSON syntax mounted at `CONFIG_DIRECTORY`, with
      `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` the pod's whole environment; and a
      checksum annotation over that ConfigMap. Mount the credential from
      `identity.credentialSecret` and write `authority.identity_credential_file`
      into the `authority` section under whatever spelling `config` gives it, as the
      family charts' helpers fold keys
      (`helm/charts/api-family-storefront/templates/_helpers.tpl`).
      Done. One projected volume holds every credential (`design.md`, "What
      implementation settled"). The schema types `authority`, where `config` states it,
      as a mapping or `null`, since the chart writes into it; the rest of `config` stays
      untyped.
- [x] 2.2 Render `routes`, a map from each route's identity to the rest of its entry,
      as the profile's `routes` list (D5): each entry carries its key as `route_id`,
      every other key passes through, and an entry set to `null` is left out. Where
      an entry names `credentialSecret`, mount that Secret key under
      `/run/secrets/arkhai/inference-meter/upstream/`, the file named by a hash of the
      route's identity, and set `upstream_credential_file` to it; where it names
      none, render neither.
      Done. The hash is SHA-256, in hex. Routes render in the order of their identities.
- [x] 2.3 Refuse, each naming the value (D4, D5): by the values schema, in any
      spelling, `routes`, `authority.identity_credential_file` and
      `time.control_token` under `config`, and `route_id` and
      `upstream_credential_file` in a route; a `config` stating its authority section
      in two spellings; an enabled meter with no credential Secret, or with no route
      once `null` entries are removed; and a route's `credentialSecret` whose `name`
      or `key` is missing or empty, naming the route. The schema types the chart's own
      values and otherwise leaves `config` and a route's entry untyped.
      Done. The template refuses a route's incomplete `credentialSecret`, so the message
      names the route and the missing field; the schema refuses any other key in it. The
      two nested settings are refused as one joined key too (`design.md`, "What
      implementation settled").
- [x] 2.4 Write the Helm test pod (D4), labelled through the chart's own `testLabels`
      helper with no `app.kubernetes.io/name` (`helm-charts.md`, "Helm test pods
      carry no workload selector label"): it reads the Service's `/health`, and,
      where `tests.servedModels` names models, reads `/v1/models` and fails naming
      each one not listed.
      Done. It runs in the meter's own image, whose Python reads the listing.
- [x] 2.5 Add `inference-meter` to `helm/Chart.yaml`'s dependencies at its own
      version with an `enabled` condition, off in `helm/values.yaml` with its image
      `arkhai:inference-meter` and comments saying what each value is, and raise the
      umbrella to `0.10.0` (D4, D13; `package-versions.md`, "A version changes when
      its contents change"). It lands with the chart, since the umbrella renders
      every chart under `helm/charts/`.
      Done. The umbrella names no default credential Secret for the meter, so a release
      naming none is refused.
- [x] 2.6 Write `helm/charts/inference-meter/tests/test_render.py` (standard library
      only, values passed as JSON, as `chart-render-tests.md`, "Writing one here",
      requires), called from `helm/scripts/test-render.sh` (D11): no init container,
      volume claim or Ingress; the probes, the drain and the environment; a replica
      count of 0 rendered as 0; the default grace period above the hold
      `domains/inference/service/src/inference_service/settings.toml` states by more
      than the default drain; the signing credential's path with its mount; a route
      with a credential, and one without, each path and mount both present or both
      absent; an overlay changing one route and one removing a route, the others as
      before; the `Authority` spelling rendering one section; every refusal of 2.3,
      each key in another spelling too; a changed route changing the checksum; hex
      identifiers kept strings; and the defaults rendering nothing of the chart. Run
      the Helm test pod's rendered check against a local HTTP server answering as the
      meter does: it passes with every named model listed and fails naming one that is
      not (scenario "A meter's route is not registered"). Break the credential mount
      and a route's mount once each while writing the test and confirm it fails.
      Done: 24 static configuration tests, the Helm test pod's running the rendered
      script against a stand-in for the meter on a loopback port. Broken six ways, each
      failing a test.
- [x] 2.7 Load the rendered profile with the meter's own loader,
      `inference_meter_service.config`, through the interpreter
      `INFERENCE_METER_PYTHON` names, and read back the routes the values stated and
      the credential paths (D11; scenario "The meter's rendered configuration is
      loaded"); without the interpreter the check reports a skip.
      `test-render.sh` sets the variable from `domains/inference/meter-service/.venv`;
      the root `Makefile` gains `init-inference-meter`, which `init` runs and the
      comment above `init` names; `LOADER_ENVIRONMENTS` gains the meter; and
      `test_init_targets.py` and `test_validate_slice.py` cover both.
      Done, for the profile with its authority section in lower case and as `Authority`.
      The loader reads no credential file, so the check shows the paths are read, not
      that the files are there.
- [x] 2.8 Verify: `make init-inference-meter`, then `make -C helm test-render` running
      the meter's render and loader checks with none of them skipped (static
      configuration tests); `make test-release-tooling
      TESTS="scripts/tests/test_init_targets.py scripts/tests/test_validate_slice.py"`
      (unit); the meter's existing `tests/integration/test_readiness.py`, which holds
      that the meter starts unready and recovers while its authority is away; then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's render
      step runs these checks, and its `e2e_inference_deal` (section 7) buys through
      the deployed chart.
      Done. `make -C helm test-render` passed with no check skipped; the two tooling
      files and the meter's suite passed. `change-workflow run pre-commit` fails only as
      1.2 records. A drained meter (`replicaCount: 0`) fails its Helm test, having no
      pod to answer.

## 3. The inference registry, authority and storefront aliases

Delivers D2, D3, D8's Services for the aliases, and D11's alias and loader checks;
implements "An api-family domain deploys from the umbrella chart" (scenarios "An
operator installs inference", "The defaults are rendered", "A storefront's rendered
configuration is loaded"), "Schema-isolated registry composition" (scenario "The
inference registry is enabled"), and "Service-owned migration history" (scenario "An
inference service is deployed", by its chart alias).

Touches `helm/Chart.yaml`, `helm/values.yaml`, a new
`helm/tests/test_inference_aliases.py`, `helm/tests/test_default_images.py` and
`test_subchart_pins.py` where they enumerate entries,
`helm/charts/api-family-authority/tests/test_render.py`,
`helm/charts/api-family-storefront/tests/test_render.py`,
`helm/scripts/test-render.sh`, the root `Makefile` (`init-inference-service`,
`init-inference-storefront`, `init`), `scripts/validate_slice.py`
(`LOADER_ENVIRONMENTS`), `scripts/tests/test_init_targets.py`,
`scripts/tests/test_validate_slice.py`. No template of a family chart or of the
registry chart changes.

- [x] 3.1 Add to `helm/Chart.yaml`, each with an `enabled` condition and its subchart's
      own version, and to `helm/values.yaml`, each off (D2, D3): `inference-authority`,
      the authority chart with `arkhai:inference-service`, `inference-service-migrate`,
      `uvicorn inference_service.main:app --host 0.0.0.0` and port 8086;
      `inference-storefront`, the storefront chart with
      `arkhai:inference-storefront`, `inference-storefront-migrate`,
      `inference-storefront serve --host 0.0.0.0`, port 8000 and `databaseFile:
      storefront.db`, leaving `commands.checkPayments` unset with a comment saying the
      storefront composes no payments; and `inference-registry`, the registry chart
      with `config.filterSpecPath: /app/filter-spec-inference.yaml` and
      `config.rfqsEnabled: false`, its identity, descriptor, Service and persistence
      its own, as `api-credits-registry` states them.
      Done. Each role names its own credential Secret:
      `arkhai-inference-registry-identity`, `arkhai-inference-service-identity` and, the
      storefront's, `arkhai-inference-identity`. `helm/values.schema.json` gains the
      registry alias, since the registry chart has no schema of its own.
- [x] 3.2 Write `helm/tests/test_inference_aliases.py`, beside
      `test_api_credit_aliases.py` and called from `test-render.sh`: the defaults
      render nothing of the three aliases or the meter; each enabled alone renders its
      own role and no other; the authority's and the storefront's one init container
      runs its inference migrate command; the storefront renders no payments-check
      pod; the registry renders its own workload, Service, PVC and signer Secret
      reference, the inference filter specification, and RFQs off; and all four
      enabled render ClusterIP Services and no Ingress (D2, D3, D8, D11).
      Done: 8 static configuration tests, and `test-render.sh` holds each alias's volume
      kept on uninstall by default. The payments check renders only where a release
      names an account and a payments section, so the test names both and holds that the
      chart refuses the release for want of `commands.checkPayments`. Broken four ways,
      each failing a test.
- [x] 3.3 Load the aliases' rendered configuration with the inference services' own
      loaders (D11), in the two family charts' `tests/test_render.py` beside their
      API-credit loader checks: the authority's profile and route document, a route
      stated with `served_model_name` among them, through the interpreter
      `INFERENCE_SERVICE_PYTHON` names; the storefront's `storefront.json`, with its
      startup refusal, through `INFERENCE_STOREFRONT_PYTHON`, where a render without
      the capacity sites is refused. Without its interpreter each reports a skip.
      `test-render.sh` sets each from `domains/inference/service/.venv` and
      `domains/inference/storefront/.venv`; the root `Makefile` gains
      `init-inference-service` and `init-inference-storefront`, which `init` runs; and
      `LOADER_ENVIRONMENTS` gains both, its tests covering them.
      Done. The storefront's startup refusal resolves its signer, so the check gives it
      the committed development credential `dev-env/identities/inference.identity.env`.
- [x] 3.4 Verify: `make init-inference-service init-inference-storefront`, then `make -C
      helm test-render` with no inference check skipped, and the API-credits aliases'
      tests passing unchanged (static configuration tests); `make test-release-tooling
      TESTS="scripts/tests/test_init_targets.py scripts/tests/test_validate_slice.py"`
      (unit); then `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      `e2e_inference_deal` (section 7) exercises the aliases deployed.
      Done. `make -C helm test-render` passed with no check skipped, the API-credits
      aliases' tests unchanged; the two tooling files passed. `change-workflow run
      pre-commit` fails only as 1.2 records.

## 4. The inference images are release images

Delivers D12; implements the published-image clauses of "The inference meter deploys
as a stateless service" and "An api-family domain deploys from the umbrella chart".

Touches `manifests/release-components.json`, the root `Makefile`
(`build-inference-service`, `build-inference-storefront`, `build-inference-meter`,
`build-e2e-inference`, `build-candidate`), `domains/inference/service/Dockerfile`,
`domains/inference/storefront/Dockerfile`, and under `scripts/tests/`
`test_image_publication_contract.py`, `test_change_build_and_helm_targets.py`,
`test_release_components.py`, `test_check_release_components.py` and
`test_release_images.py` where they enumerate the images.

- [x] 4.1 Declare `inference-service`, `inference-storefront` and `inference-meter` in
      the `images` of `manifests/release-components.json`, ten in all, and build them
      in `build-candidate`. Each build target writes its revision tag
      `arkhai:<name>-<rev9>` unless `IMAGE_SUFFIX` is set, and passes
      `WHEELHOUSE_DIGEST`, as `build-apicredits-service` does.
      Done. `domains/inference/compose.yml` changed too: each of the three is named
      `arkhai:<local>${IMAGE_SUFFIX:-}`, which release-image mode requires of a declared
      image.
- [x] 4.2 Give the service's and the storefront's Dockerfiles `ARG WHEELHOUSE_DIGEST`
      before `.dist/` is copied in the builder stage, and the
      `org.arkhai.wheelhouse-digest` label in the final stage before its cross-stage
      copies, as `images.md`, "Images", requires and the meter's Dockerfile has.
      Done.
- [x] 4.3 In `build-e2e-inference`, put the three builds inside `e2e_release_builds`,
      so that with `RELEASE_IMAGES=1` the inference lane builds only the model stub
      and the tools and runs the candidate's images, the model stub staying outside
      the declaration (D12).
      Done.
- [x] 4.4 Extend the publication contract's test to ten wheelhouse images, and the
      build targets' to the three images' revision tags and to the lane's builds with
      and without `RELEASE_IMAGES=1`.
      Done. The ten wheelhouse images are nine release images and the test image; the
      tenth release image, `frp-grant-admission`, installs no repository wheel. The
      inference lane joins `LANES` in `test_release_images.py`, which holds what a lane
      builds, checks and records with `RELEASE_IMAGES=1`.
- [x] 4.5 Verify: `make check-release-components`, `make check-packaging`, and `make
      test-release-tooling` over the suites this section names (unit); the three images
      built from one wheelhouse, each carrying its digest's label; then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: `e2e_inference_deal` in the pipeline's inference lane, which builds
      and runs the three images.
      Done. `make check-release-components`, `make check-packaging` and the whole
      release tooling suite passed. The three images were built for linux/amd64 from one
      `make dist`, each labelled with that wheelhouse's digest; they were not run, and
      only dry runs show their revision tags. Nothing here or in the pipeline runs the
      lane with `RELEASE_IMAGES=1`, which a release candidate's validation does.
      `change-workflow run pre-commit` fails only as 1.2 records. Outside the plan,
      `test_a_credential_helper_that_does_not_answer_is_named` gives a helper that exits
      a budget a slow start cannot exhaust.

## 5. The model stub's local-only chart

Delivers D10's chart.

Touches `helm/charts/inference-model-stub/` (`Chart.yaml`, `values.yaml`,
`values.schema.json`, `templates/`, `tests/test_render.py`), `helm/Chart.yaml`,
`helm/values.yaml`, `helm/scripts/test-render.sh`.

- [x] 5.1 Write the chart, version `0.1.0`, on `api-credits-sample-app`'s pattern: one
      Deployment of `arkhai:inference-model-stub` with `enableServiceLinks: false` and
      probes on `/health`, behind its own ClusterIP Service on port 8000; its settings
      `MODEL_STUB_MODEL` and `MODEL_STUB_CHUNK_DELAY_SECONDS` in a ConfigMap read
      through `envFrom`, with a checksum annotation. The values file's comment says
      the image is never published and that the stub reads only its environment. Add
      it to `helm/Chart.yaml`, off in `helm/values.yaml`.
      Done. The Service is named for the release, since a meter's route states its
      address. `settings` is empty by default, so the stub runs on its own defaults; a
      name outside `MODEL_STUB_` is refused, since `envFrom` would otherwise set any
      variable.
- [x] 5.2 Write its render test, called from `test-render.sh`: nothing renders by
      default; enabled, the Service selects the pod, both settings are in the
      ConfigMap, and a changed setting changes the checksum.
      Done: 6 static configuration tests. Broken five ways, each failing a test.
- [x] 5.3 Verify: `make -C helm test-render` (static configuration tests); then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none in the pipeline, whose inference lane runs the stub under
      Compose. The helm kind's `e2e_inference_deal` (section 7) calls it through the
      meter.
      Done. `make -C helm test-render` passed with no check skipped. `change-workflow
      run pre-commit` and `make -k test` fail only as 1.2 records.

## 6. The local release runs inference

Delivers D9 but for the scenario's own settings; implements "The local release rehearses
a deployment's payments interface" (scenario "The local release runs a storefront without
payments") and prepares "An operator installs inference" for a deployed release.

Touches `helm/local-values.yaml`, `helm/bare-metal-release-values.yaml`,
`helm/Makefile` (`LOCAL_SECRETS`, `TOPOLOGY_ROLLOUT_ORDER`, the development accounts and
credential files), `helm/scripts/topology-secrets.sh`,
`helm/tests/test_release_topology.py`, `helm/tests/test_image_overlay.py`,
`scripts/tests/test_change_build_and_helm_targets.py`.

- [x] 6.1 In `helm/local-values.yaml` enable the five components, their volumes not
      kept on uninstall, every host a Service of the release and every value a
      committed development value, said so in a comment (D9): the registry with
      `dev-env/identities/inference-registry.ed25519`'s principal; the authority with
      the two routes of `domains/inference/routes.inference.lane.yaml`, each at the
      meter's `/v1`, trusting the storefront and the meter; the storefront with the
      configuration of
      `domains/inference/storefront/storefront.inference.lane.toml`, its principal and
      wallet development account 7, Alkahest alone on the release's chain and address
      book, and no payments section, CA bundle or payments check; the meter serving
      `stub-instruct-quota` alone, its upstream the stub, its market addresses the
      storefront's and the registry's, and `tests.servedModels` naming the stub's
      model; and the stub with the lane's model and chunk delay.
      Done. The registry's principal and the two services' Secrets are the umbrella's
      defaults; the release states the meter's Secret,
      `arkhai-inference-meter-identity`, and the storefront's overlay,
      `arkhai-inference-runtime`. The meter's other settings are its defaults, so it
      verifies a key for 30 seconds, not the Compose stack's 3.
- [x] 6.2 Switch the five off in `helm/bare-metal-release-values.yaml` (D9).
      Done.
- [x] 6.3 `helm/scripts/topology-secrets.sh` writes, idempotently, the registry's, the
      authority's, the storefront's and the meter's credential Secrets and the
      storefront's runtime overlay, which holds account 7's wallet key and no payments
      token; `LOCAL_SECRETS` names each, so `check-local-secrets` reports one missing;
      and `TOPOLOGY_ROLLOUT_ORDER` gains the five components, the meter after its
      authority.
      Done.
- [x] 6.4 Extend `helm/tests/test_release_topology.py` and `test_image_overlay.py`:
      release 1 renders the five components and their expected test pods, none
      carrying a workload selector's labels; release 2 renders nothing of inference;
      each identity pinned equals what the other side states, the Ed25519 ones derived
      from `dev-env/identities/`; the storefront renders no payments section, seller
      token, CA bundle or payments check; its routes and offers equal the lane's files
      but for addresses, the meter serving the first route only (D9); the storefront's
      account is no other component's signer; and the change's image overlay reaches
      each inference image. The families' loader checks and the meter's also load
      release 1's rendered configuration.
      `test_change_build_and_helm_targets.py` reads back each new Secret and that the
      overlay holds the wallet key alone.
      Done: nine tests in `test_release_topology.py`, one in `test_image_overlay.py`,
      one in the tooling's file. The release's configuration was broken ten ways, each
      failing a test. `helm/scripts/test-render.sh` holds the three volumes deleted with
      the local release.
- [x] 6.5 Verify: `make -C helm test-render` with every loader environment present and no
      check skipped (static configuration tests); `make test-release-tooling
      TESTS=scripts/tests/test_change_build_and_helm_targets.py` (unit); then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: `e2e_inference_deal` against the Helm release (section 7). The helm
      kind deploys release 1 and waits for every workload, the meter's readiness
      proving it read its authority's routes; that its own route is among them the
      scenario shows, since the kind does not run the health-test pods.
      Done. `make -C helm test-render` passed with every loader environment present and
      no check skipped; the tooling's file passed. `change-workflow run pre-commit` and
      `make -k test` fail only as 1.2 records. The meter is ready once it has read its
      authority's routes, whether or not its own is among them, which its Helm test
      shows. Nothing here deployed the release.

## 7. The Helm release completes an inference deal

Delivers D11's Helm deal and D9's lane-time parties; implements "An api-family domain
deploys from the umbrella chart", scenario "The local release completes an inference
deal".

Touches `helm/local-values.yaml` (`e2e-tests.config`),
`helm/scripts/topology-secrets.sh` (the scenario pod's secret profile),
`helm/tests/test_release_topology.py`, `scripts/validate_slice.py`
(`HELM_SCENARIOS`, `NOT_SERVED`, `PIPELINE_MARKER_VARIABLES`),
`scripts/tests/test_validate_slice.py`,
`scripts/tests/test_change_build_and_helm_targets.py`.

- [x] 7.1 State the scenario's settings in `e2e-tests.config.inference`: the meter's,
      the storefront's and the registry's addresses, the served model, the stub's chunk
      delay, and the URL and pins of the inference, compute and API-credits registries,
      each a release Service or a committed development value. Write the seller's
      marketplace credential into the scenario pod's secret profile, since the
      e2e-tests chart refuses it as a value. Add the inference storefront and registry
      to `lane_time.parties` as wall-time parties (D9).
      Done. The section also states the storefront's scheme and identifier, which its
      lane-time party names, and `inference-registry` layers the registry's secret
      profile, whose administrator key its status route takes.
- [x] 7.2 Hold them in `helm/tests/test_release_topology.py`, as the API-credit deal's
      are held: each setting
      `e2e-tests/tests/e2e/roles/scenarios/inference/` reads is stated and is the
      release's own; the meter's market addresses equal the scenario's storefront and
      registry addresses, which a refusal for credit names; and each lane-time party
      resolves to its Service and pins.
      Done: one test added and the lane-time test extended. The seller's account test
      admits the end-to-end tests, which step that account's storefront and send no
      transaction from it. Seven values broken one at a time each failed a test.
- [x] 7.3 Add `e2e_inference_deal` to `HELM_SCENARIOS` and `E2E_INFERENCE_MODULE` to
      `PIPELINE_MARKER_VARIABLES`, whose absence leaves the inference lane's scenario
      out of validation's account of the pipeline's scenarios, and correct the comment
      above `HELM_SCENARIOS`; `test_validate_slice.py`'s selection tests cover both
      (D11).
      Done. `NOT_SERVED` reads as before: what it says of the scenarios left out still
      holds.
- [x] 7.4 Verify: `make -C helm test-render` (static configuration tests); `make
      test-release-tooling TESTS="scripts/tests/test_validate_slice.py
      scripts/tests/test_change_build_and_helm_targets.py"` (unit); then
      `change-workflow run pre-commit chart-inference-domain`. Where the session has a
      local cluster and this commit's images, deploy release 1 and run the scenario pod
      alone; the note says whether it ran.
      End-to-end: `e2e_inference_deal` against the Helm release, run by the helm kind as
      a served scenario: discovery, a key bought, calls through the meter, a request
      past the allowance refused, a top-up and a call again pass, and the stage needing
      injected time is a blocked skip, so the pod exits 0. In the pipeline's inference
      lane the same scenario runs whole.
      Done. `make -C helm test-render` passed with no check skipped; the two tooling
      files passed. `change-workflow run pre-commit` and `make -k test` fail only as 1.2
      records. The session did not deploy the release or run the scenario, so the deal's
      evidence is validation's helm kind (9.8).

## 8. The documents

Delivers D14 and the descriptive, guidance and handbook destinations of D1–D12, beside
the behaviour sections 1–7 proved; closeout's promotion confirms them.

Touches the files each task names.

- [x] 8.1 `docs/development/DEPLOYMENT_AND_CONFIG.md`: under "Kubernetes: ConfigMap and
      Secret mounting", the inference aliases beside API credits' and the meter's
      chart — its profile, its derived credential path, its route map, its refusals,
      its Helm test of served models (D2–D5); under "Storefront agents: pass-through
      configuration", the family storefront chart's second alias, with no payments
      check (D2); under "Release topology", release 1's five inference components, the
      seller's account, no payments rehearsal, release 2 without them, and the stub's
      local-only chart (D9, D10); under "Migrations at startup", how the inference
      service and storefront migrate under Helm (D2); under "Current limits", the
      inference domain no longer chartless and the stub beside the sample app (D10).
      Done, with the document's two lists of the lane-time parties, and
      `openspec/specs/buyer-compute-rfqs/configuration.md` on which local registries
      layer the secret profile.
- [x] 8.2 `docs/development/TESTING.md`, "4. System Integration Tests (End-to-End)": the
      Helm release serves `e2e_inference_deal`, and its lane-time parties gain the
      inference storefront and registry (D9, D11).
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent
      Local Tests": the three loader environments and their `init-*` targets; "20.
      Kubernetes App Bootstrap In Mock Mode": inference in the local release (D9,
      D11).
      Done. The bootstrap section says how to enable inference from the local release's
      values.
- [x] 8.3 Decision gate: the owner answers the open question in `design.md`, whether
      the meter is an exception to declare against `deployment.md`, "A deployment does
      not wait on a service's dependencies". Put it to them before 8.4 writes D6 into
      the guidance, record the answer and its reason in `design.md`, and, where the
      answer is an exception, declare it where `rules.md`, "When an exception is
      expected", places one. The chart is the same under either answer.
      Done. The orchestrating session, under the owner's standing delegation, answered
      that it is an exception of kind `overrides`, declared in
      `openspec/specs/inference/exceptions.md`; D6 records it and its reason.
- [x] 8.4 `docs/guidance/repository/helm-charts.md`: under "A deployment does not wait on
      a service's dependencies", the meter's chart — no init container, startup and
      liveness on its port, readiness on `/health` — as 8.3's answer leaves it (D6);
      under "Configuration travels through mounted files", the model stub's chart
      beside the sample app's as not yet meeting the rule (D10).
      `docs/guidance/repository/chart-render-tests.md`, "Where they live and how they
      run": the meter's, the stub's and the aliases' checks, and the three interpreters
      (D11). `docs/guidance/repository/migrations-at-startup.md`, "The command and its
      phase": the inference storefront's and service's rows as init containers in their
      family charts too (D2). `docs/guidance/repository/published-packages.md`, "What a
      release comprises": ten release images (D12).
      `openspec/specs/deployment-state/architecture.md`, "Independently operated
      topology": the inference domain over the family charts, its inventory within the
      authority, and the meter a stateless service with a chart of its own (D1, D2,
      D4).
      Done. The meter's paragraph links the exception 8.3 declares.
- [x] 8.5 `docs/operator-handbook.md`, "The inference meter": installing its chart and
      stating its routes as the `routes` map (D4, D5); what an ingress owes it, not
      buffering a stream among it, naming no product, and the route's
      `endpoint.base_url` as its public address (D8); the drain and the grace period,
      and raising the grace period by as much as `metering.hold_seconds` is raised;
      and draining it before any authority restart — its replica count set to 0 in a
      release that changes nothing else, its pods finished, the change made, the count
      restored — with what that costs buyers and what skipping it costs the seller
      (D7). "Route definitions": the authority chart's `routes` map states an inference
      provider's routes too (D2). `docs/release-handbook.md`, "Running the lanes on a
      release candidate's images": the inference lane among them (D12).
      Done. The handbook's example values render through the umbrella chart. The
      procedure restores the count in a release of its own (`design.md`, "What
      implementation settled").
- [x] 8.6 Verify: `make check-doc-citations CHANGE=chart-inference-domain` and `make
      check-guidance`; then `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none; this section changes documentation only.
      Done. `make check-guidance`, `make check-doc-citations` and `make -C helm
      test-render` passed. `change-workflow run pre-commit` fails only its skills check,
      as 1.2 records.

### Implementation review 12

The triage's fixes, in one commit. F2 and F4 reach outside sections 1–8's lists.

- **F1** (section 1): `test_shutdown.py`'s second case, a stop while the meter reads a
  departed client's stream to its end. It fails with `Meter.idle` made to wait for
  nothing.
- **F2** (section 6): the registry chart, 0.4.1, gives each instance's smoke test a
  profile of its own, its Service and signing identity, the identity's scheme among them,
  and refuses another smoke profile named `registry`. The local release names the
  development buyer's credential for both aliases.
- **F3**: no change to the record; 9.8 reads the attempt's log.
- **F4** (sections 2 and 7): validation runs the meter's Helm test and each registry's
  smoke test after the storefronts' checks.
- **F5** (section 7), **F6** to **F8** (section 8): the delta's scenario on wall time, the
  handbook, the Helm evidence guide, and the proposal and index row.

Evidence: the meter's suite, 102 passed (application integration); `make -C helm
test-render`, 307 ok and none skipped, the smoke profile's test failing each of three ways
it was broken (static configuration); the release tooling's suite, 1630 passed and 22
skipped (unit); the registry smoke test against this checkout's registry as a local
process, passing, and failing with another identity pinned or no credential (smoke).
`change-workflow run pre-commit` fails only as 1.2 records.

### Pre-closeout review 19

The triage's fixes, in one commit. Most reach outside sections 1–8's lists.

- **F1** (section 6): an unset `registry.authority_scheme` reads as `eip191`, so the
  registry smoke test runs under the `local` and `docker` profiles, which F2 of review 12
  had stopped. `settings.toml`'s own default never loads: an unowned row.
- **F2** (section 7): a Docker Desktop node running containerd can run an earlier build of
  a change's images. Recorded as an unowned row; the Helm evidence guide says how an
  attempt shows it. This change's earlier images were to be removed from the node before
  validation 24.
- **F3** (sections 2 and 8): the grace period's margin is "more than the drain", as the
  delta and the test have it; the proposal's status.

Evidence: `test_lane_identity_settings.py`, 9 passed, its `local` and `docker` cases
failing at `636e0f290`; the end-to-end suite's unit tests, 1721 passed and 2 failed, both
on the module that does not collect on macOS; the release tooling's suite, 1630 passed and
22 skipped (unit). The registry smoke test ran under the `local` profile with no registry
up, past its fixture; its run against a live registry is validation's `registry check`.
`change-workflow run pre-commit` fails only as 1.2 records.

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order. Closeout
changes documentation only; a part needing a code edit returns the change to
implementation.

- [x] 9.1 **Comment hygiene.** `change-workflow check change-names
      chart-inference-domain`, `change-workflow check task-references
      chart-inference-domain`, and `make check-comment-hygiene`.
      Done. All three checks passed. The comments the change added describe the current
      system; none names a change, a review or a migration, or tells how the code came to
      be.
- [x] 9.2 **Import placement.** Every import sections 1–8 and their review rounds added
      is module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      chart-inference-domain` gives as `base`.
      Done. `make check-local-imports CHANGE_BASE=fork/feat/chart-api-family-domains`
      passed: the checkout has no local branch of the landing branch's name, so the
      check took its remote-tracking ref. Every import the change adds inside a function
      gives its reason.
- [x] 9.3 **Documentation compliance.** Re-check D1–D15 against the placement rules and
      the destinations 9.9 names; the delta and section 8's documents state current
      behaviour and record no decision history.
      Done. Each of D1–D15 is placed as `design.md`'s promotion record gives it:
      description in a `docs/development/` document or a companion, rules in
      `docs/guidance/repository/`, the specification or a capability's guidance,
      procedures in the handbooks and the runbook. Section 8's documents and the delta
      describe the current state, and the values they state — the drain, the grace
      period, the hold, the replica count, the ports, the ten images — are the charts',
      the authority's and the declaration's.
- [x] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their review
      rounds to what a later reader needs.
      Done. Each note keeps its result, its evidence and its deferrals. The choices
      implementation settled moved first to `design.md`, "What implementation settled";
      the accounts of the fresh-context checks and the handoffs, which the code and the
      documents hold, were dropped. 1.2's note is corrected: the link the skills check
      misses is under `.codex/skills/`, not `.agents/skills/`.
- [x] 9.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10, remove the gap
      row "The inference domain cannot be deployed with Helm" and absorb the result into
      the goal's current state. Name the update in the design-promotion record.
      Done. The gap row is removed, and Goal 10's current state says both api-family
      domains deploy from the umbrella chart, the meter from a chart of its own, their
      images release images, the local release completing a deal in each. Its note on a
      hosted inference registry names the alias that deploys one.
- [x] 9.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes current; add the
      unowned row D10 names, the model stub reading its settings only from its
      environment; confirm the unowned rows on the meter's settle retry (D7) and on
      images recording no wheelhouse digest (D12) still hold as written. Run
      `change-workflow check index`. Name the update in the design-promotion record.
      Done. The row is `in closeout` with current notes; the model stub's row is added
      beside the meter's settle retry. Both rows to confirm hold as written: the meter's
      defaults are three attempts a second apart, and the images that row names carry no
      digest label and are no release images. The dependency graph and every other row
      are unchanged. `change-workflow check index` passed.
- [x] 9.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=chart-inference-domain`; `make check-agent-skills` only if the change
      touched `.agents/`, `.claude/` or `.codex/`.
      Done. `change-workflow run pre-archive chart-inference-domain` ran the first two:
      every packaging check passed, and the change owns no architecture row. The change
      touched `.agents/evidence/helm.md`, so `make check-agent-skills` ran, and fails on
      one problem that is not the change's: `.codex/skills/` has no link to the
      `engineering-guidance-intake` skill. The skill came with `dc258332b`, which the landing branch holds, and the
      gap is an unowned row of `openspec/changes/README.md`. The link is no path closeout
      may write.
- [x] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run,
      with `e2e_inference_deal` as the scenario exercising section 4's images, and the
      helm kind's run against release 1 — every inference workload ready, and
      `e2e_inference_deal` with its lane-time stage the one blocked skip it has — as the
      evidence for sections 2–7. Name the stages the Helm run reached, from its attempt's
      `scenarios.log`: validation 11's record says the refusal past the allowance and the
      top-up were not shown there, and its log shows both (review 12, F3). The meter's
      shutdown rests on section 1's tests, its Helm test of served models on 2.6's and
      the kind's `meter check`, and each registry's smoke test on the kind's `registry
      check`.
      Done, from validation 24 (`reviews/24-validation.md`), passed at `d3a25643b`, the
      commit closeout began from; the closeout commit differs from it only in
      `openspec/` and `docs/`. No section owed a `ci` observation, and the owner waived
      the local kind (log seq 20).
      Pipeline run 49654861940 (`e2e.yml`) concluded success on every lane;
      `e2e_inference_deal` ran whole in e2e-inference, 1 passed, on section 4's three
      images.
      The helm kind's attempt `20261215T214355.224139Z` passed every step: 15 workloads
      ready, the inference registry, authority, storefront, meter and model stub among
      them; `registry check` for each of the three registries; `meter check`; and the
      scenario pod, 14 passed and 2 skipped. Its `scenarios.log` shows `e2e_inference_deal`
      discovering the listing, buying a key, calling the model through the meter, refused
      `402` past the allowance, topping the key up, calling again, and refused with a
      second key for a model the meter does not serve and one the key is not sold for,
      before the stage needing lane time skips as blocked. The other skip is
      `e2e_credits_deal`'s same stage. The record found no stale image in the attempt.
      As the task says, the meter's shutdown rests on section 1's tests, which no
      deployed run exercises.
- [x] 9.9 **Promotion.** Confirm section 8's documents and write the rest:
      `docs/development/ARCHITECTURE.md`, "Deployment topology", the metering service
      and the inference domain among the umbrella's selectable components (D2, D4); the
      delta merged into `openspec/specs/deployment-state/spec.md` by the archive below
      (D2–D9, D12), whose "Evidence" section, which the delta does not reach, gains the
      api-family charts', the inference aliases' and the meter chart's render tests and
      the meter's shutdown tests; correct, where they say or imply that inference has
      no chart,
      `openspec/specs/inference/architecture.md`,
      `openspec/specs/marketplace-identity/configuration.md` and
      `openspec/specs/storefront-publication/configuration.md`; complete `design.md`'s
      "Design promotion record" with each of D1–D15 and its location, D13–D15 having
      none. `make check-spec-index CHANGE=chart-inference-domain`.
      Done. Section 8's documents are confirmed. Written: `ARCHITECTURE.md`,
      "Deployment topology"; `marketplace-identity/configuration.md`'s two rows, which
      named no inference service or storefront; `storefront-publication/configuration.md`'s
      settlement interval, which had the family storefront chart pass API credits'
      configuration alone; and, beyond the list,
      `openspec/specs/registry-discovery/configuration.md`, which named one registry alias.
      `openspec/specs/inference/architecture.md` says nothing of inference having no
      chart, so it needed no correction. The promotion record is complete. No capability
      the change touches has an `index.md`; `make check-spec-index` passed. The
      specification and its "Evidence" section are 9.12's.
- [x] 9.10 **Guidance placement.** `make check-guidance`; an exception 8.3 declared sits
      where the layer rules place it.
      Done. `make check-guidance` passed. The exception sits beside the capability it
      applies to, in `openspec/specs/inference/exceptions.md`; the chart, render-test,
      migration, cluster and release rules span several systems and are in
      `docs/guidance/repository/`; the configuration edits sit beside their
      specifications. Nothing moved, and no placement needs a decision.
- [x] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=chart-inference-domain`, then `change-workflow openspec validate
      chart-inference-domain --strict`.
      Done. Both passed.
- [x] 9.12 **Archival.** `change-workflow openspec archive chart-inference-domain --yes`,
      merging the `deployment-state` delta; then read the merged specification against
      the shipped charts.
      Done. Archived as `openspec/changes/archive/2026-12-15-chart-inference-domain/`. The
      delta was not in the permanent specification, so it merged: one requirement added
      and seven modified in `deployment-state`, each there once as the delta states it,
      and nothing else changed. Read against the shipped charts, the specification was then
      corrected where it lagged them:
      - the registry chart refuses another smoke test profile named `registry`, a sentence
        and a scenario;
      - the meter chart refuses the two nested settings as one joined key, and requires a
        stated `authority` to be a mapping or `null`;
      - the scenario of a Helm release running an api-family authority names both domains;
      - every storefront's secret overlay is `storefront.secrets.toml`.
      Its "Evidence" section gains the api-family charts', the aliases' and the meter
      chart's render tests and the meter's shutdown and readiness tests. The index row
      links the archive, and `change-workflow run pre-commit` then validated every
      specification strictly, failing at the skills check alone, as 9.7 records.
