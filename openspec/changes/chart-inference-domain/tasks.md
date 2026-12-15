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
      Done. The stop is a real `SIGTERM`, raised in the test's process, where `uvicorn`
      serves the meter on a loopback port in the test's event loop. The settle is held
      on its way to the authority until `uvicorn` asks the meter to shut down, after
      every connection has ended, and is found recorded once the server has stopped.
      Broken two ways, it fails each time: a server forced to exit without waiting for
      its requests has stopped before the settle, and a meter closing without waiting
      for its work and its gates stops with nothing settled. Removing only the meter's
      own wait, `Meter.idle`, does not fail this test, since the gate's `aclose` waits
      for its calls to the authority too. `Meter.idle` alone covers a stop while the
      meter reads a departed client's stream to its end, on a route without
      `continuous_usage`, which the file's second test stops it in (review 12, F1;
      "Implementation review 12" under section 8).
- [x] 1.2 Verify: the meter's unit and integration suites (`make -C
      domains/inference/meter-service test`, after `make dist`), 1.1 being this
      section's application-integration case; then `change-workflow run pre-commit
      chart-inference-domain`.
      End-to-end: none covers a stop during a stream, and none is owed (D11 rejects
      deleting the pod in Helm validation). `e2e_inference_deal` in the pipeline's
      inference lane runs the same, unchanged, service.
      Done. Unit, library and application integration: the meter's suite, 101 passed,
      1.1's test its one new case. The End-to-end lines above hold as written.
      `change-workflow run pre-commit` did not pass on this machine, for reasons
      outside the section: its `make validate-local` stops at the first failing suite,
      so `make -k test` ran every suite instead. All pass but three, each of which needs
      Linux where this ran on macOS, and none of which reads a file this section
      changes: `domains/bare_metal/provisioning/iac` (`/proc/self/fdinfo`),
      `domains/vms/provisioning/iac` (nine GPU-selection tests, `declare -A`, which
      macOS's bash 3.2 lacks) and the end-to-end suite's unit tests
      (`socket.AF_PACKET`, at collection, so none of them ran). The relock hook passed
      and changed no lock. Of the closing checks, only the skills check failed: the
      checkout has no `.agents/skills/engineering-guidance-intake`, which predates the
      change.

      Handoff:
      - A check in a fresh context found no breach of layering, test level, placement
        or packaging. Two imprecise comments and two overstated lines of 1.1's note
        were corrected. Kept as they are: the stream is read over raw HTTP, as the
        suite's others are, no typed client of the meter existing; and the test's own
        `authority` fixture and event-driven server, near others in the suite but
        differing in what they hold.
      - Were the meter to wait for nothing, the last assertion would fail because the
        held settle outlasts the stop, not because the test orders the two.
      - When the test fails, its forced exit leaves the meter's route loader waiting,
        which the event loop's close then cancels.
      - The three suites above fail the same way for every section run on macOS; read
        `make -k test`, not `validate-local`'s exit status, and the Linux pipeline's.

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
      Done. One projected volume holds every credential, mounted at
      `/run/secrets/arkhai/inference-meter`: the signing credential as `credential` and
      each route's under `upstream/`. Two volumes would nest one mount inside another's
      read-only Secret volume, where the container runtime cannot make the directory.
      The schema types `authority`, where `config` states it, as a mapping or `null`,
      since the chart writes into it; everything else of `config` stays untyped.
- [x] 2.2 Render `routes`, a map from each route's identity to the rest of its entry,
      as the profile's `routes` list (D5): each entry carries its key as `route_id`,
      every other key passes through, and an entry set to `null` is left out. Where
      an entry names `credentialSecret`, mount that Secret key under
      `/run/secrets/arkhai/inference-meter/upstream/`, the file named by a hash of the
      route's identity, and set `upstream_credential_file` to it; where it names
      none, render neither.
      Done. The hash is SHA-256, in hex. Routes render in the order of their
      identities.
- [x] 2.3 Refuse, each naming the value (D4, D5): by the values schema, in any
      spelling, `routes`, `authority.identity_credential_file` and
      `time.control_token` under `config`, and `route_id` and
      `upstream_credential_file` in a route; a `config` stating its authority section
      in two spellings; an enabled meter with no credential Secret, or with no route
      once `null` entries are removed; and a route's `credentialSecret` whose `name`
      or `key` is missing or empty, naming the route. The schema types the chart's own
      values and otherwise leaves `config` and a route's entry untyped.
      Done. A route's incomplete `credentialSecret` is refused by the template, so the
      message names the route and the missing field; the schema refuses any other key in
      it. The two nested settings are refused under `config` as one joined key as well,
      such as `time.control_token` or `time__control_token`: the meter's loader reads
      either as the nested setting, so a token stated so took effect, and a stated
      credential path replaced the mounted one's.
- [x] 2.4 Write the Helm test pod (D4), labelled through the chart's own `testLabels`
      helper with no `app.kubernetes.io/name` (`helm-charts.md`, "Helm test pods
      carry no workload selector label"): it reads the Service's `/health`, and,
      where `tests.servedModels` names models, reads `/v1/models` and fails naming
      each one not listed.
      Done. It runs in the meter's own image, whose Python reads the listing; the family
      charts' `busybox` has no JSON reader.
- [x] 2.5 Add `inference-meter` to `helm/Chart.yaml`'s dependencies at its own
      version with an `enabled` condition, off in `helm/values.yaml` with its image
      `arkhai:inference-meter` and comments saying what each value is, and raise the
      umbrella to `0.10.0` (D4, D13; `package-versions.md`, "A version changes when
      its contents change"). It lands with the chart, since the umbrella renders
      every chart under `helm/charts/`.
      Done. The umbrella names no default credential Secret, unlike the API-credits
      aliases, so a release that names none is refused rather than left waiting on a
      Secret nobody made.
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
      Done: 24 tests, the umbrella's rendering of the chart, off and on, among them:
      static configuration tests, but for the Helm test pod's, which runs the rendered
      script against a stand-in for the meter on a loopback port, not the meter. Broken
      six ways, each failing a test: no credential mount, no route's Secret in the volume,
      a route's path not written, a replica count of 0 read as unset, a grace period of
      610, and liveness asking `/health`. `test-render.sh` finds the file by its pattern,
      so it needed no line to call it.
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
      Done. Static configuration: `make -C helm test-render` passes with no check
      skipped, on Helm 4.3.1 where `.helm-version` pins 4.3.0. Unit: the two tooling
      files, 159 passed. The meter's suite, `test_readiness.py` in it, 101 passed. The
      End-to-end lines above hold as written. `change-workflow run pre-commit` fails as
      1.2 records and nowhere else: the macOS-only failure of
      `domains/bare_metal/provisioning/iac`, which stops its run of the suites, and the
      skills check. This section changes no Python package, so the suites past that stop
      were not run again; those covering what it changes are the ones named here.

      Handoff:
      - A check in a fresh context found no breach of layering, packaging or
        documentation placement. Fixed from it: the joined keys (2.3); a stand-in meter
        that answered otherwise than the meter; two comments saying `/health` does not
        answer, where it answers 503; the test server's poll interval; and two schema
        refusals with no test. Nothing was declined.
      - A release's values must name `identity.credentialSecret.name`, since the umbrella
        gives none: the local release (section 5) states its own.
      - A drained meter (`replicaCount: 0`) fails its Helm test, having no pod to answer.
      - `docs/guidance/repository/chart-render-tests.md`, `helm-charts.md` and the
        validation runbook's list of loader environments do not name this chart yet; the
        documents are section 8's.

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
      Done. The registry's default identity is the inference stack's committed
      development one, authority `inference-registry`. Each role names its own
      credential Secret: `arkhai-inference-registry-identity`,
      `arkhai-inference-service-identity` and, the storefront's,
      `arkhai-inference-identity`. Outside the section's list, `helm/values.schema.json`
      gains the registry alias: the registry chart has no schema of its own, so the
      umbrella's types each instance.
- [x] 3.2 Write `helm/tests/test_inference_aliases.py`, beside
      `test_api_credit_aliases.py` and called from `test-render.sh`: the defaults
      render nothing of the three aliases or the meter; each enabled alone renders its
      own role and no other; the authority's and the storefront's one init container
      runs its inference migrate command; the storefront renders no payments-check
      pod; the registry renders its own workload, Service, PVC and signer Secret
      reference, the inference filter specification, and RFQs off; and all four
      enabled render ClusterIP Services and no Ingress (D2, D3, D8, D11).
      Done: 8 tests (static configuration tests), and `test-render.sh` holds that each
      alias's volume is kept on uninstall by default. A payments-check pod renders only where
      a release names an account and a payments section, so its absence from a plain
      render shows nothing; the test names both and holds that the chart refuses the
      release for want of `commands.checkPayments`. Broken four ways, each failing a
      test: RFQs on, a payments check stated, the authority on by default, and another
      storefront's migrate command. `test_default_images.py` and `test_subchart_pins.py`
      read every values file and dependency, so neither needed an edit.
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
      Done. The document's routes are read by the family's parser and each route's
      resource by the inference domain's own model, and the profile's `metering` section
      by the service's. The storefront's startup refusal resolves its signer, as the
      API-credit storefront's does not, so the check gives it the committed development
      credential `dev-env/identities/inference.identity.env`.
- [x] 3.4 Verify: `make init-inference-service init-inference-storefront`, then `make -C
      helm test-render` with no inference check skipped, and the API-credits aliases'
      tests passing unchanged (static configuration tests); `make test-release-tooling
      TESTS="scripts/tests/test_init_targets.py scripts/tests/test_validate_slice.py"`
      (unit); then `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      `e2e_inference_deal` (section 7) exercises the aliases deployed.
      Done. Static configuration: `make -C helm test-render` passes with no check
      skipped, the API-credits aliases' tests unchanged among them. Unit: the two tooling
      files, 163 passed. The End-to-end lines above hold as written.
      `change-workflow run pre-commit` fails as 2.8 records and nowhere else. No package
      changed, so the suites its run stops before were not run again.

      Handoff:
      - A check in a fresh context found no breach of layering, test level, placement or
        packaging. Fixed from it: the umbrella's schema, which typed every registry
        instance but the new one; the retention check, which named none of the three
        volumes; two test comments that claimed more than the tests do; the registry's
        default identity, now said to be a development one; and a comment's wrapping.
        Nothing was declined.
      - The family charts' loader checks state the aliases' commands and ports again, as
        their API-credits checks do, and nothing holds the two equal; 6.4's loading of
        release 1's rendered configuration reads the aliases themselves.
      - Section 6 moves the three volumes in `helm/scripts/test-render.sh` from
        `check_retained` to `check_pvcs`, and drops the comment above it, once
        `helm/local-values.yaml` enables the aliases with their volumes not kept; its
        Touches list does not name that script.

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
      Done. `domains/inference/compose.yml` changed too, which the section's Touches
      list does not name: it ran the three images by their bare tags, which
      `scripts/release_images.py check` refuses for a declared image in release-image
      mode, so each is named `arkhai:<local>${IMAGE_SUFFIX:-}`, as the other lanes'
      Compose files name theirs.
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
      Done. The ten are nine release images and the test image; the tenth release
      image, `frp-grant-admission`, installs no repository wheel. The inference lane
      joins `LANES` in `test_release_images.py`, which holds what a lane builds, checks
      and records with `RELEASE_IMAGES=1` and the suffix on its Compose files' release
      images; the build targets' file holds the lane's own build. The two files holding
      the declaration's rules state declarations of their own and needed no edit. At
      section 3's commit the contract's test of the ten fails, and four of the build
      targets'. The lane's cases pass there, where the three are not declared, and fail
      when broken here: one image named bare in the Compose file fails two, and the
      meter built for a candidate fails one.
