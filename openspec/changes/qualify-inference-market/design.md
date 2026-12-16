# Design — qualify the inference market

## Context

Goal 10 is complete when inference is shown to work as a market rather than as one
deal at one seller. The domain's behaviour exists; this change adds evidence, and no
product feature.

What the tree proves before this change:

- **The meter against the real authority, in process**
  (`domains/inference/meter-service/tests/integration/`): two models behind one meter,
  the refusals `401`, `402`, `403` and `404`, the charge of measured usage, a stream
  relayed unbuffered, a client leaving a route that reports usage on every chunk and one
  that reports it at the end, several prompts' choices, the deadline's cut-offs, an
  upstream that fails or reports no usage, and a meter told to stop finishing and settling
  its stream.
- **The authority** (`domains/api/authority/tests/integration/`): two reserves that
  cannot both fit an allowance, a settle repeated or arriving after its usage hold
  lapsed, a hold never settled, a key revoked while its request runs, a top-up raising
  the allowance, issuance repeated, and an unused key's secret rotated.
- **The registry** (`core/registry/tests/integration/test_inference_spec.py`): each
  filter of the inference schema, the asset and the rate bounds among them.
- **The inference lane**, which the nightly run includes (`.github/workflows/e2e.yml`):
  one deal at one seller.

What nothing proves: two sellers of one model kept apart; many requests through the
meter on a key that covers only some; a revocation or a top-up while the meter holds a
request; the meter's reading of vLLM's usage against a running vLLM, which rests on
reading vLLM 0.10.2's source; a purchase from a stack `arkhai-inference` generates, or
the charge of a request that stack was serving when it was stopped; and the buyer
plugins against one profile matrix, which `test-compatibility` requires of VM and API
credits and no test shares between them.

The maintainers' review of the inference fork (2026-11-11) asks that no test wait on the
wall clock, that every charge be proven by a balance read through the buyer's route,
that refusals carry distinct codes, that expected charges be literals, that a failed
request cost nothing, that the provider register its routes, and that the meter work
behind any ingress.

### How this meets the changes beside it

- **`strengthen-inference-end-to-end`**, archived on its own branch, rewrites the lane
  this change extends: balances read through the storefront's key route, literal charges
  over the model stub's token table, distinct refusals, a held stream, an upstream
  failure, a settle repeated, the storefront's ledger, every timer held, and a stub with
  a journal and programmed controls. This change depends on it (D2), uses its helpers and
  controls, and repeats none of its stages.
- **`settle-inference-through-arkhai-payments`**, archived on its own branch, adds a
  payment deal to the same lane at the same one seller. Neither change needs the other;
  whichever lands second reconciles the lane's files.
- **`deliver-api-family-keys-without-storing`**, archived on its own branch, owns the
  re-delivery of a key's secret and the rotation of an unused key. Neither change needs
  the other.

The release this change is measured against is `marketplace-v0.4.0`, which carries no
`domains/inference`.

## Decisions

Every decision was answered by the orchestrating session under the owner's standing
delegation, each as recommended, and each conforms to `docs/development/ARCHITECTURE.md`
and the maintainers' review.

### D1 — Each case is proven once, at its lowest level

Only a case that needs two services to disagree or agree over the network is an
end-to-end scenario. Each of the proposal's cases is proven here:

| Case | Proven by |
|---|---|
| Two sellers of one model | The lane (D3) |
| Many requests on one short allowance | The authority's tests, and a meter test (D4) |
| Revocation mid-stream, and a top-up in flight | The authority's tests for its own half, and two meter tests (D5) |
| Rotation of an unused key | The authority's tests, and `deliver-api-family-keys-without-storing` |
| Cancelled streams, several choices and prompts | The meter's tests, and a live vLLM (D7) |
| Missing and late usage, and retries | The tests that exist (D6) |
| A purchase from a generated stack, and the charge of a request it was serving when stopped | The generated stack's run (D8) |

Rejected: every case in the lane, which repeats existing tests in the slowest suite and
makes one change's assertions live in two places
(`docs/guidance/engineering/test-levels.md`).

### D2 — The change builds on the strengthened lane

`strengthen-inference-end-to-end` gates this change's implementation. D3 extends the
lane it rewrites, and D8 holds a stream with the stub control it adds. The orchestrating
session merges its branch into this one before implementation; planning does not wait. A
trial merge conflicts in `Makefile`, `docs/development/DEPLOYMENT_AND_CONFIG.md`,
`docs/development/ROADMAP.md`, `openspec/changes/README.md` and
`e2e-tests/tests/unit/test_lane_identity_settings.py`.

