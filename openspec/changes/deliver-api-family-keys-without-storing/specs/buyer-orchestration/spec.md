## ADDED Requirements

### Requirement: A buyer keeps the newest delivered secret

The buyer's private credential store MUST be the durable copy of a delivered
bearer secret: a seller re-delivers it only while the key is unused. A buyer
command MUST hold a run's lock in the credential store from its first
settlement read that can carry a secret until it has saved what its reads
delivered, so reads of one run through one store are made and saved in order
and the store holds the secret of the last of them. A read of a new-key
delivery that carries no secret MUST leave the stored secret unchanged, and the
buyer MUST say that its stored copy is the credential and name the command that
retrieves it, rather than that the delivery returned no secret.

#### Scenario: A buyer polls a delivery until it is ready

- **WHEN** a buyer polls a delivery's status while it is pending and then reads
  it `ready`
- **THEN** the store holds the secret the `ready` read carried, and that secret
  admits requests

#### Scenario: Two commands read one run

- **WHEN** two buyer commands read the same run's delivery through one store at
  the same time
- **THEN** the second waits for the first to save, and the store ends holding
  the secret of the later read, which admits requests

#### Scenario: A read after use carries no secret

- **WHEN** a buyer reads a new-key delivery whose key it has used, and the read
  carries no secret
- **THEN** the stored secret is unchanged and the buyer is told to retrieve it
  with `credentials show`
