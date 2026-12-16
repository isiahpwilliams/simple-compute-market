# Design — strengthen the inference end-to-end lane

## Context

`e2e_inference_deal`
(`e2e-tests/tests/e2e/roles/scenarios/inference/test_inference_deal_buyer_cli.py`)
proves a purchase buys a number of requests by inferring each charge rather than
observing it:

- **Uncharged** is proven by spending every remaining credit (stage e), or by buying
  again and reading the delivered balance (stage f).
- **Exhaustion** is found by counting requests until one is refused (stage g).
- **A top-up** is found by polling a request once a second for up to twenty seconds
  (stage h). The poll outlasts two of the gate's windows: its verify cache, three
  seconds in the stack (`INFERENCE_GATEWAY_VERIFY_TTL_SECONDS=3`,
  `domains/inference/compose.yml`), which the lane does not override, and its
  exhausted-recheck window, five seconds by default
  (`domains/api/gate/src/arkhai_api_gate/config.py`, `exhausted_recheck_seconds`),
  inside which the gate answers `402` without asking the authority
  (`gate.py`, `_charge`). A verify cache of zero clears both, since a fresh
  verification of a valid key resets the exhausted flag; the API-credits lane relies on
  exactly that (`compose.apicredits-lane.yml`, `APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS=0`).
- **An unbuffered stream** is proven by timing (stage i): the arrivals must spread over
  at least half the stub's 0.3-second pause per chunk.
- **The unlisted model's refusal** is asserted by status alone (stage e), a status the
  model stub also answers for an unknown model, though with another body
  (`e2e-tests/model-stub/src/inference_model_stub/app.py`), and nothing shows the
  request never reached the model server. The `402` (stage g) and the `403` (stage f)
  already assert their codes.

Once `meter-inference-usage` lands, a charge is a token-derived amount rather than one
credit per request, and counting requests proves nothing; only a balance read does.

The maintainers' review of the inference fork (2026-11-11) asks of this lane: no
wall-clock waits; balances asserted directly through the buyer's balance route;
distinct error codes for refusals; a model stub that logs requests; expected charges as
literal constants, not read back from the response's usage.

### The changes this design stands on

Each is designed on its own branch; this change's dependencies gate its implementation
only.

- **`report-api-family-balances-to-buyers`** (archived on its branch) adds the
  storefront route `GET /api/v1/keys`, signed by the buyer and answering
  `OwnerKeysResponse` (its D4, D5), the typed call `arkhai_api_buying.keys.read_storefront_keys`,
  the buyer command `keys` (its D8), and the authority's balance on the gate's `402`
  (its D6). Its notes leave the lanes' balance assertions to this change.
- **`meter-inference-usage`** (planned) replaces the gateway with a meter that reserves
  a request's upper-bound charge before the model server and settles measured usage
  after (its D3); refuses `404 model_not_found`, `403` and `402 insufficient_credits`
  with `balance`, `available` and `required` (its D2, D3); has the authority sign usage
  reports carrying `debited` and serve them to `seller` by position (its D7); and has the
  storefront keep a commercial ledger it reads into the key read as `ledger` (its D8,
  D9). Its section 9 rewrites this scenario so its requests are charged the stub's
  fixed usage at the option's token rates, and its task 10.4 leaves asserting the ledger
  in the lane to this change. This change builds on that rewrite. It also asks two
  things of the meter that the meter's design leaves unsaid, each an obligation of
  this change's dependency, to be stated in the meter's own documents before this
  change is implemented (design review 03, F1 and F3):
  - **A reserve always asks the authority.** The meter's reserve path keeps no
    exhausted short-circuit: once the authority refuses a reserve for credit, the
    key's next request is reserved at the authority again, not answered `402` from
    the gate's recheck window (`gate.py`, `_charge`'s exhausted check). A top-up is
    then visible to the next request at the deployed defaults (D7).
  - **A failed upstream answer is relayed.** A non-2xx answer of the model server
    reaches the client with its status and body, as the gateway the meter replaces
    relayed them (the family's removed gateway library, its proxy's `forward`),
    while the request settles `failed` (D9).