The merge brings an obligation. The Helm run selects `e2e_inference_deal`
(`scripts/validate_slice.py`, `HELM_SCENARIOS`), and the strengthened scenario fails
where a setting is missing: the stub's address and control token, the administrator
settings of the storefront's and registries' holds, and the meter and operator
credentials of its repeated settle. That change leaves them to whichever of it and the
inference chart lands second, and the chart is in this branch. They belong to the merge;
where the merge arrives without them, they are this change's first piece of work.

Rejected: staying independent of it. The second seller would be written against a lane
about to be replaced, and D8's stream would be timed rather than held.

### D3 — A second full seller runs in the lane

The lane runs a second seller: its own inference service, metering service and
storefront, with their own identities, databases and volumes, beside the first and
sharing the registry, the chain and the model stub. One authority serves one storefront,
so a second storefront alone is no second seller. Its services, like every party of the
lane, run on lane time and are named in the runner's lane-time parties; its storefront's
loops are held for every module the lane selects, through the same hold helper, and the
source check on the lane's holds covers them.

It offers the same `model_id` as the first with another quantization and higher token
rates, in the same asset, so the existing deal's rate-bounded query still matches the
first seller's listing alone.

A module of its own, under its own marker, proves:

- a search by `model_id` finds both listings, a rate bound leaves the first seller's, and
  a quantization filter leaves the second's;
- a purchase from each delivers that seller's own address;
- the first seller's key is refused `401` at the second's meter, reaching no model server
  and leaving the key's balance as it was;
- a request at each seller is charged that seller's literal charge, the other seller's
  key unchanged, every balance read through its own storefront's key route.

The buyer needs no setting for the second seller: it pins registries, and verifies a
storefront by the publisher its listing names.

The buyer's comparison is the registry's filters. Nothing ranks sellers by token rate,
since every inference credit is priced at one base unit, and adding a ranking would be a
feature. Filtering by asset stays the registry suite's.

Rejected: the generated stack as the second seller in the lane, since it runs on wall
time and a run never mixes the two; and a second seller beside the generated stack in
D8's run, which is cheaper and leaves the lane alone, but is run by hand, where a
scenario the repository's own stack can run belongs on every pipeline run
(`docs/guidance/engineering/system-tests.md`).

### D4 — Concurrency without overdraft is proven at the meter

One integration test sends N requests at once through the meter, against the real
authority, on a key whose allowance covers the bounds of k, with the model server holding
its answers until told. Exactly k reach the model server; the other N−k are refused `402`
with the purchase pointer while the k are still held. Released, the k are answered and
the balance has fallen by exactly k charges. The test waits on the k arrivals and the
N−k answers, never on a duration.

Rejected: a lane scenario over the stub's hold. It would add no service boundary the
meter's test leaves out.

### D5 — A key's lifecycle under a running request is proven at the meter

Two integration tests against the real authority, each with the stream held by the test:

- **Revoked mid-stream.** The key is revoked through the authority's route after the
  stream has begun. The stream completes and is charged, and the key's next request is
  `403`.
- **Topped up in flight.** A second request is refused `402` while the first holds most
  of the allowance; the key is topped up; the second is then admitted, with the first
  still running. Each settles once.

Rotation is not tested again here (D1). Rejected: lane stages, and leaving both to the
authority's tests, which never run the meter.

### D6 — Missing usage, late usage and retries gain no test

Each is proven already, and is cited rather than repeated:

- no usage reported: `test_a_model_server_reporting_no_usage_settles_unmeasured_and_releases_the_hold`
  and `test_a_stream_reporting_no_usage_settles_unmeasured`, at the meter;
- a hold never settled, or settled late: `test_a_hold_is_never_settled` and
  `test_a_settle_arrives_after_its_hold_lapsed`, at the authority;
- a settle repeated: `test_a_settle_is_repeated` at the authority, the metered
  conformance trace at the gate, and across services the strengthened lane;
- issuance repeated: the authority's `test_keys_service.py`.

### D7 — The meter's reading of vLLM is verified against a running vLLM

An external-process integration test in the meter's suite runs the meter and the real
authority in process in front of vLLM's CPU server, in a container whose image is pinned
by digest, serving a small public model pinned by revision, with no credential. It cuts
two streams short on a `continuous_usage` route: one prompt with several choices, and
several prompts. For each it requires that the request is settled `cancelled` with each
choice's tokens and each prompt's once, and that the key's balance falls by that charge.

What it expects is derived apart from the meter: the test captures the bytes vLLM sent
the meter, counts each choice's tokens from their per-token detail, and takes each
prompt's tokens from what vLLM reports for that prompt alone, unstreamed. Reading the
expectation from the cumulative usage the meter reads would prove nothing.

The default suite skips it, naming its target. Its own make target fails, never skips,
where Docker, the image or the model cannot be had. It is run by hand and its run
recorded: it downloads an image and a model, and vLLM's CPU build needs processor
features a hosted runner does not promise.

Where vLLM's answer differs from what the meter assumes, the meter's fix is this
change's when it is small, and a change of its own otherwise.

