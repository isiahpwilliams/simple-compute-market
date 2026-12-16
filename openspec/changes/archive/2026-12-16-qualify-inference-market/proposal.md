## Why

One deal on one model at one seller proves the plumbing. A market has several sellers
serving one model, many requests arriving against one balance, and keys revoked or topped
up while a stream runs. Most of those cases are proven already, in the metering service's
and the authority's own suites. What nothing proves is two sellers of one model kept
apart, several requests through the meter against a short allowance, the meter's reading
of a running vLLM, and a purchase from the stack a seller generates, or the charge of a
request that stack was serving when it was stopped.

`test-compatibility` also requires the buyer plugins to run one profile matrix, which no
test shares between them. Four plugins ship, and it names two.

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
  once; and charges an unstreamed answer and a stream read to its end what vLLM reported,
  in the forms the model stub answers in. A target run by hand, which fails rather than
  skips. The development stack's `vllm` profile and the test read one pinned image and
  model.
- **The generated seller stack.** `make test-inference-seller-stack` buys a key from the
  stack `arkhai-inference` generates and spends it at its meter, then stops the stack
  while its meter serves a request and finds that request charged.
- **Buyer-profile matrix.** One set of cases in `arkhai-core-buyer`, run by the VM,
  API-credits, inference and bare-metal buyer plugins.
- **The Helm deal.** The release is made to pass the strengthened inference deal: the
  stub's control token, an operator at its authority, the lane's rates, and the scenario's
  settings.
- **Release qualification.** The second seller's scenario runs nightly with the deal. Each
  proof run by hand passes before the pre-closeout review, or leaves the change with its
  requirement. The TypeScript and Rust gates are recorded as unable to replay the metered
  trace.

Missing and late usage, retry safety, and the rotation of an unused key are proven
already; the design cites the tests and adds none (D6).

## Capabilities

### Modified Capabilities

- `inference`: a key's allowance and standing under concurrent requests, and two sellers'
  state kept apart.
- `test-compatibility`: the second seller in the lane, its time and its holds, the
  generated stack's proofs, the live vLLM, and the buyer-profile matrix naming all four
  buyer plugins.

## Non-Goals

- No new features. Every case exercises behaviour the domain has; ranking sellers by
  token rate, which nothing does, is among the features not added.
- No `arkhai.payments.v1` evidence, which is
  `settle-inference-through-arkhai-payments`'.
- No performance or load qualification beyond correctness under concurrency.
- No reserve or settle in the TypeScript or Rust gate, which no change owns; the change
  index records the gap.
- No repair of the bare-metal buyer beyond a trivial one: a defect the matrix finds there
  is recorded in the change index.

## Dependencies and Related Changes

- **Depends on** `strengthen-inference-end-to-end`, gating implementation: it rewrites
  the lane the second seller joins and adds the stub controls the generated stack's proof
  holds a stream with. Merging it leaves the Helm release unable to pass its scenario, and
  making the release pass is this change's first section (D2).
- `settle-inference-through-arkhai-payments` edits the same lane; whichever lands second
  reconciles it.
- `deliver-api-family-keys-without-storing` owns a key's re-delivery and rotation.
- `sign-multi-language-credits-middleware` signs the operations the non-Python gates have;
  the metered ones they lack are not its work.
- `hold-the-api-credit-lane-timers` replaces "Scenarios hold shared services for the whole
  module" whole, and must carry the second inference storefront's hold.
- `add-persistent-buyer-profiles` states the profile matrix this change supplies.

## Impact

- Touched: the inference lane's Compose overlay, configuration, development identities
  and scenarios; the metering service's integration tests and a target for the live one;
  `scripts/inference_seller_stack.py`, its market overlay and a buyer's configuration
  beside the seller's inputs; a conformance module in `arkhai-core-buyer` and the four
  buyer suites that run it; the `vllm` profile in `domains/inference/compose.yml`; the model
  stub's chart, and the release's authority principals, inference offers, end-to-end
  settings and render tests.
- Wire: none. Database: none. Deployment: none beyond the development lane.

## New paths

- `dev-env/identities/model-stub-control-token` (`strengthen-inference-end-to-end`'s, which
  its merge brings)
- `dev-env/identities/second-inference-service.ed25519`
- `dev-env/identities/second-inference-meter.ed25519`
- `dev-env/identities/second-inference.identity.env`
- `dev-env/identities/second-inference.storefront.secrets.toml`
- `dev-env/inference-meter/config-second-seller.yml`
- `dev-env/inference-seller/buyer.config.toml`
- `domains/inference/routes.inference.lane-second.yaml`
- `domains/inference/storefront/storefront.inference.lane-second.toml`
- `domains/inference/meter-service/tests/vllm/`
- `openspec/specs/inference/testing.md`
- `core/buyer/src/core_buyer/profile_conformance.py`
- `core/buyer/src/core_buyer/fixtures/loopback_market.py`
- `core/buyer/tests/unit/test_profile_conformance.py`
- `core/buyer/tests/integration/test_loopback_market.py`
- `domains/vms/buyer/tests/test_profile_conformance.py`
- `domains/apicredits/buyer/tests/test_profile_conformance.py`
- `domains/inference/buyer/tests/test_profile_conformance.py`
- `domains/bare_metal/buyer/tests/test_profile_conformance.py`

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `test-compatibility`, and the
      companion of each.
