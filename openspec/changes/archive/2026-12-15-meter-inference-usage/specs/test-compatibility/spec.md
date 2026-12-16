## MODIFIED Requirements

### Requirement: Every party in a lane shares one lane time the scenario sets

Each Compose lane MUST run every party on injected time: every storefront, provisioning service, registry, the API-credits service and the sample app, the inference service and the inference metering service, and each lane double, where the lane runs them, and the buyer, with the harness's own signing clients reading its process source. One harness fixture MUST set every party at the session's start to the wall instant at that moment, or to the latest instant a party already holds when that is later, so the start never sets a party back — a party whose instant the start cannot read holds none, and one that then refuses the instant set fails the setup naming it — and its set MUST move, in order, the harness's own source, each service, the lane doubles, the sample app and the inference metering service, the chain and the buyer's lane-time file to one instant, then read every party's status and fail naming any that does not report it, a party whose status has no time section among them. Lane time MUST only move forward and MUST never be reset; a stage MAY set any forward instant, and a backward set MUST fail naming the party and both instants. A party the run's profile names but cannot reach MUST fail the setup rather than skip.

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

### Requirement: The inference lane runs every party on lane time

The inference end-to-end lane MUST run its storefront, inference service,
metering service, three registries and both doubles on injected time from configuration
only the lane loads, and its runner profile MUST name each of them, the chain
and the buyer's lane-time file as lane-time parties, so the lane-time fixture
sets and confirms them as it does every Compose lane's. The fixture MUST set
the storefront and the inference service through their signed administrator
routes and the meter through its time control, with the doubles' typed
control client and the meter's control token, as `inference`'s "Each inference party, the meter included, sets its time
through its own control" gives
each. The model stub, which signs nothing and reads no time a party checks,
has no time source. The full local stack MUST run each of these parties on
wall time.

#### Scenario: The lane's parties are set together

- **WHEN** the inference lane's session starts
- **THEN** the fixture sets the storefront, the service, the registries, both
  doubles, the meter, the chain and the buyer's file to one instant and
  every one of them reports it

#### Scenario: A request is charged after an advance

- **WHEN** the meter's time and the inference service's are set forward
  together and a buyer sends a completion with a funded key
- **THEN** the meter's signed calls are accepted by the service and the request
  is reserved and settled

## ADDED Requirements

### Requirement: A metered conformance trace pins reserve and settle

A metered conformance trace, beside the shared session trace under
`domains/api/gate-ports/conformance/`, MUST encode a gate's reserve and settle
exchanges with the authority and their outcomes: a bound held and settled for
less, a bound refused for insufficient allowance stating what is available, a
settle repeated under one request identity, a settle repeated with other usage
and refused, and a hold left to lapse. The Python gate MUST replay it. The
shared session trace MUST NOT carry a metered step, so a gate that implements
no metered operation still replays it.

#### Scenario: The Python gate replays the metered trace

- **WHEN** the metered trace is replayed against the Python gate
- **THEN** each step's exchange and outcome match the trace

#### Scenario: A port without metered operations replays the session trace

- **WHEN** the TypeScript or Rust gate replays the shared session trace
- **THEN** it meets no metered step