- [x] 4.5 Verify: `make check-release-components`, `make check-packaging`, and `make
      test-release-tooling` over the suites this section names (unit); the three images
      built from one wheelhouse, each carrying its digest's label; then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: `e2e_inference_deal` in the pipeline's inference lane, which builds
      and runs the three images.
      Done. `make check-release-components` and `make check-packaging` pass. The five
      tooling files: 241 passed, what this section adds to them static configuration
      tests (Makefile dry runs and Compose renders), which the task calls unit. The
      three images were built for linux/amd64 from one `make dist`, each labelled with
      the digest `scripts/wheelhouse_digest.py` gives that wheelhouse; they were built
      and inspected, not run, and built under an `IMAGE_SUFFIX`, so only dry runs show
      their revision tags. The End-to-end line holds as written: that lane builds with
      no suffix, so it writes those tags; it builds its own images, so nothing here or
      in the pipeline runs the lane with `RELEASE_IMAGES=1`, which a release
      candidate's validation does.
      `change-workflow run pre-commit` fails as 1.2 records and nowhere else. Its run of
      the suites stops before the tooling's, which read the declaration throughout, so
      `make test-release-tooling` was run whole: 1626 passed, 22 skipped.
      Outside the plan: `test_validate_slice.py`'s
      `test_a_credential_helper_that_does_not_answer_is_named` gave a helper that exits
      0.2 seconds of wall time to start, and failed about every third run on this host;
      only its case of a helper that never answers keeps that budget.

      Handoff:
      - A check in a fresh context found no breach of layering, comments, documentation
        placement or packaging. Fixed from it: the inference lane, absent from `LANES`,
        so nothing held its Compose suffixes, and 4.4's note, which said that file
        needed no edit; the lane's build test, cut to what `LANES` does not cover; and
        4.5's note, silent that only dry runs show the revision tags. Declined: removing
        the label test in the meter's own `tests/unit/test_dockerfile.py`, which the
        publication contract's test now overlaps; it runs with the meter's suite, where
        an edit to that Dockerfile is tested.
      - `docs/guidance/repository/published-packages.md` still says seven release images;
        8.4 corrects it. The section's images were built under an `IMAGE_SUFFIX` of the
        change's own and removed, since the Docker daemon is shared and the bare tags may
        be another stack's.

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
      Done. The Service is named for the release, `<release>-inference-model-stub`: a
      meter's route states its address, so nothing needs it fixed, as the sample app's
      is. `settings` is a map of the stub's variables, empty by default, so a release
      stating neither runs the stub on its own defaults; a name outside `MODEL_STUB_` is
      refused, since `envFrom` would otherwise set any variable.
