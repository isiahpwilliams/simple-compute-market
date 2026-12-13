## MODIFIED Requirements

### Requirement: Inference end-to-end deal path

The inference domain MUST have an end-to-end scenario, built on the shared
domain-neutral helpers, that proves one complete deal against running services:
discovery by model on the inference registry, negotiation of a new key,
settlement on the development chain, delivery of a key and a materialization
carrying the listing's rate card, a successful model request, refusal of an
unlisted model without charge, exhaustion, a top-up of the existing key, and a
streamed response. The scenario MUST run against a deterministic model server so
its assertions are exact.

Every balance the scenario asserts MUST be read through the storefront's key
route, signed as the buyer: before the first purchase, after it, after each
request, refusal and upstream failure, after a top-up and after a lane-time
advance. Each expected charge MUST be a literal constant in the scenario,
derived from the model server's token table and the listing's rates, and MUST
NOT be read from the response's usage. The scenario MUST NOT wait for a
duration: it waits only, bounded, for an effect of its own request, and
synchronizes on the model server's journal and controls. Each refusal MUST be
asserted by its status, its error code and its body, with the key's balance
unchanged and no request reaching the model server. The scenario MUST also
prove that a streamed completion is relayed as the model server produces it
and charged, that an upstream failure is charged nothing, that a settle
re-driven with its recorded usage is debited once and one with other usage is
refused, and that the storefront's ledger, once its loop is stepped, charges
what the authority debited.

#### Scenario: The lane runs

- **WHEN** the inference end-to-end lane runs, building the inference images
  and every registry its scenarios read
- **THEN** the inference deal scenario runs in it and observes each stage in
  order through the public buyer and seller boundaries

#### Scenario: The buyer's schema filter is exercised

- **WHEN** the scenario discovers inference listings with compute and
  API-credits registries also configured
- **THEN** only the inference registry is queried

#### Scenario: A lane setting is missing

- **WHEN** the lane's configuration lacks a value the inference scenario reads
- **THEN** the scenario fails naming the setting rather than skipping

#### Scenario: A purchase is read through the key route

- **WHEN** the buyer buys a quantity into a new key
- **THEN** the storefront's key route, read as the buyer, lists exactly one key
  beyond those it listed before the purchase, holding that quantity

#### Scenario: A request is charged its literal charge

- **WHEN** the buyer sends a request whose prompt the model server's token
  table holds
- **THEN** the key's balance, read through the key route, falls by the literal
  charge the scenario states for that prompt, a charge whose derivation rounds
  a fractional sum up

#### Scenario: Each refusal is told apart

- **WHEN** the buyer names a model no route serves, sends a request whose bound
  exceeds the key's free allowance, and presents a key bought under another
  route's listing
- **THEN** the answers are `404 model_not_found`, `402 insufficient_credits`
  stating the balance, the free allowance and the amount required as literals,
  and `403 key_out_of_scope`, each body asserted whole
- **AND** the model server's journal gained no entry and the key's balance is
  unchanged after each

#### Scenario: A top-up is seen by the next request

- **WHEN** the buyer tops up an exhausted key
- **THEN** the key route reads the added quantity and the very next request is
  admitted, with no poll and no wait for a cache to expire

#### Scenario: A streamed completion is relayed and charged

- **WHEN** the model server holds a streamed completion after its first chunk
  and the buyer reads the stream
- **THEN** the first event reaches the buyer while the rest is held, and once
  the scenario releases it the stream ends with no usage-only chunk the buyer
  did not ask for
- **AND** the journal shows usage was requested of the model server, and the
  balance falls by the stream's literal charge

#### Scenario: An upstream failure costs nothing

- **WHEN** the model server is programmed to answer the chat route `500` and the
  buyer sends a request
- **THEN** the buyer receives the model server's status and code, the journal
  shows the call, and the key's balance and the ledger's charged amount are
  unchanged

#### Scenario: A settle is re-driven