- **`price-api-family-options-in-shared-envelope`** (in implementation) states usage
  rates in each settlement option's `price.usage` and on the offer's settlement clause
  (its D1, D6), derives a charge as one exact ceiling over decimal rates (its D7), and
  carries quantities and balances exactly (its D3, D9).
- **`deliver-api-family-keys-without-storing`** (in implementation) leaves the lanes
  unchanged; the scenario still reads a delivered secret from the buyer's private store.
- **`chart-api-family-domains`** (in implementation) moves the inference chart to
  `chart-inference-domain`, which runs `e2e_inference_deal` under Helm on wall time,
  with a model stub in place of a model server. Whichever of this change and
  `chart-inference-domain` lands second supplies the Helm run's settings this change
  needs: the stub's control token file, the storefront's and the registries'
  administrator settings the holds use, and D10's meter and operator credential
  settings (design review 03, F7).

`hold-the-api-credit-lane-timers` (ready for design) modifies "Scenarios hold shared
services for the whole module" for the API-credits lane, as D11 here does for the
inference lane; neither gates the other.

The release this change is measured against is `marketplace-v0.4.0`, which carries no
`domains/inference`.

## Decisions

Every decision below was settled by the owner, answered by the orchestrating session
under the owner's standing delegation, each as recommended and each conforming to
`docs/development/ARCHITECTURE.md` and the maintainers' review. Design review 03's
triage amended them the same way: D7 is replaced (its F1), and D4, D5, D8–D13, D15
and D16 are amended, each amendment naming its finding.

### D1 — Balances are read through the storefront's key route

Every balance the scenario asserts is read with `read_storefront_keys` against the
inference storefront's `GET /api/v1/keys`, signed as the lane's buyer principal and
verified against the storefront's publisher principal, the lane settings the scenario
already reads. The checkpoints:

- before the first purchase, the key ids the read lists are recorded, so a module rerun
  against a running stack still passes;
- after the first purchase, the read lists exactly one key beyond those, holding the
  quantity bought;
- after each charged request, its literal charge less;
- after each refusal and after the upstream failure, unchanged;
- after the top-up, the quantity added;
- after the lane-time advance and its request, the literal charge less.

Rejected: the buyer command, `market inference keys --json`. It asks only storefronts
the buyer's runs name, so it cannot read before the first purchase, and the balance
change proves the command by unit tests. Rejected also: the delivered credentials'
`balance`, the reading this change replaces.

Conforms: the read goes directly through the balance route, as the maintainers ask; no
authority moves.

### D2 — The storefront's ledger is asserted in the lane

With the storefront's loops held (D11), the scenario steps the storefront's usage-ledger
loop once through its `run-cycle` and then reads the key: `ledger.charged` is the sum of
the literal charges the scenario expects, and `ledger.remaining` equals `balance`. This
stands on `meter-inference-usage` registering that loop with the storefront's lifecycle
controller, so the lifecycle pause holds it and a step runs it.

Consequence of `meter-inference-usage`'s task 10.4. Conforms: the storefront is the
authority for its commercial ledger (`meter-inference-usage` D13).

### D3 — Expected charges are literal constants over the stub's token table

The model stub reports usage from a token table in its source, keyed by prompt, with a
default row for any prompt it does not hold:

```python
TOKEN_TABLE = {
    "hello": Usage(prompt_tokens=9, completion_tokens=12),
    "count to three": Usage(prompt_tokens=11, completion_tokens=7),
}
DEFAULT_USAGE = Usage(prompt_tokens=16, completion_tokens=16)
```

A streamed reply reports the same counts in its usage chunk. The scenario states each
expected charge as a literal, with its arithmetic in a comment; it neither reads the
response's `usage` nor imports the table:

```python
# "hello": 9 prompt tokens at 250000 per million, 12 completion tokens at 1000000
# per million, and a request rate of 2: 2.25 + 12 + 2 = 16.25, charged 17.
HELLO_CHARGE = 17
```