- [x] 5.2 Write its render test, called from `test-render.sh`: nothing renders by
      default; enabled, the Service selects the pod, both settings are in the
      ConfigMap, and a changed setting changes the checksum.
      Done: 6 tests (static configuration tests), a `null` setting removed and a setting
      outside the prefix refused among them. `test-render.sh` finds the file by its
      path's pattern, so it needed no edit. Broken five ways, each failing a test: a
      constant checksum, the Service's selector, the ConfigMap `envFrom` names, the
      settings' values, and a probe's path.
- [x] 5.3 Verify: `make -C helm test-render` (static configuration tests); then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none in the pipeline, whose inference lane runs the stub under
      Compose. The helm kind's `e2e_inference_deal` (section 7) calls it through the
      meter.
      Done. Static configuration: `make -C helm test-render` passes with no check
      skipped. The End-to-end line holds as written. `change-workflow run pre-commit`
      fails as 1.2 records and nowhere else; its run stops at the first failing suite,
      so `make -k test` was run whole, and only the three suites 1.2 names fail.

      Handoff:
      - A check in a fresh context found no breach of layering, test level, placement or
        packaging. Fixed from it: two comments that claimed more than is so, and the
        checksum test, which now reads the annotation from the pod template, where a
        change to it rolls the pod. Nothing was declined.
      - The test of the local release running the stub, and release 2 not, is section
        6's, in `helm/tests/test_release_topology.py`.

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
      defaults; the release states the meter's Secret, `arkhai-inference-meter-identity`,
      and the storefront's overlay, `arkhai-inference-runtime`. The meter's other
      settings are its defaults, so it verifies a key for 30 seconds, not the Compose
      stack's 3.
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
      and one in the tooling's file. The lane's routes are YAML, which the standard
      library does not read, so Helm reads them through a chart the test writes, each
      capacity quoted first to keep its digits. The expected test templates are
      unchanged, since the domain's pods render from templates other components already
      use, so a test names the domain's four pods. `_secret_references` reads a projected
      volume's Secrets too, which is how the meter mounts its own. The release's
      configuration was broken ten ways — a capacity and a rate off by one unit, the
      meter's pin, its market address, its served model, the stub's pause and model, the
      storefront's principal, a second mechanism, and a shared account index — each
      failing a test. Outside the section's list, `helm/scripts/test-render.sh` holds the
      three volumes deleted with the local release, as section 3's handoff gave it.
