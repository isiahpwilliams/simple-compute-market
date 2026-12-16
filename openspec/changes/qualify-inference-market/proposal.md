## Why

One deal on one model at one seller proves the plumbing. A market has several sellers
serving one model, many requests arriving against one balance, and keys revoked or topped
up while a stream runs. Most of those cases are proven already, in the metering service's
and the authority's own suites. What nothing proves is two sellers of one model kept
apart, several requests through the meter against a short allowance, the meter's reading
of a running vLLM, and a purchase from the stack a seller generates, or the charge of a
request that stack was serving when it was stopped.

`test-compatibility` also requires the buyer plugins to run one profile matrix, which no
test shares between them.

## What Changes

- **A second seller in the inference lane.** A second authority, metering service and
  storefront offer the same `model_id` at another quantization and higher rates. The
  buyer finds both, tells them apart with the registry's filters, and buys from each;
  each seller's address, keys and balances stay its own.
- **Concurrency.** Through the meter, N requests at once on a key that covers k of them:
  k are forwarded and charged, and the rest are refused `402` with the purchase pointer.
- **Credential lifecycle.** Through the meter, a key revoked mid-stream finishes and is
  charged for its request, and its next is `403`; a key topped up while a request runs is
  admitted again, each request settled once.
- **Live vLLM.** The meter in front of a running vLLM charges a cut-short stream of
  several choices, and one of several prompts, each choice's tokens and each prompt's
  once. A target run by hand, which fails rather than skips.
- **The generated seller stack.** `make test-inference-seller-stack` buys a key from the
  stack `arkhai-inference` generates and spends it at its meter, then stops the stack
  while its meter serves a request and finds that request charged.
- **Buyer-profile matrix.** One set of cases in `arkhai-core-buyer`, run by the VM,
  API-credits and inference buyer plugins.
- **Release qualification.** The second seller's scenario runs nightly with the deal. The
  TypeScript and Rust gates are recorded as blocked from the metered trace.

Missing and late usage, retry safety, and the rotation of an unused key are proven
already; the design cites the tests and adds none (D6).

## Capabilities

### Modified Capabilities

- `inference`: a key's allowance and standing under concurrent requests, and two sellers'
  state kept apart.
- `test-compatibility`: the second seller in the lane, the generated stack's proofs, the
  live vLLM, and the buyer-profile matrix naming inference.

## Non-Goals

- No new features. Every case exercises behaviour the domain has; ranking sellers by
  token rate, which nothing does, is among the features not added.
- No `arkhai.payments.v1` evidence, which is
  `settle-inference-through-arkhai-payments`'.
- No performance or load qualification beyond correctness under concurrency.
- No reserve or settle in the TypeScript or Rust gate, which is
  `sign-multi-language-credits-middleware`'s.

## Dependencies and Related Changes

- **Depends on** `strengthen-inference-end-to-end`, gating implementation: it rewrites
  the lane the second seller joins and adds the stub controls the generated stack's proof
  holds a stream with. Merging it brings the Helm settings its scenario needs, which are
  this change's where the merge arrives without them (D2).
- `settle-inference-through-arkhai-payments` edits the same lane; whichever lands second
  reconciles it.
- `deliver-api-family-keys-without-storing` owns a key's re-delivery and rotation.
- `sign-multi-language-credits-middleware` owns the non-Python gates' metered operations.
- `add-persistent-buyer-profiles` states the profile matrix this change supplies.

## Impact

- Touched: the inference lane's Compose overlay, configuration, development identities
  and scenarios; the metering service's integration tests and a target for the live one;
  `scripts/inference_seller_stack.py` and its market overlay; a fixture in
  `arkhai-core-buyer` and the three buyer suites that run it; the end-to-end chart values,
  where D2's merge leaves them owed.
- Wire: none. Database: none. Deployment: none beyond the development lane.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `test-compatibility`, and the
      `inference` companion.
- [x] `docs/development/TESTING.md` — the inference lane's second seller, the generated
      stack's run, the live vLLM test, and the gates that cannot replay the metered trace.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — running the live vLLM test and the
      generated stack's proofs.
- [x] `dev-env/identities/README.md` — the second seller's development identities.
- [x] `docs/development/ROADMAP.md` — Goal 10's completion and its gap row.

### Knowledge to promote

- D1: no permanent destination — `docs/guidance/engineering/test-levels.md` already
  states the rule.
- D2: no permanent destination — it orders this change's work; the Helm deal's settings
  are in the chart values and `docs/development/TESTING.md`, "System Integration Tests
  (End-to-End)".
- D3: `openspec/specs/test-compatibility/spec.md`, "Two inference sellers of one model
  run in the inference lane"; `openspec/specs/inference/spec.md`, "Inference state is
  isolated"; `docs/development/TESTING.md`, the inference lane.
- D4: `openspec/specs/inference/spec.md`, "A key's allowance and standing bind each
  request at its reserve".
- D5: `openspec/specs/inference/spec.md`, "A key's allowance and standing bind each
  request at its reserve".
- D6: no permanent destination — the tests it cites and their requirements exist.
- D7: `openspec/specs/test-compatibility/spec.md`, "The meter's reading of usage is
  verified against a running vLLM"; `openspec/specs/inference/architecture.md`, "What a
  response is charged"; `docs/development/TESTING.md`, "Integration Tests";
  `docs/development/VALIDATION_RUNBOOK.md`, "Optional Environment-Dependent Local Tests".
- D8: `openspec/specs/test-compatibility/spec.md`, "A generated inference seller's stack
  is proven to sell and to charge through its stop"; `docs/development/TESTING.md`, the
  generated stack's run; `docs/development/VALIDATION_RUNBOOK.md`, "Optional
  Environment-Dependent Local Tests".
- D9: `openspec/specs/test-compatibility/spec.md`, "Buyer profile compatibility is
  deterministic across domains".
- D10: `docs/development/TESTING.md`, the inference lane;
  `docs/guidance/repository/contract-conformance.md` already states which gate replays
  the metered trace.
- D11: `docs/development/TESTING.md`, "System Integration Tests (End-to-End)".
- D12: no permanent destination — where requirements sit is the specifications' own
  placement.
- D13: no permanent destination — nothing released changes.
- D14: no permanent destination — the implementation cadence.

## Status

Design settled.
