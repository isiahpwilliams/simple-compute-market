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
      import right after `site_identity` resolves, raising `SiteIdentityError`
      naming `site_signing_key_file` and `trusted_principals`; `main.py` is
      unchanged but for its fallback comment and warning, and `settings.toml`'s
      comment states the refusal. `migrate.py` imports only `settings_source`, so
      the migration command never reaches it. Unit:
      `tests/unit/test_identity.py` (5 cases: credential with principals absent,
      no roles, an empty role — refused; both — accepted, enabled; neither —
      accepted, not enabled), passing.
- [x] 1.2 Application integration through the service's own start, beside
      `test_the_service_refuses_to_start_on_a_setting_that_is_not_a_positive_integer`
      in `domains/apicredits/service/tests/integration/test_service_start.py`: a
      service configured with a credential and an empty `trusted_principals` exits
      naming `trusted_principals` and serves no route; with both halves it starts
      and answers a signed request; with neither it starts behind the admin-key
      gate. Each `api-credits` delta scenario is one case.
      Done, application integration in `test_service_start.py`: the refusal as
      a process of its own importing `apicredits_service.main` with a role
      naming no principal, exiting non-zero with `SiteIdentityError` naming
      `trusted_principals` — the import raises as the identity resolves, before
      the application object is built, so "serves no route" holds by
      construction rather than by a request the test makes; both halves over the
      `service` fixture, a seller's signed `list_keys` verified by the canonical
      client; neither half, the canonical `AuthorityClient` without an admin key
      refused 401 on `get_system_status` and with the configured key answered.
      The both and neither cases overlap `test_signed_authority.py`'s signed
      suite and `test_a_deployment_without_an_identity_keeps_the_shared_secret_gate`
      (which asserts the gate's middleware, not its behaviour); they are kept as
      the scenarios' cases the task asks for. `change-workflow run test-before`
      over the file at the round's base: the refusal cases failed there, the
      both and neither cases passed, as unchanged behaviour should. The unit file
      fails there at collection, as `refuse_credential_without_principals` does
      not exist.
- [x] 1.3 Verify: the service's unit and integration suites
      (`make -C domains/apicredits/service test`), then `change-workflow run
      pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` in the
      pipeline's API-credit lane, whose stack configures both halves
      (`domains/apicredits/compose.yml`), so the service still starts there.
      Confirmed: those two scenarios, and none added. Done:
      `make -C domains/apicredits/service test`, 166 passed (unit and
      application integration). `change-workflow run pre-commit` failed on two
      things outside this change, both failing on this branch's base too: `make
      test` stopped at `domains/bare_metal/provisioning/iac`'s integration suite,
      whose ledger and cleanup tests read `/proc`, which this macOS host lacks
      (82 errors, 2 failures, each `FileNotFoundError: /proc/self/fdinfo/…`); and
      the skills check reports the Codex link of the engineering-guidance-intake
      skill missing, a link the branch's committed tree lacks and this session
      may not write. Every
      other check passed: the index, tasks, spec-index, decisions,
      change-names, task-references and guidance checks, the strict OpenSpec
      validation, and `make check-repository`. (Checked with section 3's
      commit: section 1's commit recorded this evidence but left the box
      unchecked.)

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
      Done: `helm/charts/api-family-authority/`. The data volume is fixed at
      `/app/data`, not a value, because both family service images name their
      database there in their own environment (`APICREDITS_DATABASE_URL`,
      `INFERENCE_DATABASE_URL`) and `database_url` is refused. `commands.migrate`
      and `commands.serve` are lists (the container's command), `port`,
      `image.tag` and both commands required, each refusal naming its value.
      The migration mounts the profile and route document but not the
      credential, as the registry chart's does. Outside the plan: the umbrella
      renders every chart under `helm/charts/` its `Chart.yaml` does not list,
      so a chart added there with required values breaks `make -C helm
      test-render` until its alias is listed; this section therefore adds the
      `api-credits-authority` dependency entry, `enabled: false` in
      `helm/values.yaml`, and raises the umbrella to 0.9.0 (4.1 fills the
      alias's values and adds the storefront's).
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
      Done: each entry is written as one JSON object on a line (`route_id`
      first, then `capacity` with `units` printed from the digit string, then
      the other fields in key order), so no number passes through Helm's float.
      Beyond the plan, the schema's digit pattern refuses a leading zero
      (`^(0|[1-9][0-9]*)$`), which PyYAML reads as octal, and an entry stating
      its own `route_id` is refused rather than silently replaced by its key.
- [x] 2.3 The values schema types the chart's own values and leaves `config`
      untyped but for refusing, in any spelling, `site_signing_key_file`,
      `route_definitions_path`, `database_url`, `storefront_admin_key` and
      `storefront_admin_key_file` (D4, 03 F8); a refusal stays a refusal as `null`.
      Done: `patternProperties` of `false` over each key spelled
      case-insensitively; Helm's error names the key as spelled
      (`at '/config/Site_Signing_Key_File': false schema`).
      Correction, with section 3: each object whose keys the templates read
      without a default (`image`, `identity` and its `credentialSecret`,
      `service`, `persistence`) is now `required`, with the keys the templates
      read, so a `null` removing one is refused naming it rather than failing
      in a template with a nil pointer; `commands`, `config` and `routes`,
      which the templates read through a default, stay removable.
      `test_render.py` gains that case (20 static tests).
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
      Done, 19 static render tests and 2.5's loader check, passing: beside the
      plan's cases, the profile's pass-through with its nulls removed and hex
      identifiers as strings, a missing command, port or tag refused naming it,
      a value the chart does not read refused (the schema is closed at the top
      level, so a misspelled `routes` or `persistence` is not dropped
      silently), persistence's four modes, and the health pod's labels. The route mount and, separately,
      the credential's `path` were broken once each while writing; the route
      helper and the credential helper each failed, and were restored.
- [x] 2.5 Load the rendered profile and route document with the API-credit
      service's own loaders through the interpreter `APICREDITS_SERVICE_PYTHON`
      names: the profile resolves through `settings_source` with the credential
      path and route path as rendered, and the document through the authority's
      `parse_route_definitions`, the 21-digit `units` loading as that exact
      integer (D9, 03 F1); without the interpreter the check reports a skip.
      Done: the check imports the service's `apicredits_service.config` over the
      rendered profile — the credential's path, the resolved route path, the
      admission settings and the time source through its accessors, and
      `trusted_principals` resolved by
      `market_site.identity.resolve_trusted_principals` — and runs
      `arkhai_api_authority.routes.parse_route_definitions` over the rendered
      document, the 21-digit `units` loading as that integer. It stops short of
      `apicredits_service.identity`, which reads the credential no render
      mounts; that the service starts on the release is the Helm deal's
      evidence. `init-apicredits-service` runs the project's `make
      install` (its `reinit`), as the service's Makefile has no `init`.
      `scripts/tests/test_init_targets.py` and `test_validate_slice.py` cover the
      target, the loader environment's preflight, and its reinstall step.
      `helm/scripts/test-render.sh` exports `APICREDITS_SERVICE_PYTHON` from
      `domains/apicredits/service/.venv` as it exports the others; the root
      `Makefile` gains `init-apicredits-service` (building the environment as
      `init-storefront` does, after `dist-ci`), which `init` runs; and
      `scripts/validate_slice.py`'s `LOADER_ENVIRONMENTS` gains it, so Helm
      validation reinstalls the environment and its render step runs the check
      (03 F6).
- [x] 2.6 Verify: `make -C helm test-render` with the service environment present
      runs the authority's render and loader checks, none skipped; `make init`
      creates the environment; `scripts/tests/` covering `validate_slice.py`'s
      loader environments pass; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      render step runs these checks, and `e2e_credits_deal` against the Helm
      release (section 7) exercises the chart deployed.
      Confirmed: no pipeline scenario; the helm kind's render step, and its
      `e2e_credits_deal` once sections 6 and 7 enable the alias. Done: `make
      init-apicredits-service` created the environment; `make init` as a whole
      was not run, as it also updates submodules and every other role's
      environment, and `test_init_targets.py` holds that it runs the target; `make -C
      helm test-render` passed with the service environment present, the
      authority's checks run and none of its own skipped (the one skip line is
      the provisioning chart's `PROVISIONING_PYTHON`, whose environment this
      checkout lacks and Helm validation does not reinstall); `make
      test-release-tooling` over `test_validate_slice.py` and
      `test_init_targets.py`, 155 passed. `change-workflow run pre-commit`
      failed only as section 1's did (the bare-metal IaC suite's `/proc` tests
      on macOS, which stop `make test` before its later targets, and the
      skills check's missing Codex link); every other check passed, `make
      check-repository` included.
      Handoff: a chart added under `helm/charts/` must be listed in
      `helm/Chart.yaml` in the same commit, or the umbrella renders it with no
      values. Both family charts are closed at the top level
      (`additionalProperties: false`), so an alias passing a value the chart
      does not type (4.1's) must add it to the chart's schema. 4.1's umbrella
      version raise is already made (0.9.0).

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
      helpers adapted (case-folded key lookup, the doubled-spelling refusal,
      `dropNulls`, the CA bundle's derivation and refusals, one environment and
      mount set shared by the migration, the application and the payments
      check). `commands.migrate`, `commands.serve`, `port`, `image.tag`,
      `databaseFile` (where `config` states no `db_path`) and
      `identity.credentialSecret.name` are required, each refusal naming its
      value. Beyond the plan: the payments check's command is the alias's
      `commands.checkPayments` list, with `--account <account>` appended, so
      the chart names no domain's executable; a `config.port` that is not a
      number is refused; and `databaseFile` is a file name, the schema
      refusing a `/`. The umbrella's `api-credits-storefront` dependency, off,
      is listed in this section, as 2.1's handoff requires.
- [x] 3.2 The values schema types the chart's own values and leaves `config` untyped
      but for refusing, in any spelling and as `null`,
      `Settlement.arkhai_payments.api_key`, `Settlement.arkhai_payments.api_key_env`,
      every `DisputeCredential` entry, `Wallet.private_key` and `credits.admin_key`
      (D3). No schema is generated from the storefront's settings.
      Done: `patternProperties` of `false`, each key spelled
      case-insensitively at each level, and the schema closed at the top level
      and in each of the chart's own objects, as the authority's is. Each
      object whose keys the templates read without a default (`image`,
      `service`, `identity` and its `credentialSecret`, `secret`,
      `alkahestAddressBook`, `persistence`) is `required`, with its keys as the
      bare-metal chart's schema requires them, so a `null` removing one is
      refused naming it rather than failing in a template with a nil pointer
      (the fresh-context check found the template failure); `commands`,
      `caBundle`, `tests` and `config`, which the templates read through a
      default, stay removable, so an overlay may unset a CA bundle's source
      with `null`.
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
      Done, 21 tests passing: 19 static render tests, 3.4's loader check, and
      "A storefront offers only payments" for this chart (Wallet, Chains and
      Alkahest removed by `null`, the payments section and CA bundle rendered,
      no RPC setting, and the document loaded as 3.4 loads it). Beside the
      plan's cases: the overlay's mount and volume and its absence; the Alkahest
      address book's mount and volume, in the payments-check pod too; a
      missing required value refused naming it, `commands.checkPayments`
      among them, and a `databaseFile` holding a `/`; a chart-level object
      removed by `null` refused naming it; a misspelled top-level value
      refused; a `null` removing its key at depth and inside a list element,
      and a removed `port`, `base_url` or `db_path` rendering as the release's
      ("An overlay removes a value the release knows"); a stated `base_url`
      and `db_path` kept; persistence's four modes; and the health pod's
      labels. The CA mount's directory was changed once while writing; the CA
      test failed, and the helper was restored.
- [x] 3.4 Load one rendered `storefront.json`, from values stating a credits
      service, a capacity site and a settlement mechanism, with the API-credit
      storefront's own loader and startup refusal through the interpreter
      `APICREDITS_STOREFRONT_PYTHON` names, which accepts it (`deployment-state`
      scenario "A storefront's rendered configuration is loaded"); without the
      interpreter the check reports a skip. `test-render.sh` exports
      `APICREDITS_STOREFRONT_PYTHON` from `domains/apicredits/storefront/.venv`;
      the root `Makefile` gains `init-apicredits-storefront`, which `init` runs; and
      `LOADER_ENVIRONMENTS` gains it (D9, 03 F6).
      Done: the check writes the rendered document as `arkhai/storefront.json`
      under a temporary `XDG_CONFIG_HOME`, strips every `APICREDITS_STOREFRONT_`
      variable, and in the storefront's interpreter runs the two checks the
      storefront's startup runs over its configuration before its signer,
      `startup_refusal.require_startable_storefront()` and
      `settlement_composition.validate_mechanism_configuration()`, then reads
      back the
      port, `base_url`, `db_path`, the credits service URL, the capacity sites
      and the derived `ca_bundle_path` through `utils.config`. The storefront's
      packaged `settings.toml` sits beneath the document and states a
      `credits.service_url` of its own, so the check asserts the rendered URL
      is the one read rather than relying on the refusal to see it; with the
      capacity sites removed from the values the refusal fired
      (`[capacity.sites] must define explicit trusted site IDs`), so the check
      can fail. The values enable payments beside Alkahest, so their priority
      names both mechanisms, as the mechanism validation requires (the
      fresh-context check found the first draft's priority missing
      `arkhai.payments.v1` and that validation not run). It stops short of
      the signer and the database, which need the credential and the overlay
      no render mounts. `init-apicredits-storefront`
      runs the project's `make init`; `test_init_targets.py` and
      `test_validate_slice.py` gain its cases.
- [x] 3.5 Verify: `make -C helm test-render` with the storefront environment present
      runs the storefront's render and loader checks, none skipped; `make init`
      creates the environment; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none in the pipeline, which deploys no chart. The helm kind's
      render step runs these checks, and `e2e_credits_deal` against the Helm
      release (section 7) exercises the chart deployed.
      Confirmed: no pipeline scenario; the helm kind's render step, and
      `e2e_credits_deal` once sections 6 and 7 enable the alias. Done: `make
      init-apicredits-storefront` created the environment (`make init` as a
      whole not run, as in 2.6); `make -C helm test-render` passed, both family
      charts' checks run and none of theirs skipped (the one skip line is
      still the provisioning chart's); `make test-release-tooling` over
      `test_validate_slice.py` and `test_init_targets.py`, 157 passed.
      `change-workflow run pre-commit` failed only as sections 1 and 2's did
      (the bare-metal IaC suite's `/proc` tests on macOS, which stop `make
      test` before its later targets, and the skills check's missing Codex
      link); every other check passed, `make check-repository` included.
      Handoff: both aliases are listed, off; 4.1 states their values. The
      storefront alias must state `commands.checkPayments` too
      (`apicredits-storefront check-payments`), or a release with a payments
      section and `tests.paymentsAccount` is refused naming it.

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
      Done: both dependency entries and the umbrella's 0.9.0 were made in
      sections 2 and 3 (2.1's note); this section states the aliases' values in
      `helm/values.yaml`, the storefront's `commands.checkPayments`
      (`apicredits-storefront check-payments`) among them, as 3.1's chart
      requires, and `databaseFile: storefront.db`, the path the API-credit
      lanes' configuration names. `helm/values.schema.json` is not changed: it
      types only some subcharts' values (not `dev-env` or
      `validate-contracts`), leaves the umbrella's other keys open, and each
      family chart's own closed schema types its alias's values. The render
      test is `helm/tests/test_api_credit_aliases.py`, run by
      `test-render.sh`: the defaults render no document of either alias; each
      enabled with the umbrella's values alone renders its Deployment,
      ConfigMap, PVC, Service and health pod with the umbrella's image,
      commands, port and Secret, the authority's credential at
      `/run/secrets/arkhai/api-credits-authority/credential`, and the
      storefront's document holding only the port, `base_url` and `db_path`;
      and the storefront's payments check runs the alias's command. The three
      named tests pass unchanged; `test_image_overlay.py` gains one case, the
      local release with both aliases enabled deploying only the change's
      images.
- [x] 4.2 Declare `apicredits-service` and `apicredits-storefront` in
      `manifests/release-components.json`'s `images` by published and local name;
      `build-candidate` builds both beside the five, each build writing its
      revision tag; `domains/apicredits/compose.yml`'s two image lines take
      `${IMAGE_SUFFIX:-}` and its header comment names the sample app's image alone
      as not a release image (D10, 03 F7). `make check-release-components`, the
      release-components reader's tests (`scripts/tests/test_release_components.py`,
      `test_check_release_components.py`) and `build-candidate`'s dry-run test
      pass.
      Done, with two consequences of declaring them the plan did not name.
      A declared image installing the wheelhouse must record its digest
      (`test_image_publication_contract.py`, followed through
      `build-candidate`), so both Dockerfiles take `ARG WHEELHOUSE_DIGEST`
      before copying `.dist/` and label the runtime stage before its
      cross-stage copy, as the bare-metal storefront's does, and both build
      targets pass the digest; that test's expected set of wheelhouse images
      grows from five to seven. And a lane on release images builds none of
      them (`test_release_images.py`), so `build-e2e-apicredits` now drops both
      builds under `RELEASE_IMAGES=1`, as it drops the registry's. Both build
      targets now write the revision tag a bare build writes, so
      `test_change_build_and_helm_targets.py` holds them with the other release
      images the root builds rather than with the sample app's (the
      fresh-context check found that test failing). The images
      were not built in this session: the edits are the bare-metal
      storefront's lines, and `make -n` over `build-candidate` and the lanes
      holds the commands; a validation's build exercises them.
- [x] 4.3 Verify: `make -C helm test-render`, `make check-packaging`, the
      `scripts/tests/` suites named in 4.2, and `docker compose -f
      compose.apicredits.yml -f compose.apicredits-local.yml config` resolving
      both images with and without `IMAGE_SUFFIX`; then `change-workflow run
      pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` in the
      pipeline's API-credit lane, which runs the suffixed images; the helm kind
      deploys the aliases from section 6.
      Confirmed: those two scenarios, none added. The lane's Compose files now
      name both images with `${IMAGE_SUFFIX:-}`, so its release-image mode runs
      a candidate's; the pipeline's build mode leaves the suffix empty, as
      before, and no lane was run in this session. Done: `make -C helm
      test-render` passed (the alias test run; the one skip line still the
      provisioning chart's); `make check-packaging` passed; `make
      check-release-components` passed; `make test-release-tooling`, the whole
      suite, 1598 passed, 22 skipped and 5 failed, none this section's: four
      cases of `test_publish_matrix.py`'s internal-dependency table, which fail
      the same at the round's base (`change-workflow run test-before`), and
      `test_validate_slice.py`'s credential-helper timeout case, which passes
      run alone; the suites 4.2 names and `test_image_publication_contract.py`,
      `test_release_images.py` and `test_change_build_and_helm_targets.py`
      among those passing (4 of `test_release_bom.py`'s skipped: the helm on
      PATH, v4.3.1, is not `.helm-version`'s v4.3.0);
      `docker compose -f compose.apicredits.yml -f
      compose.apicredits-local.yml config` resolves `arkhai:apicredits-service`
      and `arkhai:apicredits-storefront` bare without `IMAGE_SUFFIX` and with
      it suffixed, the sample app's bare in both.
      `change-workflow run pre-commit` failed only as sections 1–3's did (the
      bare-metal IaC suite's `/proc` tests on macOS, and the skills check's
      missing Codex link); because `make test` stops at the first, its later
      targets, `test-release-tooling` among them, did not run there, and the
      whole suite was run on its own as above. Every other check passed, `make
      check-repository` included.
      Handoff: section 6 enables the aliases in `helm/local-values.yaml`; the
      umbrella's values already state everything but each release's `config`,
      `routes`, `secret`, `caBundle` and `alkahestAddressBook`.
      `published-packages.md`'s count of release images becoming seven is
      closeout's (D12). Left for triage: `test_publish_matrix.py`'s four
      failing cases (`published-packages.md`'s internal-dependency table
      behind the `api-selling`, `inference-storefront` and API-credit
      projects' dependencies), failing on the round's base and outside this
      change's plan.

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
      Done: `helm/charts/api-credits-sample-app/`, listed in `helm/Chart.yaml`
      and off in `helm/values.yaml` with its image restated, as the lane
      doubles' are (the umbrella's 0.9.0 raise already covers it). `settings`
      is a map from variable name to string, its `null` entries removed; the
      schema admits only names under the two prefixes and refuses the two
      credentials and their `_FILE` forms, the time control's token,
      `APICREDITS_SAMPLE_APP_PORT` (the Service fixes 8085), and
      `APICREDITS_SAMPLE_APP_TIME_SOURCE`: the chart mounts no control token,
      which the app requires under injected time, so it runs on wall time, the
      release's (the fresh-context check found an injected source admitted
      and the pod then failing at start). The two `_FILE`
      settings are rendered into the ConfigMap beside the others, derived from
      the mounts, so the container has no `env` entry at all. Each secret is
      mounted by `subPath`, which the plan did not say: the gate `lstat`s a
      `_FILE` path and refuses anything but a regular file, and a Secret
      volume presents each key as a symbolic link. Beyond the plan, the admin
      key is optional (`adminKeySecret.name` empty mounts nothing and sets no
      setting): the authority the chart's release runs verifies signed
      requests and reads no administrator key, so a signing gate needs none;
      a release naming no credential Secret is refused naming the value. No
      init container (the app has no state) and no Helm test pod, as 6.4
      expects none.
- [x] 5.2 Write its render test, called from `test-render.sh`: off by default; the
      Service's fixed name and port; each `*_FILE` setting naming its mounted file,
      asserted with its mount; no secret value in the ConfigMap.
      Done, 11 static render tests in
      `helm/charts/api-credits-sample-app/tests/test_render.py`, run by
      `test-render.sh`'s `charts/*/tests/test_render.py` loop: off by default;
      enabled, one Deployment and the ClusterIP Service `sample-app` on 8085
      whose selector is the pod template's labels,
      `enableServiceLinks: false`, a startup probe on `/health`, no command,
      init container or Ingress; the ConfigMap read through `envFrom`, its data
      exactly the stated settings and the credential's `_FILE`; each `_FILE`
      setting, its `subPath` mount and its Secret volume asserted together, the
      admin key's all present when named and all absent when not; each secret
      setting and the port refused naming it, so none reaches the ConfigMap;
      the time source refused; a name outside the prefixes refused; a `null` setting removed; a release
      naming no credential Secret refused naming it; and the chart alone naming
      its Service `sample-app`. The credential's mount path was broken once
      while writing; both mount tests failed, and it was restored.
- [x] 5.3 Verify: `make -C helm test-render`; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release consumes through it
      (section 7).
      Confirmed: no pipeline scenario; the helm kind's `e2e_credits_deal`
      once sections 6 and 7 enable it. Done: `make -C helm test-render`
      passed (the one skip line still the provisioning chart's), the sample
      app's 11 tests among the rest; `helm/tests/test_subchart_pins.py`,
      `test_default_images.py` and `test_image_overlay.py` pass with the new
      dependency. `change-workflow run pre-commit` failed only as sections
      1–4's did (the bare-metal IaC suite's `/proc` tests on macOS, which stop
      `make test`, and the skills check's missing Codex link); every other
      check passed, `make check-packaging` and `make check-repository`
      included. That the `subPath` mounts satisfy the gate's regular-file
      check is shown only by a deployed pod: 6.5's deployment and section 7's
      deal. The chart's comments name `helm/local-values.yaml` as enabling it
      and its route as registering `http://sample-app:8085`, which section 6
      makes true in this round's next commit.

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
      Done: the four blocks follow the registry's in `helm/local-values.yaml`
      under one comment saying every value is a committed development value.
      The authority trusts the storefront's `eip191` principal (Anvil account
      3) and the gated application's `ed25519` principal, its route
      `weather-quota` on pool `default` with `units: "100"`, the address and
      OpenAPI document on `http://sample-app:8085`. The storefront is
      `tokenseller`'s configuration with every host a release Service: the
      alias registry (`arkhai-node-operator-api-credits-registry:8080`, pinned
      to `registry-api-credits`, account 4), the authority as credits service
      and capacity site (pinned to the service's committed principal),
      `dev-env`'s chain and address book (the `dev-env` ConfigMap at
      `/etc/arkhai/alkahest`), the payments double with the CA bundle option,
      and `tests.paymentsAccount` the double's seller account. Differences from
      the plan: the storefront's principal and wallet are Anvil account 3, the
      same account as the compute registry's signer, as the Compose stack's
      `tokenseller` is — one principal per role within each domain, and no
      registry reads the other domain's listings; the sample app states no
      administrator key (5.1's optional key). Following D7 rather than
      departing from it: the offer states no payment clause, so the listing
      offers Alkahest alone, as Bob's does in the same release; D7, this task
      and "The local release rehearses a deployment's payments interface" ask
      for the payments section, the CA option, the double's token and the
      payments check, not a payment listing. It is a third shape beside
      Compose's: the domain's Compose stack turns payments off, and its lane
      publishes a payment clause (09 F3).
      `helm/Makefile`'s `TOPOLOGY_ROLLOUT_ORDER`, which only `topology-up`'s
      restarts read (`deploy-local` waits through `helm upgrade --wait`),
      gains the four components, since a render test holds it to every
      Deployment: the alias after the compute registry, then the API-credits
      storefront before its authority — the delta forbids ordering the
      storefront after the authority, and the first draft did, which the
      fresh-context check found — and the sample app last; the authority
      fetches nothing from the sample app, whose OpenAPI address is listing
      metadata only, so restarting it after the authority cannot stall.
- [x] 6.2 In `helm/bare-metal-release-values.yaml` set `enabled: false` for the four
      components (D7, 03 F3).
      Done, with its header naming the API-credits domain among release 1's.
- [x] 6.3 `helm/scripts/topology-secrets.sh` writes, idempotently, the storefront's
      credential Secret, its runtime overlay (Anvil account 3's wallet key and the
      payments double's seller token as `[Settlement.arkhai_payments] api_key`),
      the authority's credential Secret, the registry alias's identity Secret, and
      the sample app's credential and admin key Secret, from
      `dev-env/identities/` and the double's fixtures; `helm/Makefile`'s
      `LOCAL_SECRETS` names each, so `check-local-secrets` reports one missing. The
      release tooling test (`scripts/tests/test_change_build_and_helm_targets.py`)
      reads back the overlay's token and wallet key.
      Done: `arkhai-api-credits-registry-identity` (account 4) and
      `arkhai-api-credits-identity` (account 3) through the script's
      `credential` helper; `arkhai-api-credits-runtime` holds
      `storefront.secrets.toml`, the wallet key and the payments key; the
      authority's `arkhai-api-credits-service-identity` and the sample app's
      `arkhai-api-credits-sample-app` hold the committed Ed25519 credentials
      under `dev-env/identities/`, which `helm/Makefile` passes as two file
      inputs beside the two account numbers. Differences from the plan: the
      overlay's table is `[settlement.arkhai_payments]`, lower case, the
      spelling of the domain's Compose overlay and of its storefront's
      configuration, where the compute storefronts' overlays capitalise it;
      the sample app's Secret holds the credential alone (6.1). All five
      Secrets are in `LOCAL_SECRETS`. The release tooling test
      (`scripts/tests/test_change_build_and_helm_targets.py`, a unit test of
      the script against fake `cast` and `kubectl`) reads back the third
      overlay's wallet key and payments token beside the other two, and a new
      test reads back the two signers' keys and the two Ed25519 credentials;
      `LOCAL_SECRETS` naming each Secret is held by the topology test's
      existing `test_topology_secrets_creates_every_secret_both_releases_read`,
      which requires the Secrets created, referenced and checked to be one
      set.
- [x] 6.4 `helm/tests/test_release_topology.py`: release 1 renders the four
      components and their expected test pods (the two health tests and the
      storefront's payments check); release 2 renders nothing of API credits; no
      new test pod carries a workload selector's labels. The storefront's render
      test loads release 1's rendered `storefront.json` with its loader (section
      3.4's interpreter).
      Done, static render tests: release 1 renders the four components'
      workloads and the test pods `api-credits-registry-smoke-test`, the
      authority's and the storefront's health tests and the storefront's
      payments check, none carrying `app.kubernetes.io/name`; release 2
      renders none of them; release 1's components name each other by
      Service, each pin equal to the principal the other side states; and
      the Ed25519 pins — the authority's trust of the gated application, the
      storefront's credits and capacity pins, the sample app's authority
      principal — are the public halves derived from the committed
      credentials under `dev-env/identities/`, through the service's loader
      environment (`APICREDITS_SERVICE_PYTHON`; a missing environment prints
      a skip, which validation's render step refuses). The `eip191` pins of
      Anvil accounts 3 and 4 are not derived by a test: they are held to the
      addresses the components state, and to the accounts `topology-secrets`
      signs with, only by the published Anvil addresses written in both. The payments-fixtures test
      covers the API-credits storefront's settlement section and account.
      The topology test's Bob checks now name `charts/storefront/...`, since a
      bare `storefront/templates/...` also matched the api-family storefront.
      The storefront's render test loads release 1's rendered
      `storefront.json` with its loader. The sample app's render test gains
      release 1 running it with its credential Secret and release 2 running
      none. `test-render.sh`'s retained render enables the authority and the
      storefront, so its PVC check covers both data volumes, and its local
      render no longer forces the alias on, as local values now do.
      Left for section 8 (the fresh-context check found the description
      documents now stale): `DEPLOYMENT_AND_CONFIG.md`'s "both storefronts'
      runtime overlays" (now three) and its restart order; and
      `chart-render-tests.md`'s release-tooling bullet and its account of the
      topology test's loader environments, which now include
      `APICREDITS_SERVICE_PYTHON`.
- [x] 6.5 Verify: `make -C helm test-render` with the loader environments present,
      none skipped; `make test-release-tooling`; then `make -C helm deploy-local`
      after `make helm-topology-secrets` on the local cluster, every API-credits
      pod ready, the authority having applied its route, and `helm test` passing
      the new health tests and the storefront's payments check; then
      `change-workflow run pre-commit chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release (section 7); the
      helm kind also runs the storefront's payments-check pod.
      Confirmed: no pipeline scenario; the helm kind (`make validate-helm`)
      deploys release 1 from the change's own images, waits for every
      workload ready, and runs by name the scenario pod (`e2e_credits_deal`
      once section 7 lists it) and the check pods, the API-credits
      storefront's payments check among them; it runs neither family chart's
      health-test pod, which no validation step selects (09 F1). Done: `make -C helm
      test-render` passed with both API-credits loader environments present,
      the one skip line still the provisioning chart's; the topology suite,
      the storefront's and the sample app's render tests among it, passed
      again after the rollout fix; `make test-release-tooling
      TESTS=scripts/tests/test_change_build_and_helm_targets.py`, 63 passed.
      `make -C helm topology-secrets CHANGE=chart-api-family-domains` on the
      local cluster created the namespace `validate-chart-api-family-domains`
      and every Secret, ConfigMap and volume, the five new Secrets among them.
      The deployment did not come up, and not for a reason in this section:
      `make -C helm deploy-local` runs the bare `arkhai:*` tags, and this
      machine's were built four days earlier from another tree — the
      registry's image has no `registry-migrate` (its init container failed
      with "executable file not found"), and the API-credits images are
      `amd64` on an `arm64` node ("no match for platform in manifest"). Only
      `dev-env` and the lane doubles, built here, ran. Rebuilding every image
      is the helm kind's own first step, so the deployed evidence the plan
      asks for — every API-credits pod ready, the authority's route applied,
      the payments check passing, and the `subPath` mounts satisfying the
      gate's regular-file check (5.3) — is the helm kind's to gather in this
      round's validation; the health-test pods are not among what it runs.
      The release was uninstalled and the namespace deleted.
      `change-workflow run pre-commit` failed only as sections 1–5's did (the
      bare-metal IaC suite's `/proc` tests on macOS, which stop `make test`,
      and the skills check's missing Codex link); `make check-packaging`,
      `make check-repository` and the strict OpenSpec validation passed.
      The fresh-context check found the rollout order above, two notes that
      overstated (6.3's `LOCAL_SECRETS` test, 6.4's derived pins, both
      corrected), a `test-render.sh` comment that no longer named every use of
      the service's environment, and an empty values file the storefront's
      release-loader test passed for nothing, all fixed; and the stale
      documents, left for section 8 as 6.4's note says.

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
      Done: `e2e-tests.config.api_credits` in `helm/local-values.yaml` states
      the storefront, the alias registry and
      its pin (`registry-api-credits`, account 4), the compute registry and
      its pin (`global.registryIdentity`, `registry-a`), and the storefront's
      publisher principal and administrator scheme. Each pin is stated rather
      than named by a `_setting` field, since the scenario reads
      `API_CREDITS.*` directly. `topology-secrets` writes
      `api_credits.storefront_admin_credential`, account 3's key, into
      `config-e2e-secret.yml`. Differences from the plan: no authority
      setting — the plan names one, as the Compose lane's profile states
      `service_url`, but no scenario reads it, so the release states none;
      and the release's `lane_time` names the API-credits storefront and the
      alias registry as wall-time parties beside Bob's storefront, the
      provisioning service and the registry, since `deal-scenarios.md` has a
      run's session fail naming a party on another time source and the deal
      now reaches them (the fresh-context check found them unnamed). Their
      URLs and pins are the `api_credits` section's settings, the storefront
      administrator's credential and the registry's administrator key the
      e2e-secret profile's (the alias layers the registry's secret profile).
      Not named: the authority, whose release configuration names no
      administrator to read its status, and the sample app, whose control
      token, like the doubles', is in no Secret the pods mount.
      A new static render test,
      `test_release_ones_api_credit_deal_settings_are_the_release_s_own` in
      `helm/tests/test_release_topology.py`, reads the `API_CREDITS` setting
      names the API-credit scenarios' sources ask `lane_setting` for (the
      payment deal's among them, which the release does not run), and holds
      each to the e2e-tests profile or, the credential alone, the secret
      profile; each URL to the Service the release renders; and each pin to
      the identity its component states (the storefront's document, each
      registry's rendered profile). Stating the compute registry as
      `registry-b` failed it, and the value was restored. The deal's `BUYER`
      settings are the shared helm profile's and the secret profile's, which
      existing topology tests hold; this test does not. The lane-time test,
      `test_the_local_release_s_lane_time_names_its_services_on_wall_time`,
      now keys parties by name, resolves each `_setting` across the helm and
      e2e-tests profiles, and holds the two new parties' URLs and pins to the
      release's. In `scripts/tests/test_change_build_and_helm_targets.py`, the
      API-credits test added in 6.3 now also reads the secret's
      `api_credits.storefront_admin_credential` back as account 3's key, and
      the lane-time credentials test expects that key among those the
      parties name.
- [x] 7.2 Add `e2e_credits_deal` to `HELM_SCENARIOS` and correct the comment above
      it, which says the charts deploy none of the API-credits services; the tests
      of `validate_slice.py`'s scenario selection pass.
      Done: the comment now says the release runs the API-credits domain and
      the deal reports its lane-time stage blocked on wall time; it keeps
      saying the charts deploy no second compute storefront and registry,
      none of the bare-metal services, and no Mailpit. Beyond the plan,
      `NOT_SERVED`, the reason a scenario is reported not run, no longer says
      the release has no settlement mechanism, which the local release's
      Alkahest and payments made false. The scenario-selection
      unit tests (`scripts/tests/test_validate_slice.py`) expect the deal in
      the overlay's markers and no longer among the scenarios not run; the
      all-scenarios selection is unchanged, the deal being a pipeline marker
      already. `make test-release-tooling` over that suite and
      `test_change_build_and_helm_targets.py`: 212 passed.
- [x] 7.3 Verify: run the scenario pod alone against the local release (`helm test
      --filter name=<release>-e2e-tests-e2e-scenarios` with `scenarios.markers`
      naming `e2e_credits_deal`): discovery, a key bought, consumption to
      exhaustion, a top-up and consumption again pass, and the lane-time stage
      reports blocked; the pod exits 0. Then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: `e2e_credits_deal` against the Helm release, run by the helm kind
      as a served scenario.
      Confirmed: the helm kind runs `e2e_credits_deal` as a served scenario
      from this commit on. Not run here: the scenario pod needs release 1
      deployed, which this machine's images cannot do (6.5's note), so the
      deal's stages — discovery, a key bought, consumption to exhaustion, a
      top-up, consumption again, the lane-time stage blocked and the pod
      exiting 0 — are this round's helm validation's to show, and the
      section's own evidence is static: 7.1's render test and 7.2's
      selection tests. The scenario reaches the sample app at
      `http://sample-app:8085`, the address the route registers, which the
      sample app's fixed Service name makes resolvable from the scenario pod
      in the release's namespace. "An operator installs API credits", one of
      the `deployment-state` scenarios this section's heading names, is
      likewise shown only by a deployed release, this round's helm
      validation; here only its static parts are: the release's values and
      Secrets (section 6's tests). "The storefront starts before its
      authority" is not staged by the helm kind, which installs release 1 in
      one `helm upgrade`: its evidence is the storefront's integration test
      `test_a_storefront_started_before_its_credits_service_publishes_once_it_answers`
      (`domains/apicredits/storefront/tests/integration/test_derived_listings.py`),
      with `topology-up`'s order (6.1) its static part (09 F1).
      `change-workflow run pre-commit` failed only as sections 1–6's did (the
      bare-metal IaC suite's `/proc` tests on macOS, and the skills check's
      missing Codex link). The fresh-context check found the unnamed
      lane-time parties, an unread setting, the `e2e-tests.config` comment no
      longer true of the `api_credits` section, `NOT_SERVED`'s stale reason,
      and notes overstating the new test's reach and crediting 6.3 with this
      section's assertion; all fixed above. Left for section 8:
      `chart-render-tests.md`'s account of the topology test and the release
      tooling read-backs gains the deal-settings test and the secret's
      `api_credits` entry.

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
      Done: "Kubernetes: ConfigMap and Secret mounting" gains three bullets —
      the family charts and their aliases, the authority's profile, credential
      mount, refusals and the service's own refusal of a credential without
      trusted principals, and the route map with `units` as a decimal string,
      a route withdrawn by `enabled: false`, a `null` or a `helm rollback`
      leaving the authority serving it. "Storefront agents: pass-through
      configuration" ends with the api-family storefront. "Release topology"
      gains release 1's API-credits paragraph (the four components, the
      api-family storefront beside a compute storefront without sharing a
      site, the sample app's fixed Service and its environment-only gate,
      release 2 switching them off), and its existing text now says the
      compute storefronts settle with the double and the API-credits
      storefront is configured the same way, the lane-time parties include
      the API-credits storefront and registry, `topology-secrets` writes the
      payments key into every storefront's overlay and the domain's Secrets,
      and `topology-up` restarts the authority after its storefront (the
      handoffs of 6.4 and 7.3). "Current limits" names the inference services
      as chartless and the sample app's environment-only settings.
- [x] 8.2 `docs/development/TESTING.md`, "4. System Integration Tests
      (End-to-End)": the Helm release serves `e2e_credits_deal`, blocked after the
      top-up on wall time (D9). `docs/development/VALIDATION_RUNBOOK.md`, "5.
      Optional Environment-Dependent Local Tests": the two loader environments and
      their `init-*` targets; "20. Kubernetes App Bootstrap In Mock Mode": API
      credits in the local release (D7, D9).
      Done: TESTING.md's Helm validation paragraph describes the served deal
      and its blocked lane-time stage, and its lane-time paragraph the two new
      parties and the authority's and sample app's absence. The runbook's §5
      gives the loader environments and their `init-*` targets; §20, the
      ops-cluster bootstrap, gives the steps that run API credits there, the
      local release's values and Secrets its worked example, and the restart
      order.
- [x] 8.3 `docs/guidance/repository/helm-charts.md`: the family charts' init
      containers and startup probes in "A deployment does not wait on a service's
      dependencies"; `chart-render-tests.md`, "Where they live and how they run":
      the three charts' render and loader checks (D9);
      `service-configuration.md`, "A storefront's configuration": three storefront
      charts (D3); `published-packages.md`, "What a release comprises": seven
      release images (D10); `migrations-at-startup.md`, "The command and its
      phase": the API-credit storefront and service run as init containers in their
      family charts (D4).
      Done, each as the plan names it; beyond it, `helm-charts.md` says an
      api-family storefront starts while its authority is absent, so no release
      orders it after the authority, and `chart-render-tests.md` also gains the
      topology test's API-credits assertions and the release tooling's new
      read-backs (the handoffs of 6.4 and 7.3), and its payments-interface
      bullet now names the storefront charts rather than two of them.
      `service-configuration.md` gives the api-family storefront's override
      prefix as the reason it turns service links off.
- [x] 8.4 Verify: `make check-doc-citations CHANGE=chart-api-family-domains` and
      `make check-guidance`; then `change-workflow run pre-commit
      chart-api-family-domains`.
      End-to-end: none; this section changes documentation only.
      Confirmed: none. Done: `make check-doc-citations
      CHANGE=chart-api-family-domains` and `make check-guidance` passed before
      and after the fresh-context check's fixes; `change-workflow run
      pre-commit`, which ran its default checks alone since only inert paths
      changed, failed only on the skills check's missing Codex link, as every
      section's has, `make check-repository` and the strict OpenSpec
      validation passing. The fresh-context check verified each claim against
      the charts and scripts and found five false or overstated, all
      corrected: Helm validation refuses a missing loader environment rather
      than creating it; the umbrella's alias test, not the family charts'
      own, asserts the defaults render nothing of either alias (now named);
      the family charts are aliased for API credits alone; the api-family
      storefront also derives `ca_bundle_path`; and a route removed from the
      document is served as last applied, not necessarily enabled. It also
      found stale text in the touched files, all corrected: `helm-charts.md`'s
      mounted-files rule now names the sample app as its deferred shortfall;
      the storefront-schema rule and its description name the VM and
      bare-metal charts; "Release topology" opens on compute storefronts; the
      API-credit pair's upgrade order says nothing orders it under Helm; the
      runbook's §20 is a procedure rather than a description; and the
      `migrations-at-startup.md` reason and the chain sentence no longer
      overreach.
      Left for the round's triage, outside this section's files and no task's:
      the permanent `deployment-state` scenario "A service has no separate
      deployment step for migrations" still names the API-credit service as
      chartless, in a requirement no delta of this change modifies, so the
      archive will not correct it; `openspec/specs/deployment-state/architecture.md`
      and `openspec/specs/api-credits/architecture.md` describe the pair's
      upgrade order and migration phase as Compose's only; and the operator
      handbook's "Route definitions" gives no procedure for the authority
      chart's `routes` map under Helm.

Implementation review 09's triage (sections 1–8 at `d5c1da5ab`; validation 12
passed): no code changed. 09 F1: the 6.5, 7.3 and 9.8 notes name what the helm
kind gathers — every workload ready, the check pods and `e2e_credits_deal`, not
the family charts' health-test pods — and "The storefront starts before its
authority" rests on the storefront's integration test. 09 F2: the
`deployment-state` delta modifies "Service-owned migration history", whose
chartless scenario now names the inference services alone, and 9.9 corrects the
two capability architecture documents and the operator handbook's "Route
definitions" that 8.4 left. 09 F3: 6.1's note reads the Alkahest-only listing as
D7 asks rather than as a difference from the plan, and states the Compose stack
and lane correctly. 09 F4, outside the plan: `VALIDATION_RUNBOOK.md` §20 says
the worked example's storefront shares the compute registry's development key
and that a deployment gives each role its own. No suite applies, the fixes being
documents and the delta alone. `change-workflow run pre-commit` failed only on
the skills check's missing Codex link, as every section's has; the strict
OpenSpec validation and `make check-repository` passed. The fresh-context check
confirmed each corrected claim and the copied requirement identical to the
permanent one but the corrected scenario, and found a note line past the wrap
width and an awkward runbook sentence, both fixed.

## 9. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in
`openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order.
Closeout changes documentation only; a part needing a code edit returns the change to
implementation.

- [ ] 9.1 **Comment hygiene.** `change-workflow check change-names
      chart-api-family-domains`, `change-workflow check task-references
      chart-api-family-domains`, and `make check-comment-hygiene`. Both workflow
      checks take the change's configured landing branch, as the pre-commit run
      does; `origin/dev` resolves in no checkout of this change and is not its
      base (19 F2).
- [ ] 9.2 **Import placement.** Every import sections 1–8 and their review rounds
      added is module-level, or its note records why not.
- [ ] 9.3 **Documentation compliance.** Re-check D1–D13 against the placement rules
      and the destinations 9.9 names; the deltas state current behaviour and record
      no decision history.
- [ ] 9.4 **Narrative compression.** Shorten the notes of sections 1–8 and their
      review rounds to what a later reader needs.
- [ ] 9.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, Goal 10, remove
      the gap row "The API-credits domain cannot be deployed with Helm, and its
      images are not published" and absorb the result into the goal's current
      state; `chart-inference-domain`'s row stays. Name the update in the
      design-promotion record.
- [ ] 9.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, its notes current; add
      the two unowned rows D12 names to Goal 10's campaign — the family gate reads
      its configuration only from its environment (D8), and the api-family
      storefronts' loader refuses no unknown or secret key in a public layer (D3);
      `change-workflow check index`. Name the update in the design-promotion record.
- [ ] 9.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=chart-api-family-domains`; `make
      check-agent-skills` only if the change touched `.agents/`, `.claude/` or
      `.codex/`.
- [ ] 9.8 **End-to-end pipeline.** Record the latest passing validation's pipeline
      run, with `e2e_credits_deal` and `e2e_credits_payment_deal` as the pipeline
      scenarios exercising section 1's refusal and section 4's suffixed images, and
      the helm kind's run against the Helm release — every workload ready, the
      payments checks and `e2e_credits_deal` — as the evidence for sections 2–7;
      the family charts' health-test pods are not among it, and "The storefront
      starts before its authority" rests on the storefront's integration test
      (7.3's note, 09 F1).
- [ ] 9.9 **Promotion.** Confirm section 8's documents and write the rest:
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
- [ ] 9.10 **Guidance placement.** `make check-guidance`.
- [ ] 9.11 **Documentation citations.** `make check-doc-citations
      CHANGE=chart-api-family-domains`.
- [ ] 9.12 **Archival.** `change-workflow openspec archive chart-api-family-domains
      --yes`, merging the `deployment-state` and `api-credits` deltas; strict
      validation of the merged specifications passes.
