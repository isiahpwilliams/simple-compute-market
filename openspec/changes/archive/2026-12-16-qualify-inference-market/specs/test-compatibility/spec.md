## ADDED Requirements

### Requirement: Two inference sellers of one model run in the inference lane

The inference end-to-end lane MUST run a second inference seller beside the first: an
inference service, a metering service and a storefront of its own, each with its own
identity and state, sharing the lane's registries, chain and model server. It MUST
offer the first seller's `model_id` on terms a buyer can filter apart, and MUST leave the
lane's other scenarios' queries matching the listings they matched without it.

A scenario of the lane's pipeline selection MUST prove that both sellers are found by
model and told apart by the registry's filters, that a purchase from each delivers that
seller's own address, that one seller's key is refused at the other's metering service,
and that each seller's charges fall on its own keys alone. Every balance MUST be read
through the key route of the storefront that sold the key, and each expected charge MUST
be a literal.

#### Scenario: A buyer compares two sellers of one model

- **WHEN** the buyer searches the inference registry by `model_id`, then with a rate bound
  only the first seller meets, then by the second seller's quantization
- **THEN** the searches list both sellers' listings, the first's alone, and the second's
  alone

#### Scenario: The buyer deals with each seller

- **WHEN** the buyer buys a key from each seller and sends a request with each key at the
  address its purchase delivered
- **THEN** the two addresses are the two sellers' own, each key's balance falls by its own
  seller's literal charge, and each request leaves the other key's balance unchanged

#### Scenario: A key is presented to the other seller

- **WHEN** the buyer presents the first seller's key at the second seller's metering
  service
- **THEN** it is refused `401`, the model server's journal gains no entry, and the key's
  balance is unchanged

#### Scenario: The existing deal runs beside the second seller

- **WHEN** a stage has stepped both storefronts' listings into the registry and runs the
  one-seller deal scenario's own query
- **THEN** it matches the first seller's listing alone

#### Scenario: The Helm run meets the scenario

- **WHEN** validation runs the pipeline's scenarios against a Helm release that deploys
  one inference seller
- **THEN** the two-seller scenario is reported as not run, never as passed

### Requirement: The meter's reading of usage is verified against a running vLLM

An external-process integration test MUST run the metering service, against the real
authority, in front of a running vLLM whose image is pinned by digest and whose model is
pinned by revision, both as the development stack's own vLLM service states them. On a
route reporting usage on every chunk it MUST cut short a stream of several choices and a
stream of several prompts, and MUST require that each request is charged every choice's
tokens and each prompt's once, by the key's balance. The client MUST leave on an event,
every choice having reached it more than once, so that a cumulative count differs from one
chunk's, and never after a duration. The expected
counts MUST be derived by the test itself from what the metering service had read of
vLLM's stream, and MUST NOT be read from the cumulative usage the metering service reads.
On a route reporting usage once, it MUST require that an unstreamed answer and a stream
read to its end are each charged the usage vLLM reported, and that vLLM reported it in the
form the lane's model stub does. The default suite MUST skip the test naming its target,
and that target MUST fail where vLLM cannot be run rather than skip.

#### Scenario: A stream of several choices is cut short

- **WHEN** a client leaves a stream of one prompt and several choices that a running vLLM
  is producing
- **THEN** the request is settled `cancelled`, and the key's balance falls by the charge
  of the prompt's tokens once and of the tokens every choice had produced

#### Scenario: A stream of several prompts is cut short

- **WHEN** a client leaves a stream of several prompts that a running vLLM is producing
- **THEN** the request is settled `cancelled`, and the key's balance falls by the charge
  of each prompt's tokens once and of the tokens every choice had produced

#### Scenario: An answer is read whole

- **WHEN** a client reads an unstreamed answer, and a stream to its end, from a running
  vLLM on a route that does not report usage on every chunk
- **THEN** vLLM reports usage in the body, and in one last chunk that carries no choices
- **AND** each request is settled `completed`, and the key's balance falls by the charge of
  the usage reported

#### Scenario: vLLM cannot be run

- **WHEN** the test's own target runs where Docker, the image or the model cannot be had
- **THEN** the target fails, naming what is missing

### Requirement: A generated inference seller's stack is proven to sell and to charge through its stop

The target that proves the inference seller's tool MUST have a buyer purchase a key from
the stack the tool generated and call the model with it at the stack's metering service,
and MUST require that the key's balance, read through the stack's storefront, falls by a
literal charge. It MUST then stop the whole stack with `docker compose stop` while the
metering service is relaying a stream the model server holds, MUST release that stream
only once Docker records that the metering service was told to stop, and MUST require
that the buyer's stream ends whole, that the metering service exited before the authority
was told to stop, and, once the stack is started again on its own volumes, that the
balance has fallen by the stream's literal charge. It MUST NOT order these steps by a
duration.

#### Scenario: A buyer purchases from a generated stack

- **WHEN** the target's buyer buys a key from the generated stack and sends a request at
  the address delivered with it