The lane's offer states usage rates chosen so at least one expected charge is a
fractional sum, which exercises the derivation's one ceiling
(`price-api-family-options-in-shared-envelope` D7). Each request is sent as fixed bytes
with `max_tokens` set, so the bound the meter reserves (`meter-inference-usage` D4), and
the `402`'s `required`, are literals too. The figures above are illustrative; the
implementation fixes the table, the rates and the constants together.

Rejected: one fixed usage for every request, as `meter-inference-usage`'s task 9.2
leaves the stub — a flat per-request charge would pass the same assertions.

Conforms: expected charges are literal constants, not read back from the response.

### D4 — The stub serves controls on the lane-double control contract

The model stub serves controls under `/test/`, on the shared contract of
`tools/lane-double-controls`, behind a control token as a bearer token. It reads the
token from a mounted file its configuration names, as the lane doubles read theirs
from their fixture documents and as `meter-inference-usage` D14 keeps the meter's
(design review 03, F10), and serves controls only when that file is configured, which
the lane's overlay alone does; the full local stack's stub serves none.

| Route | Control |
|---|---|
| `GET /test/journal?after=<seq>` | the requests received after `seq`, in order, and the last sequence number |
| `POST /test/rules` | install a when→then rule: a `refusal` answering a status and code, or a hold of a matching stream after a number of chunks |
| `GET /test/rules` | list rules with their matched and waiting counts |
| `DELETE /test/rules/{rule_id}` | remove a rule |
| `POST /test/rules/{rule_id}/resume` | release the streams a hold rule holds |

The journal is never reset: it only grows, as lane time only moves forward.

The stub's place in the contract (design review 03, F6):

- **Party.** `model-stub` joins the contract's `Double` and `ControlParty`. It serves
  no time control, since it reads no time a party checks, and the lane-time fixture
  leaves it out of the doubles it sets.
- **Match keys.** `route` (`chat` or `completions`), `model` and `stream` (`"true"`
  or `"false"`), as strings like every rule's `match`. Every rule states its `match`,
  and an unknown key is refused with the contract's typed code, installing nothing.
- **Actions.** `refusal` and a new `hold_stream_after_chunks`, the number of chunks
  sent before the hold. A hold whose `match` does not state `stream: "true"` is
  refused at install. The contract's transport faults are not admitted for the stub.
- **Resume.** The stub serves the contract's `POST /test/rules/{rule_id}/resume`,
  which until now only the mediation double serves; it releases every stream the rule
  holds, and a rule holding none answers with nothing released.
- **Refusal body.** A refusal answers its status with OpenAI's error envelope, as the
  stub's own `404` and its producer do: `{"error": {"message": …, "type": …, "code":
  <the rule's code>}}`.

The typed client in `lane_double_controls` gains the journal read, the hold and the
stub's resume, and the stub's own suite proves each control through that client over
HTTP, as "Lane double controls are typed deterministic steps" asks of every double's
controls.

Convention: the lane doubles' one typed control contract. Rejected: reading the stub's
container log, which reaches a service other than through its interface; a control of
the stub's own outside the contract, a second control surface for the harness.

Conforms: a model stub that logs requests, reached through an explicit test controller.

### D5 — The journal records what the model server received

Each journal entry carries its sequence number, the request path, the JSON body as
received, and whether the request carried an `Authorization` header:

```json
{"entries": [{"seq": 7, "path": "/v1/chat/completions",
              "body": {"model": "stub-instruct", "stream": true, "max_tokens": 16,
                       "stream_options": {"include_usage": true},
                       "messages": [{"role": "user", "content": "hello"}]},
              "authorization": false}],
 "last": 7}
```

A stage that asserts no request reached the model server reads `last` before its
request and finds no entry after it. `GET /test/journal` with no `after` reads from
the start; an `after` at or beyond `last` answers no entries and the same `last`; an
`after` that is not a non-negative integer is refused with the contract's typed code.
A body that is not JSON is journalled as `null` (design review 03, F6).

