## Why

One deal on one model at one seller proves the plumbing. A market has several
sellers serving overlapping models, buyers holding several keys, streams that
are cancelled, requests that arrive concurrently against one balance, keys that
are rotated or revoked mid-session, and usage that arrives late or not at all.
`test-compatibility` requires a release-qualified per-domain deal path and a
deterministic buyer-profile matrix across domains; this change delivers both for
inference and broadens the evidence to the cases that break real markets.

## What Changes

- **Multi-seller discovery.** Two storefronts publishing the same `model_id` at
  different rate cards; the buyer filters and ranks by rate and asset
  client-side; each seller's listings, keys, and balances stay isolated.
- **Concurrency.** Many concurrent requests against one key whose balance
  covers only some of them: holds serialize admission, no overdraft, no
  double-charge, and the refused requests receive `402` with the purchase
  pointer.
- **Streaming and cancellation.** Cancelled streams are charged for produced
  tokens only. On a `continuous_usage` route the meter closes the upstream when
  the client disconnects and charges the usage reported, so a client that leaves
  before any usage is reported is charged the request rate only; on another
  route the meter reads the upstream to its end and charges the whole response.
  Against live vLLM, a stream of several choices and of several prompts cut short on a
  `continuous_usage` route is charged every choice's tokens and each prompt's
  once, which the metering service's own suite shows only over scripted chunks.
- **Credential lifecycle.** Rotation of an unused newly issued key, revocation
  mid-stream (the current request completes and settles; the next is `403`),
  and top-up of an existing key while requests are in flight.
- **Missing and late usage.** An upstream that returns no `usage` block is
  settled `unmeasured`, charged nothing; a hold whose settle never arrives
  lapses at its deadline and is charged nothing, and the free allowance the
  key's next reserve states shows it released.
- **Retry safety.** Repeated `settle` with one idempotency key charges once;
  repeated issuance for one obligation issues once; a lost settle
  acknowledgement is recovered by identity.
- **A generated seller stack.** A buyer purchases from a stack `arkhai-inference`
  generates and spends the key at its meter. The stack is then stopped with
  `docker compose stop` while the meter serves a request, and that request's usage is
  found charged. `make test-inference-seller-stack` shows the order of that stop with
  the meter idle, and makes no purchase.
- **Buyer-profile matrix.** The inference plugin runs the same selected-primary
  and retained-recovery profile matrix VM and API credits run, with secret
  canaries absent from every artifact.
- **Cross-language conformance.** The metered conformance fixture is replayed
  by whichever of the TypeScript and Rust gates
  `sign-multi-language-credits-middleware` has brought forward; the others are
  recorded as blocked, not skipped silently.
- **Release qualification.** `e2e_inference_deal` and its extensions are
  release-qualified on the nightly pipeline with the evidence the closeout
  requirement names.

## Capabilities

### Modified Capabilities

- `inference`: multi-seller, concurrency, cancellation, lifecycle, and
  late-usage behavior is normative.
- `test-compatibility`: the inference domain satisfies the per-domain deal
  path and buyer-profile matrix requirements.

## Non-Goals

- No new features. Every case here exercises behavior a prior change in the
  campaign defined.
- No fiat (`arkhai.payments.v1`) evidence; Alkahest is the only mechanism this
  campaign composes.
- No performance or load qualification beyond correctness under concurrency.

## Dependencies and Related Changes

- **Depends on** `meter-inference-usage` and `package-inference-seller`.
- `sign-multi-language-credits-middleware` governs which non-Python gates can
  be qualified.
- `repair-multi-storefront-scenario` owns the provisioning-side fix that lets
  two storefronts share one development stack; inference's two-seller case
  needs the registry and settlement halves of that, not the provisioning half,
  and should not wait on it unless inspection shows otherwise.

## Impact

- Touched: the e2e scenario package, development identities for a second
  inference seller, the conformance fixture, `TESTING.md`.
- Wire: none. Database: none. Deployment: a second inference storefront in the
  development stack, and a seller stack `arkhai-inference` generates, run beside it or
  apart as the design decides.

## Permanent documentation impact

- [x] Existing subsystem specification — `inference`, `test-compatibility`.
- [x] `docs/development/TESTING.md` — the inference lane and its blocked
      non-Python gates.
- [x] `docs/development/ROADMAP.md` — Goal 10's completion test.

## Status

Design phase. `tasks.md` is authored when `meter-inference-usage` and
`package-inference-seller` are accepted.