Rejected: a lane against vLLM, which re-proves the repository's own services and rests
every charge on a model's output; and deferring it, which leaves the stub's behaviour an
unverified claim (`docs/guidance/engineering/testing.md`).

### D8 — The generated stack sells, and charges the request it was stopped while serving

`make test-inference-seller-stack` (`scripts/inference_seller_stack.py`) gains two
proofs, between the steps it has:

1. Once the stack sells, a buyer purchases a key from it through the buyer CLI, calls the
   model at the stack's meter, and the balance read through its storefront's key route
   falls by the literal charge.
2. The stub is programmed to hold a stream after its first chunk, and the buyer begins
   one. `docker compose stop` is started. Once Docker's events record that the meter was
   told to stop, the stream is released. The buyer's stream ends whole, and the meter has
   exited before the authority is told to stop, the order the script requires today.
3. The stack is started again on its kept volumes, and the balance has fallen by the held
   stream's literal charge.

The release follows Docker's event and never a delay, so the request is in flight when
the stop begins in every run. The stub's controls are bound in
`compose.inference-seller.yml`, with the lane's public development token. The run stays
on wall time, and stays run by hand.

Whether the buyer runs from the end-to-end runner's image or in the tool's container is
planning's.

Rejected: a second script and target, which would build and start the same stack twice.

### D9 — The buyer plugins run one profile matrix

`arkhai-core-buyer` ships one set of cases as a contract fixture, in
`core_buyer/fixtures/`, as `docs/guidance/engineering/testing-python.md` places a fixture
a higher package consumes. Each plugin's suite supplies how it begins a fresh effect and
how it resumes a run, and runs every case:

- a fresh run signs as the selected profile, and follows a change of selection;
- recovery signs as the profile the run recorded, whatever is selected since;
- a missing profile, and one whose principal differs from the run's, are refused before
  any authenticated effect;
- a credential canary is absent from the run log, configuration, output, and errors.

The VM, API-credits and inference buyers run it. The API-credits and inference plugins
share the family's buying library, and each still runs the matrix through its own plugin,
since the plugin is what a buyer installs. "Buyer profile compatibility is deterministic
across domains" names inference with them. The matrix replaces no test of core's resolver
or of a plugin refused for lacking the injection contract.

`add-persistent-buyer-profiles` marks this matrix done in its tasks; its remaining work
is unchanged, and closeout notes in its index row where the matrix is.

Rejected: testing inference alone, which leaves the requirement's "same matrix" untrue,
and leaving the matrix to that change.

### D10 — The non-Python gates are recorded as blocked

Neither the TypeScript nor the Rust gate offers reserve or settle, so neither can replay
the metered trace, and offering them is `sign-multi-language-credits-middleware`'s.
`docs/development/TESTING.md` states that only the Python gate replays it, and the
closeout evidence records the other two as blocked, naming that change.

Rejected: adding the operations here.

### D11 — What is release-qualified, and by which run

The second seller's scenario joins `E2E_INFERENCE_MODULE`, so the nightly run and a
change's validation select it with the deal. The Helm release has no second inference
seller, so the Helm run reports the scenario as not run. D7 and D8 are run by hand on the
commit closeout carries, and their runs recorded; one that could not be made is recorded
as unrun, naming its cause.

Rejected: running all of it nightly, for the reasons D7 gives.

### D12 — Where the requirements and documents go

`test-compatibility` gains requirements beside those the strengthened lane rewrites,
so no delta restates one of them: the second seller in the lane, the generated stack's
proofs, and the live vLLM. Its buyer-profile requirement is modified (D9).

`inference` states what the new meter tests prove, as one added requirement on
allowance and standing under concurrent requests, and its "Inference state is isolated"
covers two sellers.

Rejected: editing the requirements the strengthened lane rewrites, which would have two
changes restate one text.

### D13 — No compatibility is owed

`marketplace-v0.4.0` carries no inference domain, and this change alters no wire form,
stored record or configuration key a release shipped. `arkhai-core-buyer` takes a minor
version for the fixture it ships.

### D14 — Implementation cadence

One round of two sessions, reviewed once:

1. The Helm settings where D2's merge leaves them owed; the second seller and its
   scenario (D3); the meter's concurrency and lifecycle tests (D4, D5); the profile
   matrix (D9).
2. The live vLLM test and its target (D7); the generated stack's proofs (D8); the
   documents (D10–D12).

Rejected: two reviewed rounds, since the pieces are largely independent.

## Risks

- **The lane grows by three services.** A hosted runner that cannot hold them fails the
  lane's start, which the first pipeline run shows.
- **The vLLM CPU image has not been run here.** Its images are published for amd64 and
  arm64; whether one serves the pinned model on a developer's machine is the target's
  first run to show.

## Open Questions

None.