The lane's routes configure no upstream credential, so the model server receives no
`Authorization` header at all, and the scenario asserts `authorization: false` on the
deal's journalled requests: `meter-inference-usage`'s "The buyer's credential stops
at the meter", proven end to end (design review 03, F8).

Rejected: recording every header, or the `Authorization` value, which no stage asserts
and which would keep a credential in a record the harness reads.

### D6 — Each refusal is asserted by its status, code and body

Each refusal asserts its exact status, its `error` code and its body, that the journal
gained no entry, and that the balance is unchanged:

| Request | Answer |
|---|---|
| A model no route of the meter serves | `404`, `{"error": "model_not_found"}` |
| A bound above the key's free allowance | `402`, `error` `insufficient_credits` with `balance`, `available` and `required` as literals and the purchase pointer |
| A key bought under the other route's listing | `403`, `{"error": "key_out_of_scope"}` |

The balance read replaces the extra top-up purchase stage f made only to prove its key
was uncharged.

Consequence of `meter-inference-usage` D2 and D3 and
`report-api-family-balances-to-buyers` D6. Conforms: distinct error codes for
refusals.

### D7 — The lane's meter runs its deployed gate settings; a top-up is seen at once

The lane overrides none of the meter's gate settings: its verify cache and
exhausted-recheck window are the ones a deployment runs. A top-up is visible to the
key's very next request because every admission reserves at the authority
(`meter-inference-usage` D3), the verify cache never refuses a valid key for its
balance (`gate.py`, `_verify_denial`), and a reserve keeps no exhausted short-circuit
— the obligation this change places on the meter ("The changes this design stands
on"). A meter that kept the recheck window on its reserve path would fail the top-up
stage, a refusal a paying buyer would meet in production. Stage h's poll is removed,
and the meter gains no settings.

Settled at design review 03 (F1), replacing the earlier decision that zeroed both
windows in lane-only configuration. Rejected: zeroing both, which tests a configuration
no deployment runs and would hide a post-top-up refusal; zeroing the recheck window
alone, which still overrides a production setting; running the gate's cache on
injected time, which makes every top-up stage move lane time past the cache's
lifetime.

Conforms: no wall-clock waits, at the settings a deployment runs.

### D8 — A streamed charge and an unbuffered relay are proven by stepping

The scenario installs a stub rule holding a matching stream after its first chunk and
requests a streamed completion. It reads the first content event, bounded, while the
rule reports one stream waiting, then resumes the rule and reads the stream to its end.
It asserts:

- the first event arrived while the stub held the rest, so the meter relays as it
  receives;
- the reply's pieces join to the stub's reply, and the client's stream carries no
  usage-only chunk, as the client asked for none;
- the journal shows the meter forwarded `stream_options.include_usage: true`, with
  `authorization: false` (D5);
- the balance falls by the stream's literal charge;
- once the stream has ended, the hold rule reports no stream waiting.

The hold rule is deleted in a finaliser whatever the stage's outcome, so a stage that
fails between the install and the resume leaves no stream parked at the stub and no
rule for the next module or a rerun (`test-determinism.md`, "Leave nothing held";
design review 03, F4).

The lane drops the stub's chunk pause (`MODEL_STUB_CHUNK_DELAY_SECONDS` in
`compose.inference-lane.yml`, `stub_chunk_delay_seconds` in
`e2e-tests/config/config-inference-lane.yml`).

Rejected: the arrival-spread assertion, a duration. Conforms: no wall-clock waits.

### D9 — An upstream failure costs nothing

