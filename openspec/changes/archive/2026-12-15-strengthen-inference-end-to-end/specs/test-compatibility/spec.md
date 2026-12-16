## MODIFIED Requirements

### Requirement: Inference end-to-end deal path

The inference domain MUST have an end-to-end scenario, built on the shared
domain-neutral helpers, that proves one complete deal against running services:
discovery by model on the inference registry, negotiation of a new key,
settlement on the development chain, delivery of a key and a materialization
carrying the selected option's price, a successful model request charged the
usage the model server reports, refusal of an unlisted model without charge,
refusal of a request whose bound exceeds the key's free allowance, a top-up of
the existing key, and a streamed response. The scenario MUST run against a
deterministic model server so its assertions are exact.

Every balance the scenario asserts MUST be read through the storefront's key
route, signed as the buyer: before the first purchase, after it, after each
request, refusal and upstream failure, after a top-up and after a lane-time
advance. Each expected charge MUST be a literal constant in the scenario,
derived from the model server's token table and the listing's rates, and MUST
NOT be read from the response's usage. The scenario MUST NOT wait for a
duration: it waits only, bounded, for an effect of its own request, and
synchronizes on the model server's journal and controls. Each refusal MUST be
asserted by its status, its error code and its body, with the key's balance
unchanged and no request reaching the model server. The lane MUST run the
meter's deployed gate settings, overriding none, and a top-up MUST be seen by
the key's next request. The scenario MUST also prove that a streamed completion
is relayed as the model server produces it and charged, that the model server
receives no `Authorization` header, that an upstream failure is charged
nothing, also in the storefront's ledger once its loop is stepped, that a
charged request's settle re-driven with its recorded usage is debited once and
one with other usage is refused, and that the storefront's ledger, once its
loop is stepped, charges what the authority debited. Every rule the scenario
installs on the model server MUST be removed in a finaliser whatever the
stage's outcome, and a hold MUST be shown to hold no stream once its stream
ends.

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

- **WHEN** the buyer tops up a key whose free allowance a request's bound just
  exceeded, with the lane's meter on its deployed gate settings
- **THEN** the key route reads the added quantity and the very next request is
  admitted, with no poll and no wait for a cache or a recheck window to expire

#### Scenario: A streamed completion is relayed and charged

- **WHEN** the model server holds a streamed completion after its first chunk
  and the buyer reads the stream
- **THEN** the first event reaches the buyer while the rest is held, and once
  the scenario releases it the stream ends with no usage-only chunk the buyer
  did not ask for
- **AND** the journal shows usage was requested of the model server with no
  `Authorization` header, the balance falls by the stream's literal charge,
  and the hold rule reports no stream waiting

#### Scenario: A stage installing a rule fails

- **WHEN** a stage that installed a hold or refusal rule on the model server
  fails before it resumes or uses the rule
- **THEN** the rule is removed in the stage's finaliser, no stream stays held at
  the model server, and the next module's chat requests are answered normally

#### Scenario: An upstream failure costs nothing

- **WHEN** the model server is programmed to answer the chat route `500` and the
  buyer sends a request
- **THEN** the buyer receives the model server's status and error body, the
  journal shows the call, and the key's balance is unchanged
- **AND** once the storefront's usage-ledger loop is stepped, the ledger's
  charged amount is unchanged

#### Scenario: A settle is re-driven

- **WHEN** the harness takes the usage report of the streamed request, by the
  request identity the scenario recorded, finds its debit is the stream's
  literal charge, and re-sends its settle as the meter, first with its recorded
  usage and then with other usage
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

### Requirement: Lane double controls are typed deterministic steps

