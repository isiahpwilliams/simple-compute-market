## ADDED Requirements

### Requirement: A buyer keeps the newest delivered secret

The buyer's private credential store MUST be the durable copy of a delivered
bearer secret: a seller re-delivers it only on the buyer's own reads, and only
while the key is unused. A buyer command MUST hold a run's lock in the
credential store from its first settlement read that can carry a secret until
it has saved what its reads delivered, so reads of one run through one store
are made and saved in order and the store holds the secret of the last of
them. A second command reading the same run MUST wait for the lock and MUST say
that it is waiting for another command reading the run. When a read's secret
replaces a different stored secret, the buyer MUST say that the earlier secret
no longer works and name the command that retrieves the stored one. Where a
settle call can answer the delivery — the payment stage's settle, and either
stage's resume of an accepted deal — a settle answer that is already terminal
MUST be kept as the delivery, and the buyer MUST NOT read the delivery's
status after it, since that read would rotate away the secret the answer
carried. A read of a new-key delivery that carries
no secret MUST leave the stored secret unchanged, and, where the store holds
the run's secret for that key, the buyer MUST say that its stored copy is the
credential and name the command that retrieves it, rather than that the
delivery returned no secret.

#### Scenario: A buyer polls a delivery until it is ready

- **WHEN** a buyer polls a delivery's status while it is pending and then reads
  it `ready`
- **THEN** the store holds the secret the `ready` read carried, and the
  authority accepts that secret

#### Scenario: The seller reconciles before the buyer reads

- **WHEN** the seller's reconciliation completes a delivery's issuance with no
  buyer request open, and the buyer then reads it
- **THEN** the store holds the secret the buyer's read carried, and the
  authority accepts that secret

#### Scenario: Two commands read one run

- **WHEN** two buyer commands read the same run's delivery through one store at
  the same time
- **THEN** the second says it is waiting and waits for the first to save, and
  the store ends holding the secret of the later read, which the authority
  accepts

#### Scenario: A re-read replaces a stored secret

- **WHEN** a buyer reads again a delivery whose earlier secret it stored, and
  the read carries a different secret
- **THEN** the store holds the new secret and the buyer is told that the
  earlier secret no longer works and how to retrieve the stored one

#### Scenario: A settle answer is already ready

- **WHEN** the seller answers a buyer's payment settle, or a resumed settle of
  either stage, `ready` with the delivered secret
- **THEN** the buyer keeps that answer as the delivery and stores its secret,
  and reads no status after it

#### Scenario: A read after use carries no secret

- **WHEN** a buyer reads a new-key delivery whose key it has used and whose
  secret its store holds for the run, and the read carries no secret
- **THEN** the stored secret is unchanged and the buyer is told to retrieve it
  with `credentials show`

## MODIFIED Requirements

### Requirement: Buyer evidence is separate from private delivery

Buyer settlement progress MUST retain its recorded opaque settlement reference, exact accepted Agreement bytes and domain settlement data for recovery. Delivery results and credentials MUST remain in the domain's authenticated result handling and MUST NOT be substituted for accepted settlement state or persisted as public run evidence. A buyer that receives a bearer credential MUST keep its secret in a private buyer credential store, which is its durable copy, and MUST record in the run log only the credential's non-secret fields and the store's reference; no run-log event, including a recorded seller status body or an error's text, MAY carry the secret, and no error the buyer prints MAY quote a seller's response body. Seller delivery authorization remains the storefront's verified SettlementEvidence, not buyer-local progress.

#### Scenario: Buyer retrieves a delivered API key

- **WHEN** the buyer retrieves a grant after settlement has completed
- **THEN** buyer recovery retains the accepted settlement reference while the bearer credential uses the private result boundary and stays out of the run log

#### Scenario: Private delivery accompanies a settlement status

- **WHEN** an authenticated settlement response carries status and private delivery fields
- **THEN** progress observers receive only public status, the private delivery reaches only its authenticated caller's own handling, and no private delivery field enters the run log

#### Scenario: A delivered secret is stored privately

- **WHEN** a settlement delivers a bearer credential with its secret
- **THEN** the secret is written to the buyer's private store and the run log records `credentials_delivered` with the key ID, base URL, balance, the service name when the delivery names one, and the store reference, and no secret

#### Scenario: A seller status body carries the secret

- **WHEN** a polled or terminal seller status recorded in the run log carries the delivered credential
- **THEN** the recorded body holds the credential without its secret

#### Scenario: A seller's error response carries the secret

- **WHEN** the seller answers a settlement call with an authenticated error whose body carries the delivered credential
- **THEN** the run log and the command's output name the call and its status and carry neither the body nor the secret
