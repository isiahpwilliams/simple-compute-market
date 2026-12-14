# Tasks

The design's decisions are `design.md`'s D1–D13; the requirements are the deltas in
`specs/deployment-state/spec.md` and `specs/api-credits/spec.md`. D1 (the split),
D11 (how the parallel changes meet) and D13 (the cadence) need no implementation
task: D1's proposal, index row and roadmap rows landed with the design, D11 is
satisfied by the charts passing `config` through and by D5's rendering, and D13
orders these sections.

## 1. The credits service refuses a credential without trusted principals

Delivers D4's service refusal and `api-credits`, "The credits service refuses a
credential without trusted principals".

Touches `domains/apicredits/service/src/apicredits_service/identity.py` and
`main.py` (where the service decides between signed authentication and the admin-key
gate), and `domains/apicredits/service/tests/`.

- [x] 1.1 Refuse to start, before the application serves and naming
      `trusted_principals`, when `site_signing_key_file` names a credential and no
      role of `trusted_principals` holds a principal; leave the case with neither
      half on the admin-key gate, as `main.py` falls back today, and the case with
      both on signed authentication (D4, 03 F2). The refusal is raised where the
      service resolves its site identity at import or startup, so the migration
      command, which reads no credential, is unaffected. Unit test in
      `domains/apicredits/service/tests/unit/` over the three combinations.
      Done: `refuse_credential_without_principals` in `identity.py`, called at
      import as `site_identity` resolves, raises `SiteIdentityError` naming
      `site_signing_key_file` and `trusted_principals`; `migrate.py` never reaches
      it. Unit: `tests/unit/test_identity.py`, five cases, passing.
- [x] 1.2 Application integration through the service's own start, beside
      `test_the_service_refuses_to_start_on_a_setting_that_is_not_a_positive_integer`
      in `domains/apicredits/service/tests/integration/test_service_start.py`: a
      service configured with a credential and an empty `trusted_principals` exits
      naming `trusted_principals` and serves no route; with both halves it starts
      and answers a signed request; with neither it starts behind the admin-key
      gate. Each `api-credits` delta scenario is one case.
      Done in `test_service_start.py`: the refusal as a process of its own,
      exiting non-zero naming `trusted_principals` before the application is
      built; both halves answering a seller's signed `list_keys`; neither half
      behind the admin-key gate. At the round's base (`run test-before`) the
      refusal cases failed and the others passed.
- [x] 1.3 Verify: the service's unit and integration suites
      (`make -C domains/apicredits/service test`), then `change-workflow run
      pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` in the
      pipeline's API-credit lane, whose stack configures both halves
      (`domains/apicredits/compose.yml`), so the service still starts there.
      Confirmed: those two scenarios, none added. Done: `make -C
      domains/apicredits/service test`, 166 passed. `change-workflow run
      pre-commit` failed only outside the change, as on its base: the bare-metal
      IaC suite's `/proc` tests on macOS, which stop `make test`, and the skills
      check's missing Codex link. Every later section's pre-commit failed only
      on these.

## 2. The api-family authority chart

Delivers D2's authority chart, D4's profile, credential mount and refusals, D5's route
document, D6's Service, and D9's authority render and loader checks; implements
`deployment-state`, "An api-family domain deploys from the umbrella chart" (its
authority clauses), "An api-family authority chart registers routes from its values",
and the modified "A deployment does not wait on a service's dependencies" (its
authority scenario).

Touches `helm/charts/api-family-authority/` (`Chart.yaml`, `values.yaml`,
`values.schema.json`, `templates/`, `tests/test_render.py`),
`helm/scripts/test-render.sh`, the root `Makefile` (`init-apicredits-service`, and
`init`), `scripts/validate_slice.py` (`LOADER_ENVIRONMENTS`).

- [x] 2.1 Write the chart, version `0.1.0`, following the provisioning chart's
      pass-through profile (D4): `config` rendered, its `null` keys removed, as
      `config-production.yml` in JSON syntax in the chart's ConfigMap, mounted at
      `CONFIG_DIRECTORY`; `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` the pod's whole
      environment; the credential mounted from `identity.credentialSecret` at
      `/run/secrets/arkhai/<chart name>/credential` and `site_signing_key_file`
      derived from it, a missing Secret name refused naming it; the values `image`,
      `commands.migrate`, `commands.serve` and `port` an alias states; exactly one
      init container running `commands.migrate` from the application's image with
      its environment, configuration mounts and data volume; the application
      container running `commands.serve` with `--port <port>` itself; `Recreate`
      over a `ReadWriteOnce` PVC at `/app/data` honouring `persistence.*` as the
      other charts do (`retainOnUninstall` included); `enableServiceLinks: false`;
      a `startupProbe`, liveness and readiness on `/health`; a ClusterIP Service
      with `service.type` configurable and no Ingress (D6); a health Helm test pod
      labelled through the chart's own `testLabels` helper, carrying no
      `app.kubernetes.io/name`; and a `checksum/config` annotation over the
      ConfigMap.
      Done: `helm/charts/api-family-authority/`, its required values each
      refused by name (design, "What implementation settled"). The umbrella's
      `api-credits-authority` entry, off, and its 0.9.0 landed here, since the
      umbrella renders every chart under `helm/charts/`.
