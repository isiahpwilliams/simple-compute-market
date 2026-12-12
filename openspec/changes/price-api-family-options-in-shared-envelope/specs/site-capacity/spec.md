## ADDED Requirements

### Requirement: The scalar unit mirrors hold any uint256 value

A capacity bucket's `total_units` and a reservation's `units`, the
service-maintained mirrors of a composition's mirror dimension, MUST hold any
non-negative integer in the uint256 domain without loss, as the `capacity` and
`dimensions` they mirror do. The ledger's source of truth stays its `capacity`
and `dimensions`, and widening the mirrors MUST NOT change what a claim matches,
holds or releases. The migration that widens them MUST carry every stored row's
mirror unchanged and MUST run in every service whose chain carries the site
schema, at its startup migration step; any aggregate over a mirror MUST be exact
at that range.

#### Scenario: A purchase beyond 2^63 reserves quota

- **WHEN** an api-family authority reserves 100,000,000,000,000,000,000 units
  against a quota resource that declares more
- **THEN** the reservation's `units` and the bucket's remaining capacity are
  exact

#### Scenario: A released compute site's ledger is migrated

- **WHEN** a compute site's database built by the released site schema is
  migrated
- **THEN** every bucket's `total_units` and every reservation's `units` read back
  unchanged, and every claim matches, holds and releases as before
