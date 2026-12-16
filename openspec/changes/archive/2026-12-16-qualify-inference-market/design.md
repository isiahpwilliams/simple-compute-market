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
credits and no test shares between them, though a bare-metal and an inference plugin ship
beside those two.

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
and the maintainers' review. Design review 03's triage amended D2, D3, D7 to D12 and D14
under the same delegation.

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
(`scripts/validate_slice.py`, `HELM_SCENARIOS`), and the strengthened scenario cannot
pass against the release as this branch's charts render it. That change leaves the work to
whichever of it and the inference chart lands second, and the chart is in this branch. It
is more than settings:

- **The model stub's chart.** The stub serves its controls only from a token file, and the
  chart mounts no volume and its schema refuses an unknown key. The template and the
  schema gain the token's Secret, and the release supplies it.
- **The release's authority.** Its `trusted_principals` name a seller and a service. It
  gains the operator, `admin`, as whom the scenario reads usage reports.
- **The release's offers.** The lane's prompt rate is now `100000000000000250000` for a
  million tokens, and the release's is `100000000000000000000`. The release takes the
  lane's, which the render test holds it equal to, or every literal charge is wrong.
- **The removed delay.** The stub no longer reads `MODEL_STUB_CHUNK_DELAY_SECONDS`, which
  the release's values, the chart's values and the render tests still state.
- **The scenario's settings.** The end-to-end profile and its secret profile gain the
  stub's address and control token, the administrator settings of the storefront's and
  registries' holds, and the meter's and operator's credentials.
- **The authority's time.** The release leaves its inference authority out of the parties
  it requires to be on wall time because that authority names no administrator to read its
  status. With the operator that reason is gone, so the release names it. The meter stays
  out: on wall time it serves no time control to read.

This is this change's first section, whether or not the merge commit carries part of it:
the section holds the release to this list and to a passing Helm deal.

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

Every module holds both storefronts' loops, so whether the second listing exists when a
module starts depends on whether its storefront derived it before the hold. The new module
steps `listing-derivation` at each storefront before it searches. The existing deal's
module steps the first storefront alone and is not changed: its query matches one listing
either way, so it proves nothing about the second.

Three things follow from leaving that module's stages, query and literals as they are, and
from the Helm release running it with one inference seller:

- The storefront hold takes every storefront the run's `lane_time` section names, as the
  registry hold already takes every registry it names. The module keeps the fixtures it
  lists; the lane holds both sellers' storefronts, and the release the inference one with
  the other domains' it names, until the module ends. A setting that named the second
  storefront alone would leave its absence unnoticed.
- The second seller's settings are a section of their own, `inference_second`, so the
  release owes none of them: its render test requires every `inference` setting the
  scenarios read.
- What the two modules share — the query, the purchase, the request and the reads that
  assert a charge — moves to `helpers/inference_lane.py`, and the deal module imports it.

A module of its own, under its own marker, proves:

- a search by `model_id` finds both listings, a rate bound leaves the first seller's, and
  a quantization filter leaves the second's;
- with both listed, the existing deal's own query matches the first seller's alone;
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
authority in process in front of vLLM's CPU server, in a container, with no credential.
A meter serves a model by one route, so the test composes a meter for each form of report,
one whose route is `continuous_usage` and one whose route is not, both in front of the one
server. It makes four requests:

- **Two streams cut short** at the `continuous_usage` meter: one prompt with several
  choices, and several prompts. Each is settled `cancelled` with each choice's tokens and
  each prompt's once.
- **An unstreamed answer, and a stream read to its end,** at the other meter. Each is
  settled `completed` with what vLLM reported. These are the two forms the model stub
  answers in, which every lane's, Helm's and generated stack's charge rests on, so the test
  also requires vLLM's bytes to have the stub's form: usage in the body, and, streamed, in
  one last chunk with no choices and in none before it.

Each request's charge is read as the fall in the key's balance.

**When the client leaves.** A running vLLM cannot be held, so the cut is an event: the
client leaves once the first chunk of every choice has reached it. Every prompt and choice
has then reported to the meter, which relays a chunk only after reading it. The request
ignores the end-of-sequence token and asks for as many tokens as the model's context
leaves, so its generation is far from its end at that point; were it to end first, the
request would settle `completed` and the test would fail, never pass.

Correction, from the implementation: the client leaves once every choice has reached it
three times. After one token a cumulative count equals a count of that chunk alone, so a cut
at the first chunk passes a meter that adds the chunks' counts up. And a stream read whole
settles `cancelled` too once its client has left, so the test also requires every choice to
have stopped short of its limit.