- [x] 2.2 Render the route-definitions document from `routes`, a map from
      `route_id` to the rest of the route: each entry becomes an element of the
      document's `routes` list carrying its key as `route_id`, rendered as
      `route-definitions.yaml` in the ConfigMap, mounted read-only at
      `/etc/arkhai/routes/route-definitions.yaml`, with `route_definitions_path`
      set to it; an empty map renders no document, mount or path; an entry whose
      value is `null` is removed (D5). `capacity.units` is the one route field the
      chart reads: the schema admits only a string of decimal digits, and the
      template writes it as a bare integer literal, never quoted and never through
      a float; every other route field passes through. The values file's comment
      says that a route the document stops naming is kept by the authority, so a
      route is withdrawn with `enabled: false` (D5, 03 F1, 03 F9).
      Done, with a leading zero and an entry stating its own `route_id`
      refused (design, "What implementation settled").
- [x] 2.3 The values schema types the chart's own values and leaves `config`
      untyped but for refusing, in any spelling, `site_signing_key_file`,
      `route_definitions_path`, `database_url`, `storefront_admin_key` and
      `storefront_admin_key_file` (D4, 03 F8); a refusal stays a refusal as `null`.
      Done: case-insensitive `patternProperties` of `false`; each object the
      templates read without a default is `required`, so a `null` removing it is
      refused naming it.