- **WHEN** the harness re-sends the settle of the latest usage report as the
  meter, first with its recorded usage and then with other usage
- **THEN** the first answers the recorded outcome and the second is refused
  `request_mismatch`, and the key's balance is unchanged after each

#### Scenario: The ledger charges what the authority debited

- **WHEN** the storefront's usage-ledger loop is stepped once, and then again
- **THEN** the key route's ledger charges the sum of the literal charges, its
  remaining amount equals the key's balance, and the second step changes
  neither

### Requirement: Scenarios hold shared services for the whole module

Every end-to-end scenario module a pipeline lane selects MUST hold its lane's
timers for the whole module. A compute pipeline lane's are its storefront
lifecycle loops, provisioning's fulfillment convergence, its lease watchdog,
its event delivery, its capacity-reservation watchdog, and the lifecycle loops
of every registry the lane runs — the RFQ deadline worker, the introduction
retention sweep and introduction re-encryption; a module the VM lane selects
MUST also hold Alice's storefront loops and Alice's provisioning timers. The
inference lane's are its storefront's lifecycle loops and the lifecycle loops
of every registry the lane runs. A lane's selection is its marker expression,
not its directory; a module no lane selects is outside this rule, and so is a
module under `scenarios/core/`, which reaches only the dev chain and messages
no storefront or provisioning service. Each hold MUST be the lane's hold
fixture, built on one shared helper per pause kind, taken before the module's
first stage, waiting until each held loop reports itself paused at its gate,
and released in a finaliser whatever the module's outcome, after the module's
other cleanup. A stage MUST assert a hold and MUST NOT pause or resume a
service itself. A stage that needs a site's report or release to reach its
storefront MUST step event delivery, not wait for it. Source checks MUST refuse
a scenario or stage that calls a pause route directly, and a module this rule
covers whose resolved fixtures lack one of its lane's holds. Every lane that
holds MUST use the same mechanism.

#### Scenario: The lane's registries run their loops

- **WHEN** a module a pipeline lane selects runs against a lane whose
  registries run the RFQ deadline worker, the introduction retention sweep and
  re-encryption
- **THEN** each registry's loops report themselves paused at their gate for the
  whole module, and resumed when it ends

#### Scenario: A deal scenario fails part-way

- **WHEN** a VM or bare-metal deal scenario fails in a stage after its
  storefront's loops and the lease watchdog were held
- **THEN** both are resumed when the module ends, and the next module finds
  them running

#### Scenario: The Helm deal test passes

- **WHEN** the in-cluster deal test completes against a persistent Helm release
- **THEN** the seller storefront's lifecycle loops report running afterwards

#### Scenario: A stage pauses a service

- **WHEN** a scenario module or stage calls a storefront, provisioning or
  registry pause route directly
- **THEN** the source check fails, naming the call

#### Scenario: A compute-lane module omits a hold

- **WHEN** the resolved fixtures of a scenario module a compute pipeline lane
  selects, outside `scenarios/core/`, lack its lane's storefront,
  fulfillment-convergence, lease-watchdog, event-delivery,
  capacity-reservation-watchdog or registry-loops hold, or a module the VM lane
  selects lacks Alice's storefront or provisioning holds
- **THEN** the source check fails, naming the module and the missing hold

#### Scenario: An inference module runs

- **WHEN** a module the inference lane selects runs
- **THEN** the inference storefront's lifecycle loops and each of the lane's
  registries' loops report themselves paused at their gate for the whole
  module, and resumed when it ends, after the module's other cleanup

#### Scenario: An inference module omits a hold

- **WHEN** the resolved fixtures of a module the inference lane selects lack
  its storefront hold or its registry-loops hold
- **THEN** the source check fails, naming the module and the missing hold

#### Scenario: A release reaches the storefront by a step

- **WHEN** a stage ends a lease at the site and then reads the storefront's
  release