The scenario installs a stub refusal rule answering `500` on the chat route, sends a
request, and asserts that the client receives the stub's status and error body as the
meter relays them (the relay this change asks of the meter, "The changes this design
stands on"; design review 03, F3), that the journal shows the call reached the stub,
and that the balance is unchanged. It then steps the storefront's usage-ledger loop
once and reads the ledger: its `charged` is unchanged, so a `failed` report charges
nothing in the ledger (design review 03, F9). The refusal rule is deleted in a
finaliser whatever the stage's outcome, since a `500` rule left installed would fail
every later chat request (design review 03, F4). Should `meter-inference-usage` merge
without the relay in its requirements, the rebase narrows this assertion to a non-2xx
answer, keeping the journal, balance and ledger assertions. A transport failure before
any answer is left to the meter's integration tests.

Conforms: the review's failed upstream requests cost nothing.

### D10 — A settle re-driven is debited once

The harness reads the authority's usage reports as the authority's operator, its
`admin` principal, whose read acknowledges nothing: a `seller`'s read records the
reports before it as received, which is the storefront's to say (implementation
review 11, F2). It takes the report of the streamed request (D8), found by the
request identity the scenario recorded for it — not the latest report, which after
D9 is the upstream failure's, debited nothing, so re-sending it could not show a
second debit (design review 03, F2). It asserts that report's recorded `debited` is
the stream's literal charge, then re-sends its settle to the authority as the meter's
`service` principal, signed with the meter's public lane development signing
credential, which a new lane setting names:

- the same usage answers the recorded outcome, and the balance is unchanged;
- other usage is refused `request_mismatch`, and the balance is unchanged.

Stepping the storefront's usage-ledger loop again then leaves the ledger unchanged.

Rejected: leaving re-drive to the authority's integration tests and the metered
conformance trace alone, which drops a scenario the proposal names; a fault proxy
between the meter and the authority, a new double for one stage.

Conforms: each call goes through a typed client, and the authority alone decides a
debit.

### D11 — The inference lane holds its timers and advances only by its own steps

Every module `E2E_INFERENCE_MODULE` selects holds, for the whole module, the inference
storefront's lifecycle loops and the lifecycle loops of the lane's three registries,
through the lane's `storefront_loops_held` and `registry_loops_held` fixtures built on
the shared helpers. `test_scenario_lane_holds.py`'s table of lanes gains
`E2E_INFERENCE_MODULE` with those two holds, and `test_scenario_cleanup_order.py` gains
the inference scenario directory. "Pipeline scenarios advance only by their own steps"
extends to the inference lane.

The meter's route refresh (`meter-inference-usage` D2) is the one timer left running:
the lane changes no route during a module, so its effect is constant across the module.

With the loops held, the deal makes these steps (design review 03, F14):

- `alkahest-chain-probe`, then `listing-derivation`, before discovery, as the scenario
  does today;
- the usage-ledger loop before each ledger read: D2's, D9's, and D10's re-step;
- any other held loop — `capacity-events`, `settlement-servicing`,
  `negotiation-watchdog` — stepped by the stage whose assertion needs its transition,
  and only there; which of them the purchase and the top-up need is read from the
  storefront's purchase path at planning ("Notes for planning").

`hold-the-api-credit-lane-timers` modifies the same requirement for the API-credits
lane; whichever of the two archives second folds the other's lane into its text. The
API-credits lane's own gap stays that change's.

Convention: `hold-the-api-credit-lane-timers` D1 and D2. Conforms: every lane that
holds uses the same mechanism.

### D12 — The module holds a deal test and a metering test

The module keeps `test_inference_full_deal` — discovery through teardown, including the
refusals, the streamed charge, the top-up and the lane-time advance — and adds
`test_inference_metering`, which takes the deal's key through `require_state` and runs
the upstream failure, the settle re-drive and the ledger's re-read. A metering stage
whose prerequisite the deal did not produce skips naming the missing state field.

The scenario runs only against the model stub, under Compose and under Helm alike, so
"Shared stages never depend on a double" (`docs/guidance/engineering/test-doubles.md`)
finds no stage shared with a real model server, and the stages touching the stub's
controls (D6, D8, D9) are not split from those advancing the deal. Splitting them is
`qualify-inference-market`'s when it adds a lane against a real model server (design
review 03, F13).

Convention: "Dependency-aware e2e stages" and the shared `DomainDealState`.