Every lane double — the payments, mediation and account doubles, and the inference lane's model stub — MUST offer controls through one typed contract and client, shared with the end-to-end harness: when→then rules with refusals and transport faults, the mediation double's filing overrides, rulings, effects gate, operator decisions, closes and case listing, the payments double's funding, receipt-signer rotation and rate-part reservation, the account double's account programming, device-code approval and refresh-token expiry and revocation, the model stub's request journal and stream hold, and rule listings. Controls MUST be lane-private, authenticated by a token read from the double's fixture document or a mounted file its configuration names, and each MUST act only when the scenario advances it. The payments double MUST reserve a started rate part's further periods only when its reservation control is called, never on its own: the control reserves each of the transaction's running rate parts — started and not stopped — through the instant the scenario names, as far as the part's end and the payer's balance allow, and answers, for each such part, the instant it is then reserved through. The control MUST refuse a transaction with no running rate part with a typed code and change nothing. Transport faults MUST apply only to the contract's API routes, never to the control routes. Every rule MUST state its `match`, and an unavailable rule MUST state `match: {}` and covers every contract API route. A control MUST refuse an unknown or malformed target with a typed code and install nothing. Each control the VM controls scenarios do not exercise — funding, signer rotation, refusal with a published code, the filing-answer override, close without ruling and the rule listing — MUST be proven by its double's suite through the typed client over HTTP, and so MUST the reservation control.

#### Scenario: A response is lost after commit

- **WHEN** a drop-after-commit rule matches a request
- **THEN** the double commits the request and abandons its response, the caller sees a transport error, and a retry under the same key returns the original result without a second effect

#### Scenario: A double is unavailable

- **WHEN** an unavailable rule with `match: {}` is installed on a double
- **THEN** every API request's response is abandoned and its callers see a transport error, never an HTTP error status
- **AND** the control routes still answer, and removing the rule restores the API

#### Scenario: An unavailable rule is scoped

- **WHEN** a scenario installs an unavailable rule whose `match` is not empty
- **THEN** the double refuses it as an invalid request and installs nothing

#### Scenario: A rule states no scope

- **WHEN** a scenario installs a rule without `match`
- **THEN** the double refuses it as an invalid request and installs nothing

#### Scenario: A finaliser removes rules

- **WHEN** a scenario deletes a rule that has matched or completed, and then deletes a rule that does not exist
- **THEN** the first is removed from the listing, and the second is reported not found

#### Scenario: A call is refused with a published code

- **WHEN** the payments double's suite installs a refusal rule and calls the matching route through the payments kit's client
- **THEN** the client receives the rule's published status and code, and the rule listing counts the match

#### Scenario: An account is funded

- **WHEN** the payments double's suite funds an account through the typed client
- **THEN** the account's balance read through the payments kit's client shows the funding

#### Scenario: A rate part's further periods are reserved

- **GIVEN** a started rate part whose payer's balance funds one period beyond its first reservation
- **WHEN** the payments double's suite calls the reservation control through the typed client, naming the Agreement's end
- **THEN** the control answers the part reserved through one period past its first reservation, and the transaction's signed snapshot through the payments kit's client shows that instant as its funded boundary
- **AND** with injected time set to that boundary, the next read shows the part's `terms` stop there

#### Scenario: A reservation is refused when no rate part runs

- **WHEN** the payments double's suite calls the reservation control through the typed client for a transaction whose rate part has not started, then for one whose only part is once-only, then for one whose rate part has stopped
- **THEN** each call is refused with the code `no_running_rate_part`, and the transaction's signed snapshot through the payments kit's client is unchanged

#### Scenario: A rate part is not reserved unasked

- **WHEN** the payments double's injected time is set past a started rate part's first reservation and no reservation control was called
- **THEN** the next read shows the part's `terms` stop at its first reservation's end, whatever the payer's balance

#### Scenario: A scenario leaves a rule behind

- **WHEN** a module ends with a rule still installed
- **THEN** the rule listing shows it with its matched and waiting counts

### Requirement: Every party in a lane shares one lane time the scenario sets

Each Compose lane MUST run every party on injected time: every storefront, provisioning service, registry, the API-credits service and the sample app, the inference service and the inference metering service, and each lane double but the inference lane's model stub, which signs nothing and reads no time a party checks, where the lane runs them, and the buyer, with the harness's own signing clients reading its process source. One harness fixture MUST set every party at the session's start to the wall instant at that moment, or to the latest instant a party already holds when that is later, so the start never sets a party back — a party whose instant the start cannot read holds none, and one that then refuses the instant set fails the setup naming it — and its set MUST move, in order, the harness's own source, each service, those lane doubles, the sample app and the inference metering service, the chain and the buyer's lane-time file to one instant, then read every party's status and fail naming any that does not report it, a party whose status has no time section among them. Lane time MUST only move forward and MUST never be reset; a stage MAY set any forward instant, and a backward set MUST fail naming the party and both instants. A party the run's profile names but cannot reach MUST fail the setup rather than skip.