**What a cut stream is expected to cost** is derived apart from the meter. The request asks
for `logprobs`, which gives each chunk its tokens. The test captures the bytes the meter
read from vLLM, counts each choice's tokens in the whole events among them, and takes each
prompt's tokens from what vLLM reports for that prompt alone, unstreamed. What vLLM
produced and the meter had not read when it closed the stream is not expected. Reading the
expectation from the cumulative usage the meter reads would prove nothing.

**The image and the model** are the development stack's own. The `vllm` profile in
`domains/inference/compose.yml` states both, and the test reads them there, so the stack
and the evidence cannot name different builds. The profile moves from a build of `v0.10.2`
published for amd64 alone to vLLM's own CPU image at `v0.35.0`, published for amd64 and
arm64, pinned by digest, and its model is pinned by revision. Its command is checked
against that version by the test's run. The seller quickstart's example names the same
version, and the `inference` companion states which version the reading was verified
against.

The default suite skips the test, naming its target. Its own make target fails, never
skips, where Docker, the image or the model cannot be had. It is run by hand and its run
recorded (D11): it downloads an image and a model, and vLLM's CPU build needs processor
features a hosted runner does not promise.

Where vLLM's answer differs from what the meter assumes, the meter's fix is this
change's when it is small, and a change of its own otherwise.

Rejected: a lane against vLLM, which re-proves the repository's own services and rests
every charge on a model's output, so the stub-control stages
`strengthen-inference-end-to-end` left to be split for such a lane stay whole; deferring
it, which leaves the stub's behaviour an unverified claim
(`docs/guidance/engineering/testing.md`); a relay holding the stream between the meter and
vLLM, which could hide vLLM's real framing; and keeping `v0.10.2`, whose CPU image a
developer's arm64 machine has no build of.

### D8 — The generated stack sells, and charges the request it was stopped while serving

`make test-inference-seller-stack` (`scripts/inference_seller_stack.py`) gains two
proofs, a sale and a charge through the stop, in three steps among those it has:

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
on wall time, and stays run by hand, for the reason D11 gives.

The buyer runs in a container of its own beside the tool's, `arkhai-core-buyer` installed
there from the wheelhouse with the inference buyer plugin, as a buyer of a generated stack
installs it. Its configuration is committed with the seller's inputs in
`dev-env/inference-seller/`. The container is amd64, as the seller's images are, since
`alkahest-py` publishes no Linux arm64 wheel.

Rejected: a second script and target, which would build and start the same stack twice;
and the end-to-end runner's image, which adds an image build to the target and proves
nothing of the buyer's installation.

### D9 — The buyer plugins run one profile matrix

`arkhai-core-buyer` ships one set of cases in `core_buyer/profile_conformance.py`, in the
form core's domain conformance has (`core/src/market_core/domain_conformance.py`): a case
object a plugin's suite fills in, and functions that assert. It is not a contract fixture,
which is a builder and a validator for a message's shape
(`docs/guidance/engineering/contract-fixtures.md`).

The case object holds two hooks. One begins a fresh effect through the plugin's own
command, and the other resumes a recorded run through it. Each is given the profile store
and run-log directory the case prepared, and returns the principals the plugin's requests
were signed as, whether one reached the seller's storefront, and everything it wrote. One
function per case drives them:

- a fresh run signs as the selected profile, and follows a change of selection;
- recovery signs as the profile the run recorded, whatever is selected since;
- recovery signs as the principal the run recorded, though its profile has rotated since
  and keeps that principal as a retained one;
- a missing profile, and one whose principal differs from the run's, are refused before
  any authenticated effect;
- a credential canary is absent from the run log, configuration, output, and errors.

Both recovery cases also require that a request of the resumed run reached its seller, so
that a plugin refusing the run after a registry read does not pass. They check it last, and
a suite holding a known refusal there matches its expected failure to that check alone.

A failed case raises `AssertionError`, and the module imports no test framework, which an
installed buyer does not need. A suite that runs the cases requires the version of
`arkhai-core-buyer` that ships them in its test dependencies; no plugin's runtime bound
moves, since no plugin's code uses them.