### D13 — The requirements are `test-compatibility`'s

The inference lane's requirements are `test-compatibility`'s: "Inference end-to-end
deal path" gains the balance, refusal, stream, failure, re-drive and ledger scenarios;
"Scenarios hold shared services for the whole module" and "Pipeline scenarios advance
only by their own steps" name the inference lane; and a new requirement states the
model stub's controls. Two requirements the stub's joining the contract would
otherwise leave contradicted are modified too (design review 03, F5): "Lane double
controls are typed deterministic steps" names the model stub, its journal and its
stream hold, and "Each lane double reads injected time the scenario sets" excepts the
stub, which has no time source. The `inference` specification is unchanged: nothing
here changes what the domain does; the reserve and relay this change asks of the
meter are `meter-inference-usage`'s to state.

### D14 — The remaining bounded waits stay

The buyer CLI's polling of its own purchase (`--poll-interval`,
`--settlement-timeout`) and the scenario's bounded `wait_for_event` reads wait only for
an effect of the scenario's own request, which
`docs/guidance/repository/deal-scenarios.md` admits.

### D15 — Compatibility

None is owed. The scenario, the model stub and the control contract are test code no
release carries, and the meter, which `marketplace-v0.4.0` does not carry, gains no
setting from this change (D7).

### D16 — Implementation cadence

One round, implemented in two sessions, then closeout:

1. **The stub and the lane's configuration**: the token table, the journal, the
   controls and their typed client and suite, and the lane's stub configuration (D3,
   D4, D5).
2. **The scenario and the lane's rules**: the scenario's rewrite, the holds and their
   source checks, and the documentation (D1, D2, D6–D12).

## Notes for planning

- **Before implementation.** Neither dependency is on this branch's base:
  `report-api-family-balances-to-buyers` is archived on its own branch and
  `meter-inference-usage` is planned. Before implementation starts, the orchestrating
  session brings those branches into this one, or the landing branch once they have
  merged there, and the deltas under `specs/` are rebased onto the specifications as
  they leave them — the meter's rewrite of the lane names the meter where this branch's
  text names the gateway, and `price-api-family-options-in-shared-envelope`'s rewrite
  of the same requirement, which both dependency branches carry, says "a
  materialization carrying the selected option's price" where this delta still says
  "the listing's rate card" (design review 03, F11). Before then, the two obligations
  this change places on the meter (a reserve always asks the authority; a failed
  upstream answer is relayed) are stated in `meter-inference-usage`'s documents, or
  D7 and D9 are revisited.
- **The held loops the deal steps.** Read at planning from the storefront's purchase
  path, which the family's selling library gives both api-family storefronts: the
  buyer's purchase and top-up need no timer. Negotiation is answered inside the
  buyer's requests, and settle verifies, issues and delivers inside its own request
  (`domains/api/selling/src/arkhai_api_selling/route_services.py`, `settle`).
  `settlement-servicing` only collects a delivered deal's escrow, `capacity-events`
  only follows the quota ledger after a sale — the lane's routes carry capacities far
  above what the deal buys, so both listings stay open — and `negotiation-watchdog`
  only abandons an idle negotiation, which the deal never leaves. No assertion needs
  any of these transitions, so under D11 no stage steps them: the purchase's and the
  top-up's escrows stay uncollected while the module runs, as
  `hold-the-api-credit-lane-timers`' Q1 (a) describes for its lane. The stages step
  only `alkahest-chain-probe`, `listing-derivation` and the usage-ledger loop (D11).
  A run that shows a stage waiting on another loop's timer is a finding for the
  implementation's review, not a step added in passing.
- **Test levels**, provisional. The stub's table, journal and controls at application
  integration level, through the typed client over HTTP in the stub's suite; the hold
  check by `e2e-tests/tests/unit/test_scenario_lane_holds.py` and
  `test_scenario_cleanup_order.py`; everything else end to end in the inference lane.