- [x] 6.5 Verify: `make -C helm test-render` with every loader environment present and no
      check skipped (static configuration tests); `make test-release-tooling
      TESTS=scripts/tests/test_change_build_and_helm_targets.py` (unit); then
      `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: `e2e_inference_deal` against the Helm release (section 7). The helm
      kind deploys release 1 and waits for every workload, the meter's readiness
      proving it read its authority's routes; that its own route is among them the
      scenario shows, since the kind does not run the health-test pods.
      Done. Static configuration: `make -C helm test-render` passes with every loader
      environment present and no check skipped. `make test-release-tooling` over the one
      file: 68 passed, the new test running the script against a stand-in `kubectl` and
      `cast`. The End-to-end lines are corrected above: the meter is ready once it has
      read its authority's routes, whether or not its own is among them.
      `change-workflow run pre-commit` fails as 1.2 records and nowhere else, and `make
      -k test`, run whole, fails only in the three suites 1.2 names. Nothing here
      deployed the release.

      Handoff:
      - A check in a fresh context found no breach of layering, placement or packaging.
        Fixed from it: a render test that matched the secret writer's source lines, which
        the tooling's test covers by running it; the End-to-end line on readiness, and
        two comments repeating it; five docstrings that claimed more than their tests;
        the stub's model, now held to the Compose file's; and the volume check's helper,
        folded back into its one caller. Declined: sharing the loader probes with the
        charts' own render tests, since each chart's test file stands alone.
      - Section 7's lane-time party for the inference registry needs an administrator
        key, so `inference-registry` must layer the registry's secret profile,
        `arkhai-registry-runtime`, as `api-credits-registry` does; with RFQs off the
        registry does not read the keyset beside it.
      - Found here and fixed at review 12, F2: the smoke test a registry alias rendered
        read the shared `helm` profile's registry, the compute one, and no credential to
        sign with. The API-credits alias had it since before this change.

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
      Done. Beside the settings the scenario reads, the section states the storefront's
      scheme and identifier, which its lane-time party names. Outside the section's
      list, `inference-registry` layers the registry's secret profile, whose
      administrator key its status route takes.
- [x] 7.2 Hold them in `helm/tests/test_release_topology.py`, as the API-credit deal's
      are held: each setting
      `e2e-tests/tests/e2e/roles/scenarios/inference/` reads is stated and is the
      release's own; the meter's market addresses equal the scenario's storefront and
      registry addresses, which a refusal for credit names; and each lane-time party
      resolves to its Service and pins.
      Done: one test added, and the lane-time test extended. The seller's account test
      of 6.4 now admits the end-to-end tests, which pin the account and step its
      storefront and send no transaction from it. Seven values broken one at a time — the meter's address,
      a pin, the pause, the model, a missing setting, a party's address, and the
      registry's secret profile — each failed a test.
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
      Done. Static configuration: `make -C helm test-render` passes with every loader
      environment present and no check skipped. Unit: the two tooling files, 220 passed.
      `change-workflow run pre-commit` stops at the first of the suites 1.2 names and
      fails its skills check as 1.2 records, and `make -k test`, run whole, fails only in
      the three suites 1.2 names. The release was not deployed and the scenario did not run: the session's machine has a
      cluster but neither Foundry's `cast`, which `topology-secrets` derives the
      accounts with, nor this commit's images. That the deal completes against the
      release rests on the helm kind's run.

      Handoff:
      - A check in a fresh context found no breach of layering, test level or packaging,
        and reproduced the seven value breaks. Fixed from it: five comments that the
        section made inaccurate, or that named too few lane-time parties, one of them
        outside the section's list, in `e2e-tests`' `lane_time.py`; and the evidence
        line above, which had been written before every suite had run.
      - Section 8 owes three passages no task names, each made stale by this section or
        before it: `DEPLOYMENT_AND_CONFIG.md`'s two lists of the lane-time parties, the
        second saying each URL and pin is the `helm` profile's, and
        `openspec/specs/buyer-compute-rfqs/configuration.md`'s "both local registry
        instances read" of a secret profile three now mount.
      - The `deployment-state` scenario "The local release is validated" named three of
        the seven parties; the delta states it for all of them (review 12, F5).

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
      Done. Beyond the list, as section 7's handoff gave them: the document's two lists
      of the lane-time parties, and
      `openspec/specs/buyer-compute-rfqs/configuration.md` on which local registries
      layer the secret profile holding the development keyset.
- [x] 8.2 `docs/development/TESTING.md`, "4. System Integration Tests (End-to-End)": the
      Helm release serves `e2e_inference_deal`, and its lane-time parties gain the
      inference storefront and registry (D9, D11).
      `docs/development/VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent
      Local Tests": the three loader environments and their `init-*` targets; "20.
      Kubernetes App Bootstrap In Mock Mode": inference in the local release (D9,
      D11).
      Done. The bootstrap section says how to enable inference from the local release's
      values, as it does for API credits.
