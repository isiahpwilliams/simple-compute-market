## Why

The inference domain cannot be deployed with Helm, and inference cannot launch
without a supported deployment for a seller or operator on Kubernetes.
`chart-api-family-domains` charts the API-credits domain over one storefront
chart and one authority chart for the api family; this change charts inference
over them. It was split from that change at its design (D1), because it deploys
the metering service `meter-inference-usage` adds, which had no design then.

## What Changes

- **The inference storefront and authority** as further aliases of the family
  storefront and authority charts, values only; the authority's
  route-definitions document from the chart's values, keyed by route.
- **An inference registry alias** of the registry chart, selecting the inference
  filter specification, with RFQs off.
- **The metering service's chart**: its configuration, its routes as a map keyed
  by route, its credentials mounted as files, probes that do not depend on the
  authority, and, at shutdown, a drain delay and time to finish what it is
  serving and settle it while the authority answers. The service keeps no state,
  so the chart runs no migration.
- **The inference images published**: the images these charts deploy become
  release images.
- **Each registry's smoke test** checks its own registry: the registry chart gives it
  that instance's Service and identity, where the release's shared profile names the
  compute registry alone. The API-credits alias gains it too.
- **Local Helm validation**: render tests and loader checks, and release 1 of the
  local topology completing `e2e_inference_deal` with a model stub in place of a
  model server. Validation also runs each registry's smoke test and the meter's
  Helm test there.
- **The payments requirements scoped**: the local release's payments rehearsal and
  the storefront's payments check are required of storefronts that compose Arkhai
  payments, which the inference storefront does not.

Every component added is off by default, so an existing release renders as before
but for its registry's smoke test, which gains a profile of its own.

## Capabilities

### Modified Capabilities

- `deployment-state`: the inference domain's charts, the meter's chart and their
  validation; the payments requirements' scope.

## Non-Goals

- No hosted registry deployment.
- No ingress controller or TLS automation, and no Ingress rendered.
- No GPU or real model server in the local release.
- No inventory deployed apart from the authority.
- No change to the metering service, the authority or the storefront. The
  metering service's suite gains a test of its shutdown (D11). How long it
  retries a settle its authority does not answer is left as it is, and recorded
  as an unowned row in `openspec/changes/README.md` (D7).

## Dependencies and Related Changes

- `chart-api-family-domains`, whose family charts it instantiates, and
  `meter-inference-usage`, whose metering service it deploys, are archived.
- `package-inference-seller` depends on this change: it no longer has to
  exclude Kubernetes sellers.
- The maintainers' chart list names "the inference storefront, authority and
  inventory, and the metering service". This change deploys the inventory within
  the authority, as `inventory-api-family-routes`' D1 places routes there. Whether
  the maintainers meant a separate deployment stays an open question in
  `design.md`; that answer would reopen that decision.
- The inference service's and storefront's part of the unowned index row on images
  that record no wheelhouse digest is taken here (D12); the row keeps the images
  that are not release images.

## Impact

- Touched: `helm/` (the inference aliases, the meter's and the model stub's
  charts, the registry chart's smoke test, umbrella values, render tests, both local
  releases, the local Secrets),
  `manifests/release-components.json`, the inference images' Dockerfiles and build
  targets, the inference Compose stack's image names,
  `scripts/validate_slice.py` and the Helm evidence guide, the Helm scenarios'
  settings, the end-to-end suite's registry smoke test, and the metering service's
  integration tests.
- Wire: none. Database: none. Deployment: the inference domain installs from
  the umbrella chart, whose version becomes 0.10.0.
- Compatibility: none owed. The latest release tag, `marketplace-v0.4.0`, carries
  no inference service and no api-family chart.

## Permanent documentation impact

- [x] Existing subsystem specification — `deployment-state` and its companion.
- [x] `docs/development/ARCHITECTURE.md` — "Deployment topology": the metering
      service among the umbrella's selectable components.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the inference charts, release
      1, and "Current limits".
- [x] `docs/development/TESTING.md` — the Helm inference deal and the charts'
      loader checks.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — rendering and validating
      them.
