# Design — the API-credits domain deploys from the umbrella chart

## Context

The umbrella chart (`helm/Chart.yaml`) deploys no api-family role but the API-credits
registry, an alias of the registry chart (`api-credits-registry`). The API-credit
storefront and service run only under Compose (`domains/apicredits/compose.yml`), as
`docs/development/DEPLOYMENT_AND_CONFIG.md`, "Current limits", states; neither image is
a release component (`manifests/release-components.json` declares five release
images, none api-family's), so an operator could not pull them for a chart either.

The roles are ready to be charted:

- Both api-family storefronts load configuration through the kit loader's
  `storefront_config_files()` (`kit/config/src/market_config/config_loader.py`):
  `storefront.toml`, then `storefront.json`, the public document a chart renders, then
  the secret overlay `storefront.secrets.toml` — the files the bare-metal storefront
  chart renders and mounts. Each takes its signing credential from
  `ARKHAI_IDENTITY_CREDENTIAL`, the identity exception `AGENTS.md` records.
- Both authorities read `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` profile files as the
  provisioning service does (`domains/apicredits/service/src/apicredits_service/settings_source.py`,
  `domains/inference/service/src/inference_service/settings_source.py`), read their
  signing credential from the file `site_signing_key_file` names, and apply the
  route-definitions document `route_definitions_path` names in `lifespan`, before they
  serve.
- The API-credit service authenticates signed requests only when it holds both a
  signing credential and non-empty `trusted_principals` (`market_site/identity.py`,
  `SiteIdentity.enabled`); otherwise it falls back to its shared admin-key gate
  (`apicredits_service/main.py`), which passes every request when no admin key is
  configured (`middleware/auth.py`). A deployment that signs needs no admin key, but a
  credential without trusted principals runs an open gate (D4, 03 F2).
- The service images, and the inference storefront's, migrate in their own command
  (`sh -c "<svc>-migrate && exec …"`); under Helm the migration is an init container,
  so the application container states its own command, as the registry chart's does.

`deployment-state` already binds any storefront chart to the values schema's refusal of
the payments key, its variable and every `[[DisputeCredential]]` in public `config`,
the `check-payments` Helm test, and the local release's rehearsal of each storefront's
payments interface. Its CA-bundle requirement names the VM and bare-metal storefront
charts alone, so the delta modifies it to name the api-family storefront chart (03 F5).
The API-credit storefront composes Arkhai payments and its CLI offers `check-payments`.

The compute charts' Helm validation runs no deal: `HELM_SCENARIOS`
(`scripts/validate_slice.py`) is `contracts` and two Alkahest codec scenarios. This
change's acceptance boundary asks a deal of the release: `e2e_credits_deal`, which
consumes against the gated sample app at the address its route registers
(`ROUTE_ADDRESS = "http://sample-app:8085"`) and is blocked after the top-up on a
wall-time run, as the local release is.

The inference chart deploys `meter-inference-usage`'s metering service, which has no
design yet; that change removes the gateway the inference stack runs today.

Two changes run beside this one. `price-api-family-options-in-shared-envelope` moves
usage rates into each option's `price.usage`, makes quantities and balances exact
uint256 values, and has inference publish settlement options only; API credits keeps
its offer shape (its D15). `report-api-family-balances-to-buyers` (archived on its
branch) adds a storefront route relaying the authority's record of a buyer's keys and
keeps the authority off the buyer-facing surface (its D1).

The design was settled by the owner's answer through the orchestrating session, under
the owner's standing delegation, accepting every recommendation below; D7 carries the
owner's added direction on the architecture document's wording. Design review 03's
triage amended D4, D5, D7, D9, D10, D11 and D12, each amendment naming its finding; the
owner, through the orchestrating session under the same delegation, chose 03 F1's
chart-side rendering of a route's `units` from a decimal string and took the triage's
recommendation for 03 F2's service refusal.

## Decisions

### D1 — The inference chart is its own change

This change charts the API-credits domain and the two family role charts it deploys
(D2). The inference domain's chart is a new change, `chart-inference-domain`, whose
proposal and index row this change adds: its design waits on this change and on
`meter-inference-usage`, whose metering service it deploys. It adds the inference
storefront and authority as further aliases of the family charts, the metering
service's chart, the inference route document, `e2e_inference_deal` under Helm, and
the maintainers' question whether "the inference storefront, authority and inventory"
means an inventory deployed apart from the authority, which only inference raises.
`package-inference-seller`'s dependency on this change moves to it, and the roadmap's
gap row splits between the two.

Rejected: one change in two rounds, the inference round waiting on
`meter-inference-usage` (this change could not close out, and the API-credits chart
would wait unmerged on a design not begun); deferring the inference chart as an
unowned gap (it is planned work the campaign names).

### D2 — One chart per family role, aliased per domain

Two charts, `helm/charts/api-family-storefront` and `helm/charts/api-family-authority`,
are each instantiated per domain under an alias in `helm/Chart.yaml`, as the registry
chart is instantiated as `api-credits-registry`: this change adds
`api-credits-storefront` and `api-credits-authority`. Each alias states its image, its
migrate and serve commands, and its port; the inference aliases are values only. Each
alias can be switched off on its own and is off in `helm/values.yaml`.

Rejected: per-domain charts (the same size now, and inference would copy the
templates); one chart rendering a domain's roles together (a role could not be
switched off on its own, against `helm.md`, "Every component of an umbrella chart can
be switched off").

### D3 — The storefront chart takes the bare-metal storefront chart's single-agent shape

`config` is the storefront's own configuration and passes through, its `null` keys
removed and its keys matched without regard to case, as `storefront.json` in the
chart's ConfigMap, mounted at `/etc/arkhai/storefront.json` beside the overlay an
existing Secret supplies (`secret.secretName`), mounted as `storefront.secrets.toml`;
`XDG_CONFIG_HOME=/etc` and `ARKHAI_IDENTITY_CREDENTIAL`, from a `secretKeyRef`, are the
pod's whole environment. The chart adds only `port` (a stated different value is
refused), `base_url` as the Service's URL and `db_path` under the persistence mount, the
last two only where `config` states none. It derives no registry, site or authority
URL: the operator states `registry`, `credits.service_url` and the capacity site, as
the release's Service names make them known. An Alkahest address book and a CA bundle
mount from deployment-supplied sources, and the CA bundle derives
`Settlement.arkhai_payments.ca_bundle_path`, as the storefront charts do. The
Deployment runs exactly one init container, the alias's migrate command over the data
volume, deploys with `Recreate` over a `ReadWriteOnce` volume, sets
`enableServiceLinks: false`, and gives its container a `startupProbe` on `/health`. Its
Helm tests are a health test and the payments check, which renders only with a
payments section and `tests.paymentsAccount`.