- [x] 8.3 Decision gate: the owner answers the open question in `design.md`, whether
      the meter is an exception to declare against `deployment.md`, "A deployment does
      not wait on a service's dependencies". Put it to them before 8.4 writes D6 into
      the guidance, record the answer and its reason in `design.md`, and, where the
      answer is an exception, declare it where `rules.md`, "When an exception is
      expected", places one. The chart is the same under either answer.
      Done. The answer, given by the orchestrating session under the owner's standing
      delegation, is an exception of kind `overrides`, declared in the new
      `openspec/specs/inference/exceptions.md`; D6 records it and its reason, and the open
      question is gone.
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
      Done. The handbook's example values were rendered through the umbrella chart. The
      procedure restores the count in a release of its own, after the authority is ready:
      restored in the same release, a new meter pod could read its routes from the
      authority about to stop, and serve through its restart.
- [x] 8.6 Verify: `make check-doc-citations CHANGE=chart-inference-domain` and `make
      check-guidance`; then `change-workflow run pre-commit chart-inference-domain`.
      End-to-end: none; this section changes documentation only.
      Done. `make check-guidance` and `make check-doc-citations` pass; the latter reads
      the specifications and the change's documents, and `make check-repository`'s
      citation check the rest. `change-workflow run pre-commit`, which runs no suite for
      documents alone, fails only its skills check, as 1.2 records. `make -C helm
      test-render` passes, no chart or test having been edited.

      Handoff:
      - A check in a fresh context found no breach of layering, test level, placement or
        packaging, and rendered the handbook's example. Fixed from it: the probes'
        description, which took a running meter out of its Service in an outage it rides
        out on the routes it last read; three statements that every storefront settles
        payments, or every registry offers RFQs, which the inference ones do not, one of
        them in `docs/guidance/repository/local-clusters.md`; two refusals of the meter's
        chart left out; the drain, now linked from the two procedures that restart the
        authority; and the companion's line on draining, stated as the operator's step.
      - The triage of the design review kept 8.3's question for the owner. It was answered
        under their standing delegation.