#### Scenario: Funds run out without waiting

- **WHEN** a rate deal's funding reaches its boundary at 1794823200 and a stage sets lane time to 1794823200, then steps the storefront's servicing and the lease watchdog
- **THEN** the storefront records the exhaustion stop, the site ends the lease at 1794823200, and teardown follows, with no wait on wall time

#### Scenario: A party misses a set

- **WHEN** a lane-time set leaves one registry at its previous instant
- **THEN** the fixture fails naming that registry and the instant it reports

#### Scenario: An older image ignores the setting

- **WHEN** a lane configures injected time for a service image that predates the setting, which boots on wall time
- **THEN** the session fixture fails naming that service, since its status has no time section

#### Scenario: A module follows an advanced one

- **WHEN** a module ends with lane time at 1794830000
- **THEN** the next module starts at 1794830000 or later, with every party reporting the same instant

### Requirement: Each lane double reads injected time the scenario sets

Each double but the inference lane's model stub, which signs nothing and reads no time a party checks, MUST read time from the shared time component's injected source, set through `POST /test/time` with `{"now": <Unix seconds>}` behind its control bearer token, answering `{"source": "injected", "now": …}` and refusing an earlier instant with `time_moves_forward`; each double's status MUST report its source and now. Due authority state MUST become visible at the next read, with no background work. A lane's time MUST live only in that lane's parties.

#### Scenario: A once part's hold is passed

- **WHEN** a scenario sets lane time past a once part's release instant
- **THEN** the next read shows the part paid out, and a case the buyer files afterwards reports that part `not_held` with `paid_out` and is dismissed with nothing held

#### Scenario: Lanes run side by side

- **WHEN** two lanes run at once, in separate Compose projects or separate Helm validation namespaces, and one sets its lane time
- **THEN** the other lane's parties still report their own instant

#### Scenario: The model stub keeps no time

- **WHEN** the lane-time fixture sets the inference lane's time
- **THEN** it sets no time on the model stub, and the stub serves no `POST /test/time`

## ADDED Requirements

### Requirement: The model stub answers from programmed controls

The inference lane's model stub MUST report each response's usage from a token
table in its source, keyed by prompt, with a default row for any other prompt,
and MUST report the same counts for a streamed response as for an unstreamed
one. Where its configuration names a control token file, it MUST serve controls
under `/test/` as the `model-stub` party of the lane doubles' typed control
contract, authenticated by the token that file holds as a bearer token, and the
contract's rule obligations bind it as they bind every double: a journal of the
requests it received, each with its sequence number, path, JSON body as
received, or `null` for a body that is not JSON, and whether it carried an
`Authorization` header, read after a sequence number, from the start when none
is given, and never reset; when→then rules matching on `route`, `model` and
`stream`, answering a matching request with a refusal's status in OpenAI's error
envelope carrying the rule's code as `error.code`, or holding a matching stream
after a number of chunks until the rule is resumed through the contract's
resume route; and the rule listing with each rule's matched and waiting counts.
It MUST refuse with the contract's typed code, installing nothing, a hold whose
`match` does not state `stream: "true"`, a transport-fault rule, a rule with an
unknown match key, and a journal read whose `after` is not a non-negative
integer. Without a control token file it MUST serve no control route. Each
control MUST act only when the scenario advances it, and the stub's suite MUST
prove each through the typed client over HTTP.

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

- **WHEN** the stub runs with no control token file configured
- **THEN** every `/test/` path answers as a path it does not serve

#### Scenario: A journal is read past its end

- **WHEN** the scenario reads the journal after its last sequence number
- **THEN** it answers no entries and the same last sequence number

#### Scenario: A hold matches no stream

- **WHEN** the scenario installs a hold rule whose `match` does not state
  `stream: "true"`
- **THEN** the stub refuses it with the contract's typed code and installs
  nothing

#### Scenario: A programmed refusal answers as the producer would

- **WHEN** a refusal rule answering `500` with a code matches a chat request
- **THEN** the body is OpenAI's error envelope with that code as `error.code`
