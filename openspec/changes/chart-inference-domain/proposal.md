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
- **The metering service's chart**, as `meter-inference-usage` designs the
  service: its configuration, its secrets as files, and its migration, if it
  keeps state, as its one init container.
- **No gateway**: `meter-inference-usage` removes it.
- **The inference images published**: the images these charts deploy become
  release images.
- **Local Helm validation**: render tests and loader checks, and the local
  release completing `e2e_inference_deal`, or whatever deal scenario
  `meter-inference-usage` leaves, with a model stub in place of a model server.

## Capabilities

### Modified Capabilities

- `deployment-state`: the inference domain's charts and their validation.

## Non-Goals

- No hosted registry deployment.
- No ingress controller or TLS automation.
- No GPU or real model server in the local release.

## Dependencies and Related Changes

- **Depends on** `chart-api-family-domains`, whose family charts it
  instantiates, and `meter-inference-usage`, whose metering service it deploys.
- `package-inference-seller` depends on this change: it no longer has to
  exclude Kubernetes sellers.
- Whether the maintainers' chart list ("the inference storefront, authority
  and inventory, and the metering service") means an inventory deployed apart
  from the authority is theirs to answer before this design settles.
  `inventory-api-family-routes`' D1 places routes in the authority, and this
  proposal assumes it; a separate inventory reopens that decision.

## Impact

- Touched: `helm/` (the inference aliases, a metering chart, umbrella values,
  render tests, the local release), `manifests/release-components.json`, the
  Helm scenarios.
- Wire: none. Database: none. Deployment: the inference domain installs from
  the umbrella chart.

## Permanent documentation impact

- [x] Existing subsystem specification — `deployment-state`.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the inference charts.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — rendering and validating
      them.

### Knowledge to promote

Decided at design.

## Status

Proposal only, split from `chart-api-family-domains`' design (D1).