### Implementation review 12

The triage's fixes, in one commit. F2 and F4 reach outside sections 1–8's lists: the
registry chart, the end-to-end suite's registry smoke test and validation's check pods.

- **F1** (section 1): `test_shutdown.py` gains a second case, a stop while the meter reads
  a departed client's stream to its end.
- **F2** (section 6): the registry chart, 0.4.1, gives each instance's smoke test a profile
  of its own, its Service and signing identity, and the test takes the identity's scheme
  from it. The local release names the development buyer's credential for both aliases,
  without which their tests failed before reading any registry. The chart refuses
  another smoke profile named `registry`, which would take its profile's place.
- **F4** (sections 2 and 7): validation runs the meter's Helm test, and each registry's
  smoke test, after the storefronts' checks.
- **F5** (section 7), **F6** to **F8** (section 8): the delta's scenario, the handbook, the
  Helm evidence guide, and the proposal and index row.
- **F3**: no change to the record; 9.8 reads the attempt's log.

Evidence:

- **Application integration**: the meter's suite, 102 passed. With `Meter.idle` made to
  wait for nothing, the new case fails every time, nothing settled as the server stops,
  and the first case still passes.
- **Static configuration**: `make -C helm test-render`, 307 ok and none skipped. Broken
  three ways, the smoke profile's new test fails each time: another registry's address,
  a fixed scheme, and the profile mounted but not layered.