The four shipped plugins run it: VM, API credits, inference and bare metal. The API-credits
and inference plugins share the family's buying library, and each still runs the matrix
through its own plugin, since the plugin is what a buyer installs. Bare metal's is a test
adapter over the two identity factories its commands have, `fresh_identity` and
`recovery_identity`, left in place so that they resolve from the prepared store. A defect
the matrix finds in the bare-metal buyer is recorded as an unowned row in the change index,
and fixed here only where the fix is trivial; the case it fails is then named in that row
and in the suite, never passed over silently.

"Buyer profile compatibility is deterministic across domains" names all four. The matrix
replaces no test of core's resolver or of a plugin refused for lacking the injection
contract.

`add-persistent-buyer-profiles` marks this matrix done in its tasks; its remaining work
is unchanged, and closeout notes in its index row where the matrix is.

Rejected: testing inference alone, or leaving bare metal out, either of which leaves the
requirement untrue of a plugin that ships; and leaving the matrix to that change.

### D10 — The non-Python gates are recorded as unable to meter

Neither the TypeScript nor the Rust gate offers reserve or settle, so neither can replay
the metered trace. No change owns offering them: `sign-multi-language-credits-middleware`
signs the three operations those gates have, verify, consume and batch consume. The gap is
an unowned row in `openspec/changes/README.md`, taken up when a gate in either language is
wanted in front of a metered service. `docs/development/TESTING.md` states that only the
Python gate replays the trace, and the closeout evidence records the other two as not run,
naming that row.

Rejected: adding the operations here; and widening the signing change to take them, which
enlarges a change that has no design yet for a gate nobody has asked for.

### D11 — What is release-qualified, and by which run

The second seller's scenario joins `E2E_INFERENCE_MODULE`, so the nightly run and a
change's validation select it with the deal. The Helm release has no second inference
seller, so the Helm run reports the scenario as not run.

D7's and D8's targets are run by hand, and each must pass at least once before the
pre-closeout review, its run recorded with the commit it ran on. A later commit that
changes what a target exercises, the merge before closeout among them, is followed by
another passing run. A proof that cannot be made to pass leaves the change: its test or
steps and its requirement are withdrawn, and its gap stays in the roadmap, so Goal 10 is
not recorded as complete on evidence nobody has seen.

Each target is run by hand for a reason of its own. The live vLLM test's is D7's. The
generated stack's needs no model and no processor feature, and could be scheduled. It is
not yet, because no release carries the tool, so no seller runs a stack a regression would
reach, and because most of what it rests on is held already: in `make test`, by the tool's
tests, which load what it renders with each service's own loader, and by the static checks
that the meter alone depends on the authority and has longer to stop than a usage hold
lasts; and nightly by the lane, which runs the same three services. What stays
unseen until a person runs the target is a fault in the generated stack as it runs, the
order of its stop among them. That is an unowned row in `openspec/changes/README.md`, taken
up when a release first carries the tool.

Rejected: running the live vLLM test nightly, for the reasons D7 gives; a scheduled job for
the generated stack now, which builds six images and a wheelhouse each night for a tool
nobody can install yet; and recording a proof that could not be made as unrun while its
requirement becomes permanent.

### D12 — Where the requirements and documents go

`test-compatibility` gains three requirements: the second seller in the lane, the generated
stack's proofs, and the live vLLM. Three of its requirements are modified: the
buyer-profile one (D9), and the two that enumerate the inference lane's parties and holds,
"The inference lane runs every party on lane time" and "Scenarios hold shared services for
the whole module", so that each rule is stated once and covers both sellers.

The delta writes those two from the text `strengthen-inference-end-to-end` archived, which
is this branch's permanent text once D2's merge is made; the session that implements D3
compares the two again after the merge. `hold-the-api-credit-lane-timers` replaces the
second of them whole, and its index row says what it must carry.

`inference` states what the new meter tests prove, as one added requirement on
allowance and standing under concurrent requests, and its "Inference state is isolated"
covers two sellers.

Rejected: stating the second seller's time and holds in the added requirement alone, which
leaves two incomplete statements of one rule.

### D13 — No compatibility is owed

`marketplace-v0.4.0` carries no inference domain, and this change alters no wire form,
stored record or configuration key a release shipped. `arkhai-core-buyer` takes a minor
version for the cases it ships (D9). The model stub's chart and the umbrella chart that
packages it each take one version step for D2's template and schema. The metering service
and the buyer plugins change only in their tests and test dependencies, which no wheel
carries, so they keep their versions.

### D14 — Implementation cadence

One round of three sessions, reviewed once:

1. The Helm release made to pass the strengthened deal (D2), a section of its own.
2. The second seller and its scenario (D3); the meter's concurrency and lifecycle tests
   (D4, D5); the profile matrix (D9).
