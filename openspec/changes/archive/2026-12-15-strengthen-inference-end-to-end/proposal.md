## Why

The inference deal scenario proves a purchase buys a number of requests, but
it waits on wall-clock windows — a one-second poll outlasting the gate's verify
cache and exhausted-recheck window after a top-up, and a stream proven
unbuffered by the spread of its arrivals — asserts only the status of an
unlisted model's refusal, a status the model stub also answers, and reads a
balance only from delivered credentials: a charge is inferred by counting
requests until one is refused. Once inference is metered, a charge is a
token-derived amount, and only a balance read proves it.

## What Changes

- **No wall-clock waits.** The lane's meter runs its deployed gate settings,
  and a top-up is seen by the next request because every reserve asks the
  authority; the model stub gains a request journal, a held stream the scenario
  releases, and programmed faults, so a scenario synchronizes on what happened
  rather than on time.
- **Balances asserted directly**, through the storefront's key route, before
  and after the first purchase, after each request, refusal and failure, after
  a top-up and after a lane-time advance; the storefront's ledger is asserted
  once its loop is stepped. Expected charges are literal constants over the
  stub's token table, not read back from the response's usage.
- **Precise refusals.** An unlisted model, a bound above the free allowance and
  an out-of-scope key each have their own status, code and body, and the stub's
  journal shows no upstream call for any of them.
- **New scenarios:** a streamed charge, an upstream failure that costs
  nothing, a settle re-driven and debited once, and metered charges against
  expected token counts.
- **Lane parity**: the inference lane holds its storefront's and registries'
  loops for the whole module and advances only by its own steps, enforced by
  the source checks every holding lane meets.

## Capabilities

### Modified Capabilities

- `test-compatibility`: the inference end-to-end deal path's scenarios, the
  hold and stepping rules extended to the inference lane, and the model stub's
  controls.

## Non-Goals

- Multi-seller discovery, concurrency, cancellation and disconnect charging,
  revocation mid-stream, key rotation, and a lane against a protected real
  model server: `qualify-inference-market`'s.
- A transport failure between the meter and the model server, proven by the
  meter's integration tests.
- The API-credits lane's holds: `hold-the-api-credit-lane-timers`'.

## Dependencies and Related Changes

- **Depends on** `report-api-family-balances-to-buyers` (the route every
  balance assertion reads) and `meter-inference-usage` (the charges asserted,
  the ledger, and its rewrite of this scenario), each gating implementation.
  This change asks two things of the meter, to be stated in its documents
  before implementation: a reserve always asks the authority, with no exhausted
  short-circuit, and a non-2xx upstream answer is relayed to the client with
  its status and body.
- `price-api-family-options-in-shared-envelope` gives the offer's usage rates
  and the charge's derivation the constants follow.
- `hold-the-api-credit-lane-timers` modifies the same hold requirement for the
  API-credits lane; whichever archives second folds in the other's lane.
- `chart-inference-domain` runs this scenario under Helm, where the stub's
  control token, the holds and the re-drive's meter and operator credentials
  need its release's settings; whichever of the two lands second supplies them.
- `qualify-inference-market` splits the scenario's stub-control stages from
  those advancing the deal when it adds a lane against a real model server.

## Impact

- Touched: the inference scenarios, the model stub and its suite, the
  lane-double control contract and client, the lane hold checks, the inference
  lane's Compose overlay and configuration. The meter gains no setting.
- Wire: no market wire changes; the lane-double control contract gains the
  stub's journal and stream hold. Database: none.

## Permanent documentation impact

- [x] Existing subsystem specification — `test-compatibility` and its
      companion.
- [x] `docs/development/TESTING.md` — the inference lane and its doubles.
- [x] `docs/guidance/repository/deterministic-tests.md` and
      `docs/guidance/repository/deal-scenarios.md` — the lanes the hold rule
      covers.
- [x] `tools/lane-double-controls/README.md` — the stub's controls.
- [x] `docs/development/ROADMAP.md` — the inference goal's gap row.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — running the inference lane
      locally, and what a lane needs on Apple silicon.

### Knowledge to promote

- D1: balances read through the storefront's key route —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path"; `docs/development/TESTING.md`, the inference lane.
- D2: the ledger asserted after a stepped cycle —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path".
- D3: literal charges over the stub's token table —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path"; `docs/development/TESTING.md`, the inference lane's doubles.
- D4: the stub's controls on the lane-double contract —
  `openspec/specs/test-compatibility/spec.md`, "The model stub answers from
  programmed controls", "Lane double controls are typed deterministic steps"
  and "Each lane double reads injected time the scenario sets";
  `openspec/specs/test-compatibility/architecture.md`, "Lane time and the
  doubles' controls"; `tools/lane-double-controls/README.md`, "The controls";
  `docs/development/TESTING.md`, "Lane time".
- D5: what the journal records — `openspec/specs/test-compatibility/spec.md`,
  "The model stub answers from programmed controls".
- D6: refusals by status, code and body —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path".
- D7: the lane's meter runs its deployed gate settings, a top-up seen at
  once — `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end
  deal path"; `docs/development/TESTING.md`, the inference lane.
- D8: the stream proven by stepping — `openspec/specs/test-compatibility/spec.md`,
  "Inference end-to-end deal path".
- D9: an upstream failure costs nothing —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path".
- D10: a settle re-driven is debited once —
  `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal
  path".
- D11: the inference lane's holds — `openspec/specs/test-compatibility/spec.md`,
  "Scenarios hold shared services for the whole module" and "Pipeline
  scenarios advance only by their own steps";
  `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then
  advance it explicitly"; `openspec/specs/test-compatibility/architecture.md`,
  "Current limits".
- D12: no permanent destination — the module's shape is the code's, under
  "Dependency-aware e2e stages".
- D13: no permanent destination — where requirements sit is the
  specifications' own placement.
- D14: no permanent destination — `docs/guidance/repository/deal-scenarios.md`
  already admits these waits.
- D15: no permanent destination — nothing released changes.
- D16: no permanent destination — the implementation cadence.

## Status

Design settled. Starter proposal taken from the SCM maintainers' design review
of the inference fork (2026-11-11).
