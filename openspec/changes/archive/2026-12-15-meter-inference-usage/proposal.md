## Why

`compose-inference-domain-stack` charges one credit per admitted request. That
proves the market, not the product: a five-token greeting and a
forty-thousand-token summarization cost the same, which no seller will price
and no buyer should accept. The request path that charges it is a reverse
proxy, the gateway, bound to one listing per process, which a deployment
cannot run behind its own gateway or ingress.

An inference request's cost is unknown until it finishes, and the provider,
not the storefront, is on the request path. So the provider must admit
synchronously against something it holds, and the storefront, which sells and
keeps the commercial account, must price what the provider reports.

## What Changes

- **A metering service any ingress can call.** It runs in the provider's
  cloud as the plain HTTP upstream the deployment's own ingress forwards to,
  serving every route its configuration names. Before a model server sees a
  request, it verifies the key and reserves the request's upper-bound charge
  against the key's grant; it resolves the route and model from the inventory;
  it measures tokens from the response, streams included, forcing
  `stream_options.include_usage` and, on a client's disconnect, closing the
  upstream at the last usage its server reported or draining a server that
  reports usage only at the end, and settles what was measured. It must be in the response path to do so; no
  gateway product, and neither the storefront nor any marketplace product, is
  on the request path.
- **The ledger split.** The provider's authority keeps the key and its grant:
  a spending allowance, synchronously enforced by reserve and settle, equal in
  version 1 to the full purchase. The storefront keeps a commercial ledger fed
  by the provider's signed usage reports, which it pulls and prices itself.
- **Usage both ways.** The authority signs a usage report for each settled
  request, stating the charge it derived and the amount it debited; the
  storefront reads them by position, records each once and charges the debit,
  checking it against its own derivation; the
  provider stops admitting under a spent or revoked grant. Usage admitted
  beyond a grant is the provider's loss. Renewal is deferred: a top-up raises
  the allowance.
- **Evidence.** Every admitted request yields a signed usage report kept as
  dispute evidence; an open-weight model's count can be recounted with its
  public tokenizer. A failed upstream request costs nothing, and so does one
  whose model server reports no usage (`unmeasured`). A stream the meter cuts
  off at its hold's deadline is charged from what the meter read, and the free
  service a cut-off leaves is bounded and stated.
- **A thin meter, written here**, rather than an imported metering product.
- **The gateway goes.** `arkhai-api-gateway` is removed; the OpenAI request
  and usage parsing moves under `domains/inference`; the family's bearer gate
  gains reserve and settle, and a metered conformance trace.
- **A buyer reads the ledger.** The storefront key read states each metered
  key's ledger beside the authority's balance.

## Capabilities

### Modified Capabilities

- `inference`: the metering service, its pre-flight estimate, its measurement
  of streams, disconnects and failures, the `unmeasured` outcome, and the
  image-rate guard in place of the flat-charge guard; the gateway's
  requirements removed.
- `api-family`: the authority's reserve, settle and signed usage reports; the
  gate's reserve and settle; the storefront's commercial ledger and the key
  read's `ledger`; the gateway library and the selling bundle's consumption
  rule removed.
- `market-composition`: a storefront may keep a commercial ledger of priced
  usage, fed by the provider's reports.
- `test-compatibility`: the metered conformance trace; the inference lane's
  meter on lane time.
- `deployment-state`: the local inference stack runs the meter in place of the
  gateway.

## Non-Goals