- **Validation on macOS.** The inference lane runs in Compose and in the pipeline; the
  owner has said that anything that cannot run on macOS may be waived. The lane's own
  run is the evidence for D1, D2 and D6–D12, and a section that relies on a
  Linux-only probe says so.
- **Documentation**, provisional: `test-compatibility`'s specification and companion
  (the controls paragraph naming the stub); `docs/development/TESTING.md`, the inference
  lane's bullet and its doubles; `docs/guidance/repository/deterministic-tests.md`, the
  lanes the hold rule covers; `tools/lane-double-controls/README.md`, the stub's routes;
  `docs/development/ROADMAP.md`, the goal's gap row at closeout.
- **`chart-inference-domain`.** Under Helm, stages needing lane time are blocked skips
  already. The stub's control token, the holds and D10's two credentials need that
  release's settings; whichever of this change and `chart-inference-domain` lands
  second supplies them (design review 03, F7).

## Open Questions

None.

## Settled in implementation

What the sections settled beyond the decisions above, each where a decision left it
open or stated it otherwise.

- **The table, the rates and the charges (D3).** `hello` reports 12 prompt and 5
  completion tokens, `count to three` 11 and 7, any other prompt 16 and 8. The lane's
  rates are 100000000000000.25 credits a prompt token and 2000000000000000 a completion
  token, so every charge and balance lies beyond 2^53, as metering's rewrite had them:
  `hello` is charged 11200000000000003, `count to three` 15100000000000003 from a sum
  ending .75, and `hello`'s bound is a fractional sum too.
- **The stub's place in the contract (D4).** Its own refusals are the rule's check for
  the party (`Rule.check_supported`), not the model's validators, so a caller can build
  and send a rule the stub must refuse and the stub's suite proves the refusal over
  HTTP. A `route` or `stream` value no request has is refused by the stub's own rule
  book. It serves no status route, since the contract's `Status` requires a time view.
  Of two matching rules the first installed meets the request, as at the account double.
- **The journal (D5).** Its answer keeps its nulls, where the other doubles' handlers
  leave them out: a body that is not JSON is journalled `null`. It holds every request
  under `/v1/`, `GET /v1/models` among them, which a rule with `match: {}` matches too.
- **A body that is no JSON object** is answered `400` in OpenAI's envelope; it was a
  `500` from the parser, which no model server answers.
- **A stream counts as waiting before its last free chunk is sent (D8)**, so a scenario
  that has read that chunk needs no poll. Resuming answers the rule's view, so a
  scenario sees a stream held by reading the listing before it resumes.
- **The gate settings (D7).** The lane had overridden one through the stack profile it
  shares with the full local stack, `config-inference-stack.yml`'s
  `verify_ttl_seconds: 3.0`. The line is removed, so both stacks run the default.
- **The refusals' bodies (D6).** The meter's `403` carries the purchase pointer, as its
  `402` does, where D6's table gives its error alone; the scenario asserts the body
  whole with it.
- **The streamed request's identity (D8, D10).** The meter names each request itself and
  tells no one, and it settles a stream after the client's stream has ended. The
  stream's stage therefore awaits, bounded, the request's usage report, the effect of
  its own request; the report gives the identity, and the balance is read once after it.
- **The stage's rules (D4, D8, D9)** go through `programmed`, not `lane_double_rules`,
  which deletes a module's rules when the module ends: the stub's rules match any chat
  request, so each is deleted with its stage.
- **The settle re-driven (D10)** goes through `TokensClient` of `arkhai-api-gate`, the
  client the meter itself settles with, since `arkhai-api-client` has no settle call. It
  repeats the scope the key read states, since the authority judges a repeat by its
  usage and scope together.
- **A ledger read (D2, D9, D10)** holds its step to having refused no report, found no
  gap and left none unread: an unchanged `charged` alone would pass a ledger that had
  not read the failure's report, or had refused it. The failure's report is read as
  `failed` and debited 0, and the ledger is stepped once before the failure, since the
  deal's last charge follows its own ledger read.