- **Unit**: the release tooling's suite whole, 1630 passed and 22 skipped. The end-to-end
  suite's unit tests do not collect on macOS, as 1.2 records.
- **Smoke**: the changed test, over the rendered profile with a loopback address, ran
  against this checkout's registry serving the inference schema as a local process: it
  passes, and fails with another identity pinned or with no credential, as the alias's
  pod was rendered before. No pod ran: the next validation's `registry check` and `meter
  check` are the first runs of either against a deployed release.
- **`change-workflow run pre-commit`**: `after-functional-change` passed, exit 0.
  `pre-commit-functional` failed, exit 2: packaging passed, and `make test` stopped at
  the first suite 1.2 names, `domains/bare_metal/provisioning/iac`, so the suites after
  it did not run there; those covering the fixes are the ones above. `pre-commit`
  failed, exit 1, at the skills check alone, as 1.2 records.
- **A check in a fresh context** found no breach of layering, test level, packaging or
  versions. Fixed from it: a smoke profile another source names `registry`, now refused;
  the evidence guide's list of warnings; the claim that an existing release renders
  exactly as before; the credential's Secret and mount, now asserted; and comments that
  claimed too much or were made stale. Nothing was declined.

### Pre-closeout review 19

The triage's fixes, in one commit. Most reach outside sections 1–8's lists.

- **F1** (section 6): an unset `registry.authority_scheme` reads as `eip191` again, as the
  end-to-end README documents, so the registry smoke test runs under the `local` and
  `docker` profiles. Review 12's F2 had made the setting mandatory. `settings.toml`'s own
  default never loads: an unowned row.
- **F2** (section 7): a Docker Desktop node running containerd can run an earlier build of
  a change's images. Recorded as an unowned row; the Helm evidence guide says how an
  attempt shows it, and the statements that such a node shares the daemon's images are
  corrected. The development node holds an earlier build of this change's images, so
  **they are removed from it before this commit's Helm validation**, which could
  otherwise pass on the old end-to-end image.
- **F3** (sections 2 and 8): the grace period's margin is "more than the drain", as the
  delta and the test have it; the proposal's status.

Evidence:

- **Unit**: `test_lane_identity_settings.py`, 9 passed. Against `636e0f290` with
  `change-workflow run test-before`, its two new `local` and `docker` cases fail and the
  stated `ed25519` one passes. The end-to-end suite's unit tests, without
  `test_vm_guest_isolation.py`, which does not collect on macOS: 1721 passed, 2 failed on
  that same module. The release tooling's suite whole, 1630 passed and 22 skipped.
- **Smoke**: under the `local` profile, with no registry running, the registry smoke test
  now gets past its fixture and fails on its requests. It was not run against a live
  registry outside Helm; validation's `registry check` runs it on Helm.
- **The evidence guide's procedure**, followed on validation 18's passing attempt: the
  end-to-end image is the one built, 12 older ones are the same image, and `dev-env` is
  the exception the guide names.
- **`change-workflow run pre-commit`**: `after-functional-change` passed, exit 0.
  `pre-commit-functional` failed, exit 2: packaging passed, and `make test` stopped at
  `domains/bare_metal/provisioning/iac`, as 1.2 records. `pre-commit` failed, exit 1, at
  the skills check alone, as 1.2 records.
- **A check in a fresh context** found the code and tests sound. Fixed from it: the
  guide's procedure, which would have refused a sound attempt for `dev-env` and misread
  interleaved builds; four more statements that pods always start on the images just
  built or that cleanup removes every copy; and this note's account of the paths touched.
  Nothing was declined.

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order. Closeout
changes documentation only; a part needing a code edit returns the change to
implementation.

- [ ] 9.1 **Comment hygiene.** `change-workflow check change-names
      chart-inference-domain`, `change-workflow check task-references
      chart-inference-domain`, and `make check-comment-hygiene`.
- [ ] 9.2 **Import placement.** Every import sections 1–8 and their review rounds added
      is module-level, or its note records why not: `make check-local-imports
      CHANGE_BASE=<landing branch>`, the branch `change-workflow find --json
      chart-inference-domain` gives as `base`.
- [ ] 9.3 **Documentation compliance.** Re-check D1–D15 against the placement rules and
      the destinations 9.9 names; the delta and section 8's documents state current
      behaviour and record no decision history.
- [ ] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their review
      rounds to what a later reader needs.
- [ ] 9.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10, remove the gap
      row "The inference domain cannot be deployed with Helm" and absorb the result into
      the goal's current state. Name the update in the design-promotion record.
- [ ] 9.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes current; add the
      unowned row D10 names, the model stub reading its settings only from its
      environment; confirm the unowned rows on the meter's settle retry (D7) and on
      images recording no wheelhouse digest (D12) still hold as written. Run
      `change-workflow check index`. Name the update in the design-promotion record.
- [ ] 9.7 **Packaging.** `make check-packaging`, then `make check-architecture-change
      CHANGE=chart-inference-domain`; `make check-agent-skills` only if the change
      touched `.agents/`, `.claude/` or `.codex/`.
- [ ] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline run,
      with `e2e_inference_deal` as the scenario exercising section 4's images, and the
      helm kind's run against release 1 — every inference workload ready, and
      `e2e_inference_deal` with its lane-time stage the one blocked skip it has — as the
      evidence for sections 2–7. Name the stages the Helm run reached, from its attempt's
      `scenarios.log`: validation 11's record says the refusal past the allowance and the
      top-up were not shown there, and its log shows both (review 12, F3). The meter's
      shutdown rests on section 1's tests, its Helm test of served models on 2.6's and
      the kind's `meter check`, and each registry's smoke test on the kind's `registry
      check`.
- [ ] 9.9 **Promotion.** Confirm section 8's documents and write the rest:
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
- [ ] 9.10 **Guidance placement.** `make check-guidance`; an exception 8.3 declared sits
      where the layer rules place it.
- [ ] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=chart-inference-domain`, then `change-workflow openspec validate
      chart-inference-domain --strict`.
- [ ] 9.12 **Archival.** `change-workflow openspec archive chart-inference-domain --yes`,
      merging the `deployment-state` delta; then read the merged specification against
      the shipped charts.