The values schema types the chart's own values, leaves `config` untyped, and refuses in
`config`, in any spelling and as `null`, `Settlement.arkhai_payments.api_key`,
`Settlement.arkhai_payments.api_key_env`, every `DisputeCredential` entry,
`Wallet.private_key` and `credits.admin_key`: the first three as "A storefront's
secrets reach it through its secret overlay" requires, the last two because they are
the overlay's other secrets, which that requirement keeps out of public configuration.

```yaml
api-credits-storefront:
  enabled: true
  secret: {secretName: arkhai-api-credits-runtime}
  identity: {credentialSecret: {name: arkhai-api-credits-identity, key: credential}}
  alkahestAddressBook: {configMapName: arkhai-node-operator-dev-env-alkahest-addresses, key: alkahest_anvil_addresses.json, mountPath: /etc/arkhai/alkahest}
  caBundle: {configMapName: payments-ca-bundle, key: ca-bundle.pem}
  config:
    agent_id: tokenseller
    identity: {scheme: eip191, identifier: "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}
    credits:
      service_url: http://arkhai-node-operator-api-credits-authority:8082
      expected_authorities: {identities: [{scheme: ed25519, identifier: MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c}]}
    capacity:
      sites:
        default:
          url: http://arkhai-node-operator-api-credits-authority:8082
          expected_authorities: {identities: [{scheme: ed25519, identifier: MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c}]}
    registry: {urls: ["http://arkhai-node-operator-api-credits-registry:8080"]}
    offers: [{service: weather-api, price_per_token: "1", token: "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0", chain: anvil}]
```

