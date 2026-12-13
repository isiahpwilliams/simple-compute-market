## ADDED Requirements

### Requirement: A storefront keeps no bearer secret and re-delivers it from the authority

An api-family storefront MUST NOT store a delivered key's bearer secret in any
table, record, or settlement outcome, and MUST drop the secret an issuance
returns where it receives it. On every owner read of a delivery — a settle or
status answer under any mechanism — whose key mode is `new` and whose recorded
progress names an issued key, the selling library MUST repeat the delivery's
issuance request at the authority, with the fulfillment identity and request
digest the delivery was issued under, and MUST answer with the secret the
authority's answer carries, storing none. A read of a delivery whose progress
names no issued key, of a failed delivery, or of a top-up MUST NOT repeat the
issuance. Where the authority's answer carries no secret, because the key has
been used, the read MUST answer without one. Where the repeat gives no readable
answer — a transport failure, a server error, `route_not_registered`, or an
answer that does not parse or does not answer the request — the read MUST be
refused `503 key_authority_unavailable`; where the authority refuses the repeat
definitely, the read MUST be refused `502 key_authority_refused`, naming the
authority's reason. No read MAY be answered `ready` without a secret it could
not obtain.

#### Scenario: A buyer reads a ready delivery of an unused key

- **WHEN** a buyer reads a `ready` new-key delivery whose key has not been used
- **THEN** the answer carries a secret the authority rotated for that read, and
  the storefront's database holds no secret

#### Scenario: A buyer polls while a delivery is pending

- **WHEN** a buyer polls the status of a delivery whose issuance has not yet
  answered, then polls again once it is `ready`
- **THEN** the pending polls carry no secret and repeat no issuance, and the
  `ready` answer carries the secret that works

#### Scenario: Two reads of one delivery overlap

- **WHEN** two owner reads of one unused key's delivery are answered in turn
- **THEN** each carries a secret, the secret of the later repeat the authority
  committed admits requests, and the earlier one is refused

#### Scenario: A buyer reads a delivery after using the key

- **WHEN** a buyer reads a `ready` new-key delivery whose key has been consumed
- **THEN** the answer carries no secret and no secret is rotated

#### Scenario: The authority cannot be reached on a read

- **WHEN** a buyer reads a `ready` new-key delivery and the authority gives no
  readable answer
- **THEN** the read is refused `503 key_authority_unavailable` and nothing is
  written

#### Scenario: A delivery is issued

- **WHEN** issuance answers a new key's grant with its secret
- **THEN** the storefront records the delivery's public result alone, and no
  settlement outcome carries the secret

## MODIFIED Requirements

### Requirement: Escrow delivery is retried without repeating an effect

Under the escrow mechanism, an issuance whose outcome is unknown MUST stay open and be
re-driven under the same fulfillment identity, keeping its capacity hold; an issued
grant MUST be compensated only after a definite refusal or a definite non-submission of
its attestation. The attestation's submission MUST be recorded before it is submitted,
and an unknown outcome, or a recorded submission with no reference, MUST park the
obligation for an operator with the delivery's public record — its key, the address
issued, and the balance — recorded before the park commits, and with no secret
recorded. No re-drive MAY issue while the obligation is parked. A buyer's read of a
parked delivery MUST obtain the credential from the authority as any read of an issued
key does.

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
  carries a secret the authority re-delivered, the storefront records none, and no
  re-drive submits again