3. The live vLLM test and its target (D7); the generated stack's proofs (D8); the
   documents (D10–D12). It runs both targets, so that D11's passes exist when the round is
   reviewed, or the round shows which could not be made.

Rejected: two reviewed rounds, since the pieces are largely independent; and two sessions,
since the Helm work is larger than the settings it was first taken for.

## What implementation settled

Choices the decisions left open, each with its reason.

**The Helm release (D2).**

- The stub's chart takes `controlTokenSecret`, and derives `MODEL_STUB_CONTROL_TOKEN_FILE`
  in its ConfigMap beside the settings the container reads through `envFrom`. The chart so
  sets no `env` entry, and the pod rolls when the setting changes. A value the chart does
  not read and the derived setting are refused by name; the retired
  `MODEL_STUB_CHUNK_DELAY_SECONDS` is ignored, having no successor (review 13, F4).
- The release's operator is account 10 of the development mnemonic and the lane's is
  account 9, which is release 2's provisioning signer. A setting copied between the two
  names the wrong principal.
- `helm/tests/test_release_topology.py` reads the settings the release owes from
  `scenarios/inference/` alone, so `helpers/inference_lane.py` reads none.

**The second seller (D3).**

- Its services are written out in the lane's overlay rather than extended from the first
  seller's: the checks read an overlay as plain YAML, where `extends` and `!reset` say
  nothing. `test_lane_compose.py` holds each to the first seller's image, health check,
  memory limit, platform and start order.
- Its rates are 300000000000000.25 and 3000000000000000 base units a token, so its charges
  too lie past 2^53, and most prompts leave a fraction to round up.
- The storefront hold takes no fixture: it builds a client for every storefront `lane_time`
  names, which on the Helm release includes Bob's and the API-credits one.
- Its inference service takes its time source and trusted principals as container
  variables, as the first seller's and the credits service do. How those services are
  configured is not this change's.
- Nothing ranks sellers, so a purchase whose query matches both takes whichever the
  registry returns first: a scenario that buys names one seller by a filter only it meets.

**The meter's tests (D4, D5).** A request that ought to be refused is sent with the model
server answering at once, and bounded, and a held stream is released in a `finally`. A
wrongly admitted request would otherwise hang the test, as would a failure while a stream
is held, since the meter's shutdown waits for it.

**The profile cases (D9).**

- `PluginRun` carries the exit code, so a refusal is proved and not only silence; counts an
  unsigned or wrongly signed request among those sent; and must have shown something, so
  output not captured never passes for output without a secret.
- The credential is sought in everything the case's buyer holds but its credential files,
  as itself, a Python literal, hex and both base64 alphabets, through a terminal's wrapping
  and JSON's escaping. The keys are derived, so that no wheel holds the canary.
- `core_buyer/fixtures/loopback_market.py` ships beside the cases: one registry and one
  storefront on loopback HTTP. The VM and family commands have no factories to replace, so
  a suite drives them through their real clients, and the suites would otherwise each hold
  this double. It takes `/api/v1/` alone for the storefront's, so a resume refused after a
  registry read does not count as reaching its seller.
- `negotiate --from` refuses every open Alkahest run of the API-credit and inference
  plugins. The defect is in the family's buying library and predates this change; repairing
  it needs a decision on what a run records of the stage that opened it, so it is an
  unowned row. The bare-metal buyer has no defect the cases find.

**The running vLLM (D7).**

- `v0.35.0` did not start in the stack's profile as it stood. Its processes share 160 MiB,
  past a container's default 64 MiB of shared memory, so the profile states `shm_size`; and
  it refuses to reserve more key-value cache than is free, so the profile reserves 1 GiB,
  some 45 whole contexts of the model.
- The test's key is priced at one base unit a prompt token, a thousand a completion token
  and one a request, so a charge shows both counts.
- The harness refuses a service stating anything it does not give the container, so the
  container cannot drift from the stack's.

**The generated stack (D8).**

- The buyer creates its profile with `market profile create`, which imports a key by
  reference; `market profile import` takes a legacy `[Identity]` file. `market` reads only a
  credential file its user alone may, so the container copies the mounted one for itself.
- The stub is programmed from its own container, which holds the token, and the key is read
  and used inside the buyer's, so neither is in a command the run states. A purchase that
  fails after the key is delivered prints it with the rest of what `market` said, of a stack
  that is then removed.
- The release follows the meter's signal by well under a second, so the stream never nears
  the meter's own limits.