Rejected: deriving the alias registry's and the authority's URLs from the release
(values only the release knows, which `deployment-state`'s pass-through requirement
permits, but template code for no capability the operator lacks); a values schema
generated from the storefront's settings (`helm.md`, "A chart's values schema types the
chart's own values"; the api-family storefront's loader not refusing an unknown or
secret key in a public layer is deferred work, below).

### D4 — The authority chart takes the provisioning chart's pass-through profile

`config` passes through as the profile `config-production.yml` in the chart's
ConfigMap, written in JSON syntax so hex identifiers stay strings (`helm.md`, "A hex
value stays a string"), mounted at `CONFIG_DIRECTORY`; `CONFIG_DIRECTORY` and
`ACTIVE_PROFILES` are the pod's whole environment. The signing credential mounts from
an existing Secret (`identity.credentialSecret`) at
`/run/secrets/arkhai/<alias>/credential`, and the chart derives `site_signing_key_file`
from that mount. The Deployment runs exactly one init container, the alias's migrate
command over the data volume with the application's environment and configuration
mounts; the application container states its own command,
`uvicorn <module> --host 0.0.0.0 --port <port>`. It deploys with `Recreate` over a
`ReadWriteOnce` volume at `/app/data`, sets `enableServiceLinks: false`, gives its
container a `startupProbe` on `/health`, and is reached through a ClusterIP Service. Its
Helm test is a health test.

The values schema refuses under `config`, in any spelling, as the service's loader
matches keys without regard to case (03 F8), the keys the chart derives,
`site_signing_key_file` and `route_definitions_path`; `database_url`, which the image's
`APICREDITS_DATABASE_URL` environment variable outranks, so a stated value would be
silently ignored; and `storefront_admin_key` and `storefront_admin_key_file`, the
shared-secret fallback a release that signs never uses. A release without the
credential Secret's name is refused naming it.

Naming the credential does not by itself make the authority sign: signed
authentication needs non-empty `trusted_principals` too, and without them the service
falls back to the admin-key gate, which, with the admin key refused, passes every
request (03 F2). The fix is the service's, as `helm.md`, "A chart's values schema types
the chart's own values", places a refusal the service lacks: the API-credit service
refuses to start, before it serves and naming `trusted_principals`, when a
signing credential is configured without any trusted principal. The chart's release
always configures the credential, so it can never run that open gate. The service's
fallback with neither credential nor principals, the unconfigured local development
case, is unchanged; the inference authority already refuses both halves
(`inference`, "The authority has no site identity"). The rule is the `api-credits`
delta's, and the service's guard is outside the charts' plan but inside this change.

Rejected (03 F2): a chart schema requiring non-empty `config.trusted_principals` (a
service rule in the chart, against `helm.md`, and it leaves a Compose deployment
open); both together (the chart refusal would retire as soon as it lands).

```yaml
api-credits-authority:
  enabled: true
  identity: {credentialSecret: {name: arkhai-api-credits-service-identity, key: credential}}
  config:
    trusted_principals:
      seller: [{scheme: eip191, identifier: "0x90f79bf6eb2c4f870365e785982e1f101e93b906"}]
      service: [{scheme: ed25519, identifier: w75DsOFODAFDR0gVcITNTSeEvG_SRQU9GyTulF2w7IM}]
```

renders

```json
{"trusted_principals": {"seller": [...], "service": [...]},
 "site_signing_key_file": "/run/secrets/arkhai/api-credits-authority/credential",
 "route_definitions_path": "/etc/arkhai/routes/route-definitions.yaml"}
```

Rejected: a secret profile beside the credential (the credential is the authority's
only secret; the inference change adds one where metering needs it); mounting the admin
key (unused while the service signs).

### D5 — Routes are a map keyed by route identity

The authority chart's `routes` value maps each `route_id` to the rest of its route, and
the chart renders the route-definitions document's `routes` list from it, each entry
carrying its key as `route_id`, into its ConfigMap as `route-definitions.yaml`,
mounted read-only at `/etc/arkhai/routes/route-definitions.yaml`, and sets
`route_definitions_path` to that path; an empty map renders no document, mount or path.
An edit changes the ConfigMap's checksum, so the pod rolls and the authority applies the
document at its start.

```yaml
api-credits-authority:
  routes:
    weather-quota:
      pool_id: default
      capacity: {units: "100"}        # a decimal string, rendered as a bare integer
      enabled: true
      endpoint: {base_url: "http://sample-app:8085"}
      resource: {kind: api_credits.route.v1, service: weather-api, openapi_url: "http://sample-app:8085/openapi.json"}
```

renders

```yaml
routes:
  - route_id: weather-quota
    pool_id: default
    capacity: {units: 100}
    enabled: true
    endpoint: {base_url: "http://sample-app:8085"}
    resource: {kind: api_credits.route.v1, service: weather-api, openapi_url: "http://sample-app:8085/openapi.json"}
```

An overlay withdrawing the route states `routes: {weather-quota: {enabled: false}}`
alone (`helm.md`, "Key a value that overlays change per entry; do not list it"). A route
the document stops naming is kept by the authority, so withdrawing one is
`enabled: false`, never removal from the map; the values file's comment says so. An
overlay setting a route to `null` removes it from the merged map, so the document stops
naming it and the authority keeps serving it, enabled; a `helm rollback` to values
without a route behaves the same way, and an unchanged document is not applied again at
a restart, its digest unchanged. The requirement states the `null` case as a scenario,
and closeout states the rollback case where D5 is promoted to `DEPLOYMENT_AND_CONFIG.md`
(03 F9).

A route's `capacity.units` is taken as a decimal digit string, as `helm.md`, "An
integer above 2^53 is a string", writes every quantity that may exceed 2^53, and the
schema admits only a string of digits. The template writes it into the document as a
bare integer literal, never quoted, so the authority's route loader, which validates
each entry strictly with `units` a `StrictInt` and refuses a quoted number
(`arkhai_api_authority/routes.py`), reads that exact integer, and no value passes
through Helm's float. The chart reads this one route field as its own to render it;
every other route field passes through. The authority's route contract is unchanged
(03 F1).

Rejected (03 F1): the authority's route model accepting a decimal string for `units`
(it changes the route contract, which `price-api-family-options-in-shared-envelope`
moves to exact uint256 quantities, so this change would overlap it or depend on it);
refusing `units` above 2^53 in the chart's schema (the chart would accept less than the
contract types).