- [x] `docs/development/TESTING.md` — the inference lane's second seller, the generated
      stack's run, the live vLLM test, and the gates that cannot replay the metered trace.
- [x] `docs/development/DEPLOYMENT_AND_CONFIG.md` — what the inference lane's overlay
      binds for the second seller, and the model stub's control token in the release.
- [x] `docs/development/VALIDATION_RUNBOOK.md` — running the live vLLM test and the
      generated stack's proofs.
- [x] `docs/guidance/repository/deterministic-tests.md` — the second storefront among the
      holds an inference-lane module takes.
- [x] `docs/guidance/repository/compose-stacks.md` — the buyer's configuration among the
      generated stack's committed inputs.
- [x] `docs/guidance/repository/chart-render-tests.md` — what the model stub's and the
      release's render tests assert of the stub's control token and the authority's operator.
- [x] `docs/guidance/repository/test-placement.md` — how a buyer command without factories
      is tested, and where external-process tests sit.
- [x] `openspec/specs/inference/testing.md` — what the live vLLM test shows and how its
      expectations are derived.
- [x] `openspec/specs/marketplace-identity/testing.md` — the plugins that share the profile
      cases.
- [x] `docs/inference-seller-quickstart.md` — the vLLM version its example names.
- [x] `dev-env/identities/README.md` — the second seller's development identities.
- [x] `docs/development/ROADMAP.md` — Goal 10's completion and its gap row.

### Knowledge to promote

- D1: no permanent destination — `docs/guidance/engineering/test-levels.md` already
  states the rule.
- D2: `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Release topology", the model stub's
  control token and the authority's operator; `docs/development/TESTING.md`, "Lane time",
  the release's wall-time parties.
- D3: `openspec/specs/test-compatibility/spec.md`, "Two inference sellers of one model
  run in the inference lane", "The inference lane runs every party on lane time" and
  "Scenarios hold shared services for the whole module";
  `openspec/specs/test-compatibility/architecture.md`, "Lane time and the doubles' controls"
  and "Current limits"; `openspec/specs/inference/spec.md`, "Inference state is isolated";
  `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it
  explicitly"; `docs/development/TESTING.md`, "System Integration Tests (End-to-End)", the
  inference lane; `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Per-domain stack composition"; `dev-env/identities/README.md`, "The inference stack".
- D4: `openspec/specs/inference/spec.md`, "A key's allowance and standing bind each
  request at its reserve".
- D5: `openspec/specs/inference/spec.md`, "A key's allowance and standing bind each
  request at its reserve".
- D6: no permanent destination — the tests it cites and their requirements exist.
- D7: `openspec/specs/test-compatibility/spec.md`, "The meter's reading of usage is
  verified against a running vLLM"; `openspec/specs/inference/architecture.md`, "What a
  response is charged"; `openspec/specs/inference/testing.md`, "The meter's reading of
  vLLM's usage"; `docs/guidance/repository/test-placement.md`, "Test file layout";
  `docs/development/TESTING.md`, "Integration Tests";
  `docs/development/VALIDATION_RUNBOOK.md`, "Optional Environment-Dependent Local Tests";
  `docs/inference-seller-quickstart.md`, "A vLLM server in the stack".
- D8: `openspec/specs/test-compatibility/spec.md`, "A generated inference seller's stack
  is proven to sell and to charge through its stop"; `docs/development/TESTING.md`, "Smoke
  Tests (Deployment Validation)"; `docs/development/VALIDATION_RUNBOOK.md`, "Optional
  Environment-Dependent Local Tests"; `docs/guidance/repository/compose-stacks.md`, "A
  stack's configuration lives in committed files";
  `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition";
  `dev-env/identities/README.md`, "What each stack binds" and "Where each value comes
  from"; `openspec/specs/deployment-state/spec.md`, its evidence of a generated seller
  stack running.
- D9: `openspec/specs/test-compatibility/spec.md`, "Buyer profile compatibility is
  deterministic across domains"; `openspec/specs/marketplace-identity/testing.md`,
  "Marketplace Identity Verification"; `docs/guidance/repository/test-placement.md`,
  "Integration tests".
- D10: the unowned row in `openspec/changes/README.md`; `docs/development/TESTING.md`, the
  inference lane;
  `docs/guidance/repository/contract-conformance.md` already states which gate replays
  the metered trace.
- D11: `docs/development/TESTING.md`, "System Integration Tests (End-to-End)".
- D12: no permanent destination — where requirements sit is the specifications' own
  placement.
- D13: no permanent destination — nothing released changes.
- D14: no permanent destination — the implementation cadence.

## Status

Implemented and closed out. Both proofs run by hand passed, so none left the change (D11).