- [x] `docs/operator-handbook.md` — "The inference meter": installing its chart,
      what an ingress owes it, its shutdown time beside the authority's hold, and
      draining it before any authority restart; "Route definitions": the authority
      chart's route map for inference.
- [x] `docs/release-handbook.md` — "Running the lanes on a release candidate's
      images": the inference lane.
- [x] `docs/guidance/repository/helm-charts.md`, `chart-render-tests.md`,
      `migrations-at-startup.md`, `published-packages.md` — the meter's chart and
      probes, its tests, the inference init containers, release images (ten).
- [x] `openspec/specs/inference/exceptions.md` — the meter's exception to the shared
      rule on an unreachable dependency.
- [x] `openspec/specs/inference/architecture.md`,
      `openspec/specs/buyer-compute-rfqs/configuration.md`,
      `openspec/specs/marketplace-identity/configuration.md`,
      `openspec/specs/storefront-publication/configuration.md`,
      `openspec/specs/registry-discovery/configuration.md` and
      `docs/guidance/repository/local-clusters.md` — statements the domain's charts and
      its registry without RFQs made inaccurate.

### Knowledge to promote

- D1: the inventory is deployed within the authority —
  `openspec/specs/deployment-state/architecture.md`, the api-family topology.
- D2: the inference storefront and authority as aliases —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and
  Secret mounting"; `docs/guidance/repository/migrations-at-startup.md`'s table;
  the operator handbook's "Route definitions".
- D3: the inference registry alias, RFQs off, and each registry's smoke test reading
  its own instance —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D4: the meter's stateless chart, its pass-through, its refusals and its Helm
  test of served models —
  `openspec/specs/deployment-state/spec.md` and its companion;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`;
  `docs/development/ARCHITECTURE.md`, "Deployment topology".
- D5: the meter's routes keyed by identity, each credential mounted and its path
  derived — `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`; the operator handbook's "The
  inference meter".
- D6: probes that do not read a health route reporting a dependency —
  `openspec/specs/deployment-state/spec.md`;
  `docs/guidance/repository/helm-charts.md`; the meter's exception,
  `openspec/specs/inference/exceptions.md`.
- D7: the meter's drain delay and grace period beside the authority's hold, the
  settle promised only while the authority answers, and draining the meter before
  an authority restart, with its cost —
  `openspec/specs/deployment-state/spec.md`; the operator handbook's "The
  inference meter".
- D8: ClusterIP Services, no Ingress, and what an ingress owes the meter —
  `openspec/specs/deployment-state/spec.md`; the operator handbook's "The
  inference meter".
- D9: inference in release 1 without a payments rehearsal —
  `openspec/specs/deployment-state/spec.md`;
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Release topology".
- D10: the local-only model stub chart — `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Release topology"; its environment-only settings as deferred work beside the
  sample app's in `docs/guidance/repository/helm-charts.md`, and as an unowned row
  in `openspec/changes/README.md`.
- D11: the render tests, loader checks, the meter's shutdown test and the Helm
  deal —
  `docs/guidance/repository/chart-render-tests.md`;
  `docs/development/TESTING.md`; `docs/development/VALIDATION_RUNBOOK.md`.
- D12: the inference images are release images —
  `docs/guidance/repository/published-packages.md`, "What a release
  comprises"; `docs/release-handbook.md`, "Running the lanes on a release
  candidate's images".
- D13: no permanent destination — what compatibility this change owed is change
  history.
- D14: no permanent destination — it names where the other decisions go.
- D15: no permanent destination — the implementation cadence is change
  history.

## New paths

The paths this change creates:

- `helm/charts/inference-meter/`
- `helm/charts/inference-model-stub/`
- `helm/charts/registry/templates/tests/smoke-profile.yaml`
- `helm/tests/test_inference_aliases.py`
- `domains/inference/meter-service/tests/integration/test_shutdown.py`
- `openspec/specs/inference/exceptions.md`

## Status

Implemented, validated, reviewed and closed out.