Rejected: the whole document as one value, as the provisioning chart's
`definitions.hosts` takes it (an overlay changing one route restates the list); a
verbatim string (no float on the way, but no per-entry overlay, and the chart could
not key or check an entry).

### D6 — Services are exposed for the deployment's own ingress

Every Service the charts render is ClusterIP by default, its `service.type`
configurable, and no chart renders an Ingress. A buyer reaches the storefront, and the
provider's own gated application, which this change does not deploy; the authority
stays internal, as `report-api-family-balances-to-buyers` D1 keeps it off the
buyer-facing surface. An operator behind an ingress states the storefront's `base_url`.

### D7 — The local release runs API credits in release 1

`helm/local-values.yaml` enables, in release 1, the `api-credits-registry` alias, the
API-credits authority with the development stack's route, the API-credits storefront,
and the sample app (D8), on `dev-env`'s chain and address book. The storefront settles
through Alkahest and is configured for Arkhai payments through the deployment-facing
values — its `[Settlement.arkhai_payments]` section, the `payments-ca-bundle` CA option
and the payments double's seller token in its runtime overlay — with its payments check
reading the seller's account, as "The local release rehearses a deployment's payments
interface" asks of each storefront. `make helm-topology-secrets` writes the domain's
Secrets from the committed development identities, and `LOCAL_SECRETS` names them, so
`check-local-secrets` reports one missing. `helm/values.yaml` keeps every API-credits
component off. Release 2 layers `helm/local-values.yaml` too, so
`helm/bare-metal-release-values.yaml` sets `enabled: false` for `api-credits-registry`,
`api-credits-authority`, `api-credits-storefront` and `api-credits-sample-app`, as it
does for the lane doubles, whose Services are not release-scoped either, and
`helm/tests/test_release_topology.py` asserts that release 2 renders nothing of API
credits (03 F3).

