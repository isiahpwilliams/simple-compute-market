## ADDED Requirements

### Requirement: An upgraded storefront holds no stored secret

The API-credits storefront's migration MUST remove every bearer secret a
released storefront stored, with the table that held them and the progress
column that named its records, overwriting the storage it frees and
compacting the database so that no page freed earlier keeps a secret, and MUST
leave every delivery's public result and progress unchanged. A delivery a
released storefront made MUST be read afterwards as any delivery is: its secret
re-delivered from the authority while its key is unused, none once it has been
used, and refused `502 key_authority_refused` naming `route_not_registered`
while its resource has no registered route, since its grant recorded no
address.

#### Scenario: A released storefront's database is upgraded

- **WHEN** the migration runs against a database a `marketplace-v0.4.0`
  storefront wrote, holding stored secrets for used and unused keys whose
  resources have registered routes
- **THEN** no stored secret remains anywhere in the database's file, every
  delivery's progress and public result is unchanged, a read of an unused
  key's delivery carries a fresh secret, and a read of a used key's delivery
  carries none

#### Scenario: A released delivery's resource has no route

- **WHEN** a buyer reads a delivery a `marketplace-v0.4.0` storefront made
  whose resource has no registered route after the upgrade
- **THEN** the read is refused `502 key_authority_refused` naming
  `route_not_registered` until the seller registers the route

## MODIFIED Requirements

### Requirement: Verified settlement fulfillment

The storefront MUST authorize issuance only after its selected settlement stage produces verified SettlementEvidence. Pending progress MUST authorize no grant. Successful delivery MUST persist fulfillment identity and the secret-free public result, and MUST NOT persist the bearer secret; a buyer's read obtains it from the credits service. If a stage's downstream attestation fails after issuance, that stage MUST attempt compensating balance adjustment and revoke a key newly created by the failed operation.

#### Scenario: Settlement evidence is invalid

- **WHEN** accepted escrow or payment evidence fails its stage's verification
- **THEN** the storefront authorizes no issuance and creates no credit grant

#### Scenario: New-key issuance succeeds

- **WHEN** verified settlement produces a successful issuance job
- **THEN** the storefront records the fulfillment identity and a secret-free public fulfillment result, and stores no secret

#### Scenario: Attestation fails after issuance

- **WHEN** the selected Alkahest stage fails its post-issuance on-chain fulfillment
- **THEN** its continuation attempts balance compensation and new-key revocation without making common issuance compare mechanism IDs

### Requirement: Payment progress and credentials remain separate

The storefront MUST re-drive nonterminal issuance using accepted negotiation, verified evidence and deterministic grant identity. Public progress MUST omit bearer secrets; a secret MUST reach only its authenticated owner's read, re-delivered from the credits service for that read, and a re-drive the storefront makes without the buyer, such as its reconciliation, MUST NOT re-deliver one. Pending or unverified settlement MUST authorize no issuance. Progress and re-drive MUST read evidence and domain state rather than compare mechanism IDs or treat an escrow-shaped row as authorization.

#### Scenario: Buyer retries provisioning state

- **WHEN** seller state is nonterminal after verified settlement
- **THEN** settlement resumes or retrieves the same issuance instead of returning pending forever