- No dependency on a gateway product, and no TLS or host routing in the meter.
- No zero-knowledge or trusted-execution proofs of usage (version 2).
- No postpaid invoicing, and no renewal of a grant.
- No embeddings, image, or audio metering.
- No TypeScript or Rust replay of the metered trace
  (`qualify-inference-market`'s).

## Dependencies and Related Changes

- **Depends on** `price-api-family-options-in-shared-envelope` and
  `report-api-family-balances-to-buyers`, gating implementation: the charge is
  the pricing change's derivation over the price it pins, and the ledger
  extends the report change's key read. `inventory-api-family-routes`, from
  which the meter resolves the route and model, is archived.
- `add-inference-domain-contract` (archived) owns the usage record and its
  evidence, which this change fills and signs.
- `report-api-family-balances-to-buyers` reads the authority's balance; this
  change adds the storefront's ledger beside it in that read.
- `market-composition` says a storefront records never a balance; the owner's
  ledger split amends it.
- `qualify-inference-market` replays the metered trace in the other gates and
  follows this design for a response with no usage block.

## New paths

The paths this change creates, each marked possible where its design decides whether it does:

- `domains/inference/meter-service/` — the meter's distribution, `arkhai-inference-meter-service`, with its tests (D14)
- `domains/inference/src/arkhai_inference/openai.py` — the OpenAI request and response parsing (D14)
- `domains/inference/tests/test_openai.py`
- `domains/api/gate-ports/conformance/metered.json` — the metered conformance trace (D6)
- `domains/api/gate/tests/test_metered_conformance.py`
- `domains/api/authority/tests/integration/test_metering.py`
- `domains/inference/service/tests/integration/test_metering_routes.py`
- `domains/inference/service/tests/integration/test_double_dispatch.py`
- `domains/api/selling/tests/integration/test_usage_ledger.py`

## Impact

- Touched: the api family's authority (reserve, settle, holds, usage reports),
  gate (reserve, settle), selling library (the ledger) and gateway (removed);
  the metering service, replacing the gateway executable; the inference domain
  (request and usage parsing, the outcome, the guard); the storefronts' key
  read; the inference stack, scenarios and conformance trace.
- Wire: the authority's reserve, settle and usage-report read; the usage
  evidence's `debited`; the `metered_key` refusal of `consume`; `available` on
  a metered `402`; the key read's `ledger`. Database: the authority's holds and usage reports, by additive
  migrations to its released chain; the storefront's ledger. Deployment: the
  metering service replaces the gateway.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `api-family`,
      `market-composition`, `test-compatibility`, `deployment-state`, and the
      `inference` and `api-family` companions.
- [x] `docs/development/ARCHITECTURE.md` — the authority for a key's allowance
      and for the commercial ledger; the inference request flow; the family
      kit's distribution count.
- [x] `docs/development/TESTING.md` — the metered conformance trace.
- [x] `docs/development/ROADMAP.md` — the inference goal's gap row and current
      state.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — the meter's time-source row
      and the inference stack, both naming the gateway today.
- [x] `docs/guidance/repository/published-packages.md` and
      `manifests/release-components.json` — the gateway library's and the
      gateway executable's distributions removed, the meter's added.
- [x] `docs/operator-handbook.md` — the inference description naming the
      gateway.
- [x] The purposes of `openspec/specs/api-family/spec.md` and
      `openspec/specs/inference/spec.md`, which name the gateway.

### Knowledge to promote

- D1: the meter is the upstream an ingress forwards to, and why it must be in
  the response path — `openspec/specs/inference/spec.md`, its companion's
  role composition; the inference flow in `docs/development/ARCHITECTURE.md`,
  "Runtime service map".
- D2: one meter serves its configured routes, resolved from the inventory —
  `openspec/specs/inference/spec.md` and its companion.
- D3: reserve and settle at the authority, lazily lapsing holds —
  `openspec/specs/api-family/spec.md` and its companion's "The gate".
- D4: the tokenizer-free pre-flight bound — `openspec/specs/inference/spec.md`
  and its companion.
- D5: streams, disconnects, the deadline's cut-off, failures and `unmeasured` —
  `openspec/specs/inference/spec.md`.
- D6: the gate's reserve and settle, the gateway's removal, the metered trace —
  `openspec/specs/api-family/spec.md`, `openspec/specs/test-compatibility/spec.md`,
  `docs/development/TESTING.md`; the distribution table in the `api-family`
  companion.
- D7: signed usage reports read by position — `openspec/specs/api-family/spec.md`
  and its companion.
- D8: the storefront's commercial ledger — `openspec/specs/api-family/spec.md`
  and its companion.
- D9: the key read's `ledger` — `openspec/specs/api-family/spec.md` and its
  companion.
- D10: no permanent destination — renewal is deferred, recorded in the
  `api-family` companion's "Current limits" by D17's promotion.
- D11: the charge over the pinned price and the image-rate guard —
  `openspec/specs/inference/spec.md`.
- D12: no permanent destination — sequencing against two other changes.
- D13: the commercial ledger admitted — `openspec/specs/market-composition/spec.md`;
  the authority rows of `docs/development/ARCHITECTURE.md`, "Authority
  boundaries".
- D14: no permanent destination — where code lives is the code's; the meter's
  settings in `openspec/specs/inference/spec.md` with D1.
- D15: no permanent destination — held by the version bumps and migrations.
- D16: no permanent destination — the implementation cadence.
- D17: the ledger split and the provider's loss —
  `docs/development/ARCHITECTURE.md`, "Authority boundaries";
  `openspec/specs/api-family/architecture.md`, its conceptual model and
  current limits.
- D18: the grant as a spending allowance — `openspec/specs/api-family/spec.md`.
- D19: no permanent destination — the open question to the maintainers stays
  in this change's design.

## Status

Design settled. Reworked from its earlier starter proposal (holds on the
authority, behind the gateway) to the maintainers' design review of the
inference fork (2026-11-11).