The architecture document's supported topology — each storefront in its own release
with its own provisioning service — rests on a provisioning service trusting one
storefront principal and calling back one storefront. An api-family storefront's site
is its own domain's authority, which no other storefront uses, so it shares a release
with a compute storefront without sharing a site. By the owner's direction, closeout
amends `docs/development/ARCHITECTURE.md`, "Deployment topology", to state the
api-family case without weakening the compute rule, to this effect: "The supported
compute topology is several storefronts per registry, each compute storefront in its
own release of the umbrella with its own provisioning service: a provisioning service
trusts one storefront principal and calls back one storefront, so several storefronts
per provisioning service is not supported. An api-family storefront's site is its own
domain's authority, which serves no other storefront, so it may run in a release beside
a compute storefront; that does not admit a second storefront on any provisioning
service." `DEPLOYMENT_AND_CONFIG.md`, "Release topology", says the same of release 1.

Rejected: a third local release (Helm validation installs release 1 alone, so the
scenario pod would need cross-release wiring and the topology targets a third release).

### D8 — The sample app is a local-only subchart

An `api-credits-sample-app` subchart runs the gated sample app, off by default and
enabled only by `helm/local-values.yaml`, as the lane doubles' subcharts are. Its
Service is named `sample-app` on port 8085 in every release, the address the local
route registers and `e2e_credits_deal` asserts, as the payments double's Service name is
fixed; a namespace runs one. The family gate reads its configuration only from its
environment (`arkhai_api_gate.GateConfig.from_env`), so the chart delivers the
non-secret settings from its ConfigMap through `envFrom`, mounts the gated
application's credential and the admin key as files from existing Secrets, and sets the
`*_FILE` settings from those mounts. That falls short of `kubernetes.md`, "Configuration
travels through mounted files", and is deferred work: closeout records it as an unowned
row of Goal 10's campaign.

Rejected: no sample app (the Helm deal would stop at delivery, short of the acceptance
boundary's deal); teaching the gate a configuration file (a change to the family gate
and its ports, beyond this change).

### D9 — Validation proves the charts render, load and complete a deal

- Each family chart has render tests, `helm/charts/api-family-storefront/tests/test_render.py`
  and `helm/charts/api-family-authority/tests/test_render.py`, called from
  `helm/scripts/test-render.sh`: exactly one init container, the migrate command, no
  `wait-for-` container, and a startup probe; each refused key; each derived path with
  its mount, both present or both absent; each authority refusal in another spelling;
  the route map rendering the document, a route's `units` rendered as a bare integer
  and a value that is not a digit string refused; the CA bundle and the payments-check
  pod; and the aliases in the umbrella, rendering nothing when disabled. The sample
  app's subchart has its own.
- The storefront's render test loads one rendered `storefront.json` with the API-credit
  storefront's own loader and startup refusal, through the interpreter
  `APICREDITS_STOREFRONT_PYTHON` names when the storefront's environment exists, as the
  VM chart's does through `STOREFRONT_PYTHON`; the authority's loads the rendered
  profile and route document with the service's own loaders the same way, through
  `APICREDITS_SERVICE_PYTHON`, and asserts that a 21-digit `units` loads as that exact
  integer; without the environment each reports a skip. `helm/scripts/test-render.sh`
  exports both interpreters from `domains/apicredits/storefront/.venv` and
  `domains/apicredits/service/.venv` as it does the others, and both projects join
  `scripts/validate_slice.py`'s `LOADER_ENVIRONMENTS`, each with the root `make` target
  that creates its environment (an `init-apicredits-storefront` and an
  `init-apicredits-service` beside `init-storefront`), so Helm validation reinstalls
  them and its render step, which fails on any skip, runs both checks (03 F6).
- The service's refusal of a credential without trusted principals (D4) has a unit test
  in the service's own suite.
- `helm/tests/test_release_topology.py` holds release 1's new test pods and release 2's
  absence of API credits (D7); `helm/tests/test_image_overlay.py` already covers the
  `apicredits-*` images.