- **THEN** it steps one event-delivery cycle between the two, and the release
  is read once

#### Scenario: A module no lane selects

- **WHEN** a scenario module in a compute lane's directory is selected by no
  pipeline lane, such as one run by hand against a real host
- **THEN** the hold check does not require its lane's holds of it

#### Scenario: A lane selects a module outside its directory

- **WHEN** a compute lane's marker expression selects a scenario module outside
  the lane's directory
- **THEN** the hold check requires the lane's holds of it, unless it is a
  chain-only module under `scenarios/core/`, such as the Alkahest escrow codec
  module the VM lane selects

### Requirement: Pipeline scenarios advance only by their own steps

An end-to-end scenario in a pipeline lane whose modules hold their lane's
timers — the VM, bare-metal or inference lane — MUST prove a deterministic
sequence of state changes, never the passage of time. A transition a service's
timer would make MUST be made by the stage stepping that loop while it is held.
A stage MUST wait only for an effect of a request it made, bounded, and MUST NOT
wait for a duration or a window to pass. Where a service reads another's state
live, the stage MUST read the effect once after its step rather than poll for
it.

#### Scenario: A buy reaches ready with convergence held

- **WHEN** a compute-lane scenario runs `market buy` while its lane's
  fulfillment convergence is held
- **THEN** the stage advances convergence once the buy's job is submitted, and
  the buy reaches `ready` with no convergence timer cycle

#### Scenario: A stage awaits a message its request sent

- **WHEN** a stage's request causes a service to send a message off the request
  path, such as an introduction's seller-side delivery
- **THEN** the stage waits for that message, bounded, and fails naming it if it
  does not arrive

#### Scenario: A behaviour depends on a window passing

- **WHEN** a behaviour is defined by a window or interval elapsing, such as the
  introduction retention sweep
- **THEN** no pipeline stage waits for it; a test at the level that can drive
  the clock proves it

#### Scenario: An inference listing is derived by a step

- **WHEN** an inference stage needs the storefront's listings derived from the
  lane's routes
- **THEN** it steps the storefront's `listing-derivation` loop while the loops
  are held and reads the listings once

## ADDED Requirements

### Requirement: The model stub answers from programmed controls

The inference lane's model stub MUST report each response's usage from a token
table in its source, keyed by prompt, with a default row for any other prompt,
and MUST report the same counts for a streamed response as for an unstreamed
one. Where its configuration sets a control token, it MUST serve controls under
`/test/` on the lane doubles' typed control contract, authenticated by that
token as a bearer token: a journal of the requests it received, each with its
sequence number, path, body as received and whether it carried an
`Authorization` header, read after a sequence number and never reset; when→then
rules answering a matching request with a refusal's status and code, or holding
a matching stream after a number of chunks until the rule is resumed; and the
rule listing with each rule's matched and waiting counts. Without a control
token it MUST serve no control route. Each control MUST act only when the
scenario advances it, and the stub's suite MUST prove each through the typed
client over HTTP.

#### Scenario: A request is journalled

- **WHEN** the stub answers a request and the scenario reads the journal after
  the sequence number it read before
- **THEN** the journal holds exactly that request's path and body, in order

#### Scenario: A stream is held and released

- **WHEN** a rule holds a matching stream after one chunk and a client requests
  that stream
- **THEN** the client receives the first chunk, the rule reports one stream
  waiting, and the rest arrives only after the rule is resumed

#### Scenario: A failure is programmed

- **WHEN** a rule answers the chat route with `500` and a code
- **THEN** a matching request is answered that status and code, journalled, and
  the rule's matched count rises

#### Scenario: Usage comes from the table

- **WHEN** a request's prompt is a row of the token table
- **THEN** the response reports that row's prompt and completion tokens,
  streamed or not

#### Scenario: The full local stack's stub serves no control

- **WHEN** the stub runs with no control token configured
- **THEN** every `/test/` path answers as a path it does not serve