- **THEN** the model answers, and the key's balance falls by the request's literal charge

#### Scenario: A generated stack is stopped while it serves a request

- **WHEN** the target stops the generated stack while its metering service relays a held
  stream, and releases the stream after the metering service is told to stop
- **THEN** the stream reaches the buyer whole, and the metering service exits before the
  authority is told to stop
- **AND** once the stack is started again, the key's balance has fallen by the stream's
  literal charge

## MODIFIED Requirements

### Requirement: Buyer profile compatibility is deterministic across domains

Focused tests MUST exercise versioned profile creation/import/selection/update/rotation/retirement/deletion, every exact credential provider, strict ownership and permissions, malformed and interrupted stores, missing secrets, principal mismatch, duplicate profile/principal, rotation overlap, run and binding blockers, and coordinated multi-run migration rollback.

The VM, API-credit, inference and bare-metal plugins MUST run against the same selected-primary and retained-recovery matrix, one set of cases the buyer core package ships and each plugin's own suite runs through that plugin. The recovery cases MUST require that a request of the resumed run reaches the run's seller, so that a plugin refusing the run after a registry read fails them. The inference plugin, whose one settlement mechanism is Alkahest, does not meet that: it refuses to resume an open Alkahest run once it has read the run's publisher at the registry, signing as the run's principal. Its suite MUST hold the recovery cases as strict expected failures at that check alone, so that a resume signed as any other principal still fails. Secret canaries MUST be absent from JSONL, TOML, stdout/stderr, exception and object reprs, Compose/Helm renders, ConfigMaps, images, wheels, and evidence.

#### Scenario: One plugin attempts legacy fallback

- **WHEN** an installed buyer plugin lacks the resolved-identity injection contract or reads direct identity configuration
- **THEN** conformance fails before the plugin performs discovery or an authenticated effect

#### Scenario: A migration candidate fails after an earlier replacement

- **WHEN** coordinated profile/run-log migration cannot validate or replace every candidate
- **THEN** tests observe complete profile and run-log restoration, no partial activation, and an actionable unresolved-manifest failure

#### Scenario: Each plugin runs the shared matrix

- **WHEN** the VM, API-credit, inference and bare-metal buyer suites run the shared cases
- **THEN** through each plugin a fresh run signs as the selected profile, a resumed run signs as the profile it recorded though another is selected since and as the principal it recorded though that profile has rotated since, a request of each resumed run reaches the run's seller through every plugin but inference's, and a missing or mismatched profile is refused before any authenticated effect
- **AND** no case leaves the credential canary in the run log, the configuration, the output or an error

### Requirement: The inference lane runs every party on lane time

The inference end-to-end lane MUST run each of its sellers' storefront, inference
service and metering service, its three registries and both doubles on injected time from
configuration only the lane loads, and its runner profile MUST name each of them, the chain
and the buyer's lane-time file as lane-time parties, so the lane-time fixture
sets and confirms them as it does every Compose lane's. The fixture MUST set
each storefront and inference service through their signed administrator
routes and each meter through its time control, with the doubles' typed
control client and the meter's control token, as `inference`'s "Each inference party, the meter included, sets its time
through its own control" gives
each. The model stub, which signs nothing and reads no time a party checks,
has no time source. The full local stack MUST run each of these parties on
wall time.

#### Scenario: The lane's parties are set together

- **WHEN** the inference lane's session starts
- **THEN** the fixture sets both sellers' storefronts, services and meters, the
  registries, both doubles, the chain and the buyer's file to one instant and
  every one of them reports it

#### Scenario: A request is charged after an advance

- **WHEN** the meter's time and the inference service's are set forward
  together and a buyer sends a completion with a funded key
- **THEN** the meter's signed calls are accepted by the service and the request
  is reserved and settled

### Requirement: Scenarios hold shared services for the whole module

Every end-to-end scenario module a compute pipeline lane or the inference lane
selects MUST hold its lane's timers for the whole module. A compute pipeline lane's are its storefront
lifecycle loops, provisioning's fulfillment convergence, its lease watchdog,
its event delivery, its capacity-reservation watchdog, and the lifecycle loops
of every registry the lane runs — the RFQ deadline worker, the introduction
retention sweep and introduction re-encryption; a module the VM lane selects
MUST also hold Alice's storefront loops and Alice's provisioning timers. The
inference lane's are the lifecycle loops of both its sellers' storefronts and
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

- **WHEN** a module this rule covers runs against a lane whose registries run
  the RFQ deadline worker, the introduction retention sweep and re-encryption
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
- **THEN** both sellers' storefronts' lifecycle loops and each of the lane's
  registries' loops report themselves paused at their gate for the whole
  module, and resumed when it ends, after the module's other cleanup

#### Scenario: An inference module omits a hold

- **WHEN** the resolved fixtures of a module the inference lane selects lack
  either seller's storefront hold or its registry-loops hold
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