- `e2e_credits_deal` joins `HELM_SCENARIOS`. Its settings are `e2e-tests.config`'s
  `api_credits` section in `helm/local-values.yaml`, and the storefront administrator's
  credential is in `arkhai-e2e-credentials`' `e2e-secret` profile; the scenario runs
  through the top-up and reports its lane-time stage blocked on the wall-time release.

### D10 — The API-credit service and storefront images are release images

`manifests/release-components.json` declares `apicredits-service` and
`apicredits-storefront` as release images, by published and local name, so a release
publishes what the chart's API-credits aliases deploy. As `published-packages.md`,
"What a release comprises", has a component join the release with its declaration
entry beside its own build (03 F7):

- `domains/apicredits/compose.yml`'s two image lines, `arkhai:apicredits-service` and
  `arkhai:apicredits-storefront`, take `${IMAGE_SUFFIX:-}`, so the lanes'
  release-image mode runs a candidate's pulled images, and its header comment that the
  API-credit images are not release images names the sample app's alone;
- `build-candidate` in the root `Makefile` builds the two images beside the five, so
  the candidate's load stores and pushes them, and each image's build writes its
  revision tag, as "Every declared image's build writes its revision tag" requires;
- `published-packages.md`'s count of release images becomes seven at closeout (D12).

The sample app's image stays undeclared, as it is for the lanes; a change's validation
builds it under its suffix.