## Risks

- **The lane grows by three services.** A hosted runner that cannot hold them fails the
  lane's start, which the first pipeline run shows.
- **The vLLM CPU image has not been run here.** `v0.35.0` is published for amd64 and arm64;
  whether it serves the pinned model on a developer's machine is the target's first run to
  show. Where it does not, another machine is needed before the pre-closeout review, or the
  proof and its requirement leave the change (D11).
- **The meter was written from `v0.10.2`'s source.** A later version may report usage
  otherwise. The live test shows it, and D7 says whose the fix is.

## Open Questions

None.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | None: `docs/guidance/engineering/test-levels.md` already states the rule |
| D2 | `docs/development/DEPLOYMENT_AND_CONFIG.md#release-topology`; `docs/development/TESTING.md#lane-time`; `docs/guidance/repository/chart-render-tests.md` |
| D3 | `openspec/specs/test-compatibility/spec.md`, "Two inference sellers of one model run in the inference lane", "The inference lane runs every party on lane time" and "Scenarios hold shared services for the whole module" (archive); `openspec/specs/test-compatibility/architecture.md`, "Lane time and the doubles' controls" and "Current limits"; `openspec/specs/inference/spec.md`, "Inference state is isolated" (archive); `docs/guidance/repository/deterministic-tests.md#pause-the-loop-then-advance-it-explicitly`; `docs/development/TESTING.md`, "System Integration Tests (End-to-End)"; `docs/development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition`; `dev-env/identities/README.md`, "The inference stack" |
| D4, D5 | `openspec/specs/inference/spec.md`, "A key's allowance and standing bind each request at its reserve" (archive) |
| D6 | None: the tests it cites, and their requirements, exist |
| D7 | `openspec/specs/test-compatibility/spec.md`, "The meter's reading of usage is verified against a running vLLM" (archive); `openspec/specs/inference/architecture.md#what-a-response-is-charged`; `openspec/specs/inference/testing.md#the-meters-reading-of-vllms-usage`; `docs/guidance/repository/test-placement.md#test-file-layout`; `docs/development/TESTING.md`, "Integration Tests"; `docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests`; `docs/inference-seller-quickstart.md#a-vllm-server-in-the-stack` |
| D8 | `openspec/specs/test-compatibility/spec.md`, "A generated inference seller's stack is proven to sell and to charge through its stop" (archive); `openspec/specs/deployment-state/spec.md`, "Evidence"; `docs/development/TESTING.md`, "Smoke Tests (Deployment Validation)"; `docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests`; `docs/guidance/repository/compose-stacks.md#a-stacks-configuration-lives-in-committed-files`; `docs/development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition`; `dev-env/identities/README.md` |
| D9 | `openspec/specs/test-compatibility/spec.md`, "Buyer profile compatibility is deterministic across domains" (archive); `openspec/specs/marketplace-identity/testing.md`, "Marketplace Identity Verification"; `docs/guidance/repository/test-placement.md#integration-tests` |
| D10 | `docs/development/TESTING.md`, the inference lane; the gap, an unowned row of `openspec/changes/README.md` |
| D11 | `docs/development/TESTING.md`, the inference lane's table of runs; the absent scheduled run, an unowned row of `openspec/changes/README.md` |
| D12, D13, D14 | None: where requirements sit, what compatibility was owed, and the cadence are change history |
| D2, D8, as shipped | `openspec/specs/deployment-state/spec.md`, the scenario "The local release completes an inference deal" and "Evidence", and `openspec/specs/test-compatibility/spec.md`, "A run uses one time source throughout", each corrected after the archive |
| What implementation settled | The code, configuration and tests it describes; no document states more than they do |

Roadmap: `docs/development/ROADMAP.md`, "Goal 10 — Sell metered inference as its own market
domain", loses this change's gap row, the result absorbed into the goal's current state. The
goal stays open on the two gaps other changes own.

Change index: this change's row in Goal 10's campaign, `in closeout`, its notes current and
its link the archived directory; the campaign's dependency graph is unchanged until archive
cleanup. The row of `add-persistent-buyer-profiles` says where the profile matrix is. That of
`hold-the-api-credit-lane-timers` already says its delta keeps both inference storefronts'
holds. The unowned rows this change's work opened stand: the non-Python gates (D10), the
refused Alkahest resume (D9), the generated stack's absent scheduled run (D11), the one-shot
buyers' unread configuration, and the buyer template's capitalized tables.