- [x] 2.4 Write `helm/charts/api-family-authority/tests/test_render.py` (standard
      library only, values passed as JSON, as `chart-render-tests.md`, "Writing one
      here", requires), called from `helm/scripts/test-render.sh`: exactly one
      init container running the migrate command over the data volume, no
      `wait-for-` container, a startup probe, and the application container stating
      its own command (`deployment-state` modified scenario "The api-family
      authority chart renders"); the pod environment holding only the two
      resolver variables; the credential mount and its derived
      `site_signing_key_file` asserted together, and a release naming no Secret
      refused naming the value; each refused key, in another spelling and as
      `null`, refused naming it; the route map rendering the document with each
      `route_id`, a disabled entry rendered disabled and every other unchanged, a
      `null` entry absent, an empty map rendering no document, mount or path, all
      three asserted together; a 21-digit `units` written as a bare integer, a
      small one as an integer and not a float, and a value that is not a digit
      string refused; a changed route changing the Deployment's checksum; and a
      ClusterIP Service with no Ingress. Break the mount once while writing the
      test and confirm it fails (`helm-render-tests.md`'s "How to write one").
      Done: 20 static render tests and 2.5's loader check, passing; the route
      mount and the credential path were each broken once and the tests
      failed.
- [x] 2.5 Load the rendered profile and route document with the API-credit
      service's own loaders through the interpreter `APICREDITS_SERVICE_PYTHON`
      names: the profile resolves through `settings_source` with the credential
      path and route path as rendered, and the document through the authority's
      `parse_route_definitions`, the 21-digit `units` loading as that exact
      integer (D9, 03 F1); without the interpreter the check reports a skip.
      Done: the check runs `apicredits_service.config` and
      `parse_route_definitions` over the rendered profile and document, the
      21-digit `units` loading exactly; `init-apicredits-service`, which `init`
      runs, and `LOADER_ENVIRONMENTS` gain the service, covered by
      `test_init_targets.py` and `test_validate_slice.py`.
- [x] 2.6 Verify: `make -C helm test-render` with the service environment present
      runs the authority's render and loader checks, none skipped; `make init`
      creates the environment; `scripts/tests/` covering `validate_slice.py`'s
      loader environments pass; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      render step runs these checks, and `e2e_credits_deal` against the Helm
      release (section 7) exercises the chart deployed.
      Confirmed: no pipeline scenario. Done: `make init-apicredits-service`;
      `make -C helm test-render` with no API-credits skip (the one skip is the
      provisioning chart's `PROVISIONING_PYTHON`); `make test-release-tooling`
      over the two suites, 155 passed.

## 3. The api-family storefront chart

Delivers D2's storefront chart, D3's pass-through and refusals, D6's Service, and
D9's storefront render and loader checks; implements `deployment-state`, "An
api-family domain deploys from the umbrella chart" (its storefront clauses), the
modified "A storefront chart trusts a deployment-supplied CA bundle", the modified "A
deployment does not wait on a service's dependencies" (its storefront scenario), and,
for this chart, "A storefront's secrets reach it through its secret overlay" and "A
storefront checks its payments access from its own container".

Touches `helm/charts/api-family-storefront/` (`Chart.yaml`, `values.yaml`,
`values.schema.json`, `templates/`, `tests/test_render.py`),
`helm/scripts/test-render.sh`, the root `Makefile` (`init-apicredits-storefront`, and
`init`), `scripts/validate_slice.py` (`LOADER_ENVIRONMENTS`).

- [x] 3.1 Write the chart, version `0.1.0`, in the bare-metal storefront chart's
      single-agent shape (D3): `config`, its `null` keys removed and its keys
      matched without regard to case, two spellings of one key refused, rendered as
      `storefront.json` in JSON syntax and mounted at `/etc/arkhai/storefront.json`;
      the overlay from `secret.secretName` mounted as `storefront.secrets.toml`;
      `XDG_CONFIG_HOME=/etc` and `ARKHAI_IDENTITY_CREDENTIAL` from
      `identity.credentialSecret` the pod's whole environment; the chart adding only
      `port` (a different stated value refused), `base_url` as the Service's URL and
      `db_path` under `persistence.mountPath` from the alias's `databaseFile`, the
      last two only where `config` states none, and deriving no registry, site or
      authority URL; the Alkahest address book and the CA bundle mounted as the
      bare-metal chart mounts them, the CA bundle deriving
      `Settlement.arkhai_payments.ca_bundle_path`, refusing another stated path and
      refusing the option without a payments section; exactly one init container
      running the alias's `commands.migrate` over the data volume; `commands.serve`
      with `--port <port>`; `Recreate`, `enableServiceLinks: false`, a
      `startupProbe` on `/health`; a ClusterIP Service with `service.type`
      configurable and no Ingress (D6); a health test pod and a payments-check test
      pod running the storefront's `check-payments --account
      <tests.paymentsAccount>` with the Deployment's image, environment,
      configuration, overlay and CA mounts and no data volume or probes, rendered
      only with a payments section and an account, both through the chart's
      `testLabels` helper.
      Done: `helm/charts/api-family-storefront/`, the bare-metal chart's
      helpers adapted; the payments check runs the alias's
      `commands.checkPayments` (design, "What implementation settled"). The
      umbrella's `api-credits-storefront` entry, off, landed here.
- [x] 3.2 The values schema types the chart's own values and leaves `config` untyped
      but for refusing, in any spelling and as `null`,
      `Settlement.arkhai_payments.api_key`, `Settlement.arkhai_payments.api_key_env`,
      every `DisputeCredential` entry, `Wallet.private_key` and `credits.admin_key`
      (D3). No schema is generated from the storefront's settings.
      Done: case-insensitive `patternProperties` of `false` at each level, the
      schema closed, the objects read without a default `required`.
- [x] 3.3 Write `helm/charts/api-family-storefront/tests/test_render.py` (standard
      library only, values as JSON), called from `test-render.sh`: exactly one init
      container running the migrate command, no `wait-for-` container, a startup
      probe (`deployment-state` modified scenario "A storefront chart renders");
      the environment holding only the two variables; each refused key, in another
      spelling and as `null`; `port`, `base_url` and `db_path` added only where
      unstated, a different port refused, a doubled spelling refused; the CA bundle
      option from a ConfigMap and from a Secret, each mount asserted with its
      derived `ca_bundle_path`, a different stated path refused naming both, the
      option refused without a payments section, neither rendered unset (the
      modified CA-bundle requirement's scenarios for this chart); the
      payments-check pod rendered only with a section and an account, with the
      mounts and no data volume; and a ClusterIP Service with no Ingress. Break the
      CA mount once and confirm the test fails.
      Done: 21 tests passing, 19 static, 3.4's loader check and "A storefront
      offers only payments"; the CA mount broken once failed its test.
- [x] 3.4 Load one rendered `storefront.json`, from values stating a credits
      service, a capacity site and a settlement mechanism, with the API-credit
      storefront's own loader and startup refusal through the interpreter
      `APICREDITS_STOREFRONT_PYTHON` names, which accepts it (`deployment-state`
      scenario "A storefront's rendered configuration is loaded"); without the
      interpreter the check reports a skip. `test-render.sh` exports
      `APICREDITS_STOREFRONT_PYTHON` from `domains/apicredits/storefront/.venv`;
      the root `Makefile` gains `init-apicredits-storefront`, which `init` runs; and
      `LOADER_ENVIRONMENTS` gains it (D9, 03 F6).
      Done: in the storefront's interpreter, `require_startable_storefront()`
      and `validate_mechanism_configuration()` accept the rendered document, and
      `utils.config` reads back the port, `base_url`, `db_path`, the credits URL,
      the capacity sites and `ca_bundle_path`; with the capacity sites removed
      the refusal fired. `init-apicredits-storefront` and `LOADER_ENVIRONMENTS`
      gain the storefront.
- [x] 3.5 Verify: `make -C helm test-render` with the storefront environment present
      runs the storefront's render and loader checks, none skipped; `make init`
      creates the environment; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      render step runs these checks, and `e2e_credits_deal` against the Helm
      release (section 7) exercises the chart deployed.
      Confirmed: no pipeline scenario. Done: `make
      init-apicredits-storefront`; `make -C helm test-render` with no
      API-credits skip; `make test-release-tooling` over the two suites, 157
      passed.

## 4. The umbrella's API-credits aliases and release images

Delivers D2's aliases and D10's release images; implements `deployment-state`, "An
api-family domain deploys from the umbrella chart" (its alias, default and published
image clauses, scenario "The defaults are rendered").

Touches `helm/Chart.yaml`, `helm/values.yaml`, `helm/values.schema.json` where it
types subchart values, `helm/tests/`, `manifests/release-components.json`, the root
`Makefile` (`build-candidate`), `domains/apicredits/compose.yml`.

- [x] 4.1 Add `api-family-authority` as `api-credits-authority` and
      `api-family-storefront` as `api-credits-storefront` to `helm/Chart.yaml`'s
      dependencies, each with its subchart's own version and an `enabled`
      condition, and raise the umbrella's version, as `package-versions.md`, "A
      version changes when its contents change", requires. In `helm/values.yaml`
      state both off, with the API-credit images (`arkhai:apicredits-service`,
      `arkhai:apicredits-storefront`, no digest), commands
      (`apicredits-service-migrate`, `uvicorn apicredits_service.main:app --host
      0.0.0.0`; `apicredits-storefront-migrate`, `apicredits-storefront serve --host
      0.0.0.0`), ports 8082 and 8000, the storefront's `databaseFile`, the
      credential Secret names, and comments saying what each value is (D2).
      `helm/tests/test_subchart_pins.py`, `test_default_images.py` and
      `test_image_overlay.py` pass unchanged in shape; a render test asserts the
      defaults render nothing of either alias and that each alias enabled renders
      its role.
      Done: the aliases' values in `helm/values.yaml`, `commands.checkPayments`
      and `databaseFile: storefront.db` among them; `helm/values.schema.json`
      unchanged, each family chart's closed schema typing its alias. Render test
      `helm/tests/test_api_credit_aliases.py`; the three named tests pass, and
      `test_image_overlay.py` gains the local release deploying only the
      change's images.
- [x] 4.2 Declare `apicredits-service` and `apicredits-storefront` in
      `manifests/release-components.json`'s `images` by published and local name;
      `build-candidate` builds both beside the five, each build writing its
      revision tag; `domains/apicredits/compose.yml`'s two image lines take
      `${IMAGE_SUFFIX:-}` and its header comment names the sample app's image alone
      as not a release image (D10, 03 F7). `make check-release-components`, the
      release-components reader's tests (`scripts/tests/test_release_components.py`,
      `test_check_release_components.py`) and `build-candidate`'s dry-run test
      pass.
      Done, with each Dockerfile taking `ARG WHEELHOUSE_DIGEST` and
      `build-e2e-apicredits` dropping both builds under `RELEASE_IMAGES=1`
      (design, "What implementation settled");
      `test_image_publication_contract.py` expects seven wheelhouse images.
- [x] 4.3 Verify: `make -C helm test-render`, `make check-packaging`, the
      `scripts/tests/` suites named in 4.2, and `docker compose -f
      compose.apicredits.yml -f compose.apicredits-local.yml config` resolving
      both images with and without `IMAGE_SUFFIX`; then `change-workflow run
      pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` in the
      pipeline's API-credit lane, which runs the suffixed images; the helm kind
      deploys the aliases from section 6.
      Confirmed: those two scenarios, none added. Done: `make -C helm
      test-render`, `make check-packaging` and `make check-release-components`
      passed; `make test-release-tooling`, 1598 passed and 5 failed outside the
      section — four `test_publish_matrix.py` cases failing at the base too, the
      published-packages table the change index records as unowned, and a
      timeout case passing alone; the Compose configuration resolves both images
      bare and suffixed.

## 5. The sample app's local-only subchart

Delivers D8.

Touches `helm/charts/api-credits-sample-app/` (`Chart.yaml`, `values.yaml`,
`values.schema.json`, `templates/`, `tests/test_render.py`), `helm/Chart.yaml`,
`helm/values.yaml`, `helm/scripts/test-render.sh`.

- [x] 5.1 Write the chart, version `0.1.0`: one Deployment of
      `arkhai:apicredits-sample-app` behind a Service named `sample-app` on port
      8085 in every release; its non-secret `APICREDITS_MIDDLEWARE_` and
      `APICREDITS_SAMPLE_APP_` settings rendered into a ConfigMap read through
      `envFrom`; the gated application's credential and the admin key mounted as
      files from existing Secrets, `APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE`
      and `APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE` set from the mounts; a startup
      probe on `/health`. The values comment says the gate reads only its
      environment, which `kubernetes.md`'s mounted-files rule makes deferred work
      (D8). Add it to `helm/Chart.yaml` as `api-credits-sample-app`, off in
      `helm/values.yaml`.
      Done: `helm/charts/api-credits-sample-app/`, off in `helm/values.yaml`;
      its secrets mounted by `subPath`, its admin key optional, its time source
      refused (design, "What implementation settled"); no init container and no
      Helm test pod.
- [x] 5.2 Write its render test, called from `test-render.sh`: off by default; the
      Service's fixed name and port; each `*_FILE` setting naming its mounted file,
      asserted with its mount; no secret value in the ConfigMap.
      Done: 11 static render tests; the credential mount broken once failed
      both mount tests.
- [x] 5.3 Verify: `make -C helm test-render`; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release consumes through it
      (section 7).
      Confirmed: the helm kind's `e2e_credits_deal`. Done: `make -C helm
      test-render` passed.

## 6. The local release runs API credits

Delivers D7; implements, for the API-credits storefront, "The local release rehearses
a deployment's payments interface", and the modified "Api-family stacks register
routes by document" for a Helm release.

Touches `helm/local-values.yaml`, `helm/bare-metal-release-values.yaml`,
`helm/Makefile` (`LOCAL_SECRETS`), `helm/scripts/topology-secrets.sh`,
`helm/tests/test_release_topology.py`, `scripts/tests/test_change_build_and_helm_targets.py`.

- [x] 6.1 In `helm/local-values.yaml` enable `api-credits-registry`,
      `api-credits-authority`, `api-credits-storefront` and `api-credits-sample-app`
      with `persistence.retainOnUninstall: false`: the authority with the
      development stack's `weather-quota` route (`units: "100"`, the address
      `http://sample-app:8085`) and `trusted_principals` naming the storefront and
      the gated application; the storefront with `tokenseller`'s configuration from
      `domains/apicredits/storefront/storefront.credits.toml`, its registry the
      alias's Service with the alias's principal pinned, its credits service and
      capacity site the authority's Service, Alkahest on `dev-env`'s chain and
      address book, `[Settlement.arkhai_payments]` against the payments double with
      the `payments-ca-bundle` option, and `tests.paymentsAccount` the double's
      seller account; the sample app's settings naming the authority, the
      storefront and the registry by Service (D7, D8). Every value is a committed
      development value, said so in a comment.
      Done: the four blocks under one comment, the storefront `tokenseller`'s
      configuration with every host a release Service, its principal Anvil
      account 3, its listing Alkahest's alone while it rehearses the payments
      interface (D7; design, "What implementation settled"; 09 F3).
      `TOPOLOGY_ROLLOUT_ORDER` gains the four, the storefront before its
      authority.
- [x] 6.2 In `helm/bare-metal-release-values.yaml` set `enabled: false` for the four
      components (D7, 03 F3).
      Done.
- [x] 6.3 `helm/scripts/topology-secrets.sh` writes, idempotently, the storefront's
      credential Secret, its runtime overlay (Anvil account 3's wallet key and the
      payments double's seller token as `[Settlement.arkhai_payments] api_key`),
      the authority's credential Secret, the registry alias's identity Secret, and
      the sample app's credential and admin key Secret, from
      `dev-env/identities/` and the double's fixtures; `helm/Makefile`'s
      `LOCAL_SECRETS` names each, so `check-local-secrets` reports one missing. The
      release tooling test (`scripts/tests/test_change_build_and_helm_targets.py`)
      reads back the overlay's token and wallet key.
      Done: five Secrets, all in `LOCAL_SECRETS`; the sample app's holds the
      credential alone. `test_change_build_and_helm_targets.py` reads back the
      overlay, both signers and both Ed25519 credentials.
- [x] 6.4 `helm/tests/test_release_topology.py`: release 1 renders the four
      components and their expected test pods (the two health tests and the
      storefront's payments check); release 2 renders nothing of API credits; no
      new test pod carries a workload selector's labels. The storefront's render
      test loads release 1's rendered `storefront.json` with its loader (section
      3.4's interpreter).
      Done: release 1 renders the four components and their test pods, none
      carrying `app.kubernetes.io/name`; release 2 renders none; each pin equals
      what the other side states, the Ed25519 pins derived from
      `dev-env/identities/` through `APICREDITS_SERVICE_PYTHON`; the
      storefront's render test loads release 1's `storefront.json`.
- [x] 6.5 Verify: `make -C helm test-render` with the loader environments present,
      none skipped; `make test-release-tooling`; then `make -C helm deploy-local`
      after `make helm-topology-secrets` on the local cluster, every API-credits
      pod ready, the authority having applied its route, and `helm test` passing
      the new health tests and the storefront's payments check; then
      `change-workflow run pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release (section 7); the
      helm kind also runs the storefront's payments-check pod.
      Confirmed: the helm kind deploys release 1, waits for every workload,
      and runs `e2e_credits_deal` and the check pods, not the family charts'
      health-test pods (09 F1). Done: `make -C helm test-render`, the topology
      suite and `test_change_build_and_helm_targets.py` (63 passed);
      `topology-secrets` on the local cluster created every Secret.
      `deploy-local` could not run on this host's stale, wrong-platform images,
      so the deployed evidence is validation 18's helm kind (9.8).

## 7. The Helm release completes an API-credit deal

Delivers D9's Helm deal; implements `deployment-state` scenarios "The local release
completes a deal", "An operator installs API credits" and "The storefront starts
before its authority".

Touches `helm/local-values.yaml` (`e2e-tests.config`), `helm/scripts/topology-secrets.sh`
(`config-e2e-secret.yml`), `scripts/validate_slice.py` (`HELM_SCENARIOS` and its
comment), and its tests under `scripts/tests/`.

- [x] 7.1 State the API-credit scenario's settings in `e2e-tests.config`'s
      `api_credits` section — the storefront, the authority, the alias registry and
      its pin, the compute registry and its pin, and the storefront's publisher
      principal — each a release Service name or committed development value; and
      write the storefront administrator's credential into
      `arkhai-e2e-credentials`' `config-e2e-secret.yml`. The e2e-tests chart's
      schema refuses no key these need.
      Done: `e2e-tests.config.api_credits` states the storefront, both
      registries and their pins, and the publisher principal, and no authority
      setting, which no scenario reads; `lane_time` names the API-credits
      storefront and alias registry; `topology-secrets` writes
      `api_credits.storefront_admin_credential`.
      `test_release_ones_api_credit_deal_settings_are_the_release_s_own` holds
      each setting to the release.
- [x] 7.2 Add `e2e_credits_deal` to `HELM_SCENARIOS` and correct the comment above
      it, which says the charts deploy none of the API-credits services; the tests
      of `validate_slice.py`'s scenario selection pass.
      Done, with `NOT_SERVED`'s reason corrected; the scenario-selection tests
      and `test_change_build_and_helm_targets.py`, 212 passed.
- [x] 7.3 Verify: run the scenario pod alone against the local release (`helm test
      --filter name=<release>-e2e-tests-e2e-scenarios` with `scenarios.markers`
      naming `e2e_credits_deal`): discovery, a key bought, consumption to
      exhaustion, a top-up and consumption again pass, and the lane-time stage
      reports blocked; the pod exits 0. Then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release, run by the helm kind
      as a served scenario.
      Confirmed: the helm kind runs `e2e_credits_deal` as a served scenario,
      which validation 18 passed (9.8); not run in the section, for 6.5's
      images. "An operator installs API credits" is shown by that deployed
      release; "The storefront starts before its authority" rests on
      `test_a_storefront_started_before_its_credits_service_publishes_once_it_answers`,
      with `topology-up`'s order its static part (09 F1).

## 8. The documents

Delivers D12's descriptive and guidance destinations for D2–D10, written beside the
behaviour sections 1–7 proved; closeout's promotion confirms them and adds the
architecture document's sentence and the merged deltas.

Touches `docs/development/DEPLOYMENT_AND_CONFIG.md`, `docs/development/TESTING.md`,
`docs/development/VALIDATION_RUNBOOK.md`, `docs/guidance/repository/helm-charts.md`,
`chart-render-tests.md`, `service-configuration.md`, `published-packages.md`,
`migrations-at-startup.md`.

- [x] 8.1 `docs/development/DEPLOYMENT_AND_CONFIG.md`: under "Kubernetes: ConfigMap
      and Secret mounting", the two family charts, their aliases, the authority's
      profile, credential mount and refusals, and the route document with `units`
      rendered from a decimal string (D2, D4, D5); under "Storefront agents:
      pass-through configuration", the third storefront chart (D3); under
      "Release topology", release 1's API-credits components, the sample app's
      fixed Service, release 2 switching them off, the topology secrets, a route
      removed by `null` or a `helm rollback` kept by the authority, and the
      api-family storefront beside a compute storefront (D5, D7, D8); under
      "Current limits", the API-credit storefront and service no longer named as
      chartless (D6).
      Done, in the four subsections the task names.
- [x] 8.2 `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)": the Helm release serves `e2e_credits_deal`, blocked after the
      top-up on wall time (D9). `docs/development/VALIDATION_RUNBOOK.md`, "5.
      Optional Environment-Dependent Local Tests": the two loader environments and
      their `init-*` targets; "20. Kubernetes App Bootstrap In Mock Mode": API
      credits in the local release (D7, D9).
      Done.
- [x] 8.3 `docs/guidance/repository/helm-charts.md`: the family charts' init
      containers and startup probes in "A deployment does not wait on a service's
      dependencies"; `chart-render-tests.md`, "Where they live and how they run":
      the three charts' render and loader checks (D9);
      `service-configuration.md`, "A storefront's configuration": three storefront
      charts (D3); `published-packages.md`, "What a release comprises": seven
      release images (D10); `migrations-at-startup.md`, "The command and its
      phase": the API-credit storefront and service run as init containers in their
      family charts (D4).
      Done; `helm-charts.md` also says no release orders an api-family
      storefront after its authority, and `chart-render-tests.md` gains the
      topology test's API-credits assertions and the release tooling's
      read-backs.
- [x] 8.4 Verify: `make check-doc-citations CHANGE=chart-api-family-domains` and
      `make check-guidance`; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none; this section changes documentation only.
      Confirmed: none. Done: `make check-doc-citations` and `make
      check-guidance` passed. Three documents outside the section still calling
      the service chartless were taken into 9.9 (09 F2).

Implementation review 09's triage (sections 1–8 at `d5c1da5ab`; validation 12
passed) changed no code: the 6.1, 6.5, 7.3 and 9.8 notes (09 F1, F3); the
`deployment-state` delta's modified "Service-owned migration history" and 9.9's
corrections (09 F2); and `VALIDATION_RUNBOOK.md` §20's account of the worked
example's shared key (09 F4).

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order.
Closeout changes documentation only; a part needing a code edit returns the change to
implementation.

- [x] 9.1 **Comment hygiene.** `change-workflow check change-names
      chart-api-family-domains`, `change-workflow check task-references
      chart-api-family-domains`, and `make check-comment-hygiene`. Both workflow
      checks take the change's configured landing branch, as the pre-commit run
      does; `origin/dev` resolves in no checkout of this change and is not its
      base (19 F2).
      Done: `check change-names` and `check task-references` passed, and `make
      check-comment-hygiene` found no change or task reference. The comments the
      change added describe the current system; none names a change, review or
      migration.
- [x] 9.2 **Import placement.** Every import sections 1–8 and their review rounds
      added is module-level, or its note records why not.
      Done: `make check-local-imports
      CHANGE_BASE=feat/compose-inference-domain-stack` passed. The one import not
      at a module's top, in the authority chart's loader-check script
      (`helm/charts/api-family-authority/tests/test_render.py`, `_LOAD`), runs in
      the service's interpreter after the script clears `APICREDITS_*` and sets
      `CONFIG_DIRECTORY`, since `apicredits_service.config` resolves its settings
      at import; review 19 confirmed it.
- [x] 9.3 **Documentation compliance.** Re-check D1–D13 against the placement rules
      and the destinations 9.9 names; the deltas state current behaviour and record
      no decision history.
      Done: D1–D13 are placed as the promotion record gives them, each
      description in a `docs/development/` document, each rule in a
      `docs/guidance/repository/` file or a specification, the procedures in the
      operator handbook and the runbook. Section 8's documents describe the
      current state. The deltas lost three phrases relative to the change: the
      `api-credits` requirement's "is unchanged" and its scenario's "as before",
      and "as it does today" in the modified "Api-family stacks register routes
      by document". D12 counts four modified requirements (19 F3).
- [x] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their
      review rounds to what a later reader needs.
      Done: each note keeps its result, its evidence and its deferrals; the
      choices implementation settled moved first to `design.md`, "What
      implementation settled", and the fresh-context checks' narratives and
      handoffs, which the code and the documents now hold, were dropped.
- [x] 9.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10, remove
      the gap row "The API-credits domain cannot be deployed with Helm, and its
      images are not published" and absorb the result into the goal's current
      state; `chart-inference-domain`'s row stays. Name the update in the
      design-promotion record.
      Done: the row is removed and Goal 10's current state says the API-credits
      domain deploys from the umbrella chart over the family charts, its images
      release images, the local release completing a deal;
      `chart-inference-domain`'s row stays.
- [x] 9.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes current; add
      the two unowned rows D12 names to Goal 10's campaign — the family gate reads
      its configuration only from its environment (D8), and the api-family
      storefronts' loader refuses no unknown or secret key in a public layer (D3);
      `change-workflow check index`. Name the update in the design-promotion record.
      Done: the row `in closeout`, its notes naming the promotion and validation
      18; the two rows under Goal 10's campaign; the dependency graph and every
      other row unchanged. `change-workflow check index` passed.
- [x] 9.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=chart-api-family-domains`; `make
      check-agent-skills` only if the change touched `.agents/`, `.claude/` or
      `.codex/`.
      Done: `change-workflow run pre-archive chart-api-family-domains` ran both:
      `make check-packaging` passed every check, and `make
      check-architecture-change` reported the change owns no architecture row.
      `check-agent-skills` not run: the change touches none of the three
      directories.
- [x] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_credits_deal` and `e2e_credits_payment_deal` as the pipeline
      scenarios exercising section 1's refusal and section 4's suffixed images, and
      the helm kind's run against the Helm release — every workload ready, the
      payments checks and `e2e_credits_deal` — as the evidence for sections 2–7;
      the family charts' health-test pods are not among it, and "The storefront
      starts before its authority" rests on the storefront's integration test
      (7.3's note, 09 F1).
      Done, from validation 18 (`reviews/18-validation.md`), passed at
      `fa38cf895`; the closeout commit differs from it only in inert paths
      (`openspec/`, `docs/`). Pipeline run 49204971260 (`e2e.yml`) concluded
      success on every lane; e2e-apicredits ran `e2e_credits_deal` and
      `e2e_credits_payment_deal`, 4 passed. The helm kind
      (`.snapshot/evidence/ee6a1fb95b04973ec7ef74886ad72c242eabc2a9/helm/20261214T032315.375650Z/summary.json`)
      passed every step: every workload ready, the API-credits authority,
      storefront, registry and sample app among them, both payments checks, the
      mediation check, and the scenarios pod, 14 passed and 1 skipped, the skip
      `e2e_credits_deal`'s lane-time stage blocked on wall time, as the
      requirement says. The local kind was waived by the owner (log seq 21). The
      sections owed no `Owed by validation:` observations.
- [x] 9.9 **Promotion.** Confirm section 8's documents and write the rest:
      `docs/development/ARCHITECTURE.md`, "Deployment topology", D7's sentence as
      `design.md` gives it, the compute rule unweakened; the deltas merged into
      `openspec/specs/deployment-state/spec.md` and
      `openspec/specs/api-credits/spec.md` by the archive below; correct
      `openspec/specs/api-credits/architecture.md` (the service no longer runs
      only under Compose) and `openspec/specs/deployment-state/architecture.md`
      (the pair's upgrade order is Compose's; under Helm nothing orders it, as
      `DEPLOYMENT_AND_CONFIG.md`'s "Migrations at startup" says), and give the
      operator handbook's "Route definitions" the authority chart's `routes`
      map as the Helm way to state routes (09 F2); correct
      `openspec/specs/marketplace-identity/configuration.md`'s table of where
      each authority reads `authenticated_requests` — the API-credits service's
      Helm values are the authority chart's `config.authenticated_requests`,
      passed through into its profile, the storefront row adds the api-family
      storefront chart's `config.authenticated_requests`, and the closing
      sentence types each key only in the charts whose schemas type it, the
      family charts passing `config` through to the service's loader — and
      `openspec/specs/storefront-publication/configuration.md`'s settlement
      interval paragraph, whose storefront refusal is the only guard because
      the family storefront chart passes `config` through, not because there is
      no chart (19 F1); fill
      `design.md`'s "Design promotion record" with each D1–D13 and its location,
      D11–D13 recorded as having none. `make check-spec-index
      CHANGE=chart-api-family-domains`.
      Done: section 8's documents confirmed against the charts; written:
      `ARCHITECTURE.md`'s "Deployment topology" (D7's sentence); the `api-credits`
      companion's "Authority boundaries" (why a credential without principals is
      refused) and "Implementation composition" (the migration under Helm); the
      `deployment-state` companion's "Independently operated topology" (the
      family charts) and "The baseline and adoption" (nothing orders the pair
      under Helm); the operator handbook's "Route definitions" (the `routes`
      map); `marketplace-identity/configuration.md`'s two rows and its schema
      sentence, naming the charts whose schemas type the keys; and
      `storefront-publication/configuration.md`'s settlement interval. The
      `deployment-state` and `api-credits` specifications are the archive's to
      write. No touched capability has an `index.md`. `make check-spec-index
      CHANGE=chart-api-family-domains` passed.
- [x] 9.10 **Guidance placement.** `make check-guidance`.
      Done: the change's rules are in `docs/guidance/repository/` files spanning
      several systems, and its capability guidance edits sit beside their
      specifications; nothing moved. `change-workflow check guidance` and `make
      check-guidance` passed.
- [x] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=chart-api-family-domains`.
      Done: `make check-doc-citations CHANGE=chart-api-family-domains` passed
      before the archive and after it.
- [x] 9.12 **Archival.** `change-workflow openspec archive chart-api-family-domains
      --yes`, merging the `deployment-state` and `api-credits` deltas; strict
      validation of the merged specifications passes.
      Done: archived as `openspec/changes/archive/2026-12-13-chart-api-family-domains/`,
      merging two added and four modified requirements into `deployment-state`
      and one added into `api-credits`, none already in the permanent specs; each
      appears once, as its delta states it, and nothing else in either spec
      changed. Read against the shipped charts and service, neither spec needed
      a further correction. The index row links the archived directory;
      `change-workflow run pre-commit` validated every specification strictly.
