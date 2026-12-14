## Why

No api-family domain can be deployed with Helm: the charts carry the
API-credits registry as an alias of the registry chart and nothing else, and
neither the API-credit service's nor its storefront's image is published. An
API-credits seller or operator on Kubernetes has no supported deployment, and
the inference chart that follows has no family charts to stand on.

## What Changes

- **Family role charts, aliased per domain**: an api-family storefront chart
  and an api-family authority chart, each instantiated in the umbrella chart
  under a domain's alias, as the registry chart is; this change adds the
  API-credits aliases.
- **The authority's route-definitions document** rendered from the chart's
  values, keyed by route, and mounted, its path derived from the mount.
- **Migrations before start**: each role's packaged migrate command as its one
  init container; the application container states its own command.
- **Secrets as files**: the storefront's overlay and the authority's signing
  credential are mounted files; the storefront's signing credential reaches it
  as the identity exception in `AGENTS.md` records, from a Secret.
- **No ingress product assumed**: ClusterIP Services, exposed for the
  deployment's own ingress; the authority stays internal.
- **The API-credit images published**: the service and storefront images
  become release images.
- **Local Helm validation**: render tests and loader checks, and release 1 of
  the local cluster runs API credits with a local-only sample app, rehearses its
  payments interface, and completes `e2e_credits_deal`.

## Capabilities

### Modified Capabilities

- `deployment-state`: the api-family charts, their route document, and their
  validation; the CA-bundle option names the api-family storefront chart, and the
  api-family stacks' start ordering is scoped to Compose stacks and lanes.
- `api-credits`: the credits service refuses to start with a signing credential
  and no trusted principals, rather than run an open admin-key gate.

## Non-Goals

- No inference chart: it is `chart-inference-domain`'s, split from this change
  at design because it deploys `meter-inference-usage`'s metering service.
- No hosted registry deployment.
- No ingress controller or TLS automation.
- No configuration file for the family's bearer gate; the sample app is
  configured through its environment, recorded as deferred work.

## Dependencies and Related Changes

- **Depends on nothing open.** `inventory-api-family-routes`, whose route
  documents the authority chart mounts, is archived.
- `chart-inference-domain` (proposed here) charts the inference domain over
  these family charts once `meter-inference-usage` lands, and carries the
  maintainers' question whether "authority and inventory" means an inventory
  deployed apart from the authority.
- `package-inference-seller` depends on `chart-inference-domain` in place of
  this change.
- `price-api-family-options-in-shared-envelope` and
  `report-api-family-balances-to-buyers` need no chart change; design D11 says
  how they meet.

## Impact

- Touched: `helm/` (two family charts, a sample-app subchart, the umbrella's
  dependencies, values and local values, release 2's
  `helm/bare-metal-release-values.yaml`, render tests and `test-render.sh`'s
  loader interpreters, the topology secrets), `manifests/release-components.json`,
  `domains/apicredits/compose.yml`'s image tags and header comment, the root
  `Makefile`'s `build-candidate` and loader-environment `init-*` targets,
  `scripts/validate_slice.py`'s Helm scenarios and `LOADER_ENVIRONMENTS`, and the
  API-credit service's startup refusal of a credential without trusted
  principals.
- Wire: none. Database: none. Deployment: the API-credits domain installs from
  the umbrella chart; two release images are added; a credits service holding a
  credential but no trusted principals no longer starts.

## Permanent documentation impact

- [x] Existing subsystem specifications — `deployment-state`, `api-credits`.
- [x] `docs/development/TESTING.md` — the Helm deal and the charts' loader
      checks.
- [x] `docs/development/ARCHITECTURE.md` — "Deployment topology": the
      api-family case beside the compute rule.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the charts, release 1,
      and "Current limits".
- [x] `docs/development/VALIDATION_RUNBOOK.md` — rendering and validating
      them.
- [x] `docs/guidance/repository/helm-charts.md`, `chart-render-tests.md`,
      `migrations-at-startup.md`, `published-packages.md`,
      `service-configuration.md` — the family charts' rules, tests, init
      containers, release images (seven), and the third storefront chart.

### Knowledge to promote

- D1: the inference chart is `chart-inference-domain`'s — the change index and
  `docs/development/ROADMAP.md`'s Goal 10 gap table.
- D2: one chart per family role, aliased per domain —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and
  Secret mounting".
- D3: the storefront chart's pass-through and its refusals —
  `openspec/specs/deployment-state/spec.md`;
  `docs/guidance/repository/helm-charts.md`;
  `docs/guidance/repository/service-configuration.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`;
  `openspec/specs/marketplace-identity/configuration.md`'s storefront row and
  `openspec/specs/storefront-publication/configuration.md`'s settlement
  interval, the chart passing `config` through; the api-family storefront
  loader's missing refusals as an unowned row in `openspec/changes/README.md`.
- D4: the authority chart's profile, credential mount and refusals, and the
  credits service's refusal of a credential without trusted principals —
  `openspec/specs/deployment-state/spec.md`, its "Service-owned migration
  history" naming only the inference services as chartless;
  `openspec/specs/api-credits/spec.md`;
  `openspec/specs/api-credits/architecture.md`;
  `openspec/specs/deployment-state/architecture.md`, the pair's upgrade order
  Compose's alone; `openspec/specs/marketplace-identity/configuration.md`'s
  API-credits service row;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`;
  `docs/guidance/repository/migrations-at-startup.md`'s table.
- D5: routes keyed by identity, the document mounted and its path derived,
  `units` rendered from a decimal string as a bare integer, and a route removed
  by `null` or a rollback kept — `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`; the operator handbook's "Route
  definitions".
- D6: ClusterIP Services, no Ingress, the authority internal —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D7: API credits in release 1, and the api-family case of the topology —
  `docs/development/ARCHITECTURE.md`, "Deployment topology";
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Release topology".
- D8: the local-only sample-app subchart — `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Release topology"; the gate's environment-only configuration as an unowned
  row in `openspec/changes/README.md`.
- D9: the charts' render tests, loader checks and the Helm deal —
  `docs/guidance/repository/chart-render-tests.md`;
  `docs/development/TESTING.md`; `docs/development/VALIDATION_RUNBOOK.md`.
- D10: the API-credit images are release images —
  `docs/guidance/repository/published-packages.md`, "What a release
  comprises".
- D11: no permanent destination — how this change meets two parallel changes
  is change history.
- D12: no permanent destination — it names where the other decisions go; its
  two unowned rows are D3's and D8's.
- D13: no permanent destination — the implementation cadence is change
  history.

## New paths

The paths this change creates:

- `helm/charts/api-family-storefront/`
- `helm/charts/api-family-authority/`
- `helm/charts/api-credits-sample-app/`

## Status

Design settled, amended by design review 03's triage; implemented, validated (18) and closed out; archived. Starter proposal taken from the SCM
maintainers' design review of the inference fork (2026-11-11); the inference
chart split to `chart-inference-domain` at design.