- **The holds are asserted before a step (D11; implementation review 11, F1).** A step
  runs whether or not the loop is held, so a lost hold was silent, and a timer cycle
  could have read and refused a report before the step that is held to refusing none.
- **Timers left running (D11).** Beside the meter's route refresh, the inference service
  prunes its expired request-replay rows on a timer, as every authority does; no lane
  holds that sweep, and no stage reads what it removes.
- **A sixth requirement (D13).** "Every party in a lane shares one lane time the
  scenario sets" obliged every lane double to keep injected time, so it takes the stub's
  exception too.
- **The stub's image** is built before the lane's others, which run in parallel: its
  target rewrites the control contract's wheel, which the doubles' images copy.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — balances are read through the storefront's key route | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` |
| D2 — the storefront's ledger is asserted in the lane | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` |
| D3 — expected charges are literals over the stub's token table | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" and "The model stub answers from programmed controls" (archive); `openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls`; `docs/development/TESTING.md#one-part-zoomed-in` |
| D4 — the stub serves controls on the lane-double contract | `openspec/specs/test-compatibility/spec.md`, "The model stub answers from programmed controls", "Lane double controls are typed deterministic steps", "Each lane double reads injected time the scenario sets" and "Every party in a lane shares one lane time the scenario sets" (archive); `openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls`; `docs/development/TESTING.md#lane-time` and `#private-service-dependencies`; `tools/lane-double-controls/README.md#the-controls` (written with the code) |
| D5 — the journal records what the model server received | `openspec/specs/test-compatibility/spec.md`, "The model stub answers from programmed controls" (archive); `openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls`; `tools/lane-double-controls/README.md#the-controls` (written with the code) |
| D6 — each refusal is asserted by status, code and body | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` |
| D7 — the lane's meter runs its deployed gate settings | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` |
| D8 — a streamed charge and an unbuffered relay are proven by stepping | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls`; `docs/development/TESTING.md#one-part-zoomed-in` |
| D9 — an upstream failure costs nothing | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` |
| D10 — a settle re-driven is debited once | `openspec/specs/test-compatibility/spec.md`, "Inference end-to-end deal path" (archive); `docs/development/TESTING.md#one-part-zoomed-in` and `#private-service-dependencies` |
| D11 — the inference lane holds its timers | `openspec/specs/test-compatibility/spec.md`, "Scenarios hold shared services for the whole module" and "Pipeline scenarios advance only by their own steps" (archive); `openspec/specs/test-compatibility/architecture.md#lane-time-and-the-doubles-controls` and `#current-limits`; `docs/guidance/repository/deterministic-tests.md#pause-the-loop-then-advance-it-explicitly`; `docs/guidance/repository/deal-scenarios.md` (its opening) |
| D12 — the module holds a deal test and a metering test | No permanent destination of its own: the shape is the code's; `docs/development/TESTING.md#one-part-zoomed-in` describes both tests |
| D13 — the requirements are `test-compatibility`'s | No permanent destination: where requirements sit is the specifications' own placement |
| D14 — the remaining bounded waits stay | No permanent destination: `docs/guidance/repository/deal-scenarios.md` admits them |
| D15 — compatibility | No permanent destination: nothing released changes |
| D16 — implementation cadence | No permanent destination: it orders this change's own work |
| Running the lane from a checkout (implementation review 11, F4) | `docs/development/VALIDATION_RUNBOOK.md#run-one-pipeline-lane-locally` |
| Roadmap currency | `docs/development/ROADMAP.md`, Goal 10: this change's gap row removed, and the current state says how the lane proves its charges, refusals and stream, and that it waits on no duration |
| Campaign index currency | `openspec/changes/README.md`: this change's row `in closeout`, its notes rewritten, keeping the two obligations it leaves other changes, then linked to its archive directory; the goal's graph lines unchanged, its dependents released at archive cleanup |

The archive writes `openspec/specs/test-compatibility/spec.md` from the delta. After it,
text found there behind the code is fixed by hand, as task 8.12 records.
