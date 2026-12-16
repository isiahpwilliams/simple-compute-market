## ADDED Requirements

### Requirement: Two inference sellers of one model run in the inference lane

The inference end-to-end lane MUST run a second inference seller beside the first: an
inference service, a metering service and a storefront of its own, each with its own
identity and state, sharing the lane's registries, chain and model server. Its parties
MUST run on lane time, set and confirmed with the lane's others, and its storefront's
lifecycle loops MUST be held for the whole of every module the lane selects, the source
check on the lane's holds requiring that hold too. It MUST offer the first seller's
`model_id` on terms a buyer can filter apart, and MUST leave the lane's other scenarios'
queries matching the listings they matched without it.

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

- **WHEN** the lane's one-seller deal scenario runs with the second seller up
- **THEN** its query matches the first seller's listing alone

#### Scenario: The Helm run meets the scenario

- **WHEN** validation runs the pipeline's scenarios against a Helm release that deploys
  one inference seller
- **THEN** the two-seller scenario is reported as not run, never as passed

### Requirement: The meter's reading of usage is verified against a running vLLM

An external-process integration test MUST run the metering service, against the real
authority, in front of a running vLLM whose image is pinned by digest and whose model is
pinned by revision, on a route reporting usage on every chunk. It MUST cut short a stream
of several choices and a stream of several prompts, and MUST require that each request is
charged every choice's tokens and each prompt's once, by the key's balance. The expected
counts MUST be derived from what vLLM sent by the test itself, and MUST NOT be read from
the cumulative usage the metering service reads. The default suite MUST skip the test
naming its target, and that target MUST fail where vLLM cannot be run rather than skip.

#### Scenario: A stream of several choices is cut short

- **WHEN** a client leaves a stream of one prompt and several choices that a running vLLM
  is producing
- **THEN** the request is settled `cancelled`, and the key's balance falls by the charge
  of the prompt's tokens once and of the tokens every choice had produced

#### Scenario: A stream of several prompts is cut short

- **WHEN** a client leaves a stream of several prompts that a running vLLM is producing
- **THEN** the request is settled `cancelled`, and the key's balance falls by the charge
  of each prompt's tokens once and of the tokens every choice had produced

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

The VM, API-credit and inference plugins MUST run against the same selected-primary and retained-recovery matrix, one set of cases the buyer core package ships and each plugin's own suite runs through that plugin. Secret canaries MUST be absent from JSONL, TOML, stdout/stderr, exception and object reprs, Compose/Helm renders, ConfigMaps, images, wheels, and evidence.

#### Scenario: One plugin attempts legacy fallback

- **WHEN** an installed buyer plugin lacks the resolved-identity injection contract or reads direct identity configuration
- **THEN** conformance fails before the plugin performs discovery or an authenticated effect

#### Scenario: A migration candidate fails after an earlier replacement

- **WHEN** coordinated profile/run-log migration cannot validate or replace every candidate
- **THEN** tests observe complete profile and run-log restoration, no partial activation, and an actionable unresolved-manifest failure

#### Scenario: Each plugin runs the shared matrix

- **WHEN** the VM, API-credit and inference buyer suites run the shared cases
- **THEN** through each plugin a fresh run signs as the selected profile, a resumed run signs as the profile it recorded though another is selected since, and a missing or mismatched profile is refused before any authenticated effect
- **AND** no case leaves the credential canary in the run log, the configuration, the output or an error