Rejected: leaving them undeclared (a released chart would name images no release
publishes, and the roadmap's gap would stay open for an operator).

### D11 — How this change meets the parallel changes

`price-api-family-options-in-shared-envelope`: the storefront's `config` passes through
untyped, so its offer shapes need no chart change, and an offer's amount above 2^53 is
written as a string, as `helm.md` says. A route's `units` is the chart's own field
(D5): values state it as a decimal string and the chart renders it as a bare integer,
which today's strict route loader reads exactly; that agrees with exact uint256
quantities and does not depend on that change, which, should it come to read `units` as
a decimal string, leaves only the chart's rendering to revisit. API credits keeps its
offer shape. Neither change depends on the other; whichever lands second reconciles
`helm/local-values.yaml` at its merge.

`report-api-family-balances-to-buyers`: its storefront route reads the authority with
the trust `[credits].expected_authorities` already states, so it adds no configuration;
its D1 is D6 here. No dependency.

`meter-inference-usage`: D1.

### D12 — Where the decisions are recorded

`deployment-state` gains "An api-family domain deploys from the umbrella chart" (D2–D4,
D6, D8, D10) and "An api-family authority chart registers routes from its values" (D5),
and modifies four requirements: "A deployment does not wait on a service's
dependencies" names the family charts; "A storefront chart trusts a deployment-supplied
CA bundle" names the api-family storefront chart (03 F5); "Api-family stacks
register routes by document" scopes its storefront-after-authority ordering to Compose
stacks and lanes, naming the Helm release's contrary rule (03 F4); and "Service-owned
migration history" gives its chartless scenario only the inference services as its
example, since the API-credit service has a chart (09 F2). `api-credits` gains
"The credits service refuses a credential without trusted principals" (D4, 03 F2).
Closeout promotes the charts to `DEPLOYMENT_AND_CONFIG.md` ("Kubernetes: ConfigMap and
Secret mounting", "Storefront agents: pass-through configuration", which names the
third storefront chart, "Release topology", with D5's `null` and rollback behaviour,
and "Current limits"), `VALIDATION_RUNBOOK.md`, `TESTING.md` (D9's Helm deal),
`docs/guidance/repository/helm-charts.md`, `chart-render-tests.md`,
`service-configuration.md` (its "Both storefront charts" counts three),
`published-packages.md` (seven release images, D10) and `migrations-at-startup.md`'s
table, and D7's sentence to `ARCHITECTURE.md` (03 F10). It corrects the documents
that still call the API-credit service chartless: `api-credits/architecture.md`,
`deployment-state/architecture.md`, the operator handbook's "Route definitions" (09
F2), and `marketplace-identity`'s and `storefront-publication`'s `configuration.md`
(19 F1). Two unowned rows join Goal 10's campaign at closeout: the family
gate's environment-only configuration (D8), and the api-family storefronts' loader
refusing no unknown or secret key in a public layer, the fix `helm.md` places in the
loader (D3).

### D13 — Implementation cadence

One round, two sessions, reviewed together:

1. The family charts: `api-family-storefront` and `api-family-authority` with their
   values, schemas, render tests and loader checks and the loader environments they
   need, the umbrella's aliases and default values, the API-credit service's refusal of
   a credential without trusted principals, and the release images' declaration and
   builds (D2–D6, D9's render and loader checks, D10).
2. The local release: `helm/local-values.yaml` and release 2's overlay, the sample
   app's subchart, the topology secrets and `LOCAL_SECRETS`, the Helm scenario's
   settings and `HELM_SCENARIOS`, and the documents (D7–D9).

## What implementation settled

Choices the plan left open or the code required, recorded here so the task notes
can be brief; each is in the charts and their tests, and the permanent documents
the promotion record names describe the result.

- The authority's data volume is fixed at `/app/data`, not a value: both family
  service images name their database there in their own environment
  (`APICREDITS_DATABASE_URL`, `INFERENCE_DATABASE_URL`), and `database_url` is
  refused. Its migration mounts the profile and the route document but not the
  credential, as the registry chart's does.
- `commands.migrate`, `commands.serve` and the storefront's `commands.checkPayments`
  are lists, the container's command, so neither chart names a domain's
  executable; the payments check appends `--account <account>`.
- The route schema's digit pattern is `^(0|[1-9][0-9]*)$`, refusing a leading zero,
  which PyYAML reads as octal; an entry stating its own `route_id` is refused rather
  than silently replaced by its key. Each entry renders as one JSON object per line,
  `units` printed from the digit string.
- Both family charts' schemas are closed at the top level and in each of their own
  objects, and each object the templates read without a default is `required`, so a
  `null` removing it is refused naming it rather than failing in a template; the
  objects read through a default (`commands`, `config`, `routes`, `caBundle`,
  `tests`) stay removable.
- The umbrella renders every chart under `helm/charts/`, so a chart added there is
  listed in `helm/Chart.yaml` in the same commit, or it renders with no values.
- The sample app's chart mounts each secret by `subPath`: the gate `lstat`s a
  `_FILE` path and refuses anything but a regular file, and a Secret volume
  presents each key as a symbolic link. Its admin key is optional, since the
  authority it runs beside verifies signed requests and reads no admin key. Its
  schema refuses `APICREDITS_SAMPLE_APP_TIME_SOURCE`: the chart mounts no control
  token, which the app requires under injected time, so it runs on wall time.
- In the local release the API-credits storefront's principal and wallet are Anvil
  account 3, the compute registry's signer, as the Compose stack's `tokenseller`
  is; no registry reads the other domain's listings. Its overlay's table is
  `[settlement.arkhai_payments]`, the domain's own spelling. Its offer states no
  payment clause, so its listing offers Alkahest alone, while the payments section,
  CA option, token and payments check rehearse the payments interface, as D7 asks.
- `TOPOLOGY_ROLLOUT_ORDER` restarts the alias registry after the compute registry,
  the API-credits storefront before its authority, and the sample app last; the
  authority fetches nothing from the sample app, so the order cannot stall.
- The e2e-tests profile's `api_credits` section states no authority setting, which
  no scenario reads; `lane_time` names the API-credits storefront and the alias
  registry as wall-time parties, as `deal-scenarios.md` has a session fail naming a
  party on another time source.
- Declaring the two images as release images required each Dockerfile to take
  `ARG WHEELHOUSE_DIGEST` and label its runtime stage, as every declared wheelhouse
  image does, and `build-e2e-apicredits` to drop both builds under
  `RELEASE_IMAGES=1`, as a lane on release images builds none.
- The authority's loader check stops short of `apicredits_service.identity`, and
  the storefront's of its signer and database: each reads a credential or overlay
  no render mounts. That the roles start on a release is the Helm deal's evidence.

## Notes for planning

- The scenario's fixed `ROUTE_ADDRESS` holds because D8 fixes the Service's name; the
  route document in `helm/local-values.yaml` states that address.
- The `api-credits-registry` alias's identity in `helm/values.yaml` (eip191) differs
  from the Compose registry's (ed25519); the storefront's registry pin in
  `helm/local-values.yaml` names the alias's.
- `helm/Makefile`'s comment already says enabling `api-credits-registry` adds
  `arkhai-api-credits-registry-identity`; `LOCAL_SECRETS` gains it with the rest.

## Open Questions

None.

## Design promotion record

| Decision | Permanent location |
|---|---|
| D1 | `openspec/changes/README.md`, the `chart-inference-domain` row of Goal 10's campaign; `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`, whose gap table gives the inference chart to `chart-inference-domain` |
| D2 | `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart" (archive); `openspec/specs/deployment-state/architecture.md#independently-operated-topology`; `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting` |
| D3 | `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart" and "A storefront chart trusts a deployment-supplied CA bundle" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#storefront-agents-pass-through-configuration`; `docs/guidance/repository/service-configuration.md#a-storefronts-configuration`; `docs/guidance/repository/helm-charts.md`; `openspec/specs/marketplace-identity/configuration.md`, its storefront row; `openspec/specs/storefront-publication/configuration.md#the-settlement-servicing-interval`; the loader's missing refusals as an unowned row of Goal 10's campaign in `openspec/changes/README.md` |
| D4 | `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart" and "Service-owned migration history" (archive); `openspec/specs/api-credits/spec.md`, "The credits service refuses a credential without trusted principals" (archive); `openspec/specs/api-credits/architecture.md#authority-boundaries` and `#implementation-composition`; `openspec/specs/deployment-state/architecture.md#the-baseline-and-adoption` (the pair's order under Helm); `openspec/specs/marketplace-identity/configuration.md`, its API-credits service row and its schema sentence; `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting` and `#migrations-at-startup`; `docs/guidance/repository/migrations-at-startup.md#the-command-and-its-phase` |
| D5 | `openspec/specs/deployment-state/spec.md`, "An api-family authority chart registers routes from its values" and "Api-family stacks register routes by document" (archive); `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting` (the `null` and rollback cases); `docs/operator-handbook.md#route-definitions`; `openspec/specs/deployment-state/architecture.md#independently-operated-topology` |
| D6 | `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart" (archive); `openspec/specs/deployment-state/architecture.md#independently-operated-topology` |
| D7 | `docs/development/ARCHITECTURE.md#deployment-topology`, its sentence as D7 gives it; `docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology`; `openspec/specs/deployment-state/spec.md`, the scenario "The local release completes a deal" (archive) |
| D8 | `docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology` and `#current-limits`; `docs/guidance/repository/helm-charts.md`, its mounted-files rule naming the shortfall; the gate's environment-only configuration as an unowned row of Goal 10's campaign in `openspec/changes/README.md` |
| D9 | `docs/guidance/repository/chart-render-tests.md#where-they-live-and-how-they-run`; `docs/development/TESTING.md#4-system-integration-tests-end-to-end`; `docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests` and `#20-kubernetes-app-bootstrap-in-mock-mode` |
| D10 | `docs/guidance/repository/published-packages.md#what-a-release-comprises` (seven release images); `openspec/specs/deployment-state/spec.md`, "An api-family domain deploys from the umbrella chart", its published-image clause (archive) |
| D11 | None: how this change met two parallel changes is change history |
| D12 | None: it names where the other decisions are recorded |
| D13 | None: the implementation cadence is change history |
| What implementation settled | The charts, their schemas and their tests, which hold each choice; `docs/development/DEPLOYMENT_AND_CONFIG.md` describes the result |

Roadmap: `docs/development/ROADMAP.md#goal-10--sell-metered-inference-as-its-own-market-domain`
loses its gap row for the API-credits domain's Helm deployment and images, the
result absorbed into the goal's current state; `chart-inference-domain`'s row
stays.

Change index: this change's row in Goal 10's campaign, `in closeout`, its notes
naming where it was promoted, its link the archived directory; the campaign's
dependency graph unchanged, its dependent `chart-inference-domain` released at
archive cleanup; two unowned rows added after the campaign's tables (D3, D8).
