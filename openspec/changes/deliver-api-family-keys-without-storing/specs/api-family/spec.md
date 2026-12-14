## ADDED Requirements

### Requirement: A storefront keeps no bearer secret and re-delivers it from the authority

An api-family storefront MUST NOT store a delivered key's bearer secret in any
table, record, or settlement outcome, and MUST drop the secret an issuance
returns where it receives it. On every owner read of a delivery — the
authenticated buyer's own settle or status call, under any mechanism — whose
status is `ready`, whose key mode is `new`, and whose recorded progress names
the issued key, the selling library MUST repeat the delivery's issuance request
at the authority, with the fulfillment identity and request digest the delivery
was issued under and the addressed result version, and MUST answer with the
secret the authority's answer carries, storing none. No other call MAY repeat
the issuance to re-deliver a secret: not the projection of progress, not a
settle the storefront makes without the buyer such as the payment stage's
reconciliation, and not a read of a delivery that is `provisioning` (pending or
parked), `failed`, or a top-up. A re-drive that completes an issuance whose
outcome is unknown — the reconciliation's, an owner read's, or the escrow
stage's once an operator resolves a park — repeats it under the same
fulfillment identity and request digest before the delivery is `ready`, and
MUST drop the secret its answer carries, so the delivery's first `ready` owner
read carries the secret the authority accepts.
Where the authority's answer carries no secret, because the key has been used,
the read MUST answer without one. Where the repeat gives no readable answer — a
transport failure, a server error, or an answer that does not parse or does
not answer the request — the read MUST be refused `503
key_authority_unavailable`; where the authority refuses the repeat definitely,
`route_not_registered` included, the read MUST be refused `502
key_authority_refused`, naming the authority's reason. No read MAY be answered
`ready` without a secret it could not obtain.

#### Scenario: A buyer reads a ready delivery of an unused key

- **WHEN** a buyer reads a `ready` new-key delivery whose key has not been used
- **THEN** the answer carries a secret the authority rotated for that read, and
  the storefront's database holds no secret

#### Scenario: A buyer polls while a delivery is pending

- **WHEN** a buyer polls the status of a delivery whose issuance has not yet
  answered, then polls again once it is `ready`
- **THEN** the pending polls carry no secret and re-deliver none, and the
  `ready` answer carries the secret that works

#### Scenario: The reconciler completes an issuance

- **WHEN** the payment stage's reconciliation, with no buyer request open,
  completes a new key's issuance, and the buyer later reads the delivery
- **THEN** the reconciliation re-delivers no secret, a secret a re-drive of an
  uncertain issuance obtains is dropped, and the buyer's read carries the
  secret the authority accepts

#### Scenario: Two reads of one delivery overlap

- **WHEN** two owner reads of one unused key's delivery are answered in turn
- **THEN** each carries a secret, the authority accepts the secret of the later
  repeat it committed and refuses the earlier one, and a gate that verified the
  earlier one before the rotation may admit it until its cached verification
  expires

#### Scenario: A buyer reads a delivery after using the key

- **WHEN** a buyer reads a `ready` new-key delivery whose key has been consumed
- **THEN** the answer carries no secret and no secret is rotated

#### Scenario: The authority cannot be reached on a read

- **WHEN** a buyer reads a `ready` new-key delivery and the authority gives no
  readable answer
- **THEN** the read is refused `503 key_authority_unavailable` and nothing is
  written

#### Scenario: A released delivery's resource has no route

- **WHEN** a buyer reads a `ready` new-key delivery whose grant recorded no
  address and whose resource has no registered route
- **THEN** the read is refused `502 key_authority_refused` naming
  `route_not_registered`, and no secret is rotated

#### Scenario: A delivery is issued

- **WHEN** issuance answers a new key's grant with its secret
- **THEN** the storefront records the delivery's public result alone, and no
  settlement outcome carries the secret

### Requirement: A recorded delivery reproduces its request digest

The request the selling library builds to repeat a delivery's issuance MUST
reproduce the request digest the delivery's grant was issued under, for every
delivery recorded since the storefront chain's floor, so that a change to the
issuance projection or to the digest's inputs does not leave an earlier
delivery refused on every read.

#### Scenario: A delivery recorded under the floor is read

- **WHEN** a delivery recorded by a storefront of the chain's floor release is
  read after the upgrade
- **THEN** the repeated request's digest equals the one its grant recorded, and
  the authority answers it as a repeat rather than refusing it
  `fulfillment_conflict`

## MODIFIED Requirements

### Requirement: Escrow delivery is retried without repeating an effect

Under the escrow mechanism, an issuance whose outcome is unknown MUST stay open and be
re-driven under the same fulfillment identity, keeping its capacity hold; an issued
grant MUST be compensated only after a definite refusal or a definite non-submission of
its attestation. The attestation's submission MUST be recorded before it is submitted,
and an unknown outcome, or a recorded submission with no reference, MUST park the
obligation for an operator with the delivery's public record — its key, the address
issued, and the balance — recorded before the park commits, and with no secret
recorded. Neither a re-drive nor a read MAY repeat the issuance while the obligation is
parked: a buyer's read of a parked delivery MUST answer it `provisioning` with no
secret. Once an operator resolves the park and the delivery is `ready`, the buyer's
read MUST obtain the credential from the authority as any owner read of an issued key
does.

#### Scenario: Issuance times out

- **WHEN** an issuance times out, answers a retryable server error, or loses its
  response after the authority committed
- **THEN** no failure policy runs, the hold stays, and the re-drive issues under the
  same fulfillment identity and request digest

#### Scenario: The process stops after submitting the attestation

- **WHEN** the attestation's submission was recorded and submitted, and the process
  stopped before its reference was recorded
- **THEN** the next attempt does not submit, the obligation waits for an operator, and
  the grant stands

#### Scenario: The attestation's outcome is unknown

- **WHEN** the chain's answer to the attestation is lost
- **THEN** the obligation waits for an operator, the buyer's read of the delivery
  answers `provisioning` with no secret and repeats no issuance, the storefront
  records no secret, and no re-drive submits again

#### Scenario: A parked obligation is resolved

- **WHEN** an operator resolves a parked obligation and the delivery becomes `ready`
- **THEN** the buyer's first read after it carries a secret the authority
  re-delivered
